"""Compute descriptive metrics from recorded attempts and responses."""

import itertools
import math
from collections import Counter, defaultdict
from statistics import pvariance

from ..plan import EXPERIMENTS


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * quantile
    left, right = math.floor(index), math.ceil(index)
    return ordered[left] + (ordered[right] - ordered[left]) * (index - left)


def latency_summary(values: list[float]) -> dict:
    return {
        "observations": len(values),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
    }


def decision_label(answer: dict) -> str | bool | int:
    prediction = answer["prediction"]
    match answer["question_type"]:
        case "noul":
            return prediction >= 0.5
        case "score":
            return math.floor(prediction + 0.5)
        case _:
            return prediction


def agreement(pairs: list[tuple[dict, dict]]) -> dict:
    agreements = sum(decision_label(first) == decision_label(second) for first, second in pairs)
    return {
        "compared_pairs": len(pairs),
        "agreement_rate": agreements / len(pairs) if pairs else None,
        "prediction_flip_rate": (len(pairs) - agreements) / len(pairs) if pairs else None,
    }


def probability_variance(answers: list[dict]) -> dict:
    samples = defaultdict(list)
    for answer in answers:
        distribution = (
            {"yes": answer["prediction"]}
            if answer["question_type"] == "noul"
            else answer["probability_distribution"]
        )
        for label, value in distribution.items():
            samples[label].append(value)
    return {
        label: {
            "observations": len(values),
            "variance": pvariance(values) if len(values) >= 2 else None,
        }
        for label, values in sorted(samples.items())
    }


def estimate_cost(row: dict, pricing: dict | None) -> float | None:
    if pricing is None:
        return None
    priced = 0.0
    for direction in ("input", "output"):
        price = pricing[f"{direction}_per_million"]
        count = row.get(f"{direction}_tokens")
        if price and count is None:
            return None
        if count is not None:
            priced += price * count / 1_000_000
    return priced


def usage_summary(attempts: list[dict], pricing: dict | None) -> dict:
    summary = {"attempt_count": len(attempts)}
    for field in ("input_tokens", "output_tokens"):
        counts = [row[field] for row in attempts if row.get(field) is not None]
        summary[field] = sum(counts) if counts else None
        summary[f"{field}_reported_attempts"] = len(counts)
    costs = [cost for row in attempts if (cost := estimate_cost(row, pricing)) is not None]
    summary["estimated_cost_usd"] = sum(costs) if costs else None
    summary["priced_attempts"] = len(costs)
    summary["estimate_covers_all_attempts"] = bool(attempts) and len(costs) == len(attempts)
    return summary


def _routing_comparison(rows: list[dict], baseline: str | None) -> dict:
    answers = {row["variant"]: row["answers"]["route"] for row in rows if row["status"] == "ok"}
    baseline_answer = answers.get(baseline)
    if baseline is None:
        pairs = list(itertools.combinations(answers.values(), 2))
    else:
        pairs = [
            (baseline_answer, answer)
            for variant, answer in answers.items()
            if variant != baseline and baseline_answer is not None
        ]
    return {
        **agreement(pairs),
        "probability_variance": probability_variance(list(answers.values())),
        "baseline_variant": baseline,
        "by_variant": {
            name: agreement([(baseline_answer, answer)] if baseline_answer is not None else [])
            for name, answer in answers.items()
            if baseline is not None and name != baseline
        },
    }


def _abstention(rows: list[dict], threshold: float) -> dict:
    outcomes = defaultdict(dict)
    by_stratum = defaultdict(lambda: defaultdict(list))
    by_strategy = defaultdict(list)
    for row in rows:
        if row["status"] != "ok":
            continue
        answer = row["answers"]["route"]
        label = answer["prediction"]
        if row["variant"] == "forced":
            selected_probability = answer["probability_distribution"][label]
            strategies = {
                "forced": False,
                "external_threshold": selected_probability < threshold,
            }
        else:
            strategies = {"explicit": label == "cannot_determine"}
        for strategy, abstained in strategies.items():
            outcomes[row["case_id"]][strategy] = abstained
            by_strategy[strategy].append(abstained)
            by_stratum[row["stratum"]][strategy].append(abstained)

    def rates(groups: dict) -> dict:
        return {
            strategy: {
                "observations": len(outcomes),
                "abstentions": sum(outcomes),
                "abstention_rate": sum(outcomes) / len(outcomes),
            }
            for strategy, outcomes in groups.items()
        }

    return {
        "selected_probability_threshold": threshold,
        "by_strategy": rates(by_strategy),
        "by_stratum": {name: rates(groups) for name, groups in by_stratum.items()},
        "paired_cases": dict(outcomes),
    }


def _batch(
    groups: list[dict], attempts: list[dict], jobs: list[dict], pricing: dict | None
) -> dict:
    measurements = defaultdict(list)
    by_group = defaultdict(list)
    answers_by_group = defaultdict(dict)
    for attempt in attempts:
        by_group[attempt["group_id"]].append(attempt)
    for row in jobs:
        if row["status"] == "ok":
            answers_by_group[row["group_id"]].update(row["answers"])

    mode_rounds = {}
    for row in groups:
        group_id = row["group_id"]
        entry = {
            **row,
            **usage_summary(by_group[group_id], pricing),
            "answers": answers_by_group[group_id],
        }
        mode_rounds[row["case_id"], row["round"], row["mode"]] = entry
        measurements[row["mode"]].append(entry)

    summaries = {}
    for mode, records in measurements.items():
        ids = {row["group_id"] for row in records}
        summaries[mode] = {
            "groups_recorded": len(records),
            "groups_ok": sum(row["status"] == "ok" for row in records),
            "planned_calls": sum(row["planned_calls"] for row in records),
            "latency": latency_summary(
                [
                    row["latency_ms"]
                    for row in records
                    if row["status"] == "ok" and row["latency_ms"] is not None
                ]
            ),
            **usage_summary([row for row in attempts if row["group_id"] in ids], pricing),
        }

    differences = {"batch_minus_sequential": [], "batch_minus_parallel": []}
    pairs_by_mode = defaultdict(list)
    for (case_id, trial, mode), batch in mode_rounds.items():
        if mode != "batch" or batch["status"] != "ok":
            continue
        for single_mode in ("sequential", "parallel"):
            single = mode_rounds.get((case_id, trial, single_mode))
            if single is None or single["status"] != "ok":
                continue
            pairs = [
                (batch["answers"][name], single["answers"][name])
                for name in batch["answers"].keys() & single["answers"].keys()
            ]
            pairs_by_mode[single_mode].extend(pairs)
            delta = {
                "case_id": case_id,
                "round": trial,
                "planned_calls": batch["planned_calls"] - single["planned_calls"],
                "attempt_count": batch["attempt_count"] - single["attempt_count"],
                **agreement(pairs),
            }
            for field in ("latency_ms", "input_tokens", "output_tokens", "estimated_cost_usd"):
                count_key = f"{field}_reported_attempts"
                complete = (
                    field not in ("input_tokens", "output_tokens")
                    or all(row[count_key] == row["attempt_count"] for row in (batch, single))
                ) and (
                    field != "estimated_cost_usd"
                    or all(row["estimate_covers_all_attempts"] for row in (batch, single))
                )
                delta[field] = (
                    batch[field] - single[field]
                    if complete and batch[field] is not None and single[field] is not None
                    else None
                )
            differences[f"batch_minus_{single_mode}"].append(delta)

    return {
        "by_mode": summaries,
        "groups": [
            {key: value for key, value in row.items() if key != "answers"}
            for row in mode_rounds.values()
        ],
        "paired_differences": differences,
        "paired_agreement": {
            mode: agreement(pairs_by_mode[mode]) for mode in ("sequential", "parallel")
        },
    }


def summarize(manifest: dict, events: list[dict]) -> dict:
    profile = manifest["profile"]
    pricing = profile.get("pricing")
    jobs: dict[str, dict] = {}
    attempts: dict[tuple[str, int], dict] = {}
    groups = []
    for event in events:
        if event["event"] == "group":
            groups.append(event)
        else:
            jobs[event["job_id"]] = event
            attempts[event["job_id"], event["attempt_count"]] = event

    summaries = {}
    for exp in EXPERIMENTS:
        planned = manifest["plan"]["experiment_requests"][exp]
        if not planned:
            continue
        job_rows = [row for row in jobs.values() if row["experiment_id"] == exp]
        attempt_rows = [row for row in attempts.values() if row["experiment_id"] == exp]
        valid = [row for row in job_rows if row["status"] == "ok"]
        summary = {
            "planned_requests": planned,
            "recorded_jobs": len(job_rows),
            "status_counts": dict(Counter(row["status"] for row in job_rows)),
            "error_categories": dict(
                Counter(row["error_category"] for row in attempt_rows if row.get("error_category"))
            ),
            "retry_attempts": sum(row["attempt_count"] > 1 for row in attempt_rows),
            "latency": latency_summary([row["latency_ms"] for row in valid]),
            **usage_summary(attempt_rows, pricing),
        }
        match exp:
            case "EXP-001":
                summary["contract_cases"] = {
                    row["variant"]: {
                        "status": row["status"],
                        "error_category": row.get("error_category"),
                        "question_types": row["question_types"],
                    }
                    for row in job_rows
                }
            case "EXP-002" | "EXP-003" | "EXP-004":
                baseline = {"EXP-002": None, "EXP-003": "original", "EXP-004": "en-US-1"}[exp]
                summary.update(_routing_comparison(job_rows, baseline))
            case "EXP-005":
                summary.update(_abstention(job_rows, profile["abstention_threshold"]))
            case "EXP-006":
                summary.update(_batch(groups, attempt_rows, job_rows, pricing))
        summaries[exp] = summary

    return {
        "run_id": manifest["run_id"],
        "planned_requests": manifest["plan"]["planned_requests"],
        "terminal_requests": sum(
            row["status"] in {"ok", "error", "interrupted"} for row in jobs.values()
        ),
        "reported_models": sorted(
            {row["reported_model"] for row in jobs.values() if "reported_model" in row}
        ),
        "pricing": pricing,
        **usage_summary(list(attempts.values()), pricing),
        "experiments": summaries,
    }

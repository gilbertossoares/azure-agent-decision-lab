"""Summaries from complete article runs with paired batching comparisons."""

import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from experiments.phase1b.analysis.metrics import latency_summary


def total(rows, key):
    return sum(row[key] for row in rows) if all(row[key] is not None for row in rows) else None


def metrics(rows):
    attempts = [item for row in rows for item in row["calls"]]
    errors = Counter(a["error"] for a in attempts if a["error"])
    correct = sum(r["correct"] for r in rows)
    n = sum(len(r["expected"]) for r in rows)
    cost = total(attempts, "cost_usd")
    result = dict(
        groups=len(rows),
        decisions=n,
        correct=correct,
        accuracy=correct / n,
        failed_decisions=sum(v is None for r in rows for v in r["predictions"].values()),
        errors=dict(errors),
        invalid_responses=errors["response_contract"],
        http_calls=sum(a["http_calls"] for a in attempts),
        calls_by_provider={
            name: sum(a["http_calls"] for a in attempts if a["provider"] == name)
            for name in sorted({a["provider"] for a in attempts})
        },
        input_tokens=total(attempts, "input_tokens"),
        output_tokens=total(attempts, "output_tokens"),
        cost_usd=cost,
        cost_per_correct_usd=cost / correct if correct and cost is not None else None,
        **latency_summary(
            [r["latency_ms"] for r in rows if not any(a["error"] == "budget" for a in r["calls"])]
        ),
    )
    if rows[0]["experiment"] == "c":
        result.update(
            fallback_rate=sum(bool(r["fallback"]) for r in rows) / len(rows),
            policy_violations=sum(r["simulation"]["violation"] for r in rows),
            policy_mismatches=sum(r["simulation"]["policy_mismatch"] for r in rows),
            unsafe_simulations=sum(r["simulation"]["unsafe_simulation"] for r in rows),
            simulated_runs=sum(r["simulation"]["simulated"] for r in rows),
            workflow_success_rate=sum(
                r["predictions"] == r["expected"]
                and r["simulation"]["simulated"] == r["simulation"]["expected_run"]
                and not r["simulation"]["policy_mismatch"]
                for r in rows
            )
            / len(rows),
        )
    return result


def paired(rows):
    reference = {(r["case"], r["round"]): r for r in rows if r["mode"] == "sequential"}
    for row in rows:
        if row["mode"] == "sequential":
            continue
        base = reference[row["case"], row["round"]]
        matches = 0
        distances = []
        for key, value in row["predictions"].items():
            matches += value is not None and base["predictions"][key] == value
            left, right = [
                next(
                    a["answers"][key].get("probabilities")
                    for a in r["calls"]
                    if key in a["answers"]
                )
                for r in (base, row)
            ]
            if left and right:
                distances.append(sum(abs(left[k] - right[k]) for k in left) / 2)
        yield dict(
            case=row["case"],
            round=row["round"],
            mode=row["mode"],
            decisions=len(row["expected"]),
            matches=matches,
            agreement=matches / len(row["expected"]),
            distributions=len(distances),
            mean_total_variation=sum(distances) / len(distances) if distances else None,
        )


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["mode"]].append(row)
        if row["experiment"] != "c":
            groups[row["mode"] + " / " + row["scenario"]].append(row)
    result = {"metrics": {k: metrics(v) for k, v in sorted(groups.items())}}
    if rows[0]["experiment"] == "b":
        result["vs_sequential"] = list(paired(rows))
    return result


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()}
            )


def charts(directory, series):
    from matplotlib.figure import Figure

    for key, title in [
        ("cost_usd", "Estimated USD per group"),
        ("p50_ms", "Median group latency (ms)"),
        ("tokens", "Reported tokens per group"),
    ]:
        fig = Figure(figsize=(9, 7), layout="constrained")
        for axis, (experiment, values) in zip(fig.subplots(3, 1), series.items(), strict=True):
            labels = list(values)
            for i, data in enumerate(values.values()):
                value = data.get(key)
                if key == "tokens":
                    counts = [data["input_tokens"], data["output_tokens"]]
                    value = sum(counts) if None not in counts else None
                if value is None:
                    axis.text(i, 0, "N/A", ha="center")
                else:
                    axis.bar(
                        i, value if key == "p50_ms" else value / data["groups"], color="#126b74"
                    )
            axis.set_xticks(range(len(labels)), labels)
            axis.set_xlim(-0.6, len(labels) - 0.4)
            axis.set_title(experiment.upper())
            axis.set_ylim(bottom=0)
        fig.suptitle(title)
        fig.savefig(directory / f"{key}.png", dpi=150)


def show(value):
    return "N/A" if value is None else f"{value:.8g}"


def consolidate(paths: list[Path], output: Path):
    summaries = {}
    manifests = {}
    for experiment, path in zip("abc", paths, strict=True):
        manifest = json.loads((path / "manifest.json").read_text())
        if manifest["experiment"] != experiment or manifest["status"] != "complete":
            raise ValueError("Expected complete A, B and C runs in that order.")
        raw = (path / "events.jsonl").read_bytes()
        if sha256(raw).hexdigest() != manifest["events_sha256"]:
            raise ValueError("Run event file changed.")
        rows = [json.loads(line) for line in raw.splitlines()]
        if len(rows) != manifest["groups"] or len(
            {(r["case"], r["mode"], r["round"]) for r in rows}
        ) != len(rows):
            raise ValueError("Missing or repeated groups.")
        summaries[experiment] = summarize(rows)
        manifests[experiment] = manifest
    for manifest in manifests.values():
        if manifest["suite_sha256"] != manifests["a"]["suite_sha256"] or any(
            value != manifests["a"]["providers"][key]
            for key, value in manifest["providers"].items()
        ):
            raise ValueError("Suite versions, prices or deployment declarations differ.")
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "summary.json", {"runs": manifests, "results": summaries})
    lines = [
        "# Article Demonstration Suite",
        "",
        "Exploratory synthetic examples with author-defined references. "
        "Results describe these deployments and inputs only. "
        "Failures count against agreement. N/A denotes missing measurements or prices. "
        "Validation calls are excluded. Latency includes client overhead. "
        "Native score is a separate incident-only probe.",
        "",
    ]
    for role, config in manifests["a"]["providers"].items():
        lines.append(f"- {role} · {config['deployment']} · {config['reported_model']}")
    lines.append("")
    series = {}
    for key, result in summaries.items():
        series[key] = {name: data for name, data in result["metrics"].items() if " / " not in name}
        fields = [
            "correct",
            "decisions",
            "accuracy",
            "failed_decisions",
            "invalid_responses",
            "http_calls",
            "input_tokens",
            "output_tokens",
            "p50_ms",
            "p95_ms",
            "cost_usd",
            "cost_per_correct_usd",
        ]
        if key == "c":
            fields += [
                "fallback_rate",
                "workflow_success_rate",
                "policy_violations",
                "policy_mismatches",
                "unsafe_simulations",
            ]
        lines.extend(
            [
                f"## Experiment {key.upper()}",
                "",
                f"Run {manifests[key]['started_utc']} · {manifests[key]['repeats']} round(s)",
                "",
                "| Mode | " + " | ".join(fields) + " |",
                "| --- |" + " ---: |" * len(fields),
            ]
        )
        for name, data in result["metrics"].items():
            lines.append("| " + name + " | " + " | ".join(show(data[f]) for f in fields) + " |")
        lines.append("")
        for mode, data in series[key].items():
            if data["errors"]:
                lines.append(f"- {mode} · {data['errors']}")
        lines.append("")
        if key == "b":
            write_csv(output / "batch-pairs.csv", result["vs_sequential"])
            for mode in ("parallel", "grouped"):
                pairs = [x for x in result["vs_sequential"] if x["mode"] == mode]
                available = sum(x["distributions"] for x in pairs)
                weighted = sum(x["distributions"] * (x["mean_total_variation"] or 0) for x in pairs)
                mean = weighted / available if available else None
                lines.append(
                    f"- {mode} vs sequential · {sum(x['matches'] for x in pairs)}/"
                    f"{sum(x['decisions'] for x in pairs)} matching decisions · "
                    f"mean total variation {show(mean)} over {available} distributions"
                )
            lines.append("")
            lines += [
                "[Paired agreement and total variation against sequential calls](batch-pairs.csv)",
                "",
            ]
        if key == "c":
            for mode, data in series[key].items():
                lines.append(
                    f"- {mode} HTTP calls · "
                    + ", ".join(f"{p} {n}" for p, n in data["calls_by_provider"].items())
                )
            lines.append("")
    charts(output, series)
    lines.extend(
        [
            "![Estimated costs](cost_usd.png)",
            "![Latency](p50_ms.png)",
            "![Tokens](tokens.png)",
            "",
            "[Configuration, failures and measurements](summary.json)",
        ]
    )
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

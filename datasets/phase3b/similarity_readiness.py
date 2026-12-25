"""Local TF-IDF ablation for the two candidate snapshots."""

import json
from collections import Counter, defaultdict

import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from experiments.phase3.schema import Case

from .audit import normalize

EDGES = (0, 0.2, 0.35, 0.5, 0.65, 0.8, 0.88, 0.96, 1.000001)
CHANNELS = (
    "serialized_state",
    "state_values",
    "decision_question",
    "user_question",
    "retrieved_documents",
    "semantic_fields",
    "workflow_text",
)


def _texts(case: Case) -> dict[str, str | None]:
    state = case.state
    documents = state.get("retrieved_documents") or state.get("local_material")
    question = state.get("user_question")
    if case.scenario == "adaptive_rag":
        combined = (question, documents) if question else (state.get("observation"), documents)
    else:
        combined = (state.get("context"), state.get("observation"))
    workflow = (state.get("conversation_context"), state.get("retrieval_attempts"))
    return {
        "serialized_state": json.dumps(state, sort_keys=True, ensure_ascii=False),
        "state_values": "\n".join(value for _, value in sorted(state.items())),
        "decision_question": case.question,
        "user_question": question,
        "retrieved_documents": documents,
        "semantic_fields": "\n".join(value for value in combined if value) or None,
        "workflow_text": "\n".join(value for value in workflow if value) or None,
    }


def _distribution(scores: list[float]) -> dict:
    if not scores:
        return {"eligible_pairs": 0, "at_least_0_50": 0, "at_least_0_88": 0}
    values = np.clip(scores, 0, 1)
    counts, _ = np.histogram(values, bins=EDGES)
    return {
        "eligible_pairs": len(scores),
        "at_least_0_50": int((values >= 0.50).sum()),
        "at_least_0_88": int((values >= 0.88).sum()),
        "histogram": counts.tolist(),
        "p50": round(float(np.quantile(values, 0.50)), 6),
        "p90": round(float(np.quantile(values, 0.90)), 6),
        "p99": round(float(np.quantile(values, 0.99)), 6),
        "max": round(float(values.max()), 6),
    }


def compare(
    before: list[Case],
    after: list[Case],
    assignments: dict[str, str],
    old_audit: dict,
    new_audit: dict,
    *,
    queue_limit: int = 40,
) -> dict:
    left, right = ({row.case_id: row for row in data} for data in (before, after))
    if left.keys() != right.keys() or left.keys() != assignments.keys():
        raise ValueError("Similarity ablation needs the same cases and fixed partition IDs.")
    ids = sorted(left)
    pair_ids = [
        (i, j)
        for i, x in enumerate(ids)
        for j, y in enumerate(ids[i + 1 :], start=i + 1)
        if left[x].scenario == left[y].scenario
        and left[x].language == left[y].language
        and left[x].semantic_family_id != left[y].semantic_family_id
        and assignments[x] != assignments[y]
    ]
    sizes = len(ids)
    before_text = [_texts(left[key]) for key in ids]
    after_text = [_texts(right[key]) for key in ids]
    diagnostics = {}
    channel_by_pair: dict[tuple[int, int], dict[str, float]] = defaultdict(dict)
    for channel in CHANNELS:
        raw = [row[channel] for row in before_text + after_text]
        texts = [normalize(text) if text else "" for text in raw]
        if not any(texts):
            continue
        vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), sublinear_tf=True)
        vectors = vectorizer.fit_transform(texts)
        diagnostics[channel] = {}
        for version, source, offset in (("0.1.0", left, 0), ("0.2.0", right, sizes)):
            scores = cosine_similarity(vectors[offset : offset + sizes])
            by_scenario = defaultdict(list)
            for i, j in pair_ids:
                if not texts[i + offset] or not texts[j + offset]:
                    continue
                score = float(scores[i, j])
                by_scenario[source[ids[i]].scenario].append(score)
                if version == "0.2.0":
                    channel_by_pair[i, j][channel] = round(score, 6)
            diagnostics[channel][version] = {
                "all": _distribution(
                    [score for values in by_scenario.values() for score in values]
                ),
                "scenarios": {
                    key: _distribution(values) for key, values in sorted(by_scenario.items())
                },
            }

    ranked = []
    for (i, j), scores in channel_by_pair.items():
        combined = scores.get("semantic_fields", 0)
        docs = scores.get("retrieved_documents", 0)
        if max(combined, docs, scores.get("state_values", 0)) < 0.5:
            continue
        left_case, right_case = right[ids[i]], right[ids[j]]
        disjoint = not (
            {left_case.expected_label, *left_case.acceptable_labels}
            & {right_case.expected_label, *right_case.acceptable_labels}
        )
        key = (max(combined, docs), disjoint, scores.get("state_values", 0))
        ranked.append(
            (
                key,
                {
                    "left": ids[i],
                    "right": ids[j],
                    "scenario": left_case.scenario,
                    "language": left_case.language,
                    "scores": scores,
                    "disjoint_candidate_labels": disjoint,
                    "partitions": [assignments[ids[i]], assignments[ids[j]]],
                    "families": [left_case.semantic_family_id, right_case.semantic_family_id],
                },
            )
        )
    ranked.sort(
        key=lambda item: (
            -item[0][0],
            -int(item[0][1]),
            -item[0][2],
            item[1]["left"],
            item[1]["right"],
        )
    )

    def historical_counts(audit: dict) -> dict:
        return dict(
            sorted(
                Counter(
                    right[pair["left"]].scenario
                    for pair in audit["pairs"]
                    if "cross_partition" in pair["flags"]
                ).items()
            )
        )

    return {
        "status": "lexical_screening_only",
        "configuration": {
            "engine": "character TF-IDF cosine",
            "ngram_range": [3, 5],
            "sklearn": sklearn.__version__,
            "vocabulary": "joint over snapshots within each channel",
            "pairs": (
                "same scenario and language, different families and original preview partitions"
            ),
            "histogram_edges": EDGES,
            "missing_channels": "unavailable rows excluded, not assigned zeros",
            "queue_rule": (
                "semantic/document score, disjoint proposed labels, then state-values score"
            ),
        },
        "original_audit_cross_partition_counts": {
            "0.1.0": historical_counts(old_audit),
            "0.2.0": historical_counts(new_audit),
        },
        "channels": diagnostics,
        "prioritized_pairs": [item for _, item in ranked[:queue_limit]],
        "open_historical_issue_ids": [
            item["id"] for item in new_audit["issues"] if item.get("historical_pair_count")
        ],
    }

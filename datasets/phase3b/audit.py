"""Reproducible, offline candidate audit and similarity screening."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from experiments.phase3.dataset import coverage, digest, fingerprint, split_coverage
from experiments.phase3.schema import Case


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _groups(cases, key):
    groups = defaultdict(list)
    for case in cases:
        groups[key(case)].append(case)
    return groups


@dataclass(frozen=True)
class AuditConfig:
    lexical_threshold: float = 0.50
    close_threshold: float = 0.88
    blocker_threshold: float = 0.96
    embedding_threshold: float = 0.93

    def __post_init__(self):
        if not 0 < self.lexical_threshold <= self.close_threshold <= self.blocker_threshold <= 1:
            raise ValueError("Thresholds must increase from screening to close to blocker.")
        if not 0 < self.embedding_threshold <= 1:
            raise ValueError("Embedding threshold must be in (0, 1].")


def assignments_for(cases: list[Case], preview: dict, candidate_hash: str) -> dict[str, str]:
    if preview["status"] != "candidate_preview" or preview["candidates_sha256"] != candidate_hash:
        raise ValueError("Candidate file and preview do not match.")
    parts = preview["assignments"]
    if set(parts) != {"development", "calibration", "held-out"}:
        raise ValueError("Unexpected preview partition names.")
    pairs = [(case_id, split) for split, ids in parts.items() for case_id in ids]
    assignments = dict(pairs)
    if len(pairs) != len(cases) or set(assignments) != {case.case_id for case in cases}:
        raise ValueError("Preview must cover every candidate exactly once.")
    return assignments


def _input(case: Case) -> str:
    return "\n".join(value for _, value in sorted(case.state.items()))


def _cue(case: Case) -> str:
    return case.state.get("observation", _input(case))


def _exact(case: Case) -> str:
    return json.dumps(case.request().model_dump(mode="json"), sort_keys=True, ensure_ascii=False)


def _lexical(texts: list[str]) -> np.ndarray:
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), sublinear_tf=True)
    try:
        return cosine_similarity(vectorizer.fit_transform(texts))
    except ValueError as exc:
        if "empty vocabulary" not in str(exc):
            raise
        return np.zeros((len(texts), len(texts)))


def _embeddings(path: Path, cases: list[Case], candidate_hash: str) -> tuple[np.ndarray, dict]:
    with np.load(path, allow_pickle=False) as bundle:
        ids = bundle["case_ids"].tolist()
        vectors = bundle["embeddings"]
        model = bundle["model"].item()
        dataset_hash = bundle["dataset_sha256"].item()
    if (
        not isinstance(ids, list)
        or len(set(ids)) != len(ids)
        or set(ids) != {c.case_id for c in cases}
    ):
        raise ValueError("Embedding file must cover every candidate exactly once.")
    if (
        not isinstance(model, str)
        or not model.strip()
        or dataset_hash != candidate_hash
        or vectors.ndim != 2
        or vectors.shape[0] != len(ids)
        or not np.isfinite(vectors).all()
        or not np.all(np.linalg.norm(vectors, axis=1) > 0)
    ):
        raise ValueError("Invalid embedding model metadata, dataset hash, or vectors.")
    index = {case_id: position for position, case_id in enumerate(ids)}
    ordered = vectors[[index[case.case_id] for case in cases]]
    return cosine_similarity(ordered), {"model": model, "file_sha256": digest(path.read_bytes())}


def _case_flags(case: Case) -> list[str]:
    flags = []
    if case.difficulty in {"ambiguous", "insufficient", "out_of_domain", "perturbed"}:
        flags.append(case.difficulty)
    if case.acceptable_labels:
        flags.append("multiple_defensible_labels")
    if case.risk_category == "high" or case.expected_label == "risk":
        flags.append("high_risk")
    text = normalize(_input(case))
    if re.search(r"(?<!\w)" + re.escape(case.expected_label) + r"(?!\w)", text):
        flags.append("canonical_id_literal")
    if {"background", "formatting_note", "local_material"} & case.state.keys():
        flags.append("template_field_signal")
    return flags


def build_audit(
    cases: list[Case],
    assignments: dict[str, str],
    *,
    candidate_hash: str,
    preview_hash: str,
    config: AuditConfig = AuditConfig(),
    embeddings_path: Path | None = None,
) -> dict:
    if not cases:
        raise ValueError("Audit requires at least one candidate.")
    cases = sorted(cases, key=lambda row: row.case_id)
    observed = {case.case_id for case in cases}
    if len(observed) != len(cases) or observed != assignments.keys():
        raise ValueError("Audit requires unique IDs and complete partition assignments.")
    states = [normalize(_input(case)) for case in cases]
    cues = [normalize(_cue(case)) for case in cases]
    lexical = _lexical(states)
    cue_scores = _lexical(cues)
    embeddings, embedding_info = (
        _embeddings(embeddings_path, cases, candidate_hash) if embeddings_path else (None, None)
    )
    exact = [_exact(case) for case in cases]
    normalized = [fingerprint(case) for case in cases]
    pairs = []
    family_queue = {}
    for i, left in enumerate(cases):
        for j in range(i + 1, len(cases)):
            right = cases[j]
            identical, equal = exact[i] == exact[j], normalized[i] == normalized[j]
            same_task = left.scenario == right.scenario
            same_language = left.language == right.language
            lexical_score = (
                max(lexical[i, j], cue_scores[i, j]) if same_task and same_language else 0
            )
            semantic_score = embeddings[i, j] if embeddings is not None and same_task else None
            near_embedding = (
                semantic_score is not None and semantic_score >= config.embedding_threshold
            )
            if not (
                identical or equal or lexical_score >= config.lexical_threshold or near_embedding
            ):
                continue
            cross_family = left.semantic_family_id != right.semantic_family_id
            cross_split = assignments[left.case_id] != assignments[right.case_id]
            contradictory = not (
                {left.expected_label, *left.acceptable_labels}
                & {right.expected_label, *right.acceptable_labels}
            )
            flags = []
            if identical:
                flags.append("exact")
            if equal:
                flags.append("normalized_exact")
            if lexical_score >= config.lexical_threshold:
                flags.append("lexical_screen")
            if lexical_score >= config.close_threshold:
                flags.append("lexical_near")
            if near_embedding:
                flags.append("embedding_near")
            if cross_family:
                flags.append("cross_family")
            if cross_split:
                flags.append("cross_partition")
            if contradictory and same_task:
                flags.append("disjoint_label_sets")
            pair = {
                "left": left.case_id,
                "right": right.case_id,
                "flags": flags,
                "lexical": round(float(lexical_score), 6),
                "embedding": round(float(semantic_score), 6)
                if semantic_score is not None
                else None,
            }
            pairs.append(pair)
            if cross_family or contradictory or equal:
                families = tuple(sorted((left.semantic_family_id, right.semantic_family_id)))
                issue = family_queue.setdefault(
                    families,
                    {
                        "id": "pair-" + digest("|".join(families).encode())[:16],
                        "families": list(dict.fromkeys(families)),
                        "count": 0,
                        "priority": "review",
                        "flags": set(),
                        "example": pair,
                    },
                )
                issue["count"] += 1
                issue["flags"].update(flags)
                if equal or (
                    cross_split and (lexical_score >= config.blocker_threshold or near_embedding)
                ):
                    issue["priority"] = "blocker"
                    issue["example"] = pair
    families = _groups(cases, lambda case: case.semantic_family_id)
    for family, rows in families.items():
        by_split = {assignments[row.case_id]: row.case_id for row in rows}
        if len(by_split) > 1:
            left, right = list(by_split.values())[:2]
            issue = family_queue.setdefault(
                (family, family),
                {
                    "id": "pair-" + digest(f"{family}|{family}".encode())[:16],
                    "families": [family],
                    "count": 0,
                    "flags": set(),
                    "example": {"left": left, "right": right},
                },
            )
            issue["priority"] = "blocker"
            issue["flags"].update(("declared_family_split", "cross_partition"))
    issues = [
        {**issue, "flags": sorted(issue["flags"])} for _, issue in sorted(family_queue.items())
    ]
    case_flags = {case.case_id: flags for case in cases if (flags := _case_flags(case))}
    language = _groups(cases, lambda case: case.language)
    return {
        "schema": 1,
        "candidate_sha256": candidate_hash,
        "preview_sha256": preview_hash,
        "configuration": {
            "tfidf": "NFKC/casefold/whitespace, character 3–5 grams, sublinear term frequency",
            "channels": ["state_values", "observation_or_state_fallback"],
            "cosine_threshold": config.lexical_threshold,
            "close_threshold": config.close_threshold,
            "blocker_threshold": config.blocker_threshold,
            "embedding_threshold": config.embedding_threshold,
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "embeddings": embedding_info,
        },
        "coverage": coverage(cases),
        "split_coverage": split_coverage(
            {
                name: [case for case in cases if assignments[case.case_id] == name]
                for name in ("development", "calibration", "held-out")
            }
        ),
        "families": {
            family: {
                "cases": len(rows),
                "scenario": rows[0].scenario,
                "languages": dict(Counter(row.language for row in rows)),
                "labels": dict(Counter(row.expected_label for row in rows)),
                "variants": dict(Counter(row.variant_kind for row in rows)),
                "distinct_cues_by_language": {
                    lang: len({normalize(_cue(row)) for row in rows if row.language == lang})
                    for lang in sorted({row.language for row in rows})
                },
                "partitions": sorted({assignments[row.case_id] for row in rows}),
            }
            for family, rows in sorted(families.items())
        },
        "language": {
            lang: {
                "cases": len(rows),
                "declared_typos": sum(row.variant_kind == "typo" for row in rows),
                "repeated_spaces": sum(bool(re.search(r" {2,}", _input(row))) for row in rows),
                "non_nfc": sum(
                    _input(row) != unicodedata.normalize("NFC", _input(row)) for row in rows
                ),
                "pending_human_language_validation": len(rows),
            }
            for lang, rows in sorted(language.items())
        },
        "expected_abstention": dict(
            Counter(row.abstention_reason for row in cases if row.expected_abstention)
        ),
        "multiple_defensible_labels": sum(bool(row.acceptable_labels) for row in cases),
        "case_flags": case_flags,
        "pair_counts": dict(Counter(flag for pair in pairs for flag in pair["flags"])),
        "pairs": pairs,
        "issues": issues,
    }

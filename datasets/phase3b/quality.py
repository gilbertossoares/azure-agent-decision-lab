"""Inspect candidate input signals without evaluating any decision provider."""

import re
from collections import Counter, defaultdict
from statistics import median

from experiments.phase3.schema import Case

from .audit import normalize
from .release import RESERVED, input_record

METADATA_KEYS = RESERVED | {
    "candidate_label",
    "gold_label",
    "ground_truth",
    "reference_answer",
    "review_notes",
}
META_TEXT = re.compile(r"\b(candidate label|label hint|gold label|rótulo antigo|gabarito)\b")


def _length(values: list[int]) -> dict:
    ordered = sorted(values)
    return {
        "min": ordered[0],
        "median": median(ordered),
        "p90": ordered[(len(ordered) - 1) * 9 // 10],
        "max": ordered[-1],
    }


def _terms(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", normalize(text))
    return {
        " ".join(words[index : index + size])
        for size in (1, 2, 3)
        for index in range(len(words) - size + 1)
    }


def diagnose(cases: list[Case], *, minimum_term_cases: int = 5, top_terms: int = 20) -> dict:
    strata: dict[str, list[Case]] = defaultdict(list)
    for case in cases:
        strata[case.scenario].append(case)

    reports = {}
    reserved_hits = []
    literal_hits = []
    meta_text_hits = []
    for scenario, group in sorted(strata.items()):
        labels = Counter(case.expected_label for case in group)
        shapes: dict[tuple, Counter] = defaultdict(Counter)
        fields: dict[str, Counter] = defaultdict(Counter)
        metadata_prefix: dict[str, Counter] = defaultdict(Counter)
        cues: dict[str, list[Case]] = defaultdict(list)
        lengths: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
        term_totals: dict[str, Counter] = defaultdict(Counter)
        language_totals = Counter((case.language, case.expected_label) for case in group)
        for case in group:
            label = case.expected_label
            shapes[tuple(sorted(case.state))][label] += 1
            for field, value in case.state.items():
                fields[field][label] += 1
                if field in {"background", "formatting_note", "local_material"}:
                    metadata_prefix[f"{field}: {normalize(value)}"][label] += 1
            if METADATA_KEYS & case.state.keys():
                reserved_hits.append(case.case_id)
            else:
                input_record(case)
            state_text = " ".join(case.state.values())
            if META_TEXT.search(normalize(state_text)):
                meta_text_hits.append(case.case_id)
            if re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", normalize(state_text)):
                literal_hits.append({"case_id": case.case_id, "label": label})
            if cue := case.state.get("observation") or case.state.get("retrieved_documents"):
                cues[normalize(cue)].append(case)
            for measure, text in (
                ("state", state_text),
                ("documents", case.state.get("retrieved_documents")),
            ):
                if text is not None:
                    lengths[label][f"{measure}_characters"].append(len(text))
                    lengths[label][f"{measure}_words"].append(len(text.split()))
            for term in _terms(state_text):
                term_totals[case.language, term][label] += 1

        associations = defaultdict(list)
        for (language, term), counts in term_totals.items():
            if sum(counts.values()) < minimum_term_cases:
                continue
            language_total = sum(n for (key, _), n in language_totals.items() if key == language)
            for label, count in counts.items():
                class_total = language_totals[language, label]
                if count < minimum_term_cases:
                    continue
                precision = count / sum(counts.values())
                lift = precision * language_total / class_total
                if precision >= 0.8 and lift > 1:
                    associations[language].append(
                        {
                            "term": term,
                            "label": label,
                            "case_support": count,
                            "class_coverage": round(count / class_total, 6),
                            "purity": round(precision, 6),
                            "lift": round(lift, 6),
                        }
                    )

        def report_counts(counts: Counter, labels: Counter = labels) -> dict:
            return {
                "counts": {label: counts.get(label, 0) for label in sorted(labels)},
                "classes_present": sorted(counts),
                "exclusive_class": next(iter(counts)) if len(counts) == 1 else None,
            }

        reused = [
            {
                "case_ids": sorted(case.case_id for case in rows),
                "families": sorted({case.semantic_family_id for case in rows}),
                "classes": sorted({case.expected_label for case in rows}),
            }
            for rows in cues.values()
            if len(rows) > 1
        ]
        reports[scenario] = {
            "class_sizes": dict(sorted(labels.items())),
            "presence_by_field": {
                name: report_counts(counts) for name, counts in sorted(fields.items())
            },
            "field_layouts": [
                {"fields": list(names), **report_counts(counts)}
                for names, counts in sorted(shapes.items())
            ],
            "annotation_like_template_fragments": {
                name: report_counts(counts) for name, counts in sorted(metadata_prefix.items())
            },
            "lengths_by_class": {
                label: {name: _length(values) for name, values in sorted(measures.items())}
                for label, measures in sorted(lengths.items())
            },
            "top_associations_by_language": {
                language: sorted(
                    rows,
                    key=lambda row: (
                        -row["lift"],
                        -row["case_support"],
                        row["term"],
                        row["label"],
                    ),
                )[:top_terms]
                for language, rows in sorted(associations.items())
            },
            "reused_decisive_text_groups": sorted(reused, key=lambda row: row["case_ids"]),
            "reused_decisive_text_cases": sum(len(row["case_ids"]) for row in reused),
        }
    return {
        "purpose": "candidate quality diagnostics only",
        "configuration": {
            "minimum_term_cases": minimum_term_cases,
            "top_terms_per_language": top_terms,
            "ngrams": [1, 2, 3],
            "minimum_purity": 0.8,
            "length_unit": ["words", "characters"],
            "reused_text": (
                "normalized observation or retrieved documents; a proxy for decisive evidence"
            ),
        },
        "reserved_state_keys_cases": sorted(reserved_hits),
        "annotation_like_text_cases": sorted(meta_text_hits),
        "canonical_label_literal_matches": sorted(literal_hits, key=lambda row: row["case_id"]),
        "scenarios": reports,
    }

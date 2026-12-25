"""Paths for the Phase 3B offline tools."""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "candidates" / "phase3-v0.1.0.jsonl"
PREVIEW = ROOT / "partitions" / "candidate-preview.json"
AUDIT = ROOT / "audits" / "phase3b.json"
STUDIO_JOURNAL = ROOT / "reviewed" / "studio-events.jsonl"
LEGACY_JOURNAL = ROOT / "reviewed" / "reviews.jsonl"
GUIDELINES = ROOT / "guidelines" / "annotation-phase3b.md"
GUIDELINES_VERSION = "1.1.0"


@dataclass(frozen=True)
class DatasetFiles:
    candidates: Path
    preview: Path
    audit: Path
    journal: Path
    legacy: Path | None
    subset: Path | None


def dataset_files(version: str) -> DatasetFiles:
    if version == "0.1.0":
        return DatasetFiles(CANDIDATES, PREVIEW, AUDIT, STUDIO_JOURNAL, LEGACY_JOURNAL, None)
    if version == "0.2.0":
        return DatasetFiles(
            ROOT / "candidates" / "phase3-v0.2.0.jsonl",
            ROOT / "partitions" / "candidate-preview-v0.2.0.json",
            ROOT / "audits" / "phase3b-v0.2.0.json",
            ROOT / "reviewed" / "studio-events-v0.2.0.jsonl",
            None,
            ROOT / "partitions" / "review-subset-v0.2.0.json",
        )
    raise ValueError("Choose candidate version 0.1.0 or 0.2.0.")

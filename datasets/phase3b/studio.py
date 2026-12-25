"""Local-only FastAPI application for Phase 3B human review."""

import csv
import io
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from experiments.phase3.schema import Identifier

from . import config
from .readiness import validate_pilot
from .review import ReviewStore, Snapshot, Submission
from .risk import StudioAnnotation
from .subset import validate_subset

Scope = Literal["all", "subset", "pilot"]

STATIC = Path(__file__).with_name("static")
PRIORITY = {
    "ambiguous",
    "insufficient",
    "out_of_domain",
    "perturbed",
    "multiple_defensible_labels",
    "high_risk",
}


def create_app(
    store: ReviewStore | None = None,
    subset_manifest: dict | None = None,
    pilot_manifest: dict | None = None,
) -> FastAPI:
    app = FastAPI(title="Dataset Review Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    if store is None:
        version_setting = os.environ.get("PHASE3B_CANDIDATE_VERSION", "0.2.0")
        plan = os.environ.get("PHASE3B_REVIEW_PLAN", "original")
        files = config.dataset_files(version_setting)
        preview, audit, journal, subset_path = (
            files.preview,
            files.audit,
            files.journal,
            files.subset,
        )
        if plan == "readiness" and version_setting == "0.2.0":
            partitions = config.ROOT / "partitions"
            preview = partitions / "readiness-preview-v0.2.0.json"
            audit = config.ROOT / "audits" / "readiness-studio-v0.2.0.json"
            journal = config.ROOT / "reviewed" / "studio-events-v0.2.0-readiness.jsonl"
            subset_path = partitions / "readiness-subset-v0.2.0.json"
            pilot_manifest = json.loads(
                (partitions / "readiness-review-queue-v0.2.0.json").read_bytes()
            )
        elif plan != "original":
            raise ValueError("Use the original plan, or readiness with candidate version 0.2.0.")
        store = ReviewStore(
            files.candidates,
            preview,
            Path(os.environ.get("PHASE3B_AUDIT", audit)),
            Path(os.environ.get("PHASE3B_JOURNAL", journal)),
            files.legacy,
        )
        if subset_path:
            subset_manifest = json.loads(subset_path.read_bytes())
    version = next(iter(store.cases.values())).dataset_version
    subset = (
        validate_subset(
            subset_manifest,
            store.assignments,
            candidate_sha256=store.candidate_hash,
            preview_sha256=store.preview_hash,
        )
        if subset_manifest is not None
        else None
    )

    pilot = (
        validate_pilot(
            pilot_manifest, store.cases, store.assignments, store.candidate_hash, store.preview_hash
        )
        if pilot_manifest is not None
        else ()
    )
    pilot_positions = {case_id: index for index, case_id in enumerate(pilot)}

    def in_scope(case_id: str, scope: Scope) -> bool:
        if scope == "pilot":
            return case_id in pilot_positions
        return scope == "all" or (subset is not None and case_id in subset)

    issue_pairs: dict[tuple[str, ...], set[str]] = {}
    for pair in [*store.audit["pairs"], *store.audit.get("historical_pairs", [])]:
        endpoints = (pair["left"], pair["right"])
        groups = tuple(sorted({store.cases[key].semantic_family_id for key in endpoints}))
        issue_pairs.setdefault(groups, set()).update(endpoints)

    def scoped_progress(snapshot: Snapshot, scope: Scope) -> dict:
        keys = {key for key in store.cases if in_scope(key, scope)}
        pending = sum(
            issue["id"] not in snapshot.resolutions
            for issue in store.issues.values()
            if issue_examples(issue) & keys
        )
        return {
            **store.progress(snapshot, keys),
            "audit_pending": pending,
            "scope": scope,
            "review_plan": "readiness" if pilot else "original",
            "dataset_total": len(store.cases),
        }

    def issue_examples(issue: dict) -> set[str]:
        examples = issue_pairs.get(tuple(sorted(issue["families"])), set())
        return examples | {issue["example"]["left"], issue["example"]["right"]}

    def require_member(case_id: str, scope: Scope) -> None:
        if case_id not in store.cases or not in_scope(case_id, scope):
            raise HTTPException(404, "Case unavailable in the selected scope.")

    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method == "POST" and origin not in (None, f"http://{request.headers['host']}"):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @app.get("/")
    def index(scope: Scope = "all"):
        if scope == "pilot" and not pilot:
            raise HTTPException(
                409, "Pilot unavailable. Start v0.2.0 with PHASE3B_REVIEW_PLAN=readiness."
            )
        if scope == "subset" and subset is None:
            raise HTTPException(409, "Subset unavailable for this dataset.")
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace('data-scope="all"', f'data-scope="{scope}"'))

    @app.get("/api/progress")
    def progress(
        reviewer: Annotated[Identifier, Query()] = "local",
        scope: Scope = "all",
    ):
        snapshot = store.snapshot()
        resume = next(
            (
                event.subject
                for event in reversed(snapshot.events)
                if event.reviewer == reviewer
                and event.subject in store.cases
                and in_scope(event.subject, scope)
            ),
            None,
        )
        return {
            **scoped_progress(snapshot, scope),
            "resume": resume,
            "candidate_version": version,
            "subset_available": subset is not None,
            "subset_cases": len(subset or []),
            "pilot_cases": len(pilot),
        }

    @app.get("/api/cases")
    def cases(
        scenario: str = "",
        language: str = "",
        difficulty: str = "",
        status: str = "",
        family: str = "",
        queue: str = "",
        scope: Scope = "all",
    ):
        snapshot = store.snapshot()
        rows = []
        for key, case in store.cases.items():
            if not in_scope(key, scope):
                continue
            current = snapshot.status(key)
            if any(
                selected and observed != selected
                for selected, observed in (
                    (scenario, case.scenario),
                    (language, case.language),
                    (difficulty, case.difficulty),
                    (status, current),
                    (family, case.semantic_family_id),
                )
            ):
                continue
            flagged = store.audit["case_flags"].get(key, [])
            if queue == "priority" and (
                current in {"reviewed", "adjudicated", "rejected"}
                or not PRIORITY.intersection(flagged)
            ):
                continue
            if queue == "conflicts" and current not in {"conflict", "invalid", "referred"}:
                continue
            if queue == "quality" and not flagged:
                continue
            rows.append(
                {
                    "case_id": key,
                    "family": case.semantic_family_id,
                    "scenario": case.scenario,
                    "language": case.language,
                    "status": current,
                }
            )
        if scope == "pilot":
            rows.sort(key=lambda row: pilot_positions[row["case_id"]])
        return {"rows": rows, "families": sorted({row["family"] for row in rows})}

    @app.get("/api/cases/{case_id}")
    def case_detail(case_id: str, scope: Scope = "all"):
        require_member(case_id, scope)
        return store.blind(case_id)

    @app.get("/api/cases/{case_id}/comparison")
    def comparison(case_id: str, reviewer: Annotated[Identifier, Query()], scope: Scope = "all"):
        require_member(case_id, scope)
        try:
            return store.comparison(case_id, reviewer, store.snapshot())
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, "Unknown case.") from exc

    @app.get("/api/issues")
    def issues(scope: Scope = "all"):
        snapshot = store.snapshot()
        rows = []
        for issue in store.issues.values():
            examples = issue_examples(issue)
            selected = sorted(key for key in examples if in_scope(key, scope))
            if not selected:
                continue
            rows.append(
                {
                    "id": issue["id"],
                    "families": issue["families"],
                    "priority": issue["priority"],
                    "count": issue["count"],
                    "examples": selected,
                    "historical_pair_count": issue.get("historical_pair_count", 0),
                    "resolved": issue["id"] in snapshot.resolutions,
                }
            )
        return sorted(rows, key=lambda row: (not row["historical_pair_count"], row["id"]))

    @app.post("/api/events", status_code=201)
    def record(submission: Submission, scope: Scope = "all"):
        if submission.kind != "resolve_issue":
            require_member(submission.subject, scope)
        elif scope != "all":
            issue = store.issues.get(submission.subject)
            if not issue or not any(in_scope(key, scope) for key in issue_examples(issue)):
                raise HTTPException(404, "Issue unavailable in the selected scope.")
        try:
            snapshot = store.append(submission)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"status": snapshot.status(submission.subject), **scoped_progress(snapshot, scope)}

    @app.get("/api/export/{file_format}")
    def export(file_format: str, reviewer: Annotated[Identifier, Query()], scope: Scope = "all"):
        snapshot = store.snapshot()
        if file_format == "legacy":
            if any(
                vote.reviewer == reviewer
                and in_scope(vote.case_id, scope)
                and vote.case_id not in snapshot.rejected
                and isinstance(vote.annotation, StudioAnnotation)
                and vote.annotation.risk_category in {"insufficient_evidence", "not_applicable"}
                for vote in snapshot.votes
            ):
                raise HTTPException(409, "Use Studio JSONL for the expanded risk categories.")
            rows = [
                vote.model_dump(
                    mode="json", exclude={"annotation": {"risk_rationale", "risk_rubric_version"}}
                )
                for vote in snapshot.votes
                if vote.reviewer == reviewer
                and vote.case_id not in snapshot.rejected
                and in_scope(vote.case_id, scope)
            ]
        else:
            rows = [
                event.model_dump(mode="json")
                for event in snapshot.events
                if event.reviewer == reviewer and in_scope(event.subject, scope)
            ]
        if file_format in {"legacy", "jsonl"}:
            data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
            extension, media_type = "jsonl", "application/x-ndjson"
        elif file_format == "csv":
            buffer = io.StringIO()
            writer = csv.DictWriter(
                buffer,
                fieldnames=list(Submission.model_fields)
                + [
                    "timestamp_utc",
                    "source_sha256",
                ],
            )
            writer.writeheader()
            writer.writerows(
                {
                    key: (
                        json.dumps(value, ensure_ascii=False)
                        if isinstance(value, (dict, list))
                        else "'" + value
                        if isinstance(value, str)
                        and value.lstrip().startswith(("=", "+", "-", "@"))
                        else value
                    )
                    for key, value in row.items()
                }
                for row in rows
            )
            data, extension, media_type = buffer.getvalue(), "csv", "text/csv"
        else:
            raise HTTPException(404, "Unsupported export.")
        return Response(
            data,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="review-{file_format}.{extension}"'
            },
        )

    return app

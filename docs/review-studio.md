# Dataset Review Studio

Start the local administrative app from the repository root and open http://127.0.0.1:8765.

```bash
python -m pip install -e '.[review]'
python -m uvicorn datasets.phase3b.studio:create_app --factory --host 127.0.0.1 --port 8765
```

Use a trusted local workspace and keep the server bound to loopback. Aliases record attribution. They are not authenticated accounts. All app assets and state are local.

1. Enter a stable reviewer alias. Select a family or filter by scenario, language, difficulty, and status. Priority review brings difficult and high-risk cases forward. Resume checks the saved cursor against the visible cases and finds a pending candidate within the active filters.
2. Review the state, question, and option criteria. Select your class, alternatives, risk level, evidence, and rationale. Confirm the action personally. The proposal and its rationale stay hidden until your first independent annotation is recorded.
3. Inspect the comparison and original history. Correct a vote by appending a new entry with a reason. Request a second review when needed. Adjudication requires a recorded disagreement. Flag invalid cases or record a reasoned rejection from the conflict queue.
4. Inspect both examples in each similarity issue. Record a disposition with an explanation. Use the family-link action to record relationships missed by screening. Release preparation can group related families together while preserving the original preview.
5. Export JSONL or CSV history for the reviewer and active scope and the progress report. The Phase 3-compatible export uses ReviewEvent JSONL for existing tools such as datasets.scripts.manage review-status with a selected journal. Keep one source of truth per vote.

New actions append to datasets/reviewed/studio-events.jsonl. Existing manual reviews in datasets/reviewed/reviews.jsonl are read alongside them. Set PHASE3B_JOURNAL for a separate private journal or PHASE3B_AUDIT for a matching audit. Hashes bind events to their source and prevent silent reuse after source changes. [Annotation supplement](../datasets/guidelines/annotation-phase3b.md) · [Readiness checklist](experimental-readiness.md)

## Corrective candidate v0.2.0

The Studio now opens v0.2.0 by default, with 600 corrected-version candidates and a separate, empty journal. Use **Dataset scope** to switch between **All candidates (600)** and **Reduced review subset (240)**. The subset changes the queue, not the case content, review status, or partition. Each annotation still covers a single record. Historical issues display their original v0.1.0 pair count and case IDs; the [pair dossier](../datasets/audits/historical-similarity-v0.2.0.json) retains their original states separately from the blind form.

To review the archived version in its own journal, start the app with:

```bash
PHASE3B_CANDIDATE_VERSION=0.1.0 python -m uvicorn datasets.phase3b.studio:create_app \
  --factory --host 127.0.0.1 --port 8765
```

v0.2.0 writes to datasets/reviewed/studio-events-v0.2.0.jsonl and does not import old votes. Record dispositions after a real review. See the [corrective audit](dataset-audit-phase3b-corrective.md).

## Readiness pilot

Select the v0.2.0 readiness proposal explicitly from the repository root.

```bash
PHASE3B_CANDIDATE_VERSION=0.2.0 PHASE3B_REVIEW_PLAN=readiness \
  python -m uvicorn datasets.phase3b.studio:create_app --factory --host 127.0.0.1 --port 8765
```

Open the [initial review queue](http://127.0.0.1:8765/?scope=pilot) or select **Initial review queue (20)** under **Dataset scope**. Each case belongs to development, and the usual independent annotation requirement applies. The readiness plan writes to its own journal at `datasets/reviewed/studio-events-v0.2.0-readiness.jsonl` after a reviewer submits an action. The full candidate and reduced subset views are also available with this proposed partition. [Readiness analysis and coverage](phase3b-readiness-adjustment.md)


The sticky bar identifies the dataset, plan, scope, reviewer, case, scenario, language, and progress. Confirm **pilot** and **20** before starting. The pilot opens a pending case in manifest order. Scope changes update the URL and reset filters. The URL requires the readiness plan. If unavailable, the server reports an error. Scenario counts and completion use the whole selected scope, even when filters narrow the list. Reviewed, adjudicated, and rejected cases count as complete. Conflicts, referrals and invalid flags require follow-up.

After saving a review, the Studio selects the next pending candidate in the filtered list. Use Previous or select the saved case to inspect its comparison. Clear filters if they hide reviewed cases. Once the queue is complete, the Studio stays in the same scope. The historical navigation investigation and individual review notes stay in the private archive.

For the optional browser regression check, start a local readiness instance with a temporary journal, then run `node tests/browser/studio-pilot.cjs` with Playwright and Google Chrome available. Set `STUDIO_TEST_PORT` if using a different local port. The test intercepts API writes and simulates progress in the browser.

## Complementary risk assessment

Read the [v2.0.0 rubric](../datasets/guidelines/risk-v2.0.0.md). For a new review, record the semantic decision and evidence, choose a complementary risk category, and enter a separate risk rationale. Explain missing evidence or an absent risk target when applicable. Confirm and record the action personally.

To revisit an existing annotation, use its original alias and the same journal. Open **All candidates** for the original 20 off-pilot reviews, then filter by **Reviewed**, **Agent routing**, and **pt-BR**. Select the case and inspect **My risk history**. Choose **Revise only my risk assessment**, enter the new category and risk rationale, check the confirmation box, and select **Record action**. The semantic controls are hidden in this mode. The saved case stays open for history inspection. If the prior vote changed in another session, reopen the case before confirming again.

Only a reviewer with a prior independent vote can access their comparison. Reviewers with no prior annotation see the blind form. The Studio blocks changes to closed or invalid cases through the risk-only action. Use the Studio history exports when preserving versions and rationales. [Compatibility and analysis](evaluation-protocol-phase3b.md#complementary-risk-v200)

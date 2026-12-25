# Roadmap

## Current publication priority

Run the [Article Demonstration Suite](experiments/article-demonstration.md) on existing deployments and publish the observed engineering trade-offs with their limitations. The three demonstrations use their own examples.

## Future research backlog

Resume extensive bilingual dataset validation, independent review, similarity resolutions, risk calibration and formal Phase 4 comparisons as a separate research effort. The original release gates remain mandatory for that dataset.

## Phase 1 — Foundation and Foundry integration

Establish typed decisions, the Microsoft-Decision-1.1 adapter, test separation, telemetry, and CLI examples.

## Phase 1B — API validation and behavioral characterization

Run the opt-in Microsoft-Decision-1.1 pilot and inspect typed responses, repeatability, option and wording sensitivity, abstention, and batching. Use the exploratory cases to validate the protocol before selecting final evaluation data. See the [protocol](experiments/phase1b.md).

## Phase 2 — Decision engine and baseline providers

Implement typed evidence, decision strategies, deterministic authorization, and tracing. Add rule, classical ML, and generative provider interfaces with offline examples. Preserve the [Phase 1B run report](experiments/phase1b-results.md) for later methodology decisions.

## Phase 3 — Dataset construction and experimental protocol

Build the bilingual candidate collection, family-aware partitioning, review and release tools, and a frozen-version protocol definition. Prepare optional generative adapter smoke tests. See the [Phase 3 report](experiments/phase3.md).

## Phase 3B — Dataset validation and experimental readiness

Audit the candidate collection, prepare the local Review Studio, and verify separation of benchmark inputs from references. Resolve the review and deployment gates in the [readiness checklist](experimental-readiness.md).

## Phase 4 — Comparative benchmark and workflow evaluation

Complete human review, adjudicate disagreements, verify the dataset release, and pin all run parameters. Execute the preregistered comparisons and report paired uncertainty, probability coverage, data limitations, and independent policy outcomes. Study strategy and architecture trade-offs with the same reviewed cases and declared baselines.

# Decision Lab language

The lab separates semantic judgments, workflow routing, and authorization.

## Decision evidence

**Selected class** — The label chosen by a classifier or derived by the workflow's binary cutoff.

**Selected probability** — The probability assigned to the selected class under the provider's output semantics.

**Provider confidence** — A separate value reported by the provider using its own confidence definition.

**Calibrated probability** — A probability produced by a calibration procedure evaluated for a named task and model.

**Continuous score** — The provider's numeric value on an ordered rubric.

**Most probable ordinal class** — The rubric index with the highest reported probability when that maximum is unique.

**Explicit abstention** — A selection of a semantic alternative that means the available evidence is insufficient for a class decision.

## Workflow and policy

**Accepted decision** — A semantic judgment that satisfies the decision strategy's criteria.

**Authorization** — The deterministic policy verdict on a proposed action, its parameters, and separately verified approvals.

**Decision trace** — A structured record of the stages, evidence criteria, and routing reasons for one correlated workflow.

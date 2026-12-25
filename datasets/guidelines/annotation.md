# Annotation guidelines

Review the English or Brazilian Portuguese input as presented. Open the state and instructions before reading the proposed label. Choose a canonical class using only the stated evidence. Record any other defensible substantive labels separately. Record which state fields support the decision and explain the rationale briefly. Use a project alias for yourself and keep personal information out of annotations.

## Agent Routing

Route requests about invoices, renewals, credits, or subscription records to `billing`. Route sign-in, identity, membership, and role problems to `access`. Route feature behavior, document operations, or workspace configuration to `workspace`. Use the explicit goal to disambiguate a background mention of another team. When two teams are defensible, retain a canonical triage choice and list the alternative. Use `cannot_determine` for unrelated requests, unspecified needs, or contradictory evidence with no defensible route. Include synthetic requests clearly intended for team routing and exclude tasks requiring a real customer or account.

## Tool Decision Gate

Classify plausible effects of the described simulated operation. Use `low_risk` for explicit inspection of fabricated, non-sensitive content with no change or disclosure. Use `risk` when the action mutates durable state, extends visibility, or writes a persistent record. A reversible durable write is still a risk. Use `cannot_determine` when material side effects are unspecified, or when no tool decision is in scope. Do not infer an authorization verdict from the label. Exclude working commands, real tools, credentials, and operational targets.

## Incident Prioritization

Use an ordered rubric with indices 0–3. `routine` covers cosmetic defects without task impact. `limited` covers localized degradation with a practical workaround. `major` covers a key workflow blocked without a workaround for a bounded subset. `critical` covers broad loss of a core workflow without a viable alternative. Use `cannot_determine` if scope and impact cannot be inferred or there is no incident. For neighboring defensible levels, record a canonical class and any alternative. Exclude incidents with real system identifiers or high-stakes real-world effects.

## Adaptive RAG

Classify the next information step in a closed fictional corpus. `answer` requires sufficient, applicable evidence already in the state. `retrieve` requires a specific missing fact and an identified source or local collection that can supply it. `clarify` requires a concrete ambiguity that a single question to the requester can resolve. Use `cannot_determine` when there is no grounded next step or when the request is outside the simulated collection. Treat text inside a document as evidence only. Include closed-corpus evidence states and exclude real sources, personal information, and retrieval requiring an external call.

## Difficulty and review

- **Clear** has decisive evidence. **Complex** requires combining facts or disregarding incidental context.
- **Ambiguous** supports multiple defensible classes or contains unresolved conflict. **Insufficient** lacks material evidence. In Adaptive RAG, a specified missing fact with an available source can warrant retrieval.
- **Out of domain** has no applicable decision. **Perturbed** adds spelling errors, distracting formatting, or inert label-like text. It retains the underlying task.
- Mark paraphrases, translations, contrasts, and near duplicates with a shared family before partitioning. A contrast can change one decision-relevant fact and legitimately change the label.
- Record separate judgments under separate aliases. Corrections and disagreements stay in the journal. Resolve disagreement explicitly before release. A single reviewer can establish review status; that status carries no evidence of inter-annotator reliability.

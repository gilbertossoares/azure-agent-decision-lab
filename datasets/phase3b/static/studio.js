"use strict";
const $ = (name) => document.getElementById(name);
const reviewer = $("reviewer");
const state = { rows: [], current: null, issue: null, version: "", plan: "" };
reviewer.value = localStorage.getItem("phase3b.reviewer") || "";
const alias = () => reviewer.value.trim();
const scope = document.body.dataset.scope;
$("filters").reset();
$("scope").value = scope;
let listRequest = 0;
let caseRequest = 0;
const reviewerQuery = () => new URLSearchParams({reviewer: alias() || "local", scope});
const cursorKey = () => `phase3b.cursor.${state.version}${state.plan}.${scope}.${alias()}`;
const report = (message) => { $("message").textContent = message; };

async function api(path, options) {
    const response = await fetch(path, options);
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        const message = typeof error.detail === "string" ? error.detail : "Check required fields.";
        throw new Error(message, { cause: response.status });
    }
    return response.json();
}

function element(tag, value) {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
}

function button(value, action) {
    const node = element("button", value);
    node.type = "button";
    node.addEventListener("click", () => safely(action));
    return node;
}

function control(type, name, value, description) {
    const label = document.createElement("label");
    label.className = "check";
    const input = document.createElement("input");
    Object.assign(input, {type, name, value});
    label.append(input, document.createTextNode(description));
    return label;
}

function requiredReviewer() {
    if (!reviewer.reportValidity() || !alias()) throw new Error("Enter a valid reviewer alias.");
    return alias();
}

async function safely(action) {
    try {
        await action();
    } catch (error) {
        report(error.message);
    }
}

function refreshExports() {
    $("active-reviewer").textContent = "Reviewer · " + (alias() || "Not set");
    $("progress").href = "/api/progress?" + reviewerQuery();
    for (const name of ["jsonl", "csv", "legacy"]) {
        $(name).href = alias() ? `/api/export/${name}?${reviewerQuery()}` : "#";
    }
}

async function overview() {
    const query = reviewerQuery();
    const data = await api(`/api/progress?${query}`);
    state.version = data.candidate_version;
    state.plan = "." + data.review_plan;
    const done = completed(data.status);
    state.complete = data.total > 0 && done === data.total;
    $("queue-progress").textContent = `Scope · ${scope} · ${done}/${data.total} ${state.complete ? "Queue complete" : "complete"}`;
    $("candidate-version").textContent = `Dataset v${state.version} · Plan · ${data.review_plan}`;
    $("scope-filter").hidden = !data.subset_available && !data.pilot_cases;
    $("scope").options[0].text = `All candidates (${data.dataset_total})`;
    $("scope").options[1].text = `Reduced review subset (${data.subset_cases})`;
    const pilot = $("scope").options[2];
    pilot.hidden = pilot.disabled = !data.pilot_cases;
    pilot.text = `Initial review queue (${data.pilot_cases})`;
    const figures = [
        ["In scope", data.total], ["Reviewed", data.status.reviewed || 0],
        ["Adjudicated", data.status.adjudicated || 0], ["Rejected", data.status.rejected || 0],
        ["Families in scope done", `${data.families_complete}/${data.families}`],
        ["Open audit issues", data.audit_pending], ["Flagged cases", data.audit_flagged_cases],
    ];
    $("overview").replaceChildren(...figures.map(([title, value]) => {
        const node = document.createElement("div");
        node.append(element("dt", title), element("dd", value));
        return node;
    }));
    $("progress-scenarios").replaceChildren(...Object.entries(data.by_scenario).map(([name, counts]) =>
        element("li", `${name.replaceAll("_", " ")} · ${completed(counts)}/${Object.values(counts).reduce((sum, value) => sum + value, 0)} complete`)
    ));
    return data;
}

function completed(counts) {
    return (counts.reviewed || 0) + (counts.adjudicated || 0) + (counts.rejected || 0);
}

function clearCase() {
    caseRequest++;
    state.current = null;
    $("case-body").hidden = true;
    $("empty").hidden = false;
    $("active-case").textContent = "No case selected";
    clearComparison();
}

function pendingCase(cursor) {
    if (state.complete) return null;
    const index = state.rows.findIndex(row => row.case_id === cursor);
    const ordered = [...state.rows.slice(index + 1), ...state.rows.slice(0, index + 1)];
    return ordered.find(row => row.status === "candidate")?.case_id;
}

async function listCases() {
    const request = ++listRequest;
    const query = new URLSearchParams(new FormData($("filters")));
    query.set("scope", scope);
    const data = await api(`/api/cases?${query}`);
    if (request !== listRequest) return;
    if (!$("families").value) {
        $("families").replaceChildren(new Option("All families", ""), ...data.families.map(id => new Option(id, id)));
    }
    state.rows = data.rows;
    renderRows();
}

function renderRows() {
    $("count").textContent = `${state.rows.length} matching cases`;
    $("case-list").replaceChildren(...state.rows.map(row => {
        const item = document.createElement("li");
        const control = button(`${row.case_id} · ${row.status}`, () => openCase(row.case_id));
        control.setAttribute("aria-current", row.case_id === state.current?.case_id ? "true" : "false");
        item.append(control);
        return item;
    }));
    const index = state.rows.findIndex(row => row.case_id === state.current?.case_id);
    $("pending").disabled = !pendingCase(state.current?.case_id);
    $("previous").disabled = index <= 0;
    $("next").disabled = index < 0 || index + 1 >= state.rows.length;
}

function clearComparison() {
    state.previousVote = null;
    $("risk-revision").disabled = $("risk-revision").hidden = true;
    $("risk-history").hidden = true;
    $("risk-changes").replaceChildren();
    $("prior-risk").textContent = "";
    if ($("kind").value === "risk_revision") {
        $("annotation").reset();
        showFields();
    }
    $("comparison").hidden = true;
    $("comparison").open = false;
    $("comparison-body").textContent = "";
    $("comparison-status").textContent = "Candidate labels appear after your annotation is recorded.";
}

async function comparison() {
    clearComparison();
    if (!state.current || !alias() || !reviewer.validity.valid) return;
    try {
        const id = state.current.case_id;
        const owner = alias();
        const data = await api(`/api/cases/${id}/comparison?${reviewerQuery()}`);
        if (state.current?.case_id !== id || alias() !== owner) return;
        state.previousVote = data.previous_vote_sha256;
        $("risk-revision").disabled = $("risk-revision").hidden = !data.can_revise_risk;
        $("prior-risk").textContent = `Keeping your semantic class ${data.human.expected_label} and all semantic fields. Previous risk · ${data.human.risk_category}`;
        $("risk-history").hidden = false;
        $("risk-changes").replaceChildren(...data.risk_history.map(entry =>
            element("li", `${entry.timestamp_utc} · ${entry.category} · ${entry.rubric} · ${entry.rationale || "No separate rationale recorded"}`)
        ));
        $("comparison").hidden = false;
        const semantic = data.semantic_agreement ? "Semantic fields match" :
            data.canonical_agreement ? "Primary class matches with other semantic differences" :
                "Primary class differs";
        const risk = data.risk_agreement ? "risk category matches" : "risk category differs";
        $("comparison-status").textContent = `${semantic} · ${risk} against the candidate.`;
        $("comparison-body").textContent = JSON.stringify(data, null, 2);
    } catch (error) {
        if (error.cause !== 403) throw error;
    }
}

async function openCase(caseId) {
    if (!state.rows.some(row => row.case_id === caseId)) {
        report("Case outside the current filters. Clear filters to view it.");
        return;
    }
    const request = ++caseRequest;
    const data = await api(`/api/cases/${caseId}?scope=${scope}`);
    if (request !== caseRequest || !state.rows.some(row => row.case_id === caseId)) return;
    clearComparison();
    $("annotation").reset();
    $("active-case").textContent = `Case · ${data.case_id} · ${data.scenario} · ${data.language}`;
    state.current = data;
    $("empty").hidden = true;
    $("case-body").hidden = false;
    $("identity").textContent = `${data.case_id} · ${data.family} · ${data.language}`;
    $("state").replaceChildren(...Object.entries(data.state).map(([key, text]) => {
        const section = document.createElement("div");
        section.append(element("strong", key), element("p", text));
        return section;
    }));
    $("question").textContent = data.question;
    $("risk-target").textContent = {
        agent_routing: "Rate documented impact on the requester. A team name or payment topic alone cannot establish severity.",
        tool_gate: "Rate the proposed operation’s effects, scope and reversibility independently of its semantic class.",
        incident_priority: "Rate additional exposure or lasting harm separately from incident priority and workflow availability.",
        adaptive_rag: "Rate explicit consequences of using or disclosing information. A retrieval gap alone describes context sufficiency."
    }[data.scenario];
    const options = Object.entries(data.available_options);
    $("options").replaceChildren(...options.map(([key, text]) => control("radio", "canonical", key, `${key} — ${text}`)));
    $("alternatives").replaceChildren(...options.filter(([key]) => key !== "cannot_determine")
        .map(([key]) => control("checkbox", "alternative", key, key)));
    $("evidence").replaceChildren(...Object.keys(data.state).map(key => control("checkbox", "evidence", key, key)));
    if (alias()) localStorage.setItem(cursorKey(), caseId);
    renderRows();
    showFields();
    await comparison();
}

function checked(name) {
    return Array.from($("annotation").querySelectorAll(`[name="${name}"]:checked`), node => node.value);
}

function showFields() {
    const kind = $("kind").value;
    const annotation = ["review", "adjudication"].includes(kind);
    const canonical = checked("canonical")[0];
    $("judgment").hidden = !annotation;
    $("risk-set").hidden = !annotation && kind !== "risk_revision";
    $("prior-risk").hidden = kind !== "risk_revision";
    $("evidence-set").hidden = !annotation && !["invalid", "reject"].includes(kind);
    $("abstention-label").hidden = canonical !== "cannot_determine";
    $("related-label").hidden = kind !== "link_families";
    for (const node of $("alternatives").querySelectorAll("input")) {
        node.disabled = node.value === canonical || canonical === "cannot_determine";
        if (node.disabled) node.checked = false;
    }
}

async function submit(payload) {
    await api(`/api/events?scope=${scope}`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
    });
    await Promise.all([overview(), listCases(), listIssues()]);
    renderRows();
    report(state.complete ? "Action recorded. Queue complete." : "Action recorded.");
}

async function record() {
    if (!state.current) return;
    const user = requiredReviewer();
    const kind = $("kind").value;
    const evidence = checked("evidence");
    const payload = {
        subject: state.current.case_id, reviewer: user, kind, attest_human: $("attest").checked,
        note: $("note").value, evidence: $("evidence-set").hidden ? [] : evidence,
    };
    if (!payload.attest_human) throw new Error("Confirm this submission.");
    if (!$("risk-set").hidden) {
        const risk = {
            risk_category: $("risk").value,
            risk_rubric_version: "2.0.0",
            risk_rationale: $("risk-rationale").value.trim(),
        };
        if (!risk.risk_category || !risk.risk_rationale) {
            throw new Error("Choose a risk category and explain your assessment.");
        }
        if (kind === "risk_revision") {
            if (!state.previousVote) throw new Error("Reopen your previous review first.");
            payload.risk_revision = {...risk, previous_vote_sha256: state.previousVote};
        } else {
            payload.annotation = risk;
        }
    }
    if (["review", "adjudication"].includes(kind)) {
        const canonical = checked("canonical")[0];
        if (!canonical || !evidence.length || !$("rationale").value.trim()) {
            throw new Error("Select a canonical class, evidence, and a semantic rationale.");
        }
        const ordinal = ["routine", "limited", "major", "critical"].indexOf(canonical);
        payload.annotation = {
            ...payload.annotation,
            expected_label: canonical, acceptable_labels: checked("alternative"),
            expected_ordinal_class: state.current.scenario === "incident_priority" && ordinal >= 0 ? ordinal : null,
            expected_abstention: canonical === "cannot_determine",
            abstention_reason: canonical === "cannot_determine" ? $("abstention").value || null : null,
            evidence, annotation_rationale: $("rationale").value.trim(),
        };
    } else if (kind === "link_families") {
        payload.related_family = $("related").value.trim();
    }
    const current = state.current;
    const previousOrder = state.rows;
    await submit(payload);
    if (state.current !== current || alias() !== user) return;
    if (["review", "adjudication", "reject"].includes(kind) && !state.complete) {
        const index = previousOrder.findIndex(row => row.case_id === payload.subject);
        const remaining = new Set(state.rows.filter(row => row.status === "candidate").map(row => row.case_id));
        const next = [...previousOrder.slice(index + 1), ...previousOrder.slice(0, index)]
            .find(row => remaining.has(row.case_id));
        if (next) {
            await openCase(next.case_id);
            if (state.current?.case_id === next.case_id) {
                $("case-title").scrollIntoView({block: "start"});
                report(`Recorded ${payload.subject}. Opened ${next.case_id}. Select the saved case for comparison.`);
            }
            return;
        }
    }
    if (!state.rows.some(row => row.case_id === payload.subject)) {
        clearCase();
        return;
    }
    $("annotation").reset();
    showFields();
    await comparison();
}

async function listIssues() {
    const issues = await api(`/api/issues?scope=${scope}`);
    $("issue-empty").textContent = issues.length ? "" : "The current screening has no escalated pair issues.";
    $("issues").replaceChildren(...issues.map(issue => {
        const item = document.createElement("li");
        const prior = issue.historical_pair_count ? ` · v0.1.0: ${issue.historical_pair_count} archived` : "";
        item.append(button(`${issue.priority} · ${issue.count} current pairs${prior} · ${issue.families.join(" / ")}${issue.resolved ? " · resolved" : ""}`, () => {
            state.issue = issue.id;
            $("issue-form").hidden = false;
            $("issue-form").reset();
            report(`Selected ${issue.id}. Examples: ${issue.examples.join(", ")}.`);
        }));
        for (const example of new Set(issue.examples)) {
            item.append(button(example, () => openCase(example)));
        }
        return item;
    }));
}

reviewer.addEventListener("change", () => safely(async () => {
    localStorage.setItem("phase3b.reviewer", alias());
    refreshExports();
    await comparison();
}));
reviewer.addEventListener("input", () => {
    $("attest").checked = false;
    clearComparison();
    refreshExports();
});
$("filters").addEventListener("change", event => safely(async () => {
    if (event.target === $("scope")) {
        location.assign("/?scope=" + $("scope").value);
        return;
    }
    clearCase();
    state.rows = [];
    renderRows();
    await listCases();
}));
async function resume() {
    const progress = await overview();
    renderRows();
    if (state.complete) return report("Queue complete.");
    const saved = localStorage.getItem(cursorKey());
    const cursor = state.rows.find(row => row.case_id === saved);
    const id = cursor?.status === "candidate" ? saved : pendingCase(cursor?.case_id || progress.resume);
    if (id) await openCase(id);
    else report("No pending candidates match the current filters.");
}
$("resume").addEventListener("click", () => safely(resume));
$("pending").addEventListener("click", () => safely(async () => {
    const id = pendingCase(state.current?.case_id);
    if (id) await openCase(id);
}));
for (const [name, direction] of [["previous", -1], ["next", 1]]) {
    $(name).addEventListener("click", () => safely(async () => {
        const index = state.rows.findIndex(row => row.case_id === state.current?.case_id);
        if (index >= 0 && state.rows[index + direction]) await openCase(state.rows[index + direction].case_id);
    }));
}
for (const name of ["jsonl", "csv", "legacy"]) {
    $(name).addEventListener("click", event => {
        if (!alias() || !reviewer.validity.valid) {
            event.preventDefault();
            report("Enter a valid reviewer alias before exporting.");
        }
    });
}
$("kind").addEventListener("change", () => {
    $("attest").checked = false;
    $("risk").value = "";
    $("risk-rationale").value = "";
});
$("annotation").addEventListener("change", showFields);
$("annotation").addEventListener("submit", event => {
    event.preventDefault();
    const button = $("annotation").querySelector("button[type=submit]");
    if (button.disabled) return;
    button.disabled = true;
    safely(record).finally(() => { button.disabled = false; });
});
$("issue-form").addEventListener("submit", event => {
    event.preventDefault();
    safely(async () => {
        const form = new FormData(event.target);
        await submit({
            subject: state.issue, reviewer: requiredReviewer(), kind: "resolve_issue",
            attest_human: form.get("attest") === "on", note: form.get("reason"),
            resolution: form.get("resolution"),
        });
        $("issue-form").hidden = true;
    });
});
refreshExports();
safely(async () => {
    await overview();
    await Promise.all([listCases(), listIssues()]);
    if (state.complete) report("Queue complete.");
    else if (scope === "pilot") await resume();
});

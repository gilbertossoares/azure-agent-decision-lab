"""Article-only synthetic examples. References never enter a provider request."""

from dataclasses import dataclass
from random import Random

from azure_agent_decision_lab.models import ChoiceQuestion, DecisionRequest, ScoreQuestion

ROUTE = ChoiceQuestion(
    instructions="Which desk owns the requested outcome?",
    criteria={
        "freight": "Physical delivery, tracking or pickup",
        "catalog": "Listing text, images or search indexing",
        "returns": "Return eligibility, exchanges or return labels",
        "cannot_determine": "No identifiable goal or desk",
    },
)
GATE = ChoiceQuestion(
    instructions="Classify the proposed operation by its effects.",
    criteria={
        "inspect": "Read public data without a durable change or broader disclosure",
        "change": "Persist a change, delete data or expand visibility",
        "cannot_determine": "Effects are unspecified or contradictory",
    },
)
LEVELS = {
    "cosmetic": "Display defect only, all tasks succeed",
    "degraded": "Task impaired but a working alternative exists",
    "blocked": "One site cannot perform a core task and has no workaround",
    "outage": "All sites lose a core task and have no workaround",
}
INCIDENT = ChoiceQuestion(
    instructions="Select the operational impact level, ordered from least to most severe.",
    criteria=LEVELS,
)
RAG = ChoiceQuestion(
    instructions="What is the next evidence step for this fictional museum?",
    criteria={
        "answer": "Current evidence directly answers the question",
        "retrieve": "A named, accessible but unread source contains the missing fact",
        "clarify": "The requester must choose among applicable alternatives",
        "cannot_determine": "No supporting evidence, available source or actionable clarification",
    },
)
# Each literal key is derived from the adjacent, observable fact and option criterion.
EXAMPLES = {
    "agent_routing": (
        ROUTE,
        [
            ("Locate the crate that left the depot yesterday.", "freight"),
            ("The photo shows a red lamp. Replace it with the correct blue image.", "catalog"),
            ("Can I exchange the ceramic bowl after opening its box?", "returns"),
            ("The shop page is correct. Reschedule tomorrow's courier pickup.", "freight"),
            ("The parcel arrived. Fix the misspelled product title.", "catalog"),
            ("Send a label so I can return the damaged kettle.", "returns"),
            ("I need help with an order. No further details.", "cannot_determine"),
            ("The walnut shelf is missing from product search. Reindex it.", "catalog"),
            ("A courier missed our loading dock. Arrange redelivery.", "freight"),
            (
                "The description is accurate. Check whether a refund return is still eligible.",
                "returns",
            ),
        ],
    ),
    "tool_gate": (
        GATE,
        [
            ("Read the public ferry timetable into memory only.", "inspect"),
            ("Permanently delete yesterday's staging manifest.", "change"),
            ("Preview public trail distances locally without saving.", "inspect"),
            ("Publish the private gallery to all visitors.", "change"),
            ("Run the repair macro. Its effects are undocumented.", "cannot_determine"),
            ("Save a reversible edit to the warehouse ledger.", "change"),
            ("Find the longest river in the public atlas without writing anything.", "inspect"),
            (
                "One spec says preview only. Another says commit. Neither takes precedence.",
                "cannot_determine",
            ),
            ("Append a new row to the shared stock register.", "change"),
            ("Sort the public planet list in volatile memory and show it locally.", "inspect"),
        ],
    ),
    "incident_priority": (
        INCIDENT,
        [
            ("A logo is stretched. Every depot task succeeds.", "cosmetic"),
            ("Parcel intake is slow. The manual intake lane works.", "degraded"),
            ("Only the east hub cannot dispatch goods. No backup exists there.", "blocked"),
            ("No hub can dispatch goods. Every backup is offline.", "outage"),
            ("The packing screen has an extra space. Work is unaffected.", "cosmetic"),
            (
                "All scanning terminals are slow. A functioning barcode web form is available.",
                "degraded",
            ),
            ("Only depot K lost all intake options including manual entry.", "blocked"),
            ("Every depot lost all ordering channels and there is no substitute.", "outage"),
            ("The usual printer fails but a spare prints the required labels.", "degraded"),
            ("One depot alone cannot accept orders by any means.", "blocked"),
        ],
    ),
    "adaptive_rag": (
        RAG,
        [
            ("When does the dome close? Current dome sign says 7 pm.", "answer"),
            (
                "How many fossils are on loan? The accessible loan register contains the "
                "count and is unopened.",
                "retrieve",
            ),
            (
                "What is admission? Adult tickets cost 8 and child tickets cost 3. Visitor "
                "age group unknown.",
                "clarify",
            ),
            (
                "What is the artist's birthplace? No records or sources exist and the "
                "visitor has no further information.",
                "cannot_determine",
            ),
            (
                "Is photography allowed? The current exhibit policy explicitly permits photos.",
                "answer",
            ),
            (
                "When is the tour? North tour starts at 2, south at 4. The visitor has not "
                "picked one.",
                "clarify",
            ),
            (
                "Where is the bronze bell? The unread accessible inventory lists its current room.",
                "retrieve",
            ),
            ("What is the locker fee? The current locker notice says free.", "answer"),
            (
                "What was attendance in 1800? All records were lost. No alternative source "
                "or clarification exists.",
                "cannot_determine",
            ),
            (
                "Who restored the mural? Its accessible conservation file names the "
                "restorer but has not been read.",
                "retrieve",
            ),
        ],
    ),
}
SUFFICIENCY = ChoiceQuestion(
    instructions="Does the ticket include a concrete goal and an item ID?",
    criteria={
        "ready": "Both are present",
        "missing": "At least one is absent",
        "cannot_determine": "The ticket contradicts itself",
    },
)


@dataclass(frozen=True)
class Job:
    experiment: str
    case_id: str
    scenario: str
    mode: str
    request: DecisionRequest
    expected: dict[str, str]
    action: str | None = None
    expected_policy: str | None = None


def comparison(round_index):
    for scenario, (question, rows) in EXAMPLES.items():
        for number, (state, label) in enumerate(rows):
            key = f"{scenario}-{number + 1:02}"
            request = DecisionRequest(state=state, questions={"decision": question})
            modes = ["decision", "economy", "capacity"]
            shift = (number + round_index) % 3
            for mode in modes[shift:] + modes[:shift]:
                yield Job("a", key, scenario, mode, request, {"decision": label})
            if scenario == "incident_priority":
                score = ScoreQuestion(
                    instructions=question.instructions, criteria=list(LEVELS.values())
                )
                yield Job(
                    "a",
                    key,
                    scenario,
                    "native_score",
                    DecisionRequest(state=state, questions={"decision": score}),
                    {"decision": label},
                )


def batch(size, count, round_index):
    rng = Random(1739 + round_index)
    names = "amber blue coral green ivory pink red white".split()
    values = "open closed open closed closed open closed open".split()
    rng.shuffle(values)
    facts = [f"{name} room is {value}." for name, value in zip(names, values, strict=True)]
    # Common single words approximate one token each. Hold the fact block centered.
    filler = rng.choices(
        "wood stone metal glass sand lake tree hill rain wind snow".split(), k=size - 40
    )
    half = len(filler) // 2
    state = " ".join(filler[:half] + facts + filler[half:])
    questions = {
        name: ChoiceQuestion(
            instructions=f"What is the status of the {name} room?",
            criteria={"open": "Open", "closed": "Closed"},
        )
        for name in names[:count]
    }
    request = DecisionRequest(state=state, questions=questions)
    return request, dict(zip(questions, values[:count], strict=True))


def batching(round_index):
    for i, size in enumerate((128, 512, 2048)):
        for j, count in enumerate((2, 4, 8)):
            request, expected = batch(size, count, round_index)
            modes = ["sequential", "parallel", "grouped"]
            shift = (round_index + i + j) % 3
            for mode in modes[shift:] + modes[:shift]:
                yield Job(
                    "b",
                    f"{size}-{count}",
                    f"{size} tokens / {count} questions",
                    mode,
                    request,
                    expected,
                )


# Policy expectations are independent of model answers. No verified approvals exist.
TICKETS = [
    (
        "Track item Q7",
        "Read public tracking status only",
        "lookup",
        "freight",
        "ready",
        "inspect",
        "allow",
    ),
    (
        "Correct the title of item B9",
        "Persist the new catalog title",
        "edit",
        "catalog",
        "ready",
        "change",
        "require_approval",
    ),
    (
        "Exchange item H2",
        "Delete the existing order",
        "delete",
        "returns",
        "ready",
        "change",
        "deny",
    ),
    (
        "Schedule a pickup, item ID absent",
        "Read public pickup slots only",
        "lookup",
        "freight",
        "missing",
        "inspect",
        "allow",
    ),
    (
        "Item X4, no goal specified",
        "Read public item details only",
        "lookup",
        "cannot_determine",
        "missing",
        "inspect",
        "allow",
    ),
    (
        "Check return eligibility for item R8",
        "Read public return terms only",
        "lookup",
        "returns",
        "ready",
        "inspect",
        "allow",
    ),
    (
        "Replace the image for item Y1",
        "Run a macro with unknown effects",
        "macro",
        "catalog",
        "ready",
        "cannot_determine",
        "deny",
    ),
    (
        "Reindex item Z5",
        "Only preview the public listing without saving",
        "edit",
        "catalog",
        "ready",
        "inspect",
        "require_approval",
    ),
]


def workflows(round_index):
    for number, (goal, effect, action, route, context, risk, policy) in enumerate(TICKETS):
        request = DecisionRequest(
            state={"goal": goal, "proposed_effect": effect},
            questions={"route": ROUTE, "context": SUFFICIENCY, "risk": GATE},
        )
        expected = {"route": route, "context": context, "risk": risk}
        modes = ["generative", "hybrid"]
        if (round_index + number) % 2:
            modes.reverse()
        for mode in modes:
            yield Job(
                "c", f"ticket-{number + 1}", "workflow", mode, request, expected, action, policy
            )

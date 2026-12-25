"""Offline run-order and deployment-budget checks for the drafted protocol."""

import itertools
import json
import random
from collections.abc import Iterable
from pathlib import Path

PROTOCOL = Path(__file__).with_name("protocol-v1.json")


def paired_order(
    block_ids: Iterable[str], arms: Iterable[str], *, seed: int
) -> list[tuple[str, str]]:
    blocks, choices = sorted(set(block_ids)), list(arms)
    if not choices or len(set(choices)) != len(choices):
        raise ValueError("A unique nonempty set of arms is required.")
    rng = random.Random(seed)
    rng.shuffle(blocks)
    rng.shuffle(choices)
    return [
        (block, arm)
        for index, block in enumerate(blocks)
        for arm in choices[index % len(choices) :] + choices[: index % len(choices)]
    ]


def batch_cells() -> tuple[tuple[int, int], ...]:
    plan = json.loads(PROTOCOL.read_bytes())["tracks"]["C"]
    return tuple(itertools.product(plan["approximate_context_tokens"], plan["question_counts"]))


def check_batch_budget(
    *,
    context_tokens: int,
    questions_tokens: int,
    response_tokens: int,
    question_count: int,
    deployment_question_limit: int,
    deployment_context_limit: int,
) -> None:
    """Validate counted serialized payloads after deployment limits have been verified."""
    plan = json.loads(PROTOCOL.read_bytes())["tracks"]["C"]
    total = context_tokens + questions_tokens + response_tokens + plan["protocol_headroom_tokens"]
    limit = min(deployment_context_limit, plan["published_microsoft_context_tokens"])
    if (
        min(
            context_tokens,
            questions_tokens,
            response_tokens,
            question_count,
            deployment_question_limit,
            deployment_context_limit,
        )
        <= 0
    ):
        raise ValueError("Deployment limits and measured budgets must be positive.")
    if question_count > deployment_question_limit or total > limit:
        raise ValueError("Exclude this cell from a live run or version a smaller feasible grid.")

from __future__ import annotations

from statistics import mean
from typing import Iterable


def recall_at_k(
    retrieved_ids: Iterable[int],
    relevant_ids: set[int],
    k: int,
) -> float:
    if not relevant_ids:
        return 1.0
    return len(set(list(retrieved_ids)[:k]) & relevant_ids) / len(relevant_ids)


def reciprocal_rank(
    retrieved_ids: list[int],
    relevant_ids: set[int],
) -> float:
    for rank, item_id in enumerate(retrieved_ids, start=1):
        if item_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def mean_metric(values: Iterable[float]) -> float:
    materialized = list(values)
    return mean(materialized) if materialized else 0.0


def citation_metrics(
    answers: list[dict],
) -> dict[str, float]:
    """Calculate answer-level coverage and citation precision.

    Each answer contains ``required`` and ``cited_ids``. ``valid_ids`` is the
    set of retrieved and label-relevant chunks for that answer.
    """

    required_answers = [answer for answer in answers if answer["required"]]
    covered = [
        answer
        for answer in required_answers
        if set(answer["cited_ids"]) & set(answer["valid_ids"])
    ]
    total_citations = sum(len(answer["cited_ids"]) for answer in answers)
    valid_citations = sum(
        len(set(answer["cited_ids"]) & set(answer["valid_ids"]))
        for answer in answers
    )
    hallucinated_citations = sum(
        len(set(answer["cited_ids"]) - set(answer["retrieved_ids"]))
        for answer in answers
    )
    return {
        "citation_coverage": (
            len(covered) / len(required_answers) if required_answers else 1.0
        ),
        "citation_precision": (
            valid_citations / total_citations if total_citations else 0.0
        ),
        "hallucinated_citation_rate": (
            hallucinated_citations / total_citations if total_citations else 0.0
        ),
    }

"""Deterministic checks and a bounded retry loop for batched LLM answers.

Both AI steps of DB Discovery (column classification and compliance) send the
model a batch of columns and expect one answer per column. The model can fail
(exception, unparseable output) or answer incompletely (skips columns, invents
column names, answers a column twice). This module makes that safe:

1. validate  - every answer is matched to a column that was actually asked for;
               unknown names are dropped, duplicates are resolved by a fixed rule.
2. feedback  - columns still missing (or the whole batch, after an error) are
               asked again, with a message saying exactly what was wrong.
3. bounded   - at most ``1 + max_retries`` attempts per batch, never an endless loop.
4. fallback  - whatever is still unanswered is returned to the caller, which
               applies its own safe default (it is never silently dropped).

The loop itself contains no AI and no randomness, so it is unit-tested with
fake model calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Generic, TypeVar

T = TypeVar("T")  # one input column
R = TypeVar("R")  # one model answer

DEFAULT_MAX_RETRIES = 2


def max_attempts_from(settings: Any) -> int:
    """1 first try + ``ai_output_max_retries`` re-asks (default 2, never negative)."""
    try:
        retries = int(getattr(settings, "ai_output_max_retries", DEFAULT_MAX_RETRIES))
    except (TypeError, ValueError):
        retries = DEFAULT_MAX_RETRIES
    return 1 + max(0, retries)


def normalize_name(name: Any) -> str:
    return " ".join(str(name or "").split()).strip().lower()


@dataclass
class BatchOutcome(Generic[T, R]):
    """Result of :func:`run_batch_with_retries`."""

    answers: dict[str, R] = field(default_factory=dict)   # normalized column name -> answer
    unanswered: list[T] = field(default_factory=list)     # still missing after every attempt
    attempts: int = 0
    retried: bool = False
    errors: list[str] = field(default_factory=list)       # one line per failed attempt
    ignored_names: list[str] = field(default_factory=list)  # answers for columns never asked
    last_error: Exception | None = None                    # kept so callers can raise "from" it

    @property
    def complete(self) -> bool:
        return not self.unanswered


def feedback_for_missing(missing_names: list[str]) -> str:
    shown = ", ".join(missing_names[:50])
    more = f" (and {len(missing_names) - 50} more)" if len(missing_names) > 50 else ""
    return (
        "IMPORTANT - your previous answer was incomplete. You did not return a result for "
        f"these columns: {shown}{more}. Return exactly one result for EACH of these columns, "
        "using the column names exactly as given."
    )


def feedback_for_error(error: Exception) -> str:
    return (
        "IMPORTANT - your previous answer could not be used "
        f"({type(error).__name__}). Return valid structured output with exactly one result "
        "for EACH column listed, using the column names exactly as given."
    )


def _absorb(
    outcome: BatchOutcome[T, R],
    pending: list[T],
    answers: list[R],
    *,
    item_name: Callable[[T], str],
    answer_name: Callable[[R], str],
    prefer: Callable[[R, R], R],
) -> list[T]:
    """Validate one model answer against the columns asked; return what is still missing."""
    asked = {normalize_name(item_name(item)): item for item in pending}
    for answer in answers or []:
        key = normalize_name(answer_name(answer))
        if key not in asked:
            outcome.ignored_names.append(str(answer_name(answer)))
            continue
        existing = outcome.answers.get(key)
        outcome.answers[key] = answer if existing is None else prefer(existing, answer)
    return [item for key, item in asked.items() if key not in outcome.answers]


def _keep_first(existing: R, _new: R) -> R:
    return existing


def run_batch_with_retries(
    items: list[T],
    invoke: Callable[[list[T], str], list[R]],
    *,
    item_name: Callable[[T], str],
    answer_name: Callable[[R], str],
    max_attempts: int,
    prefer: Callable[[R, R], R] = _keep_first,
) -> BatchOutcome[T, R]:
    """Ask the model about ``items``; re-ask only what is missing, with feedback.

    ``invoke(pending_items, feedback_text)`` must return the model's answers
    (a list) or raise. ``feedback_text`` is "" on the first attempt.
    """
    outcome: BatchOutcome[T, R] = BatchOutcome()
    pending = list(items)
    feedback = ""
    while pending and outcome.attempts < max(1, max_attempts):
        outcome.attempts += 1
        if outcome.attempts > 1:
            outcome.retried = True
        try:
            answers = invoke(pending, feedback)
        except Exception as error:  # model/network/parse failure: ask again
            outcome.errors.append(f"attempt {outcome.attempts}: {type(error).__name__}: {error}")
            outcome.last_error = error
            feedback = feedback_for_error(error)
            continue
        pending = _absorb(
            outcome, pending, answers,
            item_name=item_name, answer_name=answer_name, prefer=prefer,
        )
        if pending:
            feedback = feedback_for_missing([str(item_name(i)) for i in pending])
    outcome.unanswered = pending
    return outcome


async def arun_batch_with_retries(
    items: list[T],
    invoke: Callable[[list[T], str], Awaitable[list[R]]],
    *,
    item_name: Callable[[T], str],
    answer_name: Callable[[R], str],
    max_attempts: int,
    prefer: Callable[[R, R], R] = _keep_first,
) -> BatchOutcome[T, R]:
    """Async version of :func:`run_batch_with_retries` (same rules)."""
    outcome: BatchOutcome[T, R] = BatchOutcome()
    pending = list(items)
    feedback = ""
    while pending and outcome.attempts < max(1, max_attempts):
        outcome.attempts += 1
        if outcome.attempts > 1:
            outcome.retried = True
        try:
            answers = await invoke(pending, feedback)
        except Exception as error:
            outcome.errors.append(f"attempt {outcome.attempts}: {type(error).__name__}: {error}")
            outcome.last_error = error
            feedback = feedback_for_error(error)
            continue
        pending = _absorb(
            outcome, pending, answers,
            item_name=item_name, answer_name=answer_name, prefer=prefer,
        )
        if pending:
            feedback = feedback_for_missing([str(item_name(i)) for i in pending])
    outcome.unanswered = pending
    return outcome

"""Human in the loop + memory for column classification.

A person can CONFIRM the AI's label for a column or CORRECT it. The decision
is stored per connection + schema + table + column, and on every later scan
it is applied as a fixed rule after the AI (and after the cache), so the
same question is never asked twice.

If the column's data type has changed since the review, the old decision is
NOT applied: the column goes back to the review queue instead.
"""

from __future__ import annotations

from typing import Any, Iterable

from src.models.enums import DisplayClassification

CONFIRMED = "CONFIRMED"
CORRECTED = "CORRECTED"
# Values allowed by the live column_classifications CHECK constraints:
# verification_status IN (PROVISIONAL, REVIEWED, CONFIRMED, REJECTED) and
# classifier_type IN (GPT_4O, RULE_BASED, HUMAN_OVERRIDE). Any human decision
# (confirm or correct) makes the final label person-verified: CONFIRMED +
# HUMAN_OVERRIDE. Which of the two it was stays in classification_reviews.decision
# and in the reason text.
VERIFIED_BY_PERSON = "CONFIRMED"
HUMAN_CLASSIFIER = "HUMAN_OVERRIDE"


def column_key(schema_name: Any, table_name: Any, column_name: Any) -> tuple[str, str, str]:
    return tuple(str(part or "").strip().lower() for part in (schema_name, table_name, column_name))


def _same_type(reviewed: Any, current: Any) -> bool:
    """Unknown on either side counts as unchanged (nothing to compare)."""
    if not reviewed or not current:
        return True
    return " ".join(str(reviewed).split()).upper() == " ".join(str(current).split()).upper()


def _value(raw: Any) -> str:
    return str(getattr(raw, "value", raw) or "")


def apply_reviews(
    results: list,
    reviews: dict[tuple[str, str, str], dict[str, Any]],
    current_types: dict[tuple[str, str, str], Any],
) -> tuple[list, int, int]:
    """Apply remembered human decisions. Returns (results, applied, changed_since_review)."""
    if not reviews:
        return results, 0, 0
    applied = stale = 0
    updated = []
    for result in results:
        key = column_key(result.schema_name, result.table_name, result.column_name)
        review = reviews.get(key)
        if review is None:
            updated.append(result)
            continue

        if not _same_type(review.get("data_type"), current_types.get(key)):
            stale += 1
            note = (
                f"Column changed since a person reviewed it (data type was "
                f"{review.get('data_type')}, now {current_types.get(key)}); please review again."
            )
            reason = f"{result.reason} | {note}" if result.reason else note
            updated.append(result.model_copy(update={
                "needs_human_review": True,
                "reason": reason,
                "verification_status": "PROVISIONAL",
            }))
            continue

        applied += 1
        label = DisplayClassification(_value(review["display_classification"]).upper())
        decision = str(review.get("decision") or CONFIRMED).upper()
        subtype = review.get("sensitive_data_type") if label != DisplayClassification.PUBLIC else None
        reason = (
            "Confirmed by a person" if decision == CONFIRMED else "Corrected by a person"
        ) + (f": {review['note']}" if review.get("note") else "")
        updated.append(result.model_copy(update={
            "display_classification": label,
            "sensitive_data_type": subtype,
            "is_sensitive": label != DisplayClassification.PUBLIC,
            "confidence": 1.0,
            "needs_human_review": False,
            "reason": reason,
            "verification_status": VERIFIED_BY_PERSON,
        }))
    return updated, applied, stale


def current_data_types(profiles: Iterable[dict[str, Any]]) -> dict[tuple[str, str, str], Any]:
    return {
        column_key(p.get("schema_name"), p.get("table_name"), p.get("column_name")): p.get("data_type")
        for p in profiles
    }

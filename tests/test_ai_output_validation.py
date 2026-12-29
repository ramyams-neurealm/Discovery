"""Phase 1 - deterministic validation + bounded retry-with-feedback for the AI steps.

The AI model is replaced by scripted fakes, so these tests are fast, free and
deterministic. They check the harness around the model, not the model itself.
"""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableLambda

from src.agents import ai_output_guard as guard
from src.models.compliance_schemas import ColumnComplianceFinding, FrameworkBatchOutput
from src.models.enums import DisplayClassification
from src.models.schemas import ColumnClassificationItem, TableClassificationBatchResult

SETTINGS = SimpleNamespace(ai_output_max_retries=2, classification_confidence_threshold=0.85)


# --------------------------------------------------------------------------- #
# 1. The retry/validation loop on its own
# --------------------------------------------------------------------------- #

def item(name):
    return {"column_name": name}


def answer(name, value="x"):
    return SimpleNamespace(column_name=name, value=value)


def run(items, script, max_attempts=3, **kw):
    calls = []

    def invoke(pending, feedback):
        calls.append(([p["column_name"] for p in pending], feedback))
        step = script[len(calls) - 1]
        if isinstance(step, Exception):
            raise step
        return step(pending)

    outcome = guard.run_batch_with_retries(
        items, invoke,
        item_name=lambda i: i["column_name"],
        answer_name=lambda a: a.column_name,
        max_attempts=max_attempts, **kw,
    )
    return outcome, calls


class TestRetryLoop:
    def test_complete_first_answer_needs_one_call(self):
        outcome, calls = run([item("a"), item("b")], [lambda p: [answer("a"), answer("B ")]])
        assert outcome.complete and outcome.attempts == 1 and not outcome.retried
        assert calls == [(["a", "b"], "")]
        assert set(outcome.answers) == {"a", "b"}

    def test_only_missing_columns_are_asked_again_with_feedback(self):
        outcome, calls = run(
            [item("a"), item("b"), item("c")],
            [lambda p: [answer("a")], lambda p: [answer("b"), answer("c")]],
        )
        assert outcome.complete and outcome.attempts == 2 and outcome.retried
        assert calls[1][0] == ["b", "c"]
        assert "did not return a result for these columns: b, c" in calls[1][1]

    def test_error_then_success(self):
        outcome, calls = run([item("a")], [ValueError("bad json"), lambda p: [answer("a")]])
        assert outcome.complete and outcome.attempts == 2
        assert outcome.errors == ["attempt 1: ValueError: bad json"]
        assert "could not be used (ValueError)" in calls[1][1]

    def test_never_more_than_max_attempts(self):
        outcome, calls = run([item("a")], [RuntimeError("down")] * 5, max_attempts=3)
        assert len(calls) == 3 and outcome.attempts == 3
        assert [i["column_name"] for i in outcome.unanswered] == ["a"]
        assert not outcome.answers

    def test_unknown_column_names_are_ignored(self):
        outcome, _ = run([item("a")], [lambda p: [answer("a"), answer("ghost")]])
        assert set(outcome.answers) == {"a"}
        assert outcome.ignored_names == ["ghost"]

    def test_duplicate_answers_use_the_given_rule(self):
        outcome, _ = run(
            [item("a")],
            [lambda p: [answer("a", 1), answer("a", 5)]],
            prefer=lambda old, new: new if new.value > old.value else old,
        )
        assert outcome.answers["a"].value == 5

    @pytest.mark.parametrize(("value", "expected"), [(2, 3), (0, 1), (-4, 1), ("x", 3), (None, 3)])
    def test_max_attempts_from_settings(self, value, expected):
        assert guard.max_attempts_from(SimpleNamespace(ai_output_max_retries=value)) == expected
        assert guard.max_attempts_from(SimpleNamespace()) == 3

    def test_async_version_follows_the_same_rules(self):
        calls = []

        async def invoke(pending, feedback):
            calls.append([p["column_name"] for p in pending])
            if len(calls) == 1:
                return [answer("a")]
            return [answer("b")]

        outcome = asyncio.run(guard.arun_batch_with_retries(
            [item("a"), item("b")], invoke,
            item_name=lambda i: i["column_name"], answer_name=lambda a: a.column_name,
            max_attempts=3,
        ))
        assert outcome.complete and calls == [["a", "b"], ["b"]]

    def test_async_error_retries_then_gives_up(self):
        async def invoke(pending, feedback):
            raise TimeoutError("slow")

        outcome = asyncio.run(guard.arun_batch_with_retries(
            [item("a")], invoke,
            item_name=lambda i: i["column_name"], answer_name=lambda a: a.column_name,
            max_attempts=2,
        ))
        assert outcome.attempts == 2 and len(outcome.errors) == 2 and outcome.unanswered


# --------------------------------------------------------------------------- #
# Fake model: reads the column names out of the rendered prompt
# --------------------------------------------------------------------------- #

class FakeLLM:
    """Stands in for ChatOpenAI. ``script`` holds one function per call:
    fn(asked_column_names, prompt_text) -> structured answer, or an Exception."""

    def __init__(self, script, name_pattern):
        self.script = list(script)
        self.prompts: list[str] = []
        self.name_pattern = name_pattern

    def with_structured_output(self, _schema):
        def respond(prompt_value):
            text = prompt_value.to_string()
            self.prompts.append(text)
            step = self.script[len(self.prompts) - 1]
            if isinstance(step, Exception):
                raise step
            return step(re.findall(self.name_pattern, text), text)

        return RunnableLambda(respond)


def install_fake(monkeypatch, module, script, name_pattern):
    fake = FakeLLM(script, name_pattern)
    monkeypatch.setattr(module, "build_llm", lambda settings, key_vault: fake)
    return fake


# --------------------------------------------------------------------------- #
# 2. Compliance agent
# --------------------------------------------------------------------------- #

from src.agents import compliance_agent as ca  # noqa: E402

COMPLIANCE_NAMES = r"'column_name': '([^']+)'"


def cols(*names):
    return [{"column_name": n, "display_classification": "PII", "sensitive_data_type": "SSN"} for n in names]


def findings(names, status="Serious", extra=()):
    return FrameworkBatchOutput(
        framework_code="HIPAA",
        evaluations=[
            ColumnComplianceFinding(column_name=n, status=status, finding="f", recommendation="r")
            for n in list(names) + list(extra)
        ],
    )


class TestComplianceAgent:
    def test_skipped_column_is_asked_again_and_then_answered(self, monkeypatch):
        fake = install_fake(monkeypatch, ca, [
            lambda asked, _: findings(asked[:1]),          # skips the 2nd column
            lambda asked, _: findings(asked, "Critical"),
        ], COMPLIANCE_NAMES)
        result = ca.ComplianceAgent(SETTINGS, None).evaluate_framework("hipaa", "patient", cols("ssn", "dob"))

        assert [(f.column_name, f.status) for f in result.evaluations] == [("ssn", "Serious"), ("dob", "Critical")]
        assert len(fake.prompts) == 2
        assert "did not return a result for these columns: dob" in fake.prompts[1]
        assert "'column_name': 'ssn'" not in fake.prompts[1]  # only the missing column is re-sent

    def test_ai_failing_every_time_gives_needs_review_not_good(self, monkeypatch):
        install_fake(monkeypatch, ca, [RuntimeError("rate limit")] * 3, COMPLIANCE_NAMES)
        result = ca.ComplianceAgent(SETTINGS, None).evaluate_framework("GDPR", "patient", cols("ssn"))

        (only,) = result.evaluations
        assert only.status == "Needs review"
        assert only.table_name == "patient" and only.column_name == "ssn"
        assert "could not be completed" in only.finding and "3 attempt(s)" in only.finding

    def test_duplicates_keep_the_stricter_rating_and_unknown_columns_are_dropped(self, monkeypatch):
        def answer_twice(asked, _):
            out = findings(asked, "Good")
            out.evaluations.append(ColumnComplianceFinding(column_name="SSN", status="Critical", finding="f", recommendation="r"))
            out.evaluations.append(ColumnComplianceFinding(column_name="made_up", status="Good", finding="f", recommendation="r"))
            return out

        install_fake(monkeypatch, ca, [answer_twice], COMPLIANCE_NAMES)
        result = ca.ComplianceAgent(SETTINGS, None).evaluate_framework("HIPAA", "patient", cols("ssn"))
        assert [(f.column_name, f.status, f.table_name) for f in result.evaluations] == [("ssn", "Critical", "patient")]

    def test_first_prompt_has_no_feedback_text(self, monkeypatch):
        fake = install_fake(monkeypatch, ca, [lambda asked, _: findings(asked)], COMPLIANCE_NAMES)
        ca.ComplianceAgent(SETTINGS, None).evaluate_framework("HIPAA", "patient", cols("ssn"))
        assert "IMPORTANT" not in fake.prompts[0]

    def test_async_wrapper_returns_the_same_result(self, monkeypatch):
        install_fake(monkeypatch, ca, [lambda asked, _: findings(asked)], COMPLIANCE_NAMES)
        result = asyncio.run(ca.ComplianceAgent(SETTINGS, None).evaluate_framework_async("HIPAA", "t", cols("a")))
        assert [f.column_name for f in result.evaluations] == ["a"]


# --------------------------------------------------------------------------- #
# 3. Compliance service: a failed framework is never shown as "no columns in scope"
# --------------------------------------------------------------------------- #

from src.services import compliance_service as cs  # noqa: E402


class TestComplianceService:
    def test_failed_framework_keeps_its_columns_as_needs_review(self, monkeypatch):
        monkeypatch.setattr(cs, "filter_columns_for_framework", lambda fw, columns, dependency_edges=None: columns)
        service = cs.ComplianceService(SETTINGS, None)

        async def boom(fw, table, columns):
            raise RuntimeError("model unavailable")

        monkeypatch.setattr(service.agent, "evaluate_framework_async", boom)
        (result,) = asyncio.run(service.evaluate_run_compliance("run-1", "patient", cols("ssn", "dob"), ["HIPAA"]))

        assert result.framework_code == "HIPAA"
        assert [f.status for f in result.findings] == ["Needs review", "Needs review"]
        assert result.metrics.assessment_status.value == "ASSESSED"  # not NO_COLUMNS_IN_SCOPE
        assert result.metrics.total_in_scope == 2

    def test_framework_with_no_columns_in_scope_is_still_reported_as_such(self, monkeypatch):
        monkeypatch.setattr(cs, "filter_columns_for_framework", lambda fw, columns, dependency_edges=None: [])
        (result,) = asyncio.run(cs.ComplianceService(SETTINGS, None).evaluate_run_compliance("r", "t", cols("a"), ["PCI_DSS"]))
        assert result.metrics.assessment_status.value == "NO_COLUMNS_IN_SCOPE"


# --------------------------------------------------------------------------- #
# 4. Classification agent
# --------------------------------------------------------------------------- #

from src.agents import classification_agent as cla  # noqa: E402

CLASSIFICATION_NAMES = r'"column_name": "([^"]+)"'


def classified(asked, cls=DisplayClassification.PII):
    return TableClassificationBatchResult(
        table_name="patient",
        classifications=[
            ColumnClassificationItem(column_name=n, display_classification=cls, confidence=0.95, reason="r")
            for n in asked
        ],
    )


def table_cols(*names):
    return [{"column_name": n, "data_type": "text"} for n in names]


class TestClassificationAgent:
    def test_skipped_column_is_asked_again(self, monkeypatch):
        fake = install_fake(monkeypatch, cla, [
            lambda asked, _: classified(asked[:1]),
            lambda asked, _: classified(asked, DisplayClassification.PHI),
        ], CLASSIFICATION_NAMES)
        results = cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email", "diagnosis"))

        assert [(r.column_name, r.display_classification) for r in results] == [
            ("email", DisplayClassification.PII), ("diagnosis", DisplayClassification.PHI),
        ]
        assert "did not return a result for these columns: diagnosis" in fake.prompts[1]

    def test_column_never_answered_is_flagged_for_review(self, monkeypatch):
        install_fake(monkeypatch, cla, [lambda asked, _: classified(["email"])] * 3, CLASSIFICATION_NAMES)
        results = cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email", "notes"))
        notes = results[1]
        assert notes.column_name == "notes" and notes.needs_human_review is True
        assert "after retries" in notes.reason

    def test_table_the_ai_never_answers_fails_loudly(self, monkeypatch):
        install_fake(monkeypatch, cla, [RuntimeError("rate limit")] * 3, CLASSIFICATION_NAMES)
        with pytest.raises(RuntimeError, match="after 3 attempt"):
            cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email"))

    def test_temporary_error_is_retried_async(self, monkeypatch):
        fake = install_fake(monkeypatch, cla, [
            RuntimeError("timeout"),
            lambda asked, _: classified(asked),
        ], CLASSIFICATION_NAMES)
        results = asyncio.run(cla.DataClassificationAgent(SETTINGS, None).classify_table_async(
            "hc", "patient", 1, table_cols("email"), semaphore=asyncio.Semaphore(1),
        ))
        assert [r.column_name for r in results] == ["email"] and len(fake.prompts) == 2

    def test_async_without_semaphore_and_many_tables(self, monkeypatch):
        install_fake(monkeypatch, cla, [lambda asked, _: classified(asked)] * 2, CLASSIFICATION_NAMES)
        results = asyncio.run(cla.DataClassificationAgent(SETTINGS, None).classify_tables_async({
            ("hc", "patient", 1): table_cols("email"),
            ("hc", "visit", 2): table_cols("visit_date"),
        }))
        assert sorted(r.column_name for r in results) == ["email", "visit_date"]

    def test_payload_sent_to_the_ai_is_valid_json_per_column(self, monkeypatch):
        fake = install_fake(monkeypatch, cla, [lambda asked, _: classified(asked)], CLASSIFICATION_NAMES)
        cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email"))
        start = fake.prompts[0].index("[{")
        payload = json.loads(fake.prompts[0][start:fake.prompts[0].index("}]", start) + 2])
        assert payload[0]["column_name"] == "email"


class TestRemainingEdges:
    def test_duplicate_answers_keep_the_first_by_default(self):
        outcome, _ = run([item("a")], [lambda p: [answer("a", 1), answer("a", 2)]])
        assert outcome.answers["a"].value == 1

    def test_classification_ignores_answers_for_columns_not_asked(self, monkeypatch):
        install_fake(monkeypatch, cla, [lambda asked, _: classified(asked + ["ghost"])], CLASSIFICATION_NAMES)
        results = cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email"))
        assert [r.column_name for r in results] == ["email"]

    def test_async_compliance_passes_unexpected_errors_up(self, monkeypatch):
        agent = ca.ComplianceAgent(SETTINGS, None)

        def broken(*args):
            raise KeyError("bug")

        monkeypatch.setattr(agent, "evaluate_framework", broken)
        with pytest.raises(KeyError):
            asyncio.run(agent.evaluate_framework_async("HIPAA", "t", cols("a")))

    def test_async_table_without_a_concurrency_limit(self, monkeypatch):
        install_fake(monkeypatch, cla, [lambda asked, _: classified(asked)], CLASSIFICATION_NAMES)
        results = asyncio.run(cla.DataClassificationAgent(SETTINGS, None).classify_table_async("hc", "patient", 1, table_cols("email")))
        assert [r.column_name for r in results] == ["email"]

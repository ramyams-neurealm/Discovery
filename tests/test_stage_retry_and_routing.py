"""Phase 4 - graph engineering (skip steps a run does not need) and loop
engineering (retry a step after a temporary error, bounded).

Nothing here talks to OpenAI or a database: agents and the repository are
fakes, and waiting between attempts is replaced so the tests run instantly.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from src.agents import ai_usage as au
from src.agents import classification_agent as cla
from src.agents.ai_output_guard import run_batch_with_retries
from src.orchestration import stage_retry as sr
from src.orchestration import supervisor as sup
from src.repositories.discovery_repository import DiscoveryRepository
from tests.test_ai_output_validation import CLASSIFICATION_NAMES, SETTINGS, install_fake, table_cols
from tests.test_ai_usage import FakeDatabase

REQUEST = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")


def rate_limit(body_code: str):
    response = httpx.Response(429, request=REQUEST)
    return openai.RateLimitError("rate limited", response=response, body={"code": body_code})


# --------------------------------------------------------------------------- #
# 1. Which errors are temporary
# --------------------------------------------------------------------------- #

class TestTemporaryErrors:
    @pytest.mark.parametrize("error", [
        ConnectionError("connection reset by peer"),
        TimeoutError("timed out"),
        openai.APIConnectionError(request=REQUEST),
        openai.APITimeoutError(request=REQUEST),
        rate_limit("rate_limit_exceeded"),
        openai.InternalServerError("down", response=httpx.Response(503, request=REQUEST), body=None),
        OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly")),
        httpx.ReadTimeout("read timed out"),
    ])
    def test_temporary(self, error):
        assert sr.is_temporary_error(error) is True

    @pytest.mark.parametrize("error", [
        ValueError("bad data"),
        KeyError("column_id"),
        RuntimeError("bug"),
        ProgrammingError("SELECT x", {}, Exception("column x does not exist")),
        rate_limit("insufficient_quota"),  # no AI credit left: waiting will not help
        OperationalError("connect", {}, Exception("password authentication failed for user")),
    ])
    def test_not_temporary(self, error):
        assert sr.is_temporary_error(error) is False

    def test_cause_is_followed(self):
        try:
            try:
                raise openai.APITimeoutError(request=REQUEST)
            except Exception as inner:
                raise RuntimeError("Table classification failed after 3 attempt(s)") from inner
        except RuntimeError as outer:
            assert sr.is_temporary_error(outer) is True
            assert sr.describe_error(outer) == "APITimeoutError"

    def test_error_raised_while_handling_another_is_followed(self):
        try:
            try:
                raise ConnectionError("dropped")
            except ConnectionError:
                raise RuntimeError("wrapper")
        except RuntimeError as outer:
            assert sr.is_temporary_error(outer) is True

    def test_dropped_database_connection_flag(self):
        error = RuntimeError("dbapi error")
        error.connection_invalidated = True
        assert sr.is_temporary_error(error) is True

    def test_same_class_name_from_unknown_library_is_not_trusted(self):
        OperationalError_ = type("OperationalError", (Exception,), {"__module__": "somelib.errors"})
        assert sr.is_temporary_error(OperationalError_("x")) is False

    def test_describe_falls_back_to_own_class(self):
        assert sr.describe_error(ValueError("x")) == "ValueError"

    def test_chain_loop_does_not_hang(self):
        first, second = RuntimeError("a"), RuntimeError("b")
        first.__cause__, second.__cause__ = second, first
        assert sr.is_temporary_error(first) is False


class TestRetrySettings:
    def test_defaults(self):
        assert sr.retry_settings(None) == (2, 5.0)

    def test_from_settings(self):
        settings = SimpleNamespace(discovery_stage_max_retries=4, discovery_stage_retry_delay_seconds=1)
        assert sr.retry_settings(settings) == (4, 1.0)

    def test_never_negative(self):
        settings = SimpleNamespace(discovery_stage_max_retries=-3, discovery_stage_retry_delay_seconds=-1)
        assert sr.retry_settings(settings) == (0, 0.0)

    def test_bad_values_use_defaults(self):
        settings = SimpleNamespace(discovery_stage_max_retries="many", discovery_stage_retry_delay_seconds=None)
        assert sr.retry_settings(settings) == (2, 5.0)


# --------------------------------------------------------------------------- #
# 2. The real cause reaches the stage (so a timeout is seen as temporary)
# --------------------------------------------------------------------------- #

class TestCauseIsKept:
    def test_batch_outcome_keeps_last_error(self):
        boom = TimeoutError("slow")
        outcome = run_batch_with_retries(
            [{"n": "a"}], lambda *_: (_ for _ in ()).throw(boom),
            item_name=lambda i: i["n"], answer_name=lambda a: a, max_attempts=2,
        )
        assert outcome.last_error is boom and outcome.answers == {}

    def test_classification_failure_is_raised_from_the_ai_error(self, monkeypatch):
        boom = openai.APIConnectionError(request=REQUEST)
        install_fake(monkeypatch, cla, [boom] * 3, CLASSIFICATION_NAMES)
        with pytest.raises(RuntimeError, match="after 3 attempt") as caught:
            cla.DataClassificationAgent(SETTINGS, None).classify_table("hc", "patient", 1, table_cols("email"))
        assert caught.value.__cause__ is boom
        assert sr.is_temporary_error(caught.value) is True


# --------------------------------------------------------------------------- #
# 3. The retry loop
# --------------------------------------------------------------------------- #

def make_supervisor(repository=None, **settings):
    return sup.DiscoverySupervisor(
        metadata_agent=MagicMock(**{"run.return_value": {}}),
        classification_agent=SimpleNamespace(settings=SimpleNamespace(**settings)),
        dependency_agent=MagicMock(),
        compliance_service=MagicMock(),
        compliance_repository=MagicMock(),
        report_agent=MagicMock(**{"build.return_value": {}}),
        repository=repository or MagicMock(),
    )


@pytest.fixture
def waits(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(sup.time, "sleep", slept.append)
    return slept


def scripted(*steps):
    """A stage that raises / returns the given steps in order."""
    calls = []

    def node(state):
        step = steps[len(calls)]
        calls.append(step)
        if isinstance(step, BaseException):
            raise step
        return {**state, "result": step}

    node.calls = calls
    return node


STATE = {"discovery_run_id": "run-1"}


class TestStageRetry:
    def test_temporary_error_then_success(self, waits):
        repository = MagicMock()
        node = scripted(ConnectionError("reset"), "ok")
        run = make_supervisor(repository)._with_stage_retry("COLUMN_CLASSIFICATION", node, lambda s: True)
        assert run(STATE) == {"discovery_run_id": "run-1", "result": "ok"}
        assert len(node.calls) == 2 and waits == [5.0]
        repository.mark_stage_retry.assert_called_once_with(
            "run-1", "COLUMN_CLASSIFICATION", 2,
            "Temporary error (ConnectionError); retrying in 5s - attempt 2 of 3",
        )
        repository.update_run_status.assert_called_once_with("run-1", "RUNNING", "COLUMN_CLASSIFICATION", 40)

    def test_gives_up_after_last_attempt_and_waits_longer_each_time(self, waits):
        repository = MagicMock()
        node = scripted(TimeoutError("a"), TimeoutError("b"), TimeoutError("c"))
        run = make_supervisor(repository)._with_stage_retry("REGULATORY_COMPLIANCE", node, lambda s: True)
        with pytest.raises(TimeoutError, match="c"):
            run(STATE)
        assert len(node.calls) == 3 and waits == [5.0, 10.0]
        assert [c.args[2] for c in repository.mark_stage_retry.call_args_list] == [2, 3]
        assert repository.update_run_status.call_args.args[3] == 78

    def test_permanent_error_fails_at_once(self, waits):
        repository = MagicMock()
        node = scripted(ValueError("bad data"), "never")
        run = make_supervisor(repository)._with_stage_retry("DEPENDENCY_MAPPING", node, lambda s: True)
        with pytest.raises(ValueError):
            run(STATE)
        assert len(node.calls) == 1 and waits == []
        repository.mark_stage_retry.assert_not_called()

    def test_permanent_error_on_a_later_attempt_stops_the_loop(self, waits):
        node = scripted(ConnectionError("reset"), KeyError("x"), "never")
        run = make_supervisor()._with_stage_retry("DEPENDENCY_MAPPING", node, lambda s: True)
        with pytest.raises(KeyError):
            run(STATE)
        assert len(node.calls) == 2 and waits == [5.0]

    def test_retries_can_be_turned_off(self, waits):
        node = scripted(ConnectionError("reset"), "never")
        supervisor = make_supervisor(discovery_stage_max_retries=0)
        run = supervisor._with_stage_retry("COLUMN_CLASSIFICATION", node, lambda s: True)
        with pytest.raises(ConnectionError):
            run(STATE)
        assert len(node.calls) == 1 and waits == []

    def test_settings_change_attempts_and_wait(self, waits):
        node = scripted(*[ConnectionError("x")] * 4, "ok")
        supervisor = make_supervisor(discovery_stage_max_retries=4, discovery_stage_retry_delay_seconds=2)
        run = supervisor._with_stage_retry("COLUMN_CLASSIFICATION", node, lambda s: True)
        assert run(STATE)["result"] == "ok"
        assert waits == [2.0, 4.0, 6.0, 8.0]

    def test_step_not_needed_is_not_retried(self, waits):
        node = scripted(ConnectionError("x"), "never")
        run = make_supervisor()._with_stage_retry("COLUMN_CLASSIFICATION", node, lambda s: False)
        with pytest.raises(ConnectionError):
            run(STATE)
        assert len(node.calls) == 1 and waits == []

    def test_status_update_failure_does_not_stop_the_retry(self, waits):
        repository = MagicMock()
        repository.mark_stage_retry.side_effect = RuntimeError("db busy")
        node = scripted(ConnectionError("x"), "ok")
        run = make_supervisor(repository)._with_stage_retry("COLUMN_CLASSIFICATION", node, lambda s: True)
        assert run(STATE)["result"] == "ok"

    def test_ai_usage_adds_up_across_attempts(self, waits, monkeypatch):
        repository = MagicMock()
        supervisor = make_supervisor(repository)
        attempts = []

        def classify(state):
            au.current_tracker().record_call(seconds=1, ok=True, input_tokens=100, output_tokens=10)
            attempts.append(1)
            if len(attempts) == 1:
                raise ConnectionError("reset")
            return state

        monkeypatch.setattr(supervisor, "_classify", classify)
        graph = supervisor._build_graph()
        graph.invoke({**STATE, "connection_id": 7, "source_connection": None, "effective_scopes": ["COLUMN_CLASSIFICATION"], "selected_frameworks": []})
        repository.save_stage_ai_usage.assert_called_once()
        saved = repository.save_stage_ai_usage.call_args.args[2]
        assert saved["ai_calls"] == 2 and saved["total_tokens"] == 220


# --------------------------------------------------------------------------- #
# 4. Routing: steps a run does not need are never entered
# --------------------------------------------------------------------------- #

def traced_supervisor(monkeypatch):
    """Supervisor whose stage methods only record that they were entered."""
    visited: list[str] = []

    def recorder(name):
        def node(self, state):
            visited.append(name)
            return state
        return node

    for method in ("_metadata", "_classify", "_dependencies", "_compliance", "_report"):
        monkeypatch.setattr(sup.DiscoverySupervisor, method, recorder(method.strip("_")))
    return make_supervisor(), visited


class TestRouting:
    @pytest.mark.parametrize("scopes, frameworks, expected", [
        ([], [], ["metadata", "report"]),
        (["DEPENDENCY_MAP"], [], ["metadata", "dependencies", "report"]),
        (["COLUMN_CLASSIFICATION"], [], ["metadata", "classify", "report"]),
        (["COLUMN_CLASSIFICATION", "DEPENDENCY_MAP"], [], ["metadata", "classify", "dependencies", "report"]),
        # Frameworks switch on classification + compliance (rule in invoke()).
        ([], ["GDPR"], ["metadata", "classify", "compliance", "report"]),
        (["DEPENDENCY_MAP", "REGULATORY_COMPLIANCE"], [],
         ["metadata", "classify", "dependencies", "compliance", "report"]),
    ])
    def test_only_needed_steps_run(self, monkeypatch, scopes, frameworks, expected):
        supervisor, visited = traced_supervisor(monkeypatch)
        supervisor.invoke("run-1", 7, scopes, source_connection=None, selected_frameworks=frameworks)
        assert visited == expected

    def test_route_targets(self):
        route, targets = sup.DiscoverySupervisor._route_after("metadata_and_profiling")
        assert targets == ["classification", "dependency_mapping", "compliance", "report"]
        assert route({"effective_scopes": ["DEPENDENCY_MAP"]}) == "dependency_mapping"
        route, targets = sup.DiscoverySupervisor._route_after("dependency_mapping")
        assert targets == ["compliance", "report"]
        assert route({"effective_scopes": [], "selected_frameworks": ["HIPAA"]}) == "compliance"
        route, targets = sup.DiscoverySupervisor._route_after("compliance")
        assert targets == ["report"] and route({}) == "report"

    def test_graph_has_no_fixed_chain_between_steps(self):
        edges = {(e.source, e.target, e.conditional) for e in make_supervisor().graph.get_graph().edges}
        assert ("metadata_and_profiling", "report", True) in edges
        assert ("classification", "dependency_mapping", False) not in edges


# --------------------------------------------------------------------------- #
# 5. Repository
# --------------------------------------------------------------------------- #

class TestRepository:
    def test_retry_puts_stage_back_to_running_with_attempt_number(self):
        database = FakeDatabase()
        DiscoveryRepository(database).mark_stage_retry("run-1", "COLUMN_CLASSIFICATION", 2, "retrying")
        sql, params = database.executed[0]
        assert "stage_status = 'RUNNING'" in sql and "attempt_number = CAST(:attempt_number AS INTEGER)" in sql
        assert "completed_at = NULL" in sql and "error_message = NULL" in sql
        assert params == {"run_id": "run-1", "stage_name": "COLUMN_CLASSIFICATION",
                          "attempt_number": 2, "message": "retrying"}

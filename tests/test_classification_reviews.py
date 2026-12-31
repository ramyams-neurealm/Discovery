"""Phase 5 - human in the loop + memory for column classification.

A person confirms or corrects a column's label; the decision is remembered
per connection + column and applied as a fixed rule on every later scan.
No test talks to OpenAI or a real database.
"""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import ProgrammingError

from src.api import routes
from src.api.dependencies import get_database
from src.models.enums import DisplayClassification as DC
from src.models.schemas import ClassificationResult, ReviewClassificationRequest
from src.orchestration import supervisor as sup
from src.repositories.discovery_repository import DiscoveryRepository
from src.tools import classification_reviews as cr


def result(column="email", label=DC.PII, subtype="EMAIL", table="patient", **extra):
    fields = dict(
        object_id=1, schema_name="hc", table_name=table, column_name=column,
        display_classification=label, sensitive_data_type=subtype,
        is_sensitive=label != DC.PUBLIC, confidence=0.6, needs_human_review=True,
        reason="AI was unsure",
    )
    return ClassificationResult(**{**fields, **extra})


def review(label="PHI", subtype="DIAGNOSIS", decision="CORRECTED", data_type="text", note=None):
    return {
        "display_classification": label, "sensitive_data_type": subtype,
        "decision": decision, "data_type": data_type, "note": note,
    }


KEY = ("hc", "patient", "email")


# --------------------------------------------------------------------------- #
# 1. Applying remembered decisions
# --------------------------------------------------------------------------- #

class TestApplyReviews:
    def test_no_reviews_changes_nothing(self):
        results = [result()]
        assert cr.apply_reviews(results, {}, {}) == (results, 0, 0)

    def test_correction_wins_over_the_ai(self):
        [out], applied, stale = cr.apply_reviews(
            [result()], {KEY: review(note="lab result field")}, {KEY: "text"}
        )
        assert (applied, stale) == (1, 0)
        assert out.display_classification == DC.PHI and out.sensitive_data_type == "DIAGNOSIS"
        assert out.is_sensitive is True and out.confidence == 1.0
        assert out.needs_human_review is False and out.verification_status == "CONFIRMED"
        assert out.reason == "Corrected by a person: lab result field"

    def test_confirmation_keeps_label_and_clears_review(self):
        [out], applied, _ = cr.apply_reviews(
            [result()], {KEY: review("PII", "EMAIL", "CONFIRMED")}, {}
        )
        assert applied == 1 and out.display_classification == DC.PII
        assert out.verification_status == "CONFIRMED" and out.reason == "Confirmed by a person"
        assert out.needs_human_review is False

    def test_public_means_not_sensitive_and_no_subtype(self):
        [out], _, _ = cr.apply_reviews([result()], {KEY: review("public", "EMAIL")}, {})
        assert out.display_classification == DC.PUBLIC
        assert out.is_sensitive is False and out.sensitive_data_type is None

    def test_names_match_ignoring_case_and_spaces(self):
        res = result(column=" Email ", table="Patient")
        [out], applied, _ = cr.apply_reviews([res], {KEY: review()}, {})
        assert applied == 1 and out.display_classification == DC.PHI

    def test_same_type_written_differently_still_applies(self):
        [out], applied, stale = cr.apply_reviews(
            [result()], {KEY: review(data_type="character  varying")}, {KEY: "CHARACTER VARYING"}
        )
        assert (applied, stale) == (1, 0)

    def test_changed_data_type_goes_back_to_review(self):
        original = result(label=DC.PII, needs_human_review=False)
        [out], applied, stale = cr.apply_reviews([original], {KEY: review()}, {KEY: "integer"})
        assert (applied, stale) == (0, 1)
        assert out.display_classification == DC.PII  # old decision NOT applied
        assert out.needs_human_review is True and out.verification_status == "PROVISIONAL"
        assert out.reason.startswith("AI was unsure | Column changed since a person reviewed it")
        assert "was text, now integer" in out.reason

    def test_changed_column_without_ai_reason(self):
        original = result().model_copy(update={"reason": None})
        [out], _, _ = cr.apply_reviews([original], {KEY: review()}, {KEY: "integer"})
        assert out.reason.startswith("Column changed since a person reviewed it")

    def test_unknown_type_counts_as_unchanged(self):
        [out], applied, _ = cr.apply_reviews([result()], {KEY: review(data_type=None)}, {KEY: "integer"})
        assert applied == 1

    def test_other_columns_untouched(self):
        other = result(column="name")
        [out_email, out_name], applied, _ = cr.apply_reviews([result(), other], {KEY: review()}, {})
        assert applied == 1 and out_name is other

    def test_current_data_types(self):
        types = cr.current_data_types([{"schema_name": "HC", "table_name": "Patient",
                                        "column_name": "Email", "data_type": "text"}])
        assert types == {KEY: "text"}


class TestRequestModel:
    def test_correct_needs_a_label(self):
        with pytest.raises(ValidationError, match="display_classification is required"):
            ReviewClassificationRequest(decision="CORRECT")

    def test_confirm_needs_nothing_else(self):
        assert ReviewClassificationRequest(decision="CONFIRM").display_classification is None

    def test_unknown_decision_or_label_rejected(self):
        with pytest.raises(ValidationError):
            ReviewClassificationRequest(decision="DELETE")
        with pytest.raises(ValidationError):
            ReviewClassificationRequest(decision="CORRECT", display_classification="SECRET")

    def test_classification_result_defaults_to_ai_answer(self):
        assert result().verification_status == "PROVISIONAL"


# --------------------------------------------------------------------------- #
# 2. API endpoints
# --------------------------------------------------------------------------- #

CURRENT = {
    "classification_id": 42, "schema_name": "hc", "table_name": "patient", "column_name": "email",
    "data_type": "text", "display_classification": "PII", "sensitive_data_type": "EMAIL",
    "connection_id": 125,
}


@pytest.fixture
def api(monkeypatch):
    repository = MagicMock()
    repository.get_run.return_value = {"discovery_run_id": "x"}
    repository.get_classification_for_review.return_value = dict(CURRENT)
    monkeypatch.setattr(routes, "_get_repository", lambda database: repository)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_database] = lambda: None
    return TestClient(app), repository


RUN = "14e3afd2-1b96-4370-8437-3bc177d0cb65"


class TestApi:
    def test_review_queue(self, api):
        client, repository = api
        repository.get_review_queue.return_value = [{"classification_id": 42}]
        body = client.get(f"/discovery-runs/{RUN}/review-queue").json()
        assert body == {"discovery_run_id": RUN, "total": 1, "items": [{"classification_id": 42}]}

    def test_unknown_run_is_404(self, api):
        client, repository = api
        repository.get_run.return_value = None
        assert client.get(f"/discovery-runs/{RUN}/review-queue").status_code == 404

    def test_confirm_keeps_the_ai_label(self, api):
        client, repository = api
        response = client.patch(f"/discovery-runs/{RUN}/classifications/42", json={"decision": "CONFIRM"})
        assert response.status_code == 200
        args = repository.save_classification_review.call_args.args
        assert args[2:] == ("CONFIRMED", "PII", "EMAIL", None)
        assert response.json()["column"] == "hc.patient.email"

    def test_correct_with_clean_subtype_and_note(self, api):
        client, repository = api
        response = client.patch(f"/discovery-runs/{RUN}/classifications/42", json={
            "decision": "CORRECT", "display_classification": "PHI",
            "sensitive_data_type": " diagnosis ", "note": "  lab   field ",
        })
        assert response.status_code == 200
        assert repository.save_classification_review.call_args.args[2:] == (
            "CORRECTED", "PHI", "DIAGNOSIS", "lab field")

    def test_correct_to_public_drops_subtype(self, api):
        client, repository = api
        client.patch(f"/discovery-runs/{RUN}/classifications/42", json={
            "decision": "CORRECT", "display_classification": "PUBLIC", "sensitive_data_type": "EMAIL"})
        assert repository.save_classification_review.call_args.args[2:] == ("CORRECTED", "PUBLIC", None, None)

    def test_blank_subtype_and_note_become_empty(self, api):
        client, repository = api
        client.patch(f"/discovery-runs/{RUN}/classifications/42", json={
            "decision": "CORRECT", "display_classification": "PII", "sensitive_data_type": "  ", "note": "   "})
        assert repository.save_classification_review.call_args.args[2:] == ("CORRECTED", "PII", None, None)

    def test_correct_without_label_is_rejected(self, api):
        client, repository = api
        response = client.patch(f"/discovery-runs/{RUN}/classifications/42", json={"decision": "CORRECT"})
        assert response.status_code == 422
        repository.save_classification_review.assert_not_called()

    def test_unknown_classification_is_404(self, api):
        client, repository = api
        repository.get_classification_for_review.return_value = None
        response = client.patch(f"/discovery-runs/{RUN}/classifications/9", json={"decision": "CONFIRM"})
        assert response.status_code == 404
        assert response.json()["detail"]["error_code"] == "CLASSIFICATION_NOT_FOUND"

    def test_missing_table_gives_clear_503(self, api):
        client, repository = api
        repository.save_classification_review.side_effect = ProgrammingError("INSERT", {}, Exception("no table"))
        response = client.patch(f"/discovery-runs/{RUN}/classifications/42", json={"decision": "CONFIRM"})
        assert response.status_code == 503
        assert "sql/019" in response.json()["detail"]["message"]


# --------------------------------------------------------------------------- #
# 3. Repository SQL
# --------------------------------------------------------------------------- #

class FakeDatabase:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.executed: list[tuple[str, dict]] = []
        self.connections = 0

    @contextmanager
    def connect(self):
        self.connections += 1
        database = self

        class Connection:
            def execute(self, query, params):
                database.executed.append((str(query), params))
                rows = database.rows
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None),
                    scalar_one=lambda: 7,
                )

        yield Connection()


class TestRepository:
    def test_queue_lists_only_columns_needing_review(self):
        database = FakeDatabase([{"classification_id": 1, "confidence": 0.555}])
        items = DiscoveryRepository(database).get_review_queue("run-1")
        assert items == [{"classification_id": 1, "confidence": 56}]
        assert "cls.needs_human_review = TRUE" in database.executed[0][0]

    def test_queue_with_no_confidence(self):
        items = DiscoveryRepository(FakeDatabase([{"confidence": None}])).get_review_queue("r")
        assert items == [{"confidence": 0}]

    def test_get_one_for_review(self):
        database = FakeDatabase([{"classification_id": 42, "connection_id": 125}])
        repo = DiscoveryRepository(database)
        assert repo.get_classification_for_review("run-1", 42)["connection_id"] == 125
        assert database.executed[0][1] == {"run_id": "run-1", "classification_id": 42}
        assert DiscoveryRepository(FakeDatabase()).get_classification_for_review("run-1", 42) is None

    def test_review_is_remembered_and_applied_in_one_transaction(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification_review(
            "run-1", dict(CURRENT), "CORRECTED", "PHI", "DIAGNOSIS", "lab field")
        assert database.connections == 1 and len(database.executed) == 2
        (remember_sql, remember), (apply_sql, apply) = database.executed
        assert "INSERT INTO demooc28.classification_reviews" in remember_sql
        assert "ON CONFLICT (connection_id, LOWER(schema_name), LOWER(table_name), LOWER(column_name))" in remember_sql
        assert remember["ai_display_classification"] == "PII" and remember["decision"] == "CORRECTED"
        assert remember["connection_id"] == 125 and remember["data_type"] == "text"
        assert "UPDATE demooc28.column_classifications" in apply_sql and "needs_human_review = FALSE" in apply_sql
        assert "verification_status = 'CONFIRMED'" in apply_sql and "classifier_type = 'HUMAN_OVERRIDE'" in apply_sql
        assert apply["review_reason"] == "Corrected by a person: lab field"
        assert apply["is_sensitive"] is True and apply["classification_id"] == 42

    def test_confirm_without_note_and_public_not_sensitive(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification_review("r", dict(CURRENT), "CONFIRMED", "PUBLIC", None, None)
        apply = database.executed[1][1]
        assert apply["review_reason"] == "Confirmed by a person" and apply["is_sensitive"] is False

    def test_reviews_keyed_by_lower_case_names(self):
        row = {"schema_name": "HC", "table_name": "Patient", "column_name": "Email", "decision": "CORRECTED"}
        reviews = DiscoveryRepository(FakeDatabase([row])).get_classification_reviews_for_connection(125)
        assert reviews == {KEY: row}

    def test_human_decision_is_saved_as_human(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification(
            "run-1", 5, result(verification_status="CORRECTED"))
        params = database.executed[0][1]
        assert params["classifier_type"] == "HUMAN_OVERRIDE" and params["verification_status"] == "CONFIRMED"

    def test_unknown_status_is_saved_as_provisional(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification("run-1", 5, result(verification_status="maybe"))
        params = database.executed[0][1]
        assert params["classifier_type"] == "GPT_4O" and params["verification_status"] == "PROVISIONAL"

    def test_ai_answer_is_saved_as_provisional(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification("run-1", 5, result())
        params = database.executed[0][1]
        assert params["classifier_type"] == "GPT_4O" and params["verification_status"] == "PROVISIONAL"


# --------------------------------------------------------------------------- #
# 4. The Classification step uses remembered decisions
# --------------------------------------------------------------------------- #

def classify_state():
    columns = [{"column_name": "email", "data_type": "text"}, {"column_name": "name", "data_type": "text"}]
    profiles = [
        {"schema_name": "hc", "table_name": "patient", "object_id": 1, "column_name": c["column_name"],
         "column_id": i + 10, "data_type": c["data_type"]}
        for i, c in enumerate(columns)
    ]
    objects = [{"object_type": "TABLE", "schema_name": "hc", "object_name": "patient", "columns": columns}]
    return {"discovery_run_id": "run-1", "connection_id": 125, "effective_scopes": ["COLUMN_CLASSIFICATION"],
            "column_profiles": profiles, "objects": objects}


def classifying_supervisor(repository):
    async def classify_tables_async(tables_map, table_contexts=None):
        return [result("email"), result("name", label=DC.PII, subtype="NAME")]

    agent = SimpleNamespace(
        settings=SimpleNamespace(classification_cache_enabled=False),
        classify_tables_async=classify_tables_async,
    )
    return sup.DiscoverySupervisor(
        metadata_agent=MagicMock(), classification_agent=agent, dependency_agent=MagicMock(),
        compliance_service=MagicMock(), compliance_repository=MagicMock(),
        report_agent=MagicMock(), repository=repository,
    )


class TestClassificationStep:
    def test_remembered_decision_is_applied_and_reported(self):
        repository = MagicMock()
        repository.get_classification_reviews_for_connection.return_value = {KEY: review()}
        repository.save_classifications.side_effect = lambda run_id, results, ids: [r.model_dump() for r in results]
        state = classifying_supervisor(repository)._classify(classify_state())
        by_name = {r.column_name: r for r in state["classifications"]}
        assert by_name["email"].display_classification == DC.PHI
        assert by_name["email"].verification_status == "CONFIRMED"
        assert by_name["name"].verification_status == "PROVISIONAL"
        repository.get_classification_reviews_for_connection.assert_called_once_with(125)
        message = repository.update_stage.call_args_list[-1].args[3]
        assert message.endswith("1 column(s) use a person's earlier review.")

    def test_changed_column_is_reported(self):
        repository = MagicMock()
        repository.get_classification_reviews_for_connection.return_value = {KEY: review(data_type="integer")}
        repository.save_classifications.return_value = []
        classifying_supervisor(repository)._classify(classify_state())
        message = repository.update_stage.call_args_list[-1].args[3]
        assert "0 column(s) use a person's earlier review; 1 changed since review" in message

    def test_no_reviews_keeps_old_message(self):
        repository = MagicMock()
        repository.get_classification_reviews_for_connection.return_value = {}
        repository.save_classifications.return_value = []
        classifying_supervisor(repository)._classify(classify_state())
        assert "earlier review" not in repository.update_stage.call_args_list[-1].args[3]

    def test_missing_reviews_table_does_not_fail_the_scan(self):
        repository = MagicMock()
        repository.get_classification_reviews_for_connection.side_effect = RuntimeError("no table")
        repository.save_classifications.return_value = []
        state = classifying_supervisor(repository)._classify(classify_state())
        assert [r.verification_status for r in state["classifications"]] == ["PROVISIONAL", "PROVISIONAL"]


# --------------------------------------------------------------------------- #
# 5. Only values the live database accepts are ever written
# --------------------------------------------------------------------------- #

# Copied from the CHECK constraints on demooc28.column_classifications (read on 31-Dec).
LIVE_VERIFICATION_STATUS = {"PROVISIONAL", "REVIEWED", "CONFIRMED", "REJECTED"}
LIVE_CLASSIFIER_TYPE = {"GPT_4O", "RULE_BASED", "HUMAN_OVERRIDE"}


class TestLiveDatabaseRules:
    @pytest.mark.parametrize("status", ["PROVISIONAL", "CONFIRMED", "CORRECTED", "anything"])
    def test_saved_values_are_allowed(self, status):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification("r", 5, result(verification_status=status))
        params = database.executed[0][1]
        assert params["verification_status"] in LIVE_VERIFICATION_STATUS
        assert params["classifier_type"] in LIVE_CLASSIFIER_TYPE

    def test_review_update_values_are_allowed(self):
        database = FakeDatabase()
        DiscoveryRepository(database).save_classification_review("r", dict(CURRENT), "CORRECTED", "PHI", None, None)
        apply_sql = database.executed[1][0]
        status = apply_sql.split("verification_status = '")[1].split("'")[0]
        classifier = apply_sql.split("classifier_type = '")[1].split("'")[0]
        assert status in LIVE_VERIFICATION_STATUS and classifier in LIVE_CLASSIFIER_TYPE

    def test_applied_reviews_use_allowed_status(self):
        for decision in ("CONFIRMED", "CORRECTED"):
            [out], _, _ = cr.apply_reviews([result()], {KEY: review(decision=decision)}, {})
            assert out.verification_status in LIVE_VERIFICATION_STATUS

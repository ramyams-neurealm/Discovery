"""Tests for the remediation lifecycle in ComplianceRepository.

The logic under test is deterministic Python (no LLM involved):

* Mark Resolved / Apply Recommended Fix -> "Pending verification", never "Resolved".
* A claimed fix becomes VERIFIED ("Resolved") only when a later scan rates the
  column Good in EVERY framework of that run.
* Remediation decisions are shared across runs and connections only for the same
  column: same host + port + database + schema + table + column.
* Accepted risk and In progress carry over to new runs.
* Scores count VERIFIED findings as Good.

The database is replaced by an in-memory fake that recognises each SQL statement
and returns prepared rows, so no PostgreSQL instance is needed. Scoring uses the
real ``calculate_metrics``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from src.repositories.compliance_repository import ComplianceRepository


# --------------------------------------------------------------------------- #
# In-memory database fake
# --------------------------------------------------------------------------- #

def _normalise(sql: Any) -> str:
    return " ".join(str(sql).split())


# (statement name, text that identifies it). Checked in order.
_ROUTES = [
    ("prior_remediation", "SELECT DISTINCT ON (ts.schema_key"),
    ("find_targets", "AS target_run_id"),
    ("promote_select", "AND ts.schema_key = :schema_key"),
    (
        "table_schemas",
        "FROM demooc28.discovered_objects o WHERE CAST(o.discovery_run_id AS TEXT) = :run_id",
    ),
    ("recalc_select", "SELECT status, is_remediated, remediation_status FROM"),
    ("sibling_select", "SELECT finding_id, status, is_remediated, remediation_status FROM"),
    (
        "scan_select",
        "AS activity_log FROM demooc28.compliance_findings f JOIN demooc28.compliance_assessments a "
        "ON a.assessment_id = f.assessment_id WHERE CAST(a.discovery_run_id AS TEXT) = :run_id",
    ),
    ("workspace_select", "AND LOWER(f.status) != 'good'"),
    ("classifications", "cls.sensitive_data_type FROM demooc28.column_classifications"),
    ("classification_one", "SELECT cls.display_classification FROM"),
    ("standards", "FROM demooc28.remediation_standards"),
    ("insert_assessment", "INSERT INTO demooc28.compliance_assessments"),
    ("delete_findings", "DELETE FROM demooc28.compliance_findings"),
    ("insert_finding", "INSERT INTO demooc28.compliance_findings"),
    ("update_finding_remediate", "RETURNING remediated_at"),
    ("verify_finding", "SET remediation_status = 'VERIFIED'"),
    ("update_assessment", "UPDATE demooc28.compliance_assessments"),
]


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def mappings(self) -> "FakeResult":
        return self

    def all(self) -> list[dict[str, Any]]:
        return list(self._rows)

    def first(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def scalar(self) -> Any:
        return next(iter(self._rows[0].values())) if self._rows else None

    def scalar_one(self) -> Any:
        return self.scalar()


class FakeConnection:
    def __init__(self, responses: dict[str, Any] | None = None):
        self.responses = responses or {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> FakeResult:
        sql = _normalise(statement)
        name = next((n for n, marker in _ROUTES if marker in sql), "unknown")
        params = dict(params or {})
        self.calls.append((name, params))
        response = self.responses.get(name, [])
        rows = response(params) if callable(response) else response
        return FakeResult(rows)

    def named(self, name: str) -> list[dict[str, Any]]:
        return [p for n, p in self.calls if n == name]

    # context-manager support for database.connect() / engine.begin()
    def __enter__(self) -> "FakeConnection":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


class FakeDatabase:
    def __init__(self, connection: FakeConnection):
        self._connection = connection
        self.engine = SimpleNamespace(begin=lambda: connection)

    def connect(self) -> FakeConnection:
        return self._connection


def make_repo(responses: dict[str, Any] | None = None) -> tuple[ComplianceRepository, FakeConnection]:
    connection = FakeConnection(responses)
    return ComplianceRepository(FakeDatabase(connection)), connection


def strip_timestamps(values: dict[str, Any]) -> dict[str, Any]:
    out = dict(values)
    log = json.loads(out["activity_log"])
    for entry in log:
        entry.pop("timestamp", None)
    out["activity_log"] = log
    return out


METRICS = SimpleNamespace(
    score=50.4,
    risk_band="SERIOUS_RISK",
    assessment_status="ASSESSED",
    good_count=0,
    total_in_scope=1,
    critical_count=0,
    serious_count=1,
    needs_review_count=0,
)


def prior(remediation_status: str, schema: str = "conn_pg", **extra: Any) -> dict[str, Any]:
    row = {
        "schema_key": schema,
        "table_key": "billing",
        "column_key": "statementdate",
        "status": "Serious",
        "remediation_status": remediation_status,
        "remediation_action": "Marked as resolved",
        "remediated_by": "lalitha",
        "remediated_at": "2026-12-01T10:00:00+00:00",
        "remediation_notes": "note",
        "assigned_to": "priya",
        "due_date": "2027-01-04",
        "approved_by": "lead",
        "activity_log": [],
        "source_run_id": "run-old",
    }
    row.update(extra)
    return row


# --------------------------------------------------------------------------- #
# 1. Carry-forward rules for a new run (one framework at a time)
# --------------------------------------------------------------------------- #

class TestCarryForwardValues:
    repo = ComplianceRepository(database=None)

    def test_no_history_starts_open(self):
        values, verified = self.repo._carry_forward_values(None, new_status="Serious")
        assert values["remediation_status"] == "OPEN"
        assert values["is_remediated"] is False
        assert values["activity_log"] == "[]"
        assert verified is False

    def test_open_history_is_not_carried(self):
        values, _ = self.repo._carry_forward_values(prior("OPEN"), new_status="Serious")
        assert values["remediation_status"] == "OPEN"

    def test_unknown_status_is_not_carried(self):
        values, _ = self.repo._carry_forward_values(prior("SOMETHING_ELSE"), new_status="Serious")
        assert values["remediation_status"] == "OPEN"

    def test_accepted_risk_is_carried_with_its_approval(self):
        values, verified = self.repo._carry_forward_values(
            prior("ACCEPTED_RISK"), new_status="Serious"
        )
        assert values["remediation_status"] == "ACCEPTED_RISK"
        assert values["approved_by"] == "lead"
        assert values["remediation_notes"] == "note"
        assert values["is_remediated"] is False
        assert verified is False

    def test_accepted_risk_is_dropped_when_scan_rates_column_good(self):
        values, _ = self.repo._carry_forward_values(prior("ACCEPTED_RISK"), new_status="Good")
        assert values["remediation_status"] == "OPEN"

    def test_in_progress_keeps_owner_and_status(self):
        values, _ = self.repo._carry_forward_values(prior("IN_PROGRESS"), new_status="Serious")
        assert values["remediation_status"] == "IN_PROGRESS"
        assert values["assigned_to"] == "priya"
        log = json.loads(values["activity_log"])
        assert log[-1]["action"] == "Carried forward from earlier run"

    @pytest.mark.parametrize("earlier", ["VERIFIED", "REMEDIATED_PENDING_VERIFICATION"])
    def test_claimed_fix_with_risk_still_detected_is_pending_not_resolved(self, earlier):
        values, verified = self.repo._carry_forward_values(prior(earlier), new_status="Serious")
        assert values["remediation_status"] == "REMEDIATED_PENDING_VERIFICATION"
        assert values["is_remediated"] is False
        assert verified is False
        log = json.loads(values["activity_log"])
        assert "still detects the risk" in log[-1]["action"]
        assert log[-1]["source_run_id"] == "run-old"

    def test_one_framework_rating_good_never_verifies_on_its_own(self):
        values, verified = self.repo._carry_forward_values(
            prior("REMEDIATED_PENDING_VERIFICATION"), new_status="Good"
        )
        assert values["remediation_status"] == "REMEDIATED_PENDING_VERIFICATION"
        assert values["is_remediated"] is False
        assert verified is False
        log = json.loads(values["activity_log"])
        assert "waiting for every framework" in log[-1]["action"]

    def test_existing_activity_log_stored_as_json_text_is_extended(self):
        earlier_log = json.dumps([{"action": "Marked resolved", "status": "REMEDIATED_PENDING_VERIFICATION"}])
        values, _ = self.repo._carry_forward_values(
            prior("REMEDIATED_PENDING_VERIFICATION", activity_log=earlier_log),
            new_status="Serious",
        )
        log = json.loads(values["activity_log"])
        assert len(log) == 2
        assert log[0]["action"] == "Marked resolved"

    def test_same_input_gives_same_output(self):
        first, _ = self.repo._carry_forward_values(prior("IN_PROGRESS"), new_status="Critical")
        second, _ = self.repo._carry_forward_values(prior("IN_PROGRESS"), new_status="Critical")
        assert strip_timestamps(first) == strip_timestamps(second)


# --------------------------------------------------------------------------- #
# 2. Saving a framework assessment for a new run
# --------------------------------------------------------------------------- #

PRIOR_ROWS = [
    prior("ACCEPTED_RISK", schema="conn_pg"),
    prior("IN_PROGRESS", schema="healthcare_provider"),
]
NEW_FINDING = {
    "table_name": "billing",
    "column_name": "StatementDate",
    "status": "Serious",
    "finding": "Date of service stored in clear text",
    "recommendation": "Restrict access",
}


class TestSaveFrameworkAssessment:
    @pytest.mark.parametrize(
        ("schema_found_in_new_run", "expected_status"),
        [
            ("conn_pg", "ACCEPTED_RISK"),
            ("healthcare_provider", "IN_PROGRESS"),
            ("airline", "OPEN"),  # same table name, schema with no history
            (None, "OPEN"),  # table found in several schemas: ambiguous, never shared
        ],
    )
    def test_status_is_carried_only_from_the_same_schema(
        self, schema_found_in_new_run, expected_status
    ):
        repo, conn = make_repo({
            "insert_assessment": [{"assessment_id": 101}],
            "prior_remediation": PRIOR_ROWS,
            "table_schemas": [{"table_key": "billing", "schema_key": schema_found_in_new_run}],
        })

        assessment_id = repo.save_framework_assessment("run-new", " hipaa ", METRICS, [NEW_FINDING])

        assert assessment_id == 101
        inserted = conn.named("insert_finding")
        assert [row["remediation_status"] for row in inserted] == [expected_status]
        assert conn.named("insert_assessment")[0]["framework_code"] == "HIPAA"
        assert conn.named("insert_assessment")[0]["score"] == 50

    def test_scores_are_recalculated_only_when_something_was_carried(self):
        repo, conn = make_repo({
            "insert_assessment": [{"assessment_id": 101}],
            "prior_remediation": PRIOR_ROWS,
            "table_schemas": [{"table_key": "billing", "schema_key": "conn_pg"}],
            "recalc_select": [{"status": "Serious", "is_remediated": False, "remediation_status": "ACCEPTED_RISK"}],
        })
        repo.save_framework_assessment("run-new", "HIPAA", METRICS, [NEW_FINDING])
        assert len(conn.named("update_assessment")) == 1

        repo, conn = make_repo({
            "insert_assessment": [{"assessment_id": 102}],
            "prior_remediation": [],
            "table_schemas": [{"table_key": "billing", "schema_key": "conn_pg"}],
        })
        repo.save_framework_assessment("run-new", "HIPAA", METRICS, [NEW_FINDING])
        assert conn.named("update_assessment") == []

    def test_findings_given_as_objects_are_saved(self):
        repo, conn = make_repo({
            "insert_assessment": [{"assessment_id": 101}],
            "table_schemas": [{"table_key": "patient", "schema_key": "conn_pg"}],
        })
        finding = SimpleNamespace(
            table_name="patient",
            column_name="dob",
            status="Needs review",
            finding="Birth date",
            recommendation="Mask it",
        )
        repo.save_framework_assessment("run-new", "GDPR", METRICS, [finding])
        row = conn.named("insert_finding")[0]
        assert (row["table_name"], row["column_name"], row["status"]) == ("patient", "dob", "Needs review")
        assert row["needs_human_review"] is True
        assert row["remediation_status"] == "OPEN"
        assert conn.named("delete_findings") == [{"assessment_id": 101}]


# --------------------------------------------------------------------------- #
# 3. Scan verification: decided once per run, across ALL frameworks
# --------------------------------------------------------------------------- #

def scan_row(finding_id, assessment_id, column, status, lifecycle, log=None):
    return {
        "finding_id": finding_id,
        "assessment_id": assessment_id,
        "table_key": "billing",
        "column_key": column,
        "status": status,
        "remediation_status": lifecycle,
        "activity_log": log if log is not None else [],
    }


class TestApplyScanVerification:
    def test_column_still_risky_in_one_framework_is_not_verified(self):
        # Real case from wsedf Run #7: Good in DPDP and GDPR, Serious in HIPAA.
        repo, conn = make_repo({
            "scan_select": [
                scan_row(1, 10, "statementdate", "Good", "REMEDIATED_PENDING_VERIFICATION"),
                scan_row(2, 11, "statementdate", "Good", "REMEDIATED_PENDING_VERIFICATION"),
                scan_row(3, 12, "statementdate", "Serious", "REMEDIATED_PENDING_VERIFICATION"),
            ],
        })
        assert repo.apply_scan_verification("run-7") == []
        assert conn.named("verify_finding") == []
        assert conn.named("promote_select") == []

    def test_column_good_in_every_framework_is_verified_rescored_and_promoted(self):
        repo, conn = make_repo({
            "scan_select": [
                scan_row(6, 10, "totalamount", "Good", "REMEDIATED_PENDING_VERIFICATION"),
                scan_row(7, 11, "totalamount", "good", "IN_PROGRESS", log=json.dumps([{"action": "x"}])),
                scan_row(8, 10, "duedate", "Serious", "IN_PROGRESS"),
            ],
            "table_schemas": [{"table_key": "billing", "schema_key": "conn_pg"}],
            "recalc_select": [{"status": "Good", "is_remediated": True, "remediation_status": "VERIFIED"}],
        })

        verified = repo.apply_scan_verification("run-8")

        assert verified == ["billing.totalamount"]
        assert sorted(p["finding_id"] for p in conn.named("verify_finding")) == [6, 7]
        second_log = json.loads(conn.named("verify_finding")[[p["finding_id"] for p in conn.named("verify_finding")].index(7)]["activity_log"])
        assert second_log[0] == {"action": "x"}
        assert second_log[-1]["status"] == "VERIFIED"
        assert sorted(p["assessment_id"] for p in conn.named("update_assessment")) == [10, 11]
        assert conn.named("promote_select") == [{
            "run_id": "run-8",
            "schema_key": "conn_pg",
            "table_key": "billing",
            "column_key": "totalamount",
        }]

    def test_good_column_nobody_claimed_to_fix_is_left_alone(self):
        repo, conn = make_repo({
            "scan_select": [scan_row(1, 10, "notes", "Good", "OPEN")],
        })
        assert repo.apply_scan_verification("run-8") == []
        assert conn.named("verify_finding") == []

    def test_ambiguous_schema_is_verified_in_this_run_only(self):
        repo, conn = make_repo({
            "scan_select": [scan_row(6, 10, "totalamount", "Good", "REMEDIATED_PENDING_VERIFICATION")],
            "table_schemas": [{"table_key": "billing", "schema_key": None}],
        })
        assert repo.apply_scan_verification("run-8") == ["billing.totalamount"]
        assert [p["finding_id"] for p in conn.named("verify_finding")] == [6]
        assert conn.named("promote_select") == []


# --------------------------------------------------------------------------- #
# 4. Confirming a fix in older runs of the same database + schema
# --------------------------------------------------------------------------- #

class TestPromoteVerifiedInOtherRuns:
    def test_nothing_to_promote_runs_no_sql(self):
        repo, conn = make_repo()
        repo._promote_verified_in_other_runs(conn, "run-8", set())
        assert conn.calls == []

    def test_older_findings_are_verified_and_each_assessment_rescored_once(self):
        repo, conn = make_repo({
            "promote_select": [
                {"finding_id": 21, "assessment_id": 50, "activity_log": json.dumps([{"action": "old"}])},
                {"finding_id": 22, "assessment_id": 50, "activity_log": None},
            ],
        })
        repo._promote_verified_in_other_runs(conn, "run-8", {("conn_pg", "billing", "totalamount")})

        assert conn.named("promote_select")[0]["schema_key"] == "conn_pg"
        updates = conn.named("verify_finding")
        assert [u["finding_id"] for u in updates] == [21, 22]
        first_log = json.loads(updates[0]["activity_log"])
        assert first_log[0] == {"action": "old"}
        assert first_log[-1]["verified_in_run_id"] == "run-8"
        assert [p["assessment_id"] for p in conn.named("update_assessment")] == [50]


# --------------------------------------------------------------------------- #
# 5. Scoring: only VERIFIED counts as Good
# --------------------------------------------------------------------------- #

class TestRecalculateAssessmentScore:
    def test_verified_counts_as_good_but_pending_does_not(self):
        repo, conn = make_repo({
            "recalc_select": [
                {"status": "Serious", "is_remediated": True, "remediation_status": "VERIFIED"},
                {"status": "Serious", "is_remediated": False, "remediation_status": "REMEDIATED_PENDING_VERIFICATION"},
                {"status": "Critical", "is_remediated": True, "remediation_status": None},  # legacy row
                {"status": "Critical", "is_remediated": False, "remediation_status": "ACCEPTED_RISK"},
            ],
        })
        repo._recalculate_assessment_score(conn, 7)
        update = conn.named("update_assessment")[0]
        assert update["assessment_id"] == 7
        assert update["good_count"] == 2
        assert update["serious_count"] == 1
        assert update["critical_count"] == 1
        assert update["score"] == round((100 + 50 + 100 + 20) / 4)


# --------------------------------------------------------------------------- #
# 6. Remediation workspace: labels, counts, progress and filters
# --------------------------------------------------------------------------- #

def ws_row(finding_id, column, framework, status, lifecycle, *, due=None, owner=None, log=None):
    return {
        "finding_id": finding_id,
        "assessment_id": 1,
        "framework_code": framework,
        "table_name": "billing",
        "column_name": column,
        "status": status,
        "finding_text": "text",
        "recommendation_text": "fix",
        "is_remediated": lifecycle == "VERIFIED",
        "remediation_status": lifecycle,
        "remediation_action": None,
        "remediated_by": None,
        "remediated_at": None,
        "remediation_notes": None,
        "assigned_to": owner,
        "due_date": due,
        "approved_by": None,
        "activity_log": log if log is not None else [],
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
    }


YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
NEXT_WEEK = (date.today() + timedelta(days=7)).isoformat()
WORKSPACE_ROWS = [
    ws_row(1, "a_open", "HIPAA", "Critical", "OPEN", due=YESTERDAY),
    ws_row(2, "b_progress", "HIPAA", "Serious", "IN_PROGRESS", due=NEXT_WEEK, owner="priya"),
    ws_row(3, "c_pending", "HIPAA", "Serious", "REMEDIATED_PENDING_VERIFICATION", due=YESTERDAY),
    ws_row(4, "c_pending", "GDPR", "Critical", "OPEN"),
    ws_row(5, "d_verified", "GDPR", "Needs review", "VERIFIED", log=json.dumps([{"action": "v"}])),
    ws_row(6, "e_accepted", "DPDP", "Serious", "ACCEPTED_RISK"),
]


def workspace(**kwargs):
    repo, _ = make_repo({
        "workspace_select": WORKSPACE_ROWS,
        "classifications": [
            {"table_key": "billing", "column_key": "a_open", "display_classification": "PHI", "sensitive_data_type": "X"},
        ],
    })
    return repo.get_remediation_workspace("run-1", **kwargs)


class TestRemediationWorkspace:
    def test_each_lifecycle_has_its_own_label(self):
        items = {i["column_name"]: i for i in workspace()["items"]}
        assert items["a_open"]["display_status"] == "Open"
        assert items["b_progress"]["display_status"] == "In progress"
        assert items["c_pending"]["display_status"] == "Pending verification"
        assert items["d_verified"]["display_status"] == "Resolved"
        assert items["e_accepted"]["display_status"] == "Risk accepted"

    def test_findings_of_one_column_are_grouped_across_frameworks(self):
        items = {i["column_name"]: i for i in workspace()["items"]}
        pending = items["c_pending"]
        assert pending["frameworks"] == ["HIPAA", "GDPR"]
        assert pending["severity"] == "Critical"  # highest of the two
        assert len(pending["findings"]) == 2
        assert items["a_open"]["classification"] == "PHI"
        assert items["d_verified"]["activity"] == [{"action": "v"}]

    def test_summary_counts_and_progress(self):
        summary = workspace()["summary"]
        assert summary == {
            "remediation_progress_pct": 40,  # (1 resolved + 1 accepted) / 5 columns
            "total_items": 5,
            "open_count": 1,
            "in_progress_count": 1,
            "resolved_count": 1,
            "pending_verification_count": 1,
            "risk_accepted_count": 1,
            "overdue_count": 1,  # pending items are never overdue
        }

    @pytest.mark.parametrize(
        ("status_filter", "expected"),
        [
            ("Resolved", ["d_verified"]),
            ("VERIFIED", ["d_verified"]),
            ("Pending verification", ["c_pending"]),
            ("REMEDIATED_PENDING_VERIFICATION", ["c_pending"]),
            ("Risk accepted", ["e_accepted"]),
            ("In progress", ["b_progress"]),
            ("Open", ["a_open"]),
            ("Overdue", ["a_open"]),
            ("All", ["a_open", "c_pending", "b_progress", "e_accepted", "d_verified"]),
        ],
    )
    def test_status_filters(self, status_filter, expected):
        items = workspace(status_filter=status_filter)["items"]
        assert [i["column_name"] for i in items] == expected

    def test_search_matches_column_or_owner(self):
        assert [i["column_name"] for i in workspace(search="priya")["items"]] == ["b_progress"]
        assert [i["column_name"] for i in workspace(search="d_ver")["items"]] == ["d_verified"]

    def test_empty_run_reports_zero_progress(self):
        repo, _ = make_repo()
        assert repo.get_remediation_workspace("run-empty")["summary"]["remediation_progress_pct"] == 0


# --------------------------------------------------------------------------- #
# 7. Remediate button: one click updates the same column in every matching run
# --------------------------------------------------------------------------- #

NOW = datetime(2026, 12, 22, 9, 41, tzinfo=timezone.utc)


def target(finding_id, run_id, framework, status="Serious", **extra):
    row = {
        "finding_id": finding_id,
        "assessment_id": finding_id * 10,
        "framework_code": framework,
        "target_run_id": run_id,
        "original_status": status,
        "assigned_to": None,
        "due_date": None,
        "approved_by": None,
        "activity_log": [],
    }
    row.update(extra)
    return row


def remediate(targets, schema="conn_pg", **kwargs):
    repo, conn = make_repo({
        "table_schemas": [{"table_key": "appointment", "schema_key": schema}],
        "find_targets": targets,
        "classification_one": [{"display_classification": "PHI"}],
        "update_finding_remediate": [{"remediated_at": NOW}],
        "sibling_select": [{"finding_id": 1, "status": "Serious", "is_remediated": False, "remediation_status": "OPEN"}],
    })
    result = repo.remediate_finding_across_frameworks("run-11", " appointment ", " checkintime ", **kwargs)
    return result, conn


class TestRemediateAcrossFrameworks:
    def test_mark_resolved_is_pending_verification_in_this_and_other_runs(self):
        result, conn = remediate(
            [target(1, "run-11", "HIPAA"), target(2, "run-11", "GDPR"), target(3, "run-9", "HIPAA")],
            action_type="MARK_RESOLVED",
        )
        updates = conn.named("update_finding_remediate")
        assert {u["remediation_status"] for u in updates} == {"REMEDIATED_PENDING_VERIFICATION"}
        assert {u["is_remediated"] for u in updates} == {False}
        assert result["remediated_findings_count"] == 2
        assert result["other_runs_updated_count"] == 1
        assert result["other_findings_updated_count"] == 1
        other_log = json.loads(updates[2]["activity_log"])
        assert other_log[-1]["applied_from_run_id"] == "run-11"
        assert result["frameworks_updated"][0]["remediated_at"] == NOW.isoformat()

    def test_only_runs_on_the_same_schema_are_targeted(self):
        _, conn = remediate([target(1, "run-11", "HIPAA")], action_type="MARK_RESOLVED")
        assert conn.named("find_targets")[0]["schema_key"] == "conn_pg"
        assert conn.named("find_targets")[0]["table_name"] == "appointment"

    def test_ambiguous_schema_updates_this_run_only(self):
        _, conn = remediate([target(1, "run-11", "HIPAA")], schema=None, action_type="MARK_RESOLVED")
        assert conn.named("find_targets")[0]["schema_key"] is None

    def test_apply_recommended_fix_uses_the_org_fix_and_stays_pending(self):
        result, _ = remediate([target(1, "run-11", "HIPAA")], action_type="APPLY_RECOMMENDED_FIX")
        fw = result["frameworks_updated"][0]
        assert fw["remediation_status"] == "REMEDIATED_PENDING_VERIFICATION"
        assert fw["remediation_action"].startswith("Applied recommended fix: Tokenization")

    def test_start_remediation_sets_owner_and_due_date(self):
        result, _ = remediate(
            [target(1, "run-11", "HIPAA")],
            action_type="START_REMEDIATION",
            assigned_to=" priya ",
            due_date="2027-01-15T00:00:00",
        )
        fw = result["frameworks_updated"][0]
        assert fw["remediation_status"] == "IN_PROGRESS"
        assert fw["assigned_to"] == "priya"
        assert fw["due_date"] == "2027-01-15"

    def test_existing_owner_and_due_date_are_kept_when_not_given(self):
        result, _ = remediate(
            [target(1, "run-11", "HIPAA", assigned_to="priya", due_date=date(2027, 1, 4))],
            action_type="MARK_RESOLVED",
        )
        fw = result["frameworks_updated"][0]
        assert (fw["assigned_to"], fw["due_date"]) == ("priya", "2027-01-04")

    def test_accept_risk_needs_a_long_enough_justification(self):
        with pytest.raises(ValueError, match="at least 40 characters"):
            remediate([target(1, "run-11", "HIPAA")], action_type="ACCEPT_RISK", justification="too short")

    def test_accept_risk_on_serious_finding_needs_lead_approval(self):
        with pytest.raises(ValueError, match="Compliance Lead approval"):
            remediate(
                [target(1, "run-11", "HIPAA")],
                action_type="ACCEPT_RISK",
                justification="Business needs this column in clear text for billing audits.",
            )

    def test_accept_risk_with_approval_is_saved(self):
        result, _ = remediate(
            [target(1, "run-11", "HIPAA")],
            action_type="ACCEPT_RISK",
            justification="Business needs this column in clear text for billing audits.",
            approved_by="lead",
        )
        fw = result["frameworks_updated"][0]
        assert (fw["remediation_status"], fw["approved_by"]) == ("ACCEPTED_RISK", "lead")

    def test_no_action_type_defaults_to_pending_verification(self):
        result, _ = remediate([target(1, "run-11", "HIPAA")])
        assert result["frameworks_updated"][0]["remediation_status"] == "REMEDIATED_PENDING_VERIFICATION"

    def test_explicit_lifecycle_is_respected(self):
        result, _ = remediate([target(1, "run-11", "HIPAA")], remediation_status="verified")
        fw = result["frameworks_updated"][0]
        assert (fw["remediation_status"], fw["is_remediated"]) == ("VERIFIED", True)

    def test_column_missing_from_the_viewed_run_changes_nothing(self):
        result, conn = remediate([target(3, "run-9", "HIPAA")], action_type="MARK_RESOLVED")
        assert result["remediated_findings_count"] == 0
        assert conn.named("update_finding_remediate") == []


# --------------------------------------------------------------------------- #
# 8. The shared SQL keeps the same-database + same-schema rule
# --------------------------------------------------------------------------- #

class TestSameDatabaseSql:
    cte = ComplianceRepository._SAME_DATABASE_RUNS_CTE

    def test_match_uses_host_port_and_database_name(self):
        sql = _normalise(self.cte)
        assert "LOWER(TRIM(c.host)) = cur.host" in sql
        assert "c.port = cur.port" in sql
        assert "LOWER(TRIM(c.database_name)) = cur.database_name" in sql

    def test_schema_is_null_when_a_table_name_exists_in_several_schemas(self):
        sql = _normalise(self.cte)
        assert "WHEN COUNT(DISTINCT LOWER(o.schema_name)) = 1 THEN MIN(LOWER(o.schema_name))" in sql

    def test_parentheses_are_balanced(self):
        assert self.cte.count("(") == self.cte.count(")")


class TestEdgeCases:
    def test_later_framework_rows_fill_in_remediation_details(self):
        rows = [
            ws_row(1, "x", "HIPAA", "Serious", "IN_PROGRESS", due=date.today() + timedelta(days=3)),
            {
                **ws_row(2, "x", "GDPR", "Serious", "IN_PROGRESS"),
                "remediation_action": "Started remediation",
                "remediated_by": "priya",
                "remediated_at": datetime(2026, 12, 20, tzinfo=timezone.utc),
                "remediation_notes": "ticket 42",
                "approved_by": "lead",
                "due_date": datetime.combine(date.today() + timedelta(days=5), datetime.min.time()),
            },
        ]
        repo, _ = make_repo({"workspace_select": rows})
        item = repo.get_remediation_workspace("run-1")["items"][0]
        assert item["remediation_action"] == "Started remediation"
        assert item["remediated_by"] == "priya"
        assert item["remediated_at"] == "2026-12-20T00:00:00+00:00"
        assert item["remediation_notes"] == "ticket 42"
        assert item["approved_by"] == "lead"
        assert item["due_date"] == (date.today() + timedelta(days=5)).isoformat()
        assert item["is_overdue"] is False

    def test_activity_log_stored_as_json_text_is_extended_on_remediate(self):
        _, conn = remediate(
            [target(1, "run-11", "HIPAA", activity_log=json.dumps([{"action": "earlier"}]))],
            action_type="MARK_RESOLVED",
        )
        log = json.loads(conn.named("update_finding_remediate")[0]["activity_log"])
        assert [entry["action"] for entry in log] == [
            "earlier",
            "Marked resolved (pending verification by next scan)",
        ]

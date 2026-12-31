# # # # # # from __future__ import annotations

# # # # # # from typing import Any

# # # # # # from langgraph.graph import END, START, StateGraph

# # # # # # from src.orchestration.state import DiscoveryState
# # # # # # from src.repositories.discovery_repository import DiscoveryRepository
# # # # # # from src.tools.classification_policy import build_classification_summary, reconcile_linked_identifiers
# # # # # # from src.tools.hipaa_control_policy import evaluate_hipaa_controls
# # # # # # from src.tools.pci_dss_control_policy import (
# # # # # #     build_pci_dss_classification_findings,
# # # # # #     evaluate_pci_dss_controls,
# # # # # # )


# # # # # # class DiscoverySupervisor:
# # # # # #     def __init__(
# # # # # #         self,
# # # # # #         metadata_agent,
# # # # # #         classification_agent,
# # # # # #         dependency_agent,
# # # # # #         hipaa_agent,
# # # # # #         report_agent,
# # # # # #         repository: DiscoveryRepository,
# # # # # #     ):
# # # # # #         self.metadata_agent = metadata_agent
# # # # # #         self.classification_agent = classification_agent
# # # # # #         self.dependency_agent = dependency_agent
# # # # # #         self.hipaa_agent = hipaa_agent
# # # # # #         self.report_agent = report_agent
# # # # # #         self.repository = repository
# # # # # #         self.graph = self._build_graph()

# # # # # #     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
# # # # # #         output = self.metadata_agent.run(
# # # # # #             run_id=state["discovery_run_id"],
# # # # # #             connection_id=state["connection_id"],
# # # # # #             source_connection=state["source_connection"],
# # # # # #             selected_objects=state.get("selected_objects", []),
# # # # # #         )
# # # # # #         return {**state, **output, "status": "RUNNING"}

# # # # # #     def _classify(self, state: DiscoveryState) -> DiscoveryState:
# # # # # #         run_id = state["discovery_run_id"]
# # # # # #         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# # # # # #             return state
# # # # # #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# # # # # #         self.repository.update_stage(run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns")
# # # # # #         profiles = state.get("column_profiles", [])
# # # # # #         try:
# # # # # #             results = []
# # # # # #             keys = (
# # # # # #                 "object_id", "column_id", "schema_name", "table_name", "column_name",
# # # # # #                 "data_type", "nullable", "is_primary_key", "is_foreign_key",
# # # # # #                 "neighboring_columns", "masked_samples", "null_percentage", "distinct_count",
# # # # # #             )
# # # # # #             for profile in profiles:
# # # # # #                 results.append(self.classification_agent.classify({key: profile.get(key) for key in keys}))
# # # # # #             results = reconcile_linked_identifiers(results, state.get("objects", []))
# # # # # #             summary = build_classification_summary(state.get("objects", []), profiles, results)
# # # # # #             ids = {(p["schema_name"], p["table_name"], p["column_name"]): p["column_id"] for p in profiles}
# # # # # #             saved = self.repository.save_classifications(run_id, results, ids)
# # # # # #             message = (
# # # # # #                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# # # # # #                 f"discovered columns; {summary['excluded_columns']} excluded because "
# # # # # #                 "they had no eligible table profile."
# # # # # #             )
# # # # # #             self.repository.update_stage(run_id, "COLUMN_CLASSIFICATION", "COMPLETED", message, len(results), summary["eligible_columns"])
# # # # # #             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# # # # # #             return {**state, "classifications": results, "classification_records": saved, "classification_summary": summary}
# # # # # #         except Exception as error:
# # # # # #             safe = f"Column classification failed: {error.__class__.__name__}"
# # # # # #             self.repository.update_stage(run_id, "COLUMN_CLASSIFICATION", "FAILED", "Column classification failed", error_code="CLASSIFICATION_FAILED", error_message=safe)
# # # # # #             self.repository.update_run_status(run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe)
# # # # # #             raise
# # # # # #     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
# # # # # #         run_id = state["discovery_run_id"]
# # # # # #         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
# # # # # #             return state

# # # # # #         self.repository.update_run_status(
# # # # # #             run_id=run_id,
# # # # # #             status="RUNNING",
# # # # # #             current_stage="DEPENDENCY_MAPPING",
# # # # # #             progress_percentage=65,
# # # # # #         )
# # # # # #         self.repository.update_stage(
# # # # # #             run_id=run_id,
# # # # # #             stage_name="DEPENDENCY_MAPPING",
# # # # # #             stage_status="RUNNING",
# # # # # #             message="Mapping database dependencies",
# # # # # #         )

# # # # # #         try:
# # # # # #             dependencies = self.dependency_agent.run(
# # # # # #                 state.get("objects", [])
# # # # # #             )
# # # # # #             saved_dependencies = self.repository.save_dependencies(
# # # # # #                 run_id=run_id,
# # # # # #                 edges=dependencies,
# # # # # #                 objects=state.get("objects", []),
# # # # # #             )
# # # # # #             self.repository.update_stage(
# # # # # #                 run_id=run_id,
# # # # # #                 stage_name="DEPENDENCY_MAPPING",
# # # # # #                 stage_status="COMPLETED",
# # # # # #                 message=f"Mapped {len(dependencies)} dependencies",
# # # # # #                 processed_items=len(dependencies),
# # # # # #                 total_items=len(dependencies),
# # # # # #             )
# # # # # #             self.repository.update_run_status(
# # # # # #                 run_id=run_id,
# # # # # #                 status="RUNNING",
# # # # # #                 current_stage="DEPENDENCY_MAPPING",
# # # # # #                 progress_percentage=75,
# # # # # #             )
# # # # # #             return {
# # # # # #                 **state,
# # # # # #                 "dependencies": dependencies,
# # # # # #                 "dependency_records": saved_dependencies,
# # # # # #             }
# # # # # #         except Exception as error:
# # # # # #             safe_error = (
# # # # # #                 "Dependency mapping failed: "
# # # # # #                 f"{error.__class__.__name__}"
# # # # # #             )
# # # # # #             self.repository.update_stage(
# # # # # #                 run_id=run_id,
# # # # # #                 stage_name="DEPENDENCY_MAPPING",
# # # # # #                 stage_status="FAILED",
# # # # # #                 message="Dependency mapping failed",
# # # # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # # # #                 error_message=safe_error,
# # # # # #             )
# # # # # #             self.repository.update_run_status(
# # # # # #                 run_id=run_id,
# # # # # #                 status="FAILED",
# # # # # #                 current_stage="DEPENDENCY_MAPPING",
# # # # # #                 progress_percentage=65,
# # # # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # # # #                 error_message=safe_error,
# # # # # #             )
# # # # # #             raise

# # # # # #     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # # # #         run_id = state["discovery_run_id"]
# # # # # #         selected = set(state.get("selected_frameworks", []))
# # # # # #         generic_requested = (
# # # # # #             "REGULATORY_COMPLIANCE" in state["effective_scopes"]
# # # # # #         )
# # # # # #         legacy_hipaa = (
# # # # # #             "HIPAA_COMPLIANCE" in state["effective_scopes"]
# # # # # #         )
# # # # # #         if not generic_requested and not legacy_hipaa:
# # # # # #             return state
# # # # # #         stage_name = (
# # # # # #             "REGULATORY_COMPLIANCE"
# # # # # #             if generic_requested
# # # # # #             else "HIPAA_COMPLIANCE"
# # # # # #         )
# # # # # #         self.repository.update_run_status(
# # # # # #             run_id, "RUNNING", stage_name, 78
# # # # # #         )
# # # # # #         self.repository.update_stage(
# # # # # #             run_id, stage_name, "RUNNING",
# # # # # #             "Evaluating selected compliance policy packs",
# # # # # #         )
# # # # # #         try:
# # # # # #             classification_records = state.get(
# # # # # #                 "classification_records", []
# # # # # #             )
# # # # # #             assessments: dict[str, Any] = {}
# # # # # #             legacy_output: dict[str, Any] = {}

# # # # # #             if "HIPAA" in selected:
# # # # # #                 findings, score = self.hipaa_agent.evaluate(
# # # # # #                     state.get("classifications", [])
# # # # # #                 )
# # # # # #                 saved_findings = self.repository.save_hipaa_findings(
# # # # # #                     run_id, findings, classification_records
# # # # # #                 )
# # # # # #                 score_id = self.repository.save_hipaa_score(
# # # # # #                     run_id, score
# # # # # #                 )
# # # # # #                 generic_hipaa = (
# # # # # #                     self.repository.save_generic_hipaa_result(
# # # # # #                         run_id, saved_findings, score
# # # # # #                     )
# # # # # #                 )
# # # # # #                 assessments["HIPAA"] = (
# # # # # #                     self.repository.save_control_assessment(
# # # # # #                         run_id=run_id,
# # # # # #                         framework_code="HIPAA",
# # # # # #                         classification_records=classification_records,
# # # # # #                         evaluator=evaluate_hipaa_controls,
# # # # # #                     )
# # # # # #                 )
# # # # # #                 legacy_output = {
# # # # # #                     "hipaa_findings": findings,
# # # # # #                     "hipaa_finding_records": saved_findings,
# # # # # #                     "hipaa_score": score,
# # # # # #                     "hipaa_score_id": score_id,
# # # # # #                     "generic_hipaa_result": generic_hipaa,
# # # # # #                 }

# # # # # #             if "PCI_DSS" in selected:
# # # # # #                 assessments["PCI_DSS"] = (
# # # # # #                     self.repository.save_control_assessment(
# # # # # #                         run_id=run_id,
# # # # # #                         framework_code="PCI_DSS",
# # # # # #                         classification_records=classification_records,
# # # # # #                         evaluator=evaluate_pci_dss_controls,
# # # # # #                         finding_builder=(
# # # # # #                             build_pci_dss_classification_findings
# # # # # #                         ),
# # # # # #                     )
# # # # # #                 )

# # # # # #             self.repository.update_stage(
# # # # # #                 run_id, stage_name, "COMPLETED",
# # # # # #                 f"Evaluated {len(assessments)} policy pack(s)",
# # # # # #                 len(assessments), len(selected),
# # # # # #             )
# # # # # #             self.repository.update_run_status(
# # # # # #                 run_id, "RUNNING", stage_name, 90
# # # # # #             )
# # # # # #             return {
# # # # # #                 **state,
# # # # # #                 **legacy_output,
# # # # # #                 "compliance_assessments": assessments,
# # # # # #             }
# # # # # #         except Exception as error:
# # # # # #             safe_error = (
# # # # # #                 "Compliance evaluation failed: "
# # # # # #                 f"{error.__class__.__name__}"
# # # # # #             )
# # # # # #             self.repository.update_stage(
# # # # # #                 run_id, stage_name, "FAILED",
# # # # # #                 "Compliance evaluation failed",
# # # # # #                 error_code="COMPLIANCE_EVALUATION_FAILED",
# # # # # #                 error_message=safe_error,
# # # # # #             )
# # # # # #             self.repository.update_run_status(
# # # # # #                 run_id, "FAILED", stage_name, 78,
# # # # # #                 "COMPLIANCE_EVALUATION_FAILED", safe_error,
# # # # # #             )
# # # # # #             raise

# # # # # #     def _report(self, state: DiscoveryState) -> DiscoveryState:
# # # # # #         run_id = state["discovery_run_id"]
# # # # # #         self.repository.update_run_status(
# # # # # #             run_id=run_id,
# # # # # #             status="RUNNING",
# # # # # #             current_stage="REPORT_FINALIZATION",
# # # # # #             progress_percentage=95,
# # # # # #         )
# # # # # #         self.repository.update_stage(
# # # # # #             run_id=run_id,
# # # # # #             stage_name="REPORT_FINALIZATION",
# # # # # #             stage_status="RUNNING",
# # # # # #             message="Building discovery report",
# # # # # #         )

# # # # # #         report = self.report_agent.build(state)

# # # # # #         self.repository.update_stage(
# # # # # #             run_id=run_id,
# # # # # #             stage_name="REPORT_FINALIZATION",
# # # # # #             stage_status="COMPLETED",
# # # # # #             message="Discovery report completed",
# # # # # #             processed_items=1,
# # # # # #             total_items=1,
# # # # # #         )
# # # # # #         self.repository.update_run_status(
# # # # # #             run_id=run_id,
# # # # # #             status="SUCCEEDED",
# # # # # #             current_stage="REPORT_FINALIZATION",
# # # # # #             progress_percentage=100,
# # # # # #         )
# # # # # #         return {**state, "report": report, "status": "SUCCEEDED"}

# # # # # #     def _build_graph(self):
# # # # # #         graph = StateGraph(DiscoveryState)
# # # # # #         graph.add_node("metadata_and_profiling", self._metadata)
# # # # # #         graph.add_node("classification", self._classify)
# # # # # #         graph.add_node("dependency_mapping", self._dependencies)
# # # # # #         graph.add_node("compliance", self._compliance)
# # # # # #         graph.add_node("report", self._report)

# # # # # #         graph.add_edge(START, "metadata_and_profiling")
# # # # # #         graph.add_edge("metadata_and_profiling", "classification")
# # # # # #         graph.add_edge("classification", "dependency_mapping")
# # # # # #         graph.add_edge("dependency_mapping", "compliance")
# # # # # #         graph.add_edge("compliance", "report")
# # # # # #         graph.add_edge("report", END)
# # # # # #         return graph.compile()

# # # # # #     def invoke(
# # # # # #         self,
# # # # # #         discovery_run_id: str,
# # # # # #         connection_id: int,
# # # # # #         scopes: list[str],
# # # # # #         source_connection: Any,
# # # # # #         selected_objects: list[dict[str, str]] | None = None,
# # # # # #         selected_frameworks: list[str] | None = None,
# # # # # #     ) -> DiscoveryState:
# # # # # #         effective_scopes = set(scopes)
# # # # # #         if (
# # # # # #             "HIPAA_COMPLIANCE" in effective_scopes
# # # # # #             or "REGULATORY_COMPLIANCE" in effective_scopes
# # # # # #         ):
# # # # # #             effective_scopes.add("COLUMN_CLASSIFICATION")
# # # # # #         framework_codes = list(selected_frameworks or [])
# # # # # #         if (
# # # # # #             "HIPAA_COMPLIANCE" in effective_scopes
# # # # # #             and "HIPAA" not in framework_codes
# # # # # #         ):
# # # # # #             framework_codes.append("HIPAA")

# # # # # #         initial_state: DiscoveryState = {
# # # # # #             "discovery_run_id": discovery_run_id,
# # # # # #             "connection_id": connection_id,
# # # # # #             "requested_scopes": scopes,
# # # # # #             "effective_scopes": sorted(effective_scopes),
# # # # # #             "selected_objects": selected_objects or [],
# # # # # #             "selected_frameworks": framework_codes,
# # # # # #             "source_connection": source_connection,
# # # # # #             "errors": [],
# # # # # #             "status": "PENDING",
# # # # # #         }
# # # # # #         return self.graph.invoke(initial_state)
# # # # # from __future__ import annotations
# # # # # import logging

# # # # # logger = logging.getLogger(__name__)
# # # # # import asyncio
# # # # # from typing import Any
# # # # # from types import SimpleNamespace
# # # # # from langgraph.graph import END, START, StateGraph

# # # # # from src.orchestration.state import DiscoveryState
# # # # # from src.repositories.compliance_repository import ComplianceRepository
# # # # # from src.repositories.discovery_repository import DiscoveryRepository
# # # # # from src.services.compliance_service import ComplianceService
# # # # # from src.tools.classification_policy import (
# # # # #     build_classification_summary,
# # # # #     reconcile_linked_identifiers,
# # # # # )


# # # # # class DiscoverySupervisor:
# # # # #     def __init__(
# # # # #         self,
# # # # #         metadata_agent,
# # # # #         classification_agent,
# # # # #         dependency_agent,
# # # # #         compliance_service: ComplianceService,
# # # # #         compliance_repository: ComplianceRepository,
# # # # #         report_agent,
# # # # #         repository: DiscoveryRepository,
# # # # #     ):
# # # # #         self.metadata_agent = metadata_agent
# # # # #         self.classification_agent = classification_agent
# # # # #         self.dependency_agent = dependency_agent
# # # # #         self.compliance_service = compliance_service
# # # # #         self.compliance_repository = compliance_repository
# # # # #         self.report_agent = report_agent
# # # # #         self.repository = repository
# # # # #         self.graph = self._build_graph()

# # # # #     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
# # # # #         output = self.metadata_agent.run(
# # # # #             run_id=state["discovery_run_id"],
# # # # #             connection_id=state["connection_id"],
# # # # #             source_connection=state["source_connection"],
# # # # #             selected_objects=state.get("selected_objects", []),
# # # # #         )
# # # # #         return {**state, **output, "status": "RUNNING"}

# # # # #     # def _classify(self, state: DiscoveryState) -> DiscoveryState:
# # # # #     #     run_id = state["discovery_run_id"]
# # # # #     #     if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# # # # #     #         return state

# # # # #     #     self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# # # # #     #     self.repository.update_stage(run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns")
# # # # #     #     profiles = state.get("column_profiles", [])

# # # # #     #     try:
# # # # #     #         results = []
# # # # #     #         keys = (
# # # # #     #             "object_id", "column_id", "schema_name", "table_name", "column_name",
# # # # #     #             "data_type", "nullable", "is_primary_key", "is_foreign_key",
# # # # #     #             "neighboring_columns", "masked_samples", "null_percentage", "distinct_count",
# # # # #     #         )
# # # # #     #         for profile in profiles:
# # # # #     #             results.append(self.classification_agent.classify({key: profile.get(key) for key in keys}))

# # # # #     #         results = reconcile_linked_identifiers(results, state.get("objects", []))
# # # # #     #         summary = build_classification_summary(state.get("objects", []), profiles, results)
# # # # #     #         ids = {(p["schema_name"], p["table_name"], p["column_name"]): p["column_id"] for p in profiles}
# # # # #     #         saved = self.repository.save_classifications(run_id, results, ids)

# # # # #     #         message = (
# # # # #     #             f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# # # # #     #             f"discovered columns; {summary['excluded_columns']} excluded because "
# # # # #     #             "they had no eligible table profile."
# # # # #     #         )
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, "COLUMN_CLASSIFICATION", "COMPLETED", message, len(results), summary["eligible_columns"]
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# # # # #     #         return {
# # # # #     #             **state,
# # # # #     #             "classifications": results,
# # # # #     #             "classification_records": saved,
# # # # #     #             "classification_summary": summary,
# # # # #     #         }
# # # # #     #     # except Exception as error:
# # # # #     #     #     safe = f"Column classification failed: {error.__class__.__name__}"
# # # # #     #     #     self.repository.update_stage(
# # # # #     #     #         run_id, "COLUMN_CLASSIFICATION", "FAILED", "Column classification failed",
# # # # #     #     #         error_code="CLASSIFICATION_FAILED", error_message=safe
# # # # #     #     #     )
# # # # #     #     #     self.repository.update_run_status(
# # # # #     #     #         run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# # # # #     #     #     )
# # # # #     #     #     raise
# # # # #     #     except Exception as error:
# # # # #     #         logger.exception("Column classification failed")  # <--- Prints full traceback to terminal
# # # # #     #         safe = f"Column classification failed: {error.__class__.__name__}"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, "COLUMN_CLASSIFICATION", "FAILED", "Column classification failed",
# # # # #     #             error_code="CLASSIFICATION_FAILED", error_message=safe
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(
# # # # #     #             run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# # # # #     #         )
# # # # #     #         raise
# # # # #     # Inside src/orchestration/supervisor.py -> _classify()
    
# # # # #     def _classify(self, state: DiscoveryState) -> DiscoveryState:
# # # # #         run_id = state["discovery_run_id"]
# # # # #         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# # # # #             return state

# # # # #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# # # # #         self.repository.update_stage(run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns")
# # # # #         profiles = state.get("column_profiles", [])

# # # # #         try:
# # # # #             results = []
            
# # # # #             # 1. Group columns by table
# # # # #             tables_map: dict[tuple[str, str, int], list[dict]] = {}
# # # # #             for p in profiles:
# # # # #                 key = (p["schema_name"], p["table_name"], p["object_id"])
# # # # #                 tables_map.setdefault(key, []).append(p)
                
# # # # #             # 2. Invoke classification once per table chunk
# # # # #             for (schema_name, table_name, object_id), cols in tables_map.items():
# # # # #                 table_results = self.classification_agent.classify_table(
# # # # #                     schema_name=schema_name,
# # # # #                     table_name=table_name,
# # # # #                     object_id=object_id,
# # # # #                     columns=cols,
# # # # #                 )
# # # # #                 results.extend(table_results)

# # # # #             # 3. Resume existing reconciliation logic
# # # # #             results = reconcile_linked_identifiers(results, state.get("objects", []))
# # # # #             summary = build_classification_summary(state.get("objects", []), profiles, results)
# # # # #             ids = {(p["schema_name"], p["table_name"], p["column_name"]): p["column_id"] for p in profiles}
# # # # #             saved = self.repository.save_classifications(run_id, results, ids)

# # # # #             message = (
# # # # #                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# # # # #                 f"discovered columns across {len(tables_map)} table(s); {summary['excluded_columns']} "
# # # # #                 "excluded because they had no eligible table profile."
# # # # #             )
# # # # #             self.repository.update_stage(
# # # # #                 run_id, "COLUMN_CLASSIFICATION", "COMPLETED", message, len(results), summary["eligible_columns"]
# # # # #             )
# # # # #             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# # # # #             return {
# # # # #                 **state,
# # # # #                 "classifications": results,
# # # # #                 "classification_records": saved,
# # # # #                 "classification_summary": summary,
# # # # #             }
# # # # #         except Exception as error:
# # # # #             logger.exception("Column classification failed")
# # # # #             safe = f"Column classification failed: {error.__class__.__name__}"
# # # # #             self.repository.update_stage(
# # # # #                 run_id, "COLUMN_CLASSIFICATION", "FAILED", "Column classification failed",
# # # # #                 error_code="CLASSIFICATION_FAILED", error_message=safe
# # # # #             )
# # # # #             self.repository.update_run_status(
# # # # #                 run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# # # # #             )
# # # # #             raise
# # # # #     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
# # # # #         run_id = state["discovery_run_id"]
# # # # #         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
# # # # #             return state

# # # # #         self.repository.update_run_status(
# # # # #             run_id=run_id,
# # # # #             status="RUNNING",
# # # # #             current_stage="DEPENDENCY_MAPPING",
# # # # #             progress_percentage=65,
# # # # #         )
# # # # #         self.repository.update_stage(
# # # # #             run_id=run_id,
# # # # #             stage_name="DEPENDENCY_MAPPING",
# # # # #             stage_status="RUNNING",
# # # # #             message="Mapping database dependencies",
# # # # #         )

# # # # #         try:
# # # # #             dependencies = self.dependency_agent.run(state.get("objects", []))
# # # # #             saved_dependencies = self.repository.save_dependencies(
# # # # #                 run_id=run_id,
# # # # #                 edges=dependencies,
# # # # #                 objects=state.get("objects", []),
# # # # #             )
# # # # #             self.repository.update_stage(
# # # # #                 run_id=run_id,
# # # # #                 stage_name="DEPENDENCY_MAPPING",
# # # # #                 stage_status="COMPLETED",
# # # # #                 message=f"Mapped {len(dependencies)} dependencies",
# # # # #                 processed_items=len(dependencies),
# # # # #                 total_items=len(dependencies),
# # # # #             )
# # # # #             self.repository.update_run_status(
# # # # #                 run_id=run_id,
# # # # #                 status="RUNNING",
# # # # #                 current_stage="DEPENDENCY_MAPPING",
# # # # #                 progress_percentage=75,
# # # # #             )
# # # # #             return {
# # # # #                 **state,
# # # # #                 "dependencies": dependencies,
# # # # #                 "dependency_records": saved_dependencies,
# # # # #             }
# # # # #         except Exception as error:
# # # # #             safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
# # # # #             self.repository.update_stage(
# # # # #                 run_id=run_id,
# # # # #                 stage_name="DEPENDENCY_MAPPING",
# # # # #                 stage_status="FAILED",
# # # # #                 message="Dependency mapping failed",
# # # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # # #                 error_message=safe_error,
# # # # #             )
# # # # #             self.repository.update_run_status(
# # # # #                 run_id=run_id,
# # # # #                 status="FAILED",
# # # # #                 current_stage="DEPENDENCY_MAPPING",
# # # # #                 progress_percentage=65,
# # # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # # #                 error_message=safe_error,
# # # # #             )
# # # # #             raise

# # # # #     # def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # # #     #     run_id = state["discovery_run_id"]
# # # # #     #     selected_frameworks = list(state.get("selected_frameworks", []))

# # # # #     #     # Check if regulatory compliance was requested or frameworks were selected
# # # # #     #     if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # # # #     #         return state

# # # # #     #     stage_name = "REGULATORY_COMPLIANCE"
# # # # #     #     self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # # # #     #     self.repository.update_stage(
# # # # #     #         run_id, stage_name, "RUNNING",
# # # # #     #         f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # # # #     #     )

# # # # #     #     try:
# # # # #     #         classification_records = state.get("classification_records", [])

# # # # #     #         # Group classified columns by table
# # # # #     #         columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # # # #     #         for col in classification_records:
# # # # #     #             table = col.get("table_name", "default_table")
# # # # #     #             columns_by_table.setdefault(table, []).append(col)

# # # # #     #         all_results = []

# # # # #     #         # Run Stage 4 audit for each table across selected frameworks
# # # # #     #         for table_name, cols in columns_by_table.items():
# # # # #     #             audit_results = asyncio.run(
# # # # #     #                 self.compliance_service.evaluate_run_compliance(
# # # # #     #                     discovery_run_id=str(run_id),
# # # # #     #                     table_name=table_name,
# # # # #     #                     classified_columns=cols,
# # # # #     #                     selected_frameworks=selected_frameworks,
# # # # #     #                 )
# # # # #     #             )

# # # # #     #             # Persist each framework result into the 2 tables
# # # # #     #             for res in audit_results:
# # # # #     #                 self.compliance_repository.save_framework_assessment(
# # # # #     #                     discovery_run_id=str(run_id),
# # # # #     #                     table_name=table_name,
# # # # #     #                     framework_result=res,
# # # # #     #                 )
# # # # #     #                 all_results.append(res)

# # # # #     #         message = f"Evaluated {len(all_results)} framework assessment(s) across {len(columns_by_table)} table(s)"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "COMPLETED",
# # # # #     #             message, len(all_results), len(selected_frameworks)
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # # # #     #         return {
# # # # #     #             **state,
# # # # #     #             "compliance_results": all_results,
# # # # #     #         }

# # # # #     #     except Exception as error:
# # # # #     #         safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "FAILED",
# # # # #     #             "Compliance evaluation failed",
# # # # #     #             error_code="COMPLIANCE_EVALUATION_FAILED",
# # # # #     #             error_message=safe_error,
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(
# # # # #     #             run_id, "FAILED", stage_name, 78,
# # # # #     #             "COMPLIANCE_EVALUATION_FAILED", safe_error,
# # # # #     #         )
# # # # #     #         raise
# # # # #     # def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # # #     #     run_id = state["discovery_run_id"]
# # # # #     #     selected_frameworks = list(state.get("selected_frameworks", []))

# # # # #     #     if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # # # #     #         return state

# # # # #     #     stage_name = "REGULATORY_COMPLIANCE"
# # # # #     #     self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # # # #     #     self.repository.update_stage(
# # # # #     #         run_id, stage_name, "RUNNING",
# # # # #     #         f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # # # #     #     )

# # # # #     #     try:
# # # # #     #         from src.services.compliance_service import calculate_metrics

# # # # #     #         classification_records = state.get("classification_records", [])

# # # # #     #         # Group classified columns by table
# # # # #     #         columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # # # #     #         for col in classification_records:
# # # # #     #             table = col.get("table_name", "default_table")
# # # # #     #             columns_by_table.setdefault(table, []).append(col)

# # # # #     #         # Dictionary to collect findings across all tables per framework
# # # # #     #         findings_by_framework: dict[str, list[Any]] = {
# # # # #     #             fw.upper().strip(): [] for fw in selected_frameworks
# # # # #     #         }

# # # # #     #         # 1. Run audit per table across selected frameworks
# # # # #     #         for table_name, cols in columns_by_table.items():
# # # # #     #             audit_results = asyncio.run(
# # # # #     #                 self.compliance_service.evaluate_run_compliance(
# # # # #     #                     discovery_run_id=str(run_id),
# # # # #     #                     table_name=table_name,
# # # # #     #                     classified_columns=cols,
# # # # #     #                     selected_frameworks=selected_frameworks,
# # # # #     #                 )
# # # # #     #             )

# # # # #     #             for res in audit_results:
# # # # #     #                 fw_code = res.framework_code.upper().strip()
# # # # #     #                 for f in res.findings:
# # # # #     #                     # Attach table_name so findings know which table they belong to
# # # # #     #                     setattr(f, "table_name", table_name)
# # # # #     #                     findings_by_framework.setdefault(fw_code, []).append(f)

# # # # #     #         # 2. Compute run-level score & persist once per framework
# # # # #     #         persisted_frameworks = []
# # # # #     #         for fw_code, all_findings in findings_by_framework.items():
# # # # #     #             metrics = calculate_metrics(all_findings)
# # # # #     #             self.compliance_repository.save_framework_assessment(
# # # # #     #                 discovery_run_id=str(run_id),
# # # # #     #                 framework_code=fw_code,
# # # # #     #                 metrics=metrics,
# # # # #     #                 findings=all_findings,
# # # # #     #             )
# # # # #     #             persisted_frameworks.append({
# # # # #     #                 "framework_code": fw_code,
# # # # #     #                 "score": metrics.score,
# # # # #     #                 "risk_band": metrics.risk_band,
# # # # #     #                 "findings_count": len(all_findings),
# # # # #     #             })

# # # # #     #         message = f"Evaluated {len(persisted_frameworks)} framework(s) across {len(columns_by_table)} table(s)"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "COMPLETED",
# # # # #     #             message, len(persisted_frameworks), len(selected_frameworks)
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # # # #     #         return {
# # # # #     #             **state,
# # # # #     #             "compliance_results": persisted_frameworks,
# # # # #     #         }

# # # # #     #     except Exception as error:
# # # # #     #         safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "FAILED",
# # # # #     #             "Compliance evaluation failed",
# # # # #     #             error_code="COMPLIANCE_EVALUATION_FAILED",
# # # # #     #             error_message=safe_error,
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(
# # # # #     #             run_id, "FAILED", stage_name, 78,
# # # # #     #             "COMPLIANCE_EVALUATION_FAILED", safe_error,
# # # # #     #         )
# # # # #     #         raise
# # # # #     # def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # # #     #     run_id = state["discovery_run_id"]
# # # # #     #     selected_frameworks = list(state.get("selected_frameworks", []))

# # # # #     #     if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # # # #     #         return state

# # # # #     #     stage_name = "REGULATORY_COMPLIANCE"
# # # # #     #     self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # # # #     #     self.repository.update_stage(
# # # # #     #         run_id, stage_name, "RUNNING",
# # # # #     #         f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # # # #     #     )

# # # # #     #     try:
# # # # #     #         from src.services.compliance_service import calculate_metrics

# # # # #     #         classification_records = state.get("classification_records", [])

# # # # #     #         # Group classified columns by table
# # # # #     #         columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # # # #     #         for col in classification_records:
# # # # #     #             table = col.get("table_name", "default_table")
# # # # #     #             columns_by_table.setdefault(table, []).append(col)

# # # # #     #         # Dictionary to collect findings across all tables per framework
# # # # #     #         findings_by_framework: dict[str, list[Any]] = {
# # # # #     #             fw.upper().strip(): [] for fw in selected_frameworks
# # # # #     #         }

# # # # #     #         # 1. Evaluate each table and accumulate findings
# # # # #     #         for table_name, cols in columns_by_table.items():
# # # # #     #             audit_results = asyncio.run(
# # # # #     #                 self.compliance_service.evaluate_run_compliance(
# # # # #     #                     discovery_run_id=str(run_id),
# # # # #     #                     table_name=table_name,
# # # # #     #                     classified_columns=cols,
# # # # #     #                     selected_frameworks=selected_frameworks,
# # # # #     #                 )
# # # # #     #             )

# # # # #     #             for res in audit_results:
# # # # #     #                 fw_code = res.framework_code.upper().strip()
# # # # #     #                 for f in res.findings:
# # # # #     #                     setattr(f, "table_name", table_name)
# # # # #     #                     findings_by_framework.setdefault(fw_code, []).append(f)

# # # # #     #         # 2. Persist one consolidated assessment per framework
# # # # #     #         persisted_frameworks = []
# # # # #     #         for fw_code, all_findings in findings_by_framework.items():
# # # # #     #             metrics = calculate_metrics(all_findings)
# # # # #     #             self.compliance_repository.save_framework_assessment(
# # # # #     #                 discovery_run_id=str(run_id),
# # # # #     #                 framework_code=fw_code,
# # # # #     #                 metrics=metrics,
# # # # #     #                 findings=all_findings,
# # # # #     #             )
# # # # #     #             persisted_frameworks.append({
# # # # #     #                 "framework_code": fw_code,
# # # # #     #                 "score": metrics.score,
# # # # #     #                 "risk_band": str(metrics.risk_band),
# # # # #     #                 "findings_count": len(all_findings),
# # # # #     #             })

# # # # #     #         message = f"Evaluated {len(persisted_frameworks)} framework(s) across {len(columns_by_table)} table(s)"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "COMPLETED",
# # # # #     #             message, len(persisted_frameworks), len(selected_frameworks)
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # # # #     #         return {
# # # # #     #             **state,
# # # # #     #             "compliance_results": persisted_frameworks,
# # # # #     #         }

# # # # #     #     except Exception as error:
# # # # #     #         safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # # # #     #         self.repository.update_stage(
# # # # #     #             run_id, stage_name, "FAILED",
# # # # #     #             "Compliance evaluation failed",
# # # # #     #             error_code="COMPLIANCE_EVALUATION_FAILED",
# # # # #     #             error_message=safe_error,
# # # # #     #         )
# # # # #     #         self.repository.update_run_status(
# # # # #     #             run_id, "FAILED", stage_name, 78,
# # # # #     #             "COMPLIANCE_EVALUATION_FAILED", safe_error,
# # # # #     #         )
# # # # #     #         raise
# # # # #     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # # #         run_id = state["discovery_run_id"]
# # # # #         selected_frameworks = list(state.get("selected_frameworks", []))

# # # # #         if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # # # #             return state

# # # # #         stage_name = "REGULATORY_COMPLIANCE"
# # # # #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # # # #         self.repository.update_stage(
# # # # #             run_id, stage_name, "RUNNING",
# # # # #             f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # # # #         )

# # # # #         try:
# # # # #             from src.services.compliance_service import calculate_metrics

# # # # #             classification_records = state.get("classification_records", [])

# # # # #             # Group classified columns by table
# # # # #             columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # # # #             for col in classification_records:
# # # # #                 table = col.get("table_name", "default_table")
# # # # #                 columns_by_table.setdefault(table, []).append(col)

# # # # #             # Dictionary to collect findings across all tables per framework
# # # # #             findings_by_framework: dict[str, list[Any]] = {
# # # # #                 fw.upper().strip(): [] for fw in selected_frameworks
# # # # #             }

# # # # #             # 1. Evaluate each table and accumulate findings
# # # # #             for table_name, cols in columns_by_table.items():
# # # # #                 audit_results = asyncio.run(
# # # # #                     self.compliance_service.evaluate_run_compliance(
# # # # #                         discovery_run_id=str(run_id),
# # # # #                         table_name=table_name,
# # # # #                         classified_columns=cols,
# # # # #                         selected_frameworks=selected_frameworks,
# # # # #                     )
# # # # #                 )

# # # # #                 for res in audit_results:
# # # # #                     fw_code = res.framework_code.upper().strip()
# # # # #                     for f in res.findings:
# # # # #                         # Convert to dict and wrap in SimpleNamespace to safely attach table_name
# # # # #                         f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
# # # # #                         f_data["table_name"] = table_name
# # # # #                         wrapped_finding = SimpleNamespace(**f_data)
# # # # #                         findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

# # # # #             # 2. Persist one consolidated assessment per framework
# # # # #             persisted_frameworks = []
# # # # #             for fw_code, all_findings in findings_by_framework.items():
# # # # #                 metrics = calculate_metrics(all_findings)
# # # # #                 self.compliance_repository.save_framework_assessment(
# # # # #                     discovery_run_id=str(run_id),
# # # # #                     framework_code=fw_code,
# # # # #                     metrics=metrics,
# # # # #                     findings=all_findings,
# # # # #                 )
# # # # #                 persisted_frameworks.append({
# # # # #                     "framework_code": fw_code,
# # # # #                     "score": metrics.score,
# # # # #                     "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
# # # # #                     "assessment_status": str(getattr(metrics.assessment_status, "value", metrics.assessment_status)),
# # # # #                     "good_count": metrics.good_count,
# # # # #                     "in_scope_count": metrics.total_in_scope,
# # # # #                     "critical_count": metrics.critical_count,
# # # # #                     "serious_count": metrics.serious_count,
# # # # #                     "needs_review_count": metrics.needs_review_count,
# # # # #                     "findings_count": len(all_findings),
# # # # #                     "findings": [vars(f) for f in all_findings],
# # # # #                 })

# # # # #             message = f"Evaluated {len(persisted_frameworks)} framework(s) across {len(columns_by_table)} table(s)"
# # # # #             self.repository.update_stage(
# # # # #                 run_id, stage_name, "COMPLETED",
# # # # #                 message, len(persisted_frameworks), len(selected_frameworks)
# # # # #             )
# # # # #             self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # # # #             return {
# # # # #                 **state,
# # # # #                 "compliance_results": persisted_frameworks,
# # # # #             }

# # # # #         except Exception as error:
# # # # #             safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # # # #             self.repository.update_stage(
# # # # #                 run_id, stage_name, "FAILED",
# # # # #                 "Compliance evaluation failed",
# # # # #                 error_code="COMPLIANCE_EVALUATION_FAILED",
# # # # #                 error_message=safe_error,
# # # # #             )
# # # # #             self.repository.update_run_status(
# # # # #                 run_id, "FAILED", stage_name, 78,
# # # # #                 "COMPLIANCE_EVALUATION_FAILED", safe_error,
# # # # #             )
# # # # #             raise
# # # # #     def _report(self, state: DiscoveryState) -> DiscoveryState:
# # # # #         run_id = state["discovery_run_id"]
# # # # #         self.repository.update_run_status(
# # # # #             run_id=run_id,
# # # # #             status="RUNNING",
# # # # #             current_stage="REPORT_FINALIZATION",
# # # # #             progress_percentage=95,
# # # # #         )
# # # # #         self.repository.update_stage(
# # # # #             run_id=run_id,
# # # # #             stage_name="REPORT_FINALIZATION",
# # # # #             stage_status="RUNNING",
# # # # #             message="Building discovery report",
# # # # #         )

# # # # #         report = self.report_agent.build(state)

# # # # #         self.repository.update_stage(
# # # # #             run_id=run_id,
# # # # #             stage_name="REPORT_FINALIZATION",
# # # # #             stage_status="COMPLETED",
# # # # #             message="Discovery report completed",
# # # # #             processed_items=1,
# # # # #             total_items=1,
# # # # #         )
# # # # #         self.repository.update_run_status(
# # # # #             run_id=run_id,
# # # # #             status="SUCCEEDED",
# # # # #             current_stage="REPORT_FINALIZATION",
# # # # #             progress_percentage=100,
# # # # #         )
# # # # #         return {**state, "report": report, "status": "SUCCEEDED"}

# # # # #     def _build_graph(self):
# # # # #         graph = StateGraph(DiscoveryState)
# # # # #         graph.add_node("metadata_and_profiling", self._metadata)
# # # # #         graph.add_node("classification", self._classify)
# # # # #         graph.add_node("dependency_mapping", self._dependencies)
# # # # #         graph.add_node("compliance", self._compliance)
# # # # #         graph.add_node("report", self._report)

# # # # #         graph.add_edge(START, "metadata_and_profiling")
# # # # #         graph.add_edge("metadata_and_profiling", "classification")
# # # # #         graph.add_edge("classification", "dependency_mapping")
# # # # #         graph.add_edge("dependency_mapping", "compliance")
# # # # #         graph.add_edge("compliance", "report")
# # # # #         graph.add_edge("report", END)
# # # # #         return graph.compile()

# # # # #     def invoke(
# # # # #         self,
# # # # #         discovery_run_id: str,
# # # # #         connection_id: int,
# # # # #         scopes: list[str],
# # # # #         source_connection: Any,
# # # # #         selected_objects: list[dict[str, str]] | None = None,
# # # # #         selected_frameworks: list[str] | None = None,
# # # # #     ) -> DiscoveryState:
# # # # #         effective_scopes = set(scopes)
# # # # #         framework_codes = list(selected_frameworks or [])

# # # # #         # Auto-enable Stage 3 & Stage 5 when frameworks are selected
# # # # #         if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
# # # # #             effective_scopes.add("COLUMN_CLASSIFICATION")
# # # # #             effective_scopes.add("REGULATORY_COMPLIANCE")

# # # # #         initial_state: DiscoveryState = {
# # # # #             "discovery_run_id": discovery_run_id,
# # # # #             "connection_id": connection_id,
# # # # #             "requested_scopes": scopes,
# # # # #             "effective_scopes": sorted(effective_scopes),
# # # # #             "selected_objects": selected_objects or [],
# # # # #             "selected_frameworks": framework_codes,
# # # # #             "source_connection": source_connection,
# # # # #             "errors": [],
# # # # #             "status": "PENDING",
# # # # #         }
# # # # #         return self.graph.invoke(initial_state)






# # # # from __future__ import annotations

# # # # import asyncio
# # # # import logging
# # # # from types import SimpleNamespace
# # # # from typing import Any

# # # # from langgraph.graph import END, START, StateGraph

# # # # from src.orchestration.state import DiscoveryState
# # # # from src.repositories.compliance_repository import ComplianceRepository
# # # # from src.repositories.discovery_repository import DiscoveryRepository
# # # # from src.services.compliance_service import ComplianceService
# # # # from src.tools.classification_policy import (
# # # #     build_classification_summary,
# # # #     reconcile_linked_identifiers,
# # # # )

# # # # logger = logging.getLogger(__name__)


# # # # class DiscoverySupervisor:
# # # #     def __init__(
# # # #         self,
# # # #         metadata_agent,
# # # #         classification_agent,
# # # #         dependency_agent,
# # # #         compliance_service: ComplianceService,
# # # #         compliance_repository: ComplianceRepository,
# # # #         report_agent,
# # # #         repository: DiscoveryRepository,
# # # #     ):
# # # #         self.metadata_agent = metadata_agent
# # # #         self.classification_agent = classification_agent
# # # #         self.dependency_agent = dependency_agent
# # # #         self.compliance_service = compliance_service
# # # #         self.compliance_repository = compliance_repository
# # # #         self.report_agent = report_agent
# # # #         self.repository = repository
# # # #         self.graph = self._build_graph()

# # # #     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
# # # #         output = self.metadata_agent.run(
# # # #             run_id=state["discovery_run_id"],
# # # #             connection_id=state["connection_id"],
# # # #             source_connection=state["source_connection"],
# # # #             selected_objects=state.get("selected_objects", []),
# # # #         )
# # # #         return {**state, **output, "status": "RUNNING"}

# # # #     def _classify(self, state: DiscoveryState) -> DiscoveryState:
# # # #         run_id = state["discovery_run_id"]
# # # #         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# # # #             return state

# # # #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# # # #         self.repository.update_stage(
# # # #             run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns"
# # # #         )
# # # #         profiles = state.get("column_profiles", [])

# # # #         try:
# # # #             results = []

# # # #             # 1. Group columns by table
# # # #             tables_map: dict[tuple[str, str, int], list[dict]] = {}
# # # #             for p in profiles:
# # # #                 key = (p["schema_name"], p["table_name"], p["object_id"])
# # # #                 tables_map.setdefault(key, []).append(p)

# # # #             # 2. Invoke classification once per table chunk
# # # #             for (schema_name, table_name, object_id), cols in tables_map.items():
# # # #                 table_results = self.classification_agent.classify_table(
# # # #                     schema_name=schema_name,
# # # #                     table_name=table_name,
# # # #                     object_id=object_id,
# # # #                     columns=cols,
# # # #                 )
# # # #                 results.extend(table_results)

# # # #             # 3. Resume existing reconciliation logic
# # # #             results = reconcile_linked_identifiers(results, state.get("objects", []))
# # # #             summary = build_classification_summary(state.get("objects", []), profiles, results)
# # # #             ids = {
# # # #                 (p["schema_name"], p["table_name"], p["column_name"]): p["column_id"]
# # # #                 for p in profiles
# # # #             }
# # # #             saved = self.repository.save_classifications(run_id, results, ids)

# # # #             message = (
# # # #                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# # # #                 f"discovered columns across {len(tables_map)} table(s); {summary['excluded_columns']} "
# # # #                 "excluded because they had no eligible table profile."
# # # #             )
# # # #             self.repository.update_stage(
# # # #                 run_id,
# # # #                 "COLUMN_CLASSIFICATION",
# # # #                 "COMPLETED",
# # # #                 message,
# # # #                 len(results),
# # # #                 summary["eligible_columns"],
# # # #             )
# # # #             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# # # #             return {
# # # #                 **state,
# # # #                 "classifications": results,
# # # #                 "classification_records": saved,
# # # #                 "classification_summary": summary,
# # # #             }
# # # #         except Exception as error:
# # # #             logger.exception("Column classification failed")
# # # #             safe = f"Column classification failed: {error.__class__.__name__}"
# # # #             self.repository.update_stage(
# # # #                 run_id,
# # # #                 "COLUMN_CLASSIFICATION",
# # # #                 "FAILED",
# # # #                 "Column classification failed",
# # # #                 error_code="CLASSIFICATION_FAILED",
# # # #                 error_message=safe,
# # # #             )
# # # #             self.repository.update_run_status(
# # # #                 run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# # # #             )
# # # #             raise

# # # #     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
# # # #         run_id = state["discovery_run_id"]
# # # #         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
# # # #             return state

# # # #         self.repository.update_run_status(
# # # #             run_id=run_id,
# # # #             status="RUNNING",
# # # #             current_stage="DEPENDENCY_MAPPING",
# # # #             progress_percentage=65,
# # # #         )
# # # #         self.repository.update_stage(
# # # #             run_id=run_id,
# # # #             stage_name="DEPENDENCY_MAPPING",
# # # #             stage_status="RUNNING",
# # # #             message="Mapping database dependencies",
# # # #         )

# # # #         try:
# # # #             dependencies = self.dependency_agent.run(state.get("objects", []))
# # # #             saved_dependencies = self.repository.save_dependencies(
# # # #                 run_id=run_id,
# # # #                 edges=dependencies,
# # # #                 objects=state.get("objects", []),
# # # #             )
# # # #             self.repository.update_stage(
# # # #                 run_id=run_id,
# # # #                 stage_name="DEPENDENCY_MAPPING",
# # # #                 stage_status="COMPLETED",
# # # #                 message=f"Mapped {len(dependencies)} dependencies",
# # # #                 processed_items=len(dependencies),
# # # #                 total_items=len(dependencies),
# # # #             )
# # # #             self.repository.update_run_status(
# # # #                 run_id=run_id,
# # # #                 status="RUNNING",
# # # #                 current_stage="DEPENDENCY_MAPPING",
# # # #                 progress_percentage=75,
# # # #             )
# # # #             return {
# # # #                 **state,
# # # #                 "dependencies": dependencies,
# # # #                 "dependency_records": saved_dependencies,
# # # #             }
# # # #         except Exception as error:
# # # #             safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
# # # #             self.repository.update_stage(
# # # #                 run_id=run_id,
# # # #                 stage_name="DEPENDENCY_MAPPING",
# # # #                 stage_status="FAILED",
# # # #                 message="Dependency mapping failed",
# # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # #                 error_message=safe_error,
# # # #             )
# # # #             self.repository.update_run_status(
# # # #                 run_id=run_id,
# # # #                 status="FAILED",
# # # #                 current_stage="DEPENDENCY_MAPPING",
# # # #                 progress_percentage=65,
# # # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # # #                 error_message=safe_error,
# # # #             )
# # # #             raise

# # # #     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # # #         run_id = state["discovery_run_id"]
# # # #         selected_frameworks = list(state.get("selected_frameworks", []))

# # # #         if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # # #             return state

# # # #         stage_name = "REGULATORY_COMPLIANCE"
# # # #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # # #         self.repository.update_stage(
# # # #             run_id,
# # # #             stage_name,
# # # #             "RUNNING",
# # # #             f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # # #         )

# # # #         try:
# # # #             from src.services.compliance_service import calculate_metrics

# # # #             classification_records = state.get("classification_records", [])
# # # #             dependencies = state.get("dependencies", [])

# # # #             profiles_by_col: dict[tuple[str, str, str], dict[str, Any]] = {}
# # # #             profiles_by_tbl_col: dict[tuple[str, str], dict[str, Any]] = {}
# # # #             for p in state.get("column_profiles", []):
# # # #                 p_sch = str(p.get("schema_name") or "").lower()
# # # #                 p_tbl = str(p.get("table_name") or "").lower()
# # # #                 p_col = str(p.get("column_name") or "").lower()
# # # #                 profiles_by_col[(p_sch, p_tbl, p_col)] = p
# # # #                 profiles_by_tbl_col[(p_tbl, p_col)] = p

# # # #             posture_by_table: dict[tuple[str, str], dict[str, Any]] = {}
# # # #             posture_by_tbl_only: dict[str, dict[str, Any]] = {}
# # # #             for obj in state.get("objects", []):
# # # #                 o_sch = str(obj.get("schema_name") or "").lower()
# # # #                 o_tbl = str(obj.get("object_name") or "").lower()
# # # #                 o_posture = obj.get("posture_signals") or {}
# # # #                 posture_by_table[(o_sch, o_tbl)] = o_posture
# # # #                 posture_by_tbl_only[o_tbl] = o_posture

# # # #             # Enrich classification records with structural profiling & catalog security posture
# # # #             columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # # #             for col in classification_records:
# # # #                 sch = str(col.get("schema_name") or "").lower()
# # # #                 tbl = str(col.get("table_name") or "").lower()
# # # #                 cname = str(col.get("column_name") or "").lower()

# # # #                 prof = (
# # # #                     profiles_by_col.get((sch, tbl, cname))
# # # #                     or profiles_by_tbl_col.get((tbl, cname))
# # # #                     or {}
# # # #                 )
# # # #                 posture = (
# # # #                     posture_by_table.get((sch, tbl))
# # # #                     or posture_by_tbl_only.get(tbl)
# # # #                     or {}
# # # #                 )
# # # #                 grantees = posture.get("select_grantees", [])

# # # #                 data_type = str(col.get("data_type") or prof.get("data_type") or "").upper()
# # # #                 distinct_count = prof.get("distinct_count") or 0
# # # #                 row_count = prof.get("table_row_count") or 0
# # # #                 distinct_ratio = (distinct_count / row_count) if row_count else 0.0

# # # #                 enriched_col = {
# # # #                     **col,
# # # #                     "structural_profile": {
# # # #                         "data_type": data_type,
# # # #                         "is_free_text": (
# # # #                             data_type in ("TEXT", "CHARACTER VARYING", "VARCHAR")
# # # #                             and distinct_ratio > 0.5
# # # #                         ),
# # # #                     },
# # # #                     "posture_signals": {
# # # #                         "is_read_replica": posture.get("is_read_replica", False),
# # # #                         "readable_by_public": "PUBLIC" in grantees,
# # # #                         "select_grantees": grantees,
# # # #                         "rls_enabled": posture.get("rls_enabled", False),
# # # #                         "is_masked": cname in posture.get("masked_columns", []),
# # # #                     },
# # # #                 }

# # # #                 table = col.get("table_name", "default_table")
# # # #                 columns_by_table.setdefault(table, []).append(enriched_col)

# # # #             # Dictionary to collect findings across all tables per framework
# # # #             findings_by_framework: dict[str, list[Any]] = {
# # # #                 fw.upper().strip(): [] for fw in selected_frameworks
# # # #             }

# # # #             # 1. Evaluate each table and accumulate findings
# # # #             for table_name, cols in columns_by_table.items():
# # # #                 audit_results = asyncio.run(
# # # #                     self.compliance_service.evaluate_run_compliance(
# # # #                         discovery_run_id=str(run_id),
# # # #                         table_name=table_name,
# # # #                         classified_columns=cols,
# # # #                         selected_frameworks=selected_frameworks,
# # # #                         dependency_edges=dependencies,
# # # #                     )
# # # #                 )

# # # #                 for res in audit_results:
# # # #                     fw_code = res.framework_code.upper().strip()
# # # #                     for f in res.findings:
# # # #                         # Convert to dict and wrap in SimpleNamespace to safely attach table_name
# # # #                         f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
# # # #                         f_data["table_name"] = table_name
# # # #                         wrapped_finding = SimpleNamespace(**f_data)
# # # #                         findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

# # # #             # 2. Persist one consolidated assessment per framework
# # # #             persisted_frameworks = []
# # # #             for fw_code, all_findings in findings_by_framework.items():
# # # #                 metrics = calculate_metrics(all_findings)
# # # #                 self.compliance_repository.save_framework_assessment(
# # # #                     discovery_run_id=str(run_id),
# # # #                     framework_code=fw_code,
# # # #                     metrics=metrics,
# # # #                     findings=all_findings,
# # # #                 )
# # # #                 persisted_frameworks.append({
# # # #                     "framework_code": fw_code,
# # # #                     "score": metrics.score,
# # # #                     "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
# # # #                     "assessment_status": str(
# # # #                         getattr(metrics.assessment_status, "value", metrics.assessment_status)
# # # #                     ),
# # # #                     "good_count": metrics.good_count,
# # # #                     "in_scope_count": metrics.total_in_scope,
# # # #                     "critical_count": metrics.critical_count,
# # # #                     "serious_count": metrics.serious_count,
# # # #                     "needs_review_count": metrics.needs_review_count,
# # # #                     "findings_count": len(all_findings),
# # # #                     "findings": [vars(f) for f in all_findings],
# # # #                 })

# # # #             message = (
# # # #                 f"Evaluated {len(persisted_frameworks)} framework(s) "
# # # #                 f"across {len(columns_by_table)} table(s)"
# # # #             )
# # # #             self.repository.update_stage(
# # # #                 run_id,
# # # #                 stage_name,
# # # #                 "COMPLETED",
# # # #                 message,
# # # #                 len(persisted_frameworks),
# # # #                 len(selected_frameworks),
# # # #             )
# # # #             self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # # #             return {
# # # #                 **state,
# # # #                 "compliance_results": persisted_frameworks,
# # # #             }

# # # #         except Exception as error:
# # # #             safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # # #             self.repository.update_stage(
# # # #                 run_id,
# # # #                 stage_name,
# # # #                 "FAILED",
# # # #                 "Compliance evaluation failed",
# # # #                 error_code="COMPLIANCE_EVALUATION_FAILED",
# # # #                 error_message=safe_error,
# # # #             )
# # # #             self.repository.update_run_status(
# # # #                 run_id,
# # # #                 "FAILED",
# # # #                 stage_name,
# # # #                 78,
# # # #                 "COMPLIANCE_EVALUATION_FAILED",
# # # #                 safe_error,
# # # #             )
# # # #             raise

# # # #     def _report(self, state: DiscoveryState) -> DiscoveryState:
# # # #         run_id = state["discovery_run_id"]
# # # #         self.repository.update_run_status(
# # # #             run_id=run_id,
# # # #             status="RUNNING",
# # # #             current_stage="REPORT_FINALIZATION",
# # # #             progress_percentage=95,
# # # #         )
# # # #         self.repository.update_stage(
# # # #             run_id=run_id,
# # # #             stage_name="REPORT_FINALIZATION",
# # # #             stage_status="RUNNING",
# # # #             message="Building discovery report",
# # # #         )

# # # #         report = self.report_agent.build(state)

# # # #         self.repository.update_stage(
# # # #             run_id=run_id,
# # # #             stage_name="REPORT_FINALIZATION",
# # # #             stage_status="COMPLETED",
# # # #             message="Discovery report completed",
# # # #             processed_items=1,
# # # #             total_items=1,
# # # #         )
# # # #         self.repository.update_run_status(
# # # #             run_id=run_id,
# # # #             status="SUCCEEDED",
# # # #             current_stage="REPORT_FINALIZATION",
# # # #             progress_percentage=100,
# # # #         )
# # # #         return {**state, "report": report, "status": "SUCCEEDED"}

# # # #     def _build_graph(self):
# # # #         graph = StateGraph(DiscoveryState)
# # # #         graph.add_node("metadata_and_profiling", self._metadata)
# # # #         graph.add_node("classification", self._classify)
# # # #         graph.add_node("dependency_mapping", self._dependencies)
# # # #         graph.add_node("compliance", self._compliance)
# # # #         graph.add_node("report", self._report)

# # # #         graph.add_edge(START, "metadata_and_profiling")
# # # #         graph.add_edge("metadata_and_profiling", "classification")
# # # #         graph.add_edge("classification", "dependency_mapping")
# # # #         graph.add_edge("dependency_mapping", "compliance")
# # # #         graph.add_edge("compliance", "report")
# # # #         graph.add_edge("report", END)
# # # #         return graph.compile()

# # # #     def invoke(
# # # #         self,
# # # #         discovery_run_id: str,
# # # #         connection_id: int,
# # # #         scopes: list[str],
# # # #         source_connection: Any,
# # # #         selected_objects: list[dict[str, str]] | None = None,
# # # #         selected_frameworks: list[str] | None = None,
# # # #     ) -> DiscoveryState:
# # # #         effective_scopes = set(scopes)
# # # #         framework_codes = list(selected_frameworks or [])

# # # #         # Auto-enable Stage 3 & Stage 5 when frameworks are selected
# # # #         if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
# # # #             effective_scopes.add("COLUMN_CLASSIFICATION")
# # # #             effective_scopes.add("REGULATORY_COMPLIANCE")

# # # #         initial_state: DiscoveryState = {
# # # #             "discovery_run_id": discovery_run_id,
# # # #             "connection_id": connection_id,
# # # #             "requested_scopes": scopes,
# # # #             "effective_scopes": sorted(effective_scopes),
# # # #             "selected_objects": selected_objects or [],
# # # #             "selected_frameworks": framework_codes,
# # # #             "source_connection": source_connection,
# # # #             "errors": [],
# # # #             "status": "PENDING",
# # # #         }
# # # #         return self.graph.invoke(initial_state)





# # # from __future__ import annotations

# # # import asyncio
# # # import logging
# # # from types import SimpleNamespace
# # # from typing import Any

# # # from langgraph.graph import END, START, StateGraph

# # # from src.orchestration.state import DiscoveryState
# # # from src.repositories.compliance_repository import ComplianceRepository
# # # from src.repositories.discovery_repository import DiscoveryRepository
# # # from src.services.compliance_service import ComplianceService
# # # from src.tools.classification_policy import (
# # #     build_classification_summary,
# # #     reconcile_linked_identifiers,
# # # )

# # # logger = logging.getLogger(__name__)


# # # class DiscoverySupervisor:
# # #     def __init__(
# # #         self,
# # #         metadata_agent,
# # #         classification_agent,
# # #         dependency_agent,
# # #         compliance_service: ComplianceService,
# # #         compliance_repository: ComplianceRepository,
# # #         report_agent,
# # #         repository: DiscoveryRepository,
# # #     ):
# # #         self.metadata_agent = metadata_agent
# # #         self.classification_agent = classification_agent
# # #         self.dependency_agent = dependency_agent
# # #         self.compliance_service = compliance_service
# # #         self.compliance_repository = compliance_repository
# # #         self.report_agent = report_agent
# # #         self.repository = repository
# # #         self.graph = self._build_graph()

# # #     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
# # #         output = self.metadata_agent.run(
# # #             run_id=state["discovery_run_id"],
# # #             connection_id=state["connection_id"],
# # #             source_connection=state["source_connection"],
# # #             selected_objects=state.get("selected_objects", []),
# # #         )
# # #         return {**state, **output, "status": "RUNNING"}

# # #     def _classify(self, state: DiscoveryState) -> DiscoveryState:
# # #         run_id = state["discovery_run_id"]
# # #         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# # #             return state

# # #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# # #         self.repository.update_stage(
# # #             run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns"
# # #         )
# # #         profiles = state.get("column_profiles", [])

# # #         try:
# # #             results = []

# # #             # 1. Group columns by table
# # #             tables_map: dict[tuple[str, str, int], list[dict]] = {}
# # #             for p in profiles:
# # #                 key = (p["schema_name"], p["table_name"], p["object_id"])
# # #                 tables_map.setdefault(key, []).append(p)

# # #             # 2. Invoke classification once per table chunk
# # #             for (schema_name, table_name, object_id), cols in tables_map.items():
# # #                 table_results = self.classification_agent.classify_table(
# # #                     schema_name=schema_name,
# # #                     table_name=table_name,
# # #                     object_id=object_id,
# # #                     columns=cols,
# # #                 )
# # #                 results.extend(table_results)

# # #             # 3. Resume existing reconciliation logic
# # #             results = reconcile_linked_identifiers(results, state.get("objects", []))
# # #             summary = build_classification_summary(state.get("objects", []), profiles, results)
# # #             ids = {
# # #                 (p["schema_name"], p["table_name"], p["column_name"]): p["column_id"]
# # #                 for p in profiles
# # #             }
# # #             saved = self.repository.save_classifications(run_id, results, ids)

# # #             message = (
# # #                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# # #                 f"discovered columns across {len(tables_map)} table(s); {summary['excluded_columns']} "
# # #                 "excluded because they had no eligible table profile."
# # #             )
# # #             self.repository.update_stage(
# # #                 run_id,
# # #                 "COLUMN_CLASSIFICATION",
# # #                 "COMPLETED",
# # #                 message,
# # #                 len(results),
# # #                 summary["eligible_columns"],
# # #             )
# # #             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# # #             return {
# # #                 **state,
# # #                 "classifications": results,
# # #                 "classification_records": saved,
# # #                 "classification_summary": summary,
# # #             }
# # #         except Exception as error:
# # #             logger.exception("Column classification failed")
# # #             safe = f"Column classification failed: {error.__class__.__name__}"
# # #             self.repository.update_stage(
# # #                 run_id,
# # #                 "COLUMN_CLASSIFICATION",
# # #                 "FAILED",
# # #                 "Column classification failed",
# # #                 error_code="CLASSIFICATION_FAILED",
# # #                 error_message=safe,
# # #             )
# # #             self.repository.update_run_status(
# # #                 run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# # #             )
# # #             raise

# # #     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
# # #         run_id = state["discovery_run_id"]
# # #         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
# # #             return state

# # #         self.repository.update_run_status(
# # #             run_id=run_id,
# # #             status="RUNNING",
# # #             current_stage="DEPENDENCY_MAPPING",
# # #             progress_percentage=65,
# # #         )
# # #         self.repository.update_stage(
# # #             run_id=run_id,
# # #             stage_name="DEPENDENCY_MAPPING",
# # #             stage_status="RUNNING",
# # #             message="Mapping database dependencies",
# # #         )

# # #         try:
# # #             dependencies = self.dependency_agent.run(state.get("objects", []))
# # #             saved_dependencies = self.repository.save_dependencies(
# # #                 run_id=run_id,
# # #                 edges=dependencies,
# # #                 objects=state.get("objects", []),
# # #             )
# # #             self.repository.update_stage(
# # #                 run_id=run_id,
# # #                 stage_name="DEPENDENCY_MAPPING",
# # #                 stage_status="COMPLETED",
# # #                 message=f"Mapped {len(dependencies)} dependencies",
# # #                 processed_items=len(dependencies),
# # #                 total_items=len(dependencies),
# # #             )
# # #             self.repository.update_run_status(
# # #                 run_id=run_id,
# # #                 status="RUNNING",
# # #                 current_stage="DEPENDENCY_MAPPING",
# # #                 progress_percentage=75,
# # #             )
# # #             return {
# # #                 **state,
# # #                 "dependencies": dependencies,
# # #                 "dependency_records": saved_dependencies,
# # #             }
# # #         except Exception as error:
# # #             safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
# # #             self.repository.update_stage(
# # #                 run_id=run_id,
# # #                 stage_name="DEPENDENCY_MAPPING",
# # #                 stage_status="FAILED",
# # #                 message="Dependency mapping failed",
# # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # #                 error_message=safe_error,
# # #             )
# # #             self.repository.update_run_status(
# # #                 run_id=run_id,
# # #                 status="FAILED",
# # #                 current_stage="DEPENDENCY_MAPPING",
# # #                 progress_percentage=65,
# # #                 error_code="DEPENDENCY_MAPPING_FAILED",
# # #                 error_message=safe_error,
# # #             )
# # #             raise

# # #     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# # #         run_id = state["discovery_run_id"]
# # #         selected_frameworks = list(state.get("selected_frameworks", []))

# # #         if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# # #             return state

# # #         stage_name = "REGULATORY_COMPLIANCE"
# # #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# # #         self.repository.update_stage(
# # #             run_id,
# # #             stage_name,
# # #             "RUNNING",
# # #             f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# # #         )

# # #         try:
# # #             from src.services.compliance_service import calculate_metrics

# # #             classification_records = state.get("classification_records", [])
# # #             dependencies = state.get("dependencies", [])

# # #             profiles_by_col: dict[tuple[str, str, str], dict[str, Any]] = {}
# # #             profiles_by_tbl_col: dict[tuple[str, str], dict[str, Any]] = {}
# # #             for p in state.get("column_profiles", []):
# # #                 p_sch = str(p.get("schema_name") or "").lower()
# # #                 p_tbl = str(p.get("table_name") or "").lower()
# # #                 p_col = str(p.get("column_name") or "").lower()
# # #                 profiles_by_col[(p_sch, p_tbl, p_col)] = p
# # #                 profiles_by_tbl_col[(p_tbl, p_col)] = p

# # #             objects_by_table: dict[tuple[str, str], dict[str, Any]] = {}
# # #             objects_by_tbl_only: dict[str, dict[str, Any]] = {}
# # #             for obj in state.get("objects", []):
# # #                 o_sch = str(obj.get("schema_name") or "").lower()
# # #                 o_tbl = str(obj.get("object_name") or "").lower()
# # #                 objects_by_table[(o_sch, o_tbl)] = obj
# # #                 objects_by_tbl_only[o_tbl] = obj

# # #             # Enrich classification records with structural profiling, role flags & catalog posture
# # #             columns_by_table: dict[str, list[dict[str, Any]]] = {}
# # #             for col in classification_records:
# # #                 sch = str(col.get("schema_name") or "").lower()
# # #                 tbl = str(col.get("table_name") or "").lower()
# # #                 cname = str(col.get("column_name") or "").lower()

# # #                 prof = (
# # #                     profiles_by_col.get((sch, tbl, cname))
# # #                     or profiles_by_tbl_col.get((tbl, cname))
# # #                     or {}
# # #                 )
# # #                 obj = (
# # #                     objects_by_table.get((sch, tbl))
# # #                     or objects_by_tbl_only.get(tbl)
# # #                     or {}
# # #                 )
# # #                 posture = obj.get("posture_signals") or {}
# # #                 grantees = posture.get("select_grantees", [])
# # #                 object_type = str(obj.get("object_type") or "TABLE").upper()

# # #                 data_type = str(col.get("data_type") or prof.get("data_type") or "").upper()
# # #                 distinct_count = prof.get("distinct_count") or 0
# # #                 row_count = prof.get("table_row_count") or 0
# # #                 distinct_ratio = (distinct_count / row_count) if row_count else 0.0
# # #                 avg_length = prof.get("avg_length")
# # #                 is_text_type = data_type in ("TEXT", "CHARACTER VARYING", "VARCHAR")

# # #                 if avg_length is not None:
# # #                     is_free_text = (
# # #                         is_text_type and float(avg_length) > 40 and distinct_ratio > 0.5
# # #                     )
# # #                 else:
# # #                     is_free_text = is_text_type and distinct_ratio > 0.5

# # #                 enriched_col = {
# # #                     **col,
# # #                     "structural_profile": {
# # #                         "object_type": object_type,
# # #                         "data_type": data_type,
# # #                         "is_primary_key": bool(
# # #                             col.get("is_primary_key") or prof.get("is_primary_key")
# # #                         ),
# # #                         "is_foreign_key": bool(
# # #                             col.get("is_foreign_key") or prof.get("is_foreign_key")
# # #                         ),
# # #                         "distinct_count": distinct_count,
# # #                         "is_free_text": is_free_text,
# # #                     },
# # #                     "posture_signals": {
# # #                         "is_read_replica": posture.get("is_read_replica", False),
# # #                         "readable_by_public": "PUBLIC" in grantees,
# # #                         "select_grantees": grantees,
# # #                         "rls_enabled": posture.get("rls_enabled", False),
# # #                         "is_masked": cname in posture.get("masked_columns", []),
# # #                     },
# # #                 }

# # #                 table = col.get("table_name", "default_table")
# # #                 columns_by_table.setdefault(table, []).append(enriched_col)

# # #             # Dictionary to collect findings across all tables per framework
# # #             findings_by_framework: dict[str, list[Any]] = {
# # #                 fw.upper().strip(): [] for fw in selected_frameworks
# # #             }

# # #             # 1. Evaluate each table and accumulate findings
# # #             for table_name, cols in columns_by_table.items():
# # #                 audit_results = asyncio.run(
# # #                     self.compliance_service.evaluate_run_compliance(
# # #                         discovery_run_id=str(run_id),
# # #                         table_name=table_name,
# # #                         classified_columns=cols,
# # #                         selected_frameworks=selected_frameworks,
# # #                         dependency_edges=dependencies,
# # #                     )
# # #                 )

# # #                 for res in audit_results:
# # #                     fw_code = res.framework_code.upper().strip()
# # #                     for f in res.findings:
# # #                         # Convert to dict and wrap in SimpleNamespace to safely attach table_name
# # #                         f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
# # #                         f_data["table_name"] = table_name
# # #                         wrapped_finding = SimpleNamespace(**f_data)
# # #                         findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

# # #             # 2. Persist one consolidated assessment per framework
# # #             persisted_frameworks = []
# # #             for fw_code, all_findings in findings_by_framework.items():
# # #                 metrics = calculate_metrics(all_findings)
# # #                 self.compliance_repository.save_framework_assessment(
# # #                     discovery_run_id=str(run_id),
# # #                     framework_code=fw_code,
# # #                     metrics=metrics,
# # #                     findings=all_findings,
# # #                 )
# # #                 persisted_frameworks.append({
# # #                     "framework_code": fw_code,
# # #                     "score": metrics.score,
# # #                     "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
# # #                     "assessment_status": str(
# # #                         getattr(metrics.assessment_status, "value", metrics.assessment_status)
# # #                     ),
# # #                     "good_count": metrics.good_count,
# # #                     "in_scope_count": metrics.total_in_scope,
# # #                     "critical_count": metrics.critical_count,
# # #                     "serious_count": metrics.serious_count,
# # #                     "needs_review_count": metrics.needs_review_count,
# # #                     "findings_count": len(all_findings),
# # #                     "findings": [vars(f) for f in all_findings],
# # #                 })

# # #             message = (
# # #                 f"Evaluated {len(persisted_frameworks)} framework(s) "
# # #                 f"across {len(columns_by_table)} table(s)"
# # #             )
# # #             self.repository.update_stage(
# # #                 run_id,
# # #                 stage_name,
# # #                 "COMPLETED",
# # #                 message,
# # #                 len(persisted_frameworks),
# # #                 len(selected_frameworks),
# # #             )
# # #             self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# # #             return {
# # #                 **state,
# # #                 "compliance_results": persisted_frameworks,
# # #             }

# # #         except Exception as error:
# # #             safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# # #             self.repository.update_stage(
# # #                 run_id,
# # #                 stage_name,
# # #                 "FAILED",
# # #                 "Compliance evaluation failed",
# # #                 error_code="COMPLIANCE_EVALUATION_FAILED",
# # #                 error_message=safe_error,
# # #             )
# # #             self.repository.update_run_status(
# # #                 run_id,
# # #                 "FAILED",
# # #                 stage_name,
# # #                 78,
# # #                 "COMPLIANCE_EVALUATION_FAILED",
# # #                 safe_error,
# # #             )
# # #             raise

# # #     def _report(self, state: DiscoveryState) -> DiscoveryState:
# # #         run_id = state["discovery_run_id"]
# # #         self.repository.update_run_status(
# # #             run_id=run_id,
# # #             status="RUNNING",
# # #             current_stage="REPORT_FINALIZATION",
# # #             progress_percentage=95,
# # #         )
# # #         self.repository.update_stage(
# # #             run_id=run_id,
# # #             stage_name="REPORT_FINALIZATION",
# # #             stage_status="RUNNING",
# # #             message="Building discovery report",
# # #         )

# # #         report = self.report_agent.build(state)

# # #         self.repository.update_stage(
# # #             run_id=run_id,
# # #             stage_name="REPORT_FINALIZATION",
# # #             stage_status="COMPLETED",
# # #             message="Discovery report completed",
# # #             processed_items=1,
# # #             total_items=1,
# # #         )
# # #         self.repository.update_run_status(
# # #             run_id=run_id,
# # #             status="SUCCEEDED",
# # #             current_stage="REPORT_FINALIZATION",
# # #             progress_percentage=100,
# # #         )
# # #         return {**state, "report": report, "status": "SUCCEEDED"}

# # #     def _build_graph(self):
# # #         graph = StateGraph(DiscoveryState)
# # #         graph.add_node("metadata_and_profiling", self._metadata)
# # #         graph.add_node("classification", self._classify)
# # #         graph.add_node("dependency_mapping", self._dependencies)
# # #         graph.add_node("compliance", self._compliance)
# # #         graph.add_node("report", self._report)

# # #         graph.add_edge(START, "metadata_and_profiling")
# # #         graph.add_edge("metadata_and_profiling", "classification")
# # #         graph.add_edge("classification", "dependency_mapping")
# # #         graph.add_edge("dependency_mapping", "compliance")
# # #         graph.add_edge("compliance", "report")
# # #         graph.add_edge("report", END)
# # #         return graph.compile()

# # #     def invoke(
# # #         self,
# # #         discovery_run_id: str,
# # #         connection_id: int,
# # #         scopes: list[str],
# # #         source_connection: Any,
# # #         selected_objects: list[dict[str, str]] | None = None,
# # #         selected_frameworks: list[str] | None = None,
# # #     ) -> DiscoveryState:
# # #         effective_scopes = set(scopes)
# # #         framework_codes = list(selected_frameworks or [])

# # #         # Auto-enable Stage 3 & Stage 5 when frameworks are selected
# # #         if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
# # #             effective_scopes.add("COLUMN_CLASSIFICATION")
# # #             effective_scopes.add("REGULATORY_COMPLIANCE")

# # #         initial_state: DiscoveryState = {
# # #             "discovery_run_id": discovery_run_id,
# # #             "connection_id": connection_id,
# # #             "requested_scopes": scopes,
# # #             "effective_scopes": sorted(effective_scopes),
# # #             "selected_objects": selected_objects or [],
# # #             "selected_frameworks": framework_codes,
# # #             "source_connection": source_connection,
# # #             "errors": [],
# # #             "status": "PENDING",
# # #         }
# # #         return self.graph.invoke(initial_state)










# # from __future__ import annotations

# # import asyncio
# # import logging
# # from types import SimpleNamespace
# # from typing import Any

# # from langgraph.graph import END, START, StateGraph

# # from src.orchestration.state import DiscoveryState
# # from src.repositories.compliance_repository import ComplianceRepository
# # from src.repositories.discovery_repository import DiscoveryRepository
# # from src.services.compliance_service import ComplianceService
# # from src.tools.classification_policy import (
# #     build_classification_summary,
# #     reconcile_linked_identifiers,
# # )

# # logger = logging.getLogger(__name__)


# # class DiscoverySupervisor:
# #     def __init__(
# #         self,
# #         metadata_agent,
# #         classification_agent,
# #         dependency_agent,
# #         compliance_service: ComplianceService,
# #         compliance_repository: ComplianceRepository,
# #         report_agent,
# #         repository: DiscoveryRepository,
# #     ):
# #         self.metadata_agent = metadata_agent
# #         self.classification_agent = classification_agent
# #         self.dependency_agent = dependency_agent
# #         self.compliance_service = compliance_service
# #         self.compliance_repository = compliance_repository
# #         self.report_agent = report_agent
# #         self.repository = repository
# #         self.graph = self._build_graph()

# #     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
# #         output = self.metadata_agent.run(
# #             run_id=state["discovery_run_id"],
# #             connection_id=state["connection_id"],
# #             source_connection=state["source_connection"],
# #             selected_objects=state.get("selected_objects", []),
# #         )
# #         return {**state, **output, "status": "RUNNING"}

# #     def _classify(self, state: DiscoveryState) -> DiscoveryState:
# #         run_id = state["discovery_run_id"]
# #         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
# #             return state

# #         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
# #         self.repository.update_stage(
# #             run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns"
# #         )
# #         profiles = state.get("column_profiles", [])

# #         try:
# #             # 1. Group columns by table
# #             tables_map: dict[tuple[str, str, int], list[dict]] = {}
# #             for p in profiles:
# #                 key = (p["schema_name"], p["table_name"], p["object_id"])
# #                 tables_map.setdefault(key, []).append(p)

# #             # 2. Invoke table-batched LLM classification concurrently
# #             results = asyncio.run(
# #                 self.classification_agent.classify_tables_async(tables_map)
# #             )

# #             # 3. Resume deterministic FK reconciliation & persistence
# #             results = reconcile_linked_identifiers(results, state.get("objects", []))
# #             summary = build_classification_summary(state.get("objects", []), profiles, results)
# #             ids = {
# #                 (p["schema_name"], p["table_name"], p["column_name"]): p["column_id"]
# #                 for p in profiles
# #             }
# #             saved = self.repository.save_classifications(run_id, results, ids)

# #             message = (
# #                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
# #                 f"discovered columns across {len(tables_map)} table(s); {summary['excluded_columns']} "
# #                 "excluded because they had no eligible table profile."
# #             )
# #             self.repository.update_stage(
# #                 run_id,
# #                 "COLUMN_CLASSIFICATION",
# #                 "COMPLETED",
# #                 message,
# #                 len(results),
# #                 summary["eligible_columns"],
# #             )
# #             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
# #             return {
# #                 **state,
# #                 "classifications": results,
# #                 "classification_records": saved,
# #                 "classification_summary": summary,
# #             }
# #         except Exception as error:
# #             logger.exception("Column classification failed")
# #             safe = f"Column classification failed: {error.__class__.__name__}"
# #             self.repository.update_stage(
# #                 run_id,
# #                 "COLUMN_CLASSIFICATION",
# #                 "FAILED",
# #                 "Column classification failed",
# #                 error_code="CLASSIFICATION_FAILED",
# #                 error_message=safe,
# #             )
# #             self.repository.update_run_status(
# #                 run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
# #             )
# #             raise

# #     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
# #         run_id = state["discovery_run_id"]
# #         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
# #             return state

# #         self.repository.update_run_status(
# #             run_id=run_id,
# #             status="RUNNING",
# #             current_stage="DEPENDENCY_MAPPING",
# #             progress_percentage=65,
# #         )
# #         self.repository.update_stage(
# #             run_id=run_id,
# #             stage_name="DEPENDENCY_MAPPING",
# #             stage_status="RUNNING",
# #             message="Mapping database dependencies",
# #         )

# #         try:
# #             dependencies = self.dependency_agent.run(state.get("objects", []))
# #             saved_dependencies = self.repository.save_dependencies(
# #                 run_id=run_id,
# #                 edges=dependencies,
# #                 objects=state.get("objects", []),
# #             )
# #             self.repository.update_stage(
# #                 run_id=run_id,
# #                 stage_name="DEPENDENCY_MAPPING",
# #                 stage_status="COMPLETED",
# #                 message=f"Mapped {len(dependencies)} dependencies",
# #                 processed_items=len(dependencies),
# #                 total_items=len(dependencies),
# #             )
# #             self.repository.update_run_status(
# #                 run_id=run_id,
# #                 status="RUNNING",
# #                 current_stage="DEPENDENCY_MAPPING",
# #                 progress_percentage=75,
# #             )
# #             return {
# #                 **state,
# #                 "dependencies": dependencies,
# #                 "dependency_records": saved_dependencies,
# #             }
# #         except Exception as error:
# #             safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
# #             self.repository.update_stage(
# #                 run_id=run_id,
# #                 stage_name="DEPENDENCY_MAPPING",
# #                 stage_status="FAILED",
# #                 message="Dependency mapping failed",
# #                 error_code="DEPENDENCY_MAPPING_FAILED",
# #                 error_message=safe_error,
# #             )
# #             self.repository.update_run_status(
# #                 run_id=run_id,
# #                 status="FAILED",
# #                 current_stage="DEPENDENCY_MAPPING",
# #                 progress_percentage=65,
# #                 error_code="DEPENDENCY_MAPPING_FAILED",
# #                 error_message=safe_error,
# #             )
# #             raise

# #     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
# #         run_id = state["discovery_run_id"]
# #         selected_frameworks = list(state.get("selected_frameworks", []))

# #         if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
# #             return state

# #         stage_name = "REGULATORY_COMPLIANCE"
# #         self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
# #         self.repository.update_stage(
# #             run_id,
# #             stage_name,
# #             "RUNNING",
# #             f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
# #         )

# #         try:
# #             from src.services.compliance_service import calculate_metrics

# #             classification_records = state.get("classification_records", [])
# #             dependencies = state.get("dependencies", [])

# #             profiles_by_col: dict[tuple[str, str, str], dict[str, Any]] = {}
# #             profiles_by_tbl_col: dict[tuple[str, str], dict[str, Any]] = {}
# #             for p in state.get("column_profiles", []):
# #                 p_sch = str(p.get("schema_name") or "").lower()
# #                 p_tbl = str(p.get("table_name") or "").lower()
# #                 p_col = str(p.get("column_name") or "").lower()
# #                 profiles_by_col[(p_sch, p_tbl, p_col)] = p
# #                 profiles_by_tbl_col[(p_tbl, p_col)] = p

# #             objects_by_table: dict[tuple[str, str], dict[str, Any]] = {}
# #             objects_by_tbl_only: dict[str, dict[str, Any]] = {}
# #             for obj in state.get("objects", []):
# #                 o_sch = str(obj.get("schema_name") or "").lower()
# #                 o_tbl = str(obj.get("object_name") or "").lower()
# #                 objects_by_table[(o_sch, o_tbl)] = obj
# #                 objects_by_tbl_only[o_tbl] = obj

# #             # Enrich classification records with structural profiling, role flags & catalog posture
# #             columns_by_table: dict[str, list[dict[str, Any]]] = {}
# #             for col in classification_records:
# #                 sch = str(col.get("schema_name") or "").lower()
# #                 tbl = str(col.get("table_name") or "").lower()
# #                 cname = str(col.get("column_name") or "").lower()

# #                 prof = (
# #                     profiles_by_col.get((sch, tbl, cname))
# #                     or profiles_by_tbl_col.get((tbl, cname))
# #                     or {}
# #                 )
# #                 obj = (
# #                     objects_by_table.get((sch, tbl))
# #                     or objects_by_tbl_only.get(tbl)
# #                     or {}
# #                 )
# #                 posture = obj.get("posture_signals") or {}
# #                 grantees = posture.get("select_grantees", [])
# #                 object_type = str(obj.get("object_type") or "TABLE").upper()

# #                 data_type = str(col.get("data_type") or prof.get("data_type") or "").upper()
# #                 distinct_count = prof.get("distinct_count") or 0
# #                 row_count = prof.get("table_row_count") or 0
# #                 distinct_ratio = (distinct_count / row_count) if row_count else 0.0
# #                 avg_length = prof.get("avg_length")
# #                 is_text_type = data_type in ("TEXT", "CHARACTER VARYING", "VARCHAR")

# #                 if avg_length is not None:
# #                     is_free_text = (
# #                         is_text_type and float(avg_length) > 40 and distinct_ratio > 0.5
# #                     )
# #                 else:
# #                     is_free_text = is_text_type and distinct_ratio > 0.5

# #                 enriched_col = {
# #                     **col,
# #                     "structural_profile": {
# #                         "object_type": object_type,
# #                         "data_type": data_type,
# #                         "is_primary_key": bool(
# #                             col.get("is_primary_key") or prof.get("is_primary_key")
# #                         ),
# #                         "is_foreign_key": bool(
# #                             col.get("is_foreign_key") or prof.get("is_foreign_key")
# #                         ),
# #                         "distinct_count": distinct_count,
# #                         "is_free_text": is_free_text,
# #                     },
# #                     "posture_signals": {
# #                         "is_read_replica": posture.get("is_read_replica", False),
# #                         "readable_by_public": "PUBLIC" in grantees,
# #                         "select_grantees": grantees,
# #                         "rls_enabled": posture.get("rls_enabled", False),
# #                         "is_masked": cname in posture.get("masked_columns", []),
# #                     },
# #                 }

# #                 table = col.get("table_name", "default_table")
# #                 columns_by_table.setdefault(table, []).append(enriched_col)

# #             # Dictionary to collect findings across all tables per framework
# #             findings_by_framework: dict[str, list[Any]] = {
# #                 fw.upper().strip(): [] for fw in selected_frameworks
# #             }

# #             # 1. Evaluate each table and accumulate findings
# #             for table_name, cols in columns_by_table.items():
# #                 audit_results = asyncio.run(
# #                     self.compliance_service.evaluate_run_compliance(
# #                         discovery_run_id=str(run_id),
# #                         table_name=table_name,
# #                         classified_columns=cols,
# #                         selected_frameworks=selected_frameworks,
# #                         dependency_edges=dependencies,
# #                     )
# #                 )

# #                 for res in audit_results:
# #                     fw_code = res.framework_code.upper().strip()
# #                     for f in res.findings:
# #                         # Convert to dict and wrap in SimpleNamespace to safely attach table_name
# #                         f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
# #                         f_data["table_name"] = table_name
# #                         wrapped_finding = SimpleNamespace(**f_data)
# #                         findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

# #             # 2. Persist one consolidated assessment per framework
# #             persisted_frameworks = []
# #             for fw_code, all_findings in findings_by_framework.items():
# #                 metrics = calculate_metrics(all_findings)
# #                 self.compliance_repository.save_framework_assessment(
# #                     discovery_run_id=str(run_id),
# #                     framework_code=fw_code,
# #                     metrics=metrics,
# #                     findings=all_findings,
# #                 )
# #                 persisted_frameworks.append({
# #                     "framework_code": fw_code,
# #                     "score": metrics.score,
# #                     "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
# #                     "assessment_status": str(
# #                         getattr(metrics.assessment_status, "value", metrics.assessment_status)
# #                     ),
# #                     "good_count": metrics.good_count,
# #                     "in_scope_count": metrics.total_in_scope,
# #                     "critical_count": metrics.critical_count,
# #                     "serious_count": metrics.serious_count,
# #                     "needs_review_count": metrics.needs_review_count,
# #                     "findings_count": len(all_findings),
# #                     "findings": [vars(f) for f in all_findings],
# #                 })

# #             message = (
# #                 f"Evaluated {len(persisted_frameworks)} framework(s) "
# #                 f"across {len(columns_by_table)} table(s)"
# #             )
# #             self.repository.update_stage(
# #                 run_id,
# #                 stage_name,
# #                 "COMPLETED",
# #                 message,
# #                 len(persisted_frameworks),
# #                 len(selected_frameworks),
# #             )
# #             self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

# #             return {
# #                 **state,
# #                 "compliance_results": persisted_frameworks,
# #             }

# #         except Exception as error:
# #             safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
# #             self.repository.update_stage(
# #                 run_id,
# #                 stage_name,
# #                 "FAILED",
# #                 "Compliance evaluation failed",
# #                 error_code="COMPLIANCE_EVALUATION_FAILED",
# #                 error_message=safe_error,
# #             )
# #             self.repository.update_run_status(
# #                 run_id,
# #                 "FAILED",
# #                 stage_name,
# #                 78,
# #                 "COMPLIANCE_EVALUATION_FAILED",
# #                 safe_error,
# #             )
# #             raise

# #     def _report(self, state: DiscoveryState) -> DiscoveryState:
# #         run_id = state["discovery_run_id"]
# #         self.repository.update_run_status(
# #             run_id=run_id,
# #             status="RUNNING",
# #             current_stage="REPORT_FINALIZATION",
# #             progress_percentage=95,
# #         )
# #         self.repository.update_stage(
# #             run_id=run_id,
# #             stage_name="REPORT_FINALIZATION",
# #             stage_status="RUNNING",
# #             message="Building discovery report",
# #         )

# #         report = self.report_agent.build(state)

# #         self.repository.update_stage(
# #             run_id=run_id,
# #             stage_name="REPORT_FINALIZATION",
# #             stage_status="COMPLETED",
# #             message="Discovery report completed",
# #             processed_items=1,
# #             total_items=1,
# #         )
# #         self.repository.update_run_status(
# #             run_id=run_id,
# #             status="SUCCEEDED",
# #             current_stage="REPORT_FINALIZATION",
# #             progress_percentage=100,
# #         )
# #         return {**state, "report": report, "status": "SUCCEEDED"}

# #     def _build_graph(self):
# #         graph = StateGraph(DiscoveryState)
# #         graph.add_node("metadata_and_profiling", self._metadata)
# #         graph.add_node("classification", self._classify)
# #         graph.add_node("dependency_mapping", self._dependencies)
# #         graph.add_node("compliance", self._compliance)
# #         graph.add_node("report", self._report)

# #         graph.add_edge(START, "metadata_and_profiling")
# #         graph.add_edge("metadata_and_profiling", "classification")
# #         graph.add_edge("classification", "dependency_mapping")
# #         graph.add_edge("dependency_mapping", "compliance")
# #         graph.add_edge("compliance", "report")
# #         graph.add_edge("report", END)
# #         return graph.compile()

# #     def invoke(
# #         self,
# #         discovery_run_id: str,
# #         connection_id: int,
# #         scopes: list[str],
# #         source_connection: Any,
# #         selected_objects: list[dict[str, str]] | None = None,
# #         selected_frameworks: list[str] | None = None,
# #     ) -> DiscoveryState:
# #         effective_scopes = set(scopes)
# #         framework_codes = list(selected_frameworks or [])

# #         # Auto-enable Stage 3 & Stage 5 when frameworks are selected
# #         if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
# #             effective_scopes.add("COLUMN_CLASSIFICATION")
# #             effective_scopes.add("REGULATORY_COMPLIANCE")

# #         initial_state: DiscoveryState = {
# #             "discovery_run_id": discovery_run_id,
# #             "connection_id": connection_id,
# #             "requested_scopes": scopes,
# #             "effective_scopes": sorted(effective_scopes),
# #             "selected_objects": selected_objects or [],
# #             "selected_frameworks": framework_codes,
# #             "source_connection": source_connection,
# #             "errors": [],
# #             "status": "PENDING",
# #         }
# #         return self.graph.invoke(initial_state)











# from __future__ import annotations

# import asyncio
# import hashlib
# import json
# import logging
# from types import SimpleNamespace
# from typing import Any

# from langgraph.graph import END, START, StateGraph

# from src.models.enums import DisplayClassification
# from src.models.schemas import ClassificationResult
# from src.orchestration.state import DiscoveryState
# from src.repositories.compliance_repository import ComplianceRepository
# from src.repositories.discovery_repository import DiscoveryRepository
# from src.services.compliance_service import ComplianceService
# from src.tools.classification_policy import (
#     build_classification_summary,
#     reconcile_linked_identifiers,
# )

# logger = logging.getLogger(__name__)


# def compute_table_fingerprint(
#     columns: list[dict[str, Any]],
#     classifier_version: str = "classification-agent-v1",
# ) -> str:
#     """Compute a deterministic SHA-256 fingerprint for a table's schema & profile state."""
#     canonical_cols: list[dict[str, Any]] = []
#     for col in sorted(
#         columns,
#         key=lambda c: str(c.get("column_name") or "").strip().lower(),
#     ):
#         raw_samples = col.get("masked_samples") or []
#         if isinstance(raw_samples, str):
#             try:
#                 raw_samples = json.loads(raw_samples)
#             except ValueError:
#                 raw_samples = [raw_samples]

#         prof_meta = col.get("profile_metadata") or {}
#         if isinstance(prof_meta, str):
#             try:
#                 prof_meta = json.loads(prof_meta)
#             except ValueError:
#                 prof_meta = {}

#         raw_hits = col.get("pattern_hits") or prof_meta.get("pattern_hits") or {}
#         normalized_hits = {
#             str(k).strip().upper(): round(float(v), 2)
#             for k, v in sorted(raw_hits.items())
#             if v is not None
#         }

#         canonical_cols.append({
#             "column_name": str(col.get("column_name") or "").strip().lower(),
#             "data_type": str(col.get("data_type") or "").strip().upper(),
#             "is_primary_key": bool(col.get("is_primary_key", False)),
#             "is_foreign_key": bool(col.get("is_foreign_key", False)),
#             "masked_samples": [str(s) for s in raw_samples[:3]],
#             "pattern_hits": normalized_hits,
#         })

#     payload = {
#         "classifier_version": str(classifier_version or "classification-agent-v1"),
#         "columns": canonical_cols,
#     }
#     serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
#     return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


# class DiscoverySupervisor:
#     def __init__(
#         self,
#         metadata_agent,
#         classification_agent,
#         dependency_agent,
#         compliance_service: ComplianceService,
#         compliance_repository: ComplianceRepository,
#         report_agent,
#         repository: DiscoveryRepository,
#     ):
#         self.metadata_agent = metadata_agent
#         self.classification_agent = classification_agent
#         self.dependency_agent = dependency_agent
#         self.compliance_service = compliance_service
#         self.compliance_repository = compliance_repository
#         self.report_agent = report_agent
#         self.repository = repository
#         self.graph = self._build_graph()

#     def _metadata(self, state: DiscoveryState) -> DiscoveryState:
#         output = self.metadata_agent.run(
#             run_id=state["discovery_run_id"],
#             connection_id=state["connection_id"],
#             source_connection=state["source_connection"],
#             selected_objects=state.get("selected_objects", []),
#         )
#         return {**state, **output, "status": "RUNNING"}

#     def _classify(self, state: DiscoveryState) -> DiscoveryState:
#         run_id = state["discovery_run_id"]
#         if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
#             return state

#         self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
#         self.repository.update_stage(
#             run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns"
#         )
#         profiles = state.get("column_profiles", [])

#         try:
#             # 1. Group columns by table
#             tables_map: dict[tuple[str, str, int], list[dict]] = {}
#             for p in profiles:
#                 key = (p["schema_name"], p["table_name"], p["object_id"])
#                 tables_map.setdefault(key, []).append(p)

#             agent_settings = getattr(self.classification_agent, "settings", None)
#             cache_enabled = getattr(agent_settings, "classification_cache_enabled", True)
#             classifier_version = getattr(
#                 agent_settings, "classification_agent_version", "classification-agent-v1"
#             )

#             cached_by_table: dict[tuple[str, str], list[dict[str, Any]]] = {}
#             if cache_enabled and tables_map:
#                 cached_by_table = self.repository.get_cached_classifications_for_connection(
#                     connection_id=state["connection_id"],
#                     exclude_run_id=run_id,
#                 )

#             cached_results: list[ClassificationResult] = []
#             uncached_tables_map: dict[tuple[str, str, int], list[dict]] = {}
#             cached_table_count = 0

#             # 2. Partition tables into unchanged cache hits vs. modified/new tables
#             for (schema_name, table_name, object_id), cols in tables_map.items():
#                 norm_table_key = (schema_name.strip().lower(), table_name.strip().lower())
#                 historical_cols = cached_by_table.get(norm_table_key)

#                 if historical_cols and len(historical_cols) == len(cols):
#                     current_fp = compute_table_fingerprint(cols, classifier_version)
#                     historical_fp = compute_table_fingerprint(
#                         historical_cols, classifier_version
#                     )

#                     if current_fp == historical_fp:
#                         hist_by_col = {
#                             str(item["column_name"] or "").strip().lower(): item
#                             for item in historical_cols
#                         }
#                         if all(
#                             col["column_name"].strip().lower() in hist_by_col
#                             for col in cols
#                         ):
#                             for col in cols:
#                                 h = hist_by_col[col["column_name"].strip().lower()]
#                                 raw_disp = str(h["display_classification"]).strip().upper()
#                                 disp_enum = DisplayClassification(raw_disp)
#                                 cached_results.append(
#                                     ClassificationResult(
#                                         object_id=object_id,
#                                         schema_name=schema_name,
#                                         table_name=table_name,
#                                         column_name=col["column_name"],
#                                         display_classification=disp_enum,
#                                         sensitive_data_type=h.get("sensitive_data_type"),
#                                         is_sensitive=bool(
#                                             h.get(
#                                                 "is_sensitive",
#                                                 disp_enum != DisplayClassification.PUBLIC,
#                                             )
#                                         ),
#                                         confidence=float(h.get("confidence") or 0.9),
#                                         needs_human_review=bool(
#                                             h.get("needs_human_review", False)
#                                         ),
#                                     )
#                                 )
#                             cached_table_count += 1
#                             continue

#                 uncached_tables_map[(schema_name, table_name, object_id)] = cols

#             # 3. Invoke table-batched LLM classification concurrently only for uncached tables
#             fresh_results = (
#                 asyncio.run(
#                     self.classification_agent.classify_tables_async(uncached_tables_map)
#                 )
#                 if uncached_tables_map
#                 else []
#             )
#             results = cached_results + fresh_results

#             # 4. Resume deterministic FK reconciliation & persistence
#             results = reconcile_linked_identifiers(results, state.get("objects", []))
#             summary = build_classification_summary(state.get("objects", []), profiles, results)
#             ids = {
#                 (p["schema_name"], p["table_name"], p["column_name"]): p["column_id"]
#                 for p in profiles
#             }
#             saved = self.repository.save_classifications(run_id, results, ids)

#             message = (
#                 f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
#                 f"discovered columns across {len(tables_map)} table(s) "
#                 f"({cached_table_count} cached, {len(uncached_tables_map)} analyzed via LLM); "
#                 f"{summary['excluded_columns']} excluded because they had no eligible table profile."
#             )
#             self.repository.update_stage(
#                 run_id,
#                 "COLUMN_CLASSIFICATION",
#                 "COMPLETED",
#                 message,
#                 len(results),
#                 summary["eligible_columns"],
#             )
#             self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
#             return {
#                 **state,
#                 "classifications": results,
#                 "classification_records": saved,
#                 "classification_summary": summary,
#             }
#         except Exception as error:
#             logger.exception("Column classification failed")
#             safe = f"Column classification failed: {error.__class__.__name__}"
#             self.repository.update_stage(
#                 run_id,
#                 "COLUMN_CLASSIFICATION",
#                 "FAILED",
#                 "Column classification failed",
#                 error_code="CLASSIFICATION_FAILED",
#                 error_message=safe,
#             )
#             self.repository.update_run_status(
#                 run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
#             )
#             raise

#     def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
#         run_id = state["discovery_run_id"]
#         if "DEPENDENCY_MAP" not in state["effective_scopes"]:
#             return state

#         self.repository.update_run_status(
#             run_id=run_id,
#             status="RUNNING",
#             current_stage="DEPENDENCY_MAPPING",
#             progress_percentage=65,
#         )
#         self.repository.update_stage(
#             run_id=run_id,
#             stage_name="DEPENDENCY_MAPPING",
#             stage_status="RUNNING",
#             message="Mapping database dependencies",
#         )

#         try:
#             dependencies = self.dependency_agent.run(state.get("objects", []))
#             saved_dependencies = self.repository.save_dependencies(
#                 run_id=run_id,
#                 edges=dependencies,
#                 objects=state.get("objects", []),
#             )
#             self.repository.update_stage(
#                 run_id=run_id,
#                 stage_name="DEPENDENCY_MAPPING",
#                 stage_status="COMPLETED",
#                 message=f"Mapped {len(dependencies)} dependencies",
#                 processed_items=len(dependencies),
#                 total_items=len(dependencies),
#             )
#             self.repository.update_run_status(
#                 run_id=run_id,
#                 status="RUNNING",
#                 current_stage="DEPENDENCY_MAPPING",
#                 progress_percentage=75,
#             )
#             return {
#                 **state,
#                 "dependencies": dependencies,
#                 "dependency_records": saved_dependencies,
#             }
#         except Exception as error:
#             safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
#             self.repository.update_stage(
#                 run_id=run_id,
#                 stage_name="DEPENDENCY_MAPPING",
#                 stage_status="FAILED",
#                 message="Dependency mapping failed",
#                 error_code="DEPENDENCY_MAPPING_FAILED",
#                 error_message=safe_error,
#             )
#             self.repository.update_run_status(
#                 run_id=run_id,
#                 status="FAILED",
#                 current_stage="DEPENDENCY_MAPPING",
#                 progress_percentage=65,
#                 error_code="DEPENDENCY_MAPPING_FAILED",
#                 error_message=safe_error,
#             )
#             raise

#     def _compliance(self, state: DiscoveryState) -> DiscoveryState:
#         run_id = state["discovery_run_id"]
#         selected_frameworks = list(state.get("selected_frameworks", []))

#         if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
#             return state

#         stage_name = "REGULATORY_COMPLIANCE"
#         self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
#         self.repository.update_stage(
#             run_id,
#             stage_name,
#             "RUNNING",
#             f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
#         )

#         try:
#             from src.services.compliance_service import calculate_metrics

#             classification_records = state.get("classification_records", [])
#             dependencies = state.get("dependencies", [])

#             profiles_by_col: dict[tuple[str, str, str], dict[str, Any]] = {}
#             profiles_by_tbl_col: dict[tuple[str, str], dict[str, Any]] = {}
#             for p in state.get("column_profiles", []):
#                 p_sch = str(p.get("schema_name") or "").lower()
#                 p_tbl = str(p.get("table_name") or "").lower()
#                 p_col = str(p.get("column_name") or "").lower()
#                 profiles_by_col[(p_sch, p_tbl, p_col)] = p
#                 profiles_by_tbl_col[(p_tbl, p_col)] = p

#             objects_by_table: dict[tuple[str, str], dict[str, Any]] = {}
#             objects_by_tbl_only: dict[str, dict[str, Any]] = {}
#             for obj in state.get("objects", []):
#                 o_sch = str(obj.get("schema_name") or "").lower()
#                 o_tbl = str(obj.get("object_name") or "").lower()
#                 objects_by_table[(o_sch, o_tbl)] = obj
#                 objects_by_tbl_only[o_tbl] = obj

#             # Enrich classification records with structural profiling, role flags & catalog posture
#             columns_by_table: dict[str, list[dict[str, Any]]] = {}
#             for col in classification_records:
#                 sch = str(col.get("schema_name") or "").lower()
#                 tbl = str(col.get("table_name") or "").lower()
#                 cname = str(col.get("column_name") or "").lower()

#                 prof = (
#                     profiles_by_col.get((sch, tbl, cname))
#                     or profiles_by_tbl_col.get((tbl, cname))
#                     or {}
#                 )
#                 obj = (
#                     objects_by_table.get((sch, tbl))
#                     or objects_by_tbl_only.get(tbl)
#                     or {}
#                 )
#                 posture = obj.get("posture_signals") or {}
#                 grantees = posture.get("select_grantees", [])
#                 object_type = str(obj.get("object_type") or "TABLE").upper()

#                 data_type = str(col.get("data_type") or prof.get("data_type") or "").upper()
#                 distinct_count = prof.get("distinct_count") or 0
#                 row_count = prof.get("table_row_count") or 0
#                 distinct_ratio = (distinct_count / row_count) if row_count else 0.0
#                 avg_length = prof.get("avg_length")
#                 is_text_type = data_type in ("TEXT", "CHARACTER VARYING", "VARCHAR")

#                 if avg_length is not None:
#                     is_free_text = (
#                         is_text_type and float(avg_length) > 40 and distinct_ratio > 0.5
#                     )
#                 else:
#                     is_free_text = is_text_type and distinct_ratio > 0.5

#                 enriched_col = {
#                     **col,
#                     "structural_profile": {
#                         "object_type": object_type,
#                         "data_type": data_type,
#                         "is_primary_key": bool(
#                             col.get("is_primary_key") or prof.get("is_primary_key")
#                         ),
#                         "is_foreign_key": bool(
#                             col.get("is_foreign_key") or prof.get("is_foreign_key")
#                         ),
#                         "distinct_count": distinct_count,
#                         "is_free_text": is_free_text,
#                     },
#                     "posture_signals": {
#                         "is_read_replica": posture.get("is_read_replica", False),
#                         "readable_by_public": "PUBLIC" in grantees,
#                         "select_grantees": grantees,
#                         "rls_enabled": posture.get("rls_enabled", False),
#                         "is_masked": cname in posture.get("masked_columns", []),
#                     },
#                 }

#                 table = col.get("table_name", "default_table")
#                 columns_by_table.setdefault(table, []).append(enriched_col)

#             # Dictionary to collect findings across all tables per framework
#             findings_by_framework: dict[str, list[Any]] = {
#                 fw.upper().strip(): [] for fw in selected_frameworks
#             }

#             # 1. Evaluate each table and accumulate findings
#             for table_name, cols in columns_by_table.items():
#                 audit_results = asyncio.run(
#                     self.compliance_service.evaluate_run_compliance(
#                         discovery_run_id=str(run_id),
#                         table_name=table_name,
#                         classified_columns=cols,
#                         selected_frameworks=selected_frameworks,
#                         dependency_edges=dependencies,
#                     )
#                 )

#                 for res in audit_results:
#                     fw_code = res.framework_code.upper().strip()
#                     for f in res.findings:
#                         # Convert to dict and wrap in SimpleNamespace to safely attach table_name
#                         f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
#                         f_data["table_name"] = table_name
#                         wrapped_finding = SimpleNamespace(**f_data)
#                         findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

#             # 2. Persist one consolidated assessment per framework
#             persisted_frameworks = []
#             for fw_code, all_findings in findings_by_framework.items():
#                 metrics = calculate_metrics(all_findings)
#                 self.compliance_repository.save_framework_assessment(
#                     discovery_run_id=str(run_id),
#                     framework_code=fw_code,
#                     metrics=metrics,
#                     findings=all_findings,
#                 )
#                 persisted_frameworks.append({
#                     "framework_code": fw_code,
#                     "score": metrics.score,
#                     "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
#                     "assessment_status": str(
#                         getattr(metrics.assessment_status, "value", metrics.assessment_status)
#                     ),
#                     "good_count": metrics.good_count,
#                     "in_scope_count": metrics.total_in_scope,
#                     "critical_count": metrics.critical_count,
#                     "serious_count": metrics.serious_count,
#                     "needs_review_count": metrics.needs_review_count,
#                     "findings_count": len(all_findings),
#                     "findings": [vars(f) for f in all_findings],
#                 })

#             message = (
#                 f"Evaluated {len(persisted_frameworks)} framework(s) "
#                 f"across {len(columns_by_table)} table(s)"
#             )
#             self.repository.update_stage(
#                 run_id,
#                 stage_name,
#                 "COMPLETED",
#                 message,
#                 len(persisted_frameworks),
#                 len(selected_frameworks),
#             )
#             self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

#             return {
#                 **state,
#                 "compliance_results": persisted_frameworks,
#             }

#         except Exception as error:
#             safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
#             self.repository.update_stage(
#                 run_id,
#                 stage_name,
#                 "FAILED",
#                 "Compliance evaluation failed",
#                 error_code="COMPLIANCE_EVALUATION_FAILED",
#                 error_message=safe_error,
#             )
#             self.repository.update_run_status(
#                 run_id,
#                 "FAILED",
#                 stage_name,
#                 78,
#                 "COMPLIANCE_EVALUATION_FAILED",
#                 safe_error,
#             )
#             raise

#     def _report(self, state: DiscoveryState) -> DiscoveryState:
#         run_id = state["discovery_run_id"]
#         self.repository.update_run_status(
#             run_id=run_id,
#             status="RUNNING",
#             current_stage="REPORT_FINALIZATION",
#             progress_percentage=95,
#         )
#         self.repository.update_stage(
#             run_id=run_id,
#             stage_name="REPORT_FINALIZATION",
#             stage_status="RUNNING",
#             message="Building discovery report",
#         )

#         report = self.report_agent.build(state)

#         self.repository.update_stage(
#             run_id=run_id,
#             stage_name="REPORT_FINALIZATION",
#             stage_status="COMPLETED",
#             message="Discovery report completed",
#             processed_items=1,
#             total_items=1,
#         )
#         self.repository.update_run_status(
#             run_id=run_id,
#             status="SUCCEEDED",
#             current_stage="REPORT_FINALIZATION",
#             progress_percentage=100,
#         )
#         return {**state, "report": report, "status": "SUCCEEDED"}

#     def _build_graph(self):
#         graph = StateGraph(DiscoveryState)
#         graph.add_node("metadata_and_profiling", self._metadata)
#         graph.add_node("classification", self._classify)
#         graph.add_node("dependency_mapping", self._dependencies)
#         graph.add_node("compliance", self._compliance)
#         graph.add_node("report", self._report)

#         graph.add_edge(START, "metadata_and_profiling")
#         graph.add_edge("metadata_and_profiling", "classification")
#         graph.add_edge("classification", "dependency_mapping")
#         graph.add_edge("dependency_mapping", "compliance")
#         graph.add_edge("compliance", "report")
#         graph.add_edge("report", END)
#         return graph.compile()

#     def invoke(
#         self,
#         discovery_run_id: str,
#         connection_id: int,
#         scopes: list[str],
#         source_connection: Any,
#         selected_objects: list[dict[str, str]] | None = None,
#         selected_frameworks: list[str] | None = None,
#     ) -> DiscoveryState:
#         effective_scopes = set(scopes)
#         framework_codes = list(selected_frameworks or [])

#         # Auto-enable Stage 3 & Stage 5 when frameworks are selected
#         if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
#             effective_scopes.add("COLUMN_CLASSIFICATION")
#             effective_scopes.add("REGULATORY_COMPLIANCE")

#         initial_state: DiscoveryState = {
#             "discovery_run_id": discovery_run_id,
#             "connection_id": connection_id,
#             "requested_scopes": scopes,
#             "effective_scopes": sorted(effective_scopes),
#             "selected_objects": selected_objects or [],
#             "selected_frameworks": framework_codes,
#             "source_connection": source_connection,
#             "errors": [],
#             "status": "PENDING",
#         }
#         return self.graph.invoke(initial_state)
    












from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from types import SimpleNamespace
from typing import Any

from langgraph.graph import END, START, StateGraph
from src.agents.ai_usage import AIUsageTracker, track_stage
from src.orchestration.stage_retry import describe_error, is_temporary_error, retry_settings

from src.models.enums import DisplayClassification
from src.models.schemas import ClassificationResult
from src.orchestration.state import DiscoveryState
from src.repositories.compliance_repository import ComplianceRepository
from src.repositories.discovery_repository import DiscoveryRepository
from src.services.compliance_service import ComplianceService
from src.utils.agent_logger import get_agent_logger
from src.tools.classification_policy import (
    build_classification_summary,
    reconcile_linked_identifiers,
)
from src.tools.classification_reviews import apply_reviews, current_data_types

logger = logging.getLogger(__name__)
usage_logger = get_agent_logger("ai_usage")
retry_logger = get_agent_logger("stage_retry")
review_logger = get_agent_logger("classification_reviews")

# Progress shown while a stage waits for its next attempt (each stage's starting value).
_STAGE_PROGRESS = {
    "COLUMN_CLASSIFICATION": 40,
    "DEPENDENCY_MAPPING": 65,
    "REGULATORY_COMPLIANCE": 78,
}


def wants_classification(state: DiscoveryState) -> bool:
    return "COLUMN_CLASSIFICATION" in state.get("effective_scopes", [])


def wants_dependencies(state: DiscoveryState) -> bool:
    return "DEPENDENCY_MAP" in state.get("effective_scopes", [])


def wants_compliance(state: DiscoveryState) -> bool:
    return "REGULATORY_COMPLIANCE" in state.get("effective_scopes", []) or bool(
        state.get("selected_frameworks")
    )


# Optional steps in run order: (graph node, stage name, "does this run need it?").
OPTIONAL_STEPS = (
    ("classification", "COLUMN_CLASSIFICATION", wants_classification),
    ("dependency_mapping", "DEPENDENCY_MAPPING", wants_dependencies),
    ("compliance", "REGULATORY_COMPLIANCE", wants_compliance),
)


def _synthesize_table_ddl(obj: dict[str, Any]) -> str:
    """Build a compact CREATE TABLE DDL from discovered columns, PKs, and FKs when native DDL is unavailable."""
    existing_ddl = (obj.get("object_ddl") or "").strip()
    if existing_ddl:
        return existing_ddl[:4000]

    schema_name = obj.get("schema_name") or "public"
    table_name = obj.get("object_name") or "unknown_table"
    columns = obj.get("columns") or []
    pk_cols = obj.get("primary_key_columns") or [
        c["column_name"] for c in columns if c.get("is_primary_key")
    ]
    fks = obj.get("foreign_keys") or []

    lines: list[str] = []
    for col in columns:
        col_name = col.get("column_name")
        data_type = col.get("data_type") or "TEXT"
        null_sql = "NULL" if col.get("nullable", True) else "NOT NULL"
        lines.append(f'    "{col_name}" {data_type} {null_sql}')

    if pk_cols:
        pk_list = ", ".join(f'"{c}"' for c in pk_cols)
        lines.append(f"    PRIMARY KEY ({pk_list})")

    for fk in fks:
        src_col = fk.get("source_column")
        tgt_sch = fk.get("target_schema") or schema_name
        tgt_tbl = fk.get("target_table")
        tgt_col = fk.get("target_column")
        if src_col and tgt_tbl and tgt_col:
            lines.append(
                f'    FOREIGN KEY ("{src_col}") REFERENCES "{tgt_sch}"."{tgt_tbl}" ("{tgt_col}")'
            )

    body = ",\n".join(lines)
    ddl = f'CREATE TABLE "{schema_name}"."{table_name}" (\n{body}\n);'
    return ddl[:4000]


def _build_table_contexts(
    objects: list[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Build per-table DDL and bidirectional foreign-key dependency context from discovered objects."""
    contexts: dict[tuple[str, str], dict[str, Any]] = {}

    for obj in objects:
        if str(obj.get("object_type") or "").upper() != "TABLE":
            continue
        sch = str(obj.get("schema_name") or "").strip().lower()
        tbl = str(obj.get("object_name") or "").strip().lower()
        contexts[(sch, tbl)] = {
            "table_ddl": _synthesize_table_ddl(obj),
            "table_dependencies": {
                "outgoing_foreign_keys": [],
                "incoming_foreign_keys": [],
            },
        }

    for obj in objects:
        for fk in obj.get("foreign_keys", []):
            src_sch = str(fk.get("source_schema") or obj.get("schema_name") or "").strip().lower()
            src_tbl = str(fk.get("source_table") or obj.get("object_name") or "").strip().lower()
            src_col = fk.get("source_column")

            tgt_sch = str(fk.get("target_schema") or "").strip().lower()
            tgt_tbl = str(fk.get("target_table") or "").strip().lower()
            tgt_col = fk.get("target_column")

            edge_label = f"{src_sch}.{src_tbl}.{src_col} -> {tgt_sch}.{tgt_tbl}.{tgt_col}"

            if (src_sch, src_tbl) in contexts:
                out_list = contexts[(src_sch, src_tbl)]["table_dependencies"]["outgoing_foreign_keys"]
                if edge_label not in out_list:
                    out_list.append(edge_label)

            if (tgt_sch, tgt_tbl) in contexts:
                in_list = contexts[(tgt_sch, tgt_tbl)]["table_dependencies"]["incoming_foreign_keys"]
                if edge_label not in in_list:
                    in_list.append(edge_label)

    return contexts


def compute_table_fingerprint(
    columns: list[dict[str, Any]],
    classifier_version: str = "classification-agent-v1",
    table_dependencies: dict[str, list[str]] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for a table's schema, FK links & profile state."""
    canonical_cols: list[dict[str, Any]] = []
    for col in sorted(
        columns,
        key=lambda c: str(c.get("column_name") or "").strip().lower(),
    ):
        raw_samples = col.get("masked_samples") or []
        if isinstance(raw_samples, str):
            try:
                raw_samples = json.loads(raw_samples)
            except ValueError:
                raw_samples = [raw_samples]

        prof_meta = col.get("profile_metadata") or {}
        if isinstance(prof_meta, str):
            try:
                prof_meta = json.loads(prof_meta)
            except ValueError:
                prof_meta = {}

        raw_hits = col.get("pattern_hits") or prof_meta.get("pattern_hits") or {}
        normalized_hits = {
            str(k).strip().upper(): round(float(v), 2)
            for k, v in sorted(raw_hits.items())
            if v is not None
        }

        canonical_cols.append({
            "column_name": str(col.get("column_name") or "").strip().lower(),
            "data_type": str(col.get("data_type") or "").strip().upper(),
            "is_primary_key": bool(col.get("is_primary_key", False)),
            "is_foreign_key": bool(col.get("is_foreign_key", False)),
            "masked_samples": [str(s) for s in raw_samples[:3]],
            "pattern_hits": normalized_hits,
        })

    deps = table_dependencies or {}
    payload = {
        "classifier_version": str(classifier_version or "classification-agent-v1"),
        "outgoing_foreign_keys": sorted(deps.get("outgoing_foreign_keys", [])),
        "columns": canonical_cols,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class DiscoverySupervisor:
    def __init__(
        self,
        metadata_agent,
        classification_agent,
        dependency_agent,
        compliance_service: ComplianceService,
        compliance_repository: ComplianceRepository,
        report_agent,
        repository: DiscoveryRepository,
    ):
        self.metadata_agent = metadata_agent
        self.classification_agent = classification_agent
        self.dependency_agent = dependency_agent
        self.compliance_service = compliance_service
        self.compliance_repository = compliance_repository
        self.report_agent = report_agent
        self.repository = repository
        self.graph = self._build_graph()

    def _metadata(self, state: DiscoveryState) -> DiscoveryState:
        output = self.metadata_agent.run(
            run_id=state["discovery_run_id"],
            connection_id=state["connection_id"],
            source_connection=state["source_connection"],
            selected_objects=state.get("selected_objects", []),
        )
        return {**state, **output, "status": "RUNNING"}

    def _classify(self, state: DiscoveryState) -> DiscoveryState:
        run_id = state["discovery_run_id"]
        if "COLUMN_CLASSIFICATION" not in state["effective_scopes"]:
            return state

        self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 40)
        self.repository.update_stage(
            run_id, "COLUMN_CLASSIFICATION", "RUNNING", "Classifying discovered columns"
        )
        profiles = state.get("column_profiles", [])
        objects = state.get("objects", [])

        try:
            # 1. Group columns by table and build DDL + bidirectional FK contexts
            tables_map: dict[tuple[str, str, int], list[dict]] = {}
            for p in profiles:
                key = (p["schema_name"], p["table_name"], p["object_id"])
                tables_map.setdefault(key, []).append(p)

            table_contexts = _build_table_contexts(objects)

            agent_settings = getattr(self.classification_agent, "settings", None)
            cache_enabled = getattr(agent_settings, "classification_cache_enabled", True)
            classifier_version = getattr(
                agent_settings, "classification_agent_version", "classification-agent-v1"
            )

            cached_by_table: dict[tuple[str, str], list[dict[str, Any]]] = {}
            if cache_enabled and tables_map:
                cached_by_table = self.repository.get_cached_classifications_for_connection(
                    connection_id=state["connection_id"],
                    exclude_run_id=run_id,
                )

            cached_results: list[ClassificationResult] = []
            uncached_tables_map: dict[tuple[str, str, int], list[dict]] = {}
            cached_table_count = 0

            # 2. Partition tables into unchanged cache hits vs. modified/new tables
            for (schema_name, table_name, object_id), cols in tables_map.items():
                norm_table_key = (schema_name.strip().lower(), table_name.strip().lower())
                historical_cols = cached_by_table.get(norm_table_key)
                table_deps = table_contexts.get(norm_table_key, {}).get("table_dependencies")

                if historical_cols and len(historical_cols) == len(cols):
                    current_fp = compute_table_fingerprint(
                        cols, classifier_version, table_dependencies=table_deps
                    )
                    historical_fp = compute_table_fingerprint(
                        historical_cols, classifier_version, table_dependencies=table_deps
                    )

                    if current_fp == historical_fp:
                        hist_by_col = {
                            str(item["column_name"] or "").strip().lower(): item
                            for item in historical_cols
                        }
                        if all(
                            col["column_name"].strip().lower() in hist_by_col
                            for col in cols
                        ):
                            for col in cols:
                                h = hist_by_col[col["column_name"].strip().lower()]
                                raw_disp = str(h["display_classification"]).strip().upper()
                                disp_enum = DisplayClassification(raw_disp)
                                cached_results.append(
                                    ClassificationResult(
                                        object_id=object_id,
                                        schema_name=schema_name,
                                        table_name=table_name,
                                        column_name=col["column_name"],
                                        display_classification=disp_enum,
                                        sensitive_data_type=h.get("sensitive_data_type"),
                                        is_sensitive=bool(
                                            h.get(
                                                "is_sensitive",
                                                disp_enum != DisplayClassification.PUBLIC,
                                            )
                                        ),
                                        confidence=float(h.get("confidence") or 0.9),
                                        needs_human_review=bool(
                                            h.get("needs_human_review", False)
                                        ),
                                        reason=h.get("reason"),
                                    )
                                )
                            cached_table_count += 1
                            continue

                uncached_tables_map[(schema_name, table_name, object_id)] = cols

            # 3. Invoke full-table LLM classification concurrently only for uncached tables
            fresh_results = (
                asyncio.run(
                    self.classification_agent.classify_tables_async(
                        uncached_tables_map,
                        table_contexts=table_contexts,
                    )
                )
                if uncached_tables_map
                else []
            )
            results = cached_results + fresh_results

            # 4. Resume deterministic FK reconciliation & persistence
            results = reconcile_linked_identifiers(results, objects)
            # 5. Human decisions remembered from earlier reviews win over the AI (Phase 5)
            results, reviewed_count, changed_count = apply_reviews(
                results,
                self._remembered_reviews(state["connection_id"]),
                current_data_types(profiles),
            )
            summary = build_classification_summary(objects, profiles, results)
            ids = {
                (p["schema_name"], p["table_name"], p["column_name"]): p["column_id"]
                for p in profiles
            }
            saved = self.repository.save_classifications(run_id, results, ids)

            message = (
                f"Classified {summary['classified_columns']} of {summary['discovered_columns']} "
                f"discovered columns across {len(tables_map)} table(s) "
                f"({cached_table_count} cached, {len(uncached_tables_map)} analyzed via LLM); "
                f"{summary['excluded_columns']} excluded because they had no eligible table profile."
            )
            if reviewed_count or changed_count:
                message += (
                    f" {reviewed_count} column(s) use a person's earlier review"
                    + (f"; {changed_count} changed since review and need review again." if changed_count else ".")
                )
            self.repository.update_stage(
                run_id,
                "COLUMN_CLASSIFICATION",
                "COMPLETED",
                message,
                len(results),
                summary["eligible_columns"],
            )
            self.repository.update_run_status(run_id, "RUNNING", "COLUMN_CLASSIFICATION", 60)
            return {
                **state,
                "classifications": results,
                "classification_records": saved,
                "classification_summary": summary,
            }
        except Exception as error:
            logger.exception("Column classification failed")
            safe = f"Column classification failed: {error.__class__.__name__}"
            self.repository.update_stage(
                run_id,
                "COLUMN_CLASSIFICATION",
                "FAILED",
                "Column classification failed",
                error_code="CLASSIFICATION_FAILED",
                error_message=safe,
            )
            self.repository.update_run_status(
                run_id, "FAILED", "COLUMN_CLASSIFICATION", 40, "CLASSIFICATION_FAILED", safe
            )
            raise

    def _remembered_reviews(self, connection_id: Any) -> dict:
        """Earlier human decisions for this connection. Never fails the scan."""
        try:
            return self.repository.get_classification_reviews_for_connection(connection_id)
        except Exception as error:
            review_logger.warn(
                f"Could not load classification reviews for connection {connection_id} "
                f"(is sql/019_add_classification_reviews.sql applied?): {type(error).__name__}"
            )
            return {}

    def _dependencies(self, state: DiscoveryState) -> DiscoveryState:
        run_id = state["discovery_run_id"]
        if "DEPENDENCY_MAP" not in state["effective_scopes"]:
            return state

        self.repository.update_run_status(
            run_id=run_id,
            status="RUNNING",
            current_stage="DEPENDENCY_MAPPING",
            progress_percentage=65,
        )
        self.repository.update_stage(
            run_id=run_id,
            stage_name="DEPENDENCY_MAPPING",
            stage_status="RUNNING",
            message="Mapping database dependencies",
        )

        try:
            dependencies = self.dependency_agent.run(state.get("objects", []))
            saved_dependencies = self.repository.save_dependencies(
                run_id=run_id,
                edges=dependencies,
                objects=state.get("objects", []),
            )
            self.repository.update_stage(
                run_id=run_id,
                stage_name="DEPENDENCY_MAPPING",
                stage_status="COMPLETED",
                message=f"Mapped {len(dependencies)} dependencies",
                processed_items=len(dependencies),
                total_items=len(dependencies),
            )
            self.repository.update_run_status(
                run_id=run_id,
                status="RUNNING",
                current_stage="DEPENDENCY_MAPPING",
                progress_percentage=75,
            )
            return {
                **state,
                "dependencies": dependencies,
                "dependency_records": saved_dependencies,
            }
        except Exception as error:
            safe_error = f"Dependency mapping failed: {error.__class__.__name__}"
            self.repository.update_stage(
                run_id=run_id,
                stage_name="DEPENDENCY_MAPPING",
                stage_status="FAILED",
                message="Dependency mapping failed",
                error_code="DEPENDENCY_MAPPING_FAILED",
                error_message=safe_error,
            )
            self.repository.update_run_status(
                run_id=run_id,
                status="FAILED",
                current_stage="DEPENDENCY_MAPPING",
                progress_percentage=65,
                error_code="DEPENDENCY_MAPPING_FAILED",
                error_message=safe_error,
            )
            raise

    def _compliance(self, state: DiscoveryState) -> DiscoveryState:
        run_id = state["discovery_run_id"]
        selected_frameworks = list(state.get("selected_frameworks", []))

        if "REGULATORY_COMPLIANCE" not in state["effective_scopes"] and not selected_frameworks:
            return state

        stage_name = "REGULATORY_COMPLIANCE"
        self.repository.update_run_status(run_id, "RUNNING", stage_name, 78)
        self.repository.update_stage(
            run_id,
            stage_name,
            "RUNNING",
            f"Evaluating compliance across frameworks: {', '.join(selected_frameworks)}",
        )

        try:
            from src.services.compliance_service import calculate_metrics

            classification_records = state.get("classification_records", [])
            dependencies = state.get("dependencies", [])

            profiles_by_col: dict[tuple[str, str, str], dict[str, Any]] = {}
            profiles_by_tbl_col: dict[tuple[str, str], dict[str, Any]] = {}
            for p in state.get("column_profiles", []):
                p_sch = str(p.get("schema_name") or "").lower()
                p_tbl = str(p.get("table_name") or "").lower()
                p_col = str(p.get("column_name") or "").lower()
                profiles_by_col[(p_sch, p_tbl, p_col)] = p
                profiles_by_tbl_col[(p_tbl, p_col)] = p

            objects_by_table: dict[tuple[str, str], dict[str, Any]] = {}
            objects_by_tbl_only: dict[str, dict[str, Any]] = {}
            for obj in state.get("objects", []):
                o_sch = str(obj.get("schema_name") or "").lower()
                o_tbl = str(obj.get("object_name") or "").lower()
                objects_by_table[(o_sch, o_tbl)] = obj
                objects_by_tbl_only[o_tbl] = obj

            # Enrich classification records with structural profiling, role flags & catalog posture
            columns_by_table: dict[str, list[dict[str, Any]]] = {}
            for col in classification_records:
                sch = str(col.get("schema_name") or "").lower()
                tbl = str(col.get("table_name") or "").lower()
                cname = str(col.get("column_name") or "").lower()

                prof = (
                    profiles_by_col.get((sch, tbl, cname))
                    or profiles_by_tbl_col.get((tbl, cname))
                    or {}
                )
                obj = (
                    objects_by_table.get((sch, tbl))
                    or objects_by_tbl_only.get(tbl)
                    or {}
                )
                posture = obj.get("posture_signals") or {}
                grantees = posture.get("select_grantees", [])
                object_type = str(obj.get("object_type") or "TABLE").upper()

                data_type = str(col.get("data_type") or prof.get("data_type") or "").upper()
                distinct_count = prof.get("distinct_count") or 0
                row_count = prof.get("table_row_count") or 0
                distinct_ratio = (distinct_count / row_count) if row_count else 0.0
                avg_length = prof.get("avg_length")
                is_text_type = data_type in ("TEXT", "CHARACTER VARYING", "VARCHAR")

                if avg_length is not None:
                    is_free_text = (
                        is_text_type and float(avg_length) > 40 and distinct_ratio > 0.5
                    )
                else:
                    is_free_text = is_text_type and distinct_ratio > 0.5

                enriched_col = {
                    **col,
                    "structural_profile": {
                        "object_type": object_type,
                        "data_type": data_type,
                        "is_primary_key": bool(
                            col.get("is_primary_key") or prof.get("is_primary_key")
                        ),
                        "is_foreign_key": bool(
                            col.get("is_foreign_key") or prof.get("is_foreign_key")
                        ),
                        "distinct_count": distinct_count,
                        "is_free_text": is_free_text,
                    },
                    "posture_signals": {
                        "is_read_replica": posture.get("is_read_replica", False),
                        "readable_by_public": "PUBLIC" in grantees,
                        "select_grantees": grantees,
                        "rls_enabled": posture.get("rls_enabled", False),
                        "is_masked": cname in posture.get("masked_columns", []),
                    },
                }

                table = col.get("table_name", "default_table")
                columns_by_table.setdefault(table, []).append(enriched_col)

            # Dictionary to collect findings across all tables per framework
            findings_by_framework: dict[str, list[Any]] = {
                fw.upper().strip(): [] for fw in selected_frameworks
            }

            # 1. Evaluate each table and accumulate findings
            for table_name, cols in columns_by_table.items():
                audit_results = asyncio.run(
                    self.compliance_service.evaluate_run_compliance(
                        discovery_run_id=str(run_id),
                        table_name=table_name,
                        classified_columns=cols,
                        selected_frameworks=selected_frameworks,
                        dependency_edges=dependencies,
                    )
                )

                for res in audit_results:
                    fw_code = res.framework_code.upper().strip()
                    for f in res.findings:
                        # Convert to dict and wrap in SimpleNamespace to safely attach table_name
                        f_data = f.model_dump() if hasattr(f, "model_dump") else dict(f)
                        f_data["table_name"] = table_name
                        wrapped_finding = SimpleNamespace(**f_data)
                        findings_by_framework.setdefault(fw_code, []).append(wrapped_finding)

            # 2. Persist one consolidated assessment per framework
            persisted_frameworks = []
            for fw_code, all_findings in findings_by_framework.items():
                metrics = calculate_metrics(all_findings)
                self.compliance_repository.save_framework_assessment(
                    discovery_run_id=str(run_id),
                    framework_code=fw_code,
                    metrics=metrics,
                    findings=all_findings,
                )
                persisted_frameworks.append({
                    "framework_code": fw_code,
                    "score": metrics.score,
                    "risk_band": str(getattr(metrics.risk_band, "value", metrics.risk_band)),
                    "assessment_status": str(
                        getattr(metrics.assessment_status, "value", metrics.assessment_status)
                    ),
                    "good_count": metrics.good_count,
                    "in_scope_count": metrics.total_in_scope,
                    "critical_count": metrics.critical_count,
                    "serious_count": metrics.serious_count,
                    "needs_review_count": metrics.needs_review_count,
                    "findings_count": len(all_findings),
                    "findings": [vars(f) for f in all_findings],
                })

            # 3. A claimed fix is confirmed only when EVERY framework in this run
            #    now rates the column Good (decided once, after all frameworks are saved).
            if hasattr(self.compliance_repository, "apply_scan_verification"):
                self.compliance_repository.apply_scan_verification(str(run_id))

            message = (
                f"Evaluated {len(persisted_frameworks)} framework(s) "
                f"across {len(columns_by_table)} table(s)"
            )
            self.repository.update_stage(
                run_id,
                stage_name,
                "COMPLETED",
                message,
                len(persisted_frameworks),
                len(selected_frameworks),
            )
            self.repository.update_run_status(run_id, "RUNNING", stage_name, 90)

            return {
                **state,
                "compliance_results": persisted_frameworks,
            }

        except Exception as error:
            safe_error = f"Compliance evaluation failed: {error.__class__.__name__}"
            self.repository.update_stage(
                run_id,
                stage_name,
                "FAILED",
                "Compliance evaluation failed",
                error_code="COMPLIANCE_EVALUATION_FAILED",
                error_message=safe_error,
            )
            self.repository.update_run_status(
                run_id,
                "FAILED",
                stage_name,
                78,
                "COMPLIANCE_EVALUATION_FAILED",
                safe_error,
            )
            raise

    def _report(self, state: DiscoveryState) -> DiscoveryState:
        run_id = state["discovery_run_id"]
        self.repository.update_run_status(
            run_id=run_id,
            status="RUNNING",
            current_stage="REPORT_FINALIZATION",
            progress_percentage=95,
        )
        self.repository.update_stage(
            run_id=run_id,
            stage_name="REPORT_FINALIZATION",
            stage_status="RUNNING",
            message="Building discovery report",
        )

        report = self.report_agent.build(state)

        self.repository.update_stage(
            run_id=run_id,
            stage_name="REPORT_FINALIZATION",
            stage_status="COMPLETED",
            message="Discovery report completed",
            processed_items=1,
            total_items=1,
        )
        self.repository.update_run_status(
            run_id=run_id,
            status="SUCCEEDED",
            current_stage="REPORT_FINALIZATION",
            progress_percentage=100,
        )
        return {**state, "report": report, "status": "SUCCEEDED"}

    def _record_ai_usage(self, run_id: Any, stage_name: str, usage: AIUsageTracker) -> None:
        """Log and store one stage's AI usage. Observability never fails a run."""
        usage_logger.info(usage.summary_line(stage_name, run_id))
        try:
            self.repository.save_stage_ai_usage(run_id, stage_name, usage.to_dict())
        except Exception as error:
            usage_logger.warn(
                f"Could not save AI usage for {stage_name} in run {run_id} "
                f"(is sql/018_add_stage_ai_usage.sql applied?): {type(error).__name__}: {error}"
            )

    def _with_ai_usage(self, stage_name: str, node, applies):
        """Wrap an AI step so every AI call inside it is counted, then logged and saved."""

        def tracked(state: DiscoveryState) -> DiscoveryState:
            if not applies(state):
                return node(state)
            settings = getattr(self.classification_agent, "settings", None)
            with track_stage(settings) as usage:
                try:
                    return node(state)
                finally:
                    self._record_ai_usage(state["discovery_run_id"], stage_name, usage)

        return tracked

    def _with_stage_retry(self, stage_name: str, node, applies):
        """Run a stage again (bounded) when it fails with a temporary error.

        Any other error, or a temporary one after the last attempt, is raised
        exactly as before, so the stage and the run end FAILED.
        """

        def with_retry(state: DiscoveryState) -> DiscoveryState:
            if not applies(state):
                return node(state)
            run_id = state["discovery_run_id"]
            max_retries, base_delay = retry_settings(
                getattr(self.classification_agent, "settings", None)
            )
            total = max_retries + 1
            attempt = 1
            while True:
                try:
                    return node(state)
                except Exception as error:
                    if attempt >= total or not is_temporary_error(error):
                        if attempt > 1:
                            retry_logger.error(
                                f"{stage_name} in run {run_id} failed on attempt {attempt} of "
                                f"{total}: {type(error).__name__}"
                            )
                        raise
                    wait = base_delay * attempt
                    attempt += 1
                    label = describe_error(error)
                    retry_logger.warn(
                        f"{stage_name} in run {run_id} hit a temporary error ({label}); "
                        f"retrying in {wait:g}s (attempt {attempt} of {total})"
                    )
                    self._mark_retry(run_id, stage_name, attempt, total, label, wait)
                    time.sleep(wait)

        return with_retry

    def _mark_retry(
        self, run_id: Any, stage_name: str, attempt: int, total: int, label: str, wait: float
    ) -> None:
        """Show the stage as retrying. Best effort: a status update never stops the retry."""
        message = (
            f"Temporary error ({label}); retrying in {wait:g}s - attempt {attempt} of {total}"
        )
        try:
            self.repository.mark_stage_retry(run_id, stage_name, attempt, message)
            self.repository.update_run_status(
                run_id, "RUNNING", stage_name, _STAGE_PROGRESS.get(stage_name)
            )
        except Exception as error:
            retry_logger.warn(
                f"Could not record retry of {stage_name} in run {run_id}: "
                f"{type(error).__name__}"
            )

    @staticmethod
    def _route_after(node_name: str):
        """Graph engineering: go straight to the next step this run needs (else the report)."""
        names = [name for name, _, _ in OPTIONAL_STEPS]
        later = OPTIONAL_STEPS[names.index(node_name) + 1:] if node_name in names else OPTIONAL_STEPS

        def route(state: DiscoveryState) -> str:
            for name, _, applies in later:
                if applies(state):
                    return name
            return "report"

        return route, [name for name, _, _ in later] + ["report"]

    def _build_graph(self):
        graph = StateGraph(DiscoveryState)
        graph.add_node("metadata_and_profiling", self._metadata)
        stage_nodes = {
            "classification": self._classify,
            "dependency_mapping": self._dependencies,
            "compliance": self._compliance,
        }
        ai_steps = {"COLUMN_CLASSIFICATION", "REGULATORY_COMPLIANCE"}
        for name, stage_name, applies in OPTIONAL_STEPS:
            # Retry sits inside usage tracking, so AI usage adds up across attempts.
            node = self._with_stage_retry(stage_name, stage_nodes[name], applies)
            if stage_name in ai_steps:
                node = self._with_ai_usage(stage_name, node, applies)
            graph.add_node(name, node)
        graph.add_node("report", self._report)

        graph.add_edge(START, "metadata_and_profiling")
        for source in ["metadata_and_profiling"] + [name for name, _, _ in OPTIONAL_STEPS]:
            route, destinations = self._route_after(source)
            graph.add_conditional_edges(source, route, destinations)
        graph.add_edge("report", END)
        return graph.compile()

    def invoke(
        self,
        discovery_run_id: str,
        connection_id: int,
        scopes: list[str],
        source_connection: Any,
        selected_objects: list[dict[str, str]] | None = None,
        selected_frameworks: list[str] | None = None,
        datasource: Any = None,
    ) -> DiscoveryState:
        effective_scopes = set(scopes)
        framework_codes = list(selected_frameworks or [])

        # Auto-enable Stage 3 & Stage 5 when frameworks are selected
        if framework_codes or "REGULATORY_COMPLIANCE" in effective_scopes:
            effective_scopes.add("COLUMN_CLASSIFICATION")
            effective_scopes.add("REGULATORY_COMPLIANCE")

        initial_state: DiscoveryState = {
            "discovery_run_id": discovery_run_id,
            "connection_id": connection_id,
            "requested_scopes": scopes,
            "effective_scopes": sorted(effective_scopes),
            "selected_objects": selected_objects or [],
            "selected_frameworks": framework_codes,
            "source_connection": source_connection,
            "datasource": datasource,
            "errors": [],
            "status": "PENDING",
        }
        return self.graph.invoke(initial_state)
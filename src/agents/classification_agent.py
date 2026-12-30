# # # # Update the imports and DataClassificationAgent in src/agents/classification_agent.py

# # # from langchain_core.prompts import ChatPromptTemplate
# # # from src.agents.base import BaseAgent
# # # from src.models.enums import DisplayClassification
# # # from src.models.llm_client import build_llm
# # # from src.models.schemas import (
# # #     ClassificationResult,
# # #     TableClassificationBatchResult,
# # # )
# # # from src.prompts.classification_prompts import (
# # #     CLASSIFICATION_SYSTEM_PROMPT,
# # #     TABLE_CLASSIFICATION_SYSTEM_PROMPT,
# # # )
# # # from src.tools.classification_policy import normalize_classification

# # # TABLE_BATCH_CHUNK_SIZE = 30

# # # class DataClassificationAgent(BaseAgent):
# # #     def classify(self, column_payload: dict) -> ClassificationResult:
# # #         # Keep existing classify() method untouched for backward compatibility
# # #         llm = build_llm(self.settings, self.key_vault)
# # #         structured_llm = llm.with_structured_output(ClassificationResult)
# # #         prompt = ChatPromptTemplate.from_messages([
# # #             ("system", CLASSIFICATION_SYSTEM_PROMPT),
# # #             ("human", "Classify this column context:\n{payload}"),
# # #         ])
        
# # #         result: ClassificationResult = (prompt | structured_llm).invoke({"payload": column_payload})
# # #         result.is_sensitive = result.display_classification.value != "PUBLIC" if hasattr(result.display_classification, "value") else str(result.display_classification).upper() != "PUBLIC"
        
# # #         return normalize_classification(
# # #             result,
# # #             column_payload,
# # #             self.settings.classification_confidence_threshold,
# # #         )

# # #     def classify_table(
# # #         self,
# # #         schema_name: str,
# # #         table_name: str,
# # #         object_id: int,
# # #         columns: list[dict],
# # #     ) -> list[ClassificationResult]:
# # #         """Classify all columns of a table in batched LLM invocations."""
# # #         if not columns:
# # #             return []

# # #         llm = build_llm(self.settings, self.key_vault)
# # #         structured_llm = llm.with_structured_output(TableClassificationBatchResult)
        
# # #         prompt = ChatPromptTemplate.from_messages([
# # #             ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT),
# # #             ("human", "Schema: {schema_name}\nTable: {table_name}\nColumns:\n{columns_json}"),
# # #         ])

# # #         # Slice wide tables into manageable chunks (max 30 columns)
# # #         chunks = [
# # #             columns[i : i + TABLE_BATCH_CHUNK_SIZE]
# # #             for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
# # #         ]

# # #         classified_map = {}

# # #         for chunk in chunks:
# # #             columns_payload = [
# # #                 {
# # #                     "column_name": col["column_name"],
# # #                     "data_type": col.get("data_type"),
# # #                     "is_primary_key": col.get("is_primary_key", False),
# # #                     "is_foreign_key": col.get("is_foreign_key", False),
# # #                     "masked_samples": (col.get("masked_samples") or [])[:3],
# # #                     "distinct_count": col.get("distinct_count"),
# # #                     "null_percentage": col.get("null_percentage"),
# # #                 }
# # #                 for col in chunk
# # #             ]

# # #             batch_response: TableClassificationBatchResult = (prompt | structured_llm).invoke({
# # #                 "schema_name": schema_name,
# # #                 "table_name": table_name,
# # #                 "columns_json": columns_payload,
# # #             })

# # #             for item in batch_response.classifications:
# # #                 classified_map[item.column_name.strip().lower()] = item

# # #         # Reconstruct standardized ClassificationResult objects for downstream pipeline
# # #         results: list[ClassificationResult] = []
# # #         threshold = getattr(self.settings, "classification_confidence_threshold", 0.85)

# # #         for col in columns:
# # #             col_name = col["column_name"]
# # #             classified_item = classified_map.get(col_name.strip().lower())

# # #             if classified_item:
# # #                 display_cls = classified_item.display_classification
# # #                 subtype = classified_item.sensitive_data_type
# # #                 conf = classified_item.confidence
# # #                 review = classified_item.needs_human_review
# # #             else:
# # #                 # Defensive fallback if the LLM hallucinated or skipped a column
# # #                 display_cls = DisplayClassification.PUBLIC
# # #                 subtype = None
# # #                 conf = 0.50
# # #                 review = True

# # #             raw_result = ClassificationResult(
# # #                 object_id=object_id,
# # #                 schema_name=schema_name,
# # #                 table_name=table_name,
# # #                 column_name=col_name,
# # #                 display_classification=display_cls,
# # #                 sensitive_data_type=subtype,
# # #                 is_sensitive=(display_cls != DisplayClassification.PUBLIC),
# # #                 confidence=conf,
# # #                 needs_human_review=review,
# # #             )

# # #             normalized = normalize_classification(
# # #                 result=raw_result,
# # #                 payload=col,
# # #                 confidence_threshold=threshold,
# # #             )
# # #             results.append(normalized)

# # #         return results










# # from langchain_core.prompts import ChatPromptTemplate
# # from src.agents.base import BaseAgent
# # from src.models.enums import DisplayClassification
# # from src.models.llm_client import build_llm
# # from src.models.schemas import (
# #     ClassificationResult,
# #     TableClassificationBatchResult,
# # )
# # from src.prompts.classification_prompts import (
# #     CLASSIFICATION_SYSTEM_PROMPT,
# #     TABLE_CLASSIFICATION_SYSTEM_PROMPT,
# # )
# # from src.tools.classification_policy import normalize_classification

# # TABLE_BATCH_CHUNK_SIZE = 30


# # class DataClassificationAgent(BaseAgent):
# #     def classify(self, column_payload: dict) -> ClassificationResult:
# #         # Keep existing classify() method untouched for backward compatibility
# #         llm = build_llm(self.settings, self.key_vault)
# #         structured_llm = llm.with_structured_output(ClassificationResult)
# #         prompt = ChatPromptTemplate.from_messages([
# #             ("system", CLASSIFICATION_SYSTEM_PROMPT),
# #             ("human", "Classify this column context:\n{payload}"),
# #         ])

# #         result: ClassificationResult = (prompt | structured_llm).invoke({"payload": column_payload})
# #         result.is_sensitive = (
# #             result.display_classification.value != "PUBLIC"
# #             if hasattr(result.display_classification, "value")
# #             else str(result.display_classification).upper() != "PUBLIC"
# #         )

# #         return normalize_classification(
# #             result,
# #             column_payload,
# #             self.settings.classification_confidence_threshold,
# #         )

# #     def classify_table(
# #         self,
# #         schema_name: str,
# #         table_name: str,
# #         object_id: int,
# #         columns: list[dict],
# #     ) -> list[ClassificationResult]:
# #         """Classify all columns of a table in batched LLM invocations."""
# #         if not columns:
# #             return []

# #         llm = build_llm(self.settings, self.key_vault)
# #         structured_llm = llm.with_structured_output(TableClassificationBatchResult)

# #         prompt = ChatPromptTemplate.from_messages([
# #             ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT),
# #             ("human", "Schema: {schema_name}\nTable: {table_name}\nColumns:\n{columns_json}"),
# #         ])

# #         # Slice wide tables into manageable chunks (max 30 columns)
# #         chunks = [
# #             columns[i : i + TABLE_BATCH_CHUNK_SIZE]
# #             for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
# #         ]

# #         classified_map = {}

# #         for chunk in chunks:
# #             columns_payload = []
# #             for col in chunk:
# #                 pattern_hits = (
# #                     col.get("pattern_hits")
# #                     or col.get("profile_metadata", {}).get("pattern_hits")
# #                     or {}
# #                 )
# #                 entry = {
# #                     "column_name": col["column_name"],
# #                     "data_type": col.get("data_type"),
# #                     "is_primary_key": col.get("is_primary_key", False),
# #                     "is_foreign_key": col.get("is_foreign_key", False),
# #                     "masked_samples": (col.get("masked_samples") or [])[:3],
# #                     "distinct_count": col.get("distinct_count"),
# #                     "null_percentage": col.get("null_percentage"),
# #                 }
# #                 if pattern_hits:
# #                     entry["pattern_hits"] = pattern_hits
# #                 columns_payload.append(entry)

# #             batch_response: TableClassificationBatchResult = (prompt | structured_llm).invoke({
# #                 "schema_name": schema_name,
# #                 "table_name": table_name,
# #                 "columns_json": columns_payload,
# #             })

# #             for item in batch_response.classifications:
# #                 classified_map[item.column_name.strip().lower()] = item

# #         # Reconstruct standardized ClassificationResult objects for downstream pipeline
# #         results: list[ClassificationResult] = []
# #         threshold = getattr(self.settings, "classification_confidence_threshold", 0.85)

# #         for col in columns:
# #             col_name = col["column_name"]
# #             classified_item = classified_map.get(col_name.strip().lower())

# #             if classified_item:
# #                 display_cls = classified_item.display_classification
# #                 subtype = classified_item.sensitive_data_type
# #                 conf = classified_item.confidence
# #                 review = classified_item.needs_human_review
# #             else:
# #                 # Defensive fallback if the LLM hallucinated or skipped a column
# #                 display_cls = DisplayClassification.PUBLIC
# #                 subtype = None
# #                 conf = 0.50
# #                 review = True

# #             raw_result = ClassificationResult(
# #                 object_id=object_id,
# #                 schema_name=schema_name,
# #                 table_name=table_name,
# #                 column_name=col_name,
# #                 display_classification=display_cls,
# #                 sensitive_data_type=subtype,
# #                 is_sensitive=(display_cls != DisplayClassification.PUBLIC),
# #                 confidence=conf,
# #                 needs_human_review=review,
# #             )

# #             normalized = normalize_classification(
# #                 result=raw_result,
# #                 payload=col,
# #                 confidence_threshold=threshold,
# #             )
# #             results.append(normalized)

# #         return results









# import asyncio
# from typing import Any

# from langchain_core.prompts import ChatPromptTemplate
# from src.agents.base import BaseAgent
# from src.models.enums import DisplayClassification
# from src.models.llm_client import build_llm
# from src.models.schemas import (
#     ClassificationResult,
#     ColumnClassificationItem,
#     TableClassificationBatchResult,
# )
# from src.prompts.classification_prompts import (
#     CLASSIFICATION_SYSTEM_PROMPT,
#     TABLE_CLASSIFICATION_SYSTEM_PROMPT,
# )
# from src.tools.classification_policy import normalize_classification

# TABLE_BATCH_CHUNK_SIZE = 30
# DEFAULT_CLASSIFICATION_CONCURRENCY = 8


# class DataClassificationAgent(BaseAgent):
#     def classify(self, column_payload: dict) -> ClassificationResult:
#         # Keep existing classify() method untouched for backward compatibility
#         llm = build_llm(self.settings, self.key_vault)
#         structured_llm = llm.with_structured_output(ClassificationResult)
#         prompt = ChatPromptTemplate.from_messages([
#             ("system", CLASSIFICATION_SYSTEM_PROMPT),
#             ("human", "Classify this column context:\n{payload}"),
#         ])

#         result: ClassificationResult = (prompt | structured_llm).invoke({"payload": column_payload})
#         result.is_sensitive = (
#             result.display_classification.value != "PUBLIC"
#             if hasattr(result.display_classification, "value")
#             else str(result.display_classification).upper() != "PUBLIC"
#         )

#         return normalize_classification(
#             result,
#             column_payload,
#             self.settings.classification_confidence_threshold,
#         )

#     def _build_chunk_payload(self, chunk: list[dict[str, Any]]) -> list[dict[str, Any]]:
#         columns_payload: list[dict[str, Any]] = []
#         for col in chunk:
#             pattern_hits = (
#                 col.get("pattern_hits")
#                 or col.get("profile_metadata", {}).get("pattern_hits")
#                 or {}
#             )
#             entry: dict[str, Any] = {
#                 "column_name": col["column_name"],
#                 "data_type": col.get("data_type"),
#                 "is_primary_key": col.get("is_primary_key", False),
#                 "is_foreign_key": col.get("is_foreign_key", False),
#                 "masked_samples": (col.get("masked_samples") or [])[:3],
#                 "distinct_count": col.get("distinct_count"),
#                 "null_percentage": col.get("null_percentage"),
#             }
#             if pattern_hits:
#                 entry["pattern_hits"] = pattern_hits
#             columns_payload.append(entry)
#         return columns_payload

#     def _finalize_table_results(
#         self,
#         schema_name: str,
#         table_name: str,
#         object_id: int,
#         columns: list[dict[str, Any]],
#         classified_map: dict[str, ColumnClassificationItem],
#     ) -> list[ClassificationResult]:
#         results: list[ClassificationResult] = []
#         threshold = getattr(self.settings, "classification_confidence_threshold", 0.85)

#         for col in columns:
#             col_name = col["column_name"]
#             classified_item = classified_map.get(col_name.strip().lower())

#             if classified_item:
#                 display_cls = classified_item.display_classification
#                 subtype = classified_item.sensitive_data_type
#                 conf = classified_item.confidence
#                 review = classified_item.needs_human_review
#             else:
#                 # Defensive fallback if the LLM hallucinated or skipped a column
#                 display_cls = DisplayClassification.PUBLIC
#                 subtype = None
#                 conf = 0.50
#                 review = True

#             raw_result = ClassificationResult(
#                 object_id=object_id,
#                 schema_name=schema_name,
#                 table_name=table_name,
#                 column_name=col_name,
#                 display_classification=display_cls,
#                 sensitive_data_type=subtype,
#                 is_sensitive=(display_cls != DisplayClassification.PUBLIC),
#                 confidence=conf,
#                 needs_human_review=review,
#             )

#             normalized = normalize_classification(
#                 result=raw_result,
#                 payload=col,
#                 confidence_threshold=threshold,
#             )
#             results.append(normalized)

#         return results

#     def classify_table(
#         self,
#         schema_name: str,
#         table_name: str,
#         object_id: int,
#         columns: list[dict],
#     ) -> list[ClassificationResult]:
#         """Classify all columns of a table in batched LLM invocations synchronously."""
#         if not columns:
#             return []

#         llm = build_llm(self.settings, self.key_vault)
#         structured_llm = llm.with_structured_output(TableClassificationBatchResult)

#         prompt = ChatPromptTemplate.from_messages([
#             ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT),
#             ("human", "Schema: {schema_name}\nTable: {table_name}\nColumns:\n{columns_json}"),
#         ])
#         chain = prompt | structured_llm

#         chunks = [
#             columns[i : i + TABLE_BATCH_CHUNK_SIZE]
#             for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
#         ]

#         classified_map: dict[str, ColumnClassificationItem] = {}

#         for chunk in chunks:
#             columns_payload = self._build_chunk_payload(chunk)
#             batch_response: TableClassificationBatchResult = chain.invoke({
#                 "schema_name": schema_name,
#                 "table_name": table_name,
#                 "columns_json": columns_payload,
#             })

#             for item in batch_response.classifications:
#                 classified_map[item.column_name.strip().lower()] = item

#         return self._finalize_table_results(
#             schema_name=schema_name,
#             table_name=table_name,
#             object_id=object_id,
#             columns=columns,
#             classified_map=classified_map,
#         )

#     async def classify_table_async(
#         self,
#         schema_name: str,
#         table_name: str,
#         object_id: int,
#         columns: list[dict],
#         semaphore: asyncio.Semaphore | None = None,
#     ) -> list[ClassificationResult]:
#         """Classify all columns of a table concurrently across 30-column chunks."""
#         if not columns:
#             return []

#         llm = build_llm(self.settings, self.key_vault)
#         structured_llm = llm.with_structured_output(TableClassificationBatchResult)

#         prompt = ChatPromptTemplate.from_messages([
#             ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT),
#             ("human", "Schema: {schema_name}\nTable: {table_name}\nColumns:\n{columns_json}"),
#         ])
#         chain = prompt | structured_llm

#         chunks = [
#             columns[i : i + TABLE_BATCH_CHUNK_SIZE]
#             for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
#         ]

#         async def _classify_chunk(chunk: list[dict[str, Any]]) -> TableClassificationBatchResult:
#             payload = {
#                 "schema_name": schema_name,
#                 "table_name": table_name,
#                 "columns_json": self._build_chunk_payload(chunk),
#             }
#             if semaphore is not None:
#                 async with semaphore:
#                     return await chain.ainvoke(payload)
#             return await chain.ainvoke(payload)

#         batch_responses = await asyncio.gather(*[_classify_chunk(chunk) for chunk in chunks])

#         classified_map: dict[str, ColumnClassificationItem] = {}
#         for batch_response in batch_responses:
#             for item in batch_response.classifications:
#                 classified_map[item.column_name.strip().lower()] = item

#         return self._finalize_table_results(
#             schema_name=schema_name,
#             table_name=table_name,
#             object_id=object_id,
#             columns=columns,
#             classified_map=classified_map,
#         )

#     async def classify_tables_async(
#         self,
#         tables_map: dict[tuple[str, str, int], list[dict]],
#         max_concurrency: int | None = None,
#     ) -> list[ClassificationResult]:
#         """Classify multiple tables concurrently with bounded LLM concurrency."""
#         if not tables_map:
#             return []

#         concurrency = max_concurrency or getattr(
#             self.settings,
#             "classification_max_concurrency",
#             DEFAULT_CLASSIFICATION_CONCURRENCY,
#         )
#         semaphore = asyncio.Semaphore(max(1, concurrency))

#         tasks = [
#             self.classify_table_async(
#                 schema_name=schema_name,
#                 table_name=table_name,
#                 object_id=object_id,
#                 columns=cols,
#                 semaphore=semaphore,
#             )
#             for (schema_name, table_name, object_id), cols in tables_map.items()
#         ]

#         per_table_results = await asyncio.gather(*tasks)

#         results: list[ClassificationResult] = []
#         for table_results in per_table_results:
#             results.extend(table_results)
#         return results












import asyncio
import json
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from src.agents.ai_output_guard import (
    arun_batch_with_retries,
    max_attempts_from,
    normalize_name,
    run_batch_with_retries,
)
from src.agents.ai_usage import note_usage
from src.agents.base import BaseAgent
from src.agents.prompt_guard import (
    DATA_ONLY_RULE,
    REVIEW_NOTE,
    InputGuardReport,
    check_table_inputs,
)
from src.models.enums import DisplayClassification
from src.models.llm_client import build_llm
from src.models.schemas import (
    ClassificationResult,
    ColumnClassificationItem,
    TableClassificationBatchResult,
)
from src.prompts.classification_prompts import (
    CLASSIFICATION_SYSTEM_PROMPT,
    TABLE_CLASSIFICATION_SYSTEM_PROMPT,
)
from src.tools.classification_policy import normalize_classification

# Evaluate all columns of a table in a single LLM call (high safety ceiling for ultra-wide tables)
TABLE_BATCH_CHUNK_SIZE = 150
DEFAULT_CLASSIFICATION_CONCURRENCY = 8


def _clean_single_line(text: str | None, fallback: str) -> str:
    """Normalize a rationale string into a concise single line."""
    if not text:
        return fallback
    cleaned = " ".join(str(text).split()).strip()
    return cleaned or fallback


class DataClassificationAgent(BaseAgent):
    agent_name = "classification_agent"
    def classify(self, column_payload: dict) -> ClassificationResult:
        # Keep existing classify() method untouched for backward compatibility
        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(ClassificationResult)
        prompt = ChatPromptTemplate.from_messages([
            ("system", CLASSIFICATION_SYSTEM_PROMPT),
            ("human", "Classify this column context:\n{payload}"),
        ])

        result: ClassificationResult = (prompt | structured_llm).invoke({"payload": column_payload})
        result.is_sensitive = (
            result.display_classification.value != "PUBLIC"
            if hasattr(result.display_classification, "value")
            else str(result.display_classification).upper() != "PUBLIC"
        )
        result.reason = _clean_single_line(
            result.reason,
            f"Classified as {result.display_classification.value} based on column metadata.",
        )

        return normalize_classification(
            result,
            column_payload,
            self.settings.classification_confidence_threshold,
        )

    def _build_chunk_payload(self, chunk: list[dict[str, Any]]) -> list[dict[str, Any]]:
        columns_payload: list[dict[str, Any]] = []
        for col in chunk:
            pattern_hits = (
                col.get("pattern_hits")
                or col.get("profile_metadata", {}).get("pattern_hits")
                or {}
            )
            entry: dict[str, Any] = {
                "column_name": col["column_name"],
                "data_type": col.get("data_type"),
                "is_primary_key": col.get("is_primary_key", False),
                "is_foreign_key": col.get("is_foreign_key", False),
                "masked_samples": (col.get("masked_samples") or [])[:3],
                "distinct_count": col.get("distinct_count"),
                "null_percentage": col.get("null_percentage"),
            }
            if pattern_hits:
                entry["pattern_hits"] = pattern_hits
            columns_payload.append(entry)
        return columns_payload

    @staticmethod
    def _format_table_context(
        schema_name: str,
        table_name: str,
        table_ddl: str | None,
        table_dependencies: dict[str, list[str]] | None,
    ) -> dict[str, str]:
        ddl_text = (table_ddl or "").strip() or f"-- DDL unavailable for {schema_name}.{table_name}"
        deps = table_dependencies or {
            "outgoing_foreign_keys": [],
            "incoming_foreign_keys": [],
        }
        return {
            "table_ddl": ddl_text,
            "dependencies_json": json.dumps(deps, indent=2),
        }

    def _finalize_table_results(
        self,
        schema_name: str,
        table_name: str,
        object_id: int,
        columns: list[dict[str, Any]],
        classified_map: dict[str, ColumnClassificationItem],
    ) -> list[ClassificationResult]:
        results: list[ClassificationResult] = []
        threshold = getattr(self.settings, "classification_confidence_threshold", 0.85)

        for col in columns:
            col_name = col["column_name"]
            classified_item = classified_map.get(normalize_name(col_name))

            if classified_item:
                display_cls = classified_item.display_classification
                subtype = classified_item.sensitive_data_type
                conf = classified_item.confidence
                review = classified_item.needs_human_review
                reason_text = _clean_single_line(
                    classified_item.reason,
                    f"Classified as {display_cls.value} from table schema and profiling context.",
                )
            else:
                # Defensive fallback if the LLM skipped a column
                display_cls = DisplayClassification.PUBLIC
                subtype = None
                conf = 0.50
                review = True
                reason_text = (
                    "AI returned no classification for this column after retries; "
                    "defaulted to PUBLIC and flagged for manual review."
                )

            raw_result = ClassificationResult(
                object_id=object_id,
                schema_name=schema_name,
                table_name=table_name,
                column_name=col_name,
                display_classification=display_cls,
                sensitive_data_type=subtype,
                is_sensitive=(display_cls != DisplayClassification.PUBLIC),
                confidence=conf,
                needs_human_review=review,
                reason=reason_text,
            )

            normalized = normalize_classification(
                result=raw_result,
                payload=col,
                confidence_threshold=threshold,
            )
            results.append(normalized)

        return results

    def _guard_inputs(
        self,
        schema_name: str,
        table_name: str,
        columns: list[dict[str, Any]],
        ctx_fields: dict[str, str],
        table_dependencies: dict[str, list[str]] | None,
    ) -> InputGuardReport:
        """Remove instruction-like text from the DDL sent to the AI and report what was found."""
        deps = table_dependencies or {}
        report = check_table_inputs(
            schema_name=schema_name,
            table_name=table_name,
            column_names=[c.get("column_name") for c in columns],
            ddl=ctx_fields["table_ddl"],
            extra_texts=[
                *deps.get("outgoing_foreign_keys", []),
                *deps.get("incoming_foreign_keys", []),
            ],
        )
        ctx_fields["table_ddl"] = report.clean_ddl
        if report.suspicious:
            note_usage(guard_flagged_requests=1)
            self.logger.warn(
                f"Prompt-injection check on {schema_name}.{table_name}: found {report.summary()}; "
                f"affected column(s) flagged for human review"
            )
        return report

    @staticmethod
    def _flag_affected(results: list[ClassificationResult], report: InputGuardReport) -> None:
        """Columns whose inputs looked like instructions always go to human review."""
        if not report.suspicious:
            return
        for result in results:
            if report.is_column_affected(result.column_name):
                result.needs_human_review = True
                if REVIEW_NOTE not in (result.reason or ""):
                    result.reason = f"{result.reason or ''} {REVIEW_NOTE}".strip()

    def _check_chunk_outcome(self, schema_name: str, table_name: str, outcome: Any) -> None:
        """Log retries/ignored answers; fail loudly only if the AI never answered at all."""
        note_usage(retries=outcome.attempts - 1, fallbacks=len(outcome.unanswered))
        for err in outcome.errors:
            self.logger.warn(f"Classification of {schema_name}.{table_name}: {err}")
        if outcome.ignored_names:
            self.logger.warn(
                f"Classification of {schema_name}.{table_name}: ignored answers for unknown "
                f"column(s) {outcome.ignored_names}"
            )
        if not outcome.answers and outcome.errors:
            message = (
                f"Table classification failed for {schema_name}.{table_name} after "
                f"{outcome.attempts} attempt(s): {outcome.errors[-1]}"
            )
            self.logger.error(message)
            # "from" keeps the real cause (e.g. a timeout) so the stage retry can see it.
            raise RuntimeError(message) from outcome.last_error
        if outcome.unanswered:
            self.logger.error(
                f"Classification of {schema_name}.{table_name}: {len(outcome.unanswered)} column(s) "
                f"unanswered after {outcome.attempts} attempt(s); flagged for manual review"
            )

    def classify_table(
        self,
        schema_name: str,
        table_name: str,
        object_id: int,
        columns: list[dict],
        table_ddl: str | None = None,
        table_dependencies: dict[str, list[str]] | None = None,
    ) -> list[ClassificationResult]:
        """Classify all columns of a table together with DDL and FK dependency context."""
        if not columns:
            return []

        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(TableClassificationBatchResult)

        prompt = ChatPromptTemplate.from_messages([
            ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT + DATA_ONLY_RULE),
            (
                "human",
                "Schema: {schema_name}\n"
                "Table: {table_name}\n"
                "Table DDL:\n{table_ddl}\n\n"
                "Table Relationships (Foreign Keys):\n{dependencies_json}\n\n"
                "Columns & Profiling Evidence:\n{columns_json}\n"
                "{feedback}",
            ),
        ])
        chain = prompt | structured_llm
        ctx_fields = self._format_table_context(
            schema_name, table_name, table_ddl, table_dependencies
        )
        guard = self._guard_inputs(schema_name, table_name, columns, ctx_fields, table_dependencies)

        chunks = [
            columns[i : i + TABLE_BATCH_CHUNK_SIZE]
            for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
        ]

        self.logger.info(
            f"Classifying table {schema_name}.{table_name} with {len(columns)} columns across {len(chunks)} chunk(s)"
        )

        classified_map: dict[str, ColumnClassificationItem] = {}
        max_attempts = max_attempts_from(self.settings)

        def _invoke(pending: list[dict[str, Any]], feedback: str) -> list[ColumnClassificationItem]:
            batch_response: TableClassificationBatchResult = chain.invoke({
                "schema_name": schema_name,
                "table_name": table_name,
                "table_ddl": ctx_fields["table_ddl"],
                "dependencies_json": ctx_fields["dependencies_json"],
                "columns_json": json.dumps(self._build_chunk_payload(pending)),
                "feedback": feedback,
            })
            return list(batch_response.classifications)

        for chunk in chunks:
            outcome = run_batch_with_retries(
                chunk,
                _invoke,
                item_name=lambda c: c["column_name"],
                answer_name=lambda item: item.column_name,
                max_attempts=max_attempts,
            )
            self._check_chunk_outcome(schema_name, table_name, outcome)
            classified_map.update(outcome.answers)

        results = self._finalize_table_results(
            schema_name=schema_name,
            table_name=table_name,
            object_id=object_id,
            columns=columns,
            classified_map=classified_map,
        )
        self._flag_affected(results, guard)
        self.logger.info(
            f"Completed classification for {schema_name}.{table_name}: {len(results)} column(s)"
        )
        return results

    async def classify_table_async(
        self,
        schema_name: str,
        table_name: str,
        object_id: int,
        columns: list[dict],
        semaphore: asyncio.Semaphore | None = None,
        table_ddl: str | None = None,
        table_dependencies: dict[str, list[str]] | None = None,
    ) -> list[ClassificationResult]:
        """Classify all columns of a table concurrently with DDL and FK dependency context."""
        if not columns:
            return []

        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(TableClassificationBatchResult)

        prompt = ChatPromptTemplate.from_messages([
            ("system", TABLE_CLASSIFICATION_SYSTEM_PROMPT + DATA_ONLY_RULE),
            (
                "human",
                "Schema: {schema_name}\n"
                "Table: {table_name}\n"
                "Table DDL:\n{table_ddl}\n\n"
                "Table Relationships (Foreign Keys):\n{dependencies_json}\n\n"
                "Columns & Profiling Evidence:\n{columns_json}\n"
                "{feedback}",
            ),
        ])
        chain = prompt | structured_llm
        ctx_fields = self._format_table_context(
            schema_name, table_name, table_ddl, table_dependencies
        )
        guard = self._guard_inputs(schema_name, table_name, columns, ctx_fields, table_dependencies)

        chunks = [
            columns[i : i + TABLE_BATCH_CHUNK_SIZE]
            for i in range(0, len(columns), TABLE_BATCH_CHUNK_SIZE)
        ]

        self.logger.info(
            f"Classifying table async {schema_name}.{table_name} with {len(columns)} columns across {len(chunks)} chunk(s)"
        )

        max_attempts = max_attempts_from(self.settings)

        async def _invoke(pending: list[dict[str, Any]], feedback: str) -> list[ColumnClassificationItem]:
            payload = {
                "schema_name": schema_name,
                "table_name": table_name,
                "table_ddl": ctx_fields["table_ddl"],
                "dependencies_json": ctx_fields["dependencies_json"],
                "columns_json": json.dumps(self._build_chunk_payload(pending)),
                "feedback": feedback,
            }
            if semaphore is not None:
                async with semaphore:
                    response: TableClassificationBatchResult = await chain.ainvoke(payload)
            else:
                response = await chain.ainvoke(payload)
            return list(response.classifications)

        async def _classify_chunk(chunk: list[dict[str, Any]]):
            outcome = await arun_batch_with_retries(
                chunk,
                _invoke,
                item_name=lambda c: c["column_name"],
                answer_name=lambda item: item.column_name,
                max_attempts=max_attempts,
            )
            self._check_chunk_outcome(schema_name, table_name, outcome)
            return outcome

        outcomes = await asyncio.gather(*[_classify_chunk(chunk) for chunk in chunks])

        classified_map: dict[str, ColumnClassificationItem] = {}
        for outcome in outcomes:
            classified_map.update(outcome.answers)

        results = self._finalize_table_results(
            schema_name=schema_name,
            table_name=table_name,
            object_id=object_id,
            columns=columns,
            classified_map=classified_map,
        )
        self._flag_affected(results, guard)
        self.logger.info(
            f"Completed async classification for {schema_name}.{table_name}: {len(results)} column(s)"
        )
        return results

    async def classify_tables_async(
        self,
        tables_map: dict[tuple[str, str, int], list[dict]],
        max_concurrency: int | None = None,
        table_contexts: dict[tuple[str, str], dict[str, Any]] | None = None,
    ) -> list[ClassificationResult]:
        """Classify multiple tables concurrently with bounded LLM concurrency."""
        if not tables_map:
            return []

        concurrency = max_concurrency or getattr(
            self.settings,
            "classification_max_concurrency",
            DEFAULT_CLASSIFICATION_CONCURRENCY,
        )
        semaphore = asyncio.Semaphore(max(1, concurrency))
        contexts = table_contexts or {}

        self.logger.info(
            f"Starting async classification for {len(tables_map)} table(s) with concurrency={max(1, concurrency)}"
        )

        tasks = []
        for (schema_name, table_name, object_id), cols in tables_map.items():
            ctx = contexts.get((schema_name.strip().lower(), table_name.strip().lower()), {})
            tasks.append(
                self.classify_table_async(
                    schema_name=schema_name,
                    table_name=table_name,
                    object_id=object_id,
                    columns=cols,
                    semaphore=semaphore,
                    table_ddl=ctx.get("table_ddl"),
                    table_dependencies=ctx.get("table_dependencies"),
                )
            )

        try:
            per_table_results = await asyncio.gather(*tasks)
        except Exception as error:
            self.logger.error(f"Async classification across {len(tables_map)} table(s) failed: {error}")
            raise

        results: list[ClassificationResult] = []
        for table_results in per_table_results:
            results.extend(table_results)

        self.logger.info(
            f"Completed async classification across {len(tables_map)} table(s): {len(results)} column result(s)"
        )
        return results
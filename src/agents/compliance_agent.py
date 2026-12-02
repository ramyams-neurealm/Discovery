# import asyncio
# from typing import Any
# from langchain_core.prompts import ChatPromptTemplate
# from src.agents.base import BaseAgent
# from src.models.llm_client import build_llm
# from src.models.compliance_schemas import FrameworkBatchOutput
# from src.prompts.compliance_prompts import FRAMEWORK_PROMPTS


# class ComplianceAgent(BaseAgent):
#     """Evaluates in-scope columns against statutory framework requirements."""

#     def evaluate_framework(
#         self,
#         framework_code: str,
#         table_name: str,
#         columns: list[dict[str, Any]],
#     ) -> FrameworkBatchOutput:
#         """Evaluates columns for a single framework synchronously."""
#         fw = framework_code.upper()
#         system_prompt = FRAMEWORK_PROMPTS.get(
#             fw,
#             f"You are a regulatory compliance auditor for {fw}. Evaluate the columns and provide findings.",
#         )

#         llm = build_llm(self.settings, self.key_vault)
#         structured_llm = llm.with_structured_output(FrameworkBatchOutput)

#         prompt = ChatPromptTemplate.from_messages([
#             ("system", system_prompt),
#             (
#                 "human",
#                 "Evaluate the following in-scope columns for framework {framework_code} in table '{table_name}':\n"
#                 "{columns_payload}\n"
#                 "Return status, finding, and recommendation for each column."
#             ),
#         ])

#         # payload = [
#         #     {
#         #         "column_name": col.get("column_name"),
#         #         "display_classification": col.get("display_classification"),
#         #         "sensitive_data_type": col.get("sensitive_data_type"),
#         #     }
#         #     for col in columns
#         # ]
#         payload = [
#             {
#                 "column_name": col.get("column_name"),
#                 "display_classification": getattr(col.get("display_classification"), "value", str(col.get("display_classification"))).split(".")[-1],
#                 "sensitive_data_type": getattr(col.get("sensitive_data_type"), "value", str(col.get("sensitive_data_type"))).split(".")[-1],
#             }
#             for col in columns
#         ]

#         result: FrameworkBatchOutput = (prompt | structured_llm).invoke({
#             "framework_code": fw,
#             "table_name": table_name,
#             "columns_payload": payload,
#         })

#         # Deterministically enforce table_name and framework_code on each finding
#         if hasattr(result, "evaluations") and result.evaluations:
#             for evaluation in result.evaluations:
#                 if not getattr(evaluation, "table_name", None):
#                     evaluation.table_name = table_name

#         return result

#     async def evaluate_framework_async(
#         self,
#         framework_code: str,
#         table_name: str,
#         columns: list[dict[str, Any]],
#     ) -> FrameworkBatchOutput:
#         """Asynchronously runs the evaluation to allow concurrent execution."""
#         return await asyncio.to_thread(
#             self.evaluate_framework, framework_code, table_name, columns
#         )





import asyncio
from typing import Any
from langchain_core.prompts import ChatPromptTemplate
from src.agents.base import BaseAgent
from src.models.llm_client import build_llm
from src.models.compliance_schemas import FrameworkBatchOutput
from src.prompts.compliance_prompts import FRAMEWORK_PROMPTS


class ComplianceAgent(BaseAgent):
    agent_name = "compliance_agent"
    """Evaluates in-scope columns against statutory framework requirements."""

    def evaluate_framework(
        self,
        framework_code: str,
        table_name: str,
        columns: list[dict[str, Any]],
    ) -> FrameworkBatchOutput:
        """Evaluates columns for a single framework synchronously."""
        fw = framework_code.upper()
        self.logger.info(
            f"Evaluating framework {fw} for table {table_name} with {len(columns)} column(s)"
        )
        system_prompt = FRAMEWORK_PROMPTS.get(
            fw,
            f"You are a regulatory compliance auditor for {fw}. Evaluate the columns and provide findings.",
        )

        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(FrameworkBatchOutput)

        prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            (
                "human",
                "Evaluate the following in-scope columns for framework {framework_code} in table '{table_name}':\n"
                "{columns_payload}\n"
                "Return status, finding, and recommendation for each column."
            ),
        ])

        payload = []
        for col in columns:
            raw_cat = col.get("display_classification")
            category = getattr(raw_cat, "value", str(raw_cat)).split(".")[-1]

            raw_sub = col.get("sensitive_data_type")
            subtype = (
                getattr(raw_sub, "value", str(raw_sub)).split(".")[-1]
                if raw_sub is not None
                else None
            )

            payload.append({
                "column_name": col.get("column_name"),
                "display_classification": category,
                "sensitive_data_type": subtype,
                "structural_profile": col.get("structural_profile", {}),
                "posture_signals": col.get("posture_signals", {}),
            })

        try:
            result: FrameworkBatchOutput = (prompt | structured_llm).invoke({
                "framework_code": fw,
                "table_name": table_name,
                "columns_payload": payload,
            })
        except Exception as error:
            self.logger.error(
                f"Compliance evaluation failed for framework {fw} on table {table_name}: {error}"
            )
            raise

        # Deterministically enforce table_name and framework_code on each finding
        if hasattr(result, "evaluations") and result.evaluations:
            for evaluation in result.evaluations:
                if not getattr(evaluation, "table_name", None):
                    evaluation.table_name = table_name

        eval_count = len(result.evaluations) if hasattr(result, "evaluations") and result.evaluations else 0
        self.logger.info(
            f"Completed framework {fw} evaluation for table {table_name}: {eval_count} finding(s)"
        )
        return result

    async def evaluate_framework_async(
        self,
        framework_code: str,
        table_name: str,
        columns: list[dict[str, Any]],
    ) -> FrameworkBatchOutput:
        """Asynchronously runs the evaluation to allow concurrent execution."""
        self.logger.info(
            f"Starting async compliance evaluation for framework {framework_code.upper()} on table {table_name}"
        )
        try:
            return await asyncio.to_thread(
                self.evaluate_framework, framework_code, table_name, columns
            )
        except Exception as error:
            self.logger.error(
                f"Async compliance evaluation failed for framework {framework_code.upper()} on table {table_name}: {error}"
            )
            raise
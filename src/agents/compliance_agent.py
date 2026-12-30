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
from src.agents.ai_output_guard import max_attempts_from, run_batch_with_retries
from src.agents.ai_usage import note_usage
from src.agents.base import BaseAgent
from src.agents.prompt_guard import DATA_ONLY_RULE, REVIEW_NOTE, check_table_inputs
from src.models.llm_client import build_llm
from src.models.compliance_schemas import ColumnComplianceFinding, FrameworkBatchOutput
from src.prompts.compliance_prompts import FRAMEWORK_PROMPTS

# Worst first: when the model answers the same column twice, the stricter rating wins.
_SEVERITY_RANK = {"Critical": 0, "Serious": 1, "Needs review": 2, "Good": 3}

AI_FALLBACK_FINDING = (
    "Automated {framework} assessment could not be completed for this column after "
    "{attempts} attempt(s); it needs manual review."
)
AI_FALLBACK_RECOMMENDATION = (
    "Review this column manually against {framework} requirements, or run the scan again."
)


def _stricter(existing: ColumnComplianceFinding, new: ColumnComplianceFinding) -> ColumnComplianceFinding:
    return new if _SEVERITY_RANK.get(new.status, 9) < _SEVERITY_RANK.get(existing.status, 9) else existing


def fallback_finding(
    framework_code: str, table_name: str, column_name: str, attempts: int
) -> ColumnComplianceFinding:
    """Safe default for a column the AI could not assess: never 'Good', never dropped."""
    return ColumnComplianceFinding(
        table_name=table_name,
        column_name=column_name,
        status="Needs review",
        finding=AI_FALLBACK_FINDING.format(framework=framework_code, attempts=attempts),
        recommendation=AI_FALLBACK_RECOMMENDATION.format(framework=framework_code),
    )


def cap_for_review(finding: ColumnComplianceFinding) -> ColumnComplianceFinding:
    """A column whose inputs looked like instructions to the AI is never 'Good'."""
    if finding.status == "Good":
        finding.status = "Needs review"
    if REVIEW_NOTE not in (finding.finding or ""):
        finding.finding = f"{finding.finding or ''} {REVIEW_NOTE}".strip()
    return finding


class ComplianceAgent(BaseAgent):
    agent_name = "compliance_agent"
    """Evaluates in-scope columns against statutory framework requirements."""

    @staticmethod
    def _column_payload(col: dict[str, Any]) -> dict[str, Any]:
        raw_cat = col.get("display_classification")
        category = getattr(raw_cat, "value", str(raw_cat)).split(".")[-1]
        raw_sub = col.get("sensitive_data_type")
        subtype = (
            getattr(raw_sub, "value", str(raw_sub)).split(".")[-1]
            if raw_sub is not None
            else None
        )
        return {
            "column_name": col.get("column_name"),
            "display_classification": category,
            "sensitive_data_type": subtype,
            "structural_profile": col.get("structural_profile", {}),
            "posture_signals": col.get("posture_signals", {}),
        }

    def evaluate_framework(
        self,
        framework_code: str,
        table_name: str,
        columns: list[dict[str, Any]],
    ) -> FrameworkBatchOutput:
        """Evaluates columns for a single framework synchronously.

        Every in-scope column always gets exactly one finding: answers are
        validated against the columns asked, missing columns are asked again
        with feedback (bounded), and anything still unanswered gets a
        'Needs review' fallback finding instead of silently disappearing.
        """
        fw = framework_code.upper()
        self.logger.info(
            f"Evaluating framework {fw} for table {table_name} with {len(columns)} column(s)"
        )
        system_prompt = FRAMEWORK_PROMPTS.get(
            fw,
            f"You are a regulatory compliance auditor for {fw}. Evaluate the columns and provide findings.",
        ) + DATA_ONLY_RULE

        guard = check_table_inputs(
            table_name=table_name,
            column_names=[c.get("column_name") for c in columns],
            extra_texts=sorted({
                str(grantee)
                for c in columns
                for grantee in ((c.get("posture_signals") or {}).get("select_grantees") or [])
            }),
        )
        if guard.suspicious:
            note_usage(guard_flagged_requests=1)
            self.logger.warn(
                f"Prompt-injection check for {fw} on table {table_name}: found {guard.summary()}; "
                f"affected column(s) capped at 'Needs review'"
            )

        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(FrameworkBatchOutput)

        prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            (
                "human",
                "Evaluate the following in-scope columns for framework {framework_code} in table '{table_name}':\n"
                "{columns_payload}\n"
                "Return status, finding, and recommendation for each column.\n"
                "{feedback}"
            ),
        ])
        chain = prompt | structured_llm

        def _invoke(pending: list[dict[str, Any]], feedback: str) -> list[ColumnComplianceFinding]:
            result: FrameworkBatchOutput = chain.invoke({
                "framework_code": fw,
                "table_name": table_name,
                "columns_payload": [self._column_payload(c) for c in pending],
                "feedback": feedback,
            })
            return list(getattr(result, "evaluations", None) or [])

        outcome = run_batch_with_retries(
            columns,
            _invoke,
            item_name=lambda c: c.get("column_name"),
            answer_name=lambda f: f.column_name,
            max_attempts=max_attempts_from(self.settings),
            prefer=_stricter,
        )
        note_usage(retries=outcome.attempts - 1, fallbacks=len(outcome.unanswered))

        for err in outcome.errors:
            self.logger.warn(f"Compliance {fw} on table {table_name}: {err}")
        if outcome.ignored_names:
            self.logger.warn(
                f"Compliance {fw} on table {table_name}: ignored answers for unknown column(s) "
                f"{outcome.ignored_names}"
            )

        # One finding per input column, in input order, with names/table enforced by code.
        evaluations: list[ColumnComplianceFinding] = []
        for col in columns:
            name = str(col.get("column_name"))
            answer = outcome.answers.get(" ".join(name.split()).strip().lower())
            if answer is None:
                answer = fallback_finding(fw, table_name, name, outcome.attempts)
            else:
                answer.column_name = name
                answer.table_name = table_name
            if guard.is_column_affected(name):
                answer = cap_for_review(answer)
            evaluations.append(answer)

        if outcome.unanswered:
            self.logger.error(
                f"Compliance {fw} on table {table_name}: {len(outcome.unanswered)} column(s) could not be "
                f"assessed after {outcome.attempts} attempt(s); marked 'Needs review'"
            )
        self.logger.info(
            f"Completed framework {fw} evaluation for table {table_name}: {len(evaluations)} finding(s)"
            f" in {outcome.attempts} attempt(s)"
        )
        return FrameworkBatchOutput(framework_code=fw, evaluations=evaluations)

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

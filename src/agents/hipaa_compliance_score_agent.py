from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel
from src.agents.base import BaseAgent
from src.models.llm_client import build_llm
from src.models.schemas import ClassificationResult, HipaaFinding, HipaaScore
from src.prompts.hipaa_prompts import HIPAA_SYSTEM_PROMPT
from src.tools.hipaa_policy import normalize_hipaa_finding
from src.tools.scoring_tools import calculate_hipaa_score


class HipaaFindingBatch(BaseModel):
    findings: list[HipaaFinding]


class HipaaComplianceScoreAgent(BaseAgent):
    agent_name = "hipaa_compliance_score_agent"
    def evaluate(self, classifications: list[ClassificationResult]) -> tuple[list[HipaaFinding], HipaaScore]:
        phi_rows = [row for row in classifications if row.display_classification.value == "PHI"]
        self.logger.info(
            f"Evaluating HIPAA compliance for {len(phi_rows)} PHI column(s) out of {len(classifications)} total classification(s)"
        )
        if not phi_rows:
            score = calculate_hipaa_score([])
            self.logger.info("No PHI rows found; returning empty HIPAA findings and default score")
            return [], score

        llm = build_llm(self.settings, self.key_vault)
        structured_llm = llm.with_structured_output(HipaaFindingBatch)
        prompt = ChatPromptTemplate.from_messages([
            ("system", HIPAA_SYSTEM_PROMPT),
            ("human", "Evaluate these PHI classifications:\n{payload}"),
        ])

        try:
            batch = (prompt | structured_llm).invoke(
                {"payload": [row.model_dump(mode="json") for row in phi_rows]}
            )
        except Exception as error:
            self.logger.error(f"HIPAA compliance evaluation failed: {error}")
            raise

        findings = [
            normalize_hipaa_finding(finding, self.settings.hipaa_confidence_threshold)
            for finding in batch.findings
        ]
        score = calculate_hipaa_score(findings)
        self.logger.info(
            f"Completed HIPAA compliance evaluation: {len(findings)} finding(s) generated"
        )
        return findings, score
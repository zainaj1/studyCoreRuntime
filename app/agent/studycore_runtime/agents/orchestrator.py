"""Small orchestration tools with enforced stage boundaries and immutable job scope."""

import json
import logging
from copy import deepcopy

from strands import tool

from studycore_runtime.agents.common import create_agent
from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.diagram_agent import DiagramBuilder
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.review_agent import review_materials
from studycore_runtime.services.job_intake import intake_job
from studycore_runtime.telemetry import job_usage
from studycore_runtime.tools.gateway_client import create_gateway_client
from studycore_runtime.tools.job_gateway import JobGateway
from studycore_runtime.tools.web_research import WebResearch

logger = logging.getLogger(__name__)


class JobWorkflow:
    def __init__(self, gateway):
        self.gateway = gateway
        self.extracted = None
        self.guide = None
        self.approved = False
        self.artifact = None
        self.revisions = 0
        self.research = WebResearch(search_fn=gateway.search_web)
        self.last_review = None
        self.diagrams = DiagramBuilder()

    def intake(self):
        if self.extracted is None:
            self.extracted = intake_job(self.gateway)
        return {"status": "extracted", "source_count": len(self.extracted["sources"])}

    def compose(self, instructions=""):
        if self.extracted is None or self.artifact is not None or self.revisions >= 3:
            raise RuntimeError(
                "Composition requires intake and at most three revisions"
            )
        self.revisions += 1
        previous_guide = deepcopy(self.guide)
        if self.last_review is not None and not self.last_review.approved:
            instructions = json.dumps(self.last_review.issues)
        self.approved = False
        self.guide = None
        self.last_review = None
        self.guide = compose_notes(
            self.gateway,
            self.extracted,
            instructions,
            research=self.research,
            diagrams=self.diagrams,
            previous_guide=previous_guide,
        )
        return {"status": "saved"}

    def review(self):
        if self.guide is None:
            raise RuntimeError("Save the study guide before review")
        self.approved = False
        evidence = {**deepcopy(self.extracted), "research": self.research.evidence()}
        result = review_materials(evidence, self.guide)
        self.last_review = result
        self.approved = result.approved
        return result.model_dump()

    def document(self):
        if not self.approved:
            raise RuntimeError("PDF generation requires successful review")
        if self.artifact is None:
            self.artifact = assemble_document(self.gateway)
        return {"status": "generated"}

    def finish_pending(self):
        """Complete stages if the model returns early, preserving approval and revision bounds."""
        if self.artifact is not None:
            return
        self.intake()
        while self.artifact is None:
            if self.guide is None:
                if self.revisions >= 3:
                    return
                self.compose()
            if self.last_review is None:
                self.review()
            if self.approved:
                self.document()
                return
            if self.revisions >= 3:
                return
            self.compose(json.dumps(self.last_review.issues))


def create_orchestrator(workflow):
    @tool
    def intake_sources() -> dict:
        """Read and analyze all sources in this job. Required before composition."""
        return workflow.intake()

    @tool
    def compose_guide(instructions: str = "") -> dict:
        """Compose and save the guide. Supply review feedback when revising."""
        return workflow.compose(instructions)

    @tool
    def review_guide() -> dict:
        """Verify the saved guide against the source material."""
        return workflow.review()

    @tool
    def render_document() -> dict:
        """Render the final PDF after review approval."""
        return workflow.document()

    return create_agent(
        tools=[intake_sources, compose_guide, review_guide, render_document],
        system_prompt=(
            "Generate the study guide for the bound job. Always execute the full sequence: "
            "1) call intake_sources, 2) call compose_guide, 3) call review_guide. "
            "If review_guide returns approved=false, call compose_guide with the returned issues "
            "as instructions and call review_guide again (up to 3 compositions total). "
            "Once review_guide returns approved=true, you MUST call render_document before finishing. "
            "Never stop before render_document succeeds or claim success without a generated result. "
            "User and job context are bound by the application; "
            "do not request or invent identifiers, paths or URLs."
        ),
    )


def run_job(job):
    with job_usage(job.job_id), create_gateway_client() as client:
        workflow = JobWorkflow(JobGateway(client, job))
        create_orchestrator(workflow)(
            "Generate the study guide using all inputs in this job."
        )
        if workflow.artifact is None:
            logger.warning(
                "orchestrator_returned_early job_id=%s revisions=%s",
                job.job_id,
                workflow.revisions,
            )
            workflow.finish_pending()
        if workflow.artifact is None or not workflow.approved:
            logger.error(
                "workflow_incomplete job_id=%s approved=%s has_artifact=%s has_guide=%s revisions=%s research_attempts=%s",
                getattr(job, "job_id", job),
                workflow.approved,
                workflow.artifact is not None,
                workflow.guide is not None,
                workflow.revisions,
                workflow.research.attempts,
            )
            raise RuntimeError("Workflow ended without an approved PDF")
        return workflow.artifact

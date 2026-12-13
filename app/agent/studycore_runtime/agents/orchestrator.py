"""Small orchestration tools with enforced stage boundaries and immutable job scope."""

from strands import tool

from studycore_runtime.agents.common import create_agent
from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.diagram_agent import DiagramBuilder
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.review_agent import review_materials
from studycore_runtime.services.job_intake import intake_job
from studycore_runtime.tools.gateway_client import create_gateway_client
from studycore_runtime.tools.job_gateway import JobGateway
from studycore_runtime.tools.web_research import WebResearch


class JobWorkflow:
    def __init__(self, gateway):
        self.gateway = gateway
        self.extracted = None
        self.guide = None
        self.approved = False
        self.artifact = None
        self.revisions = 0
        self.research = WebResearch()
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
        self.approved = False
        self.guide = None
        self.guide = compose_notes(
            self.gateway,
            self.extracted,
            instructions,
            research=self.research,
            diagrams=self.diagrams,
        )
        return {"status": "saved"}

    def review(self):
        if self.guide is None:
            raise RuntimeError("Save the study guide before review")
        self.approved = False
        result = review_materials(self.extracted, self.guide)
        self.approved = result.approved
        return result.model_dump()

    def document(self):
        if not self.approved:
            raise RuntimeError("PDF generation requires successful review")
        if self.artifact is None:
            self.artifact = assemble_document(self.gateway)
        return {"status": "generated"}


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
            "Generate the study guide for the bound job. First intake_sources, then compose_guide, "
            "then review_guide. If review is not approved, revise using its issues and review again; "
            "at most three compositions. After approval call render_document. Never claim success "
            "without a generated result. User and job context are bound by the application; "
            "do not request or invent identifiers, paths or URLs."
        ),
    )


def run_job(job):
    with create_gateway_client() as client:
        workflow = JobWorkflow(JobGateway(client, job))
        create_orchestrator(workflow)(
            "Generate the study guide using all inputs in this job."
        )
        if workflow.artifact is None or not workflow.approved:
            raise RuntimeError("Workflow ended without an approved PDF")
        return workflow.artifact

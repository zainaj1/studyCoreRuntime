"""Generate one study guide: intake, plan, research, write, verify, then render. Code decides every step."""

import json
import logging
from contextlib import contextmanager

from strands.types.exceptions import MaxTokensReachedException, StructuredOutputException

from studycore_runtime.agents.common import warn_about_retired_settings
from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.diagram_agent import DiagramBuilder
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.review_agent import review_materials
from studycore_runtime.models.extraction import Extraction
from studycore_runtime.models.ledger import LessonPlan
from studycore_runtime.models.stages import (
    Draft,
    PdfArtifact,
    Review,
    StageOutputError,
)
from studycore_runtime.services.job_intake import intake_job
from studycore_runtime.stages.plan import plan_lesson
from studycore_runtime.stages.research import Research, research_gaps
from studycore_runtime.telemetry import job_usage
from studycore_runtime.tools.gateway_client import create_gateway_client
from studycore_runtime.tools.job_gateway import JobGateway
from studycore_runtime.tools.web_research import WebResearch

logger = logging.getLogger(__name__)

MAX_DRAFTS = 3  # The first draft and two rewrites.
MAX_VERDICT_ATTEMPTS = 2
# The model answered, but not usably. Every other error ends the job.
UNUSABLE_OUTPUT = (StageOutputError, StructuredOutputException, MaxTokensReachedException)


def intake(gateway) -> Extraction:
    return intake_job(gateway)


def save(gateway, artifact_type, content):
    receipt = gateway.call("save_artifact", artifact_type=artifact_type, content=content)
    if receipt.get("status") != "saved":
        raise RuntimeError(f"The {artifact_type} artifact was not saved")


def plan(gateway, extraction: Extraction) -> LessonPlan:
    lesson = plan_lesson(extraction)
    save(gateway, "plan", lesson.model_dump())
    return lesson


def research(gateway, lesson: LessonPlan, extraction: Extraction, web) -> Research:
    result = research_gaps(lesson, extraction, web)
    if lesson.gaps:
        save(gateway, "research", {"searches": web.evidence(), **result.model_dump(exclude={"plan"})})
        save(gateway, "plan", result.plan.model_dump())
    return result


def write(
    gateway, lesson: Research, extraction: Extraction, diagrams,
    previous: Draft | None, review: Review | None,
) -> Draft:
    guide = compose_notes(
        gateway,
        {**extraction.model_dump(), "lesson_plan": lesson.model_dump(mode="json")},
        json.dumps(review.issues) if review else "",
        diagrams=diagrams,
        previous_guide=previous.guide if previous else None,
    )
    return Draft(guide=guide)


def verify(lesson: Research, extraction: Extraction, draft: Draft) -> Review:
    evidence = {
        **extraction.model_dump(),
        "lesson_plan": lesson.model_dump(),
    }
    return review_materials(evidence, draft.guide)


def render(gateway, review: Review) -> PdfArtifact:
    if not review.approved:
        raise RuntimeError("PDF generation requires successful review")
    return PdfArtifact.model_validate(assemble_document(gateway))


@contextmanager
def stage(name, job_id):
    """Name the stage that ended a job, without logging source material."""
    try:
        yield
    except Exception as exc:
        logger.error(
            "stage_failed job_id=%s stage=%s error_type=%s", job_id, name, type(exc).__name__
        )
        raise


def attempt(name, job_id, run):
    """Return the stage's output, or None when the model gave nothing usable."""
    with stage(name, job_id):
        try:
            return run()
        except UNUSABLE_OUTPUT as exc:
            logger.warning(
                "stage_output_unusable job_id=%s stage=%s error_type=%s",
                job_id, name, type(exc).__name__,
            )
            return None


def run_pipeline(gateway, job_id) -> PdfArtifact:
    with stage("intake", job_id):
        extraction = intake(gateway)
    with stage("plan", job_id):
        lesson = plan(gateway, extraction)
    web = WebResearch(search_fn=gateway.search_web)
    with stage("research", job_id):
        lesson = research(gateway, lesson, extraction, web)
    diagrams = DiagramBuilder()
    draft = review = None
    for _ in range(MAX_DRAFTS):
        written = attempt(
            "write", job_id,
            lambda: write(gateway, lesson, extraction, diagrams, draft, review),
        )
        if written is None:
            continue
        draft, verdict = written, None
        for _ in range(MAX_VERDICT_ATTEMPTS):
            verdict = attempt("verify", job_id, lambda: verify(lesson, extraction, draft))
            if verdict is not None:
                break
        if verdict is None:
            break  # An unverified guide is never rendered, and there are no issues to fix.
        review = verdict
        if review.approved:
            with stage("render", job_id):
                return render(gateway, review)
    logger.error(
        "workflow_incomplete job_id=%s has_draft=%s has_verdict=%s open_issues=%s "
        "research_attempts=%s",
        job_id, draft is not None, review is not None,
        len(review.issues) if review else 0, web.attempts,
    )
    raise RuntimeError("Workflow ended without an approved PDF")


def run_job(job) -> dict:
    warn_about_retired_settings()
    with job_usage(job.job_id), create_gateway_client() as client:
        return run_pipeline(JobGateway(client, job), job.job_id).model_dump()

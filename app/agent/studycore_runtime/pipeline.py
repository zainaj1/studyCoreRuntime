"""Generate one study guide. Code decides every step; models only fill in typed answers.

intake -> plan -> research -> figures -> write -> verify -> overview -> render
"""

import logging
from contextlib import contextmanager

from studycore_runtime.agents.common import warn_about_retired_settings
from studycore_runtime.models.ledger import losing_claims
from studycore_runtime.models.stages import PdfArtifact
from studycore_runtime.notes.guide import cited_claims
from studycore_runtime.services.job_intake import intake_job
from studycore_runtime.services.parallel import run_parallel
from studycore_runtime.stages.assemble import assemble_guide
from studycore_runtime.stages.figures import clean_figures
from studycore_runtime.stages.plan import plan_lesson
from studycore_runtime.stages.render import render_guide, save
from studycore_runtime.stages.research import Research, research_gaps
from studycore_runtime.stages.verify import verified_overview, verified_section
from studycore_runtime.stages.write import make_briefs, write_section
from studycore_runtime.telemetry import job_usage
from studycore_runtime.tools.gateway_client import create_gateway_client
from studycore_runtime.tools.job_gateway import JobGateway
from studycore_runtime.tools.web_research import WebResearch

logger = logging.getLogger(__name__)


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


def research(gateway, plan, extraction) -> Research:
    web = WebResearch(search_fn=gateway.search_web)
    result = research_gaps(plan, extraction, web)
    if plan.gaps:
        save(gateway, "research", {"searches": web.evidence(), **result.model_dump(exclude={"plan"})})
        save(gateway, "plan", result.plan.model_dump())
    return result


def write_sections(briefs, scope, titles):
    """The first call stores the shared instructions in the prompt cache for all the others."""
    first = write_section(briefs[0], scope, titles)
    return [first, *run_parallel(lambda brief: write_section(brief, scope, titles), briefs[1:])]


def run_pipeline(gateway, job_id) -> PdfArtifact:
    with stage("intake", job_id):
        extraction = intake_job(gateway)
    with stage("plan", job_id):
        plan = plan_lesson(extraction)
        save(gateway, "plan", plan.model_dump())
    with stage("research", job_id):
        lesson = research(gateway, plan, extraction)
    with stage("figures", job_id):
        photos = clean_figures(gateway, lesson.plan, extraction)
    scope, titles = lesson.plan.scope, [section.title for section in lesson.plan.sections]
    briefs = make_briefs(lesson, extraction, photos)
    with stage("write", job_id):
        drafts = write_sections(briefs, scope, titles)
    # Everything after this line comes from a verifier that approved it, or from code.
    with stage("verify", job_id):
        sections = run_parallel(
            lambda pair: verified_section(pair[0], scope, titles, pair[1]),
            zip(briefs, drafts, strict=True),
        )
    with stage("overview", job_id):
        usable = cited_claims(sections) - losing_claims(lesson.plan)
        claims = {claim.id: claim.text for claim in lesson.plan.claims if claim.id in usable}
        overview = verified_overview(scope, titles, sections, claims)
    with stage("render", job_id):
        return render_guide(gateway, assemble_guide(lesson, extraction, sections, overview))


def run_job(job) -> dict:
    warn_about_retired_settings()
    with job_usage(job.job_id), create_gateway_client() as client:
        return run_pipeline(JobGateway(client, job), job.job_id).model_dump()

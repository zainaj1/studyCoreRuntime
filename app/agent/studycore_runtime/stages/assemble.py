"""Join verified parts into one guide. Titles, dates, sources and IDs come from code."""

from datetime import UTC, datetime

from studycore_runtime.notes.guide import SCHEMA_VERSION, StudyGuideV2, cited_claims


def assemble_guide(research, extraction, sections, overview) -> dict:
    plan = research.plan
    content = {
        "schema_version": SCHEMA_VERSION,
        "title": plan.title,
        "course": plan.course,
        "date": f"{datetime.now(UTC):%b %-d, %Y}",
        **overview,
        "sections": [
            {"id": outline.id, "title": outline.title, **section}
            for outline, section in zip(plan.sections, sections, strict=True)
        ],
    }
    used = cited_claims(content)
    index = {claim.id: claim.sources for claim in plan.claims if claim.id in used}
    shown = {key for keys in index.values() for key in keys} | {
        block["figure_id"].split(".")[0]
        for section in sections for block in section["blocks"] if block["type"] == "slide_figure"
    }
    sources = [
        {"key": page.key, "kind": page.kind, "label": page.label}
        for page in extraction.sources
    ] + [{"key": web.key, "kind": "web", "label": web.url} for web in research.web_sources]
    content |= {"claims_index": index, "sources": [s for s in sources if s["key"] in shown]}
    return StudyGuideV2.model_validate(content).model_dump(mode="json", exclude_none=True)

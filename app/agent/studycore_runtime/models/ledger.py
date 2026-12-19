"""The lesson plan: every fact the guide may state, with the sources that support it."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from studycore_runtime.models.extraction import Evidence, SourceKind

MAX_GAPS = 4  # Matches the job's web search budget.
PRECEDENCE: tuple[SourceKind, ...] = ("slide", "notes", "document", "web")

VisualKind = Literal[
    "process_flow", "cycle", "input_output", "comparison", "hierarchy", "timeline",
    "labeled_structure", "venn", "bar_chart", "line_chart", "concept_map",
]
ClaimId = Annotated[str, StringConstraints(pattern=r"^[cw][0-9]{1,3}$")]
SectionId = Annotated[str, StringConstraints(pattern=r"^sec[0-9]{1,2}$")]


class Claim(Evidence):
    id: ClaimId = Field(description='"c1", "c2", …')
    text: str = Field(min_length=1, max_length=400, description="One atomic, checkable statement")
    sources: list[str] = Field(min_length=1, max_length=10, description='Page keys, e.g. ["S2"]')
    source_kind: SourceKind = Field(description="Highest-ranking kind among the sources")
    topic: SectionId = Field(description="Section this claim belongs to")


class Conflict(Evidence):
    claim_ids: list[ClaimId] = Field(min_length=2, max_length=6)
    description: str = Field(min_length=1, max_length=400)
    resolution: Literal["slides_win", "notes_win", "unresolved"]


class Gap(Evidence):
    id: Annotated[str, StringConstraints(pattern=r"^g[0-9]$")] = Field(description='"g1", "g2", …')
    question: str = Field(min_length=8, max_length=200)
    section_id: SectionId
    why_needed: str = Field(max_length=300)


class OutlineSection(Evidence):
    id: SectionId = Field(description='"sec1", "sec2", …')
    title: str = Field(min_length=1, max_length=60)
    goal: str = Field(max_length=300)
    claim_ids: list[ClaimId] = Field(max_length=60)
    suggested_visuals: list[VisualKind] = Field(default_factory=list, max_length=3)
    figure_ids: list[str] = Field(
        default_factory=list, max_length=6, description='Source figures to use, e.g. "S2.1"'
    )


class LessonPlan(Evidence):
    title: str = Field(min_length=1, max_length=80)
    course: str | None = Field(default=None, max_length=80)
    scope: str = Field(min_length=1, max_length=400)
    sections: list[OutlineSection] = Field(min_length=1, max_length=8)
    claims: list[Claim] = Field(min_length=1, max_length=162)  # 150 planned, 12 from the web
    conflicts: list[Conflict] = Field(default_factory=list, max_length=12)
    gaps: list[Gap] = Field(default_factory=list, max_length=MAX_GAPS)


def figures_by_id(extraction):
    """Name each extracted figure after its page: the first figure on S2 is S2.1."""
    return {
        f"{page.key}.{number}": (page, figure)
        for page in extraction.sources
        for number, figure in enumerate(page.figures, 1)
    }


def repeated(ids):
    return sorted({item for item in ids if ids.count(item) > 1})


def losing_claims(plan):
    """Claims a conflict overruled. The guide may show them only as a conflict."""
    claims, losers = {claim.id: claim for claim in plan.claims}, set()
    for conflict in plan.conflicts:
        winner = {"slides_win": "slide", "notes_win": "notes"}.get(conflict.resolution)
        losers |= {
            i for i in conflict.claim_ids
            if winner is None or claims[i].source_kind != winner
        }
    return losers


def plan_problems(plan, extraction):
    """Everything wrong with a plan, phrased so the model can correct it."""
    pages = {page.key for page in extraction.sources}
    figures = figures_by_id(extraction)
    claims = {claim.id: claim for claim in plan.claims}
    sections = {section.id for section in plan.sections}
    problems = []
    for name, items in (("claim", plan.claims), ("section", plan.sections), ("gap", plan.gaps)):
        problems += [f"Duplicate {name} ID {i}" for i in repeated([item.id for item in items])]
    for claim in plan.claims:
        problems += [f"{claim.id} cites unknown source {k}" for k in claim.sources if k not in pages]
        if claim.topic not in sections:
            problems.append(f"{claim.id} belongs to unknown section {claim.topic}")
    for section in plan.sections:
        problems += [f"{section.id} uses unknown claim {i}" for i in section.claim_ids if i not in claims]
        problems += [f"{section.id} uses unknown figure {i}" for i in section.figure_ids if i not in figures]
        if not section.claim_ids:
            problems.append(f"{section.id} has no claims")
    for gap in plan.gaps:
        if gap.section_id not in sections:
            problems.append(f"{gap.id} belongs to unknown section {gap.section_id}")
    for conflict in plan.conflicts:
        name = " and ".join(conflict.claim_ids)
        unknown = [i for i in conflict.claim_ids if i not in claims]
        if unknown or repeated(conflict.claim_ids):
            problems.append(f"The conflict between {name} needs two or more different, known claims")
            continue
        kinds = {claims[i].source_kind for i in conflict.claim_ids}
        allowed = {"unresolved"} if len(kinds) == 1 or not kinds & {"slide", "notes"} else (
            {"slides_win"} if "slide" in kinds else {"notes_win"}
        )
        if conflict.resolution not in allowed:
            problems.append(f"The conflict between {name} must be {' or '.join(sorted(allowed))}")
    return problems


def normalize_plan(plan, extraction):
    """Set what code knows better than the model: source kinds and section membership."""
    kinds = {page.key: page.kind for page in extraction.sources}
    claims = []
    for claim in plan.claims:
        known = [kinds[key] for key in claim.sources if key in kinds]
        best = min(known, key=PRECEDENCE.index, default=claim.source_kind)
        claims.append(claim.model_copy(update={"source_kind": best}))
    sections = []
    for section in plan.sections:
        members = [claim.id for claim in claims if claim.topic == section.id]
        ids = list(dict.fromkeys([*section.claim_ids, *members]))
        sections.append(section.model_copy(update={"claim_ids": ids}))
    return plan.model_copy(update={"claims": claims, "sections": sections})


def pages_without_claims(plan, extraction):
    cited = {key for claim in plan.claims for key in claim.sources}
    return [p.key for p in extraction.sources if len(p.text) > 80 and p.key not in cited]

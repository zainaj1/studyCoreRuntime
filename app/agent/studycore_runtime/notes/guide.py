"""Study-guide format v2. Text is plain, except **key term**, x_{2} and x^{2}."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .visuals.catalog import Icon
from .visuals.specs import VisualSpec

SCHEMA_VERSION = "2.0"


def Text(limit):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)]


Line = Text(400)
ClaimId = Annotated[str, StringConstraints(pattern=r"^[cw][0-9]{1,3}$")]
SourceKey = Annotated[str, StringConstraints(pattern=r"^[SNDW][0-9]{1,3}$")]
FigureId = Annotated[str, StringConstraints(pattern=r"^[SND][0-9]{1,3}\.[1-8]$")]
Claims = Annotated[list[ClaimId], Field(max_length=12)]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class CitedText(Part):
    text: Line
    claims: Claims


class Subheading(Part):
    type: Literal["subheading"]
    text: Text(80)


class Bullet(Part):
    kind: Literal["fact", "result", "question", "exam", "example"]
    text: Line
    claims: Claims
    level: int = Field(default=1, ge=1, le=3)


class Bullets(Part):
    type: Literal["bullets"]
    items: list[Bullet] = Field(min_length=1, max_length=10)


class Definition(Part):
    type: Literal["definition"]
    term: Text(60)
    definition: Line
    claims: Claims
    example: Text(200) | None = None


class Callout(Part):
    type: Literal["callout"]
    variant: Literal["tip", "memory", "side_note", "warning", "check_with_prof"]
    text: Line
    claims: Claims = Field(default_factory=list)
    title: Text(60) | None = None


class CalloutRow(Part):
    type: Literal["callout_row"]
    callouts: list[Callout] = Field(min_length=2, max_length=2)


class TableRow(Part):
    label: Text(60)
    cells: list[Text(160)] = Field(min_length=2, max_length=4)
    claims: Claims


class ComparisonTable(Part):
    """`columns` names the cells only. The row labels have no column heading."""

    type: Literal["comparison_table"]
    columns: list[Text(40)] = Field(min_length=2, max_length=4)
    rows: list[TableRow] = Field(min_length=1, max_length=8)
    caption: Text(120) | None = None

    @model_validator(mode="after")
    def rows_match_columns(self):
        if any(len(row.cells) != len(self.columns) for row in self.rows):
            raise ValueError("Every row needs one cell per column")
        return self


class Steps(Part):
    type: Literal["steps"]
    steps: list[CitedText] = Field(min_length=2, max_length=10)


class Formula(Part):
    type: Literal["formula"]
    expression: Text(160)
    claims: Claims
    label: Text(80) | None = None


class Visual(Part):
    type: Literal["visual"]
    spec: VisualSpec
    caption: Text(120)
    claims: Claims


class SlideFigure(Part):
    """A cleaned crop of a source figure that cannot reasonably be redrawn."""

    type: Literal["slide_figure"]
    figure_id: FigureId
    caption: Text(120)
    alt: Text(240)
    claims: Claims
    size: Literal["half", "full"] = "half"


class Takeaways(Part):
    type: Literal["takeaways"]
    items: list[CitedText] = Field(min_length=1, max_length=5)


Block = Annotated[
    Subheading | Bullets | Definition | Callout | CalloutRow | ComparisonTable | Steps | Formula
    | Visual | SlideFigure | Takeaways,
    Field(discriminator="type"),
]  # fmt: skip


class SectionContent(Part):
    """What the writer returns for one section."""

    icon: Icon
    summary: Text(160)
    cue_questions: list[Text(120)] = Field(min_length=2, max_length=3)
    blocks: list[Block] = Field(min_length=1, max_length=20)


class Section(SectionContent):
    id: Annotated[str, StringConstraints(pattern=r"^sec[0-9]{1,2}$")]
    title: Text(60)


class QuizItem(Part):
    question: Text(200)
    answer: Text(300)
    claims: Claims


class Closing(Part):
    """Opening or closing text: up to about three sentences."""

    text: Text(600)
    claims: Claims


class Overview(Part):
    """What the writer returns once every section is finished."""

    subtitle: Text(90)
    tldr: Closing
    summary: Closing
    self_quiz: list[QuizItem] = Field(min_length=2, max_length=6)


class Source(Part):
    key: SourceKey
    kind: Literal["slide", "notes", "document", "web"]
    label: Text(2048)


class StudyGuideV2(Overview):
    schema_version: Literal["2.0"]
    title: Text(80)
    course: Text(80) | None = None
    date: Text(30) | None = None
    sections: list[Section] = Field(min_length=1, max_length=8)
    sources: list[Source] = Field(min_length=1, max_length=112)
    claims_index: dict[ClaimId, list[SourceKey]]

    @model_validator(mode="after")
    def references_resolve(self):
        keys = [source.key for source in self.sources]
        if len(set(keys)) != len(keys):
            raise ValueError("Source keys must be unique")
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("Section IDs must be unique")
        if any(not used or not set(used) <= set(keys) for used in self.claims_index.values()):
            raise ValueError("Every claim needs known sources")
        shown = {
            block.figure_id.split(".")[0]
            for section in self.sections
            for block in section.blocks
            if block.type == "slide_figure"
        }
        if not shown <= set(keys):
            raise ValueError("Every slide figure's page must be listed as a source")
        if cited_claims(self.model_dump()) - self.claims_index.keys():
            raise ValueError("Every cited claim must be in the claims index")
        return self


def cited_claims(value):
    """Every claim ID used anywhere inside dumped guide content."""
    if isinstance(value, dict):
        found = set(value["claims"]) if isinstance(value.get("claims"), list) else set()
        return found.union(*(cited_claims(v) for k, v in value.items() if k != "claims_index"))
    if isinstance(value, list):
        return set().union(*map(cited_claims, value))
    return set()

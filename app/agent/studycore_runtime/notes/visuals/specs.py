"""What a writer may ask the visual library to draw: typed data, never markup.

Limits keep every accepted spec drawable. Layout still has the final say and may refuse one.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .catalog import ILLUSTRATION_PARTS, Illustration

# Colour says what something is. Every visual uses at most three of these besides neutral.
Role = Literal["main", "input", "output", "energy", "warning", "neutral"]
MAX_ROLES = 3


def Label(limit):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)]


NodeId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,15}$")]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)


def check_roles(items):
    if len({item.role for item in items} - {"neutral"}) > MAX_ROLES:
        raise ValueError(f"Use at most {MAX_ROLES} colour roles")


class FlowStep(Part):
    label: Label(40)
    sublabel: Label(70) | None = None
    role: Role = "main"
    arrow: Label(30) | None = Field(default=None, description="Text on the arrow to the next step")


class ProcessFlow(Part):
    """Ordered steps."""

    kind: Literal["process_flow"]
    steps: list[FlowStep] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def roles(self):
        check_roles(self.steps)
        return self


class CycleStage(Part):
    label: Label(32)
    role: Role = "main"


class Cycle(Part):
    """A loop: the last stage leads back to the first."""

    kind: Literal["cycle"]
    stages: list[CycleStage] = Field(min_length=3, max_length=8)
    center: Label(24) | None = None

    @model_validator(mode="after")
    def roles(self):
        check_roles(self.stages)
        return self


class InputOutput(Part):
    """What goes into a process and what comes out."""

    kind: Literal["input_output"]
    inputs: list[Label(24)] = Field(min_length=1, max_length=5)
    process: Label(32)
    outputs: list[Label(24)] = Field(min_length=1, max_length=5)
    illustration: Illustration | None = None


class Comparison(Part):
    """Two things side by side, and what they share."""

    kind: Literal["comparison"]
    left_title: Label(30)
    left: list[Label(70)] = Field(min_length=1, max_length=5)
    right_title: Label(30)
    right: list[Label(70)] = Field(min_length=1, max_length=5)
    shared: list[Label(70)] = Field(default_factory=list, max_length=3)


class Branch(Part):
    label: Label(28)
    children: list[Label(32)] = Field(default_factory=list, max_length=5)


class Hierarchy(Part):
    """Types, classes or parts under one heading."""

    kind: Literal["hierarchy"]
    root: Label(32)
    branches: list[Branch] = Field(min_length=2, max_length=4)


class Event(Part):
    date: Label(18)
    label: Label(90)


class Timeline(Part):
    """Dated events, in order."""

    kind: Literal["timeline"]
    events: list[Event] = Field(min_length=2, max_length=8)


class PartLabel(Part):
    part: str = Field(max_length=20)
    text: Label(60)


class LabeledStructure(Part):
    """Parts of a thing, pointed out on an illustration."""

    kind: Literal["labeled_structure"]
    illustration: Illustration
    labels: list[PartLabel] = Field(min_length=2, max_length=5)

    @model_validator(mode="after")
    def parts_exist(self):
        parts = [label.part for label in self.labels]
        known = ILLUSTRATION_PARTS[self.illustration]
        if len(set(parts)) != len(parts) or not set(parts) <= set(known):
            raise ValueError(f"Use each {self.illustration} part once: {', '.join(known)}")
        return self


class VennSet(Part):
    label: Label(24)
    items: list[Label(36)] = Field(default_factory=list, max_length=3)


class VennOverlap(Part):
    sets: list[int] = Field(min_length=2, max_length=3, description="Positions of the sets, from 0")
    items: list[Label(60)] = Field(min_length=1, max_length=3)


class Venn(Part):
    """What two or three sets have in common."""

    kind: Literal["venn"]
    sets: list[VennSet] = Field(min_length=2, max_length=3)
    overlaps: list[VennOverlap] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def regions_exist(self):
        regions = [tuple(sorted(overlap.sets)) for overlap in self.overlaps]
        if len(set(regions)) != len(regions) or any(
            len(set(region)) != len(region) or not 0 <= region[0] <= region[-1] < len(self.sets)
            for region in regions
        ):
            raise ValueError("Each overlap needs different, existing sets and may appear once")
        return self


class ChartPoint(Part):
    label: Label(18)
    value: float = Field(ge=-1e12, le=1e12)


class Chart(Part):
    points: list[ChartPoint] = Field(min_length=2, max_length=10)
    y_label: Label(40)
    unit: Label(16)
    x_label: Label(40) | None = None


class BarChart(Chart):
    """Measured amounts by category."""

    kind: Literal["bar_chart"]


class LineChart(Chart):
    """A measured amount as something changes."""

    kind: Literal["line_chart"]


class MapNode(Part):
    id: NodeId
    label: Label(32)
    role: Role = "main"


class MapEdge(Part):
    source: NodeId
    target: NodeId
    label: Label(40)


class ConceptMap(Part):
    """Ideas and how they relate."""

    kind: Literal["concept_map"]
    nodes: list[MapNode] = Field(min_length=3, max_length=8)
    edges: list[MapEdge] = Field(min_length=2, max_length=10)

    @model_validator(mode="after")
    def edges_link_nodes(self):
        ids = {node.id for node in self.nodes}
        pairs = [frozenset((edge.source, edge.target)) for edge in self.edges]
        if len(ids) != len(self.nodes) or any(len(pair) != 2 or not pair <= ids for pair in pairs):
            raise ValueError("Edges must link two different, existing nodes with unique IDs")
        if len(set(pairs)) != len(pairs) or ids - set().union(*pairs):
            raise ValueError("Link each pair once and leave no node unlinked")
        check_roles(self.nodes)
        return self


VisualSpec = Annotated[
    ProcessFlow | Cycle | InputOutput | Comparison | Hierarchy | Timeline | LabeledStructure
    | Venn | BarChart | LineChart | ConceptMap,
    Field(discriminator="kind"),
]  # fmt: skip

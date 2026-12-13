"""Bounded vector diagrams: data only, never executable drawing code or slide images."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DiagramPart(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class DiagramNode(DiagramPart):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
    label: str = Field(min_length=1, max_length=60)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class DiagramEdge(DiagramPart):
    source: str
    target: str
    label: str = Field(default="", max_length=40)


class ChartValue(DiagramPart):
    label: str = Field(min_length=1, max_length=30)
    value: float = Field(ge=-1e12, le=1e12)


class Diagram(DiagramPart):
    kind: Literal["flowchart", "bar", "line"]
    title: str = Field(min_length=1, max_length=120)
    caption: str = Field(min_length=1, max_length=1000)
    source_ids: list[str] = Field(min_length=1, max_length=30)
    nodes: list[DiagramNode] = Field(default_factory=list, max_length=12)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=20)
    values: list[ChartValue] = Field(default_factory=list, max_length=12)
    y_label: str = Field(default="", max_length=60)

    @model_validator(mode="after")
    def valid_structure(self):
        if self.kind == "flowchart":
            ids = {node.id for node in self.nodes}
            if not ids or len(ids) != len(self.nodes) or self.values:
                raise ValueError("A flowchart requires unique nodes and no chart values")
            if any(
                e.source not in ids or e.target not in ids or e.source == e.target
                for e in self.edges
            ):
                raise ValueError("Edges must link distinct existing nodes")
        elif not self.values or self.nodes or self.edges or not self.y_label:
            raise ValueError("Charts require values and a labeled axis, without nodes or edges")
        return self

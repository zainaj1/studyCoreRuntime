from pydantic import BaseModel


class Concept(BaseModel):
    name: str
    explanation: str
    source_ids: list[str]
    requires_research: bool


class ExtractedContent(BaseModel):
    concepts: list[Concept]
    knowledge_gaps: list[str]
    suggested_visuals: list[str]
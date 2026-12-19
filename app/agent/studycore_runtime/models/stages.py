"""Typed inputs and outputs of the pipeline stages."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StageOutputError(RuntimeError):
    """A model finished without usable output. The pipeline may spend another attempt."""


class StageModel(BaseModel):
    # Validation errors reach the logs; they must not quote source material.
    model_config = ConfigDict(hide_input_in_errors=True)


class Extraction(StageModel):
    sources: list[dict[str, Any]] = Field(min_length=1)


class Draft(StageModel):
    guide: dict[str, Any]


class Review(StageModel):
    approved: bool
    issues: list[str] = Field(default_factory=list, max_length=20)


class PdfArtifact(StageModel):
    job_id: str
    artifact_key: str
    status: Literal["generated"]
    content_type: Literal["application/pdf"]
    size_bytes: int = Field(gt=0)

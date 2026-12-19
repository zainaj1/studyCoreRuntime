"""What intake reads from each uploaded page. The plan stage works only from this."""

import json
from typing import Literal, get_origin

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceKind = Literal["slide", "notes", "document", "web"]
# A page's kind decides its source key, such as S1 or N1, and its precedence.
KEY_LETTERS = {"slide": "S", "notes": "N", "document": "D", "web": "W"}


class Evidence(BaseModel):
    # Validation errors reach the logs; they must not quote source material.
    model_config = ConfigDict(hide_input_in_errors=True)

    @model_validator(mode="before")
    @classmethod
    def repair_lists(cls, data):
        """Models sometimes send null for an empty list, or a list as a JSON string."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for name, field in cls.model_fields.items():
            if name not in data or get_origin(field.annotation) is not list:
                continue
            value = data[name]
            if value is None:
                data[name] = []
            elif isinstance(value, str) and value.lstrip().startswith("["):
                try:
                    data[name] = json.loads(value, strict=False)
                except ValueError:
                    pass  # Validation reports it.
        return data


class Box(Evidence):
    """Fractions of the upright page image: left, top, right, bottom."""

    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def has_area(self):
        if self.right <= self.left or self.bottom <= self.top:
            raise ValueError("A box needs a positive width and height")
        return self


class Figure(Evidence):
    kind: Literal["diagram", "chart", "table", "photo", "illustration"]
    box: Box
    description: str = Field(
        max_length=2000,
        description="Enough to redraw it: every label, arrow and its direction, axis, unit, value",
    )


class PageReading(Evidence):
    """One page as the model reports it."""

    page: int = Field(ge=1, description="Number given to this page in the request")
    kind: Literal["slide", "notes", "document"] = Field(
        description="slide: lecture slide or a photo of one; notes: the student's own writing; "
        "document: textbook, handout or article"
    )
    text: str = Field(max_length=12000, description="All readable text, in reading order")
    figures: list[Figure] = Field(default_factory=list, max_length=8)
    quality: list[Literal["blur", "glare", "skew", "dark", "cut_off"]] = Field(
        default_factory=list, max_length=5
    )
    unreadable: list[str] = Field(
        default_factory=list, max_length=8, description="Parts that cannot be read, never guessed"
    )


class PageBatch(Evidence):
    pages: list[PageReading] = Field(min_length=1)


class SourcePage(Evidence):
    """A page with its provenance, which only our code assigns."""

    key: str = ""
    source_id: str
    file_name: str
    page: int = 1
    page_count: int = 1
    kind: SourceKind
    text: str
    figures: list[Figure] = Field(default_factory=list)
    quality: list[str] = Field(default_factory=list)
    unreadable: list[str] = Field(default_factory=list)

    @property
    def label(self):
        return f"{self.file_name}, p.{self.page}" if self.page_count > 1 else self.file_name


class Extraction(Evidence):
    sources: list[SourcePage] = Field(min_length=1)


def assign_keys(pages):
    """Number pages within each kind, in upload and page order: S1, S2, N1."""
    counts = dict.fromkeys(KEY_LETTERS, 0)
    keyed = []
    for page in pages:
        counts[page.kind] += 1
        key = f"{KEY_LETTERS[page.kind]}{counts[page.kind]}"
        keyed.append(page.model_copy(update={"key": key}))
    return keyed

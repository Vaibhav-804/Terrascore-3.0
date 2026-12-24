from enum import StrEnum
from typing import Literal, TypedDict

from pydantic import BaseModel, Field, model_validator

ND = "ND"


class NdReason(StrEnum):
    NOT_FOUND = "not_found"
    KEYWORD_HIT = "keyword_hit"
    UNCERTAIN = "uncertain"
    SOURCE_NOT_CHECKED = "source_not_checked"


class FieldSpec(BaseModel):
    """One output column. Evidence, excerpt and comment columns are shared by a whole block."""

    column_key: str = Field(min_length=1)
    label: str
    block: str = Field(min_length=1)
    kind: Literal["value", "evidence", "excerpt", "comment"]


class Fact(BaseModel):
    id: int | None = None
    client_id: str = Field(min_length=1)
    run_id: int
    source_id: int
    name: str = Field(min_length=1)
    payload: dict
    location: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)
    verified: bool
    reject_reason: str | None = None

    @model_validator(mode="after")
    def _reject_reason_matches_verified(self) -> "Fact":
        if not self.verified and not self.reject_reason:
            raise ValueError("an unverified fact needs a reject_reason")
        if self.verified and self.reject_reason is not None:
            raise ValueError("a verified fact must not have a reject_reason")
        return self


class Answer(BaseModel):
    id: int | None = None
    client_id: str = Field(min_length=1)
    run_id: int
    column_key: str = Field(min_length=1)
    value: str
    comment: str = ""
    rule_trace: str = Field(min_length=1)
    nd_reason: NdReason | None = None
    flags: list[str] = Field(default_factory=list)
    fact_ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def _nd_reason_rules(self) -> "Answer":
        if self.value == ND and self.nd_reason is None:
            raise ValueError("an ND answer needs an nd_reason")
        if self.value != ND and self.nd_reason is not None:
            raise ValueError("only an ND answer may have an nd_reason")
        if self.nd_reason not in (None, NdReason.NOT_FOUND) and not self.flags:
            raise ValueError(f"nd_reason {self.nd_reason.value} needs at least one flag")
        return self


class RunState(TypedDict):
    client_id: str
    run_id: int
    company_id: int
    completed: list[str]
    drafts: list[Answer]

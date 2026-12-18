"""Phase 4 report contract. All line numbers are one-based."""

from typing import Literal

from pydantic import BaseModel, Field

Risk = Literal["low", "medium", "high"]
Status = Literal["added", "removed", "modified", "renamed"]


class Issue(BaseModel):
    code: str
    message: str
    path: str | None = None
    line: int | None = None
    revision: Literal["base", "head"] | None = None


class SymbolChange(BaseModel):
    name: str
    kind: str
    exported: bool
    status: Status
    previous_name: str | None = None
    previous_kind: str | None = None
    base_line: int | None = None
    head_line: int | None = None
    before_return: str | None = None
    after_return: str | None = None
    removed_fields: list[str] = Field(default_factory=list)
    added_fields: list[str] = Field(default_factory=list)


class FileChange(BaseModel):
    path: str
    previous_path: str | None = None
    status: Status
    symbols: list[SymbolChange]
    risk: Risk
    reason: str


class Evidence(BaseModel):
    code: Literal["missing_module", "missing_export", "removed_field", "not_callable"]
    line: int
    symbol: str | None = None
    field: str | None = None
    message: str


class Impact(BaseModel):
    path: str
    source: str
    relation: Literal["direct", "indirect"]
    chain: list[str] = Field(
        description="Importer to changed dependency, in edge order."
    )
    evidence: list[Evidence]
    risk: Risk
    reason: str


class AnalysisReport(BaseModel):
    risk: Risk
    reason: str
    changes: list[FileChange]
    impacts: list[Impact]
    direct_files: list[str]
    indirect_files: list[str]
    blast_radius: int
    complete: bool
    issues: list[Issue]

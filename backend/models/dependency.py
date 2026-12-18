"""Serializable syntax facts. Lines and UTF-8 byte columns start at one."""

from typing import Literal

from pydantic import BaseModel, Field, computed_field


class Location(BaseModel):
    line: int
    column: int
    start_byte: int
    end_byte: int


class Binding(BaseModel):
    imported: str
    local: str
    type_only: bool = False


class Import(Location):
    source: str | None
    kind: Literal["import", "reexport", "require", "dynamic"]
    bindings: list[Binding] = Field(default_factory=list)
    resolution: Literal["resolved", "external", "unresolved", "dynamic"]
    resolved_path: str | None = None


class Export(Location):
    name: str
    local: str | None = None
    kind: Literal["function", "class", "variable", "type", "reexport", "unknown"]
    source: str | None = None


class Reference(Location):
    kind: Literal["call", "constructor", "property"]
    expression: str


class Diagnostic(Location):
    code: Literal[
        "syntax_error", "unresolved_import", "dynamic_import", "unsupported_export"
    ]
    message: str


class ParsedFile(BaseModel):
    path: str
    imports: list[Import] = Field(default_factory=list)
    exports: list[Export] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    diagnostics: list[Diagnostic] = Field(default_factory=list)

    @computed_field
    @property
    def dependencies(self) -> list[str]:
        return sorted(
            {item.resolved_path for item in self.imports if item.resolved_path}
        )

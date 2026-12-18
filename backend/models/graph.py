"""JSON contract for a file dependency graph."""

from typing import Literal

from pydantic import BaseModel, Field

from backend.models.dependency import Diagnostic, Import


class FileNode(BaseModel):
    id: str = Field(description="Repository-relative POSIX path.")
    diagnostics: list[Diagnostic]
    other_imports: list[Import] = Field(
        description="External, unresolved and computed imports without a local target."
    )


class DependencyEdge(BaseModel):
    source: str = Field(description="File containing the import.")
    target: str = Field(description="Local file resolved by the parser.")
    imports: list[Import] = Field(min_length=1)


class Reachability(BaseModel):
    direct: list[str]
    indirect: list[str]


class FileNeighborhood(BaseModel):
    path: str
    dependencies: Reachability
    dependents: Reachability


class DependencyGraph(BaseModel):
    version: Literal[1] = 1
    directed: Literal[True] = True
    nodes: list[FileNode]
    edges: list[DependencyEdge]
    circular_groups: list[list[str]] = Field(
        description="Strongly connected components with cycles, including self-imports."
    )
    focus: FileNeighborhood | None = None
    warnings: list[str] = Field(default_factory=list)

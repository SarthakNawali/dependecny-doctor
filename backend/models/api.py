"""HTTP boundary for the local analyzer. No cloud runtime or credentials required."""

from pathlib import PureWindowsPath
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

from backend.models.analysis_report import AnalysisReport
from backend.models.graph import DependencyGraph


def relative_path(value: str) -> str:
    if (
        "\x00" in value
        or "\\" in value
        or PureWindowsPath(value).drive
        or any(part in ("", ".", "..") for part in value.split("/"))
    ):
        raise ValueError("Expected a repository-relative POSIX path")
    return value


FilePath = Annotated[str, AfterValidator(relative_path)]
NonBlank = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class RequestModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class LocalAnalysisRequest(RequestModel):
    repository_path: str = Field(
        description="Git working tree root on the backend machine.",
        pattern=r"^[^\x00]*[^\s\x00][^\x00]*$",
    )


class GitHubChange(RequestModel):
    path: FilePath
    status: Literal[
        "added",
        "modified",
        "renamed",
        "deleted",
        "removed",
        "copied",
        "changed",
        "unchanged",
    ]
    previous_path: FilePath | None = None
    additions: NonNegativeInt = 0
    deletions: NonNegativeInt = 0
    patch: str | None = None
    patch_available: bool = True

    @model_validator(mode="after")
    def check_rename(self) -> Self:
        if self.status == "renamed" and (
            not self.previous_path or self.previous_path == self.path
        ):
            raise ValueError("Renamed files need a distinct previous_path")
        return self


class GitHubMetadata(RequestModel):
    total_files: NonNegativeInt
    base_files_count: NonNegativeInt
    head_files_count: NonNegativeInt
    changed_files_count: NonNegativeInt
    snapshot_complete: bool
    comparison_mode: Literal["merge_base", "target_base_fallback"] = "merge_base"
    warnings: list[str]
    skipped_files: list[FilePath] = Field(default_factory=list)
    repository_size_kb: NonNegativeInt | None = None
    tree_truncated: bool = False
    files_truncated: bool = False


class GitHubAnalysisRequest(RequestModel):
    """The JSON returned by Developer 2's POST /github/snapshot."""

    source: Literal["github"]
    repository: str = Field(pattern=r"^[^/\s]+/[^/\s]+$")
    pull_request_number: PositiveInt
    base_ref: NonBlank
    head_ref: NonBlank
    target_base_ref: NonBlank
    changed_files: list[GitHubChange]
    base_files: dict[FilePath, str]
    head_files: dict[FilePath, str]
    metadata: GitHubMetadata

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        meta = self.metadata
        if (
            meta.base_files_count != len(self.base_files)
            or meta.head_files_count != len(self.head_files)
            or meta.changed_files_count != len(self.changed_files)
            or meta.total_files != len(self.base_files.keys() | self.head_files.keys())
        ):
            raise ValueError("Snapshot counts do not match the supplied files")
        if meta.snapshot_complete and (meta.tree_truncated or meta.files_truncated):
            raise ValueError("Truncated snapshots must be marked incomplete")
        if len({file.path for file in self.changed_files}) != len(self.changed_files):
            raise ValueError("Duplicate changed file path")
        return self


analysis_request = TypeAdapter(LocalAnalysisRequest | GitHubAnalysisRequest)


class AnalysisResponse(BaseModel):
    source: Literal["local", "github"]
    repository: str
    base_ref: str
    head_ref: str
    pull_request_number: int | None
    graph: DependencyGraph
    analysis: AnalysisReport


class ErrorResponse(BaseModel):
    error: str
    detail: str

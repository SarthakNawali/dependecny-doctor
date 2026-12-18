from typing import Literal

from pydantic import BaseModel


class ChangedFile(BaseModel):
    path: str
    status: Literal["added", "removed", "modified", "renamed"]
    previous_path: str | None = None
    additions: int
    deletions: int
    patch: str
    patch_available: bool = True

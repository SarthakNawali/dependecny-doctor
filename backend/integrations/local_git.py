"""Read Git's HEAD, index and working tree without changing the repository."""

from pathlib import Path, PurePosixPath
from subprocess import run

from git import Repo
from git.exc import InvalidGitRepositoryError, NoSuchPathError


class MergeConflictError(ValueError):
    """The index contains multiple stages for one file."""


def open_repository(path: str | Path) -> Repo:
    try:
        repo = Repo(Path(path).expanduser().resolve())
    except (InvalidGitRepositoryError, NoSuchPathError) as exc:
        raise ValueError(f"Expected a Git repository root: {path}") from exc
    if repo.bare:
        raise ValueError("A local snapshot requires a working tree")
    return repo


def records(root: Path, *args: str) -> list[str]:
    """Use NUL delimiters so spaces, quotes and newlines survive Git output."""
    result = run(["git", "-C", str(root), *args], capture_output=True, check=True)
    return (
        result.stdout.decode("utf-8").rstrip("\0").split("\0") if result.stdout else []
    )


def entries(root: Path, ref: str | None = None) -> dict[str, tuple[str, str]]:
    """Map paths to (mode, object ID) for a commit or the index."""
    args = ("ls-tree", "-rz", ref) if ref else ("ls-files", "--stage", "-z")
    files = {}
    for record in records(root, *args):
        header, path = record.split("\t", 1)
        mode, second, third = header.split()
        if not ref and third != "0":
            raise MergeConflictError(
                f"Resolve the Git merge conflict in {path} before analysis"
            )
        files[path] = (mode, third if ref else second)
    return files


def staged_renames(root: Path, ref: str) -> dict[str, str]:
    fields = iter(
        records(
            root,
            "diff",
            "--cached",
            "--no-ext-diff",
            "--name-status",
            "-z",
            "-M",
            "--diff-filter=R",
            ref,
            "--",
        )
    )
    renames = {}
    for _status in fields:
        old, new = next(fields), next(fields)
        renames[new] = old
    return renames


def read_worktree(root: Path, path: str, limit: int) -> bytes | None:
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Invalid Git path")
    file = root / relative
    try:
        if file.is_symlink() or file.resolve(strict=True) != file or not file.is_file():
            raise ValueError("symlink or non-regular file")
        with file.open("rb") as stream:
            return stream.read(limit + 1)
    except (FileNotFoundError, NotADirectoryError):
        return None

"""Build local snapshots from UTF-8 JavaScript, TypeScript and JSON sources."""

from difflib import unified_diff
from pathlib import Path, PurePosixPath

from backend.integrations.local_git import (
    entries,
    open_repository,
    read_worktree,
    records,
    staged_renames,
)
from backend.models.change import ChangedFile
from backend.models.repository import LocalSnapshot, SnapshotMetadata

EXCLUDED = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".mypy_cache",
    "out",
}
EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".mjs", ".cjs", ".json"}


def is_source(path: str) -> bool:
    file = PurePosixPath(path.lower())
    return (
        file.suffix in EXTENSIONS
        and not EXCLUDED.intersection(file.parts[:-1])
        and not file.name.startswith(".env.")
        and file.name != "package-lock.json"
        and not file.name.endswith(".min.js")
    )


def changes(
    before: dict[str, str], after: dict[str, str], renames: dict[str, str]
) -> list[ChangedFile]:
    pairs = {
        new: old
        for new, old in renames.items()
        if old in before and new in after and old not in after and new not in before
    }
    result = []
    for path in sorted((before.keys() | after.keys()) - set(pairs.values())):
        old = pairs.get(path, path)
        left, right = before.get(old), after.get(path)
        if old == path and left == right:
            continue
        if old != path:
            status = "renamed"
        elif left is None:
            status = "added"
        elif right is None:
            status = "removed"
        else:
            status = "modified"
        lines = list(
            unified_diff(
                (left or "").splitlines(True),
                (right or "").splitlines(True),
                f"a/{old}" if left is not None else "/dev/null",
                f"b/{path}" if right is not None else "/dev/null",
            )
        )
        patch = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in lines
        )
        result.append(
            ChangedFile(
                path=path,
                previous_path=pairs.get(path),
                status=status,
                patch=patch,
                additions=sum(line.startswith("+") for line in lines[2:]),
                deletions=sum(line.startswith("-") for line in lines[2:]),
            )
        )
    return result


def load_local_snapshot(
    path: str | Path, *, max_file_bytes: int = 1024 * 1024
) -> LocalSnapshot:
    if max_file_bytes < 1:
        raise ValueError("max_file_bytes must be positive")
    with open_repository(path) as repo:
        root = Path(repo.working_tree_dir)
        ref = repo.head.commit.hexsha if repo.head.is_valid() else None
        base = entries(root, ref) if ref else {}
        index = entries(root)
        # Git accounts for clean filters, line endings and sparse checkouts.
        dirty = set(
            records(
                root,
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--name-only",
                "-z",
                "--",
            )
        )
        unknown = set(records(root, "ls-files", "--others", "--exclude-standard", "-z"))
        renames = staged_renames(root, ref) if ref else {}
        paths = sorted(filter(is_source, base.keys() | index.keys() | unknown))
        original, staged, current = {}, {}, {}
        warnings, skipped = [], []

        def decode(data: bytes) -> str:
            if len(data) > max_file_bytes:
                raise ValueError("file exceeds byte limit")
            if b"\0" in data:
                raise ValueError("binary file")
            return data.decode("utf-8")

        for name in paths:
            try:
                blobs = {}
                for tree, target in ((base, original), (index, staged)):
                    if name not in tree:
                        continue
                    mode, oid = tree[name]
                    if not mode.startswith("100"):
                        raise ValueError("symlink or submodule")
                    if oid not in blobs:
                        if repo.git.get_object_header(oid)[2] > max_file_bytes:
                            raise ValueError("file exceeds byte limit")
                        blobs[oid] = decode(repo.git.get_object_data(oid)[3])
                    target[name] = blobs[oid]
                if name in index and name not in dirty:
                    current[name] = staged[name]
                elif name in index or name in unknown:
                    data = read_worktree(root, name, max_file_bytes)
                    if data is not None:
                        current[name] = decode(data)
            except (OSError, ValueError) as exc:
                # Never turn an unreadable revision into a spurious deletion.
                for target in (original, staged, current):
                    target.pop(name, None)
                skipped.append(name)
                warnings.append(f"{name}: {exc}")

        tracked = {p: v for p, v in current.items() if p in index}
        new = {p: v for p, v in current.items() if p in unknown}
        combined = changes(original, current, renames)
        return LocalSnapshot(
            repository=root.name,
            base_ref=ref or "EMPTY",
            base_files=original,
            index_files=staged,
            head_files=current,
            changed_files=combined,
            staged=changes(original, staged, renames),
            unstaged=changes(staged, tracked, {}),
            untracked=changes({}, new, {}),
            metadata=SnapshotMetadata(
                total_files=len(paths),
                base_files_count=len(original),
                head_files_count=len(current),
                changed_files_count=len(combined),
                snapshot_complete=not skipped,
                skipped_files=skipped,
                warnings=warnings,
            ),
        )

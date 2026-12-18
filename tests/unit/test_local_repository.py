from pathlib import Path
from shutil import copytree
from subprocess import run

import pytest

from backend.integrations.repository_loader import load_local_snapshot
from backend.models.repository import LocalSnapshot


def git(root, *args):
    return run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        check=True,
    ).stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    return tmp_path


def commit(root):
    git(root, "add", ".")
    git(root, "commit", "-qm", "baseline")


def test_demo_clean_and_mixed_changes(repo):
    demo = Path(__file__).resolve().parents[2] / "demo-repository"
    copytree(demo / "src", repo / "src")
    git(repo, "config", "core.autocrlf", "false")
    for copied in (repo / "src").rglob("*"):
        if copied.is_file():
            copied.write_bytes(copied.read_bytes().replace(b"\r\n", b"\n"))
    commit(repo)
    clean = load_local_snapshot(repo)
    assert clean.changed_files == []
    assert clean.metadata.total_files == 6
    auth = repo / "src/auth.ts"
    original = auth.read_text(encoding="utf-8")
    auth.write_text(original + "// staged\n", encoding="utf-8", newline="\n")
    git(repo, "add", "src/auth.ts")
    auth.write_text(original + "// working\n", encoding="utf-8", newline="\n")
    (repo / "src/new file.tsx").write_text("export const x = 1;", encoding="utf-8", newline="\n")
    status = git(repo, "status", "--porcelain")
    snapshot = load_local_snapshot(repo)
    assert git(repo, "status", "--porcelain") == status
    assert snapshot.base_files["src/auth.ts"] == original
    assert snapshot.index_files["src/auth.ts"] == original + "// staged\n"
    assert snapshot.head_files["src/auth.ts"] == original + "// working\n"
    assert "+// staged" in snapshot.staged[0].patch
    assert "-// staged\n+// working" in snapshot.unstaged[0].patch
    assert snapshot.unstaged[0].deletions == snapshot.unstaged[0].additions == 1
    assert snapshot.untracked[0].path == "src/new file.tsx"
    assert snapshot.untracked[0].status == "added"
    assert snapshot.metadata.changed_files_count == 2
    assert snapshot.metadata.snapshot_complete
    assert LocalSnapshot.model_validate_json(snapshot.model_dump_json()) == snapshot


def test_unborn_and_ignored(repo):
    (repo / ".gitignore").write_text("ignored.ts\n")
    for path in (
        "ignored.ts",
        ".env.json",
        "file.txt",
        "app.min.js",
        "empty.ts",
        "x.js",
    ):
        (repo / path).touch()
    (repo / "node_modules").mkdir()
    (repo / "node_modules/b.ts").touch()
    git(repo, "add", "empty.ts")
    snapshot = load_local_snapshot(repo)
    assert snapshot.base_ref == "EMPTY"
    assert snapshot.base_files == {}
    assert snapshot.index_files == {"empty.ts": ""}
    assert snapshot.head_files == {"empty.ts": "", "x.js": ""}
    assert snapshot.staged[0].status == "added"
    assert snapshot.untracked[0].path == "x.js"


def test_rename_delete_and_reverted_staging(repo):
    for name in ("a.ts", "b.ts", "c.ts", "d.ts"):
        (repo / name).write_text(name)
    commit(repo)
    git(repo, "mv", "a.ts", "α file.ts")
    git(repo, "rm", "b.ts")
    (repo / "c.ts").unlink()
    (repo / "d.ts").write_text("stage")
    git(repo, "add", "d.ts")
    (repo / "d.ts").write_text("d.ts")
    snapshot = load_local_snapshot(repo)
    assert [(c.path, c.status) for c in snapshot.changed_files] == [
        ("b.ts", "removed"),
        ("c.ts", "removed"),
        ("α file.ts", "renamed"),
    ]
    assert snapshot.changed_files[-1].previous_path == "a.ts"
    assert [c.path for c in snapshot.staged] == ["b.ts", "d.ts", "α file.ts"]
    assert [c.path for c in snapshot.unstaged] == ["c.ts", "d.ts"]


def test_skips_unsafe_or_unreadable_files_without_false_deletions(repo):
    (repo / "x.ts").write_text("old")
    commit(repo)
    (repo / "x.ts").write_bytes(b"\xff")
    expected_skipped = ["binary.ts", "large.ts", "x.ts"]
    try:
        (repo / "link.ts").symlink_to(repo.parent / "outside")
        expected_skipped = ["binary.ts", "large.ts", "link.ts", "x.ts"]
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
    (repo / "large.ts").write_bytes(b"x" * 11)
    (repo / "binary.ts").write_bytes(b"\0")
    snapshot = load_local_snapshot(repo, max_file_bytes=10)
    assert not snapshot.metadata.snapshot_complete
    assert snapshot.metadata.skipped_files == expected_skipped
    assert not snapshot.changed_files


def test_invalid_repository(tmp_path):
    with pytest.raises(ValueError, match="Git repository"):
        load_local_snapshot(tmp_path)


def test_git_normalized_line_endings(repo):
    (repo / ".gitattributes").write_text("*.ts text eol=lf\n")
    (repo / "x.ts").write_bytes(b"original\n")
    commit(repo)
    (repo / "x.ts").write_bytes(b"original\r\n")
    assert not load_local_snapshot(repo).changed_files


def test_conflicted_index(repo):
    (repo / "x.ts").write_text("base")
    commit(repo)
    git(repo, "checkout", "-qb", "side")
    (repo / "x.ts").write_text("side")
    commit(repo)
    git(repo, "checkout", "-q", "-")
    (repo / "x.ts").write_text("other")
    commit(repo)
    from subprocess import CalledProcessError

    with pytest.raises(CalledProcessError):
        git(repo, "merge", "side")
    with pytest.raises(ValueError, match="merge conflict"):
        load_local_snapshot(repo)

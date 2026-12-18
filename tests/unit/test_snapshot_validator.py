"""Unit tests for SnapshotValidator structural, path, and completeness checks."""

from __future__ import annotations

import pytest

from cloud.config import Settings
from cloud.github.models import (
    RepositorySnapshot,
    SnapshotChangedFile,
    SnapshotMetadata,
)
from cloud.github.snapshot_validator import SnapshotValidator


def _make_valid_snapshot() -> RepositorySnapshot:
    return RepositorySnapshot(
        source="github",
        repository="octo/demo",
        pull_request_number=1,
        base_ref="base_sha",
        head_ref="head_sha",
        target_base_ref="target_sha",
        changed_files=[
            SnapshotChangedFile(
                path="src/auth.ts",
                status="modified",
                previous_path=None,
                additions=1,
                deletions=1,
            )
        ],
        base_files={"src/auth.ts": "export const a = 1;"},
        head_files={"src/auth.ts": "export const a = 2;"},
        metadata=SnapshotMetadata(
            total_files=1,
            base_files_count=1,
            head_files_count=1,
            changed_files_count=1,
            snapshot_complete=True,
            warnings=[],
        ),
    )


def test_validator_accepts_valid_complete_snapshot(test_settings: Settings) -> None:
    validator = SnapshotValidator(settings=test_settings)
    report = validator.validate(_make_valid_snapshot(), require_complete=True)
    assert report.valid is True
    assert report.errors == []


def test_validator_catches_incomplete_counts_truncation_and_unstable_refs(
    test_settings: Settings,
) -> None:
    validator = SnapshotValidator(settings=test_settings)
    snap = _make_valid_snapshot()
    snap.metadata.base_files_count = 99
    snap.metadata.tree_truncated = True
    snap.metadata.snapshot_complete = True

    report = validator.validate(snap, references_stable=False)
    assert report.valid is False
    assert any("references changed" in err for err in report.errors)
    assert any("base_files_count" in err for err in report.errors)
    assert any("Truncated snapshots" in err for err in report.errors)


def test_validator_catches_deleted_in_head_invalid_rename_and_binary_content(
    test_settings: Settings,
) -> None:
    validator = SnapshotValidator(settings=test_settings)
    snap = _make_valid_snapshot()
    snap.changed_files = [
        SnapshotChangedFile(path="src/deleted.ts", status="deleted"),
        SnapshotChangedFile(path="src/renamed.ts", status="renamed", previous_path=None),
    ]
    snap.head_files = {
        "src/deleted.ts": "still here",
        "src/renamed.ts": "abc\x00def",
    }
    snap.metadata.head_files_count = 2
    snap.metadata.changed_files_count = 2
    snap.metadata.total_files = 3
    snap.metadata.snapshot_complete = False

    report = validator.validate(snap, require_complete=True)
    assert report.valid is False
    assert any("Deleted file" in err for err in report.errors)
    assert any("distinct previous_path" in err for err in report.errors)
    assert any("Binary null byte" in err for err in report.errors)
    assert any("incomplete" in err for err in report.errors)

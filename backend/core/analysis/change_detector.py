"""Detect changed symbols and conservative export rename candidates."""

from collections import defaultdict

from backend.core.analysis.diff_analyzer import return_shape, symbols
from backend.models.analysis_report import Issue, SymbolChange


def match_renames(before, after):
    """Only pair unique, identical declarations apart from the public name."""

    def candidates(left, right):
        groups = defaultdict(list)
        for key in left.keys() - right.keys():
            if key[0]:
                symbol = left[key]
                fingerprint = symbol.signature(ignore_name=True)
                groups[fingerprint].append(key)
        return groups

    removed = candidates(before, after)
    added = candidates(after, before)
    return {
        keys[0]: added[signature][0]
        for signature, keys in removed.items()
        if len(keys) == 1 and len(added.get(signature, [])) == 1
    }


def detect_symbols(old, new, issues: list[Issue]) -> list[SymbolChange]:
    """Each side is (root node, parsed facts) or None for added/deleted files."""
    for side in (old, new):
        if side and (
            side[0].has_error
            or any(d.code == "unsupported_export" for d in side[1].diagnostics)
        ):
            return []
    initial_issues = len(issues)
    before = symbols(*old, issues, "base") if old else {}
    after = symbols(*new, issues, "head") if new else {}
    if len(issues) > initial_issues:
        # A wildcard or overload might still provide a seemingly missing export.
        return []
    renames = match_renames(before, after)
    changes = []
    for key in sorted((before.keys() | after.keys()) - set(renames.values())):
        target = renames.get(key, key)
        left, right = before.get(key), after.get(target)
        if key in renames:
            status = "renamed"
        elif not left:
            status = "added"
        elif not right:
            status = "removed"
        elif left.signature() == right.signature():
            continue
        else:
            status = "modified"
        change = SymbolChange(
            name=target[1],
            exported=key[0],
            kind=(right or left).kind,
            status=status,
            previous_name=key[1] if key != target else None,
            previous_kind=left.kind
            if left and right and left.kind != right.kind
            else None,
            base_line=left.node.start_point.row + 1 if left else None,
            head_line=right.node.start_point.row + 1 if right else None,
        )
        if (
            status == "modified"
            and left.kind == right.kind
            and left.kind in ("function", "method")
        ):
            a, b = return_shape(left.node), return_shape(right.node)
            if a is None or b is None:
                for shape, side, revision, line in (
                    (a, old, "base", change.base_line),
                    (b, new, "head", change.head_line),
                ):
                    if shape is None:
                        issues.append(
                            Issue(
                                code="unsupported_return",
                                path=side[1].path,
                                line=line,
                                revision=revision,
                                message=f"Cannot infer a single literal return structure for {change.name}",
                            )
                        )
            else:
                change.before_return, change.after_return = a[0], b[0]
                change.removed_fields = sorted(a[1] - b[1])
                change.added_fields = sorted(b[1] - a[1])
        changes.append(change)
    return changes

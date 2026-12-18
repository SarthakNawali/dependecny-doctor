"""Deterministic severity rules. High risk requires a current consumer site."""

from backend.models.analysis_report import Risk, SymbolChange


def change_risk(status: str, symbols: list[SymbolChange]) -> tuple[Risk, str]:
    if status in ("removed", "renamed"):
        return "medium", "A module path was removed or renamed."
    for item in symbols:
        if not item.exported:
            continue
        if item.status in ("removed", "renamed"):
            return (
                "medium",
                f"Public export {item.previous_name or item.name} was {item.status}.",
            )
        if (
            item.removed_fields
            or item.before_return != item.after_return
            or item.previous_kind
        ):
            return "medium", f"The contract of {item.name} changed."
    return "low", "No public removal or incompatible return shape detected."


def impact_risk(
    source_risk: Risk, direct: bool, evidence: bool, modified: bool
) -> tuple[Risk, str]:
    if evidence:
        return (
            "high",
            "A current consumer still uses a missing or incompatible contract.",
        )
    if source_risk == "medium":
        return "medium", "A dependency path reaches a potentially breaking change."
    if direct and modified:
        return "medium", "Direct consumer of a modified implementation."
    return "low", "Dependency path found without a specific breaking use."


def overall_risk(changes, impacts, issues) -> tuple[Risk, str]:
    for level in ("high", "medium"):
        for item in (*impacts, *changes):
            if item.risk == level:
                return level, f"{item.path} — {item.reason}"
    if issues:
        return "medium", "Incomplete analysis requires review."
    if not changes:
        return "low", "No source file changes."
    return "low", "No evidence of a breaking change in the supported patterns."

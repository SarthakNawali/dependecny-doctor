from cloud.agents.evidence import Case


def suggest_fix(case: Case) -> dict:
    """Identify migration options using only observed changes to the public contract."""
    site, symbol = case.evidence, case.symbol
    if not site:
        return {"action": "Review compatibility before changing consumers."}
    if site.code == "removed_field":
        return {
            "action": "Restore the old field or migrate reads after verifying semantics.",
            "removed": site.field,
            "candidates": symbol.added_fields[:20] if symbol else [],
        }
    if site.code == "not_callable":
        return {
            "action": "Check constructor arguments and use new, or retain a factory."
        }
    if site.code == "missing_module":
        return {
            "action": "Update the import or restore the module.",
            "new_path": case.change.path if case.change.previous_path else None,
        }
    return {
        "action": "Update the import or restore a compatibility export.",
        "renamed_to": symbol.name if symbol and symbol.previous_name else None,
    }


def migration_example(case: Case) -> str | None:
    """Illustrate a possible edit without guessing a local binding or arguments."""
    site, symbol = case.evidence, case.symbol
    if not site or not symbol or not symbol.name.isidentifier():
        return None
    if site.code == "removed_field" and len(symbol.added_fields) == 1:
        candidate = symbol.added_fields[0]
        if site.field and site.field.isidentifier() and candidate.isidentifier():
            return (
                f"result.{site.field} → result.{candidate} (verify equivalent meaning)"
            )
    if site.code == "not_callable":
        return f"{symbol.name}(...args) → new {symbol.name}(...args)"
    if (
        site.code == "missing_export"
        and symbol.previous_name
        and symbol.previous_name.isidentifier()
    ):
        return f"import {{ {symbol.name} as {symbol.previous_name} }} from '…'"
    return None

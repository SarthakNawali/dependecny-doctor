from cloud.agents.evidence import Case


def inspect_diff(case: Case) -> dict:
    """Compare the base and head contracts, including changed return fields."""
    symbol = case.symbol
    return {
        "file_status": case.change.status,
        "previous_path": case.change.previous_path,
        "symbol_status": symbol.status if symbol else None,
        "previous_kind": symbol.previous_kind if symbol else None,
        "before_return": symbol.before_return if symbol else None,
        "after_return": symbol.after_return if symbol else None,
        "removed_fields": symbol.removed_fields[:20] if symbol else [],
        "added_fields": symbol.added_fields[:20] if symbol else [],
    }

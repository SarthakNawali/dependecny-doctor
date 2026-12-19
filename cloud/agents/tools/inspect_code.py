from cloud.agents.evidence import Case


def inspect_code(case: Case) -> dict:
    """Inspect parsed declarations and consumer locations for a case."""
    symbol = case.symbol
    return {
        **case.reference(),
        "declaration": symbol.model_dump(
            include={
                "name",
                "kind",
                "exported",
                "base_line",
                "head_line",
                "previous_name",
            }
        )
        if symbol
        else None,
    }

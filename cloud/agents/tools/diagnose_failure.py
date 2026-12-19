from cloud.agents.evidence import Case


def diagnose_failure(case: Case) -> dict:
    """Distinguish an observed incompatible use from a change requiring review."""
    return {
        "change": case.change.reason,
        "risk": case.impact.risk if case.impact else case.change.risk,
        "observed_use": case.evidence.message if case.evidence else None,
        "reason": case.impact.reason if case.impact else "No confirmed consumer break.",
    }

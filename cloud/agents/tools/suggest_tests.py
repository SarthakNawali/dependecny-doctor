from cloud.agents.evidence import Case


def suggest_tests(case: Case) -> dict:
    """Choose a regression check for the exact consumer contract."""
    scenarios = {
        "missing_module": "Build the consumer and verify the module resolves.",
        "missing_export": "Import the public binding and exercise its consumer.",
        "removed_field": "Assert the consumer reads the expected value, including a falsy value.",
        "not_callable": "Instantiate through the supported API and verify the consumer result.",
        "review": "Exercise the changed contract with typical and boundary inputs.",
    }
    ref = case.reference()
    return {"target": ref["path"], "scenario": scenarios[ref["code"]]}

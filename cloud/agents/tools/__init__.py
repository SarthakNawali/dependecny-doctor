"""Bind read-only tools to one request. The model can select only case IDs."""

import json
from functools import partial

from backend.models.analysis_report import AnalysisReport
from cloud.agents.evidence import Case

from .diagnose_failure import diagnose_failure
from .inspect_code import inspect_code
from .inspect_dependencies import inspect_dependencies
from .inspect_diff import inspect_diff
from .suggest_fix import suggest_fix
from .suggest_tests import suggest_tests


def build_tools(cases: dict[int, Case], report: AnalysisReport):
    from strands import tool

    def bind(function):
        handler = (
            partial(function, report=report)
            if function is inspect_dependencies
            else function
        )

        @tool(name=function.__name__, description=function.__doc__)
        def lookup(case_id: int) -> str:
            case = cases.get(case_id)
            if case is None:
                return "Unknown case ID."
            result = json.dumps(handler(case), ensure_ascii=False)
            return (
                result if len(result) <= 4096 else "Case details exceed the size limit."
            )

        return lookup

    return [
        bind(f)
        for f in (
            inspect_code,
            inspect_diff,
            inspect_dependencies,
            diagnose_failure,
            suggest_fix,
            suggest_tests,
        )
    ]

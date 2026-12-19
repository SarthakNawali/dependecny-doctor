"""Validate structured claims, deriving all reported locations from static evidence."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.models.api import AnalysisResponse
from cloud.agents.evidence import Case
from cloud.agents.tools.suggest_fix import migration_example

Code = Literal[
    "missing_module", "missing_export", "removed_field", "not_callable", "review"
]
AdviceText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)
]


class Advice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: int
    code: Code
    root_cause: AdviceText
    suggested_fix: AdviceText
    regression_test: AdviceText


class AgentOutput(BaseModel):
    """Prioritized advice tied to the supplied case IDs and observed codes."""

    model_config = ConfigDict(extra="forbid", strict=True)
    findings: list[Advice] = Field(min_length=1, max_length=5)


class Finding(Advice):
    path: str
    source: str
    line: int | None
    symbol: str | None
    field: str | None
    evidence: str
    code_example: str | None


class Diagnosis(BaseModel):
    status: Literal[
        "disabled", "no_changes", "unavailable", "timeout", "invalid_response", "ok"
    ]
    findings: list[Finding] = Field(default_factory=list)


def validate_response(output: AgentOutput, cases: dict[int, Case]) -> Diagnosis:
    findings = []
    seen = set()
    for item in output.findings:
        case = cases.get(item.case_id)
        if case is None or item.case_id in seen:
            raise ValueError("Unknown or duplicate evidence")
        seen.add(item.case_id)
        ref = case.reference()
        if ref["code"] != item.code:
            raise ValueError("Incorrect failure type")

        # A matching case number alone cannot substantiate an unrelated diagnosis.
        subject = ref["field"] or ref["symbol"]
        if case.evidence and subject and f"`{subject}`" not in item.root_cause:
            raise ValueError("Cause does not reference the affected field or symbol")

        allowed = {
            ref["symbol"],
            ref["field"],
            ref["source"],
            ref["path"],
            case.change.previous_path,
        }
        if symbol := case.symbol:
            allowed.update(
                [
                    symbol.name,
                    symbol.previous_name,
                    *symbol.added_fields,
                    *symbol.removed_fields,
                ]
            )
        for value in (item.root_cause, item.suggested_fix, item.regression_test):
            if value.count("`") % 2 or any(
                name not in allowed for name in re.findall(r"`([^`]*)`", value)
            ):
                raise ValueError("Unsupported evidence reference")
            calls = re.findall(r"\b([a-zA-Z_$][\w$]*)\(", value)
            if any(name not in allowed for name in calls):
                raise ValueError("Unsupported call reference")
            paths = re.findall(r"[\w./@-]+\.(?:[cm]?[jt]sx?|json)\b", value)
            if any(path not in allowed for path in paths):
                raise ValueError("Unsupported file reference")
        findings.append(
            Finding.model_validate(
                {
                    **item.model_dump(),
                    **ref,
                    "evidence": case.evidence.message
                    if case.evidence
                    else case.change.reason,
                    "code_example": migration_example(case),
                }
            )
        )
    return Diagnosis(status="ok", findings=findings)


class DiagnosisResponse(AnalysisResponse):
    ai: Diagnosis

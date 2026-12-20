"""Optional enrichment. Static analysis remains independent of the SDK and AWS."""

import asyncio
import logging

from backend.models.analysis_report import AnalysisReport
from cloud.agents.gemini_client import close_model, create_model
from cloud.agents.evidence import Case, index_cases
from cloud.agents.prompts import SYSTEM_PROMPT, make_prompt
from cloud.agents.response_validator import AgentOutput, Diagnosis, validate_response
from cloud.agents.settings import AgentSettings
from cloud.agents.tools import build_tools

logger = logging.getLogger(__name__)


async def invoke(
    settings: AgentSettings, report: AnalysisReport, cases: dict[int, Case]
):
    from strands import Agent

    prompt = make_prompt(report, cases)
    model = await asyncio.to_thread(create_model, settings)
    try:
        agent = Agent(
            model=model,
            system_prompt=SYSTEM_PROMPT,
            tools=build_tools(cases, report),
            callback_handler=None,
            retry_strategy=None,
            structured_output_model=AgentOutput,
        )
        result = await agent.invoke_async(
            prompt, limits={"turns": 8, "structured_output_attempts": 3}
        )
        if result.structured_output is not None:
            return result.structured_output
        return await agent.structured_output_async(
            AgentOutput,
            "Return the structured AgentOutput now using plain prose sentences only, with no code blocks and no parentheses.",
        )
    finally:
        await close_model(model)


async def diagnose(report: AnalysisReport, settings: AgentSettings) -> Diagnosis:
    if not settings.AI_ENABLED:
        return Diagnosis(status="disabled")
    if not report.changes:
        return Diagnosis(status="no_changes")
    try:
        cases = index_cases(report)
        async with asyncio.timeout(settings.AI_TIMEOUT_SECONDS):
            result = await invoke(settings, report, cases)
        try:
            return validate_response(AgentOutput.model_validate(result), cases)
        except ValueError as exc:
            logger.warning("Diagnosis rejected (%s)", exc)
            return Diagnosis(status="invalid_response")
    except TimeoutError:
        return Diagnosis(status="timeout")
    except Exception as exc:  # noqa: BLE001 - optional SDK boundary
        # The optional provider may raise SDK, credential or transport errors.
        # Keep all report contents, model responses and credentials out of errors.
        logger.warning("Diagnosis unavailable (%s)", type(exc).__name__)
        return Diagnosis(status="unavailable")

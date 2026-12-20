"""Opt-in live smoke test using the public synthetic fixture only."""

import asyncio
from pathlib import Path

from backend.models.api import GitHubAnalysisRequest
from backend.routes.analysis import analyze
from cloud.agents.doctor_agent import diagnose
from cloud.config import Settings


async def main() -> None:
    settings = Settings()
    if not settings.AI_ENABLED:
        raise SystemExit(
            "AI is disabled. Set AI_ENABLED=true to run a billable Gemini check."
        )
    if settings.GEMINI_API_KEY is None or not settings.GEMINI_API_KEY.get_secret_value().strip():
        raise SystemExit(
            "GEMINI_API_KEY is missing. Set GEMINI_API_KEY in .env before running this check."
        )
    sample = (
        Path(__file__).resolve().parents[1] / "shared/examples/github-analysis.json"
    )
    snapshot = GitHubAnalysisRequest.model_validate_json(sample.read_bytes())
    report = analyze(snapshot, None).analysis
    result = await diagnose(report, settings)
    print(result.model_dump_json(indent=2))
    if result.status != "ok" or not any(
        item.code == "removed_field" and item.field == "email"
        for item in result.findings
    ):
        raise SystemExit("Gemini did not return a validated diagnosis for the sample.")


if __name__ == "__main__":
    asyncio.run(main())

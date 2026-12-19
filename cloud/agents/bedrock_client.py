"""Construct the optional model only for an explicitly enabled diagnosis."""

from cloud.agents.settings import AgentSettings


def create_model(settings: AgentSettings):
    import boto3
    from botocore.config import Config
    from strands.models import BedrockModel

    credentials = {
        name.lower(): value.get_secret_value()
        for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
        if (value := getattr(settings, name))
    }
    if (
        credentials
        and not {"aws_access_key_id", "aws_secret_access_key"} <= credentials.keys()
    ):
        raise ValueError("Incomplete AWS credentials")
    session = boto3.Session(region_name=settings.AWS_REGION, **credentials)
    if not settings.BEDROCK_MODEL_ID or not settings.AWS_REGION:
        raise ValueError("Missing Bedrock configuration")
    return BedrockModel(
        model_id=settings.BEDROCK_MODEL_ID,
        boto_session=session,
        boto_client_config=Config(
            connect_timeout=min(3, settings.AI_TIMEOUT_SECONDS),
            read_timeout=settings.AI_TIMEOUT_SECONDS,
            retries={"total_max_attempts": 1},
        ),
        streaming=False,
        temperature=0,
        max_tokens=2048,
    )

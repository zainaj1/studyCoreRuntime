"""Local environment loading and lazy Gateway configuration."""
import os

from dotenv import load_dotenv

load_dotenv()


def gateway_settings() -> tuple[str, str]:
    url = os.getenv("GATEWAY_URL", "").strip()
    if not url:
        raise ValueError("Set GATEWAY_URL to the AgentCore Gateway MCP endpoint")
    region = os.getenv("GATEWAY_REGION", "us-east-2").strip()
    if not region:
        raise ValueError("GATEWAY_REGION must not be empty")
    return url, region

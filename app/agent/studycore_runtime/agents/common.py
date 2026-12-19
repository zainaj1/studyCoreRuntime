"""Bound model work and suppress default console output of private source material."""

import os

import boto3
from strands import Agent
from strands.hooks import BeforeModelCallEvent, HookProvider
from strands.models import BedrockModel
from strands.tools.executors import SequentialToolExecutor

from studycore_runtime.telemetry import ModelUsageLog


class ModelCallLimit(HookProvider):
    def __init__(self, limit=12):
        self.remaining = limit

    def register_hooks(self, registry):
        registry.add_callback(BeforeModelCallEvent, self.before_model)

    def before_model(self, event):
        self.remaining -= 1
        if self.remaining < 0:
            raise RuntimeError("Model call budget exceeded")


# Role overrides take precedence over the legacy all-role override.
MODEL_DEFAULTS = {
    "orchestrator": ("us.anthropic.claude-haiku-4-5-20251001-v1:0", 2048),
    "vision": ("us.anthropic.claude-sonnet-4-6", 4096),
    "composition": ("us.anthropic.claude-sonnet-4-6", 8192),
    "diagram": ("us.anthropic.claude-sonnet-4-6", 4096),
    "review": ("us.anthropic.claude-haiku-4-5-20251001-v1:0", 4096),
}


def create_agent(max_model_calls=12, *, vision=False, role="orchestrator", **kwargs):
    role = "vision" if vision else role
    default, max_tokens = MODEL_DEFAULTS[role]
    model_id = (
        os.getenv(f"BEDROCK_{role.upper()}_MODEL_ID")
        or os.getenv("BEDROCK_MODEL_ID")
        or default
    )
    return Agent(
        model=BedrockModel(
            model_id=model_id,
            boto_session=boto3.Session(
                region_name=os.environ.get("AWS_REGION", "us-east-2")
            ),
            max_tokens=max_tokens,
        ),
        callback_handler=None,
        # A model may request several tools at once; keep save/review/render ordered.
        tool_executor=SequentialToolExecutor(),
        hooks=[ModelCallLimit(max_model_calls), ModelUsageLog(role, model_id)],
        **kwargs,
    )

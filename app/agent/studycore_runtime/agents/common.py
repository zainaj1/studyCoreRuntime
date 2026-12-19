"""Bound model work and suppress default console output of private source material."""

import logging
import os

import boto3
from strands import Agent
from strands.hooks import BeforeModelCallEvent, HookProvider
from strands.models import BedrockModel
from strands.tools.executors import SequentialToolExecutor

from studycore_runtime.telemetry import ModelUsageLog

logger = logging.getLogger(__name__)


class ModelCallLimit(HookProvider):
    def __init__(self, limit=12):
        self.remaining = limit

    def register_hooks(self, registry):
        registry.add_callback(BeforeModelCallEvent, self.before_model)

    def before_model(self, event):
        self.remaining -= 1
        if self.remaining < 0:
            raise RuntimeError("Model call budget exceeded")


MODEL_DEFAULTS = {
    "intake": ("us.anthropic.claude-sonnet-4-6", 4096),
    "write": ("us.anthropic.claude-sonnet-4-6", 8192),
    "diagram": ("us.anthropic.claude-sonnet-4-6", 4096),
    "verify": ("us.anthropic.claude-haiku-4-5-20251001-v1:0", 4096),
}


# Names used before the pipeline replaced the orchestrator; existing deployments may set them.
FORMER_ROLES = {"intake": "vision", "write": "composition", "verify": "review"}
RETIRED_SETTINGS = ("BEDROCK_ORCHESTRATOR_MODEL_ID",)


def model_id_for(role):
    """The role's own setting wins, then its former name, then the all-role setting."""
    names = [role, FORMER_ROLES[role]] if role in FORMER_ROLES else [role]
    settings = [f"BEDROCK_{name.upper()}_MODEL_ID" for name in names] + ["BEDROCK_MODEL_ID"]
    return next(filter(None, map(os.getenv, settings)), MODEL_DEFAULTS[role][0])


def warn_about_retired_settings():
    for name in RETIRED_SETTINGS:
        if os.getenv(name):
            logger.warning("retired_setting_ignored name=%s", name)


def create_agent(max_model_calls=12, *, role, **kwargs):
    model_id, max_tokens = model_id_for(role), MODEL_DEFAULTS[role][1]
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

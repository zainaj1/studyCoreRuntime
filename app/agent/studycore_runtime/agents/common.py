"""Bound model work and suppress default console output of private source material."""

import logging
import os
import random

import boto3
from strands import Agent, ModelRetryStrategy
from strands.hooks import AfterModelCallEvent, BeforeModelCallEvent, HookProvider
from strands.models import BedrockModel
from strands.types.exceptions import (
    EventLoopException,
    MaxTokensReachedException,
    ModelThrottledException,
    StructuredOutputException,
)

from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.telemetry import ModelUsageLog

logger = logging.getLogger(__name__)


class ModelCallBudgetExceeded(RuntimeError):
    pass


class ModelCallLimit(HookProvider):
    """Limit the calls that reach the model. Throttled calls have their own limit."""

    def __init__(self, limit=12):
        self.remaining = limit

    def register_hooks(self, registry):
        registry.add_callback(BeforeModelCallEvent, self.before_model)
        registry.add_callback(AfterModelCallEvent, self.after_model)

    def before_model(self, event):
        self.remaining -= 1
        if self.remaining < 0:
            raise ModelCallBudgetExceeded("Model call budget exceeded")

    def after_model(self, event):
        if isinstance(event.exception, ModelThrottledException):
            self.remaining += 1


def retry_strategy():
    """Wait out a per-minute quota for up to four minutes. A random start spreads calls out."""
    return ModelRetryStrategy(max_attempts=8, initial_delay=random.randint(4, 8), max_delay=60)


MODEL_DEFAULTS = {
    "intake": ("us.anthropic.claude-sonnet-4-6", 8192),
    "plan": ("us.anthropic.claude-sonnet-4-6", 16384),
    "research": ("us.anthropic.claude-haiku-4-5-20251001-v1:0", 4096),
    "write": ("us.anthropic.claude-sonnet-4-6", 8192),
    "verify": ("us.anthropic.claude-sonnet-4-6", 4096),
}


# Names used before the pipeline replaced the orchestrator; existing deployments may set them.
FORMER_ROLES = {"intake": "vision", "write": "composition", "verify": "review"}
RETIRED_SETTINGS = ("BEDROCK_ORCHESTRATOR_MODEL_ID", "BEDROCK_DIAGRAM_MODEL_ID")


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
        retry_strategy=retry_strategy(),
        hooks=[ModelCallLimit(max_model_calls), ModelUsageLog(role, model_id)],
        **kwargs,
    )


# One answer, plus room to correct a reply that does not match the schema.
STRUCTURED_CALLS = 2


def structured_call(role, system_prompt, content, output_model, *, cache=False):
    """Ask once for one typed answer. There are no tools, so the model cannot act.

    Raises StageOutputError when the model answers but not usably, so a stage can retry.
    """
    system = system_prompt
    if cache:
        # Covers the output schema too, which precedes the system prompt in the request.
        system = [{"text": system_prompt}, {"cachePoint": {"type": "default"}}]
    agent = create_agent(STRUCTURED_CALLS, role=role, tools=[], system_prompt=system)
    try:
        answer = agent(content, structured_output_model=output_model).structured_output
    except Exception as exc:
        cause = exc
        while isinstance(cause, EventLoopException):
            cause = cause.original_exception
        unusable = (MaxTokensReachedException, StructuredOutputException, ModelCallBudgetExceeded)
        if isinstance(cause, unusable):
            raise StageOutputError(f"No usable {role} output: {type(cause).__name__}") from None
        raise
    if not isinstance(answer, output_model):
        raise StageOutputError(f"No structured {role} output")
    return answer

"""Bound model work and suppress default console output of private source material."""

import os

import boto3
from strands import Agent
from strands.hooks import BeforeModelCallEvent, HookProvider
from strands.models import BedrockModel
from strands.tools.executors import SequentialToolExecutor


class ModelCallLimit(HookProvider):
    def __init__(self, limit=12):
        self.remaining = limit

    def register_hooks(self, registry):
        registry.add_callback(BeforeModelCallEvent, self.before_model)

    def before_model(self, event):
        self.remaining -= 1
        if self.remaining < 0:
            raise RuntimeError("Model call budget exceeded")


def create_agent(max_model_calls=12, *, vision=False, **kwargs):
    model_id = os.environ["BEDROCK_MODEL_ID"]
    if vision:
        model_id = os.environ.get("BEDROCK_VISION_MODEL_ID", model_id)
    return Agent(
        model=BedrockModel(
            model_id=model_id,
            boto_session=boto3.Session(
                region_name=os.environ.get("AWS_REGION", "us-east-2")
            ),
            max_tokens=8192,
        ),
        callback_handler=None,
        # A model may request several tools at once; keep save/review/render ordered.
        tool_executor=SequentialToolExecutor(),
        hooks=[ModelCallLimit(max_model_calls)],
        **kwargs,
    )

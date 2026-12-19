"""One structured log line per model call: token counts and timing, never content."""

import json
import logging
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar

from strands.hooks import AfterModelCallEvent, BeforeModelCallEvent, HookProvider

logger = logging.getLogger("studycore.usage")
logger.setLevel(logging.INFO)
if not logger.handlers:
    # The host only surfaces warnings by default; usage lines must reach its log stream.
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False

_job_id: ContextVar[str] = ContextVar("studycore_job_id", default="unknown")


@contextmanager
def job_usage(job_id: str):
    """Tag every model call made inside this block with the job."""
    token = _job_id.set(job_id)
    try:
        yield
    finally:
        _job_id.reset(token)


class ModelUsageLog(HookProvider):
    def __init__(self, stage: str, model_id: str):
        self.stage, self.model_id = stage, model_id
        self.job_id = _job_id.get()
        self.started = None

    def register_hooks(self, registry):
        registry.add_callback(BeforeModelCallEvent, self.before_model)
        registry.add_callback(AfterModelCallEvent, self.after_model)

    def before_model(self, event):
        self.started = time.monotonic()

    def after_model(self, event):
        response = event.stop_response
        usage = (response.message.get("metadata") or {}).get("usage", {}) if response else {}
        elapsed = 0 if self.started is None else time.monotonic() - self.started
        logger.info(
            json.dumps(
                {
                    "event": "model_usage",
                    "job_id": self.job_id,
                    "stage": self.stage,
                    "model_id": self.model_id,
                    "input_tokens": usage.get("inputTokens", 0),
                    "output_tokens": usage.get("outputTokens", 0),
                    "cache_read_tokens": usage.get("cacheReadInputTokens", 0),
                    "cache_write_tokens": usage.get("cacheWriteInputTokens", 0),
                    "latency_ms": round(elapsed * 1000),
                    "stop_reason": response.stop_reason if response else "error",
                    "error_type": type(event.exception).__name__ if event.exception else "",
                }
            )
        )

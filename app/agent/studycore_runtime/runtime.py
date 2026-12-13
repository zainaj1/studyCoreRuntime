"""Identifier-only admission; AgentCore tracks work after acknowledgement."""

import logging
import threading

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from studycore_runtime.agents.orchestrator import run_job
from studycore_runtime.services.job_status import JobContext, JobStatusStore

app = BedrockAgentCoreApp()
logger = logging.getLogger(__name__)


def _work(job, store, task_id):
    try:
        store.complete(run_job(job))
    except Exception as exc:  # noqa: BLE001 - terminal job boundary
        logger.exception(
            "generation_failed job_id=%s error_type=%s",
            job.job_id,
            type(exc).__name__,
        )
        try:
            store.fail()
        except Exception as status_error:  # noqa: BLE001 - log failure without leaking SDK details
            logger.error(
                "status_write_failed job_id=%s error_type=%s",
                job.job_id,
                type(status_error).__name__,
            )
    finally:
        app.complete_async_task(task_id)


@app.entrypoint
def invoke(payload):
    if not isinstance(payload, dict) or set(payload) != {"userId", "jobId"}:
        raise ValueError("Expected only userId and jobId")
    job = JobContext(payload["userId"], payload["jobId"])
    store = JobStatusStore(job)
    receipt = {"userId": job.user_id, "jobId": job.job_id, "status": "ACCEPTED"}
    if not store.claim():
        return receipt
    task_id = None
    try:
        task_id = app.add_async_task("studycore_generation", {"job_id": job.job_id})
        threading.Thread(target=_work, args=(job, store, task_id), daemon=True).start()
    except Exception:
        try:
            store.fail()
        finally:
            if task_id is not None:
                app.complete_async_task(task_id)
        raise
    return receipt


if __name__ == "__main__":
    app.run()

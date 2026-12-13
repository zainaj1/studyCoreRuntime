"""The single durable progress record; conditional writes prevent duplicate work."""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


@dataclass(frozen=True)
class JobContext:
    user_id: str
    job_id: str

    def __post_init__(self):
        for value in (self.user_id, self.job_id):
            if not isinstance(value, str) or str(UUID(value)) != value:
                raise ValueError("Canonical userId and jobId UUIDs are required")

    @property
    def prefix(self):
        return f"users/{self.user_id}/jobs/{self.job_id}/"


class JobStatusStore:
    def __init__(self, job, *, client=None, bucket=None):
        self.job = job
        self.bucket = bucket or os.environ["DOCUMENTS_BUCKET"]
        self.key = job.prefix + "status.json"
        self.client = client or boto3.client(
            "s3",
            config=Config(
                connect_timeout=3,
                read_timeout=5,
                retries={"mode": "standard", "total_max_attempts": 2},
            ),
        )
        self.etag = None

    def read(self):
        result = self.client.get_object(Bucket=self.bucket, Key=self.key)
        with result["Body"] as body:
            data = body.read(16385)
        if len(data) > 16384:
            raise ValueError("Invalid job status")
        state = json.loads(data)
        if state.get("jobId") != self.job.job_id:
            raise ValueError("Job status identity mismatch")
        return state, result["ETag"]

    def claim(self):
        state, etag = self.read()
        if state["status"] in {"PROCESSING", "COMPLETED"}:
            return False
        if state["status"] != "STARTING":
            raise ValueError("Job cannot be started from its current state")
        try:
            self._write("PROCESSING", etag)
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
            state, _ = self.read()
            if state["status"] not in {"PROCESSING", "COMPLETED"}:
                raise ValueError("Job claim changed; inspect status") from None
            return False
        return True

    def _write(self, status, etag, **fields):
        state = {
            "jobId": self.job.job_id,
            "status": status,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            **fields,
        }
        result = self.client.put_object(
            Bucket=self.bucket,
            Key=self.key,
            Body=json.dumps(state).encode(),
            ContentType="application/json",
            IfMatch=etag,
        )
        self.etag = result["ETag"]

    def complete(self, artifact):
        expected = self.job.prefix + "outputs/study-guide.pdf"
        if (
            artifact.get("job_id") != self.job.job_id
            or artifact.get("artifact_key") != expected
            or artifact.get("status") != "generated"
            or artifact.get("content_type") != "application/pdf"
        ):
            raise ValueError("No verified PDF tool result")
        metadata = self.client.head_object(Bucket=self.bucket, Key=expected)
        if (
            metadata["ContentLength"] <= 0
            or metadata["ContentLength"] != artifact.get("size_bytes")
            or metadata.get("ContentType", "").split(";")[0] != "application/pdf"
        ):
            raise ValueError("Generated PDF metadata does not match")
        self._write("COMPLETED", self.etag, artifacts=["outputs/study-guide.pdf"])

    def fail(self):
        self._write(
            "FAILED",
            self.etag,
            error={
                "code": "GENERATION_FAILED",
                "message": "Generation failed. Inspect runtime logs using the job ID.",
            },
        )

import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError
from strands.types.collections import PaginatedList

from studycore_runtime import runtime
from studycore_runtime.services.job_intake import download_source, intake_job
from studycore_runtime.services.job_status import JobContext, JobStatusStore
from studycore_runtime.tools.job_gateway import OPERATIONS, JobGateway

JOB = JobContext(
    "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
)
SOURCE = "00000000-0000-0000-0000-000000000003"


def status_response(status):
    return {
        "Body": io.BytesIO(
            json.dumps({"jobId": JOB.job_id, "status": status}).encode()
        ),
        "ETag": "start",
    }


class StatusTests(unittest.TestCase):
    def store(self, status="STARTING"):
        client = MagicMock()
        client.get_object.return_value = status_response(status)
        client.put_object.return_value = {"ETag": "processing"}
        return JobStatusStore(JOB, client=client, bucket="test-bucket"), client

    def test_claim_is_conditional_and_duplicate_does_no_work(self):
        store, client = self.store()
        self.assertTrue(store.claim())
        args = client.put_object.call_args.kwargs
        self.assertEqual(args["IfMatch"], "start")
        self.assertEqual(json.loads(args["Body"])["status"], "PROCESSING")
        for state in ("PROCESSING", "COMPLETED"):
            store, client = self.store(state)
            self.assertFalse(store.claim())
            client.put_object.assert_not_called()

    def test_competing_claim_rechecks_status(self):
        store, client = self.store()
        client.get_object.side_effect = [
            status_response("STARTING"),
            status_response("PROCESSING"),
        ]
        client.put_object.side_effect = ClientError(
            {
                "Error": {"Code": "PreconditionFailed"},
                "ResponseMetadata": {"HTTPStatusCode": 412},
            },
            "PutObject",
        )
        self.assertFalse(store.claim())

    def test_complete_verifies_pdf_and_uses_claim_etag(self):
        store, client = self.store()
        store.claim()
        artifact = {
            "job_id": JOB.job_id,
            "artifact_key": JOB.prefix + "outputs/study-guide.pdf",
            "status": "generated",
            "size_bytes": 12,
            "content_type": "application/pdf",
        }
        client.head_object.return_value = {
            "ContentLength": 12,
            "ContentType": "application/pdf",
        }
        store.complete(artifact)
        self.assertEqual(client.put_object.call_args.kwargs["IfMatch"], "processing")
        self.assertEqual(
            json.loads(client.put_object.call_args.kwargs["Body"])["artifacts"],
            ["outputs/study-guide.pdf"],
        )
        client.head_object.return_value["ContentLength"] = 0
        with self.assertRaises(ValueError):
            store.complete(artifact)

    def test_acknowledges_before_background_work_and_tracks_task(self):
        with (
            patch.object(runtime, "JobStatusStore") as factory,
            patch.object(runtime.threading, "Thread") as thread,
            patch.object(runtime.app, "add_async_task", return_value=7) as register,
            patch.object(runtime, "run_job") as work,
        ):
            receipt = runtime.invoke({"userId": JOB.user_id, "jobId": JOB.job_id})
            self.assertEqual(receipt["status"], "ACCEPTED")
            register.assert_called_once()
            thread.return_value.start.assert_called_once()
            work.assert_not_called()
            self.assertEqual(thread.call_args.kwargs["args"][2], 7)
            factory.return_value.claim.return_value = False
            runtime.invoke({"userId": JOB.user_id, "jobId": JOB.job_id})
            self.assertEqual(thread.call_count, 1)

    def test_failed_work_records_traceback_and_releases_async_task(self):
        store = MagicMock()
        with (
            patch.object(
                runtime, "run_job", side_effect=RuntimeError("private source")
            ),
            patch.object(runtime.app, "complete_async_task") as complete,
            self.assertLogs(runtime.logger) as logs,
        ):
            runtime._work(JOB, store, 7)
        store.fail.assert_called_once()
        store.complete.assert_not_called()
        complete.assert_called_once_with(7)
        self.assertIn("Traceback (most recent call last)", str(logs.output))
        self.assertEqual(len(logs.output), 1)

    def test_strict_payload_rejects_prompts_files_and_non_uuid_identity(self):
        with patch.object(runtime, "JobStatusStore") as store:
            for payload in (
                {"prompt": "hello"},
                {"userId": JOB.user_id, "jobId": JOB.job_id, "files": []},
                {"userId": "not-a-uuid", "jobId": JOB.job_id},
            ):
                with self.assertRaises(ValueError):
                    runtime.invoke(payload)
            store.assert_not_called()


class BoundGatewayTests(unittest.TestCase):
    def gateway(self):
        client = MagicMock()
        names = [
            SimpleNamespace(
                tool_name=f"studycore-dev-{name.replace('_', '-')}___{name}"
            )
            for name in OPERATIONS
        ]
        client.list_tools_sync.return_value = PaginatedList(names, token=None)
        return JobGateway(client, JOB), client

    def test_injects_identity_and_rejects_overrides(self):
        gateway, client = self.gateway()
        client.call_tool_sync.return_value = {
            "status": "success",
            "content": [{"text": json.dumps({"job_id": JOB.job_id, "items": []})}],
        }
        gateway.call("list_inputs")
        self.assertEqual(
            client.call_tool_sync.call_args.args[2],
            {"user_id": JOB.user_id, "job_id": JOB.job_id},
        )
        with self.assertRaises(ValueError):
            gateway.call("list_inputs", user_id="other")

    def test_errors_and_cross_job_results_are_rejected(self):
        gateway, client = self.gateway()
        for data in (
            {"job_id": "other"},
            {"error": {"code": "failed"}},
            {"job_id": JOB.job_id, "artifact_key": "users/other/output.pdf"},
        ):
            client.call_tool_sync.return_value = {
                "status": "success",
                "structuredContent": data,
            }
            with self.assertRaises(RuntimeError):
                gateway.call("generate_pdf")

    def test_source_snapshot_is_used_for_reads_and_rendering(self):
        source = {
            "source_id": SOURCE,
            "file_name": SOURCE + ".txt",
            "content_type": "text/plain",
            "size_bytes": 5,
            "etag": "etag",
            "version_id": "version",
        }
        gateway = MagicMock(job=JOB)
        gateway.call.side_effect = [
            {"items": [source]},
            {
                "artifact_key": JOB.prefix + "inputs/" + SOURCE + ".txt",
                "content": "notes",
            },
            {"status": "saved"},
        ]
        result = intake_job(gateway)
        self.assertEqual(result["sources"][0]["text"], "notes")
        self.assertEqual(gateway.sources, [source])
        self.assertEqual(
            gateway.call.call_args_list[1].kwargs,
            {
                "source_id": SOURCE,
                "file_name": SOURCE + ".txt",
                "etag": "etag",
                "version_id": "version",
            },
        )

    def test_visual_ticket_rejects_redirect_target_before_network(self):
        source = {
            "file_name": SOURCE + ".pdf",
            "content_type": "application/pdf",
            "size_bytes": 5,
            "etag": "etag",
        }
        ticket = {
            "artifact_key": JOB.prefix + "inputs/" + source["file_name"],
            "content_type": source["content_type"],
            "size_bytes": 5,
            "required_headers": {"If-Match": "etag"},
            "download_url": "https://evil.example/file?X-Amz-Expires=300",
        }
        with (
            patch.dict(os.environ, {"DOCUMENTS_BUCKET": "test-bucket"}),
            patch("studycore_runtime.services.job_intake.build_opener") as opener,
        ):
            with self.assertRaises(ValueError):
                download_source(ticket, JOB, source)
            opener.assert_not_called()

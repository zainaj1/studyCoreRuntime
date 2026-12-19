import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from strands.types.exceptions import EventLoopException, MaxTokensReachedException

from studycore_runtime.agents import common
from studycore_runtime.models.extraction import PageBatch, PageReading
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.services import job_intake
from studycore_runtime.services.parallel import MAX_PARALLEL_CALLS, run_parallel
from studycore_runtime.stages import intake
from studycore_runtime.telemetry import _job_id, job_usage


def batch(*numbers, kind="slide"):
    return PageBatch(pages=[PageReading(page=n, kind=kind, text=f"page {n}") for n in numbers])


class ReadPagesTests(unittest.TestCase):
    def test_one_call_reads_the_batch_in_page_order(self):
        with patch.object(intake, "structured_call", return_value=batch(2, 1)) as call:
            readings = intake.read_pages([{"image": 1}, {"image": 2}])
        self.assertEqual([r.page for r in readings], [1, 2])
        self.assertEqual(
            call.call_args.args[2],
            [{"text": "Page 1"}, {"image": 1}, {"text": "Page 2"}, {"image": 2}],
        )

    def test_missing_page_or_cut_off_reply_splits_the_batch(self):
        for first in (batch(1), StageOutputError("cut off")):
            with patch.object(
                intake, "structured_call", side_effect=[first, batch(1), batch(1)]
            ) as call:
                self.assertEqual([r.page for r in intake.read_pages([{}, {}])], [1, 2])
            self.assertEqual(call.call_count, 3)

    def test_unreadable_single_page_fails(self):
        with (
            patch.object(intake, "structured_call", side_effect=StageOutputError("none")),
            self.assertRaises(StageOutputError),
        ):
            intake.read_pages([{}])


class StructuredCallTests(unittest.TestCase):
    def call(self, agent, **options):
        with patch.object(common, "create_agent", return_value=agent) as create:
            return common.structured_call("intake", "Read", "text", PageBatch, **options), create

    def test_has_no_tools_and_caches_only_on_request(self):
        agent = MagicMock(return_value=SimpleNamespace(structured_output=batch(1)))
        _, create = self.call(agent)
        self.assertEqual(create.call_args.kwargs["tools"], [])
        self.assertEqual(create.call_args.kwargs["system_prompt"], "Read")
        _, create = self.call(agent, cache=True)
        self.assertIn("cachePoint", create.call_args.kwargs["system_prompt"][-1])

    def test_only_unusable_answers_can_be_retried(self):
        limit = EventLoopException(EventLoopException(MaxTokensReachedException("private")))
        for agent in (
            MagicMock(side_effect=limit),
            MagicMock(return_value=SimpleNamespace(structured_output=None)),
        ):
            with self.assertRaises(StageOutputError) as caught:
                self.call(agent)
            self.assertNotIn("private", str(caught.exception))
        with self.assertRaises(EventLoopException):
            self.call(MagicMock(side_effect=EventLoopException(ValueError("denied"))))


class ParallelTests(unittest.TestCase):
    def test_bounded_ordered_and_tagged_with_the_job(self):
        running, peak, lock, full = 0, 0, threading.Lock(), threading.Event()

        def work(item):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
                if running == MAX_PARALLEL_CALLS:
                    full.set()
            full.wait(5)
            with lock:
                running -= 1
            return item, _job_id.get()

        with job_usage("job-1"):
            results = run_parallel(work, range(12))
        self.assertEqual(results, [(n, "job-1") for n in range(12)])
        self.assertEqual(peak, MAX_PARALLEL_CALLS)


class IntakeJobTests(unittest.TestCase):
    def setUp(self):
        self.files = {
            "notes.txt": "text/plain", "slides.pdf": "application/pdf", "photo.jpg": "image/jpeg"
        }
        self.pages = {"slides.pdf": 7, "photo.jpg": 1}
        self.cache, self.saved = {}, []
        self.gateway = MagicMock()
        self.gateway.job.prefix = "users/u/jobs/j/"
        self.gateway.call.side_effect = self.call
        for name, fake in (
            ("download_source", lambda _t, _j, source: source["file_name"].encode()),
            ("load_pages", lambda _d, name: [{"image": i} for i in range(self.pages[name])]),
        ):
            patcher = patch.object(job_intake, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, operation, **args):
        if operation == "list_inputs":
            return {"items": [
                {"source_id": f"00000000-0000-0000-0000-00000000000{i}", "file_name": name,
                 "content_type": kind, "size_bytes": 10, "etag": "etag"}
                for i, (name, kind) in enumerate(self.files.items())
            ]}
        if operation == "read_notes":
            return {"artifact_key": "users/u/jobs/j/inputs/notes.txt", "content": "my notes"}
        if operation == "read_artifact":
            if args["content_hash"] not in self.cache:
                raise RuntimeError("Not found")
            return {"content": self.cache[args["content_hash"]]}
        if operation == "save_artifact":
            self.saved.append(args["artifact_type"])
            if args["artifact_type"] == "extraction":
                self.cache[args["content_hash"]] = args["content"]
            return {"status": "saved"}
        return {}

    def read(self, images):
        kind = "notes" if len(images) == 1 else "slide"
        return batch(*range(1, len(images) + 1), kind=kind).pages

    def test_batches_classifies_and_keys_pages_in_upload_order(self):
        with patch.object(job_intake, "read_pages", side_effect=self.read) as read:
            result = job_intake.intake_job(self.gateway)
        self.assertEqual(sorted(len(c.args[0]) for c in read.call_args_list), [1, 2, 5])
        self.assertEqual(
            [p.key for p in result.sources], ["N1", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "N2"]
        )
        self.assertEqual(result.sources[0].text, "my notes")
        self.assertEqual(result.sources[7].label, "slides.pdf, p.7")
        self.assertEqual(result.sources[8].label, "photo.jpg")
        self.assertEqual(self.saved, ["extraction", "extraction", "extracted"])

    def test_same_bytes_are_never_read_twice(self):
        with patch.object(job_intake, "read_pages", side_effect=self.read):
            first = job_intake.intake_job(self.gateway)
        with patch.object(job_intake, "read_pages") as read:
            self.assertEqual(job_intake.intake_job(self.gateway), first)
            read.assert_not_called()
        for content in self.cache.values():
            content["version"] = 0
        with patch.object(job_intake, "read_pages", side_effect=self.read) as read:
            job_intake.intake_job(self.gateway)
            read.assert_called()

    def test_too_many_pages_fail_before_any_model_call(self):
        self.pages["slides.pdf"] = job_intake.MAX_JOB_PAGES
        with (
            patch.object(job_intake, "read_pages") as read,
            self.assertRaisesRegex(ValueError, "at most"),
        ):
            job_intake.intake_job(self.gateway)
        read.assert_not_called()


if __name__ == "__main__":
    unittest.main()

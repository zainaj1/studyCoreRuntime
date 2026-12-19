import importlib.util
import json
import unittest
from pathlib import Path

from strands import Agent

from studycore_runtime.telemetry import ModelUsageLog, job_usage, logger

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/measure_tokens.py"
spec = importlib.util.spec_from_file_location("measure_tokens", SCRIPT)
measure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(measure)


class UsageTests(unittest.TestCase):
    def call(self, turns):
        model = measure.scripted_model({"review": turns})(model_id="review")
        with job_usage("job-1"):
            hooks = [ModelUsageLog("review", "some-model")]
        return Agent(model=model, hooks=hooks, callback_handler=None, system_prompt="Check it")

    def test_each_model_call_is_logged_without_content(self):
        with self.assertLogs(logger) as logs:
            self.call(["private answer"])("private question")
        (record,) = [json.loads(r.getMessage()) for r in logs.records]
        self.assertEqual((record["job_id"], record["stage"]), ("job-1", "review"))
        self.assertGreater(record["input_tokens"], 0)
        self.assertGreater(record["output_tokens"], 0)
        self.assertEqual(record["stop_reason"], "end_turn")
        self.assertNotIn("private", logs.output[0])

    def test_failed_call_is_logged_as_an_error(self):
        with self.assertLogs(logger) as logs, self.assertRaises(Exception):
            self.call([])("question")
        self.assertEqual(json.loads(logs.records[0].getMessage())["stop_reason"], "error")

    def test_replay_covers_every_stage_and_revision_costs_more(self):
        first, revised = (measure.summarize(measure.replay(n)) for n in (0, 1))
        self.assertEqual(
            set(first), {"orchestrator", "vision", "composition", "diagram", "review", "TOTAL"}
        )
        self.assertEqual(first["vision"]["calls"], 5)
        self.assertGreater(revised["TOTAL"]["input_tokens"], first["TOTAL"]["input_tokens"])

    def test_usage_is_read_from_plain_and_wrapped_log_lines(self):
        record = {"event": "model_usage", "job_id": "a", "stage": "review", "input_tokens": 10,
                  "output_tokens": 2, "cache_read_tokens": 5, "cache_write_tokens": 0,
                  "latency_ms": 1500}
        line = json.dumps(record)
        lines = ["noise", "2026-12-19 INFO " + line, json.dumps({"body": line})]
        summary = measure.summarize(measure.usage_lines(lines))
        self.assertEqual(summary["review"]["calls"], 2)
        self.assertIn("| TOTAL | 2 | 20 | 4 | 10 | 0 | 34 | 3.0 |", measure.table(summary))

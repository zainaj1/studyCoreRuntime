"""The whole pipeline with scripted model answers: order, gates and failures."""

import copy
import json
import unittest
from unittest.mock import MagicMock, patch

from studycore_runtime import pipeline
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.services.job_status import JobContext
from studycore_runtime.stages import verify, write
from studycore_runtime.stages.research import Research
from studycore_runtime.stages.write import SectionReply
from tests.test_verify import verdict
from tests.test_write import bullets, extraction, research, section

JOB = JobContext(
    "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
)
PDF = {
    "job_id": JOB.job_id,
    "artifact_key": JOB.prefix + "outputs/study-guide.pdf",
    "status": "generated",
    "content_type": "application/pdf",
    "size_bytes": 12,
}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.events, self.verdicts = [], []
        self.gateway = MagicMock(job=JOB, sources=[{"source_id": "a", "etag": "t"}])
        self.gateway.call.side_effect = self.call_gateway
        self.pdf = PDF
        replacements = (
            (pipeline, "intake_job", lambda _: extraction()),
            (pipeline, "plan_lesson", lambda _: research().plan),
            (pipeline, "research_gaps", lambda *_: research()),
            (write, "structured_call", self.call_writer),
            (verify, "structured_call", self.call_verifier),
        )
        for module, name, replacement in replacements:
            patcher = patch.object(module, name, side_effect=replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call_gateway(self, operation, **arguments):
        self.events.append(operation)
        if operation == "save_artifact":
            self.events[-1] += ":" + arguments["artifact_type"]
            self.saved = arguments["content"]
            return {"status": "saved"}
        if operation == "clean_figures":
            return {"figures": [{"figure_id": "S1.2", "accepted": True}]}
        return self.pdf

    def call_writer(self, role, prompt, content, model, *, cache=False):
        self.events.append(role)
        request = json.loads(content)
        if model is not SectionReply:
            cited = {"text": "All in all", "claims": ["c1"]}
            quiz = {"question": "q", "answer": "a", "claims": ["c2"]}
            return model(subtitle="s", tldr=cited, summary=cited, self_quiz=[quiz, quiz])
        claim = "c1" if "c1" in request["claims"] else "c2"
        blocks = [bullets(*[("fact", f"Fact {n} from {claim}", [claim]) for n in range(6)])]
        if "available_photo" in request:
            blocks.append({"type": "slide_figure", "figure_id": "S1.2", "caption": "c", "alt": "a",
                           "claims": [claim]})
        return SectionReply(**section(*blocks))

    def call_verifier(self, role, prompt, content, model):
        if model is verify.Repairs:
            self.events.append("repair")
            items = [{**item, "content": {**item["content"], "text": "Corrected"}}
                     for item in json.loads(content)["items"]]
            return model.model_validate({"items": items})
        self.events.append(role)
        answer = self.verdicts.pop(0) if self.verdicts else verdict()
        if isinstance(answer, Exception):
            raise answer
        return answer

    def run_pipeline(self):
        return pipeline.run_pipeline(self.gateway, JOB.job_id)

    def test_stages_run_in_order_and_the_guide_is_complete(self):
        with self.assertLogs("studycore_runtime", "INFO"):
            self.assertEqual(self.run_pipeline().model_dump(), PDF)
        self.assertEqual(self.events, [
            "save_artifact:plan", "save_artifact:research", "save_artifact:plan", "clean_figures",
            "write", "write", "verify", "verify", "write", "verify",
            "save_artifact:study_guide", "generate_pdf",
        ])
        notes = [b for s in self.saved["sections"] for b in s["blocks"]
                 if b.get("variant") == "check_with_prof"]
        # The writer forgot both, so code added them: the conflict and the open question.
        self.assertEqual([n["claims"] for n in notes], [["c3", "c4"], []])
        self.assertIn("S1", {s["key"] for s in self.saved["sources"]})

    def test_only_the_failing_item_is_repaired(self):
        self.verdicts = [verdict("b1.1")]
        with self.assertLogs("studycore_runtime", "WARNING"):
            self.run_pipeline()
        self.assertEqual(self.events.count("write"), 2 + 1)
        self.assertEqual(self.events.count("repair"), 1)
        self.assertIn("Corrected", json.dumps(self.saved))
        self.assertEqual(self.events.count("verify"), 2 + 1 + 1)

    def test_unverified_guide_is_never_rendered(self):
        self.verdicts = [StageOutputError("no verdict")] * 8
        with self.assertLogs("studycore_runtime") as logs, self.assertRaises(RuntimeError):
            self.run_pipeline()
        self.assertNotIn("generate_pdf", self.events)
        self.assertNotIn("save_artifact:study_guide", self.events)
        self.assertIn("stage=verify", logs.output[-1])

    def test_rejected_text_never_reaches_the_guide(self):
        wrong = [f"b1.{n}" for n in range(1, 7)]
        self.verdicts = [verdict(*wrong)] * 6
        with self.assertLogs("studycore_runtime"):
            self.run_pipeline()
        self.assertNotIn("Fact 1 from", json.dumps(self.saved["sections"]))

    def test_invalid_receipt_is_not_success(self):
        for change in ({"status": "failed"}, {"artifact_key": "users/x"}, {"size_bytes": 0},
                       {"content_type": "text/html"}, {"job_id": "other"}):
            self.pdf = {**PDF, **change}
            with (
                self.subTest(change), self.assertLogs("studycore_runtime"),
                self.assertRaises((RuntimeError, ValueError)),
            ):
                self.run_pipeline()

    def test_errors_name_the_stage_without_quoting_content(self):
        with (
            patch.object(pipeline, "intake_job", side_effect=ValueError("private notes")),
            self.assertLogs(pipeline.logger) as logs, self.assertRaises(ValueError),
        ):
            self.run_pipeline()
        self.assertIn("stage=intake error_type=ValueError", logs.output[0])
        self.assertNotIn("private", str(logs.output))

    def test_research_is_saved_only_when_there_was_a_question(self):
        lesson = research()
        plan = lesson.plan.model_copy(update={"gaps": []})
        pipeline.research_gaps.side_effect = lambda *_: Research(plan=plan)
        self.assertEqual(pipeline.research(self.gateway, plan, extraction()).plan, plan)
        self.assertEqual(self.events, [])

    def test_gateway_session_closes_after_success_and_failure(self):
        for pdf in (PDF, {}):
            self.pdf = copy.deepcopy(pdf)
            session = MagicMock()
            session.__exit__.return_value = False
            with (
                patch.object(pipeline, "create_gateway_client", return_value=session),
                patch.object(pipeline, "JobGateway", return_value=self.gateway),
                self.assertLogs("studycore_runtime", "INFO"),
            ):
                if pdf:
                    self.assertEqual(pipeline.run_job(JOB), PDF)
                else:
                    with self.assertRaises(ValueError):
                        pipeline.run_job(JOB)
            session.__exit__.assert_called_once()

import unittest
from unittest.mock import MagicMock, patch

from strands.types.exceptions import MaxTokensReachedException

from studycore_runtime import pipeline
from studycore_runtime.models.extraction import Extraction, SourcePage
from studycore_runtime.models.ledger import LessonPlan
from studycore_runtime.models.stages import Review, StageOutputError
from studycore_runtime.services.job_status import JobContext

JOB = JobContext(
    "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
)
APPROVED = Review(approved=True)
REJECTED = Review(approved=False, issues=["Correct the cited passage"])
PDF = {
    "job_id": JOB.job_id,
    "artifact_key": JOB.prefix + "outputs/study-guide.pdf",
    "status": "generated",
    "content_type": "application/pdf",
    "size_bytes": 12,
}


def extraction(text="Plants make sugar"):
    page = SourcePage(key="N1", source_id="source", file_name="notes.txt", kind="notes", text=text)
    return Extraction(sources=[page])


def lesson():
    return LessonPlan(
        title="Photosynthesis", scope="How plants make sugar",
        sections=[{"id": "sec1", "title": "Basics", "goal": "Explain", "claim_ids": ["c1"]}],
        claims=[{"id": "c1", "text": "Plants make sugar", "sources": ["N1"],
                 "source_kind": "notes", "topic": "sec1"}],
    )


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.stages = MagicMock()
        self.stages.intake_job.return_value = extraction()
        self.stages.plan_lesson.return_value = lesson()
        self.stages.compose_notes.side_effect = [{"title": f"Draft {i}"} for i in (1, 2, 3)]
        self.stages.review_materials.return_value = APPROVED
        self.stages.assemble_document.return_value = PDF
        for name in ("intake_job", "plan_lesson", "compose_notes", "review_materials", "assemble_document"):
            patcher = patch.object(pipeline, name, getattr(self.stages, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_pipeline(self):
        gateway = MagicMock(job=JOB)
        gateway.call.return_value = {"status": "saved"}
        return pipeline.run_pipeline(gateway, JOB.job_id)

    def order(self):
        return [call[0] for call in self.stages.mock_calls]

    def test_stages_run_once_in_order(self):
        self.assertEqual(self.run_pipeline().model_dump(), PDF)
        self.assertEqual(
            self.order(),
            ["intake_job", "plan_lesson", "compose_notes", "review_materials", "assemble_document"],
        )

    def test_rewrite_gets_previous_guide_and_exact_issues(self):
        self.stages.review_materials.side_effect = [REJECTED, APPROVED]
        self.run_pipeline()
        first, second = self.stages.compose_notes.call_args_list
        self.assertEqual(first.args[2], "")
        self.assertIsNone(first.kwargs["previous_guide"])
        self.assertEqual(second.args[2], '["Correct the cited passage"]')
        self.assertEqual(second.kwargs["previous_guide"], {"title": "Draft 1"})
        # Budgets are per job, so rewrites share the same search and diagram limits.
        self.assertIs(first.kwargs["research"], second.kwargs["research"])
        self.assertIs(first.kwargs["diagrams"], second.kwargs["diagrams"])
        self.assertEqual(self.stages.review_materials.call_args.args[1], {"title": "Draft 2"})

    def test_rejected_guide_is_never_rendered(self):
        self.stages.review_materials.return_value = REJECTED
        with self.assertLogs(pipeline.logger) as logs, self.assertRaises(RuntimeError):
            self.run_pipeline()
        self.assertEqual(self.stages.compose_notes.call_count, 3)
        self.stages.assemble_document.assert_not_called()
        self.assertIn("workflow_incomplete job_id=" + JOB.job_id, logs.output[-1])
        self.assertIn("open_issues=1", logs.output[-1])
        with self.assertRaises(RuntimeError):
            pipeline.render(MagicMock(), REJECTED)
        self.stages.assemble_document.assert_not_called()

    def test_unusable_draft_spends_one_of_three_attempts(self):
        self.stages.compose_notes.side_effect = [
            StageOutputError("nothing saved"), MaxTokensReachedException("limit"), {"title": "Guide"}
        ]
        with self.assertLogs(pipeline.logger, "WARNING"):
            self.run_pipeline()
        self.stages.assemble_document.assert_called_once()
        self.stages.compose_notes.side_effect = StageOutputError("nothing saved")
        self.stages.compose_notes.reset_mock()
        with self.assertLogs(pipeline.logger), self.assertRaises(RuntimeError):
            self.run_pipeline()
        self.assertEqual(self.stages.compose_notes.call_count, 3)

    def test_missing_verdict_is_retried_once_then_fails(self):
        self.stages.review_materials.side_effect = [StageOutputError("no verdict"), APPROVED]
        with self.assertLogs(pipeline.logger, "WARNING"):
            self.run_pipeline()
        self.stages.assemble_document.reset_mock()
        self.stages.compose_notes.side_effect = [{"title": "Guide"}]
        self.stages.review_materials.side_effect = StageOutputError("no verdict")
        self.stages.review_materials.reset_mock()
        with self.assertLogs(pipeline.logger), self.assertRaises(RuntimeError):
            self.run_pipeline()
        self.assertEqual(self.stages.review_materials.call_count, 2)
        self.stages.assemble_document.assert_not_called()

    def test_other_errors_end_the_job_and_name_the_stage(self):
        self.stages.compose_notes.side_effect = ValueError("private source text")
        with self.assertLogs(pipeline.logger) as logs, self.assertRaises(ValueError):
            self.run_pipeline()
        self.assertEqual(self.stages.compose_notes.call_count, 1)
        self.assertIn("stage=write error_type=ValueError", logs.output[0])
        self.assertNotIn("private", str(logs.output))

    def test_verifier_gets_web_evidence_without_changing_the_extraction(self):
        source = extraction()
        before = source.model_dump()
        research = MagicMock()
        research.evidence.return_value = [{"query": "topic"}]
        pipeline.verify(lesson(), source, pipeline.Draft(guide={}), research)
        evidence = self.stages.review_materials.call_args.args[0]
        self.assertEqual(evidence["research"], [{"query": "topic"}])
        self.assertEqual(source.model_dump(), before)

    def test_validation_errors_do_not_quote_source_material(self):
        with self.assertRaises(ValueError) as caught:
            extraction(text=["private notes"])
        self.assertNotIn("private", str(caught.exception))

    def test_gateway_session_closes_after_success_and_failure(self):
        for outcome in (None, RuntimeError("intake failed")):
            self.stages.intake_job.side_effect = outcome
            self.stages.compose_notes.side_effect = None
            self.stages.compose_notes.return_value = {"title": "Guide"}
            session = MagicMock()
            session.__exit__.return_value = False
            with (
                patch.object(pipeline, "create_gateway_client", return_value=session),
                patch.object(pipeline, "JobGateway") as factory,
            ):
                factory.return_value.call.return_value = {"status": "saved"}
                if outcome is None:
                    self.assertEqual(pipeline.run_job(JOB), PDF)
                else:
                    with self.assertLogs(pipeline.logger), self.assertRaises(RuntimeError):
                        pipeline.run_job(JOB)
            session.__exit__.assert_called_once()

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.orchestrator import (
    JobWorkflow,
    create_orchestrator,
    run_job,
)
from studycore_runtime.agents.review_agent import Review, review_materials
from studycore_runtime.services.job_status import JobContext

JOB = JobContext(
    "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
)


class SpecialistTests(unittest.TestCase):
    def test_model_cannot_choose_identity(self):
        with patch("studycore_runtime.agents.orchestrator.create_agent") as agent:
            create_orchestrator(JobWorkflow(MagicMock()))
        tools = agent.call_args.kwargs["tools"]
        self.assertEqual(len(tools), 4)
        for tool in tools:
            properties = tool.tool_spec["inputSchema"]["json"].get("properties", {})
            self.assertFalse(
                {"user_id", "job_id", "files", "object_key"} & properties.keys()
            )

    def test_pdf_requires_review_and_actual_result(self):
        gateway = MagicMock(job=JOB)
        workflow = JobWorkflow(gateway)
        with self.assertRaises(RuntimeError):
            workflow.document()
        workflow.approved = True
        gateway.call.return_value = {
            "status": "generated",
            "artifact_key": JOB.prefix + "outputs/study-guide.pdf",
            "content_type": "application/pdf",
            "size_bytes": 12,
            "job_id": JOB.job_id,
        }
        workflow.document()
        workflow.document()
        gateway.call.assert_called_once()
        self.assertEqual(workflow.artifact["size_bytes"], 12)
        gateway.call.return_value = {
            "status": "generated",
            "artifact_key": "other-job/output.pdf",
        }
        with self.assertRaises(RuntimeError):
            assemble_document(gateway)

    def test_composition_must_save_and_each_revision_invalidates_review(self):
        with (
            patch(
                "studycore_runtime.agents.composition_agent.create_agent",
                return_value=MagicMock(return_value="done"),
            ),
            self.assertRaisesRegex(RuntimeError, "without saving"),
        ):
            compose_notes(MagicMock(), {"sources": []})
        workflow = JobWorkflow(MagicMock())
        with self.assertRaises(RuntimeError):
            workflow.compose()
        workflow.extracted = {"sources": []}
        with patch(
            "studycore_runtime.agents.orchestrator.compose_notes",
            return_value={"title": "Guide"},
        ):
            for _ in range(3):
                workflow.approved = True
                workflow.compose()
                self.assertFalse(workflow.approved)
            with self.assertRaises(RuntimeError):
                workflow.compose()

    def test_review_cannot_approve_with_issues_or_without_structured_output(self):
        for verdict in (None, Review(approved=True, issues=["Incorrect statement"])):
            with patch(
                "studycore_runtime.agents.review_agent.create_agent",
                return_value=MagicMock(
                    return_value=SimpleNamespace(structured_output=verdict)
                ),
            ):
                if verdict is None:
                    with self.assertRaises(RuntimeError):
                        review_materials({}, {})
                else:
                    self.assertFalse(review_materials({}, {}).approved)

    def test_gateway_session_closes_on_model_failure_or_false_success(self):
        for outcome in (RuntimeError("model failed"), "I finished"):
            context = MagicMock()
            agent = (
                MagicMock(side_effect=outcome)
                if isinstance(outcome, Exception)
                else MagicMock(return_value=outcome)
            )
            with (
                patch(
                    "studycore_runtime.agents.orchestrator.create_gateway_client",
                    return_value=context,
                ),
                patch("studycore_runtime.agents.orchestrator.JobGateway"),
                patch(
                    "studycore_runtime.agents.orchestrator.JobWorkflow.finish_pending"
                ),
                patch(
                    "studycore_runtime.agents.orchestrator.create_orchestrator",
                    return_value=agent,
                ),
                self.assertRaises(RuntimeError),
            ):
                run_job(JOB)
            context.__exit__.assert_called_once()


class AgentConfigurationTests(unittest.TestCase):
    def test_visual_intake_uses_its_own_model(self):
        import os

        from studycore_runtime.agents.common import create_agent

        with (
            patch.dict(
                os.environ,
                {
                    "BEDROCK_MODEL_ID": "text-model",
                    "BEDROCK_VISION_MODEL_ID": "vision-model",
                },
            ),
            patch("studycore_runtime.agents.common.boto3.Session"),
            patch("studycore_runtime.agents.common.BedrockModel") as model,
            patch("studycore_runtime.agents.common.Agent"),
        ):
            create_agent(vision=True, tools=[])
            self.assertEqual(model.call_args.kwargs["model_id"], "vision-model")
            create_agent(tools=[])
            self.assertEqual(model.call_args.kwargs["model_id"], "text-model")

    def test_agents_use_explicit_model_and_sequential_tools(self):
        import os

        from strands.tools.executors import SequentialToolExecutor

        from studycore_runtime.agents.common import create_agent

        with (
            patch.dict(os.environ, {"BEDROCK_MODEL_ID": "enabled-model"}),
            patch("studycore_runtime.agents.common.boto3.Session"),
            patch("studycore_runtime.agents.common.BedrockModel") as model,
            patch("studycore_runtime.agents.common.Agent") as agent,
        ):
            create_agent(tools=[])
        self.assertEqual(model.call_args.kwargs["model_id"], "enabled-model")
        self.assertIsInstance(
            agent.call_args.kwargs["tool_executor"], SequentialToolExecutor
        )
        self.assertIsNone(agent.call_args.kwargs["callback_handler"])


class WorkflowCompletionTests(unittest.TestCase):
    def test_early_stop_completes_pending_stages_and_revisions(self):
        workflow = JobWorkflow(MagicMock())
        with (
            patch(
                "studycore_runtime.agents.orchestrator.intake_job",
                return_value={"sources": []},
            ),
            patch(
                "studycore_runtime.agents.orchestrator.compose_notes",
                return_value={"title": "Guide"},
            ) as compose,
            patch(
                "studycore_runtime.agents.orchestrator.review_materials",
                side_effect=[
                    Review(approved=False, issues=["Fix labels"]),
                    Review(approved=True),
                ],
            ) as review,
            patch(
                "studycore_runtime.agents.orchestrator.assemble_document",
                return_value={"status": "generated"},
            ) as render,
        ):
            workflow.finish_pending()
            self.assertEqual(workflow.revisions, 2)
            self.assertIn("Fix labels", compose.call_args.args[2])
            self.assertEqual(review.call_count, 2)
            render.assert_called_once()
            self.assertTrue(workflow.approved)
            workflow.finish_pending()
            render.assert_called_once()

    def test_rejected_reviews_never_render_or_exceed_three_compositions(self):
        workflow = JobWorkflow(MagicMock())
        with (
            patch(
                "studycore_runtime.agents.orchestrator.intake_job",
                return_value={"sources": []},
            ),
            patch(
                "studycore_runtime.agents.orchestrator.compose_notes",
                return_value={"title": "Guide"},
            ),
            patch(
                "studycore_runtime.agents.orchestrator.review_materials",
                return_value=Review(approved=False, issues=["Unsupported claim"]),
            ),
            patch("studycore_runtime.agents.orchestrator.assemble_document") as render,
        ):
            workflow.finish_pending()
            self.assertEqual(workflow.revisions, 3)
            self.assertFalse(workflow.approved)
            render.assert_not_called()

    def test_review_gets_latest_evidence_without_mutating_extraction(self):
        workflow = JobWorkflow(MagicMock())
        workflow.extracted = {"sources": [{"source_id": "source"}]}
        workflow.guide = {"title": "Guide"}
        workflow.research.search_fn = lambda **kwargs: [
            {"url": "https://example.edu", "text": "Evidence"}
        ]
        workflow.research.search("topic")
        with patch(
            "studycore_runtime.agents.orchestrator.review_materials",
            return_value=Review(approved=True),
        ) as review:
            workflow.review()
        self.assertEqual(
            review.call_args.args[0]["research"], workflow.research.evidence()
        )
        self.assertNotIn("research", workflow.extracted)

    def test_third_saved_revision_is_reviewed_and_rendered_when_agent_stops(self):
        workflow = JobWorkflow(MagicMock())
        workflow.extracted = {"sources": []}
        workflow.guide = {"title": "Guide"}
        workflow.revisions = 3
        with (
            patch(
                "studycore_runtime.agents.orchestrator.review_materials",
                return_value=Review(approved=True),
            ),
            patch(
                "studycore_runtime.agents.orchestrator.assemble_document",
                return_value={"status": "generated"},
            ) as render,
            patch("studycore_runtime.agents.orchestrator.compose_notes") as compose,
        ):
            workflow.finish_pending()
            render.assert_called_once()
            compose.assert_not_called()

    def test_revision_preserves_guide_and_exact_review_feedback(self):
        workflow = JobWorkflow(MagicMock())
        workflow.extracted = {"sources": []}
        workflow.guide = {"title": "Previous", "sections": []}
        workflow.last_review = Review(approved=False, issues=["Correct the cited passage"])
        with patch("studycore_runtime.agents.orchestrator.compose_notes", return_value={}) as compose:
            workflow.compose("Incorrect paraphrase from orchestrator")
        self.assertEqual(compose.call_args.args[2], '["Correct the cited passage"]')
        self.assertEqual(compose.call_args.kwargs["previous_guide"]["title"], "Previous")

    def test_composition_recovers_once_from_output_limit(self):
        from strands.types.exceptions import MaxTokensReachedException

        gateway = MagicMock()
        gateway.call.return_value = {"status": "saved"}
        calls = []

        def factory(**kwargs):
            def run(prompt):
                calls.append(prompt)
                if len(calls) == 1:
                    raise MaxTokensReachedException("limit")
                save = next(t for t in kwargs["tools"] if t.__name__ == "save_guide")
                save({"title": "Compact guide", "sections": []})
            return run

        with patch("studycore_runtime.agents.composition_agent.create_agent", side_effect=factory):
            result = compose_notes(gateway, {"sources": []})
        self.assertEqual(result["title"], "Compact guide")
        self.assertEqual(len(calls), 2)

    def test_composition_output_limit_recovery_is_bounded(self):
        from strands.types.exceptions import MaxTokensReachedException

        agent = MagicMock(side_effect=MaxTokensReachedException("limit"))
        with patch("studycore_runtime.agents.composition_agent.create_agent", return_value=agent):
            with self.assertRaises(MaxTokensReachedException):
                compose_notes(MagicMock(), {"sources": []})
        self.assertEqual(agent.call_count, 2)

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

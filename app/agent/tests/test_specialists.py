import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.review_agent import review_materials
from studycore_runtime.models.stages import Review, StageOutputError
from studycore_runtime.services.job_status import JobContext

JOB = JobContext(
    "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
)


class SpecialistTests(unittest.TestCase):
    def test_pdf_result_must_belong_to_the_job(self):
        gateway = MagicMock(job=JOB)
        gateway.call.return_value = {
            "status": "generated",
            "artifact_key": "other-job/output.pdf",
        }
        with self.assertRaises(RuntimeError):
            assemble_document(gateway)

    def test_composition_must_save(self):
        with (
            patch(
                "studycore_runtime.agents.composition_agent.create_agent",
                return_value=MagicMock(return_value="done"),
            ),
            self.assertRaisesRegex(StageOutputError, "without saving"),
        ):
            compose_notes(MagicMock(), {"sources": []})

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


class AgentConfigurationTests(unittest.TestCase):
    def test_visual_intake_uses_its_own_model(self):
        import os

        from studycore_runtime.agents.common import create_agent

        with (
            patch.dict(
                os.environ,
                {
                    "BEDROCK_MODEL_ID": "text-model",
                    "BEDROCK_INTAKE_MODEL_ID": "vision-model",
                },
            ),
            patch("studycore_runtime.agents.common.boto3.Session"),
            patch("studycore_runtime.agents.common.BedrockModel") as model,
            patch("studycore_runtime.agents.common.Agent"),
        ):
            create_agent(role="intake", tools=[])
            self.assertEqual(model.call_args.kwargs["model_id"], "vision-model")
            create_agent(role="write", tools=[])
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
            create_agent(role="write", tools=[])
        self.assertEqual(model.call_args.kwargs["model_id"], "enabled-model")
        self.assertIsInstance(
            agent.call_args.kwargs["tool_executor"], SequentialToolExecutor
        )
        self.assertIsNone(agent.call_args.kwargs["callback_handler"])


class CompositionLimitTests(unittest.TestCase):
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

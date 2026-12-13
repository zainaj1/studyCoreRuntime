import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import boto3
from botocore.stub import Stubber

from studycore_runtime.agents.common import MODEL_DEFAULTS, create_agent
from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.diagram_agent import DiagramBuilder
from studycore_runtime.models.diagrams import Diagram
from studycore_runtime.tools.web_research import WebResearch


class ResearchTests(unittest.TestCase):
    def test_sdk_contract_cache_bounds_and_citations(self):
        client = boto3.client(
            "bedrock-agentcore",
            region_name="us-east-2",
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
        research = WebResearch(limit=1)
        research.client = client
        with Stubber(client) as stub:
            stub.add_response(
                "invoke_web_search",
                {
                    "results": [
                        {
                            "title": "Photosynthesis",
                            "url": "https://example.edu/photosynthesis",
                            "text": "Plants convert light energy.",
                        },
                    ]
                },
                {
                    "webSearchId": "web-search.v1",
                    "searchQuery": "photosynthesis",
                    "maxResults": 5,
                },
            )
            result = research.search("photosynthesis")
            self.assertEqual(
                result["results"][0]["url"], "https://example.edu/photosynthesis"
            )
            self.assertIs(result, research.search(" photosynthesis "))
            with self.assertRaises(RuntimeError):
                research.search("another topic")
            self.assertEqual(research.evidence(), [result])
            stub.assert_no_pending_responses()
        for invalid in ("", "x" * 201):
            with self.assertRaises(ValueError):
                research.search(invalid)

    def test_research_evidence_reaches_review_and_is_saved(self):
        gateway = MagicMock()
        gateway.call.return_value = {"status": "saved"}
        research = WebResearch()
        research.client = MagicMock()
        research.client.invoke_web_search.return_value = {
            "results": [
                {
                    "title": "Reference",
                    "url": "https://example.edu",
                    "text": "Evidence",
                },
            ]
        }
        extracted = {"sources": []}

        def factory(**kwargs):
            def run(_):
                tools = {fn.__name__: fn for fn in kwargs["tools"]}
                tools["research_web"]("topic")
                tools["save_guide"](
                    {"title": "Guide", "sections": [{"heading": "Topic"}]}
                )

            return run

        with patch(
            "studycore_runtime.agents.composition_agent.create_agent",
            side_effect=factory,
        ):
            compose_notes(gateway, extracted, research=research)
        self.assertEqual(extracted["research"], research.evidence())
        self.assertEqual(
            gateway.call.call_args_list[0].kwargs["artifact_type"], "research"
        )
        self.assertEqual(
            gateway.call.call_args_list[1].kwargs["artifact_type"], "study_guide"
        )

    def test_role_models_and_token_budgets(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("studycore_runtime.agents.common.boto3.Session"),
            patch("studycore_runtime.agents.common.BedrockModel") as model,
            patch("studycore_runtime.agents.common.Agent"),
        ):
            for role, (model_id, tokens) in MODEL_DEFAULTS.items():
                create_agent(role=role)
                self.assertEqual(model.call_args.kwargs["model_id"], model_id)
                self.assertEqual(model.call_args.kwargs["max_tokens"], tokens)
            with patch.dict(
                os.environ,
                {"BEDROCK_MODEL_ID": "legacy", "BEDROCK_DIAGRAM_MODEL_ID": "diagram"},
            ):
                create_agent(role="diagram")
                self.assertEqual(model.call_args.kwargs["model_id"], "diagram")
                create_agent(role="review")
                self.assertEqual(model.call_args.kwargs["model_id"], "legacy")

    def test_diagram_specialist_is_bounded_and_cached(self):
        diagram = Diagram(
            kind="flowchart",
            title="Process",
            caption="Source redraw",
            source_ids=["source"],
            nodes=[{"id": "A", "label": "Start", "x": 0, "y": 0}],
        )
        builder = DiagramBuilder(limit=1)
        tool = builder.as_tool({"sources": []})
        with patch(
            "studycore_runtime.agents.diagram_agent.create_agent",
            return_value=MagicMock(
                return_value=SimpleNamespace(structured_output=diagram)
            ),
        ) as agent:
            self.assertEqual(tool("Draw the process"), diagram.model_dump())
            tool("Draw the process")
            agent.assert_called_once()
            self.assertEqual(agent.call_args.kwargs["role"], "diagram")
            with self.assertRaises(RuntimeError):
                tool("Draw a different process")

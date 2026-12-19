import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from studycore_runtime.agents.common import (
    MODEL_DEFAULTS,
    create_agent,
    model_id_for,
    warn_about_retired_settings,
)
from studycore_runtime.agents.common import logger as common_logger
from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.diagram_agent import DiagramBuilder
from studycore_runtime.models.diagrams import Diagram
from studycore_runtime.tools.web_research import WebResearch


class ResearchTests(unittest.TestCase):
    def test_gateway_cache_bounds_and_citations(self):
        search = MagicMock(
            return_value=[
                {
                    "title": "Photosynthesis",
                    "url": "https://example.edu/photosynthesis",
                    "text": "Plants convert light energy.",
                }
            ]
        )
        research = WebResearch(limit=1, search_fn=search)
        result = research.search("photosynthesis")
        self.assertEqual(
            result["results"][0]["url"], "https://example.edu/photosynthesis"
        )
        self.assertEqual(result, research.search(" photosynthesis "))
        search.assert_called_once_with(query="photosynthesis", max_results=5)
        self.assertTrue(research.search("another topic")["budget_exhausted"])
        self.assertEqual(research.attempts, 1)
        result["results"].clear()
        self.assertTrue(research.evidence()[0]["results"])
        for invalid in ("", "x" * 201):
            with self.assertRaises(ValueError):
                research.search(invalid)

    def test_search_failure_is_bounded_and_sanitized(self):
        search = MagicMock(side_effect=RuntimeError("PRIVATE ERROR"))
        research = WebResearch(search_fn=search)
        with self.assertLogs(
            "studycore_runtime.tools.web_research", level="WARNING"
        ) as logs:
            result = research.search("topic")
        self.assertTrue(result["unavailable"])
        self.assertNotIn("PRIVATE", str(result) + str(logs.output))
        self.assertEqual(result, research.search("topic"))
        search.assert_called_once()

    def test_malformed_search_entries_do_not_poison_job(self):
        search = MagicMock(
            return_value=[
                None,
                {"url": "https://[invalid"},
                {"url": "javascript:alert(1)"},
                {"url": "https://user:secret@example.com"},
                {"url": "https://example.edu", "title": "A\x00B", "text": "é" * 2000},
            ]
        )
        result = WebResearch(search_fn=search).search("topic")["results"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "AB")
        self.assertEqual(len(result[0]["text"].encode()), 1500)

    def test_research_evidence_reaches_review_and_is_saved(self):
        gateway = MagicMock()
        gateway.call.return_value = {"status": "saved"}
        research = WebResearch(
            search_fn=MagicMock(
                return_value=[
                    {
                        "title": "Reference",
                        "url": "https://example.edu",
                        "text": "Evidence",
                    }
                ]
            )
        )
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
        self.assertEqual(extracted, {"sources": []})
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
                create_agent(role="verify")
                self.assertEqual(model.call_args.kwargs["model_id"], "legacy")

    def test_former_role_settings_still_apply(self):
        old = {"BEDROCK_VISION_MODEL_ID": "old", "BEDROCK_MODEL_ID": "all"}
        with patch.dict(os.environ, old, clear=True):
            self.assertEqual(model_id_for("intake"), "old")
            self.assertEqual(model_id_for("write"), "all")
            os.environ["BEDROCK_INTAKE_MODEL_ID"] = "new"
            self.assertEqual(model_id_for("intake"), "new")
        retired = {"BEDROCK_ORCHESTRATOR_MODEL_ID": "old"}
        with patch.dict(os.environ, retired, clear=True), self.assertLogs(common_logger) as logs:
            warn_about_retired_settings()
        self.assertIn("BEDROCK_ORCHESTRATOR_MODEL_ID", logs.output[0])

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
            self.assertTrue(tool("Draw a different process")["budget_exhausted"])
            agent.assert_called_once()


class CompositionEvidenceTests(unittest.TestCase):
    def test_default_gateway_search_and_diagrams_see_fresh_evidence(self):
        gateway = MagicMock()
        gateway.search_web.return_value = [
            {"url": "https://example.edu", "text": "Evidence"}
        ]
        gateway.call.return_value = {"status": "saved"}
        extracted = {"sources": [{"source_id": "source"}]}
        diagrams = MagicMock()
        snapshots = []

        def diagram_tool(evidence):
            def create_diagram(description: str):
                snapshots.append(evidence["research"])

            return create_diagram

        diagrams.as_tool.side_effect = diagram_tool

        def factory(**kwargs):
            def run(_):
                tools = {fn.__name__: fn for fn in kwargs["tools"]}
                tools["research_web"]("topic")
                tools["create_diagram"]("Draw evidence")
                tools["save_guide"](
                    {"title": "Guide", "sections": [{"heading": "Topic"}]}
                )

            return run

        with patch(
            "studycore_runtime.agents.composition_agent.create_agent",
            side_effect=factory,
        ):
            compose_notes(gateway, extracted, diagrams=diagrams)
        gateway.search_web.assert_called_once_with(query="topic", max_results=5)
        self.assertTrue(snapshots[0][0]["results"])
        self.assertEqual(extracted, {"sources": [{"source_id": "source"}]})

    def test_exhausted_budget_does_not_prevent_save(self):
        gateway = MagicMock()
        gateway.call.return_value = {"status": "saved"}
        research = WebResearch(limit=0, search_fn=gateway.search_web)

        def factory(**kwargs):
            def run(_):
                tools = {fn.__name__: fn for fn in kwargs["tools"]}
                self.assertTrue(tools["research_web"]("topic")["budget_exhausted"])
                tools["save_guide"](
                    {"title": "Guide", "sections": [{"heading": "Topic"}]}
                )

            return run

        with patch(
            "studycore_runtime.agents.composition_agent.create_agent",
            side_effect=factory,
        ):
            self.assertEqual(
                compose_notes(gateway, {"sources": []}, research=research)["title"],
                "Guide",
            )
        gateway.search_web.assert_not_called()

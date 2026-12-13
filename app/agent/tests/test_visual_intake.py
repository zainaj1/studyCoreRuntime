import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from studycore_runtime.agents.intakes_agent import analyze_slide
from studycore_runtime.models.structured_output import Concept, ExtractedContent


class VisualIntakeTests(unittest.TestCase):
    def extracted_content(self, name):
        return ExtractedContent(
            concepts=[
                Concept(
                    name=name,
                    explanation=f"About {name}",
                    source_ids=["notes"],
                    requires_research=True,
                )
            ],
            knowledge_gaps=[f"Explain {name}"],
            suggested_visuals=[f"Diagram of {name}"],
        )

    def test_each_slide_is_analyzed_and_labeled(self):
        first = {"image": {"format": "png", "source": {"bytes": b"first"}}}
        second = {"image": {"format": "png", "source": {"bytes": b"second"}}}
        extractions = [
            self.extracted_content("First"),
            self.extracted_content("Second"),
        ]
        agent = MagicMock(
            side_effect=[
                SimpleNamespace(structured_output=extracted)
                for extracted in extractions
            ]
        )
        with (
            patch(
                "studycore_runtime.agents.intakes_agent.load_visuals",
                return_value=[
                    ("Slide 1", first),
                    ("Slide 2", second),
                ],
            ),
            patch(
                "studycore_runtime.agents.intakes_agent.create_agent",
                return_value=agent,
            ) as constructor,
        ):
            result = analyze_slide("lecture.pptx")
        self.assertEqual(constructor.call_args.kwargs["tools"], [])
        self.assertIsInstance(result, ExtractedContent)
        self.assertEqual(
            [concept.name for concept in result.concepts], ["First", "Second"]
        )
        self.assertEqual(
            [concept.source_ids for concept in result.concepts],
            [["lecture.pptx#Slide 1"], ["lecture.pptx#Slide 2"]],
        )
        self.assertEqual(result.knowledge_gaps, ["Explain First", "Explain Second"])
        self.assertEqual(
            result.suggested_visuals, ["Diagram of First", "Diagram of Second"]
        )
        for call in agent.call_args_list:
            self.assertIs(call.kwargs["structured_output_model"], ExtractedContent)
        self.assertEqual(agent.call_args_list[0].args[0][1], first)
        self.assertEqual(agent.call_args_list[1].args[0][1], second)
        self.assertEqual(agent.messages.clear.call_count, 2)

    def test_missing_structured_output_fails_explicitly(self):
        agent = MagicMock(return_value=SimpleNamespace(structured_output=None))
        with (
            patch(
                "studycore_runtime.agents.intakes_agent.create_agent",
                return_value=agent,
            ),
            patch(
                "studycore_runtime.agents.intakes_agent.load_visuals",
                return_value=[("Page 1", {})],
            ),
            self.assertRaisesRegex(ValueError, "Page 1"),
        ):
            analyze_slide("notes.pdf")

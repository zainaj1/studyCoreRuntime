import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from agents.intakes_agent import analyze_slide, process_notes
from models.structured_output import Concept, ExtractedContent
from main import invoke


class VisualIntakeTests(unittest.TestCase):
    def extracted_content(self, name):
        return ExtractedContent(
            concepts=[Concept(name=name, explanation=f"About {name}",
                              source_ids=["notes"], requires_research=True)],
            knowledge_gaps=[f"Explain {name}"],
            suggested_visuals=[f"Diagram of {name}"],
        )

    def test_notes_return_structured_content(self):
        extracted = self.extracted_content("Gravity")
        agent = MagicMock(return_value=SimpleNamespace(structured_output=extracted))
        with patch("agents.intakes_agent.Agent", return_value=agent):
            result = process_notes("Gravity notes")
        self.assertIs(result, extracted)
        agent.assert_called_once_with("Gravity notes", structured_output_model=ExtractedContent)

    def test_each_slide_is_analyzed_and_labeled(self):
        first = {"image": {"format": "png", "source": {"bytes": b"first"}}}
        second = {"image": {"format": "png", "source": {"bytes": b"second"}}}
        extractions = [self.extracted_content("First"), self.extracted_content("Second")]
        agent = MagicMock(side_effect=[
            SimpleNamespace(structured_output=extracted) for extracted in extractions
        ])
        with patch("agents.intakes_agent.load_visuals", return_value=[
            ("Slide 1", first), ("Slide 2", second),
        ]), patch("agents.intakes_agent.Agent", return_value=agent):
            result = analyze_slide("lecture.pptx")
        self.assertIsInstance(result, ExtractedContent)
        self.assertEqual([concept.name for concept in result.concepts], ["First", "Second"])
        self.assertEqual([concept.source_ids for concept in result.concepts],
                         [["lecture.pptx#Slide 1"], ["lecture.pptx#Slide 2"]])
        self.assertEqual(result.knowledge_gaps, ["Explain First", "Explain Second"])
        self.assertEqual(result.suggested_visuals, ["Diagram of First", "Diagram of Second"])
        for call in agent.call_args_list:
            self.assertIs(call.kwargs["structured_output_model"], ExtractedContent)
        self.assertEqual(agent.call_args_list[0].args[0][1], first)
        self.assertEqual(agent.call_args_list[1].args[0][1], second)
        self.assertEqual(agent.messages.clear.call_count, 2)

    def test_file_analyses_reach_orchestrator(self):
        orchestrator = MagicMock(return_value="Study guide")
        image_content = self.extracted_content("Image")
        slide_content = self.extracted_content("Slide")
        with patch("main.analyze_slide", side_effect=[image_content, slide_content]) as analyze:
            with patch("main.create_orchestrator", return_value=orchestrator):
                result = invoke({"prompt": "Help me study", "files": ["image.png", "deck.pptx"]})
        self.assertEqual(result, {"study_guide": "Study guide"})
        self.assertEqual([call.args[0] for call in analyze.call_args_list], ["image.png", "deck.pptx"])
        prompt = orchestrator.call_args.args[0]
        self.assertIn("Help me study", prompt)
        self.assertIn(f"Source file 1:\n{image_content.model_dump_json()}", prompt)
        self.assertIn(f"Source file 2:\n{slide_content.model_dump_json()}", prompt)

    def test_missing_structured_output_fails_explicitly(self):
        agent = MagicMock(return_value=SimpleNamespace(structured_output=None))
        with patch("agents.intakes_agent.Agent", return_value=agent):
            with self.assertRaisesRegex(ValueError, "did not return ExtractedContent"):
                process_notes("Notes")
            with patch("agents.intakes_agent.load_visuals", return_value=[("Page 1", {})]):
                with self.assertRaisesRegex(ValueError, "Page 1"):
                    analyze_slide("notes.pdf")

    def test_plain_prompt_still_works(self):
        orchestrator = MagicMock(return_value="Study guide")
        with patch("main.create_orchestrator", return_value=orchestrator):
            invoke({"prompt": "My notes"})
        orchestrator.assert_called_once_with("My notes")

    def test_invalid_file_lists_fail_before_model_calls(self):
        with patch("main.create_orchestrator") as create:
            for files in ("photo.png", [123], ["photo.png"] * 11):
                with self.assertRaises(ValueError):
                    invoke({"files": files})
            create.assert_not_called()


if __name__ == "__main__":
    unittest.main()

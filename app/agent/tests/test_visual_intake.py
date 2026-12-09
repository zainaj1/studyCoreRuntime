import unittest
from unittest.mock import MagicMock, patch

from agents.intakes_agent import analyze_slide
from main import invoke


class VisualIntakeTests(unittest.TestCase):
    def test_each_slide_is_analyzed_and_labeled(self):
        first = {"image": {"format": "png", "source": {"bytes": b"first"}}}
        second = {"image": {"format": "png", "source": {"bytes": b"second"}}}
        agent = MagicMock(side_effect=["First analysis", "Second analysis"])
        with patch("agents.intakes_agent.load_visuals", return_value=[
            ("Slide 1", first), ("Slide 2", second),
        ]), patch("agents.intakes_agent.Agent", return_value=agent):
            result = analyze_slide("lecture.pptx")
        self.assertEqual(result, "Slide 1:\nFirst analysis\n\nSlide 2:\nSecond analysis")
        self.assertEqual(agent.call_args_list[0].args[0][1], first)
        self.assertEqual(agent.call_args_list[1].args[0][1], second)
        self.assertEqual(agent.messages.clear.call_count, 2)

    def test_file_analyses_reach_orchestrator(self):
        orchestrator = MagicMock(return_value="Study guide")
        with patch("main.analyze_slide", side_effect=["Image analysis", "Slide analysis"]) as analyze:
            with patch("main.create_orchestrator", return_value=orchestrator):
                result = invoke({"prompt": "Help me study", "files": ["image.png", "deck.pptx"]})
        self.assertEqual(result, {"study_guide": "Study guide"})
        self.assertEqual([call.args[0] for call in analyze.call_args_list], ["image.png", "deck.pptx"])
        prompt = orchestrator.call_args.args[0]
        self.assertIn("Help me study", prompt)
        self.assertIn("Source file 1:\nImage analysis", prompt)
        self.assertIn("Source file 2:\nSlide analysis", prompt)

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

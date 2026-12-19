import unittest
from unittest.mock import MagicMock, patch

from studycore_runtime.models.extraction import Extraction, SourcePage
from studycore_runtime.models.ledger import LessonPlan
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.stages import research as stage
from studycore_runtime.stages.research import Answer, Answers
from studycore_runtime.tools.web_research import WebResearch

NOTES = "I think my professor said the stroma is where sugar gets built at night"
EXTRACTION = Extraction(sources=[
    SourcePage(key="N1", source_id="id", file_name="f", kind="notes", text=NOTES)
])
URL = "https://example.edu/stroma"


def plan(*questions):
    return LessonPlan(
        title="Photosynthesis", scope="Basics",
        sections=[{"id": "sec1", "title": "Basics", "goal": "", "claim_ids": ["c1"]}],
        claims=[{"id": "c1", "text": "Fact", "sources": ["N1"], "source_kind": "notes",
                 "topic": "sec1"}],
        gaps=[{"id": f"g{n}", "question": q, "section_id": "sec1", "why_needed": ""}
              for n, q in enumerate(questions, 1)],
    )


def answer(gap_id="g1", url=URL):
    return Answer(gap_id=gap_id, statement="The stroma is a fluid", url=url)


class ResearchStageTests(unittest.TestCase):
    def run_stage(self, lesson, answers=(), results=({"url": URL, "title": "T", "text": "x"},)):
        self.search = MagicMock(return_value=list(results))
        outcome = answers if isinstance(answers, Exception) else [Answers(answers=list(answers))]
        with patch.object(stage, "structured_call", side_effect=outcome) as self.model:
            return stage.research_gaps(lesson, EXTRACTION, WebResearch(search_fn=self.search))

    def test_searches_exactly_the_planned_questions(self):
        result = self.run_stage(plan("What is the stroma?", "What is G3P?"), [answer()])
        self.assertEqual(
            [c.kwargs["query"] for c in self.search.call_args_list],
            ["What is the stroma?", "What is G3P?"],
        )
        claim = result.plan.claims[-1]
        self.assertEqual((claim.id, claim.source_kind, claim.sources), ("w1", "web", ["W1"]))
        self.assertEqual(result.plan.sections[0].claim_ids, ["c1", "w1"])
        self.assertEqual(result.web_sources[0].url, URL)
        self.assertEqual(result.unresolved_gap_ids, ["g2"])

    def test_no_gaps_or_no_results_cost_no_model_call(self):
        self.run_stage(plan())
        self.search.assert_not_called()
        self.model.assert_not_called()
        result = self.run_stage(plan("What is the stroma?"), results=())
        self.model.assert_not_called()
        self.assertEqual(result.unresolved_gap_ids, ["g1"])

    def test_invented_urls_and_unknown_gaps_are_dropped(self):
        bad = [answer(url="https://invented.example"), answer(gap_id="g9")]
        with self.assertLogs(stage.logger, "WARNING"):
            result = self.run_stage(plan("What is the stroma?"), bad)
        self.assertEqual(len(result.plan.claims), 1)
        self.assertEqual(result.unresolved_gap_ids, ["g1"])

    def test_unusable_answer_leaves_gaps_open(self):
        with self.assertLogs(stage.logger, "WARNING"):
            result = self.run_stage(plan("What is the stroma?"), StageOutputError("none"))
        self.assertEqual(result.unresolved_gap_ids, ["g1"])

    def test_private_questions_are_never_searched(self):
        for question in (
            "Who is jane@school.edu in biology?",
            "What did student 12345678 write?",
            "Is the stroma is where sugar gets built at night true?",
        ):
            with self.assertLogs(stage.logger, "WARNING") as logs:
                result = self.run_stage(plan(question))
            self.search.assert_not_called()
            self.assertEqual(result.unresolved_gap_ids, ["g1"])
            self.assertNotIn(question, str(logs.output))


if __name__ == "__main__":
    unittest.main()

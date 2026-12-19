import json
import unittest
from unittest.mock import patch

from studycore_runtime.models.extraction import Extraction, SourcePage
from studycore_runtime.models.ledger import LessonPlan, losing_claims, normalize_plan, plan_problems
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.stages import plan as stage

BOX = {"left": 0, "top": 0, "right": 1, "bottom": 1}


def extraction():
    def page(key, kind, text, **extra):
        return SourcePage(key=key, source_id="id", file_name="f", kind=kind, text=text, **extra)

    return Extraction(sources=[
        page("S1", "slide", "The Calvin cycle runs when ATP is available. " * 3,
             figures=[{"kind": "diagram", "box": BOX, "description": "Two linked stages"}]),
        page("N1", "notes", "Calvin cycle only at night"),
        page("D1", "document", "Textbook page about photosynthesis. " * 4),
    ])


def lesson(**changes):
    data = {
        "title": "Photosynthesis",
        "scope": "The two stages of photosynthesis",
        "sections": [{"id": "sec1", "title": "Stages", "goal": "Compare", "claim_ids": ["c1"],
                      "figure_ids": ["S1.1"]}],
        "claims": [
            {"id": "c1", "text": "It runs when ATP is available", "sources": ["S1"],
             "source_kind": "slide", "topic": "sec1"},
            {"id": "c2", "text": "It runs only at night", "sources": ["N1"],
             "source_kind": "notes", "topic": "sec1"},
        ],
        "conflicts": [{"claim_ids": ["c1", "c2"], "description": "Timing",
                       "resolution": "slides_win"}],
    }
    return LessonPlan.model_validate({**data, **changes})


class LedgerTests(unittest.TestCase):
    def problems(self, plan):
        return " | ".join(plan_problems(plan, extraction()))

    def test_consistent_plan_passes_and_loser_is_known(self):
        self.assertEqual(self.problems(lesson()), "")
        self.assertEqual(losing_claims(lesson()), {"c2"})

    def test_code_sets_source_kind_and_files_stray_claims(self):
        plan = lesson()
        plan.claims[1].sources = ["D1", "N1"]
        plan.claims[1].source_kind = "web"
        fixed = normalize_plan(plan, extraction())
        self.assertEqual(fixed.claims[1].source_kind, "notes")
        self.assertEqual(fixed.sections[0].claim_ids, ["c1", "c2"])

    def test_code_settles_slips_that_have_one_answer(self):
        plan = lesson()
        plan.sections[0].claim_ids += ["c7"]
        plan.sections[0].figure_ids = ["S1.4"]
        plan.conflicts[0].resolution = "unresolved"
        self.assertNotEqual(self.problems(plan), "")
        fixed = normalize_plan(plan, extraction())
        self.assertEqual(self.problems(fixed), "")
        self.assertEqual(fixed.conflicts[0].resolution, "slides_win")

    def test_bad_references_are_reported(self):
        plan = lesson()
        plan.claims[1].id = "c1"
        plan.claims[0].sources = ["S9"]
        plan.sections[0].claim_ids = ["c7"]
        plan.sections[0].figure_ids = ["S1.4"]
        report = self.problems(plan)
        for text in ("Duplicate claim ID c1", "unknown source S9", "unknown claim c7",
                     "unknown figure S1.4", "known claims"):
            self.assertIn(text, report)

    def test_precedence_decides_the_resolution(self):
        for first, second, expected in (
            ("slide", "notes", "slides_win"), ("slide", "slide", "unresolved"),
            ("notes", "document", "notes_win"), ("document", "document", "unresolved"),
        ):
            for resolution in ("slides_win", "notes_win", "unresolved"):
                plan = lesson()
                plan.claims[0].source_kind, plan.claims[1].source_kind = first, second
                plan.conflicts[0].resolution = resolution
                self.assertEqual(not self.problems(plan), resolution == expected)

    def test_at_most_four_gaps(self):
        gaps = [{"id": f"g{n}", "question": "What is a stroma?", "section_id": "sec1",
                 "why_needed": "named only"} for n in range(5)]
        with self.assertRaises(ValueError):
            lesson(gaps=gaps)


class PlanStageTests(unittest.TestCase):
    def test_problems_are_sent_back_once(self):
        bad = lesson()
        bad.claims[0].sources = ["S9"]
        with (
            patch.object(stage, "structured_call", side_effect=[bad, lesson()]) as call,
            self.assertLogs(stage.logger, "WARNING") as logs,
        ):
            plan = stage.plan_lesson(extraction())
        self.assertEqual(plan.claims[0].sources, ["S1"])
        self.assertIn("unknown source S9", json.loads(call.call_args.args[2])["correction"][1])
        self.assertIn("plan_missed_pages pages=D1", logs.output[-1])

    def test_inconsistent_or_unusable_plans_fail_after_two_attempts(self):
        bad = lesson()
        bad.claims[0].sources = ["S9"]
        for outcome in ([bad, bad], StageOutputError("cut off")):
            with (
                patch.object(stage, "structured_call", side_effect=outcome) as call,
                self.assertRaises(StageOutputError),
            ):
                stage.plan_lesson(extraction())
            self.assertEqual(call.call_count, 2)


if __name__ == "__main__":
    unittest.main()

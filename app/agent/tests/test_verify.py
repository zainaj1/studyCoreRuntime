import copy
import json
import unittest
from unittest.mock import patch

from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.stages import verify
from studycore_runtime.stages.verify import Issue, Verdict, verified_overview, verified_section
from tests.test_write import FLOW, GOOD, NOTE, brief, bullets, section

CITED = {"text": "Plants make sugar.", "claims": ["c1"]}
OVERVIEW = {"subtitle": "Light to sugar", "tldr": CITED, "summary": CITED, "self_quiz": [
    {"question": f"Question {n}?", "answer": "Answer", "claims": ["c1"]} for n in range(3)]}


def verdict(*items, severity="factual"):
    return Verdict(issues=[
        Issue(item=item, problem="Not in the claims", fix="Say less", severity=severity) for item in items])


class SectionTests(unittest.TestCase):
    def setUp(self):
        self.call = self.patch("structured_call")
        self.rewrite = self.patch("write_section")

    def patch(self, name):
        patcher = patch.object(verify, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_verify(self, content, *verdicts, **changes):
        self.call.side_effect = verdicts
        return verified_section(brief(**changes), "Scope", ["Photosynthesis"], copy.deepcopy(content))

    def test_clean_section_costs_one_check(self):
        self.assertEqual(self.run_verify(GOOD, verdict()), GOOD)
        self.assertEqual(self.call.call_count, 1)
        self.rewrite.assert_not_called()
        request = json.loads(self.call.call_args.args[2])
        self.assertEqual([i["id"] for i in request["items"]], ["summary", "q1", "q2", "b1.1", "b1.2", "b2"])
        self.assertEqual(set(request["claims"]), {"c1", "c2", "w1"})

    def test_conflict_note_is_checked_against_both_sides(self):
        conflict = {"description": "d", "claims": {"c3": "A", "c4": "B"}, "outcome": "unresolved"}
        self.run_verify(section(*GOOD["blocks"], NOTE), verdict(), conflicts=[conflict])
        request = json.loads(self.call.call_args.args[2])
        self.assertEqual(request["claims"]["c4"], "B")
        self.assertEqual(request["items"][-1]["mark"], "check_with_prof")

    def test_rewrite_gets_the_exact_issue_and_is_checked_again(self):
        fixed = section(bullets(("fact", "Fixed", ["c1"])))
        self.rewrite.return_value = fixed
        with self.assertLogs(verify.logger, "WARNING"):
            self.assertEqual(self.run_verify(GOOD, verdict("b1.2"), verdict()), fixed)
        issues = self.rewrite.call_args.kwargs["issues"]
        self.assertEqual(issues, ['"It takes 20 minutes": Not in the claims Fix: Say less'])
        self.assertEqual(self.call.call_count, 2)

    def test_after_two_rewrites_the_doubted_item_is_removed_and_noted(self):
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(GOOD)
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(GOOD, *[verdict("b1.2")] * 3)
        self.assertEqual(self.rewrite.call_count, 2)
        text = json.dumps(result)
        self.assertNotIn("20 minutes", text)
        self.assertIn("Light reactions come first", text)
        self.assertEqual(result["blocks"][-1]["variant"], "check_with_prof")
        self.assertIn("left out", result["blocks"][-1]["text"])

    def test_a_mostly_wrong_section_fails_the_job(self):
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(GOOD)
        wrong = ("b1.1", "b1.2", "b2")
        with self.assertLogs(verify.logger, "ERROR"), self.assertRaises(RuntimeError):
            self.run_verify(GOOD, *[verdict(*wrong)] * 3)
        many = section(*GOOD["blocks"], bullets(("fact", "Still here", ["c1"])))
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(many)
        with self.assertLogs(verify.logger, "WARNING"):  # Minor issues never fail a job.
            result = self.run_verify(many, *[verdict(*wrong, severity="minor")] * 3)
        self.assertIn("Still here", json.dumps(result))

    def test_failed_rewrite_keeps_only_what_was_approved(self):
        self.rewrite.side_effect = StageOutputError("nothing")
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(GOOD, verdict("b1.2"))
        self.assertNotIn("20 minutes", json.dumps(result))

    def test_silence_is_not_approval(self):
        with self.assertRaises(StageOutputError):
            self.run_verify(GOOD, StageOutputError("x"), verdict("b99"))
        self.assertEqual(self.run_verify(GOOD, StageOutputError("x"), verdict()), GOOD)

    def test_removed_summary_and_questions_get_neutral_replacements(self):
        self.rewrite.side_effect = StageOutputError("nothing")
        big = section(*GOOD["blocks"], bullets(*[("fact", f"Fact {n}", ["c1"]) for n in range(8)]), FLOW)
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(big, verdict("summary", "q1"))
        self.assertEqual(result["summary"], "The main points of Photosynthesis.")
        self.assertEqual(len(result["cue_questions"]), 2)
        self.assertNotIn("What?", result["cue_questions"])


class OverviewTests(unittest.TestCase):
    def run_overview(self, *verdicts):
        with (
            patch.object(verify, "structured_call", side_effect=verdicts),
            patch.object(verify, "write_overview", side_effect=lambda *_, **__: copy.deepcopy(OVERVIEW)) as write,
        ):
            return verified_overview("Scope", ["T"], [GOOD], {"c1": "x"}), write

    def test_wrong_quiz_item_is_dropped_but_a_wrong_summary_is_rewritten(self):
        result, write = self.run_overview(verdict("quiz2"))
        self.assertEqual([q["question"] for q in result["self_quiz"]], ["Question 0?", "Question 2?"])
        result, write = self.run_overview(verdict("tldr"), verdict())
        self.assertEqual(write.call_count, 2)
        self.assertEqual(result, OVERVIEW)

    def test_overview_that_stays_wrong_fails(self):
        with self.assertRaises(RuntimeError):
            self.run_overview(*[verdict("summary")] * 3)

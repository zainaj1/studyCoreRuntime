import copy
import json
import unittest
from unittest.mock import patch

from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.notes.guide import Overview, SectionContent
from studycore_runtime.stages import verify
from studycore_runtime.stages.verify import (
    Issue,
    Repaired,
    Repairs,
    Verdict,
    corrected_section,
    restore_claims,
    restore_photo,
    verified_overview,
    verified_section,
)
from tests.test_write import FLOW, GOOD, NOTE, brief, bullets, section

CITED = {"text": "Plants make sugar.", "claims": ["c1"]}
OVERVIEW = {"subtitle": "Light to sugar", "tldr": CITED, "summary": CITED, "self_quiz": [
    {"question": f"Question {n}?", "answer": "Answer", "claims": ["c1"]} for n in range(3)]}


def verdict(*items, severity="factual"):
    return Verdict(issues=[
        Issue(item=item, problem="Not in the claims", fix="Say less", severity=severity) for item in items])


class SectionCase(unittest.TestCase):
    def setUp(self):
        self.call = self.patch("structured_call")
        self.rewrite = self.patch("write_section")

    def patch(self, name):
        patcher = patch.object(verify, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_verify(self, content, *verdicts, **changes):
        self.call.side_effect = verdicts
        return corrected_section(brief(**changes), "Scope", ["Photosynthesis"], copy.deepcopy(content))


# As the writer stage returns it, with defaults filled in.
WRITTEN = SectionContent.model_validate(GOOD).model_dump(exclude_none=True)


class RepairTests(SectionCase):
    """A few wrong items are corrected alone, and only they are checked again."""

    def repaired(self, *items):
        return Repairs(items=[Repaired(id=i, content=c) for i, c in items])

    def test_only_the_wrong_item_is_sent_and_checked_again(self):
        fix = {"kind": "example", "text": "It takes 20 minutes at 25 °C [c2]", "claims": []}
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(WRITTEN, verdict("b1.2"), self.repaired(("b1.2", fix)), verdict())
        self.rewrite.assert_not_called()
        repair, again = (json.loads(call.args[2]) for call in self.call.call_args_list[1:])
        self.assertEqual([i["id"] for i in repair["items"]], ["b1.2"])
        self.assertEqual(repair["items"][0]["problems"], ["Not in the claims Say less"])
        self.assertEqual([i["id"] for i in again["items"]], ["b1.2"])
        self.assertEqual(result["blocks"][0]["items"][1],
                         {**fix, "text": "It takes 20 minutes at 25 °C", "claims": ["c2"], "level": 1})
        self.assertEqual(result["blocks"][1], WRITTEN["blocks"][1])

    def test_item_that_cannot_be_corrected_is_removed(self):
        bad = {"kind": "fact", "text": "No source", "claims": []}
        for content in ({}, {"kind": "nonsense"}, bad):
            with self.subTest(content), self.assertLogs(verify.logger, "WARNING"):
                result = self.run_verify(WRITTEN, verdict("b1.2"), self.repaired(("b1.2", content)))
                self.assertEqual(len(result["blocks"][0]["items"]), 1)
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(WRITTEN, verdict("b1.2"), StageOutputError("nothing"))
        self.assertNotIn("20 minutes", json.dumps(result))

    def test_summary_can_be_corrected_and_types_cannot_change(self):
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(
                WRITTEN, verdict("summary", "b2"),
                self.repaired(("summary", {"text": "Better."}), ("b2", {**FLOW, "type": "formula"})),
                verdict())
        self.assertEqual((result["summary"], result["blocks"][1]["type"]), ("Better.", "visual"))


class RewriteTests(SectionCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(verify, "MAX_REPAIRED_SHARE", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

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

    def test_after_two_rewrites_the_doubted_item_is_removed(self):
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(GOOD)
        with self.assertLogs(verify.logger, "WARNING"):
            result = self.run_verify(GOOD, *[verdict("b1.2")] * 3)
        self.assertEqual(self.rewrite.call_count, 2)
        text = json.dumps(result)
        self.assertNotIn("20 minutes", text)
        self.assertIn("Light reactions come first", text)

    def test_a_mostly_wrong_section_becomes_its_plain_claims(self):
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(GOOD)
        wrong = ("b1.1", "b1.2", "b2")
        with self.assertLogs(verify.logger, "ERROR"):
            result = self.run_verify(GOOD, *[verdict(*wrong)] * 3)
        self.assertNotIn("come first", json.dumps(result))
        shown = [item["text"] for block in result["blocks"] for item in block["items"]]
        self.assertEqual(shown, list(brief().claims.values()))
        many = section(*GOOD["blocks"], bullets(("fact", "Still here", ["c1"])))
        self.rewrite.side_effect = lambda *_, **__: copy.deepcopy(many)
        with self.assertLogs(verify.logger, "WARNING"):  # Minor issues only cost their own lines.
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
        self.assertEqual(result["summary"], brief().claims["c1"])
        self.assertEqual(len(result["cue_questions"]), 2)
        self.assertNotIn("What?", result["cue_questions"])


class RestoreTests(SectionCase):
    """Every planned fact reaches the student, whatever was dropped on the way."""

    def test_fact_of_a_removed_item_returns_word_for_word(self):
        self.rewrite.side_effect = StageOutputError("nothing")
        self.call.side_effect = [verdict("b1.2"), StageOutputError("nothing")]
        with self.assertLogs(verify.logger, "WARNING"):
            result = verified_section(brief(), "Scope", ["Photosynthesis"], copy.deepcopy(WRITTEN))
        self.assertNotIn("It takes 20 minutes", json.dumps(result))
        heading, facts = result["blocks"][-2:]
        self.assertEqual(heading["text"], "Also covered")
        self.assertEqual([(i["text"], i["claims"]) for i in facts["items"]],
                         [(brief().claims[i], [i]) for i in ("c2", "w1")])

    def test_a_complete_section_is_unchanged(self):
        full = section(*GOOD["blocks"], bullets(("fact", "Rubisco fixes carbon", ["w1"])))
        self.assertIs(restore_claims(full, brief()), full)

    def test_a_conflict_note_does_not_tell_which_side_to_learn(self):
        conflict = {"description": "d", "claims": {"c2": "A", "c9": "B"}, "outcome": "slides_win"}
        note = {**NOTE, "claims": ["c2", "c9"]}
        content = section(bullets(*[("fact", brief().claims[i], [i]) for i in ("c1", "w1")]), note)
        result = restore_claims(content, brief(conflicts=[conflict]))
        self.assertEqual(result["blocks"][-1]["items"][0]["text"], brief().claims["c2"])

    def test_what_cannot_be_shown_is_said_to_be_missing(self):
        full = section(*[FLOW] * 19)
        with self.assertLogs(verify.logger, "ERROR"):
            result = restore_claims(full, brief())
        self.assertEqual(len(result["blocks"]), 20)
        self.assertIn("Not shown in this section", result["blocks"][-1]["text"])
        SectionContent.model_validate(result)

    def test_a_long_fact_returns_word_for_word_over_several_lines(self):
        long = ("High implementation cost covers software, customization, data migration, training and "
                "ongoing maintenance, which is especially hard for small businesses, although some "
                "companies find that the long term benefits from investing in this outweigh the initial "
                "costs of putting the system in place")
        result = restore_claims(copy.deepcopy(WRITTEN), brief(claims={**brief().claims, "c7": long}))
        heading, facts = result["blocks"][-2:]
        self.assertEqual(heading["text"], "Also covered")
        lines = [item for item in facts["items"] if item["claims"] == ["c7"]]
        self.assertGreater(len(lines), 1)
        self.assertEqual([item["level"] for item in lines], [1] + [2] * (len(lines) - 1))
        self.assertEqual(" ".join(item["text"] for item in lines), long)
        self.assertIn(["w1"], [item["claims"] for item in facts["items"]])
        SectionContent.model_validate(result)

    def test_a_fact_that_cannot_be_shown_is_named_and_keeps_no_other_out(self):
        bad = "Water moves `in` here"
        with self.assertLogs(verify.logger, "ERROR"):
            result = restore_claims(copy.deepcopy(WRITTEN), brief(claims={**brief().claims, "c7": bad}))
        self.assertIn(["w1"], [item["claims"] for item in result["blocks"][-2]["items"]])
        self.assertEqual(result["blocks"][-1]["text"],
                         "Not shown in this section, from your materials: Water moves in here")

    def test_a_fact_already_taught_in_other_words_is_not_repeated(self):
        modules = "The five key modules are finance, human resources, supply chain and manufacturing"
        rows = [{"label": label, "cells": ["tools", "uses"], "claims": ["c1"]}
                for label in ("Finance", "Human resources", "Supply chain", "Manufacturing")]
        table = {"type": "comparison_table", "columns": ["Tools", "Uses"], "rows": rows}
        heading = {"type": "subheading", "text": "The five key modules"}
        content = section(heading, table, bullets(*[("fact", text, [i]) for i, text in brief().claims.items()]))
        content = SectionContent.model_validate(content).model_dump(exclude_none=True)
        result = restore_claims(content, brief(claims={**brief().claims, "c7": modules}))
        self.assertIs(result, content)
        unrelated = "Odoo is an open source system that manages sales, inventory and accounting"
        result = restore_claims(content, brief(claims={**brief().claims, "c7": unrelated}))
        self.assertEqual(result["blocks"][-1]["items"][0]["text"], unrelated)

    def test_a_citation_left_behind_by_a_repair_does_not_count_as_telling(self):
        cut = bullets(("fact", "A reaction takes time", ["c2"]),
                      *[("fact", brief().claims[i], [i]) for i in ("c1", "w1")])
        result = restore_claims(section(cut), brief())
        self.assertEqual([i["claims"] for i in result["blocks"][-1]["items"]], [["c2"]])

    def test_checker_sees_which_source_makes_each_claim(self):
        self.run_verify(GOOD, verdict(), said_by={"the web": ["w1"]})
        self.assertEqual(json.loads(self.call.call_args.args[2])["said_by"], {"the web": ["w1"]})

    def test_a_fact_shared_with_another_section_returns_only_at_home(self):
        self.assertIs(restore_claims(GOOD, brief(borrowed={"w1", "c2"})), GOOD)

    def test_a_losing_claim_is_not_restored(self):
        conflict = {"description": "d", "claims": {"c2": "A", "c9": "Wrong side"}, "outcome": "slides_win"}
        self.assertNotIn("Wrong side", json.dumps(restore_claims(GOOD, brief(conflicts=[conflict]))))


class PhotoTests(unittest.TestCase):
    """An accepted photo always reaches the guide."""

    CONFLICT = {"description": "Colour", "claims": {"c3": "a", "c4": "b"}, "outcome": "slides_win"}

    def restored(self, content=WRITTEN, **changes):
        values = {"slide_figure": "S1.2", "photo": "Stained cells. " + "Detail " * 60,
                  "photo_claims": ["c1"], **changes}
        return restore_photo(copy.deepcopy(content), brief(**values))["blocks"]

    def test_photo_that_was_left_out_returns_behind_the_first_text(self):
        blocks = self.restored()
        self.assertEqual([b["type"] for b in blocks], ["bullets", "slide_figure", "visual"])
        self.assertEqual((blocks[1]["figure_id"], blocks[1]["caption"], blocks[1]["claims"]),
                         ("S1.2", "Stained cells.", ["c1"]))

    def test_nothing_is_added_twice_or_without_an_accepted_photo(self):
        once = {**WRITTEN, "blocks": self.restored()}
        self.assertEqual(self.restored(once), once["blocks"])
        self.assertEqual(self.restored(slide_figure=None), WRITTEN["blocks"])

    def test_disputed_or_endless_descriptions_are_not_repeated(self):
        for changes in ({"conflicts": [self.CONFLICT]}, {"photo": "word " * 100}, {"photo": ""}):
            with self.subTest(changes):
                self.assertEqual(self.restored(**changes)[1]["caption"], "From your materials: Photosynthesis")

    def test_photo_without_a_source_claim_is_reported(self):
        with self.assertLogs(verify.logger, "ERROR"):
            self.assertEqual(self.restored(photo_claims=[]), WRITTEN["blocks"])

    def test_verified_section_shows_the_photo(self):
        with patch.object(verify, "structured_call", return_value=verdict()):
            result = verified_section(
                brief(slide_figure="S1.2", photo="Cells", photo_claims=["c1"]), "Scope", [], WRITTEN)
        self.assertIn("slide_figure", [b["type"] for b in result["blocks"]])


class OverviewTests(unittest.TestCase):
    def run_overview(self, *verdicts):
        with (
            patch.object(verify, "structured_call", side_effect=verdicts),
            patch.object(verify, "write_overview", side_effect=lambda *_, **__: copy.deepcopy(OVERVIEW)) as write,
        ):
            return verified_overview("Scope", ["T"], [GOOD], {"c1": "x"}), write

    def test_wrong_quiz_item_is_dropped_but_a_wrong_summary_is_repaired(self):
        result, write = self.run_overview(verdict("quiz2"))
        self.assertEqual([q["question"] for q in result["self_quiz"]], ["Question 0?", "Question 2?"])
        fixed = Repairs(items=[Repaired(id="tldr", content={"text": "Better", "claims": ["c1"]})])
        with self.assertLogs(verify.logger, "WARNING"):
            result, write = self.run_overview(verdict("tldr"), fixed, verdict())
        self.assertEqual(write.call_count, 1)
        self.assertEqual(result, {**OVERVIEW, "tldr": {"text": "Better", "claims": ["c1"]}})

    def test_overview_that_stays_wrong_repeats_the_sections(self):
        with self.assertLogs(verify.logger, "ERROR"):
            wrong, nothing = verdict("summary", "quiz1", "quiz2"), Repairs(items=[])
            result, _ = self.run_overview(wrong, nothing, wrong, nothing, wrong)
        self.assertEqual(result["summary"]["text"], GOOD["summary"])
        self.assertEqual(result["tldr"], OVERVIEW["tldr"])
        self.assertEqual([q["answer"] for q in result["self_quiz"]][1], GOOD["summary"])
        Overview.model_validate(result)

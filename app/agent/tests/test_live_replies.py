"""Replies that real models sent in the first AWS test, and the throttling they met there."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pydantic import ValidationError
from strands.types.exceptions import ModelThrottledException

from studycore_runtime.agents.common import ModelCallBudgetExceeded, ModelCallLimit
from studycore_runtime.models.ledger import LessonPlan, OutlineSection, normalize_plan
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.stages import write
from studycore_runtime.stages.text import shorten
from studycore_runtime.stages.write import OverviewReply, SectionReply, lift_claims

SENTENCE = "Merge sort always runs in O(n log n) time [c1, c2]. "
QUIZ = {"question": "Which sort is stable?", "answer": "Merge sort [c2].", "claims": []}


def overview(**changes):
    text = {"text": "Sorts differ [c1].", "claims": ["c1"]}
    return OverviewReply.model_validate(
        {"subtitle": "Sorting", "tldr": text, "summary": text, "self_quiz": [QUIZ] * 3, **changes}
    )


def written(*replies):
    with patch.object(write, "structured_call", side_effect=list(replies)) as call:
        return write.write_overview("s", [], [], {"c1": "x", "c2": "y"}), call.call_count


class ReplyTests(unittest.TestCase):
    def test_null_and_encoded_lists_are_repaired(self):
        section = OutlineSection.model_validate({
            "id": "sec1", "title": "T", "goal": "g", "claim_ids": '["c1", "c2"]', "figure_ids": None,
        })
        self.assertEqual((section.claim_ids, section.figure_ids), (["c1", "c2"], []))
        reply = {"icon": "a", "summary": "s", "cue_questions": [], "blocks": '[{"type": "steps"}]'}
        self.assertEqual(SectionReply.model_validate(reply).blocks, [{"type": "steps"}])
        with self.assertRaises(ValidationError):
            SectionReply.model_validate({**reply, "blocks": '[{"type": "st'})

    def test_claims_written_into_text_move_to_the_list(self):
        self.assertEqual(
            lift_claims({"items": [{"text": "It is fast [c4, w1]. Array [2,4] and (w2) stay.", "claims": ["c1"]}]},
                        {"c1", "c4", "w1"}),
            {"items": [{"text": "It is fast. Array [2,4] and (w2) stay.", "claims": ["c1", "c4", "w1"]}]},
        )

    def test_small_format_slips_keep_the_block(self):
        table = {"type": "comparison_table", "columns": ["Substance", "Crosses?", "Why"],
                 "rows": [{"label": "O2", "cells": ["Yes", "Small"], "claims": ["c1"]}]}
        flow = {"type": "visual", "caption": "c", "claims": ["c1"], "spec": {
            "kind": "process_flow", "steps": [{"label": "a", "sublabel": "x" * 80, "arrow": "y" * 40},
                                              {"label": "b"}]}}
        note = {"type": "callout", "variant": "tip", "title": "t" * 70, "text": "x", "claims": []}
        for block in (table, flow, note):
            write.BLOCK.validate_python(write.repair_block(block))
        many = {"type": "visual", "caption": "c", "claims": ["c1"], "spec": {
            "kind": "cycle", "stages": [{"label": r, "role": r} for r in
                                        ("main", "input", "output", "warning", "energy")]}}
        write.BLOCK.validate_python(write.repair_block(many))
        self.assertEqual(table["columns"], ["Crosses?", "Why"])

    def test_planner_cannot_take_web_claim_ids(self):
        def claim(i):
            return {"id": i, "text": "x", "sources": ["N1"], "source_kind": "notes", "topic": "sec1"}
        plan = LessonPlan.model_validate({
            "title": "T", "scope": "s", "claims": [claim("c1"), claim("w1")],
            "sections": [{"id": "sec1", "title": "T", "goal": "g", "claim_ids": ["c1", "w1"]}],
            "conflicts": [{"claim_ids": ["c1", "w1"], "description": "d", "resolution": "unresolved"}],
        })
        plan = normalize_plan(plan, SimpleNamespace(sources=[]))
        self.assertEqual([c.id for c in plan.claims], ["c1", "c2"])
        self.assertEqual(plan.sections[0].claim_ids, plan.conflicts[0].claim_ids)

    def test_long_overview_is_shortened_without_another_call(self):
        result, calls = written(overview(summary={"text": SENTENCE * 20, "claims": ["c1"]}))
        self.assertEqual(calls, 1)
        self.assertLessEqual(len(result["summary"]["text"]), 600)
        self.assertTrue(result["summary"]["text"].endswith("time."))
        self.assertNotIn("[c", str(result["summary"]["text"]) + result["self_quiz"][0]["answer"])
        self.assertEqual(result["self_quiz"][0]["claims"], ["c2"])

    def test_unusable_overview_is_corrected_once_then_fails(self):
        bad = overview(subtitle="")
        self.assertEqual(written(bad, overview())[1], 2)
        with self.assertRaises(StageOutputError):
            written(bad, bad)

    def test_shorten_never_cuts_a_sentence_or_a_number(self):
        self.assertEqual(shorten("It is 2.5 mV. Then more text.", 20), "It is 2.5 mV.")
        self.assertEqual(shorten("No sentence end here", 5), "No sentence end here")


class ThrottlingTests(unittest.TestCase):
    def test_throttled_calls_do_not_use_the_budget(self):
        limit = ModelCallLimit(1)
        for _ in range(5):
            limit.before_model(MagicMock())
            limit.after_model(SimpleNamespace(exception=ModelThrottledException("slow down")))
        limit.before_model(MagicMock())
        limit.after_model(SimpleNamespace(exception=None))
        with self.assertRaises(ModelCallBudgetExceeded):
            limit.before_model(MagicMock())

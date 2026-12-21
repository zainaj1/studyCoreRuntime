import copy
import json
import unittest
from unittest.mock import MagicMock, patch

from studycore_runtime.models.extraction import Extraction, SourcePage
from studycore_runtime.models.ledger import LessonPlan
from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.stages import checks, write
from studycore_runtime.stages.assemble import assemble_guide
from studycore_runtime.stages.figures import clean_figures
from studycore_runtime.stages.research import Research, WebSource
from studycore_runtime.stages.write import Brief, SectionReply, make_briefs, write_section

BOX = {"left": 0.1, "top": 0.1, "right": 0.6, "bottom": 0.7}
FLOW = {"type": "visual", "caption": "Two stages", "claims": ["c1"], "spec": {
    "kind": "process_flow", "steps": [{"label": "Light reactions"}, {"label": "Calvin cycle"}]}}
NOTE = {"type": "callout", "variant": "check_with_prof",
        "text": "Slides say stroma, notes say thylakoid.", "claims": ["c3", "c4"]}


def brief(**changes):
    values = {
        "id": "sec1", "title": "Photosynthesis", "goal": "Explain it",
        "claims": {"c1": "Light reactions come before the Calvin cycle",
                   "c2": "The reaction takes 20 minutes at 25 °C", "w1": "Rubisco fixes CO_{2}"},
    }
    return Brief(**{**values, **changes})


def bullets(*items):
    return {"type": "bullets", "items": [
        {"kind": kind, "text": text, "claims": claims} for kind, text, claims in items]}


def section(*blocks, **changes):
    return {"icon": "leaf", "summary": "Plants make sugar.", "cue_questions": ["What?", "How?"],
            "blocks": copy.deepcopy(list(blocks)), **changes}


GOOD = section(bullets(("fact", "Light reactions come first", ["c1"]),
                       ("example", "It takes 20 minutes", ["c2"])), FLOW)


class TableTests(unittest.TestCase):
    def test_a_table_that_lost_rows_loses_its_caption_and_one_row_is_no_table(self):
        rows = [{"label": f"R{n}", "cells": ["a", "b"], "claims": ["c1"]} for n in range(3)]
        table = {"type": "comparison_table", "columns": ["A", "B"], "rows": rows, "caption": "All three"}
        content = section(table, FLOW)
        kept = checks.remove_items(content, {"b1.1"})["blocks"][0]
        self.assertEqual((len(kept["rows"]), kept["caption"]), (2, None))
        self.assertEqual(checks.remove_items(content, {"b1.1", "b1.2"})["blocks"], [FLOW])


class CheckTests(unittest.TestCase):
    def problems(self, content, **changes):
        return [(p.item, p.text) for p in checks.check_section(content, brief(**changes))]

    def test_good_section_has_no_problems(self):
        self.assertEqual(self.problems(GOOD), [])

    def test_every_fact_needs_a_known_claim(self):
        found = self.problems(section(
            bullets(("fact", "Invented", []), ("question", "Why at night?", []), ("fact", "x", ["c9"])),
            {"type": "definition", "term": "T", "definition": "d", "claims": []},
            {"type": "callout", "variant": "memory", "text": "My own trick", "claims": []},
            {"type": "callout", "variant": "warning", "text": "Careful", "claims": []},
            {"type": "comparison_table", "columns": ["A", "B"],
             "rows": [{"label": "l", "cells": ["1", "2"], "claims": []}]},
        ))
        self.assertEqual([item for item, _ in found], ["b1.1", "b1.3", "b2", "b4", "b5.1"])
        self.assertIn("c9 is not one of", found[1][1])

    def test_disputed_claims_only_appear_as_a_conflict(self):
        conflict = {"description": "Where it happens", "claims": {"c3": "a", "c4": "b"},
                    "outcome": "unresolved"}
        stated = section(bullets(("fact", "In the stroma", ["c3"])), NOTE)
        self.assertEqual([i for i, _ in self.problems(stated, conflicts=[conflict])], ["b1.1"])
        self.assertIn("needs a check_with_prof", self.problems(GOOD, conflicts=[conflict])[0][1])
        self.assertEqual(self.problems(section(*GOOD["blocks"], NOTE), conflicts=[conflict]), [])

    def test_open_questions_need_a_note(self):
        found = self.problems(GOOD, open_questions=["What is G3P used for?"])
        self.assertIn("What is G3P used for?", found[0][1])

    def test_charts_only_plot_cited_numbers_with_units(self):
        chart = {"type": "visual", "caption": "Time", "claims": ["c2"], "spec": {
            "kind": "bar_chart", "y_label": "Time", "unit": "minutes",
            "points": [{"label": "a", "value": 20}, {"label": "b", "value": 25}]}}
        self.assertEqual(self.problems(section(chart)), [])
        for change in ({"points": [{"label": "a", "value": 20}, {"label": "b", "value": 21}]},
                       {"unit": "hours"}):
            bad = copy.deepcopy(chart)
            bad["spec"].update(change)
            self.assertEqual([i for i, _ in self.problems(section(bad))], ["b1"])
        self.assertEqual(checks.numbers_in("from −890 to 2,803.5"), {-890, 2803.5})

    def test_table_cells_need_content(self):
        rows = [{"label": "Rebuild per client", "cells": ["Does not scale", cell], "claims": ["c1"]}
                for cell in ("—", "n/a", "✓ Correct approach", "Slow", "x")]
        table = {"type": "comparison_table", "columns": ["Approach", "Problem"], "rows": rows}
        self.assertEqual([i for i, _ in self.problems(section(table))], ["b1.1", "b1.2", "b1.3", "b1.5"])

    def test_style_limits(self):
        many = [{"type": "callout", "variant": "tip", "text": f"Tip {n}"} for n in range(4)]
        for content, expected in (
            (section(bullets(("fact", "word " * 60, ["c1"]))), "longer"),
            (section(bullets(("fact", "<b>bold</b>", ["c1"]))), "markup"),
            (section(bullets(("fact", "a **b", ["c1"]))), "unclosed"),
            (section(*GOOD["blocks"], *[{**c, "claims": []} for c in many]), "4 callouts"),
        ):
            self.assertIn(expected, self.problems(content)[0][1])
        self.assertEqual(self.problems(section(bullets(("fact", "if a < b and b > c", ["c1"])))), [])

    def test_only_the_accepted_photo_after_its_introduction(self):
        photo = {"type": "slide_figure", "figure_id": "S1.1", "caption": "c", "alt": "a", "claims": ["c1"]}
        text = GOOD["blocks"][0]
        self.assertEqual(self.problems(section(text, photo), slide_figure="S1.1"), [])
        for content, allowed in (
            (section(text, photo), None), (section(photo, text), "S1.1"),
            (section(text, photo, photo), "S1.1"),
        ):
            self.assertEqual(len(self.problems(content, slide_figure=allowed)), 1)

    def test_a_photo_written_first_moves_behind_the_first_text(self):
        photo = {"type": "slide_figure", "figure_id": "S1.1", "caption": "c", "alt": "a", "claims": ["c1"]}
        heading = {"type": "subheading", "text": "Start"}
        reply = SectionReply.model_validate(section(photo, heading, *GOOD["blocks"]))
        content, problems = write.parse(reply, brief(slide_figure="S1.1"))
        self.assertEqual(problems, [])
        self.assertEqual([b["type"] for b in content["blocks"]],
                         ["subheading", "bullets", "slide_figure", "visual"])

    def test_finish_removes_bad_items_and_adds_missing_notes(self):
        conflict = {"description": "Slides say **stroma**; notes say thylakoid.",
                    "claims": {"c3": "a", "c4": "b"}, "outcome": "slides_win"}
        content = section(
            bullets(("fact", "Invented", [])),
            {"type": "callout_row", "callouts": [
                {"type": "callout", "variant": "tip", "text": "Keep", "claims": []},
                {"type": "callout", "variant": "warning", "text": "No claim", "claims": []}]},
            bullets(("fact", "Good", ["c1"]), ("fact", "Bad", ["c9"])),
            {"type": "subheading", "text": "Orphan"},
        )
        done = checks.finish(content, brief(conflicts=[conflict], open_questions=["Why?"]))
        self.assertEqual([b["type"] for b in done["blocks"]], ["callout", "bullets", "callout", "callout"])
        self.assertEqual([i["text"] for i in done["blocks"][1]["items"]], ["Good"])
        self.assertEqual(done["blocks"][2]["claims"], ["c3", "c4"])
        self.assertIn("Why?", done["blocks"][3]["text"])
        with self.assertRaises(StageOutputError):
            checks.finish(section(bullets(("fact", "Invented", []))), brief())


class WriteTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(write, "structured_call")
        self.call = patcher.start()
        self.addCleanup(patcher.stop)

    def requests(self):
        return [json.loads(call.args[2]) for call in self.call.call_args_list]

    def run_write(self, *replies, **changes):
        self.call.side_effect = [
            r if isinstance(r, Exception) else SectionReply(**r) for r in replies
        ]
        return write_section(brief(**changes), "Scope", ["Photosynthesis", "Other"])

    def test_good_section_takes_one_cached_call(self):
        self.assertEqual(self.run_write(GOOD)["blocks"][1]["caption"], "Two stages")
        self.assertEqual(self.call.call_count, 1)
        self.assertTrue(self.call.call_args.kwargs["cache"])
        request = self.requests()[0]
        self.assertEqual(request["other_sections"], ["Other"])
        self.assertNotIn("conflicts", request)

    def test_problems_go_back_once_then_code_removes_them(self):
        bad = section(*GOOD["blocks"], bullets(("fact", "Invented claim", ["c9"])))
        with self.assertLogs(write.logger, "WARNING"):
            result = self.run_write(bad, bad)
        self.assertEqual(self.call.call_count, 2)
        second = self.requests()[1]
        self.assertIn('"Invented claim" c9 is not one of', second["correction"][1])
        self.assertIn("previous_section", second)
        self.assertNotIn("Invented", json.dumps(result))

    def test_unusable_visual_is_dropped_without_another_call(self):
        broken = copy.deepcopy(FLOW)
        broken["spec"]["svg"] = "<svg/>"
        wide = copy.deepcopy(FLOW)
        wide["spec"]["steps"] = [{"label": "x" * 40}] * 8
        with self.assertLogs(write.logger, "WARNING") as logs:
            result = self.run_write(section(*GOOD["blocks"], broken, wide))
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(len(result["blocks"]), 2)
        self.assertNotIn("Light", str(logs.output))

    def test_invalid_block_is_named_in_the_correction(self):
        bad = {"type": "bullets", "items": [{"kind": "rumour", "text": "a", "claims": ["c1"]}]}
        with self.assertLogs(write.logger, "WARNING"):
            self.run_write(section(*GOOD["blocks"], bad), GOOD)
        self.assertIn("block 3: bullets.items.0.kind", self.requests()[1]["correction"][1])

    def test_small_slips_are_fixed_by_code(self):
        result = self.run_write({**GOOD, "icon": "unicorn", "summary": "s" * 300, "cue_questions": ["One?"]})
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(result["icon"], "book")
        self.assertEqual(len(result["cue_questions"]), 2)

    def test_no_usable_answer_fails(self):
        with self.assertRaises(StageOutputError):
            self.run_write(StageOutputError("x"), StageOutputError("x"))


def research():
    plan = LessonPlan(
        title="Photosynthesis", course="BIO 101", scope="How plants make sugar",
        sections=[
            {"id": "sec1", "title": "Basics", "goal": "g", "claim_ids": ["c1", "c3", "c4"],
             "figure_ids": ["S1.1", "S1.2"]},
            {"id": "sec2", "title": "More", "goal": "g", "claim_ids": ["c2", "w1"]}],
        claims=[
            {"id": i, "text": f"Text of {i}", "sources": [s], "source_kind": kind, "topic": t}
            for i, s, kind, t in (
                ("c1", "S1", "slide", "sec1"), ("c2", "N1", "notes", "sec2"),
                ("c3", "S1", "slide", "sec1"), ("c4", "N1", "notes", "sec1"),
                ("w1", "W1", "web", "sec2"))],
        conflicts=[{"claim_ids": ["c3", "c4"], "description": "They differ", "resolution": "slides_win"}],
        gaps=[{"id": "g1", "question": "What is G3P?", "section_id": "sec2", "why_needed": ""}],
    )
    return Research(plan=plan, web_sources=[WebSource(key="W1", url="https://example.edu/a")],
                    unresolved_gap_ids=["g1"])


def extraction():
    figure = {"box": BOX, "description": "Leaf cross-section"}
    return Extraction(sources=[
        SourcePage(key="S1", source_id="a", file_name="IMG.jpg", kind="slide", text="t",
                   figures=[{**figure, "kind": "diagram"}, {**figure, "kind": "photo"}]),
        SourcePage(key="N1", source_id="b", file_name="n.txt", kind="notes", text="t"),
        SourcePage(key="N2", source_id="c", file_name="unused.txt", kind="notes", text="t")])


class AssemblyTests(unittest.TestCase):
    def test_briefs_split_the_plan(self):
        first, second = make_briefs(research(), extraction(), {"sec1": "S1.2"})
        credited = {i for ids in first.said_by.values() for i in ids}
        self.assertLessEqual(set(first.claims), credited)
        self.assertLessEqual(set(first.said_by), {"the slides", "your notes", "the documents", "the web"})
        self.assertEqual(set(first.claims), {"c1", "c3"})  # c4 lost to the slides.
        self.assertEqual(set(first.conflicts[0]["claims"]), {"c3", "c4"})
        self.assertEqual((second.conflicts, second.open_questions), ([], ["What is G3P?"]))
        self.assertEqual(first.slide_figure, "S1.2")
        self.assertEqual([f["kind"] for f in first.figures], ["diagram"])
        self.assertEqual((first.photo_claims, second.photo_claims), (["c1", "c3"], []))

    def test_guide_lists_only_what_it_cites(self):
        photo = {"type": "slide_figure", "figure_id": "S1.2", "caption": "c", "alt": "a",
                 "claims": ["c2"], "size": "half"}
        sections = [section(bullets(("fact", "a", ["c2"])), photo), section(bullets(("fact", "b", ["w1"])))]
        cited = {"text": "t", "claims": ["c2"]}
        quiz = {"question": "q", "answer": "a", "claims": ["w1"]}
        overview = {"subtitle": "s", "tldr": cited, "summary": cited, "self_quiz": [quiz, quiz]}
        guide = assemble_guide(research(), extraction(), sections, overview)
        self.assertEqual(guide["claims_index"], {"c2": ["N1"], "w1": ["W1"]})
        self.assertEqual([s["key"] for s in guide["sources"]], ["S1", "N1", "W1"])
        self.assertEqual(guide["sources"][2]["label"], "https://example.edu/a")
        self.assertEqual((guide["schema_version"], guide["course"]), ("2.0", "BIO 101"))


class FigureTests(unittest.TestCase):
    def gateway(self, accepted=True):
        gateway = MagicMock(sources=[{"source_id": "a", "etag": "tag", "version_id": "v"}])
        gateway.call.return_value = {"figures": [{"figure_id": "S1.2", "accepted": accepted}]}
        return gateway

    def test_only_photos_are_requested_with_their_exact_version(self):
        gateway = self.gateway()
        self.assertEqual(clean_figures(gateway, research().plan, extraction()), {"sec1": "S1.2"})
        (request,) = gateway.call.call_args.kwargs["figures"]
        self.assertEqual((request["figure_id"], request["etag"], request["box"]), ("S1.2", "tag", BOX))

    def test_rejection_or_failure_means_no_photo(self):
        self.assertEqual(clean_figures(self.gateway(False), research().plan, extraction()), {})
        gateway = self.gateway()
        gateway.call.side_effect = RuntimeError("tool failed")
        with self.assertLogs("studycore_runtime.stages.figures", "WARNING"):
            self.assertEqual(clean_figures(gateway, research().plan, extraction()), {})

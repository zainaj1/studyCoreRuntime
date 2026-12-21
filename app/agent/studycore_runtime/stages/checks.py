"""Checks on a written section that need no model, and repairs for what stays wrong.

Content is handled as plain dicts that already match the SectionContent schema.
"""

import json
import re
from typing import NamedTuple

from pydantic import TypeAdapter, ValidationError

from studycore_runtime.models.stages import StageOutputError
from studycore_runtime.notes.guide import SectionContent
from studycore_runtime.notes.visuals import VisualError, render_visual
from studycore_runtime.notes.visuals.specs import VisualSpec

MAX_BLOCKS = 19  # The schema allows 20; verification may add one note.
MAX_TEXT = 260  # About three printed lines.
MAX_CALLOUTS = 3  # check_with_prof does not count: every conflict needs one.
CHARTS = {"bar_chart", "line_chart"}
# Reading aids state no lesson facts, and an open question has nothing to cite.
UNCITED_CALLOUTS = {"tip", "memory", "check_with_prof"}
MARKUP = re.compile(r"</?[a-zA-Z][^>]*>|`|^#{1,6} |\[[^\]]+\]\(|\$\$|\\[a-zA-Z]+\{|__\w", re.MULTILINE)
# A cell that only marks a gap or gives a verdict teaches nothing: fill it from the claims or leave
# the row out.
EMPTY_CELL = re.compile(r"^\s*(?:[-—–?]+|n/?a|none|tbd|[✓✔✗✘xX](?:\s.*)?)\s*$", re.IGNORECASE)
NUMBER = re.compile(r"[-−]?\d[\d,]*(?:\.\d+)?")
SPEC = TypeAdapter(VisualSpec)


class Item(NamedTuple):
    """One thing a reader takes in, small enough to check or remove alone."""

    id: str
    path: tuple
    text: str
    claims: list
    needs_claims: bool = True


class Problem(NamedTuple):
    item: str | None  # None means the section as a whole.
    text: str


def items_of(section):
    yield Item("summary", ("summary",), section["summary"], [], False)
    for n, question in enumerate(section["cue_questions"]):
        yield Item(f"q{n + 1}", ("cue_questions", n), question, [], False)
    for b, block in enumerate(section["blocks"]):
        yield from block_items(block, f"b{b + 1}", ("blocks", b))


def block_items(block, name, path):
    kind = block["type"]
    if kind == "subheading":
        yield Item(name, path, block["text"], [], False)
    elif kind in {"bullets", "takeaways"}:
        for n, item in enumerate(block["items"]):
            asks = item.get("kind") == "question" and not item["claims"]
            yield Item(f"{name}.{n + 1}", (*path, "items", n), item["text"], item["claims"], not asks)
    elif kind == "steps":
        for n, step in enumerate(block["steps"]):
            yield Item(f"{name}.{n + 1}", (*path, "steps", n), step["text"], step["claims"])
    elif kind == "callout_row":
        for n, callout in enumerate(block["callouts"]):
            yield from block_items(callout, f"{name}.{n + 1}", (*path, "callouts", n))
    elif kind == "callout":
        text = f"{callout_title(block)}{block['text']}"
        needed = block["variant"] not in UNCITED_CALLOUTS
        yield Item(name, path, text, block["claims"], needed)
    elif kind == "definition":
        example = f" Example: {block['example']}" if block.get("example") else ""
        yield Item(name, path, f"{block['term']}: {block['definition']}{example}", block["claims"])
    elif kind == "comparison_table":
        for n, row in enumerate(block["rows"]):
            cells = "; ".join(
                f"{column} = {cell}" for column, cell in zip(block["columns"], row["cells"], strict=True)
            )
            yield Item(f"{name}.{n + 1}", (*path, "rows", n), f"{row['label']}: {cells}", row["claims"])
    elif kind == "formula":
        label = f" ({block['label']})" if block.get("label") else ""
        yield Item(name, path, block["expression"] + label, block["claims"])
    elif kind == "visual":
        spec = json.dumps(block["spec"], ensure_ascii=False)
        yield Item(name, path, f"Drawing, {block['caption']}: {spec}", block["claims"])
    elif kind == "slide_figure":
        yield Item(name, path, f"Photo, {block['caption']}: {block['alt']}", block["claims"])


def callout_title(block):
    return f"{block['title']}: " if block.get("title") else ""


def callouts_in(section):
    for block in section["blocks"]:
        if block["type"] == "callout":
            yield block
        elif block["type"] == "callout_row":
            yield from block["callouts"]


def strings_in(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            if key not in {"claims", "type", "kind", "variant", "id", "source", "target", "role"}:
                yield from strings_in(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings_in(child)


def at(section, path):
    for step in path:
        section = section[step]
    return section


def numbers_in(text):
    return {
        float(found.replace(",", "").replace("−", "-")) for found in NUMBER.findall(text)
    }


def visual_problem(block, claims):
    """Why a drawing cannot be shown, or None."""
    spec = block["spec"]
    if spec["kind"] in CHARTS:
        cited = " ".join(claims[i] for i in block["claims"] if i in claims)
        missing = {p["value"] for p in spec["points"]} - numbers_in(cited)
        if missing:
            return "plots values that its cited claims do not give"
        unit = spec["unit"].strip().lower()
        if unit not in cited.lower() and not (unit == "%" and "percent" in cited.lower()):
            return "uses a unit that its cited claims do not give"
    try:
        render_visual(SPEC.validate_python(spec))
    except (VisualError, ValidationError) as exc:
        return f"cannot be drawn: {exc}" if isinstance(exc, VisualError) else "has an invalid spec"
    return None


def check_section(section, brief) -> list[Problem]:
    """Everything wrong with a section that code can tell."""
    problems = []
    allowed = set(brief.claims)
    disputed = {i for conflict in brief.conflicts for i in conflict["claims"]}
    for item in items_of(section):
        block = at(section, item.path) if item.path[0] == "blocks" else {}
        is_open = block.get("variant") == "check_with_prof"
        usable = allowed | disputed if is_open else allowed
        for claim in item.claims:
            if claim in usable:
                continue
            overruled = claim in disputed
            problems.append(Problem(item.id, (
                f"{claim} is disputed; only a check_with_prof callout may use it" if overruled
                else f"{claim} is not one of this section's claims"
            )))
        if item.needs_claims and not item.claims:
            problems.append(Problem(item.id, "states a fact without citing a claim"))
        problems += style_problems(item, block)
        if block.get("type") == "visual" and (reason := visual_problem(block, brief.claims)):
            problems.append(Problem(item.id, reason))
        is_row = item.path[0] == "blocks" and len(item.path) == 4 and item.path[2] == "rows"
        if is_row and any(EMPTY_CELL.match(cell) for cell in block["cells"]):
            problems.append(Problem(item.id, "has a cell without content; fill every cell from "
                                    "the claims, or show this row as bullets"))
    problems += figure_problems(section, brief)
    counted = [c for c in callouts_in(section) if c["variant"] != "check_with_prof"]
    if len(counted) > MAX_CALLOUTS:
        problems.append(Problem(None, f"has {len(counted)} callouts; keep the best {MAX_CALLOUTS}"))
    problems += [Problem(None, text) for text, _ in missing_notes(section, brief)]
    return problems


def style_problems(item, block):
    texts = list(strings_in(block)) if block else [item.text]
    found = []
    # Captions have their own limits, and a note must be able to state both sides in full.
    free = block.get("type") in {"visual", "slide_figure"} or block.get("variant") == "check_with_prof"
    if not free and any(len(t) > MAX_TEXT for t in texts):
        found.append(Problem(item.id, f"is longer than {MAX_TEXT} characters; split it"))
    if any(MARKUP.search(t) for t in texts):
        found.append(Problem(item.id, "uses markup other than **term**, x_{2} and x^{2}"))
    if any(t.count("**") % 2 for t in texts):
        found.append(Problem(item.id, "has an unclosed **"))
    return found


def figure_problems(section, brief):
    seen = 0
    for n, block in enumerate(section["blocks"]):
        if block["type"] != "slide_figure":
            continue
        seen += 1
        name = f"b{n + 1}"
        if block["figure_id"] != brief.slide_figure:
            yield Problem(name, f"shows {block['figure_id']}, which is not available")
        elif seen > 1:
            yield Problem(name, "repeats a figure")
        elif n == 0:
            # Also keeps two figures from meeting where one section ends and the next begins.
            yield Problem(name, "must follow the text that introduces it")


def after_opening(blocks):
    """Where a photo may go: behind the first block that has text of its own."""
    return next((n for n, block in enumerate(blocks, 1) if block["type"] != "subheading"), len(blocks))


def missing_notes(section, brief):
    """(problem, ready-made callout) for each conflict or open question that is not shown."""
    notes = [c for c in callouts_in(section) if c["variant"] == "check_with_prof"]
    for conflict in brief.conflicts:
        sides = set(conflict["claims"])
        if not any(len(sides & set(note["claims"])) > 1 for note in notes):
            yield (
                "needs a check_with_prof callout citing " + " and ".join(conflict["claims"]),
                note_block(conflict["description"], list(conflict["claims"])[:12]),
            )
    uncited = sum(not note["claims"] for note in notes)
    for question in brief.open_questions[uncited:]:
        yield (
            f"needs a check_with_prof callout without claims for: {question}",
            note_block(f"Your materials do not answer this: {question}", []),
        )


def note_block(text, claims):
    text = MARKUP.sub("", text).replace("**", "")[:400]
    return {"type": "callout", "variant": "check_with_prof", "text": text, "claims": claims}


def remove_items(section, names):
    """Take out single items, then any block left without content."""
    doomed = {item.path for item in items_of(section) if item.id in names}
    blocks = []
    for b, block in enumerate(section["blocks"]):
        if ("blocks", b) in doomed:
            continue
        for key in ("items", "steps", "rows", "callouts"):
            if isinstance(block.get(key), list):
                kept = [v for n, v in enumerate(block[key]) if ("blocks", b, key, n) not in doomed]
                if key == "rows" and len(kept) < len(block[key]):
                    # The caption describes the whole table, and one row compares nothing.
                    block = {**block, "caption": None}
                    kept = kept if len(kept) > 1 else []
                block = {**block, key: kept}
                if key == "callouts" and len(kept) == 1:
                    block = kept[0]
                elif len(kept) < (2 if key in {"steps", "callouts"} else 1):
                    block = None
                    break
        if block is not None:
            blocks.append(block)
    # A subheading needs something under it.
    blocks = [
        block for n, block in enumerate(blocks)
        if block["type"] != "subheading"
        or (n + 1 < len(blocks) and blocks[n + 1]["type"] != "subheading")
    ]
    questions = [q for n, q in enumerate(section["cue_questions"]) if f"q{n + 1}" not in names]
    return {**section, "cue_questions": questions, "blocks": blocks}


def plain_summary(brief):
    """The first planned claim that fits: short, true and traceable."""
    fits = (t for t in brief.claims.values() if len(t) <= 160 and not MARKUP.search(t) and "**" not in t)
    return next(fits, f"The main points of {brief.title}.")


def finish(section, brief, names=()):
    """Remove what is still wrong, add the notes that are missing, and prove the result."""
    section = remove_items(section, set(names))
    for _ in range(4):
        problems = check_section(section, brief)
        bad = {p.item for p in problems if p.item}
        spare = [
            item.id for item in items_of(section)
            if at(section, item.path if item.path[0] == "blocks" else ()).get("variant")
            not in {None, "check_with_prof"}
        ][MAX_CALLOUTS:]
        if not bad and not spare:
            break
        section = remove_items(section, bad | set(spare))
        if "summary" in bad:
            section["summary"] = plain_summary(brief)
    notes = [note for _, note in missing_notes(section, brief)]
    section["blocks"] = section["blocks"][: MAX_BLOCKS - len(notes)] + notes
    spares = [f"What are the main points of {brief.title}?", "Which part would you find hard to explain?"]
    section["cue_questions"] += spares[: max(0, 2 - len(section["cue_questions"]))]
    content = [b for b in section["blocks"] if b["type"] not in {"callout", "subheading"}]
    if not content or check_section(section, brief):
        raise StageOutputError(f"Section {brief.id} has no usable content")
    return SectionContent.model_validate(section).model_dump(exclude_none=True)

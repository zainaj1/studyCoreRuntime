"""Measure and wrap text with the bundled fonts' own widths, so labels fit by construction."""

import json
import re
from functools import lru_cache
from pathlib import Path

SUBSCRIPTS = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", "0123456789+−=()", strict=True))
SUPERSCRIPTS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾", "0123456789+−=()", strict=True))
SHIFTED = re.compile(r"([_^])\{([^{}]+)\}")
SMALL = 0.7  # Size of subscripts and superscripts.


class VisualError(ValueError):
    """The spec is valid but cannot be drawn cleanly. The caller drops the visual."""


@lru_cache(maxsize=1)
def widths():
    return json.loads((Path(__file__).parent / "font_widths.json").read_text())


def normalize(text):
    """Write typed subscripts and superscripts in the guide's own grammar."""
    for marker, table in (("_", SUBSCRIPTS), ("^", SUPERSCRIPTS)):
        text = re.sub(
            f"[{''.join(table)}]+",
            lambda m, marker=marker, table=table: (
                marker + "{" + "".join(table[c] for c in m[0]) + "}"
            ),
            text,
        )
    return text


def runs(text):
    """Split into (text, shift) runs: 0 on the line, -1 subscript, 1 superscript."""
    text = normalize(text).replace("**", "")
    result, position = [], 0
    for match in SHIFTED.finditer(text):
        if match.start() > position:
            result.append((text[position : match.start()], 0))
        result.append((match[2], -1 if match[1] == "_" else 1))
        position = match.end()
    if position < len(text):
        result.append((text[position:], 0))
    return result


def run_width(text, size, font, shift=0):
    table = widths()[font]
    missing = [c for c in text if c not in table]
    if missing:
        raise VisualError(f"No glyph for U+{ord(missing[0]):04X}")
    return sum(table[c] for c in text) / 1000 * size * (SMALL if shift else 1)


def text_width(text, size, font="body"):
    return sum(run_width(part, size, font, shift) for part, shift in runs(text))


def wrap(text, width, size, font="body", max_lines=4):
    """Break at spaces. Text that cannot fit is an error, never clipped."""
    text = SHIFTED.sub(lambda m: m[0].replace(" ", "\u00a0"), normalize(text))
    lines = [""]
    for word in text.split():
        candidate = f"{lines[-1]} {word}".strip()
        if text_width(candidate, size, font) <= width:
            lines[-1] = candidate
        elif lines[-1]:
            lines.append(word)
        else:
            lines[-1] = word
        if text_width(lines[-1], size, font) > width:
            raise VisualError("A word is wider than its box")
    if len(lines) > max_lines:
        raise VisualError("A label needs too many lines")
    return lines

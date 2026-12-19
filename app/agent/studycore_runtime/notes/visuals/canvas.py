"""A drawing surface that knows where everything is and refuses overlaps."""

from html import escape
from math import atan2, cos, sin
from typing import NamedTuple

from .text import SMALL, VisualError, run_width, runs, text_width, wrap

WIDTH = 520
INK, MUTED, PAPER = "#2C2C2C", "#5E5E5E", "#FFFDF8"
FAMILIES = {
    "body": 'font-family="Nunito, StudyCore Symbols"',
    "bold": 'font-family="Nunito, StudyCore Symbols" font-weight="700"',
    "hand": 'font-family="Caveat, StudyCore Symbols" font-weight="700"',
}


class Colour(NamedTuple):
    fill: str
    stroke: str
    text: str


PALETTE = {
    "main": Colour("#EEEDFE", "#534AB7", "#3C3489"),
    "input": Colour("#E6F1FB", "#185FA5", "#0C447C"),
    "output": Colour("#E1F5EE", "#1D9E75", "#085041"),
    "energy": Colour("#FAEEDA", "#BA7517", "#633806"),
    "warning": Colour("#FAECE7", "#D85A30", "#712B13"),
    "neutral": Colour("#F3F1EC", "#878787", "#444444"),
}


class Rect(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float

    @property
    def center(self):
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    def grow(self, by):
        return Rect(self.left - by, self.top - by, self.right + by, self.bottom + by)

    def overlaps(self, other):
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )

    def contains(self, other):
        return (
            self.left <= other.left
            and self.top <= other.top
            and self.right >= other.right
            and self.bottom >= other.bottom
        )

    def hits(self, start, end):
        """Whether a segment passes through this rectangle (Liang-Barsky clipping)."""
        (x, y), dx, dy = start, end[0] - start[0], end[1] - start[1]
        low, high = 0.0, 1.0
        for p, q in (
            (-dx, x - self.left),
            (dx, self.right - x),
            (-dy, y - self.top),
            (dy, self.bottom - y),
        ):
            if p == 0:
                if q <= 0:
                    return False
            elif p < 0:
                low = max(low, q / p)
            else:
                high = min(high, q / p)
        return low < high


def edge_point(rect, toward, gap=4):
    """Where a line from the rectangle's centre to a point leaves it, plus a small gap."""
    x, y = rect.center
    dx, dy = toward[0] - x, toward[1] - y
    half_w, half_h = (rect.right - rect.left) / 2 + gap, (rect.bottom - rect.top) / 2 + gap
    scale = min(half_w / abs(dx) if dx else 1e9, half_h / abs(dy) if dy else 1e9)
    return x + dx * scale, y + dy * scale


def number(value):
    return f"{value:.1f}".rstrip("0").rstrip(".")


class Canvas:
    def __init__(self):
        self.parts, self.texts, self.nodes, self.lines = [], [], [], []

    def add(self, markup):
        self.parts.append(markup)

    def text(self, x, baseline, text, size=12, font="body", colour=INK, anchor="middle"):
        """Draw one line. Each run is placed by measurement, so subscripts sit correctly."""
        width = text_width(text, size, font)
        left = x - {"start": 0, "middle": width / 2, "end": width}[anchor]
        self.texts.append(Rect(left, baseline - size * 0.74, left + width, baseline + size * 0.24))
        for part, shift in runs(text):
            scale = SMALL if shift else 1
            y = baseline + (size * 0.18 if shift < 0 else -size * 0.34 if shift else 0)
            self.add(
                f'<text x="{number(left)}" y="{number(y)}" font-size="{number(size * scale)}" '
                f'{FAMILIES[font]} fill="{colour}" xml:space="preserve">{escape(part)}</text>'
            )
            left += run_width(part, size, font, shift)

    def lines_of_text(self, x, top, lines, size=12, font="body", colour=INK, anchor="middle"):
        for index, line in enumerate(lines):
            baseline = top + size * 0.95 + index * size * 1.25
            self.text(x, baseline, line, size, font, colour, anchor)
        return top + len(lines) * size * 1.25

    def shape(self, rect, colour, radius=9, dashed=False):
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        self.add(
            f'<rect x="{number(rect.left)}" y="{number(rect.top)}" '
            f'width="{number(rect.right - rect.left)}" '
            f'height="{number(rect.bottom - rect.top)}" rx="{radius}" '
            f'fill="{colour.fill}" stroke="{colour.stroke}" stroke-width="1.5"{dash}/>'
        )

    def box(self, rect, role, label, sublabel=None, size=12, radius=9, bold=True):
        """A node with centred text. Height must come from box_height for the same text."""
        colour, inner = PALETTE[role], rect.right - rect.left - 14
        title = wrap(label, inner, size, "bold" if bold else "body")
        detail = wrap(sublabel, inner, size - 1.5) if sublabel else []
        height = (len(title) * size + len(detail) * (size - 1.5)) * 1.25
        self.nodes.append(rect)
        self.shape(rect, colour, radius)
        x, middle = rect.center
        top = self.lines_of_text(
            x, middle - height / 2, title, size, "bold" if bold else "body", colour.text
        )
        self.lines_of_text(x, top, detail, size - 1.5, "body", colour.text)

    def path(self, points, colour=INK, dashed=False, arrow=True, checked=True, curve=None):
        """A straight or bent line, or one curve when a control point is given."""
        start, end = points[0], points[-1]
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        if curve:
            middle = f"Q{number(curve[0])} {number(curve[1])} {number(end[0])} {number(end[1])}"
            steps = [i / 8 for i in range(9)]
            track = [
                tuple(
                    (1 - t) ** 2 * start[axis] + 2 * t * (1 - t) * curve[axis] + t**2 * end[axis]
                    for axis in (0, 1)
                )
                for t in steps
            ]
        else:
            middle = " ".join(f"L{number(x)} {number(y)}" for x, y in points[1:])
            track = points
        style = (
            f'stroke="{colour}" stroke-width="1.6" fill="none" '
            f'stroke-linecap="round" stroke-linejoin="round"'
        )
        self.add(f'<path d="M{number(start[0])} {number(start[1])} {middle}" {style}{dash}/>')
        if arrow:
            before = curve or points[-2]
            angle = atan2(end[1] - before[1], end[0] - before[0])
            tips = [
                (end[0] - 7.5 * cos(angle + turn), end[1] - 7.5 * sin(angle + turn))
                for turn in (0.6, -0.6)
            ]
            d = " L".join(f"{number(x)} {number(y)}" for x, y in (tips[0], end, tips[1]))
            self.add(f'<path d="M{d}" {style}/>')
        if checked:
            self.lines += list(zip(track, track[1:], strict=False))

    def check(self, height):
        """Raise rather than return a drawing where anything overlaps or is cut off."""
        page = Rect(0, 0, WIDTH, height)
        if any(not page.contains(item) for item in self.texts + self.nodes):
            raise VisualError("Something falls outside the drawing")
        for index, text in enumerate(self.texts):
            if any(text.overlaps(other) for other in self.texts[index + 1 :]):
                raise VisualError("Two labels overlap")
            if any(node.overlaps(text) and not node.contains(text) for node in self.nodes):
                raise VisualError("A label crosses the edge of a box")
            if any(text.hits(*line) for line in self.lines):
                raise VisualError("A line crosses a label")
        for index, node in enumerate(self.nodes):
            if any(node.overlaps(other) for other in self.nodes[index + 1 :]):
                raise VisualError("Two boxes overlap")
            if any(node.grow(-2).hits(*line) for line in self.lines):
                raise VisualError("A line crosses a box")

    def svg(self, height):
        self.check(height)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {number(height)}" '
            f'width="{WIDTH}" height="{number(height)}">' + "".join(self.parts) + "</svg>"
        )


def box_height(width, label, sublabel=None, size=12, bold=True, padding=18):
    inner = width - 14
    title = wrap(label, inner, size, "bold" if bold else "body")
    detail = wrap(sublabel, inner, size - 1.5) if sublabel else []
    return (len(title) * size + len(detail) * (size - 1.5)) * 1.25 + padding

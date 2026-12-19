"""Lay out each kind of visual. Positions come from measured text, never from the model."""

from itertools import combinations, permutations
from math import ceil, cos, floor, hypot, log10, pi, sin
from random import Random

from .canvas import (
    INK,
    MUTED,
    PALETTE,
    PAPER,
    WIDTH,
    Canvas,
    Colour,
    Rect,
    box_height,
    edge_point,
    number,
)
from .illustrations import draw, part_point
from .text import VisualError, text_width, wrap

EDGE = 8  # Space kept free at the sides.


def rect_at(x, y, width, height):
    return Rect(x - width / 2, y - height / 2, x + width / 2, y + height / 2)


def process_flow(canvas, spec):
    """Rows of steps that turn back like a snake, so arrows never cross anything."""
    steps = spec.steps
    has_labels = any(step.arrow for step in steps[:-1])
    labels = [step.arrow for step in steps[:-1] if step.arrow]
    gap = max([38] + [min(text_width(label, 15, "hand"), 96) + 22 for label in labels])
    most = 3 if has_labels else 4
    for per_row in range(most, 1, -1):
        rows = ceil(len(steps) / per_row)
        columns = ceil(len(steps) / rows)
        # Fewer boxes in a row may be wider, so long words still fit.
        width = min(
            (WIDTH - 2 * EDGE - gap * (columns - 1)) / columns, 170 if per_row == most else 230
        )
        try:
            height = max(46, *(box_height(width, step.label, step.sublabel) for step in steps))
            break
        except VisualError:
            if per_row == 2:
                raise
    left = (WIDTH - columns * width - (columns - 1) * gap) / 2
    row_gap = 46 if has_labels else 34
    label_space = 30 if has_labels else 0
    top = EDGE + max(0, label_space - height / 2 + 8)
    boxes = []
    for index, step in enumerate(steps):
        row, column = divmod(index, columns)
        if row % 2:
            column = columns - 1 - column
        x = left + column * (width + gap)
        y = top + row * (height + row_gap)
        boxes.append(Rect(x, y, x + width, y + height))
        canvas.box(boxes[-1], step.role, step.label, step.sublabel)
    for step, one, two in zip(steps, boxes, boxes[1:], strict=False):
        canvas.path([edge_point(one, two.center), edge_point(two, one.center)])
        if not step.arrow:
            continue
        (x1, y1), (x2, y2) = one.center, two.center
        if y1 == y2:
            lines = wrap(step.arrow, gap - 16, 15, "hand", 2)
            canvas.lines_of_text(
                (x1 + x2) / 2, y1 - 6 - len(lines) * 18.75, lines, 15, "hand", MUTED
            )
        else:
            # Beside the turn, on the side that has room.
            side, anchor = (-8, "end") if x1 > WIDTH / 2 else (8, "start")
            canvas.text(x1 + side, (y1 + y2) / 2 + 5, step.arrow, 15, "hand", MUTED, anchor)
    return boxes[-1].bottom + EDGE if rows == 1 else max(b.bottom for b in boxes) + EDGE


def cycle(canvas, spec):
    count = len(spec.stages)
    if count > 5:
        return long_cycle(canvas, spec)
    width = 126
    height = max(40, *(box_height(width, stage.label) for stage in spec.stages))
    rx, ry = 184, 58 + height
    middle = (WIDTH / 2, EDGE + height / 2 + ry)
    boxes = []
    for index, stage in enumerate(spec.stages):
        angle = -pi / 2 + 2 * pi * index / count
        x, y = middle[0] + rx * cos(angle), middle[1] + ry * sin(angle)
        boxes.append(rect_at(x, y, width, height))
        canvas.box(boxes[-1], stage.role, stage.label)
    for one, two in zip(boxes, boxes[1:] + boxes[:1], strict=True):
        x, y = (one.center[0] + two.center[0]) / 2, (one.center[1] + two.center[1]) / 2
        # Bend each arrow away from the middle so the loop reads as round.
        curve = (x + (x - middle[0]) * 0.28, y + (y - middle[1]) * 0.28)
        canvas.path([edge_point(one, curve), edge_point(two, curve)], curve=curve)
    if spec.center:
        lines = wrap(spec.center, 130, 18, "hand", 2)
        bottom = min(box.top for box in boxes if box.center[1] > middle[1])
        center = (boxes[0].bottom + bottom) / 2
        canvas.lines_of_text(
            middle[0], center - len(lines) * 11, lines, 18, "hand", PALETTE["main"].text
        )
    return max(box.bottom for box in boxes) + EDGE


def long_cycle(canvas, spec):
    """Six or more stages: along the top, back along the bottom, then up to the start."""
    stages, columns, gap = spec.stages, ceil(len(spec.stages) / 2), 24
    width = (WIDTH - 2 * EDGE - gap * (columns - 1)) / columns
    height = max(42, *(box_height(width, stage.label) for stage in stages))
    middle = 54 if spec.center else 36
    boxes = []
    for index, stage in enumerate(stages):
        bottom_row = index >= columns
        column = 2 * columns - 1 - index if bottom_row else index
        x, y = EDGE + column * (width + gap), EDGE + bottom_row * (height + middle)
        boxes.append(Rect(x, y, x + width, y + height))
        canvas.box(boxes[-1], stage.role, stage.label)
    for one, two in zip(boxes, boxes[1:], strict=False):
        canvas.path([edge_point(one, two.center), edge_point(two, one.center)])
    last, first = boxes[-1], boxes[0]
    if last.left == first.left:
        canvas.path([edge_point(last, first.center), edge_point(first, last.center)])
    else:
        x, y = first.center[0], last.center[1]
        canvas.path([(last.left - 4, y), (x, first.bottom + 4)], curve=(x, y))
    if spec.center:
        canvas.text(
            WIDTH / 2, EDGE + height + middle / 2 + 6, spec.center, 18, "hand",
            PALETTE["main"].text,
        )  # fmt: skip
    return 2 * EDGE + 2 * height + middle


def input_output(canvas, spec):
    size = 104 if spec.illustration else 0
    label = wrap(spec.process, 150, 17, "hand", 2)
    process_height = (
        size + 8 + len(label) * 21 if size else box_height(148, spec.process, padding=34)
    )
    half = 62 if size else 74
    columns = []
    for items in (spec.inputs, spec.outputs):
        # Short labels make pills; longer ones wrap inside the widest box that leaves an arrow.
        width = max(64, *(text_width(item, 12, "bold") + 24 for item in items))
        width = min(width, WIDTH / 2 - half - 2 * 10 - EDGE - 22)
        heights = [max(26, box_height(width, item, padding=11)) for item in items]
        columns.append((items, width, heights, sum(heights) + 8 * (len(items) - 1)))
    height = max(process_height, 60, *(column[3] for column in columns))
    middle = EDGE + height / 2
    for (items, width, heights, total), role, side in zip(
        columns, ("input", "output"), (-1, 1), strict=True
    ):
        x = max(EDGE + width / 2, 90)
        x = x if side < 0 else WIDTH - x
        top = middle - total / 2
        for item, tall in zip(items, heights, strict=True):
            canvas.box(rect_at(x, top + tall / 2, width, tall), role, item, radius=13)
            top += tall + 8
        outer = (x - side * (width / 2 + 10), middle)
        inner = (WIDTH / 2 + side * (half + 10), middle)
        canvas.path([outer, inner] if side < 0 else [inner, outer])
    if size:
        top = middle - process_height / 2
        canvas.add(draw(spec.illustration, WIDTH / 2 - size / 2, top, size))
        canvas.lines_of_text(WIDTH / 2, top + size + 6, label, 17, "hand", INK)
    else:
        canvas.box(rect_at(WIDTH / 2, middle, 2 * half, process_height), "main", spec.process)
    return height + 2 * EDGE


def bulleted(canvas, items, left, top, width, colour):
    for item in items:
        lines = wrap(item, width - 14, 11.5)
        canvas.text(left, top + 11, "•", 12, "bold", colour, "start")
        top = canvas.lines_of_text(left + 12, top, lines, 11.5, "body", INK, "start") + 4
    return top


def comparison(canvas, spec):
    width, inner = (WIDTH - 2 * EDGE - 16) / 2, (WIDTH - 2 * EDGE - 16) / 2 - 24

    def list_height(items, available):
        return sum(len(wrap(item, available - 14, 11.5)) * 14.4 + 4 for item in items)

    height = 44 + max(list_height(spec.left, inner), list_height(spec.right, inner))
    for title, items, role, x in (
        (spec.left_title, spec.left, "main", EDGE),
        (spec.right_title, spec.right, "output", EDGE + width + 16),
    ):
        colour = PALETTE[role]
        panel = Rect(x, EDGE, x + width, EDGE + height)
        canvas.nodes.append(panel)
        canvas.shape(panel, colour, 10)
        canvas.text(x + width / 2, EDGE + 21, title, 13, "bold", colour.text)
        bulleted(canvas, items, x + 12, EDGE + 34, inner, colour.stroke)
    bottom = EDGE + height
    if spec.shared:
        shared = 30 + list_height(spec.shared, WIDTH - 2 * EDGE - 24)
        panel = Rect(EDGE, bottom + 10, WIDTH - EDGE, bottom + 10 + shared)
        canvas.nodes.append(panel)
        canvas.shape(panel, PALETTE["energy"], 10)
        canvas.text(WIDTH / 2, bottom + 30, "Both", 17, "hand", PALETTE["energy"].text)
        bulleted(canvas, spec.shared, EDGE + 12, bottom + 36, WIDTH - 2 * EDGE - 24, INK)
        bottom = panel.bottom
    return bottom + EDGE


def hierarchy(canvas, spec):
    count = len(spec.branches)
    width = min((WIDTH - 2 * EDGE - 14 * (count - 1)) / count, 200)
    left = (WIDTH - count * width - 14 * (count - 1)) / 2
    root_width = min(max(text_width(spec.root, 13, "bold") + 36, 120), 260)
    root = Rect(WIDTH / 2 - root_width / 2, EDGE, WIDTH / 2 + root_width / 2, EDGE + 36)
    canvas.box(root, "main", spec.root, size=13)
    top, rail = root.bottom + 36, root.bottom + 18
    branch_height = max(box_height(width, branch.label) for branch in spec.branches)
    bottom = top + branch_height
    for index, branch in enumerate(spec.branches):
        x = left + index * (width + 14)
        box = Rect(x, top, x + width, top + branch_height)
        canvas.box(box, "output", branch.label)
        middle = box.center[0]
        points = [(WIDTH / 2, root.bottom), (WIDTH / 2, rail), (middle, rail), (middle, top)]
        canvas.path(points, MUTED, arrow=False)
        y = box.bottom + 10
        for child in branch.children:
            height = box_height(width - 18, child, size=11, bold=False, padding=12)
            leaf = Rect(x + 18, y, x + width, y + height)
            canvas.box(leaf, "neutral", child, size=11, radius=6, bold=False)
            trunk = [(x + 10, box.bottom), (x + 10, leaf.center[1]), (leaf.left, leaf.center[1])]
            canvas.path(trunk, MUTED, arrow=False)
            y = leaf.bottom + 7
            bottom = max(bottom, leaf.bottom)
    return bottom + EDGE


def timeline(canvas, spec):
    dates = max(text_width(event.date, 16, "hand") for event in spec.events)
    line, top, dots = EDGE + dates + 20, EDGE + 4, []
    colour = PALETTE["main"]
    for event in spec.events:
        lines = wrap(event.label, WIDTH - line - 20 - EDGE, 12)
        dots.append(top + 8)
        canvas.text(line - 16, top + 13, event.date, 16, "hand", colour.text, "end")
        bottom = canvas.lines_of_text(line + 18, top, lines, 12, "body", INK, "start")
        top = max(bottom, top + 18) + 12
    canvas.path([(line, dots[0]), (line, dots[-1])], colour.stroke, arrow=False)
    for y in dots:
        canvas.add(
            f'<circle cx="{number(line)}" cy="{number(y)}" r="5" fill="{colour.fill}" '
            f'stroke="{colour.stroke}" stroke-width="1.8"/>'
        )
    return top - 12 + EDGE


def crosses(one, two):
    """Whether two segments cross, ignoring a shared end."""
    (a, b), (c, d) = one, two
    if {a, b} & {c, d}:
        return False

    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def labeled_structure(canvas, spec):
    size, column = 190, 292
    wrapped = [wrap(label.text, WIDTH - column - EDGE, 12.5) for label in spec.labels]
    needed = sum(len(lines) * 15.7 + 12 for lines in wrapped)
    height = max(size, needed)
    top = EDGE + (height - size) / 2
    canvas.add(draw(spec.illustration, 24, top, size))
    points = [part_point(spec.illustration, label.part, 24, top, size) for label in spec.labels]
    spare = (height - needed) / len(wrapped)

    def arrange(order):
        y, places = EDGE + 6 + spare / 2, {}
        for index in order:
            places[index] = y
            y += len(wrapped[index]) * 15.7 + 12 + spare
        ends = {i: (column - 8, places[i] + len(wrapped[i]) * 7.9) for i in order}
        leaders = [(points[i], ends[i]) for i in order]
        tangles = sum(crosses(a, b) for a, b in combinations(leaders, 2))
        length = sum(abs(a[1] - b[1]) for a, b in leaders)
        return tangles, length, places, ends

    orders = permutations(range(len(wrapped)))
    _, _, places, ends = min(map(arrange, orders), key=lambda found: found[:2])
    for index, lines in enumerate(wrapped):
        x, y = points[index]
        canvas.path([points[index], ends[index]], MUTED, arrow=False)
        canvas.add(
            f'<circle cx="{number(x)}" cy="{number(y)}" r="3" fill="{INK}" '
            f'stroke="{PAPER}" stroke-width="1"/>'
        )
        canvas.lines_of_text(column, places[index], lines, 12.5, "body", INK, "start")
    return height + 2 * EDGE


def badge(canvas, x, y, text):
    """A small numbered marker that a legend line explains."""
    colour = PALETTE["neutral"]
    canvas.add(
        f'<circle cx="{number(x)}" cy="{number(y)}" r="9" fill="#FFFFFF" '
        f'stroke="{colour.stroke}" stroke-width="1.2"/>'
    )
    canvas.text(x, y + 3.8, text, 10.5, "bold", colour.text)


def legend(canvas, entries, top):
    for index, entry in enumerate(entries, 1):
        lines = wrap(entry, WIDTH - 2 * EDGE - 34, 11.5)
        badge(canvas, EDGE + 12, top + 9, str(index))
        bottom = canvas.lines_of_text(EDGE + 30, top + 2, lines, 11.5, "body", INK, "start")
        top = max(bottom, top + 18) + 5
    return top


def venn(canvas, spec):
    """Items unique to a set are written inside it; shared ones are numbered and listed."""
    radius = 112 if len(spec.sets) == 2 else 96
    middles = (
        [(188, 148), (332, 148)] if len(spec.sets) == 2 else [(198, 132), (322, 132), (260, 232)]
    )
    roles = ("main", "output", "energy")
    for (x, y), role in zip(middles, roles, strict=False):
        colour = PALETTE[role]
        canvas.add(
            f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{colour.fill}" fill-opacity="0.6" '
            f'stroke="{colour.stroke}" stroke-width="1.6"/>'
        )
    bottom = max(y for _, y in middles) + radius
    centroid = (260, sum(y for _, y in middles) / len(middles))
    for index, (group, (x, y), role) in enumerate(zip(spec.sets, middles, roles, strict=False)):
        colour = PALETTE[role]
        if index == 2:
            title, spot = (x, bottom + 18), (x, y + 44)
            bottom += 26
        else:
            side = -1 if index == 0 else 1
            title = (x + side * 40, y - radius - 8)
            spot = (x + side * (52 if len(spec.sets) == 2 else 44), y - 6)
        canvas.text(*title, group.label, 13, "bold", colour.text)
        lines = [line for item in group.items for line in wrap(item, 92, 11)]
        start = spot[1] - len(lines) * 6.9
        before = len(canvas.texts)
        canvas.lines_of_text(spot[0], start, lines, 11, "body", INK)
        for text in canvas.texts[before:]:
            corners = [(a, b) for a in (text.left, text.right) for b in (text.top, text.bottom)]
            for other, (cx, cy) in enumerate(middles):
                inside = [hypot(a - cx, b - cy) < radius - 3 for a, b in corners]
                if (other == index and not all(inside)) or (other != index and any(inside)):
                    raise VisualError("An item does not fit in its set")
    entries = []
    for number_, overlap in enumerate(spec.overlaps, 1):
        if len(overlap.sets) == len(spec.sets):
            x, y = centroid
        else:
            a, b = (middles[i] for i in overlap.sets)
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            away = 0.55
            x, y = x + (x - centroid[0]) * away, y + (y - centroid[1]) * away
        badge(canvas, x, y, str(number_))
        names = " + ".join(spec.sets[i].label for i in sorted(overlap.sets))
        entries.append(f"**{names}:** " + "; ".join(overlap.items))
    return legend(canvas, entries, bottom + 14) + 2


def ticks(low, high):
    """Round axis steps that cover the data and zero."""
    low, high = min(0, low), max(0, high)
    if low == high:
        high = 1
    rough = (high - low) / 4
    power = 10 ** floor(log10(rough))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= rough * 0.999)
    first, last = floor(low / step), ceil(high / step)
    return [round(i * step, 10) for i in range(first, last + 1)]


def value_text(value):
    return (
        f"{value:.4g}" if abs(value) < 1e6 and (abs(value) >= 1e-3 or not value) else f"{value:.2e}"
    )


def chart(canvas, spec):
    values = [point.value for point in spec.points]
    marks = ticks(min(values), max(values))
    left = EDGE + max(text_width(value_text(mark), 10.5) for mark in marks) + 10
    right, top, bottom = WIDTH - EDGE, 50, 230
    canvas.text(EDGE, 18, f"{spec.y_label} ({spec.unit})", 12, "bold", INK, "start")

    def y(value):
        return bottom - (value - marks[0]) / (marks[-1] - marks[0]) * (bottom - top)

    for mark in marks:
        colour = MUTED if mark == 0 else "#E7E3DA"
        canvas.path([(left, y(mark)), (right, y(mark))], colour, arrow=False, checked=False)
        canvas.text(left - 6, y(mark) + 3.5, value_text(mark), 10.5, "body", MUTED, "end")
    step, previous, lowest = (right - left) / len(spec.points), None, bottom
    main = PALETTE["main"]
    for index, point in enumerate(spec.points):
        x, height = left + step * (index + 0.5), y(point.value)
        if spec.kind == "bar_chart":
            base, width = y(0), min(step * 0.62, 64)
            shape = Rect(
                x - width / 2, min(base, height), x + width / 2, max(base, height, base + 1)
            )
            canvas.shape(shape, Colour("#CECBF6", main.stroke, main.text), 3)
        else:
            if previous:
                canvas.path([previous, (x, height)], main.stroke, arrow=False, checked=False)
            previous = (x, height)
        below = point.value < 0
        label_y = height + 16 if below else height - 8
        text = value_text(point.value)
        half = text_width(text, 11, "bold") / 2 + 2
        canvas.add(
            f'<rect x="{number(x - half)}" y="{number(label_y - 9.5)}" '
            f'width="{number(2 * half)}" height="12" fill="{PAPER}"/>'
        )
        canvas.text(x, label_y, text, 11, "bold", main.text)
        lines = wrap(point.label, step - 4, 10.5)
        lowest = max(lowest, canvas.lines_of_text(x, bottom + 18, lines, 10.5, "body", INK))
    if spec.kind == "line_chart":
        for index, point in enumerate(spec.points):
            canvas.add(
                f'<circle cx="{number(left + step * (index + 0.5))}" cy="{number(y(point.value))}" '
                f'r="3.5" fill="{main.stroke}"/>'
            )
    if spec.x_label:
        canvas.text((left + right) / 2, lowest + 14, spec.x_label, 11.5, "body", MUTED)
        lowest += 18
    return lowest + EDGE


CELLS = [(88, 0), (260, 0), (432, 0), (174, 1), (346, 1), (88, 2), (260, 2), (432, 2)]
MAP_BOX, MAP_ROW = 116, 98


def concept_map(canvas, spec):
    """Try arrangements on a staggered grid and keep the one with the fewest tangles."""
    height = max(40, *(box_height(MAP_BOX, node.label) for node in spec.nodes))
    if height > 62:
        raise VisualError("A concept label is too long")
    names = [node.id for node in spec.nodes]
    links = [(names.index(edge.source), names.index(edge.target)) for edge in spec.edges]
    middles = [(x, EDGE + 31 + row * MAP_ROW) for x, row in CELLS]
    boxes = [rect_at(x, y, MAP_BOX, height) for x, y in middles]
    hit = {
        (a, b, c): boxes[c].grow(6).hits(middles[a], middles[b])
        for a, b, c in permutations(range(8), 3)
    }
    tangle = {
        (a, b, c, d): crosses((middles[a], middles[b]), (middles[c], middles[d]))
        for a, b, c, d in permutations(range(8), 4)
    }

    def cost(cells):
        used = cells[: len(names)]
        lines = [(used[a], used[b]) for a, b in links]
        hits = sum(hit[a, b, c] for a, b in lines for c in used if c not in (a, b))
        crossings = sum(
            tangle[(*one, *two)] for one, two in combinations(lines, 2) if len({*one, *two}) == 4
        )
        length = sum(
            hypot(middles[a][0] - middles[b][0], middles[a][1] - middles[b][1]) for a, b in lines
        )
        order = sum(middles[a][1] > middles[b][1] for a, b in lines)  # Prefer reading downwards.
        return (
            1000 * hits
            + 100 * crossings
            + 12 * order
            + length / 20
            + 15 * max(CELLS[c][1] for c in used)
        )

    random, best = Random(0), None
    for attempt in range(14):
        cells = list(range(8))
        if attempt:
            random.shuffle(cells)
        current, improved = cost(cells), True
        while improved:
            improved = False
            for a, b in combinations(range(8), 2):
                cells[a], cells[b] = cells[b], cells[a]
                candidate = cost(cells)
                if candidate < current:
                    current, improved = candidate, True
                else:
                    cells[a], cells[b] = cells[b], cells[a]
        if best is None or current < best[0]:
            best = current, cells[: len(names)]
    used = best[1]
    first_row = min(CELLS[c][1] for c in used)
    placed = [
        Rect(b.left, b.top - first_row * MAP_ROW, b.right, b.bottom - first_row * MAP_ROW)
        for b in (boxes[c] for c in used)
    ]
    for node, box in zip(spec.nodes, placed, strict=True):
        canvas.box(box, node.role, node.label)
    lines = [
        (edge_point(placed[a], placed[b].center), edge_point(placed[b], placed[a].center))
        for a, b in links
    ]
    for line in lines:
        canvas.path(list(line))
    marks = []
    for index, (start, end) in enumerate(lines, 1):
        for t in (0.4, 0.5, 0.3, 0.6, 0.7):
            x, y = start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t
            spot = rect_at(x, y, 20, 20)
            others = [line for line in lines if line != (start, end)]
            if not (
                any(spot.overlaps(box) for box in placed + marks)
                or any(spot.hits(*line) for line in others)
            ):
                break
        else:
            raise VisualError("No room for an arrow label")
        marks.append(spot)
        badge(canvas, x, y, str(index))
    # A marker sits on its own arrow by design, so those lines are not checked against it.
    inside = {id(text) for text in canvas.texts if any(mark.contains(text) for mark in marks)}
    canvas.texts = [text for text in canvas.texts if id(text) not in inside]
    return (
        legend(canvas, [edge.label for edge in spec.edges], max(b.bottom for b in placed) + 14) + 2
    )


LAYOUTS = {
    "process_flow": process_flow,
    "cycle": cycle,
    "input_output": input_output,
    "comparison": comparison,
    "hierarchy": hierarchy,
    "timeline": timeline,
    "labeled_structure": labeled_structure,
    "venn": venn,
    "bar_chart": chart,
    "line_chart": chart,
    "concept_map": concept_map,
}


def render_visual(spec) -> str:
    """Return SVG for a valid spec, or raise VisualError if it cannot be drawn cleanly."""
    canvas = Canvas()
    return canvas.svg(LAYOUTS[spec.kind](canvas, spec))

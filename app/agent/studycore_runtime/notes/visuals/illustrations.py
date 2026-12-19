"""Small recognisable drawings on a 100 x 100 grid, with points that labels can refer to.

To add one: draw it here, then list its name and parts in catalog.py.
"""

from math import cos, pi, sin

from .canvas import PALETTE, number


def circle(x, y, r, fill="none", extra=""):
    return f'<circle cx="{number(x)}" cy="{number(y)}" r="{number(r)}" fill="{fill}"{extra}/>'


def path(d, fill="none", extra=""):
    return f'<path d="{d}" fill="{fill}"{extra}/>'


def rect(x, y, width, height, r=0, fill="none"):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{r}" fill="{fill}"/>'


def leaf(c):
    return path("M8 50 Q50 -4 92 50 Q50 104 8 50Z", "#C0DD97") + path(
        "M2 50H92M34 50L50 33M54 50L68 36M34 50L50 67M54 50L68 64"
    )


def cell(c):
    return (
        '<ellipse cx="50" cy="50" rx="46" ry="38" fill="' + c.fill + '"/>'
        + circle(40, 48, 14, "#CECBF6")
        + circle(40, 48, 4, c.stroke)
        + '<ellipse cx="72" cy="38" rx="12" ry="6" fill="#F5C4B3"/>'
        + path("M63 38q3 -5 6 0t6 0t6 0")
        + "".join(circle(x, y, 1.8, c.stroke) for x, y in ((62, 66), (70, 61), (74, 69)))
    )  # fmt: skip


def sun(c):
    rays = "".join(
        f"M{number(50 + 32 * cos(a))} {number(50 + 32 * sin(a))}"
        f"L{number(50 + 44 * cos(a))} {number(50 + 44 * sin(a))}"
        for a in (i * pi / 4 for i in range(8))
    )
    return circle(50, 50, 23, "#FAC775") + path(rays)


def neuron(c):
    return (
        path("M26 50L8 32M26 50L4 54M26 50L12 74M30 44L28 20M8 32L2 34M8 32L8 24")
        + path("M36 50C50 42 60 58 78 50M78 50L92 36M78 50L96 52M78 50L92 66")
        + circle(28, 50, 13, c.fill)
        + circle(28, 50, 4.5, "#CECBF6")
        + "".join(circle(x, y, 3, c.stroke) for x, y in ((93, 35), (97, 52), (93, 67)))
    )


def beaker(c):
    return (
        path("M26 52L24 86Q24 92 30 92H70Q76 92 76 86L74 52Z", "#B5D4F4")
        + path("M20 10H80M26 10V84Q26 92 34 92H66Q74 92 74 84V10")
        + path("M60 30H74M60 44H74M60 58H74M60 72H74")
    )


def atom(c):
    orbits = "".join(
        f'<ellipse cx="50" cy="50" rx="45" ry="17" fill="none" transform="rotate({turn} 50 50)"/>'
        for turn in (0, 60, 120)
    )
    electrons = circle(95, 50, 4, c.stroke) + circle(27.5, 11, 4, c.stroke)
    return orbits + circle(50, 50, 8, "#F5C4B3") + electrons + circle(27.5, 89, 4, c.stroke)


def heart(c):
    return (
        path("M44 24C42 8 60 4 64 14V26")
        + path("M50 94C14 70 8 46 16 32C24 18 42 20 50 32C58 20 76 18 84 32C92 "
            "46 86 70 50 94Z", "#F5C4B3")
        + path("M50 32V90M14 50H86", extra=' stroke-dasharray="4 3"')
    )  # fmt: skip


def gear(c):
    points = []
    for tooth in range(8):
        for offset, radius in ((-0.28, 34), (-0.2, 45), (0.2, 45), (0.28, 34)):
            a = tooth * pi / 4 + offset
            points.append(f"{number(50 + radius * cos(a))} {number(50 + radius * sin(a))}")
    return path("M" + "L".join(points) + "Z", c.fill) + circle(50, 50, 13, "#FFFDF8")


def globe(c):
    return (
        circle(50, 50, 42, c.fill)
        + '<ellipse cx="50" cy="50" rx="18" ry="42" fill="none"/>'
        + path("M8 50H92M14 29H86M14 71H86")
    )


def server(c):
    return "".join(
        rect(14, y, 72, 22, 4, c.fill) + circle(26, y + 11, 3, "#1D9E75") + path(f"M38 {y + 11}H74")
        for y in (12, 39, 66)
    )


def person(c):
    return circle(50, 28, 17, c.fill) + path("M14 92C14 64 30 54 50 54S86 64 86 92Z", c.fill)


def book(c):
    return (
        path("M6 20V86H94V20", c.fill)
        + path("M50 28C38 14 20 14 12 18V78C22 74 38 74 50 86C62 74 78 74 88 "
            "78V18C80 14 62 14 50 28Z", "#FFFFFF")
        + path("M50 28V86M20 32Q32 30 42 38M20 46Q32 44 42 52M80 32Q68 30 58 38M80 46Q68 44 58 52")
    )  # fmt: skip


def lightbulb(c):
    return (
        path("M38 70C38 58 22 54 22 34A28 28 0 0 1 78 34C78 54 62 58 62 70Z", "#FAEEDA")
        + path("M42 70L40 44L47 50L50 42L53 50L60 44L58 70")
        + rect(38, 70, 24, 17, 4, "#F3F1EC")
        + path("M38 78H62M45 92H55")
    )


def water_drop(c):
    return path("M50 6C50 6 18 46 18 64A32 32 0 0 0 82 64C82 46 50 6 50 6Z", "#B5D4F4") + path(
        "M32 64Q32 78 46 82"
    )


def dna(c):
    rungs = "M34 14H66M30 26H70M34 38H66M34 62H66M30 74H70M34 86H66"
    return (
        path(rungs)
        + path("M28 4C28 36 72 64 72 96", extra=' stroke-width="4"')
        + path("M72 4C72 36 28 64 28 96", extra=' stroke-width="4" stroke="#1D9E75"')
    )


def magnet(c):
    return (
        path("M14 34V50A36 36 0 0 0 86 50V34H64V50A14 14 0 0 1 36 50V34Z", c.fill)
        + path("M14 14H36V34H14Z", "#F5C4B3")
        + path("M64 14H86V34H64Z", "#B5D4F4")
    )


# name: (drawing, colour role, {part: point on the 100 x 100 grid})
ILLUSTRATIONS = {
    "atom": (atom, "main", {"nucleus": (50, 50), "electron": (95, 50), "orbit": (73, 88)}),
    "beaker": (
        beaker, "input",
        {"rim": (80, 10), "liquid": (45, 70), "scale": (70, 44), "base": (60, 92)},
    ),
    "book": (book, "main", {"cover": (91, 82), "page": (72, 62), "spine": (50, 40)}),
    "cell": (
        cell, "input",
        {"membrane": (78, 20), "nucleus": (48, 42), "cytoplasm": (50, 76),
         "mitochondrion": (78, 38), "ribosome": (74, 69)},
    ),
    "dna": (dna, "main", {"strand": (72, 94), "base_pair": (60, 26)}),
    "gear": (gear, "neutral", {"tooth": (93, 50), "body": (68, 36), "hub": (55, 55)}),
    "globe": (globe, "input", {"pole": (50, 8), "meridian": (68, 50), "equator": (88, 50)}),
    "heart": (
        heart, "warning",
        {"aorta": (62, 10), "right_atrium": (30, 38), "left_atrium": (70, 38),
         "right_ventricle": (38, 66), "left_ventricle": (62, 66)},
    ),
    "leaf": (
        leaf, "output",
        {"tip": (92, 50), "blade": (50, 84), "midrib": (44, 50), "vein": (62, 42),
         "stem": (4, 50)},
    ),
    "lightbulb": (
        lightbulb, "energy", {"glass": (74, 24), "filament": (55, 48), "base": (60, 82)}
    ),
    "magnet": (
        magnet, "neutral", {"north_pole": (30, 22), "south_pole": (80, 22), "body": (50, 80)}
    ),
    "neuron": (
        neuron, "main",
        {"dendrite": (28, 24), "cell_body": (36, 58), "nucleus": (28, 50), "axon": (58, 50),
         "terminal": (93, 66)},
    ),
    "person": (person, "main", {"head": (60, 24), "body": (70, 76)}),
    "server": (server, "neutral", {"case": (86, 26), "drive": (70, 50), "light": (26, 77)}),
    "sun": (sun, "energy", {"disc": (58, 50), "ray": (81, 19)}),
    "water_drop": (water_drop, "input", {"surface": (74, 46), "highlight": (38, 78)}),
}  # fmt: skip


def draw(name, x, y, size, role=None):
    """Return the drawing with its top left corner at x, y."""
    drawing, default_role, _ = ILLUSTRATIONS[name]
    colour, scale = PALETTE[role or default_role], size / 100
    stroke = "#3B6D11" if name == "leaf" else colour.stroke
    return (
        f'<g transform="translate({number(x)} {number(y)}) scale({scale:.3f})" stroke="{stroke}" '
        f'stroke-width="{number(1.5 / scale)}" stroke-linecap="round" stroke-linejoin="round">'
        f"{drawing(colour)}</g>"
    )


def part_point(name, part, x, y, size):
    px, py = ILLUSTRATIONS[name][2][part]
    return x + px * size / 100, y + py * size / 100

"""Names a writer may choose from. The drawings live in illustrations.py and icons.json."""

from typing import Literal

# Each illustration's labelled parts; a label can only point at a part that is drawn.
ILLUSTRATION_PARTS = {
    "atom": ("nucleus", "electron", "orbit"),
    "beaker": ("rim", "liquid", "scale", "base"),
    "book": ("cover", "page", "spine"),
    "cell": ("membrane", "nucleus", "cytoplasm", "mitochondrion", "ribosome"),
    "dna": ("strand", "base_pair"),
    "gear": ("tooth", "body", "hub"),
    "globe": ("pole", "meridian", "equator"),
    "heart": ("aorta", "right_atrium", "left_atrium", "right_ventricle", "left_ventricle"),
    "leaf": ("tip", "blade", "midrib", "vein", "stem"),
    "lightbulb": ("glass", "filament", "base"),
    "magnet": ("north_pole", "south_pole", "body"),
    "neuron": ("dendrite", "cell_body", "nucleus", "axon", "terminal"),
    "person": ("head", "body"),
    "server": ("case", "drive", "light"),
    "sun": ("disc", "ray"),
    "water_drop": ("surface", "highlight"),
}
Illustration = Literal[
    "atom", "beaker", "book", "cell", "dna", "gear", "globe", "heart", "leaf", "lightbulb",
    "magnet", "neuron", "person", "server", "sun", "water_drop",
]  # fmt: skip

Icon = Literal[
    "atom", "battery", "bolt", "book", "brain", "bug", "building", "bulb", "calculator",
    "calendar", "chart_bar", "chart_line", "clock", "cloud", "code", "coin", "compass", "cpu",
    "database", "dna", "droplet", "flame", "flask", "gavel", "globe", "heart", "history", "key",
    "language", "leaf", "link", "list", "lock", "magnet", "map", "math", "microscope", "music",
    "network", "palette", "puzzle", "recycle", "refresh", "rocket", "scale", "shield", "stack",
    "star", "sun", "target", "temperature", "tool", "tree", "users", "virus", "wave",
]  # fmt: skip

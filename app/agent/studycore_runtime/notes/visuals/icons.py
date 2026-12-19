"""Section icons, from the bundled Tabler subset."""

import json
from functools import lru_cache
from pathlib import Path

from .canvas import PALETTE


@lru_cache(maxsize=1)
def icons():
    return json.loads((Path(__file__).parent / "icons.json").read_text())


def icon_svg(name: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
        f'fill="none" stroke="{PALETTE["main"].stroke}" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round">{icons()[name]}</svg>'
    )

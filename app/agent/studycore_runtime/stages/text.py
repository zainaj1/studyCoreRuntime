"""Small text repairs shared by the stages."""

import re


def shorten(text, limit):
    """Keep the whole sentences that fit. A first sentence that is too long stays, as an error."""
    text = text.strip()
    if len(text) <= limit:
        return text
    ends = [found.start() + 1 for found in re.finditer(r"[.!?](?=\s)", text[: limit + 1])]
    return text[: ends[-1]] if ends else text

"""Small text repairs shared by the stages."""

import re
import unicodedata

STOP = frozenset(
    "the and for with from that this are was its into their there they than then when which while "
    "also can may has have been being not will would about between during because per via both "
    "each any all".split()
)


def shorten(text, limit):
    """Keep the whole sentences that fit. A first sentence that is too long stays, as an error."""
    text = text.strip()
    if len(text) <= limit:
        return text
    ends = [found.start() + 1 for found in re.finditer(r"[.!?](?=\s)", text[: limit + 1])]
    return text[: ends[-1]] if ends else text


def content_words(text):
    """The words that carry meaning, cut short so that plurals and verb forms still match."""
    plain = unicodedata.normalize("NFKC", text).replace("**", "").lower()
    found = re.findall(r"[^\W_]+", plain)
    return {word[:5] for word in found if (len(word) > 2 or word.isdigit()) and word not in STOP}

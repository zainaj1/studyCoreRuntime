"""Job-bounded Gateway research. Optional search failures never fabricate evidence."""

import logging
from copy import deepcopy
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


class WebResearch:
    def __init__(self, limit=4, search_fn=None):
        self.limit = limit
        self.search_fn = search_fn
        self.attempts = 0
        self.results = {}

    def search(self, query: str) -> dict:
        query = query.strip()
        if not 1 <= len(query) <= 200:
            raise ValueError("Search queries must contain 1 to 200 characters")
        if query in self.results:
            return deepcopy(self.results[query])
        if self.attempts >= self.limit:
            return {
                "query": query,
                "results": [],
                "budget_exhausted": True,
                "note": "Research budget exhausted. Retain unresolved gaps; do not invent evidence.",
            }
        self.attempts += 1
        try:
            if self.search_fn is None:
                raise RuntimeError("Gateway search is not configured")
            items = self.search_fn(query=query, max_results=5)
            if not isinstance(items, list):
                raise ValueError("Invalid search results")
        except (
            Exception
        ) as exc:  # Optional enrichment must not prevent a source-grounded guide.
            logger.warning(
                "research_unavailable error_type=%s attempts=%s",
                type(exc).__name__,
                self.attempts,
            )
            result = {
                "query": query,
                "results": [],
                "unavailable": True,
                "note": "Web research unavailable. Retain unresolved gaps; do not invent evidence.",
            }
            self.results[query] = result
            return deepcopy(result)
        results = []
        for item in items[:5]:
            if not isinstance(item, dict):
                continue
            url, title, text = (item.get(key, "") for key in ("url", "title", "text"))
            if not all(isinstance(value, str) for value in (url, title, text)):
                continue
            if len(url) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in url):
                continue
            try:
                parsed = urlsplit(url)
                if (
                    parsed.scheme not in {"https", "http"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or "\\" in url
                ):
                    continue
                parsed.port  # Reject malformed authorities without breaking the job.
            except ValueError:
                continue
            results.append(
                {
                    "url": url,
                    "title": self._text(title, 300),
                    "text": self._text(text, 1500),
                }
            )
        result = {"query": query, "results": results}
        self.results[query] = result
        return deepcopy(result)

    @staticmethod
    def _text(value, limit):
        clean = "".join(
            c for c in value if c in "\n\t" or (ord(c) >= 32 and ord(c) != 127)
        )
        return clean.encode("utf-8")[:limit].decode("utf-8", errors="ignore")

    def evidence(self):
        return deepcopy(list(self.results.values()))

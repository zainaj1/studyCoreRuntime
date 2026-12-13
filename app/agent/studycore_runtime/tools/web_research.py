"""Job-bounded access to AWS managed Web Search, with evidence retained for review."""

import os
from urllib.parse import urlsplit

import boto3
from botocore.config import Config


class WebResearch:
    def __init__(self, limit=4):
        self.limit = limit
        self.attempts = 0
        self.results = {}
        self.client = None

    def search(self, query: str) -> dict:
        query = query.strip()
        if not 1 <= len(query) <= 200:
            raise ValueError("Search queries must contain 1 to 200 characters")
        if query in self.results:
            return self.results[query]
        if self.attempts >= self.limit:
            raise RuntimeError("Web research budget exhausted; retain unresolved gaps")
        self.attempts += 1
        if self.client is None:
            self.client = boto3.client(
                "bedrock-agentcore",
                region_name=os.getenv("AWS_REGION", "us-east-2"),
                config=Config(
                    connect_timeout=5,
                    read_timeout=30,
                    retries={"total_max_attempts": 2, "mode": "standard"},
                ),
            )
        response = self.client.invoke_web_search(
            webSearchId="web-search.v1",
            searchQuery=query,
            maxResults=5,
        )
        results = []
        for item in response.get("results", [])[:5]:
            url = item.get("url", "")
            parsed = urlsplit(url)
            if (
                parsed.scheme not in {"https", "http"}
                or not parsed.hostname
                or parsed.username
            ):
                continue
            results.append(
                {
                    "url": url[:2048],
                    "title": item.get("title", "")[:300],
                    "text": item.get("text", "")
                    .encode("utf-8")[:1500]
                    .decode("utf-8", errors="ignore"),
                }
            )
        result = {"query": query, "results": results}
        self.results[query] = result
        return result

    def evidence(self):
        return list(self.results.values())

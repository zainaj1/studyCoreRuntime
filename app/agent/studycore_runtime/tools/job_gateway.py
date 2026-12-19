"""Trusted Gateway adapter. Models never receive raw Gateway tools or identity arguments."""

import json
import os
from uuid import uuid4

from studycore_runtime.tools.gateway_client import list_gateway_tools

OPERATIONS = {
    "list_inputs",
    "read_notes",
    "read_slide",
    "read_artifact",
    "save_artifact",
    "clean_figures",
    "generate_pdf",
}


class JobGateway:
    def __init__(self, client, job):
        self.client, self.job = client, job
        self.sources = []
        prefix = os.getenv("TOOL_TARGET_PREFIX", "studycore-dev")
        self.names = {
            name: f"{prefix}-{name.replace('_', '-')}___{name}" for name in OPERATIONS
        }
        discovered = list_gateway_tools(client)
        available = {item.tool_name: item for item in discovered}
        missing = set(self.names.values()) - available.keys()
        if missing:
            raise ValueError(
                "Gateway is missing required tools: " + ", ".join(sorted(missing))
            )
        self.web_search_name = os.getenv(
            "WEB_SEARCH_TOOL_NAME", "web-search___WebSearch"
        )
        search = available.get(self.web_search_name)
        self.web_search_available = search is not None
        if search is not None:
            schema = search.tool_spec["inputSchema"]["json"]
            properties = schema.get("properties", {})
            if (
                properties.get("query", {}).get("type") != "string"
                or properties.get("maxResults", {}).get("type") != "integer"
                or set(schema.get("required", [])) - {"query", "maxResults"}
            ):
                raise ValueError("Gateway Web Search schema is incompatible")

    def search_web(self, query: str, max_results: int = 5) -> list[dict]:
        """Use the discovered connector, without job identities or raw tools exposed to models."""
        if not self.web_search_available:
            raise RuntimeError("Gateway Web Search tool is unavailable")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
            raise ValueError("Invalid search query")
        if (
            isinstance(max_results, bool)
            or not isinstance(max_results, int)
            or not 1 <= max_results <= 5
        ):
            raise ValueError("Search result count must be between 1 and 5")
        data = self._invoke(
            self.web_search_name, {"query": query.strip(), "maxResults": max_results}
        )
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise RuntimeError("Invalid Gateway Web Search response")
        return data["results"][:max_results]

    def _invoke(self, name, arguments):
        result = self.client.call_tool_sync(str(uuid4()), name, arguments)
        if result.get("status") != "success" or result.get("isError"):
            raise RuntimeError("Gateway tool failed: " + name)
        data = result.get("structuredContent")
        if data is None:
            content = result.get("content", [])
            text = [item["text"] for item in content if "text" in item]
            if len(text) != 1:
                raise RuntimeError("Invalid Gateway response")
            try:
                data = json.loads(text[0])
            except (TypeError, ValueError):
                raise RuntimeError("Invalid Gateway JSON response") from None
        if not isinstance(data, dict) or "error" in data:
            raise RuntimeError("Gateway returned a tool error: " + name)
        return data

    def call(self, operation, **arguments):
        if operation not in self.names or {"user_id", "job_id"} & arguments.keys():
            raise ValueError("Tool operation or identity override rejected")
        data = self._invoke(
            self.names[operation],
            {
                **arguments,
                "user_id": self.job.user_id,
                "job_id": self.job.job_id,
            },
        )
        if data.get("job_id") != self.job.job_id:
            raise RuntimeError("Tool returned a different job")
        key = data.get("artifact_key")
        if key is not None and (
            not isinstance(key, str)
            or not key.startswith(self.job.prefix)
            or any(part in {".", ".."} for part in key.split("/"))
            or "\\" in key
        ):
            raise RuntimeError("Tool returned an invalid artifact key")
        return data

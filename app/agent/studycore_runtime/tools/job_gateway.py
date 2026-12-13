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
        list_gateway_tools(client, allowed_names=frozenset(self.names.values()))

    def call(self, operation, **arguments):
        if operation not in self.names or {"user_id", "job_id"} & arguments.keys():
            raise ValueError("Tool operation or identity override rejected")
        result = self.client.call_tool_sync(
            str(uuid4()),
            self.names[operation],
            {
                **arguments,
                "user_id": self.job.user_id,
                "job_id": self.job.job_id,
            },
        )
        if result.get("status") != "success" or result.get("isError"):
            raise RuntimeError("Gateway tool failed")
        data = result.get("structuredContent")
        if data is None:
            text = [
                item["text"] for item in result.get("content", []) if "text" in item
            ]
            if len(text) != 1:
                raise RuntimeError("Invalid Gateway response")
            data = json.loads(text[0])
        if (
            not isinstance(data, dict)
            or "error" in data
            or data.get("job_id") != self.job.job_id
        ):
            raise RuntimeError("Tool failed or returned a different job")
        key = data.get("artifact_key")
        if key is not None and (
            not isinstance(key, str)
            or not key.startswith(self.job.prefix)
            or any(part in {".", ".."} for part in key.split("/"))
            or "\\" in key
        ):
            raise RuntimeError("Tool returned an invalid artifact key")
        return data

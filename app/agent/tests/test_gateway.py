import os
import unittest
from unittest.mock import MagicMock, call, patch

from strands.types.collections import PaginatedList

from studycore_runtime.config import gateway_settings
from studycore_runtime.tools.gateway_client import (
    create_gateway_client,
    list_gateway_tools,
)


class GatewayTests(unittest.TestCase):
    def test_missing_url_has_actionable_error(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "GATEWAY_URL"),
        ):
            gateway_settings()

    def test_iam_transport_uses_current_configuration(self):
        with (
            patch.dict(
                os.environ,
                {
                    "GATEWAY_URL": "https://example.com/mcp",
                    "GATEWAY_REGION": "us-east-2",
                },
            ),
            patch("studycore_runtime.tools.gateway_client.MCPClient") as client,
            patch(
                "studycore_runtime.tools.gateway_client.aws_iam_streamablehttp_client"
            ) as transport,
        ):
            create_gateway_client()
            client.call_args.args[0]()
        transport.assert_called_once_with(
            endpoint="https://example.com/mcp",
            aws_region="us-east-2",
            aws_service="bedrock-agentcore",
        )

    def test_discovery_preserves_tools_across_empty_pages(self):
        client = MagicMock()
        first, last = object(), object()
        client.list_tools_sync.side_effect = [
            PaginatedList([first], token="next"),
            PaginatedList([], token="last"),
            PaginatedList([last], token=None),
        ]
        self.assertEqual(list_gateway_tools(client), [first, last])
        self.assertEqual(
            client.list_tools_sync.call_args_list,
            [
                call(pagination_token=None),
                call(pagination_token="next"),
                call(pagination_token="last"),
            ],
        )

    def test_repeated_cursor_fails_instead_of_looping(self):
        client = MagicMock()
        client.list_tools_sync.return_value = PaginatedList([], token="same")
        with self.assertRaisesRegex(RuntimeError, "pagination token"):
            list_gateway_tools(client)
        self.assertEqual(client.list_tools_sync.call_count, 2)


class SearchGatewayTests(unittest.TestCase):
    def gateway(self, include_search=True):
        from types import SimpleNamespace

        from studycore_runtime.services.job_status import JobContext
        from studycore_runtime.tools.job_gateway import OPERATIONS, JobGateway

        names = [
            SimpleNamespace(
                tool_name=f"studycore-dev-{name.replace('_', '-')}___{name}"
            )
            for name in OPERATIONS
        ]
        if include_search:
            names.append(
                SimpleNamespace(
                    tool_name="target-web-search-keu7ew___WebSearch",
                    tool_spec={
                        "inputSchema": {
                            "json": {
                                "properties": {
                                    "query": {"type": "string"},
                                    "maxResults": {"type": "integer"},
                                },
                                "required": ["query"],
                            }
                        }
                    },
                )
            )
        client = MagicMock()
        client.list_tools_sync.return_value = PaginatedList(names, token=None)
        return JobGateway(
            client,
            JobContext(
                "00000000-0000-0000-0000-000000000001",
                "00000000-0000-0000-0000-000000000002",
            ),
        ), client

    def test_search_uses_exact_name_without_identity(self):
        import json

        for field in ("structuredContent", "content"):
            gateway, client = self.gateway()
            body = {
                "results": [
                    {"url": "https://example.edu", "title": "Title", "text": "Text"}
                ]
            }
            client.call_tool_sync.return_value = {
                "status": "success",
                field: body
                if field == "structuredContent"
                else [{"text": json.dumps(body)}],
            }
            self.assertEqual(gateway.search_web("topic"), body["results"])
            args = client.call_tool_sync.call_args.args
            self.assertEqual(args[1], "target-web-search-keu7ew___WebSearch")
            self.assertEqual(args[2], {"query": "topic", "maxResults": 5})

    def test_search_rejects_tool_error_and_malformed_result(self):
        gateway, client = self.gateway()
        for response in (
            {"status": "error", "content": [{"text": "private"}]},
            {"status": "success", "isError": True},
            {"status": "success", "structuredContent": {"error": "private"}},
            {"status": "success", "structuredContent": {"results": "invalid"}},
            {"status": "success", "content": [{"text": "not JSON"}]},
        ):
            client.call_tool_sync.return_value = response
            with self.assertRaises(RuntimeError) as error:
                gateway.search_web("topic")
            self.assertNotIn("private", str(error.exception))
        with self.assertRaises(ValueError):
            gateway.search_web("topic", 26)

    def test_missing_optional_connector_does_not_break_document_tools(self):
        gateway, client = self.gateway(False)
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            gateway.search_web("topic")
        client.call_tool_sync.assert_not_called()

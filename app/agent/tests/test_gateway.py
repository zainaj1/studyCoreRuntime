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

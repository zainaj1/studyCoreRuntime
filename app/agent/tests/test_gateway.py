import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from strands.types.collections import PaginatedList

from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.orchestrator import create_orchestrator
from studycore_runtime.agents.review_agent import review_materials
from studycore_runtime.config import gateway_settings
from studycore_runtime.tools.gateway_client import (
    create_gateway_client,
    list_gateway_tools,
)


class GatewayTests(unittest.TestCase):
    def test_missing_url_has_actionable_error(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'GATEWAY_URL'):
                gateway_settings()

    def test_iam_transport_uses_current_configuration(self):
        with patch.dict(os.environ, {
            'GATEWAY_URL': 'https://example.com/mcp',
            'GATEWAY_REGION': 'us-east-2',
        }), patch('studycore_runtime.tools.gateway_client.MCPClient') as client, patch(
            'studycore_runtime.tools.gateway_client.aws_iam_streamablehttp_client'
        ) as transport:
            create_gateway_client()
            client.call_args.args[0]()
        transport.assert_called_once_with(
            endpoint='https://example.com/mcp', aws_region='us-east-2',
            aws_service='bedrock-agentcore',
        )

    def test_discovery_preserves_tools_across_empty_pages(self):
        client = MagicMock()
        first, last = object(), object()
        client.list_tools_sync.side_effect = [
            PaginatedList([first], token='next'),
            PaginatedList([], token='last'),
            PaginatedList([last], token=None),
        ]
        self.assertEqual(list_gateway_tools(client), [first, last])
        self.assertEqual(client.list_tools_sync.call_args_list, [
            call(pagination_token=None), call(pagination_token='next'),
            call(pagination_token='last'),
        ])

    def test_repeated_cursor_fails_instead_of_looping(self):
        client = MagicMock()
        client.list_tools_sync.return_value = PaginatedList([], token='same')
        with self.assertRaisesRegex(RuntimeError, 'pagination token'):
            list_gateway_tools(client)
        self.assertEqual(client.list_tools_sync.call_count, 2)

    def test_composition_keeps_session_open_and_closes_on_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                context = MagicMock()
                client = context.__enter__.return_value
                tools = [
                    SimpleNamespace(tool_name='studycore-dev-read-artifact___read_artifact'),
                    SimpleNamespace(tool_name='studycore-dev-save-artifact___save_artifact'),
                ]
                client.list_tools_sync.return_value = PaginatedList(tools, token=None)

                def invoke(content):
                    context.__exit__.assert_not_called()
                    self.assertEqual(content, 'lecture notes')
                    if fail:
                        raise RuntimeError('model failed')
                    return 'study guide'

                agent = MagicMock(side_effect=invoke)
                with patch('studycore_runtime.agents.composition_agent.create_gateway_client', return_value=context), patch(
                    'studycore_runtime.agents.composition_agent.Agent', return_value=agent
                ) as constructor:
                    if fail:
                        with self.assertRaisesRegex(RuntimeError, 'model failed'):
                            compose_notes('lecture notes')
                    else:
                        self.assertEqual(compose_notes('lecture notes'), 'study guide')
                self.assertEqual(constructor.call_args.kwargs['tools'], tools)
                context.__exit__.assert_called_once()

    def test_orchestrator_registers_specialists(self):
        with patch('studycore_runtime.agents.orchestrator.Agent') as constructor:
            create_orchestrator()
        self.assertEqual(constructor.call_args.kwargs['tools'], [compose_notes, review_materials, assemble_document])
        self.assertNotIn('process_notes', constructor.call_args.kwargs['system_prompt'])

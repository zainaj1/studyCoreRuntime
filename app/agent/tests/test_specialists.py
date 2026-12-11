import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from strands.types.collections import PaginatedList

from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.document_agent import DOCUMENT_TOOLS, assemble_document
from studycore_runtime.agents.review_agent import REVIEW_TOOLS, review_materials
from studycore_runtime.runtime import invoke


class SpecialistTests(unittest.TestCase):
    def cases(self):
        return [
            ('composition_agent', compose_notes, ('consolidated content for job-1',), frozenset({
                'studycore-dev-read-artifact___read_artifact',
                'studycore-dev-save-artifact___save_artifact',
            })),
            ('review_agent', review_materials, ('job-1', 'consolidated content'), REVIEW_TOOLS),
            ('document_agent', assemble_document, ('job-1',), DOCUMENT_TOOLS),
        ]

    def test_only_exact_allowed_tools_are_registered_across_pages(self):
        names = REVIEW_TOOLS | DOCUMENT_TOOLS | {
            'studycore-dev-save-artifact___save_artifact',
            'other-target___read_artifact', 'read_notes',
        }
        discovered = [SimpleNamespace(tool_name=name) for name in sorted(names)]
        for module, function, args, allowed in self.cases():
            for fail in (False, True):
                with self.subTest(module=module, fail=fail):
                    context = MagicMock()
                    client = context.__enter__.return_value
                    client.list_tools_sync.side_effect = [
                        PaginatedList(discovered[:3], token='next'),
                        PaginatedList(discovered[3:], token=None),
                    ]

                    def run(prompt):
                        context.__exit__.assert_not_called()
                        if module == 'composition_agent':
                            self.assertEqual(prompt, args[0])
                        else:
                            self.assertEqual(json.loads(prompt)['job_id'], 'job-1')
                        if fail:
                            raise RuntimeError('model failed')
                        return 'result'

                    path = f'studycore_runtime.agents.{module}'
                    with patch(path + '.create_gateway_client', return_value=context), patch(
                        path + '.Agent', return_value=MagicMock(side_effect=run)
                    ) as agent:
                        if fail:
                            with self.assertRaisesRegex(RuntimeError, 'model failed'):
                                function(*args)
                        else:
                            self.assertEqual(function(*args), 'result')
                    self.assertEqual(
                        {tool.tool_name for tool in agent.call_args.kwargs['tools']}, allowed,
                    )
                    context.__exit__.assert_called_once()

    def test_each_missing_required_tool_prevents_agent_creation(self):
        for module, function, args, allowed in self.cases():
            for missing in allowed:
                with self.subTest(module=module, missing=missing):
                    context = MagicMock()
                    context.__enter__.return_value.list_tools_sync.return_value = PaginatedList(
                        [SimpleNamespace(tool_name=name) for name in allowed - {missing}],
                        token=None,
                    )
                    path = f'studycore_runtime.agents.{module}'
                    with patch(path + '.create_gateway_client', return_value=context), patch(
                        path + '.Agent'
                    ) as agent:
                        with self.assertRaisesRegex(ValueError, missing):
                            function(*args)
                        agent.assert_not_called()
                    context.__exit__.assert_called_once()

    def test_job_id_reaches_orchestrator(self):
        with patch('studycore_runtime.runtime.create_orchestrator') as create:
            invoke({'prompt': 'Build guide', 'job_id': 'job-1'})
        self.assertIn('Document workflow job_id: job-1', create.return_value.call_args.args[0])

    def test_invalid_job_ids_fail_before_agents(self):
        with patch('studycore_runtime.runtime.create_orchestrator') as create:
            for job_id in ('', ' ', 1, [], {}):
                with self.subTest(job_id=job_id), self.assertRaisesRegex(ValueError, 'job_id'):
                    invoke({'job_id': job_id})
            create.assert_not_called()

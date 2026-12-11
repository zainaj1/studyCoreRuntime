import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import NoRegionError

from studycore_runtime.memory.session import get_memory_session_manager
from studycore_runtime.model.load import load_model


class RegionTests(unittest.TestCase):
    @patch('studycore_runtime.model.load.BedrockModel')
    @patch('studycore_runtime.model.load.boto3.Session')
    def test_model_uses_session_and_configured_model(self, session, model):
        session.return_value.region_name = 'us-east-2'
        with patch.dict('os.environ', {'BEDROCK_MODEL_ID': 'approved-profile'}):
            load_model()
        model.assert_called_once_with(
            model_id='approved-profile', boto_session=session.return_value,
        )

    @patch('studycore_runtime.model.load.BedrockModel')
    @patch('studycore_runtime.model.load.boto3.Session')
    def test_model_does_not_fall_back_to_another_region(self, session, model):
        session.return_value.region_name = None
        with self.assertRaises(NoRegionError):
            load_model()
        model.assert_not_called()

    @patch('studycore_runtime.memory.session.AgentCoreMemorySessionManager')
    @patch('studycore_runtime.memory.session.boto3.Session')
    @patch('studycore_runtime.memory.session.MEMORY_ID', 'test-memory')
    def test_memory_uses_sdk_region(self, session, manager):
        session.return_value.region_name = 'us-east-2'
        get_memory_session_manager('test-session', 'test-actor')
        self.assertEqual(manager.call_args.args[1], 'us-east-2')

    @patch('studycore_runtime.memory.session.MEMORY_ID', 'test-memory')
    @patch('studycore_runtime.memory.session.boto3.Session', return_value=Mock(region_name=None))
    def test_memory_requires_region(self, session):
        with self.assertRaises(NoRegionError):
            get_memory_session_manager('test-session', 'test-actor')

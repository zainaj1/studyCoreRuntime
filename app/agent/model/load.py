import os

import boto3
from botocore.exceptions import NoRegionError
from strands.models.bedrock import BedrockModel


def load_model() -> BedrockModel:
    """Use the AWS profile/environment region without Strands' fallback region."""
    session = boto3.Session()
    if not session.region_name:
        raise NoRegionError()
    return BedrockModel(
        model_id=os.environ.get("BEDROCK_MODEL_ID", "global.amazon.ergo-1-0"),
        boto_session=session,
    )

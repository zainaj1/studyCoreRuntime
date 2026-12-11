from strands import Agent, tool

from studycore_runtime.tools.gateway_client import (
    create_gateway_client,
    list_gateway_tools,
)


@tool
def compose_notes(content: str) -> str:
    """Transform extracted educational content into a study guide."""

    with create_gateway_client() as gateway_client:
        tools = list_gateway_tools(gateway_client)

        agent = Agent(
            tools=tools,
            system_prompt="""
            You are an educational content specialist.

            Transform the supplied material into clear study notes.

            Include:
            - An organized outline
            - Definitions
            - Explanations
            - Examples
            - Key takeaways
            - Practice questions

            Distinguish source material from supplementary information.
            Do not invent citations.
            When given a job_id for a document workflow, use save_artifact to save
            the consolidated study_guide before returning it for review. Apply
            review corrections and save the revised artifact when requested.
            Never invent job identifiers or claim a failed save succeeded.
            """
        )

        return str(agent(content))

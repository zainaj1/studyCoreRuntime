from strands import Agent

from agents.intakes_agent import process_notes
from agents.composition_agent import compose_notes


def create_orchestrator():
    return Agent(
        system_prompt="""
        You are the orchestrator of a study guide generation system.

        Your responsibility is to coordinate specialist agents.

        First, call process_notes to analyze the source material.

        Then, call compose_notes using the extracted content.

        Return the completed study guide.

        Do not perform specialist work yourself when an appropriate
        tool is available.
        """,
        tools=[
            process_notes,
            compose_notes
        ]
    )
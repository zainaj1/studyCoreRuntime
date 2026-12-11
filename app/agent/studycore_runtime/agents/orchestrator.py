from strands import Agent

from studycore_runtime.agents.composition_agent import compose_notes


def create_orchestrator():
    return Agent(
        system_prompt="""
        You are the orchestrator of a study guide generation system.

        Your responsibility is to coordinate specialist agents.

        Visual files have already been analyzed by analyze_slide.
        Call compose_notes with the supplied notes and extracted visual content.
        Preserve source IDs and flagged knowledge gaps.

        Return the completed study guide.

        Do not perform specialist work yourself when an appropriate
        tool is available.
        """,
        tools=[
            compose_notes
        ]
    )

from strands import Agent, tool


@tool
def compose_notes(content: str) -> str:
    """Transform extracted educational content into a study guide."""

    agent = Agent(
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
        """
    )

    return str(agent(content))
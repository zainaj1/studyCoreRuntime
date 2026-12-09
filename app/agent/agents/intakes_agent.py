from strands import Agent, tool
from services.visual_files import load_visuals


@tool
def process_notes(notes: str) -> str:
    """Extract concepts and knowledge gaps from raw lecture notes."""

    agent = Agent(
        system_prompt="""
        You are an educational material analysis specialist.

        Analyze the provided lecture notes and identify:
        1. Main concepts
        2. Important definitions
        3. Relationships between concepts
        4. Missing explanations
        5. Concepts that would benefit from diagrams

        Preserve the meaning of the source material.
        Do not invent missing information.
        Explicitly identify uncertainty.
        """
    )

    return str(agent(notes))


def analyze_slide(image_path: str) -> str:
    visuals = load_visuals(image_path)
    agent = Agent(
        system_prompt="""
        Analyze educational lecture slides.

        Extract visible text, diagrams, labels, relationships,
        formulas and important concepts.

        Flag anything that is unreadable.
        Do not guess missing labels.
        """
    )

    results = []
    for label, block in visuals:
        # Each page/frame is independent; avoid resending earlier image history.
        agent.messages.clear()
        result = agent([
            {"text": f"Analyze this lecture material ({label})."},
            block,
        ])
        results.append(f"{label}:\n{result}")
    return "\n\n".join(results)

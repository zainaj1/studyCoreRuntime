from strands import Agent, tool

from models.structured_output import ExtractedContent
from services.visual_files import load_visuals


@tool
def process_notes(notes: str) -> ExtractedContent:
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

        Return concepts, knowledge_gaps, and suggested_visuals.
        Give each concept a name, explanation, source_ids, and requires_research.
        Preserve source IDs supplied in the notes; otherwise use "notes".
        Set requires_research when the source does not adequately explain a concept.
        """
    )

    result = agent(notes, structured_output_model=ExtractedContent)
    extracted_content = result.structured_output
    if not isinstance(extracted_content, ExtractedContent):
        raise ValueError("Notes analysis did not return ExtractedContent")
    return extracted_content


def analyze_slide(image_path: str) -> ExtractedContent:
    """Extract and combine structured content from every image, frame, or page."""
    visuals = load_visuals(image_path)
    agent = Agent(
        system_prompt="""
        Analyze educational lecture slides.

        Extract visible text, diagrams, labels, relationships,
        formulas and important concepts.

        Flag anything that is unreadable.
        Do not guess missing labels.

        Return concepts, knowledge_gaps, and suggested_visuals.
        Give each concept a name, explanation, source_ids, and requires_research.
        Use the supplied source ID for each concept.
        Record unreadable or missing explanations in knowledge_gaps and set
        requires_research for concepts needing additional information.
        """
    )

    combined_content = ExtractedContent(concepts=[], knowledge_gaps=[], suggested_visuals=[])
    for label, block in visuals:
        source_id = f"{image_path}#{label}"
        # Each page/frame is independent; avoid resending earlier image history.
        agent.messages.clear()
        content = [
            {"text": f"Analyze this lecture material ({label}). Source ID: {source_id}"},
            block,
        ]
        result = agent(content, structured_output_model=ExtractedContent)
        extracted_content = result.structured_output
        if not isinstance(extracted_content, ExtractedContent):
            raise ValueError(f"Analysis of {label} did not return ExtractedContent")

        # This invocation sees only this page/frame, so its provenance is known.
        for concept in extracted_content.concepts:
            combined_content.concepts.append(concept.model_copy(update={"source_ids": [source_id]}))
        combined_content.knowledge_gaps.extend(extracted_content.knowledge_gaps)
        combined_content.suggested_visuals.extend(extracted_content.suggested_visuals)
    return combined_content

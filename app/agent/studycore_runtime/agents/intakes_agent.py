from studycore_runtime.agents.common import create_agent
from studycore_runtime.models.structured_output import ExtractedContent
from studycore_runtime.services.visual_files import load_visuals


def analyze_slide(image_path: str) -> ExtractedContent:
    """Extract and combine structured content from every image, frame, or page."""
    visuals = load_visuals(image_path)
    agent = create_agent(
        role="intake",
        tools=[],
        max_model_calls=100,
        system_prompt="""
        Analyze educational lecture slides.

        Extract visible text, diagrams, labels, relationships,
        formulas and important concepts.

        Describe diagrams precisely in suggested_visuals: nodes, labels, arrows,
        relationships, axes, units and any readable numeric values. Recommend
        clean redraws or new explanatory diagrams; never recommend pasting slides.
        Flag anything that is unreadable.
        Do not guess missing labels.

        Return concepts, knowledge_gaps, and suggested_visuals.
        Give each concept a name, explanation, source_ids, and requires_research.
        Use the supplied source ID for each concept.
        Record unreadable or missing explanations in knowledge_gaps and set
        requires_research for concepts needing additional information.
        """,
    )

    combined_content = ExtractedContent(
        concepts=[], knowledge_gaps=[], suggested_visuals=[]
    )
    for label, block in visuals:
        source_id = f"{image_path}#{label}"
        # Each page/frame is independent; avoid resending earlier image history.
        agent.messages.clear()
        content = [
            {
                "text": f"Analyze this lecture material ({label}). Source ID: {source_id}"
            },
            block,
        ]
        result = agent(content, structured_output_model=ExtractedContent)
        extracted_content = result.structured_output
        if not isinstance(extracted_content, ExtractedContent):
            raise ValueError(f"Analysis of {label} did not return ExtractedContent")  # noqa: TRY004 - invalid upstream result

        # This invocation sees only this page/frame, so its provenance is known.
        for concept in extracted_content.concepts:
            combined_content.concepts.append(
                concept.model_copy(update={"source_ids": [source_id]})
            )
        combined_content.knowledge_gaps.extend(extracted_content.knowledge_gaps)
        combined_content.suggested_visuals.extend(extracted_content.suggested_visuals)
    return combined_content

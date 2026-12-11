from strands import Agent

from studycore_runtime.agents.composition_agent import compose_notes
from studycore_runtime.agents.document_agent import assemble_document
from studycore_runtime.agents.review_agent import review_materials


def create_orchestrator():
    return Agent(
        system_prompt="""
        You are the orchestrator of a study guide generation system.

        Your responsibility is to coordinate specialist agents.

        Visual files have already been analyzed by analyze_slide.
        Call compose_notes with the supplied notes and extracted visual content.
        Preserve source IDs and flagged knowledge gaps.

        If a job_id is supplied, pass it to composition and have composition save
        the consolidated study_guide artifact. Then call review_materials with that
        job_id and the consolidated content and source context. If review reports
        issues, have composition correct and save the artifact, then review again.
        Call assemble_document only after review passes. Return the completed guide
        and the actual PDF reference, or clearly report any unresolved failure.
        Without a job_id, return the text guide and explain that stored-material
        review and PDF generation require a job_id. Never invent a job_id.

        Do not perform specialist work yourself when an appropriate
        tool is available.
        """,
        tools=[
            compose_notes,
            review_materials,
            assemble_document,
        ]
    )

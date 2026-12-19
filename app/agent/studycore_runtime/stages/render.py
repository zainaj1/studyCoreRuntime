"""Save the verified guide and have it rendered. Completion comes from the tool's receipt."""

from studycore_runtime.models.stages import PdfArtifact


def save(gateway, artifact_type, content):
    receipt = gateway.call("save_artifact", artifact_type=artifact_type, content=content)
    if receipt.get("status") != "saved":
        raise RuntimeError(f"The {artifact_type} artifact was not saved")


def render_guide(gateway, guide) -> PdfArtifact:
    save(gateway, "study_guide", guide)
    result = PdfArtifact.model_validate(gateway.call("generate_pdf", sources=gateway.sources))
    if (
        result.job_id != gateway.job.job_id
        or result.artifact_key != gateway.job.prefix + "outputs/study-guide.pdf"
    ):
        raise RuntimeError("PDF generation did not return a valid result")
    return result

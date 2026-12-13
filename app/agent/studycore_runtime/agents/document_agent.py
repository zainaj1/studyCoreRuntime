"""Render an approved stored guide; completion comes from the tool, not model prose."""


def assemble_document(gateway):
    result = gateway.call("generate_pdf", sources=gateway.sources)
    if (
        result.get("status") != "generated"
        or result.get("artifact_key") != gateway.job.prefix + "outputs/study-guide.pdf"
        or result.get("content_type") != "application/pdf"
        or not isinstance(result.get("size_bytes"), int)
        or result["size_bytes"] <= 0
    ):
        raise RuntimeError("PDF generation did not return a valid result")
    return result

"""Discover once, then read exactly those input versions through bound tools."""

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from studycore_runtime.agents.intakes_agent import analyze_slide

TYPES = {
    "txt": "text/plain",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "pdf": "application/pdf",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_source(ticket, job, source):
    """Keep capabilities private to this helper; never expose them to an agent."""
    key = job.prefix + "inputs/" + source["file_name"]
    url = urlsplit(ticket["download_url"])
    query = parse_qs(url.query)
    bucket = os.environ["DOCUMENTS_BUCKET"]
    region = os.getenv("AWS_REGION", "us-east-2")
    headers = {"If-Match": source["etag"]}
    if (
        ticket.get("artifact_key") != key
        or ticket.get("content_type") != source["content_type"]
        or ticket.get("size_bytes") != source["size_bytes"]
        or ticket.get("required_headers") != headers
        or url.scheme != "https"
        or url.hostname
        not in {f"{bucket}.s3.amazonaws.com", f"{bucket}.s3.{region}.amazonaws.com"}
        or url.username
        or url.password
        or url.port not in {None, 443}
        or url.fragment
        or unquote(url.path) != "/" + key
        or any(c in ticket["download_url"] for c in "\\\r\n")
        or query.get("X-Amz-Algorithm") != ["AWS4-HMAC-SHA256"]
        or len(query.get("X-Amz-Expires", [])) != 1
        or not query["X-Amz-Expires"][0].isdigit()
        or not 0 < int(query["X-Amz-Expires"][0]) <= 300
    ):
        raise ValueError("Untrusted source transfer")
    try:
        with build_opener(NoRedirect()).open(
            Request(ticket["download_url"], headers=headers), timeout=60
        ) as response:
            if response.status != 200:
                raise ValueError("Source transfer failed")
            data = response.read(source["size_bytes"] + 1)
        if len(data) != source["size_bytes"]:
            raise ValueError("Source size changed")
        return data
    except Exception:  # noqa: BLE001 - strip signed URL details from transfer errors
        raise RuntimeError("Source transfer failed or input changed") from None


def intake_job(gateway):
    sources = gateway.call("list_inputs")["items"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 30:
        raise ValueError("Expected 1 to 30 sources")
    results, seen = [], set()
    for source in sources:
        source_id = source["source_id"]
        if str(UUID(source_id)) != source_id or source_id in seen:
            raise ValueError("Invalid or duplicate source ID")
        seen.add(source_id)
        extension = source["file_name"].rsplit(".", 1)[-1].lower()
        if (
            not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_. ()-]{0,127}", source["file_name"]
            )
            or extension not in TYPES
            or source["content_type"] != TYPES[extension]
            or not source["etag"]
            or not isinstance(source["size_bytes"], int)
            or not 0 < source["size_bytes"] <= 5_000_000
        ):
            raise ValueError("Invalid source metadata")
        args = {
            "source_id": source_id,
            "file_name": source["file_name"],
            "etag": source["etag"],
            "version_id": source.get("version_id", ""),
        }
        if extension == "txt":
            notes = gateway.call("read_notes", **args)
            if notes.get("artifact_key") != gateway.job.prefix + "inputs/" + source[
                "file_name"
            ] or not isinstance(notes.get("content"), str):
                raise ValueError("Invalid notes result")
            content = {"source_id": source_id, "text": notes["content"]}
        else:
            ticket = gateway.call("read_slide", **args)
            data = download_source(ticket, gateway.job, source)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / source["file_name"]
                path.write_bytes(data)
                extracted = analyze_slide(str(path)).model_dump()
            # Stable provenance, without temporary host paths in saved material.
            for concept in extracted["concepts"]:
                concept["source_ids"] = [
                    source_id + ("#" + item.split("#", 1)[1] if "#" in item else "")
                    for item in concept["source_ids"]
                ]
            content = {"source_id": source_id, "extracted": extracted}
        content.update(
            file_name=source["file_name"], content_type=source["content_type"]
        )
        results.append(content)
    result = {"sources": results}
    if len(json.dumps(result).encode()) > 150_000:
        raise ValueError("Combined extraction exceeds artifact limit; split the job")
    saved = gateway.call("save_artifact", artifact_type="extracted", content=result)
    if saved.get("status") != "saved":
        raise RuntimeError("Extraction was not saved")
    gateway.sources = sources
    return result

"""Discover once, then read exactly those input versions through bound tools."""

import hashlib
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from studycore_runtime.models.extraction import Extraction, SourcePage, assign_keys
from studycore_runtime.services.parallel import run_parallel
from studycore_runtime.services.visual_files import load_visuals
from studycore_runtime.stages.intake import read_pages

logger = logging.getLogger(__name__)

PAGES_PER_CALL = 5
MAX_JOB_PAGES = 100
# Change this when the intake prompt or page format changes, so old results are not reused.
EXTRACTION_VERSION = 1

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


def check_source(source, seen):
    source_id, name = source["source_id"], source["file_name"]
    if str(UUID(source_id)) != source_id or source_id in seen:
        raise ValueError("Invalid or duplicate source ID")
    seen.add(source_id)
    extension = name.rsplit(".", 1)[-1].lower()
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. ()-]{0,127}", name)
        or extension not in TYPES
        or source["content_type"] != TYPES[extension]
        or not source["etag"]
        or not isinstance(source["size_bytes"], int)
        or not 0 < source["size_bytes"] <= 5_000_000
    ):
        raise ValueError("Invalid source metadata")


def read_text_notes(gateway, source, args):
    notes = gateway.call("read_notes", **args)
    key = gateway.job.prefix + "inputs/" + source["file_name"]
    if notes.get("artifact_key") != key or not isinstance(notes.get("content"), str):
        raise ValueError("Invalid notes result")
    return SourcePage(
        source_id=source["source_id"],
        file_name=source["file_name"],
        kind="notes",
        text=notes["content"],
    )


def cached_pages(gateway, digest, source):
    """Reuse an earlier reading of the same bytes. Any problem just means reading again."""
    try:
        content = gateway.call(
            "read_artifact", artifact_type="extraction", content_hash=digest
        )["content"]
        if content.get("version") != EXTRACTION_VERSION:
            return None
        return [
            SourcePage(
                **{**page, "source_id": source["source_id"], "file_name": source["file_name"]}
            )
            for page in content["pages"]
        ]
    except (RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        return None


def load_pages(data, file_name):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / file_name
        path.write_bytes(data)
        return [block for _, block in load_visuals(str(path))]


def read_files(gateway, files):
    """Read all uncached files together so small files do not wait for large ones."""
    batches = [
        (index, start, images[start : start + PAGES_PER_CALL])
        for index, (_, _, images) in enumerate(files)
        for start in range(0, len(images), PAGES_PER_CALL)
    ]
    readings = run_parallel(lambda batch: read_pages(batch[2]), batches)
    results = [[] for _ in files]
    for (index, start, _), batch in zip(batches, readings, strict=True):
        source, _, images = files[index]
        results[index] += [
            SourcePage(
                source_id=source["source_id"],
                file_name=source["file_name"],
                page_count=len(images),
                **{**reading.model_dump(), "page": start + reading.page},
            )
            for reading in batch
        ]
    for (_, digest, _), pages in zip(files, results, strict=True):
        save(
            gateway,
            artifact_type="extraction",
            content_hash=digest,
            content={
                "version": EXTRACTION_VERSION,
                "pages": [page.model_dump(exclude={"key"}) for page in pages],
            },
        )
    return results


def save(gateway, **artifact):
    if gateway.call("save_artifact", **artifact).get("status") != "saved":
        raise RuntimeError("Extraction was not saved")


def intake_job(gateway) -> Extraction:
    sources = gateway.call("list_inputs")["items"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 30:
        raise ValueError("Expected 1 to 30 sources")
    seen = set()
    for source in sources:
        check_source(source, seen)
    pages, unread = {}, []
    for source in sources:
        args = {
            "source_id": source["source_id"],
            "file_name": source["file_name"],
            "etag": source["etag"],
            "version_id": source.get("version_id", ""),
        }
        if source["content_type"] == TYPES["txt"]:
            pages[source["source_id"]] = [read_text_notes(gateway, source, args)]
            continue
        ticket = gateway.call("read_slide", **args)
        data = download_source(ticket, gateway.job, source)
        digest = hashlib.sha256(data).hexdigest()
        found = cached_pages(gateway, digest, source)
        if found:
            pages[source["source_id"]] = found
        else:
            unread.append((source, digest, load_pages(data, source["file_name"])))
    if sum(map(len, pages.values())) + sum(len(images) for *_, images in unread) > MAX_JOB_PAGES:
        raise ValueError(f"A job may contain at most {MAX_JOB_PAGES} pages; split the job")
    for (source, *_), read in zip(unread, read_files(gateway, unread), strict=True):
        pages[source["source_id"]] = read
    ordered = [page for source in sources for page in pages[source["source_id"]]]
    result = Extraction(sources=assign_keys(ordered))
    content = result.model_dump()
    if len(json.dumps(content).encode()) > 150_000:
        raise ValueError("Combined extraction exceeds artifact limit; split the job")
    save(gateway, artifact_type="extracted", content=content)
    gateway.sources = sources
    logger.info(
        "intake_done job_id=%s pages=%s files=%s cached_files=%s",
        gateway.job.job_id, len(ordered), len(sources),
        len(sources) - len(unread) - sum(s["content_type"] == TYPES["txt"] for s in sources),
    )
    return result

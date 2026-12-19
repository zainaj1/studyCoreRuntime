"""Print a per-stage token and latency table for guide generation.

  python scripts/measure_tokens.py --logs runtime.log   # measured: usage lines from a real job
  python scripts/measure_tokens.py --replay             # modelled: real pipeline, scripted replies

Replay makes no network calls. Its prompts, schemas and number of calls come from the
pipeline itself; replies are scripted and tokens are estimated from text length, so use it
to compare versions on the same job. Only --logs gives billed token counts.
Run with the agent's virtual environment, from any directory.
"""

import argparse
import json
import logging
import os
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/agent"))

CHARS_PER_TOKEN = 3.5
FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "latency_ms")


def usage_lines(lines):
    """Find usage records in raw logs, including lines wrapped by a log exporter."""
    decoder = json.JSONDecoder()
    for line in lines:
        start = line.find('{"event": "model_usage"')
        if start < 0 and '\\"model_usage\\"' in line:
            line = line.replace('\\"', '"')
            start = line.find('{"event": "model_usage"')
        if start >= 0:
            yield decoder.raw_decode(line[start:])[0]


def summarize(records):
    stages = {}
    for record in records:
        row = stages.setdefault(record["stage"], {"calls": 0, **dict.fromkeys(FIELDS, 0)})
        row["calls"] += 1
        for field in FIELDS:
            row[field] += record[field]
    total = {key: sum(row[key] for row in stages.values()) for key in ("calls", *FIELDS)}
    return {**stages, "TOTAL": total}


def table(summary):
    lines = [
        "| Stage | Calls | Input | Output | Cache read | Cache write | Total | Model time (s) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for stage, row in summary.items():
        # Bedrock reports cached tokens separately from input_tokens.
        total = sum(row[field] for field in FIELDS[:4])
        cells = [row["calls"], *(row[field] for field in FIELDS[:4]), total]
        lines.append(
            f"| {stage} | " + " | ".join(f"{c:,}" for c in cells)
            + f" | {row['latency_ms'] / 1000:.1f} |"
        )
    return "\n".join(lines)


# --- Offline replay of one fixed job: a notes file and a five-page slide PDF ---

QUESTIONS = ("What is the thylakoid membrane for?", "How does light regulate the Calvin cycle?")
FACTS = (
    "Photosynthesis takes place in the chloroplast of leaf cells. "
    "The light reactions occur in the thylakoid membrane and release oxygen. "
    "Electrons pass down the transport chain and pump protons into the thylakoid. "
    "ATP synthase uses the proton gradient to make ATP. "
    "The Calvin cycle runs in the stroma and fixes carbon dioxide into G3P. "
)


def prose(tokens, start=0):
    size = int(tokens * CHARS_PER_TOKEN)
    start = start * 60 % len(FACTS)
    return (FACTS * (size // len(FACTS) + 2))[start : start + size].strip()


def slide_pdf(pages=5):
    from PIL import Image, ImageDraw

    images = []
    for number in range(1, pages + 1):
        image = Image.new("RGB", (1600, 1200), "white")
        ImageDraw.Draw(image).text((80, 80), f"Photosynthesis, slide {number}", fill="black")
        images.append(image)
    output = BytesIO()
    images[0].save(output, format="PDF", save_all=True, append_images=images[1:])
    return output.getvalue()


# Reply sizes follow the recorded traces: about 790 tokens per extraction and 3,500 per guide.
PAGES = {
    "pages": [
        {"page": n, "kind": "slide", "text": prose(500, n), "quality": [],
         "figures": [{"kind": "diagram", "description": prose(220, n),
                      "box": {"left": 0.1, "top": 0.2, "right": 0.9, "bottom": 0.8}}]}
        for n in range(1, 6)
    ]
}
PLAN = {
    "title": "Photosynthesis", "scope": prose(40),
    "sections": [
        {"id": f"sec{s}", "title": f"Section {s}", "goal": prose(20),
         "claim_ids": [f"c{n}" for n in range(s * 9 - 8, s * 9 + 1)],
         "suggested_visuals": ["process_flow"], "figure_ids": [f"S{s}.1"]}
        for s in range(1, 6)
    ],
    "claims": [
        {"id": f"c{n}", "text": prose(25, n), "sources": [f"S{(n - 1) // 9 + 1}"],
         "source_kind": "slide", "topic": f"sec{(n - 1) // 9 + 1}"}
        for n in range(1, 46)
    ],
    "conflicts": [{"claim_ids": ["c1", "c2"], "description": prose(30),
                   "resolution": "unresolved"}],
    "gaps": [{"id": f"g{n}", "question": question, "section_id": f"sec{n}",
              "why_needed": prose(15)}
             for n, question in enumerate(QUESTIONS, 1)],
}
DIAGRAM = {
    "kind": "flowchart", "title": "Two stages", "caption": prose(40), "source_ids": ["slide"],
    "nodes": [{"id": f"N{i}", "label": f"Stage {i}", "x": i / 4, "y": 0.5} for i in range(5)],
    "edges": [{"source": f"N{i}", "target": f"N{i + 1}", "label": "leads to"} for i in range(4)],
}
GUIDE = {
    "title": "Photosynthesis", "introduction": prose(80),
    "sections": [
        {"heading": f"Section {i}", "paragraphs": [prose(170, i), prose(170, i + 1)],
         "bullet_points": [prose(25, j) for j in range(5)],
         "key_concepts": [{"term": f"Term {j}", "explanation": prose(35, j)} for j in range(2)],
         "summary": prose(35), "diagrams": [DIAGRAM] if i == 0 else []}
        for i in range(5)
    ],
    "summary": prose(90), "references": ["Lecture 7 slides.pdf", "https://example.edu/reference"],
}


def replies(rejections):
    """Scripted turns per role. A dict is a tool call; a string ends the agent's turn."""
    reviews = [False] * rejections + [True]
    compose = []
    for index in range(len(reviews)):
        if index == 0:
            compose += [
                ("create_diagram", {"description": prose(60)}),
            ]
        compose += [("save_guide", {"content": GUIDE}), "The guide is saved."]
    return {
        "intake": [("PageBatch", PAGES)],
        "plan": [("LessonPlan", PLAN)],
        "research": [("Answers", {"answers": [
            {"gap_id": gap["id"], "statement": prose(30), "url": "https://example.edu/0"}
            for gap in PLAN["gaps"]]})],
        "write": compose,
        "diagram": [("Diagram", DIAGRAM)],
        "verify": [
            ("Review", {"approved": ok, "issues": [] if ok else [prose(60), prose(60, 1)]})
            for ok in reviews
        ],
    }


def estimate(value):
    """Tokens for a request part; images cost about width * height / 750."""
    from PIL import Image

    if isinstance(value, dict):
        if "image" in value:
            with Image.open(BytesIO(value["image"]["source"]["bytes"])) as image:
                return image.width * image.height / 750
        return sum(len(str(k)) / CHARS_PER_TOKEN + estimate(v)
                   for k, v in value.items() if k != "metadata")
    if isinstance(value, (list, tuple)):
        return sum(map(estimate, value))
    return len(str(value)) / CHARS_PER_TOKEN


def scripted_model(script):
    from strands.models.model import Model

    class ScriptedModel(Model):
        def __init__(self, *, model_id, **_):
            self.role = model_id

        def update_config(self, **_):
            pass

        def get_config(self):
            return {"model_id": self.role}

        def structured_output(self, *_, **__):
            raise NotImplementedError

        async def stream(self, messages, tool_specs=None, system_prompt=None, **_):
            turn = script[self.role].pop(0)
            yield {"messageStart": {"role": "assistant"}}
            if isinstance(turn, str):
                yield {"contentBlockDelta": {"delta": {"text": turn}}}
            else:
                name, arguments = turn
                tool = {"name": name, "toolUseId": f"{self.role}-{len(script[self.role])}"}
                yield {"contentBlockStart": {"start": {"toolUse": tool}}}
                delta = {"toolUse": {"input": json.dumps(arguments)}}
                yield {"contentBlockDelta": {"delta": delta}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn" if isinstance(turn, str) else "tool_use"}}
            used = round(estimate(messages) + estimate(tool_specs or []) + estimate(system_prompt or ""))
            made = round(estimate(turn))
            yield {"metadata": {
                "usage": {"inputTokens": used, "outputTokens": made, "totalTokens": used + made},
                "metrics": {"latencyMs": 0},
            }}

    return ScriptedModel


class ReplayGateway:
    """The job's storage and search, held in memory."""

    web_search_available = True

    def __init__(self, _client, job):
        self.job, self.sources = job, []

    def call(self, operation, **arguments):
        if operation == "list_inputs":
            return {"items": [
                {"source_id": f"00000000-0000-0000-0000-00000000001{i}", "file_name": name,
                 "content_type": kind, "size_bytes": 1000, "etag": "etag"}
                for i, (name, kind) in enumerate(
                    [("my notes.txt", "text/plain"), ("Lecture 7 slides.pdf", "application/pdf")])
            ]}
        if operation == "read_notes":
            return {"artifact_key": f"{self.job.prefix}inputs/{arguments['file_name']}",
                    "content": prose(600)}
        if operation == "generate_pdf":
            return {"status": "generated", "job_id": self.job.job_id, "size_bytes": 1,
                    "artifact_key": self.job.prefix + "outputs/study-guide.pdf",
                    "content_type": "application/pdf"}
        if operation == "read_artifact":
            raise RuntimeError("Not found")
        return {"status": "saved"}

    def search_web(self, query, max_results=5):
        return [{"url": f"https://example.edu/{i}", "title": query, "text": prose(400, i)}
                for i in range(max_results)]


def replay(rejections):
    from studycore_runtime import pipeline, telemetry
    from studycore_runtime.services.job_status import JobContext

    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(json.loads(record.getMessage()))

    script = replies(rejections)
    roles = {f"BEDROCK_{role.upper()}_MODEL_ID": role for role in script}
    job = JobContext(*(f"00000000-0000-0000-0000-00000000000{i}" for i in (1, 2)))
    with (
        patch.dict(os.environ, roles),
        patch.object(telemetry.logger, "handlers", [Collect()]),
        patch("studycore_runtime.agents.common.boto3.Session"),
        patch("studycore_runtime.agents.common.BedrockModel", scripted_model(script)),
        patch("studycore_runtime.services.job_intake.download_source", return_value=slide_pdf()),
        patch.object(pipeline, "create_gateway_client"),
        patch.object(pipeline, "JobGateway", ReplayGateway),
    ):
        pipeline.run_job(job)
    unused = {role: len(turns) for role, turns in script.items() if turns}
    if unused:
        raise RuntimeError(f"The pipeline skipped scripted turns: {unused}")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--logs", type=argparse.FileType(), help="log file, or - for stdin")
    mode.add_argument("--replay", action="store_true", help="run the offline fixture job")
    parser.add_argument("--job", help="with --logs, count only this job ID")
    args = parser.parse_args()
    if args.logs:
        records = [r for r in usage_lines(args.logs) if args.job in (None, r["job_id"])]
        if not records:
            raise SystemExit("No model usage lines found")
        print(f"Measured, {len({r['job_id'] for r in records})} job(s)\n")
        print(table(summarize(records)))
        return
    for rejections, name in ((0, "approved first time"), (1, "one revision")):
        print(f"\nModelled, {name}\n")
        print(table(summarize(replay(rejections))))


if __name__ == "__main__":
    main()

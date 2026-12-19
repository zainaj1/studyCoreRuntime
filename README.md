# StudyCore Runtime

A pipeline on Amazon Bedrock AgentCore that calls Strands agents. Given `{userId, jobId}`, it turns a job's uploads into a study-guide PDF.

To run or deploy the whole project, use the [root README](../README.md).

## How a job runs

Plain Python in `pipeline.py` runs the stages in order:

1. **Intake** keeps TXT notes word for word and reads images and PDFs, up to five PDF pages per call.
2. **Plan** lists every fact with its source, settles conflicts between sources, and divides the facts into sections.
3. **Research** searches the web only for gaps the plan found.
4. **Figures** asks for clean crops of photos and illustrations. Diagrams are redrawn instead.
5. **Write** drafts each section from its own facts, four at a time.
6. **Verify** checks each section, first in code and then with a model. Only a failing section is rewritten, at most twice. Statements that still fail are removed; if too much fails, the job fails.
7. **Overview** writes and checks the summary and quiz from the verified sections.
8. **Render** creates the PDF and checks that it exists.

No model has tools: each call returns one typed answer, and code does the rest. Conflicts and gaps that remain appear in the guide as "check with your professor" notes.

Progress is written to the job's `status.json`: `STARTING`, `PROCESSING`, then `COMPLETED` or `FAILED`. A crashed job is not resumed; start a new one.

Each job is limited to four web searches, four source figures and 100 pages. If search fails, the guide is still written from the uploads.

## Develop

```sh
cd app/agent
uv sync --frozen
.venv/bin/python -m unittest discover -s tests
```

Each model call logs one `model_usage` line (stage, job, tokens, latency; no content). To total them:

```sh
.venv/bin/python ../../scripts/measure_tokens.py --logs runtime.log   # billed tokens from a real job
.venv/bin/python ../../scripts/measure_tokens.py --replay             # offline estimate on a fixed job
```

- `app/agent/`: the agents. Settings are listed in `.env.example`.
- `agentcore/`: AgentCore project settings and the CDK stack (`cdk/lib/cdk-stack.ts`).

`studycore_runtime/notes/` is a copy of `studyCoreTools/shared/notes/`. Edit it there, then run `make schemas` in that repository. Deploy the tools and the Runtime together.

## Models

| Role | Default |
| --- | --- |
| `INTAKE`, `PLAN`, `WRITE`, `VERIFY` | Claude Sonnet 4.6 |
| `RESEARCH` | Claude Haiku 4.5 |

Set `BEDROCK_<ROLE>_MODEL_ID` to change one role, or `BEDROCK_MODEL_ID` to change all the others. Set them before deploying. The former role names `VISION`, `COMPOSITION` and `REVIEW` still work. `ORCHESTRATOR` and `DIAGRAM` are ignored with a warning.

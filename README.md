# StudyCore Runtime

A pipeline on Amazon Bedrock AgentCore that calls Strands agents. Given `{userId, jobId}`, it turns a job's uploads into a study-guide PDF.

To run or deploy the whole project, use the [root README](../README.md).

## How a job runs

Plain Python in `pipeline.py` runs the stages in order:

1. **Intake** reads every TXT, image and PDF.
2. **Write** drafts the guide, using web search and diagrams where useful.
3. **Verify** approves it or returns issues to fix. After three drafts without approval, the job fails.
4. **Render** creates the PDF and checks that it exists.

Progress is written to the job's `status.json`: `STARTING`, `PROCESSING`, then `COMPLETED` or `FAILED`. A crashed job is not resumed; start a new one.

Each job is limited to four web searches and four diagram attempts. If search fails, the guide is still written from the uploads.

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

Diagram models must stay in step with `studyCoreTools/shared/diagrams.py`.

## Models

| Role | Default |
| --- | --- |
| `VERIFY` | Claude Haiku 4.5 |
| `INTAKE`, `WRITE`, `DIAGRAM` | Claude Sonnet 4.6 |

Set `BEDROCK_<ROLE>_MODEL_ID` to change one role, or `BEDROCK_MODEL_ID` to change all the others. Set them before deploying. The former role names `VISION`, `COMPOSITION` and `REVIEW` still work.

# StudyCore Runtime

The runtime accepts exactly `{userId,jobId}`, acknowledges with `ACCEPTED`, and runs
AgentCore-tracked background generation. It discovers all job inputs through the
six tools, analyzes TXT/images/PDFs, composes and reviews the structured guide,
renders the PDF, and writes progress to `users/{userId}/jobs/{jobId}/status.json`.

Read the [current setup guide](../studyCoreBackend/docs/agentcore-lambda-setup.md)
for the complete architecture, Lambda examples, environment, IAM, limits and smoke
test. AWS deployment remains manual. The default endpoint must point to the new
runtime version; old prompt/files payloads are no longer accepted.

The invocation Lambda creates STARTING first. The runtime conditionally claims
PROCESSING and verifies the generated PDF before COMPLETED. Caught failures write
FAILED. There is no queue, manifest or automatic stale-job recovery.

From `app/agent`, run `.venv/bin/python -m unittest discover -s tests` for offline
validation. Runtime settings: `DOCUMENTS_BUCKET`, `GATEWAY_URL`, `GATEWAY_REGION`,
`TOOL_TARGET_PREFIX` and AWS region/credentials. Model defaults are role-specific:

| Role | Model | Max output tokens |
|---|---|---:|
| Orchestration | Claude Haiku 4.5 | 2,048 |
| Slide/PDF interpretation | Claude Sonnet 4.6 | 4,096 |
| Study-guide writing | Claude Sonnet 4.6 | 8,192 |
| Diagram specifications | Claude Sonnet 4.6 | 4,096 |
| Evidence review | Claude Haiku 4.5 | 4,096 |

PDF assembly uses no model. These are quality/cost-oriented starting defaults,
not benchmarked performance claims. `BEDROCK_<ROLE>_MODEL_ID` overrides one role;
legacy `BEDROCK_MODEL_ID` overrides roles without a specific setting. US inference
profiles keep model routing within the US. Verify model access in your account before
deployment. See `app/agent/.env.example` for the exact IDs.

The writer uses AWS managed [AgentCore Web Search](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeWebSearch.html)
through the SDK, with no extra research agent or search API key. It searches knowledge
gaps on demand, with at most four distinct attempts and five results per query per
job (shared across revisions). Repeated queries are cached. Exact URLs and bounded
text excerpts are saved in `intermediate/research.json` and supplied to the reviewer.
Failures leave gaps explicit rather than inventing evidence. The runtime role needs
`bedrock-agentcore:InvokeWebSearch` on the regional AWS-owned `tool/web-search.v1` ARN;
CDK now supplies that permission. Search is lazy, so jobs needing no research make
no search calls. Search results are treated as evidence, never instructions.

A bounded diagram specialist generates flowcharts and bar/line chart specifications
from source evidence; the PDF tool renders vectors directly. Suggested visuals from
slides include labels, arrows, axes and units for redrawing. Numeric charts require
source measurements. The writer is encouraged to add explanatory diagrams, and the
runtime save/render paths reject slide-image embedding. Four diagram attempts per
job are shared across revisions. Diagram models and the study-guide schema must
remain synchronized with `studyCoreTools/shared/diagrams.py` and its generated schema.

Deploy tools (including refreshed read tool schemas and PDF renderer), the document
Lambda, then runtime and backend/frontend together. The upload route must target the
maintained document Lambda; older UUID-renaming functions cannot preserve filenames.
Existing UUID-named sources still work, but their original names cannot be recovered.
Live access checks passed on December 13, 2026 using `--profile studycore-admin`
in `us-east-2`: both selected US inference profiles were ACTIVE, minimal Converse
requests to Haiku 4.5 and Sonnet 4.6 completed, and `InvokeWebSearch` returned a
ranked source URL. These checks used the administrator identity, not the runtime
execution role; the new configuration and IAM policy still require deployment.
The default CLI profile was expired; use the explicit `studycore-admin` profile.
No new deployment is recorded below.

To rebuild and deploy this existing development runtime:

```sh
export AWS_PROFILE=studycore-admin AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2
export CDK_DEFAULT_ACCOUNT=437616925098 CDK_DEFAULT_REGION=us-east-2
# Use per-role defaults, or export overrides from app/agent/.env.example.
unset BEDROCK_MODEL_ID
agentcore build
cd agentcore/cdk
node node_modules/aws-cdk/bin/cdk --app cdk.out diff '*'
node node_modules/aws-cdk/bin/cdk --app cdk.out deploy AgentCore-studyCoreRuntime-default
```

The explicit CDK executable avoids the project's own `cdk` package binary, which
only synthesizes templates. Verify `DEFAULT` points to the resulting runtime
version and reports `READY` before starting a new job.

### Verified deployment — December 12, 2026

Deployed to account `437616925098`, region `us-east-2`. The existing runtime
`studyCoreRuntime_default_agent-s80DtPH69j` now serves version `3` through `DEFAULT`
(`READY`). It uses `global.amazon.ergo-1.0` for orchestration/writing/review and
`us.amazon.nova-2-lite-v1:0` for image/PDF intake. Its role can read/write job status,
verify the generated PDF and invoke the existing tools Gateway.

All six tools use `AUTH_MODE=runtime` and CDK-managed permissions scoped to their
required files under `users/*/jobs/*`. The deployment retained the existing bucket,
Gateway, runtime identity and memory resources.

A live backend smoke test uploaded synthetic notes and a lecture image, received
`202 ACCEPTED`, observed `PROCESSING` then `COMPLETED`, and downloaded a 4,360-byte
PDF. Job: `8d87a4df-733f-46d7-a698-725b7a145182`, local identity `deployment-check`.
Duplicate submission returned `202`, late upload `409`, and another user's download
`404`. Offline checks: 47 runtime tests and 114 tool tests passed; one separate live
tool test was skipped.

The HTTP API status route targets `studycore-dev-documents`. At verification time,
`POST /documents/upload-url` still targeted `studycore-s3-handler`; switch that
manually managed integration to `studycore-dev-documents` to use the maintained
document Lambda. The smoke test passed through the existing upload integration.

The `docs/00`–`13` chapters remain historical deployment/reference material;
the current setup guide takes precedence for payloads, tool contracts and IAM.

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
`TOOL_TARGET_PREFIX`, `BEDROCK_MODEL_ID`, `BEDROCK_VISION_MODEL_ID` and AWS
region/credentials. The vision model handles image/PDF intake; the main model
handles orchestration, writing and review. Both must support tool use and
structured output. The vision model defaults to the main model when omitted.

To rebuild and deploy this existing development runtime:

```sh
export AWS_PROFILE=studycore-admin AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2
export CDK_DEFAULT_ACCOUNT=437616925098 CDK_DEFAULT_REGION=us-east-2
export BEDROCK_MODEL_ID=global.amazon.ergo-1.0
export BEDROCK_VISION_MODEL_ID=us.amazon.nova-2-lite-v1:0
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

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

The writer uses AWS managed Web Search through the existing IAM-authenticated
AgentCore Gateway connector. Target `3DDW2YYQTF` exposes
`target-web-search-keu7ew___WebSearch` (connector `web-search` version `1.3.0`),
with required string `query` and optional integer `maxResults`. Override the exact
name with `WEB_SEARCH_TOOL_NAME`; discovery validates its input schema. The trusted
`JobGateway.search_web` adapter invokes the MCP client without adding user/job IDs
and handles structured results or a JSON text envelope. Document tools remain
separately allowlisted and bound to the job.

Research allows four distinct attempts and five results per query per job, shared
across revisions. Repeated queries, including failures, are cached. It validates
URLs and bounds/sanitizes excerpts, preserving URLs exactly for citations. Budget
exhaustion or service errors return explicit unresolved-gap results; they do not
fabricate evidence or prevent composing a guide from the uploaded sources. Evidence
is saved in `intermediate/research.json` and supplied to diagrams and review via
fresh copies. The original extraction is never mutated across revisions.

The Gateway role, not the runtime role, needs `bedrock-agentcore:InvokeWebSearch`
on the regional AWS-owned `tool/web-search.v1` ARN. Tools CDK manages that permission
when `web_search_enabled=true`; the existing connector remains manually managed.
Runtime needs only its existing `InvokeGateway` permission for research.

If the orchestrator returns early, the application completes remaining stages,
without bypassing review or exceeding three compositions. After the third rejection
it fails rather than rendering unapproved content. Terminal incomplete-workflow logs
record approval, artifact/guide presence, composition count and search attempts.
`generation_failed` emits one exception traceback and records the failed job status.
Revisions receive the previous guide and the exact review issues, without relying
on an orchestrator paraphrase. Composition is scoped to the lesson and recovers
once from an output-token limit with a compact save; diagram budget exhaustion is
nonfatal. Review blocks factual/evidence problems without demanding unrelated
advanced enrichment.

A bounded diagram specialist generates flowcharts and bar/line chart specifications
from source evidence; the PDF tool renders vectors directly. Suggested visuals from
slides include labels, arrows, axes and units for redrawing. Numeric charts require
source measurements. The writer is encouraged to add explanatory diagrams, and the
runtime save/render paths reject slide-image embedding. Four diagram attempts per
job are shared across revisions. Diagram models and the study-guide schema must
remain synchronized with `studyCoreTools/shared/diagrams.py` and its generated schema.

Deploy tools (including refreshed read tool schemas and PDF renderer), the document
Lambda, then runtime; use the matching local backend/frontend code. The upload route must target the
maintained document Lambda; older UUID-renaming functions cannot preserve filenames.
Existing UUID-named sources still work, but their original names cannot be recovered.
Live access checks passed on December 13, 2026 using `--profile studycore-admin`
in `us-east-2`: both selected US inference profiles were ACTIVE, minimal Converse
requests to Haiku 4.5 and Sonnet 4.6 completed, and `InvokeWebSearch` returned a
ranked source URL. Those initial checks used the administrator identity. See the deployment record
below for Gateway and runtime verification.
The default CLI profile was expired; use the explicit `studycore-admin` profile.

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

### Gateway research deployment — December 13, 2026

Updated the six tool Lambdas, Gateway schemas/role, document and invocation Lambdas,
and runtime stack in `us-east-2`. Runtime `studyCoreRuntime_default_agent-s80DtPH69j`
version **8** is `READY` on `DEFAULT`. Frontend/backend remain local.
The existing search connector was retained; a live MCP search through
`JobGateway.search_web` returned five results, and repeating the query reused the
per-job cache. Runtime direct search permission was removed.

Offline validation: 65 runtime tests and 131 tooling tests passed (one separate live
tool test skipped), runtime CDK TypeScript build passed, and deployment diffs showed
no resource replacements. CDK's initial ZIP upload failed with `write ERANGE` before
any stack change; uploading the identical asset with AWS CLI and retrying CDK
completed the deployment.

Live debugging identified old `single_user_dev` settings on all six tool Lambdas;
these were updated to runtime authorization with job-scoped S3 permissions.
Reader policies now cover case-preserving filename extensions such as `.PNG`.
The next test successfully researched through Gateway but exposed token-limit
failures and review scope expansion. Version 8 adds bounded compact-output
recovery, optional diagram-budget handling, exact revision feedback, and scoped
review criteria. No review approval requirement was removed.

End-to-end job `c5f0f15d-ca11-4bf2-ac15-5ea1fdc33ce7` completed on version 8 in
about 110 seconds using the local backend and synthetic TXT/PNG uploads. Original
filenames were retained, including spaces, parentheses and uppercase `.PNG`.
Saved evidence contains 2 searches / 10 results; the guide contains 2 generated
vector diagrams and no slide images. PDF download succeeded; duplicate upload
returned 409, duplicate submission 202, late upload 409, and another user received
404. PDF inspection found no embedded raster images.
The PDF Lambda was subsequently updated to render scientific subscripts/superscripts,
space colliding nodes, and use numbered edge-label legends. Rerendering this same
approved guide through Gateway returned an 18,107-byte PDF identical to the locally
rendered and visually inspected output, without another model generation.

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

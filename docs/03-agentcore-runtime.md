# 03 — AgentCore Runtime

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Understand the hosted application

Runtime hosts the agent process and provides an invocation API, managed compute, and session isolation. Bedrock supplies model inference separately. StudyCore declares one HTTP runtime named `agent`, a CodeZip artifact, entrypoint `main.py`, source `app/agent`, and Python 3.14 in [agentcore.json](../agentcore/agentcore.json).

[main.py](../app/agent/main.py) starts the app defined in
[runtime.py](../app/agent/studycore_runtime/runtime.py). The SDK serves `/ping`
and `/invocations`. The entrypoint accepts `prompt`, optional `job_id`, and up to
ten local file paths in `files`; it returns `{"study_guide": "..."}`. With a job,
the orchestrator can compose/save, review, and generate a PDF through the Gateway.
The workflow is model-directed. The entrypoint does not authorize jobs, upload
files, fetch S3 images, or implement an asynchronous job queue.

## 2. Verify model initialization before spending on deployment

Every active `Agent` currently relies on Strands defaults. [load_model](../app/agent/studycore_runtime/model/load.py) is tested but not called by those agents. Therefore exporting `BEDROCK_MODEL_ID` does not select their model. From **`app/agent`**, after dependency installation, inspect the instantiated default without invoking it:

```sh
cd "$RUNTIME_ROOT/app/agent"
.venv/bin/python -c 'from studycore_runtime.agents.orchestrator import create_orchestrator; print(create_orchestrator().model.config)'
```

Success prints model configuration. Compare the reported model with your approved model access and region; constructing a client is not an inference test. If the default is unacceptable/unavailable, stop the model-backed path until the application explicitly passes an approved model to the orchestrator, intake, slide, and composition agents. This is an identified code change, not a deployment flag. Also configure explicit output-token limits and retry budgets there. The loader's unverified `global.amazon.ergo-1-0` fallback must not be assumed valid.

## 3. Environment and packaging

| Setting | Current behavior |
| --- | --- |
| `AWS_PROFILE` | Local credential selection; do not deploy a developer profile or credentials |
| `AWS_DEFAULT_REGION`, `AWS_REGION` | Set both locally; hosted AWS environment supplies region; verify the agent's effective model region |
| `CDK_DEFAULT_ACCOUNT`, `CDK_DEFAULT_REGION` | Required by the checked-in CDK app; deployment settings, not job input |
| `BEDROCK_MODEL_ID` | Read only by the unwired loader; not a working active-agent override |
| `MEMORY_AGENTMEMORY_ID` | Read by the unwired memory helper |
| `LIBREOFFICE_PATH` | Optional converter executable path for local PowerPoint processing |
| `GATEWAY_URL` | CDK sets the deployed StudyCore MCP endpoint; composition, review and document use it |
| `GATEWAY_REGION` | CDK sets `us-east-2` for Gateway signing |
| Document bucket | Accessed by Gateway tools, not directly by this runtime |
| `LOCAL_DEV` | Mentioned in old template notes; no active application branch uses it |

A shell export does not automatically become a hosted Runtime environment variable. For future non-secret settings, the existing CDK extension point is `this.application.runtime('agent').addEnvironmentVariable('NAME', 'value')` in [cdk-stack.ts](../agentcore/cdk/lib/cdk-stack.ts); it is supported by the pinned adapter. Adding this is an explicit infrastructure change, and useful only once code reads the value. Review/synthesize/deploy it like any other change. Credentials belong in execution roles; secrets require an approved secret store and narrowly scoped read access.

Dependencies are in [pyproject.toml](../app/agent/pyproject.toml): AgentCore SDK, Strands, AWS telemetry, botocore CRT, Pillow, and PDFium. The CLI stages code and compatible Linux dependencies for CodeZip. Do not zip a macOS `.venv`. Native wheels must match the configured Python version and Runtime CPU architecture; the service's direct-code path defaults to ARM64, with other options dependent on platform version. `agentcore build` is the packaging check. Python constraints allowing 3.14 do not prove every dependency has a matching wheel.

Images and PDFs use bundled Python dependencies. PowerPoint conversion requires LibreOffice and fonts, absent from this CodeZip. Convert slides to supported images/PDF outside Runtime or separately design a container deployment. Do not claim installing a Python package supplies LibreOffice.

## 4. Local test — recurring

Follow [local environment setup](08-local-development.md), then from **Runtime root**:

```sh
cd "$RUNTIME_ROOT"
agentcore dev --agent agent
```

Success starts the development server. In another terminal, **any directory**, send a billable model-backed request:

```sh
curl --fail-with-body http://localhost:8080/invocations   -H 'Content-Type: application/json'   -d '{"prompt":"Create a short study guide: mitochondria produce ATP."}'
```

Expect a JSON object with a `study_guide` string. A `files` array may contain paths accessible to that server process, not browser uploads or S3 URLs. Use only trusted local files. Stop with Ctrl+C. Failures before a model response usually concern imports, credentials, model selection, or permissions; see [troubleshooting](11-troubleshooting.md).

## 5. Build, inspect, deploy — AWS writes only at deployment

1. Confirm account/region exports and target alignment from [prerequisites](02-aws-prerequisites.md). Review existing `agentcore/.cli/deployed-state.json` if present: it binds an existing deployment, not a template for a new account.
2. From **Runtime root**, build without deployment:

   ```sh
   cd "$RUNTIME_ROOT"
   agentcore build
   ```

   Success packages the runtime and synthesizes infrastructure. Inspect generated templates beneath `agentcore/cdk/cdk.out/` and build output. Review runtime execution-role policies, source bucket, Python version, entrypoint, network mode, environment, and declared Memory. Build does not validate model access or prove native code works on AWS.
3. The pinned adapter generates the runtime execution role. Its model grants cover foundation models across regions and account inference profiles, broader than a production allowlist. Review and plan narrowing before production. No Gateway invocation or document S3 grants are implemented. See [IAM](07-security-and-iam.md).
4. **AWS write**, from **Runtime root**:

   ```sh
   agentcore deploy --target default
   agentcore status
   ```

   Deploy builds/publishes assets and uses CDK/CloudFormation; it may bootstrap the account/region and enable CloudWatch Transaction Search. Success means stack completion and a ready runtime, not successful inference. If an administrator owns bootstrap, use the verified `--skip-bootstrap` option only after they confirm it is ready. The default target resolves to stack `AgentCore-studyCoreRuntime-default`; inspect output/state rather than inventing physical runtime IDs.
5. Use deployment output to set `RUNTIME_ID` and `RUNTIME_ARN` in your shell. From **any directory**:

   ```sh
   export RUNTIME_ID=YOUR_RUNTIME_ID
   export RUNTIME_ARN=YOUR_RUNTIME_ARN
   aws bedrock-agentcore-control get-agent-runtime --agent-runtime-id "$RUNTIME_ID"
   aws bedrock-agentcore-control list-agent-runtime-endpoints --agent-runtime-id "$RUNTIME_ID"
   ```

   Confirm `READY`, the intended role/configuration, and the `DEFAULT` endpoint. Runtime creation provides a default endpoint; do not create a duplicate as an obligatory step. Named endpoints are optional version controls.

Expected resources: CloudFormation application stack, Runtime/version/default endpoint, execution role/policies, declared semantic and episodic Memory, and deployment assets in the CDK bootstrap bucket. Logs/telemetry and service-managed identities can also appear. CDK bootstrap may include shared roles, S3, and ECR even though this CodeZip application does not need a container image build. Exact logical resources depend on the pinned construct; inspect the template. This deployment does **not** create the tools Gateway, five document Lambdas, a document bucket, frontend, or backend.

## 6. Invoke the deployed agent

### Fastest path: project CLI

Run these commands from **Runtime root**, using the same AWS credentials/profile
as deployment (or another identity authorized to invoke it):

```sh
cd /Users/zainjaffary/StudyCore/studyCoreRuntime
export AWS_DEFAULT_REGION=us-east-2
export AWS_REGION=us-east-2
# If needed: export AWS_PROFILE=YOUR_EXISTING_PROFILE
aws sts get-caller-identity
agentcore status
agentcore invoke --runtime agent --target default --region us-east-2 \
  --payload '{"prompt":"Create a short study guide from these notes: mitochondria produce ATP through cellular respiration."}'
```

The local project name `agent` selects your deployed runtime; you do not need to
copy its physical ARN for this command. It calls the remote runtime unless you
explicitly pass `--local`. This is a billable inference request. The application
returns a `study_guide` string (the CLI may also display invocation metadata).
Composition connects to Gateway even for a text-only guide, so the runtime role
needs Gateway access as well as model access.

To save the response body and choose a fresh runtime session:

```sh
agentcore invoke --runtime agent --target default --region us-east-2 \
  --qualifier DEFAULT --session-id "$(uuidgen)" \
  --payload '{"prompt":"Explain cell membranes with practice questions."}' \
  --output-file runtime-response.json
cat runtime-response.json
```

### Saved job, review, and PDF

Use an existing job authorized by your Tools deployment. `test-job` below is an
example, not an automatically created or universally authorized job. Supply the
learning material and any known source IDs or artifact references in `prompt`:

```sh
agentcore invoke --runtime agent --target default --region us-east-2 \
  --payload '{"job_id":"test-job","prompt":"Use the saved extracted artifact for this job to compose and save a study_guide. Review it against the available source material, correct any issues, then generate the PDF and return its artifact reference."}'
```

Composition can read/save artifacts; Review can read notes, slide metadata, and
artifacts; Document can read artifacts and generate a PDF. Review cannot inspect
image pixels through `read_slide`, which returns metadata. Missing source evidence
or failed tools can prevent successful review or document generation.
The result still uses the `study_guide` text field, which may contain a PDF artifact
reference; it is not a PDF download or a guaranteed structured download URL.

### Accepted payload

| Field | Meaning |
| --- | --- |
| `prompt` | String with notes/instructions/source context; defaults to empty |
| `job_id` | Optional nonempty string identifying an already-authorized stored job; never grants access by itself |
| `files` | Optional list of at most ten paths already present on the runtime host |

Do not pass laptop paths, S3 URLs, or browser uploads in hosted `files`: no upload
or S3 download happens in this entrypoint. For local files, use `agentcore dev`
and the local invocation described above. Hosted visual processing needs a separate
trusted transfer/fetch implementation.

### AWS CLI alternative (no local project needed)

Find the physical runtime ARN in `agentcore status` or list deployed runtimes:

```sh
aws bedrock-agentcore-control list-agent-runtimes --region us-east-2 \
  --query 'agentRuntimes[].{Name:agentRuntimeName,ARN:agentRuntimeArn,Status:status}' \
  --output table
export RUNTIME_ARN=YOUR_DEPLOYED_RUNTIME_ARN
```

Choose the matching StudyCore runtime in account `437616925098`, region
`us-east-2`; do not use the Gateway URL or the CloudFormation stack ARN.
Then invoke with signed AWS credentials:

```sh
aws bedrock-agentcore invoke-agent-runtime \
  --region us-east-2 \
  --agent-runtime-arn "$RUNTIME_ARN" \
  --qualifier DEFAULT \
  --runtime-session-id "$(uuidgen)" \
  --content-type application/json \
  --payload '{"prompt":"Create a study guide about cells."}' \
  --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 300 \
  runtime-response.json
cat runtime-response.json
```

The AWS CLI writes the response body to its positional output file. A UUID meets
the session ID minimum length of 33 characters. A read timeout does not cancel
server-side work. Reusing a session does not restore StudyCore conversation
history: the app creates fresh agents on each request.

### If invocation fails

- **Expired credentials / wrong account:** check `aws sts get-caller-identity`
  using the deployment profile and refresh that profile's login.
- **AccessDenied before the app runs:** the invoking identity needs
  `bedrock-agentcore:InvokeAgentRuntime` for the runtime. The project CLI may also
  need read access to deployment metadata to resolve the name.
- **Model AccessDenied:** check the runtime execution role and the active Strands
  model, including any cross-region profile permissions. `BEDROCK_MODEL_ID` is
  still not wired into the active agents; see section 2.
- **Gateway 403:** the runtime execution role needs
  `bedrock-agentcore:InvokeGateway` for the tools Gateway. Configuring its URL
  does not grant this permission. The checked-in runtime stack currently sets
  URL/region but does not add that grant.
- **Missing required Gateway tools:** verify deployed target names match the
  exact allowlists in the agents, and that the targets are ready.
- **Job denied / artifact missing:** use an authorized, populated job. Passing
  `job_id` does not create storage or authorize access.
- **Application error / timeout:** inspect runtime logs using
  [Observability](10-observability.md). Inference and document workflows can take
  longer than a simple text request; avoid repeatedly submitting document writes.

Examples checked against the installed `agentcore invoke --help`, the current
entrypoint, and the [AWS invocation CLI reference](https://docs.aws.amazon.com/cli/latest/reference/bedrock-agentcore/invoke-agent-runtime.html)
on 2026-12-11. No live invocation was performed for this documentation change.

## 7. Sessions, auth, updates, and failure recovery

Inbound calls use IAM/SigV4 in the current project; no custom JWT authorizer is configured. An absent custom JWT configuration does **not** mean anonymous access. The caller needs `bedrock-agentcore:InvokeAgentRuntime` on the appropriate runtime resources. Runtime's execution role then authorizes model calls. These two permissions are independent.

MicroVM sessions isolate execution environments. A reused session can preserve process-local state until termination, but this application creates new agent objects on each invocation and does not attach its Memory helper. Reusing a session ID alone does not restore conversation history. Memory is durable service storage with separate authorization, not necessary for basic session isolation. The declared Memory's event expiry is 30 days; that is not the lifetime of the runtime session. Review service lifecycle defaults/limits rather than assuming Lambda's 15-minute execution limit. Bind sessions to authenticated jobs in the future backend.

To update: test locally, run `agentcore build`, review the template/configuration changes, then `agentcore deploy --target default`. A runtime update creates a version and advances `DEFAULT`; release-critical traffic should use a deliberately managed named endpoint/version after testing. Retain prior source and dependency locks for rollback. Do not manually change a CDK-managed role or Runtime configuration and expect redeployment to preserve the drift.

For a failed deployment, inspect CloudFormation stack events first, then Runtime configuration and logs using [Observability](10-observability.md). A successful stack with invocation failures usually points to the execution role, model selection/access, or application behavior rather than deployment credentials.

Sources: [direct Python deployment](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-code-deploy-python.html), [CLI workflow](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-cli.html), [runtime permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html), [versions and endpoints](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-how-it-works.html), [InvokeAgentRuntime CLI](https://docs.aws.amazon.com/cli/latest/reference/bedrock-agentcore/invoke-agent-runtime.html).

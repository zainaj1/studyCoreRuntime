# 03 — AgentCore Runtime

## 1. Understand the hosted application

Runtime hosts the agent process and provides an invocation API, managed compute, and session isolation. Bedrock supplies model inference separately. StudyCore declares one HTTP runtime named `agent`, a CodeZip artifact, entrypoint `main.py`, source `app/agent`, and Python 3.14 in [agentcore.json](../agentcore/agentcore.json).

[main.py](../app/agent/main.py) creates `BedrockAgentCoreApp`, registers `invoke` with `@app.entrypoint`, and calls `app.run()` when executed. The SDK serves the HTTP contract (`/ping`, `/invocations`). `invoke` validates a JSON object, a string `prompt`, and up to ten string paths in `files`; it analyzes each file, appends extraction JSON to the prompt, creates an orchestrator, and returns `{"study_guide": str(result)}`. Empty/missing prompt is accepted. Unknown fields are not rejected but are unused. There is no job ID authorization, S3 loading, PDF generation, or asynchronous job queue in this entrypoint.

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
| Gateway URL / document bucket | No active Runtime environment contract or consumer exists yet |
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

From **Runtime root** (billable):

```sh
agentcore invoke --runtime agent --payload '{"prompt":"Explain cell membranes in a short study guide."}'
```

Success returns the application's `study_guide` response. For a backend-style IAM call, from **any directory**, with the output ARN exported:

```sh
export SESSION_ID="$(uuidgen)"
aws bedrock-agentcore invoke-agent-runtime   --agent-runtime-arn "$RUNTIME_ARN"   --qualifier DEFAULT   --runtime-session-id "$SESSION_ID"   --content-type application/json   --payload '{"prompt":"Create a study guide about cells."}'   --cli-binary-format raw-in-base64-out   runtime-response.json
cat runtime-response.json
```

A UUID satisfies the session ID minimum length of 33 characters. The CLI saves the response body to the positional output file. Increase the client's read timeout if a valid long-running request exceeds it; do not assume a client timeout cancelled execution. Do not send your laptop path in a hosted `files` field.

## 7. Sessions, auth, updates, and failure recovery

Inbound calls use IAM/SigV4 in the current project; no custom JWT authorizer is configured. An absent custom JWT configuration does **not** mean anonymous access. The caller needs `bedrock-agentcore:InvokeAgentRuntime` on the appropriate runtime resources. Runtime's execution role then authorizes model calls. These two permissions are independent.

MicroVM sessions isolate execution environments. A reused session can preserve process-local state until termination, but this application creates new agent objects on each invocation and does not attach its Memory helper. Reusing a session ID alone does not restore conversation history. Memory is durable service storage with separate authorization, not necessary for basic session isolation. The declared Memory's event expiry is 30 days; that is not the lifetime of the runtime session. Review service lifecycle defaults/limits rather than assuming Lambda's 15-minute execution limit. Bind sessions to authenticated jobs in the future backend.

To update: test locally, run `agentcore build`, review the template/configuration changes, then `agentcore deploy --target default`. A runtime update creates a version and advances `DEFAULT`; release-critical traffic should use a deliberately managed named endpoint/version after testing. Retain prior source and dependency locks for rollback. Do not manually change a CDK-managed role or Runtime configuration and expect redeployment to preserve the drift.

For a failed deployment, inspect CloudFormation stack events first, then Runtime configuration and logs using [Observability](10-observability.md). A successful stack with invocation failures usually points to the execution role, model selection/access, or application behavior rather than deployment credentials.

Sources: [direct Python deployment](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-code-deploy-python.html), [CLI workflow](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-cli.html), [runtime permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html), [versions and endpoints](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-how-it-works.html), [InvokeAgentRuntime CLI](https://docs.aws.amazon.com/cli/latest/reference/bedrock-agentcore/invoke-agent-runtime.html).

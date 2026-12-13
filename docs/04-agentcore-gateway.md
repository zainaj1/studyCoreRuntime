# 04 — AgentCore Gateway

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Understand the two authorization hops

Gateway provides one MCP endpoint for tool discovery and calls. It does not run StudyCore's orchestration or model inference. A target maps a backend and its credentials/schema to that endpoint; a target can expose multiple tools, although StudyCore uses one per Lambda.

```mermaid
sequenceDiagram
    participant Agent as Runtime MCP client (missing integration)
    participant Gateway
    participant Lambda
    participant S3
    Agent->>Gateway: initialize and tools/list (SigV4)
    Gateway-->>Agent: prefixed names and schemas
    Agent->>Gateway: tools/call with job_id (SigV4)
    Gateway->>Lambda: InvokeFunction using Gateway execution role
    Lambda->>Lambda: validate arguments and authorize job
    Lambda->>S3: scoped read/write using Lambda role
    S3-->>Lambda: object/result
    Lambda-->>Gateway: JSON success or error
    Gateway-->>Agent: MCP result
```

**Inbound:** `AWS_IAM` authorizes the Runtime/developer with `bedrock-agentcore:InvokeGateway`. **Outbound:** `GATEWAY_IAM_ROLE` invokes the Lambda using the Gateway execution role. Neither hop authenticates an end user inside the current Lambda authorizer. No API key, OAuth credential provider, or OpenAPI file is required for these inline Lambda targets.

AWS supports MCP targets for Lambda, API Gateway REST stages, OpenAPI, Smithy, existing MCP servers, and built-in integrations/connectors. Other target categories include HTTP routing and inference routing. StudyCore uses the MCP Lambda category because its tools are Python Lambda handlers returning JSON. See [supported MCP targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-targets-mcp.html).

## 2. Reproducible deployment using existing CDK — recommended

**What/why:** the tools repository owns Gateway infrastructure, keeping each tool's code, schema, role, and target together. Do not create a second Gateway in Runtime configuration by accident.

1. Complete prerequisites and offline tests. From **Tools root**, install dependencies if needed and package Linux Lambda ZIPs:

   ```sh
   cd "$TOOLS_ROOT"
   uv sync --frozen --all-extras
   npm ci
   make test
   make package
   ```

   Success: tests pass and five files appear under `build/`, one per tool. The packager resolves frozen dependencies for Python 3.12/x86_64 Linux; PDF alone includes ReportLab/Pillow.
2. Review [deployment.example.json](../../studyCoreTools/infrastructure/deployment.example.json). It explicitly enables development authorization for `test-user`/`test-job`. Use only synthetic data. Without this explicit setting the functions deny access.
3. From **Tools root**, synthesize and review:

   ```sh
   npx --no-install cdk synth '*' --strict -c config=infrastructure/deployment.example.json
   npx --no-install cdk diff --all -c config=infrastructure/deployment.example.json
   ```

   Synthesis should succeed; the first diff shows new stacks. Diff can read AWS. Confirm private retained bucket, separate roles, scoped object access, IAM Gateway auth, and five inline schemas. Missing ZIP errors mean packaging was skipped.
4. **One-time AWS write** if not already bootstrapped, from **Tools root**:

   ```sh
   npx --no-install cdk bootstrap "aws://$CDK_DEFAULT_ACCOUNT/$CDK_DEFAULT_REGION"
   ```

   This creates shared CDK asset/role infrastructure. Have the administrator supply an approved bootstrap configuration when required by organizational boundaries.
5. **AWS write**, from **Tools root**:

   ```sh
   npx --no-install cdk deploy --all -c config=infrastructure/deployment.example.json --outputs-file cdk-outputs.json
   ```

   CDK orders storage, five tool stacks, and Gateway/targets by dependencies. Review IAM changes before approving deployment. Success includes outputs for bucket, Gateway ID/URL/ARN/role, tool names and function ARNs. Save them securely as deployment metadata.
6. From **any directory**, replace placeholders with those outputs:

   ```sh
   export DOCUMENT_BUCKET=YOUR_BUCKET_NAME
   export GATEWAY_ID=YOUR_GATEWAY_ID
   export GATEWAY_URL=YOUR_GATEWAY_URL
   export GATEWAY_ARN=YOUR_GATEWAY_ARN
   aws bedrock-agentcore-control get-gateway --gateway-identifier "$GATEWAY_ID"
   aws bedrock-agentcore-control list-gateway-targets --gateway-identifier "$GATEWAY_ID"
   ```

   Verify IAM auth, correct region/role, and targets in `READY`. For a failed target, inspect `get-gateway-target --gateway-identifier "$GATEWAY_ID" --target-id YOUR_TARGET_ID` and its status reasons before calling tools. The ready status is not `ACTIVE`.

[GatewayStack](../../studyCoreTools/infrastructure/stacks/gateway_stack.py) creates the role with account/region-scoped AgentCore trust, grants invocation on exactly the tool functions, and makes target creation depend on the permission policy. Same-account role-based Lambda invocation does not require adding a public Lambda resource policy. For cross-account designs, evaluate both identity and resource policies separately.

## 3. Console equivalent — alternative ownership, not a second deployment

Use this for learning or a separately managed Gateway after Lambdas exist. Do not manually duplicate or edit the CDK-managed Gateway.

1. In IAM, create a service role trusted by `bedrock-agentcore.amazonaws.com`, with source account and Gateway ARN conditions as in [security](07-security-and-iam.md). Attach `lambda:InvokeFunction` for the five actual Lambda ARNs. Record the role ARN.
2. Open Amazon Bedrock AgentCore in Ohio and choose Gateway creation. Set a distinct name, MCP protocol, inbound **IAM**, and the execution role above. Keep optional search/interceptors off unless explicitly designing them.
3. Add a **Lambda target** for each function. Use its deployed ARN. Select the Gateway service role for outbound credentials.
4. For the inline tool-definition list, use the corresponding `tools/<tool>/schema.json` object inside a JSON array. It contains name, description, inputSchema, and outputSchema. Do not wrap it in an OpenAPI document or API Gateway event envelope.
5. Wait for Gateway/target readiness. Verify the name/ARN/schema on the target details page. The console's exact labels may change; the required fields correspond to [CreateGateway](https://docs.aws.amazon.com/bedrock-agentcore-control/latest/APIReference/API_CreateGateway.html) and [CreateGatewayTarget](https://docs.aws.amazon.com/bedrock-agentcore-control/latest/APIReference/API_CreateGatewayTarget.html).
6. Grant the test caller scoped `InvokeGateway`, then use the same smoke client below. A console role selector succeeding does not prove the caller or outbound role has permission to invoke.

The [AWS creation guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-create.html) describes console/API alternatives. Existing-Gateway import is supported by Tools configuration, but its `authorizer_type` field is a declaration, not a live check. Verify the real resource, region, URL, and role first; see [tools deployment](../../studyCoreTools/docs/deployment.md).

## 4. Discover and test without Runtime

From **Tools root**, with caller IAM permissions from [security](07-security-and-iam.md):

```sh
cd "$TOOLS_ROOT"
.venv/bin/python -m scripts.test_gateway --url "$GATEWAY_URL" --discover-only
```

Success prints five names such as `studycore-dev-read-notes___read_notes`. The script initializes MCP, paginates discovery, and signs requests with refreshed temporary AWS credentials. An ordinary unsigned `curl` to the URL is not a valid IAM test.

For a complete **AWS data-write** test, first seed the approved job:

```sh
.venv/bin/python -m scripts.seed_test_job --bucket "$DOCUMENT_BUCKET" --confirm-test-data
.venv/bin/python -m scripts.test_gateway --url "$GATEWAY_URL"
```

Seeding refuses overwrites. The workflow itself overwrites test intermediate artifacts/PDF, prints each tool's `OK`, and returns the PDF reference. It does not use an LLM. Check MCP `isError`, then parsed JSON's `error` field; an HTTP success alone is insufficient.

## 5. Connect, update, remove

Runtime integration is **pending**: install an IAM-capable MCP transport, supply a trusted Gateway URL, grant Runtime `InvokeGateway`, discover tools (including pagination), filter an allowed tool set, and register them with agents while keeping the client context open. The sibling [integration example](../../studyCoreTools/docs/architecture.md#connecting-studycoreruntime) uses `mcp-proxy-for-aws` and `MCPClient`; neither is wired into this Runtime. Scope trusted job context outside model-generated arguments. A new compatible tool should need a target/schema and agent capability configuration, not a new Runtime deployment solely for a hardcoded name.

For code-only changes: rebuild the affected ZIP and deploy its tool stack. For schema changes: regenerate schemas, test, rebuild, and deploy the Gateway stack too; then rediscover. For removal: first stop clients requesting the tool, remove its target from the managed definition and deploy, then remove the function/role. Do not delete a shared Gateway to remove one tool. [Cleanup](12-costs-and-cleanup.md) covers full teardown.

Sources: [inbound IAM](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-inbound-auth.html), [outbound credentials](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-building-adding-targets-authorization.html), [Lambda schemas and event format](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html).

# 11 — Troubleshooting

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


Start at the failing boundary: credentials → control-plane deployment → Runtime/model → Gateway → Lambda → S3. Use a synthetic request, record region/resource/request ID, and inspect the earliest failure. Repeatedly redeploying does not fix missing application integration.

## Diagnostic commands

From **any directory**, these commands are read-only unless noted:

```sh
aws sts get-caller-identity
aws configure list
aws cloudformation describe-stack-events --stack-name AgentCore-studyCoreRuntime-default
aws bedrock-agentcore-control get-agent-runtime --agent-runtime-id "$RUNTIME_ID"
aws bedrock-agentcore-control get-gateway --gateway-identifier "$GATEWAY_ID"
aws bedrock-agentcore-control list-gateway-targets --gateway-identifier "$GATEWAY_ID"
```

Use only commands for resources already deployed and replace the stack name if your target differs. Success identifies the intended account/region and resource state. For tool deployment failures, use the affected stack name, such as `studycore-dev-gateway`. Inspect `ResourceStatusReason` on the first failed event. Follow [logs](10-observability.md) to inspect application failures.

## Failure reference

| Symptom | Likely cause | Diagnose | Resolve |
| --- | --- | --- | --- |
| `AccessDeniedException` deploying | Deploy identity lacks service operation, PassRole, bootstrap-role access, or is denied by boundary/SCP | STS identity; first CloudFormation failed event; administrator policy review | Grant only the necessary scoped action through approved deployment roles; explicit SCP denies require organization review |
| `AccessDeniedException` invoking Runtime | Caller lacks InvokeAgentRuntime or addresses wrong resource/endpoint | Caller identity, runtime ARN, endpoint, region; policy resource match | Correct caller grant/ARN; do not add document permissions to fix invocation auth |
| Model access denied | Runtime/local identity lacks inference rights, subscription/terms incomplete, or profile destination denied | Inspect actual agent model/default and Bedrock error; run approved small Converse test under relevant identity | Complete access prerequisites; scope profile and destination model grants; verify SCPs |
| Missing Anthropic use case | Selected model requires first-time submission | Open exact model in Bedrock catalog/playground and review access state | Authorized administrator submits requested form; wait for activation, then retry |
| `ResourceNotFoundException` | Wrong ID/account/region, deleted resource, unsupported model/profile, wrong endpoint | Get/list in same region; compare deployment outputs | Use real output identifiers; do not edit an ARN to pretend the resource moved |
| Wrong region / `NoRegionError` | Environment/profile region missing or inconsistent; active default-model path differs from unwired loader | `aws configure list`, region exports, Gateway URL suffix, instantiated model config | Align Ohio deployment variables; explicitly configure model wiring; preserve SSO region |
| Expired SSO credentials | Temporary login expired | STS fails with expired-token/login error | From any directory run `aws sso login --profile "$AWS_PROFILE"`, then STS again |
| SCP denies cross-region inference | One or more routing destinations/actions forbidden | Inspect profile destinations and org policy with administrator | Select an approved model/profile or obtain approved policy changes; local IAM Allow cannot override Deny |
| Gateway 401/403 | Unsigned request, expired credentials, bad signing region/service, wrong inbound auth, missing InvokeGateway | Use repository smoke client; inspect `AWS_IAM` and caller policy | Sign for `bedrock-agentcore` and endpoint region with refreshed credentials; add scoped caller permission |
| Gateway invokes no Lambda | Outbound role/trust or target failure | Target status/reasons, role ARN, absence of Lambda logs | Fix Gateway AssumeRole/InvokeFunction scope and readiness; input auth and target auth are separate |
| Incorrect tool schema | Unsupported schema keyword, wrong required fields, stale generated file, HTTP event envelope | Compare committed schema to models; run Tools schema-consistency tests | Regenerate with `make schemas`, deploy Gateway target, send direct arguments; Lambda enforces omitted constraints |
| Tool absent in discovery | Target not READY, wrong Gateway, pagination ignored, cached list | list-gateway-targets; `--discover-only`; inspect all cursors | Correct target/URL, wait for readiness, refresh discovery; use full prefixed name |
| Tool returns `unauthorized` | Deny mode or job outside configured test allowlist | Lambda environment, example config, test-job arguments | Use approved synthetic job/config; do not add caller-supplied user IDs |
| Tool returns `storage_error` | S3 denial, KMS denial, transient service error, or missing key obscured by no ListBucket | Lambda role, bucket/key/region, encryption; operator metadata inspection | Correct narrow grants/key or transient failure; do not automatically grant broad listing |
| Tool returns `invalid_request` | Extra arguments, path-like ID, wrong enum/type | Compare tool schema and request with chapter 05 | Correct input; retain fail-closed validation |
| `ambiguous_source` | Same slide ID has multiple extensions | List approved input prefix as operator | Give uploads unique IDs; intentionally remove/rename only the duplicate synthetic object |
| PDF rejects content | Runtime returned prose instead of StudyGuide JSON, invalid visuals, impossible layout | Validate against study-guide schema; run local sample | Implement structured composition; correct/bound content and assets |
| Runtime packaging/startup fails | Python/native-wheel mismatch, wrong entrypoint, missing imports, asset access | `agentcore build`, CloudFormation/Runtime logs; compare Python 3.14 and native Linux wheels | Correct dependencies/artifact/permissions; do not deploy a local macOS environment |
| PowerPoint fails hosted | LibreOffice/fonts absent in CodeZip | Converter error; image/PDF test succeeds | Convert before upload or separately approve a container/conversion design |
| Laptop path fails hosted | `files` are local to server, not client | Inspect payload and host filesystem assumptions | Use trusted host files only; implement S3 fetch before remote document jobs |
| Model override ignored | Active agents never call load_model | Read active constructors; inspect actual model config | Wire explicit model configuration into each agent; exports alone cannot fix code |
| Memory/history ignored | Parser and session manager unused | main.invoke only reads prompt/files | Implement trusted session manager/history wiring; do not infer it from provisioned Memory |
| Runtime request times out | Long multi-page model sequence, model throttling, client timeout | Trace/model duration and page count | Bound workload, retry budget and timeout; design asynchronous jobs if needed |
| No traces | Transaction Search skipped, instrumentation/export missing, ingestion delay | Deploy output, instrumentation entrypoint, telemetry role permissions | Complete observability setup and verify a synthetic trace |
| CLI help fails with filesystem EPERM | CLI writes logs under user configuration directory | Error path is `.agentcore/logs/...` | Run under an appropriately permitted local user/environment; not an AWS IAM failure |

For a retryable service failure, use bounded exponential backoff with jitter and an overall deadline. Fixed artifact writes are not exactly-once; retries can create S3 versions. Never retry authentication/validation failures indefinitely. Escalate with sanitized identifiers and error codes, not credentials or document bodies.

Official references: [direct-code troubleshooting](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-code-deploy-common-issues.html), [model access](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html), [Gateway inbound auth](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-inbound-auth.html).

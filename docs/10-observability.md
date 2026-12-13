# 10 — Observability

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Know what is present

CloudWatch collects service metrics and application logs; distributed traces connect spans representing steps in a request. Runtime declares `aws-opentelemetry-distro` as a dependency, but dependency installation alone is not proof that all Strands/tool spans are exported. The tools log tool name, Lambda request ID, and outcome through [shared/logging.py](../../studyCoreTools/shared/logging.py); they intentionally avoid document contents and raw SDK details. Their log groups retain one week and are deleted with tool stacks.

There is no complete Runtime-to-Gateway trace path yet because that application connection is absent. There are no checked-in alarms, custom dashboards, or token-cost attribution per job. Distinguish automatic service metrics from instrumentation still requiring configuration.

## 2. Enable and verify tracing — one-time account configuration

1. In CloudWatch, open Application Signals/APM → Transaction search and enable ingestion of spans as structured logs following [AWS observability setup](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.html). This is an AWS configuration change with telemetry costs.
2. AgentCore CLI deployment attempts to enable Transaction Search when permitted; a skipped setup does not necessarily fail deployment. Review deploy output and account settings rather than assuming tracing is enabled.
3. Inspect the synthesized Runtime entrypoint/instrumentation and execution-role telemetry permissions. Use the ADOT instrumentation procedure for your framework if agent spans are missing. The Python SDK package alone is insufficient evidence.
4. Invoke one synthetic prompt/tool workflow. Open AgentCore Observability or CloudWatch generative AI observability in the same region and inspect the session's trace, duration, errors, model calls, and tool spans that are actually emitted. Allow ingestion delay before diagnosing an empty view.
5. Set deliberate log retention, sampling and access policies. Review whether prompts/responses are captured before enabling richer tracing; educational documents may contain personal data.

## 3. Inspect logs and deployed configuration

From **any directory**, discover the actual log groups rather than guessing generated suffixes:

```sh
aws logs describe-log-groups --log-group-name-prefix /aws/bedrock-agentcore/runtimes/
aws logs describe-log-groups --log-group-name-prefix /aws/lambda/studycore-dev-
```

Success lists existing groups; they may not exist until first execution. Copy a Runtime group name, then:

```sh
export RUNTIME_LOG_GROUP=YOUR_RUNTIME_LOG_GROUP
aws logs tail "$RUNTIME_LOG_GROUP" --since 1h
aws logs tail /aws/lambda/studycore-dev-read-notes --since 1h
```

These are read-only log queries. Use a narrow time range, correlate request/session IDs, and avoid copying private payloads into tickets. A missing Lambda outcome log during a Gateway call suggests the request failed before reaching the handler. A `storage_error` outcome means investigate the Lambda's S3 permissions/object state; Gateway's role does not read the document.

In CloudWatch Logs Insights, select the relevant groups/time range and run this read-only query:

```text
fields @timestamp, @message, @logStream
| sort @timestamp desc
| limit 100
```

Queries incur scan charges. Filter further by known request IDs where possible. Use CloudTrail for control-plane changes and permission investigations; confirm event coverage/data-event configuration rather than assuming every model/tool data-plane action appears in default event history.

## 4. Metrics and alarms

From **any directory**, read currently published metrics:

```sh
aws cloudwatch list-metrics --namespace AWS/Lambda
aws cloudwatch list-metrics --namespace AWS/Bedrock
aws cloudwatch list-metrics --namespace AWS/Bedrock-AgentCore
```

Compare names/dimensions with the console and [Runtime metric reference](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-runtime-metrics.html) and [Gateway metric reference](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-gateway-metrics.html). Metrics can be absent before traffic. Do not invent alarm dimensions or assume all spans emit all metrics.

| Signal | Where to inspect | Operational meaning |
| --- | --- | --- |
| End-to-end latency | Runtime invocation/session metrics and trace | Separates cold start, model time, rendering, and tool waits |
| Model errors/throttling | Bedrock metrics and model spans/errors | Check quota, access, selected model/profile, retry budget |
| Token usage | Bedrock usage metrics and instrumented model spans | Compare input/output usage; per-job accounting needs correlation |
| Lambda errors/duration/throttles | AWS/Lambda and function logs | Find packaging, timeout, concurrency or dependency issues |
| Tool application errors | Structured outcome logs | A returned error dictionary may not increment Lambda `Errors` |
| Gateway auth/target failures | Gateway telemetry/status and caller error | Distinguish inbound principal from outbound execution role |
| Deployment failures | CloudFormation events | Find the first failed resource rather than only rollback symptoms |

Add alarms for sustained errors, throttling, high latency, unexpected spend, and failed job finalization as production work. Propagate a non-sensitive correlation ID through backend, Runtime, Gateway and tools after implementing the integration. Never use document text or access tokens as correlation identifiers.

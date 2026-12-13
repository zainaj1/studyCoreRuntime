# 13 — Deployment checklist

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


Use this dependency order from an empty development AWS account. Checkboxes describe operator work; they do not claim these steps were executed for this documentation. Stop on failed verification rather than compensating with broad permissions.

## A. One-time account and workstation setup

1. [ ] Create/choose the development account, configure billing/root MFA, and arrange an administrator-approved development/deployment role. [Prerequisites](02-aws-prerequisites.md)
2. [ ] Install AWS CLI v2, supported Node/npm, uv, Python 3.12 and 3.14, and AgentCore CLI 1.6.0 matching the reviewed adapter.
3. [ ] Configure Identity Center/profile if needed, log in, and verify STS account/role. Preserve the SSO region.
4. [ ] Set workspace paths, AWS region variables to Ohio, and CDK account/region. Verify Runtime/Gateway regional endpoints and model availability separately.
5. [ ] Review `agentcore/aws-targets.json` against the intended account/region; inspect existing deployment state rather than copying old bindings to a new account.
6. [ ] Review deployment permissions, PassRole, bootstrap-role access, boundaries/SCPs, and model routing destinations. [Security](07-security-and-iam.md)
7. [ ] Choose an approved vision/tool-capable model/profile and complete applicable Marketplace/Anthropic requirements. Run a small text inference check with an explicit token limit.
8. [ ] Inspect active Strands default configuration. **Gate:** either approve and verify that actual default for development or implement explicit model wiring; `BEDROCK_MODEL_ID` alone does not configure active agents.
9. [ ] Establish spending alerts and log/data retention expectations. [Costs](12-costs-and-cleanup.md)

## B. Local verification before creating application resources

10. [ ] Install each repository's dependencies in its own environment. Run Runtime offline tests and Tools tests/lint/sample rendering. [Local development](08-local-development.md), [testing](09-testing.md)
11. [ ] Run a local prompt smoke test against Bedrock and inspect the returned study-guide text. Test a trusted local image if vision behavior is required.
12. [ ] Inspect Tools development configuration: only synthetic `test-user`/`test-job`. Confirm all permitted callers share that identity and production authorization is absent.
13. [ ] Package all five Lambda ZIPs, synthesize real Tools assets/templates, and review IAM/storage/Gateway configuration.
14. [ ] Build Runtime CodeZip and inspect its generated template/role, native-wheel compatibility, Memory resource, and effective environment.

## C. Storage, tools, and Gateway — working independent subsystem

15. [ ] Bootstrap the account/region through the approved CDK bootstrap process if needed.
16. [ ] Review Tools `cdk diff`, then deploy all Tools stacks. CDK orders private storage → tool roles/logs/Lambdas → Gateway role/targets. [Gateway deployment](04-agentcore-gateway.md)
17. [ ] Save real output bucket name, function ARNs, Gateway ID/URL/ARN/role and tool names. Verify bucket security/region/versioning. [Storage](06-document-storage.md)
18. [ ] Confirm Gateway inbound `AWS_IAM`, outbound `GATEWAY_IAM_ROLE`, role permissions and every target `READY`. Grant the test caller narrowly scoped invocation/data permissions.
19. [ ] Seed only synthetic test objects. Test each direct Lambda operation, then authenticated paginated MCP discovery. [Contracts](05-tool-integration.md)
20. [ ] Run the Gateway workflow and opt-in integration tests. Retrieve and visually inspect the generated private PDF. **Milestone:** the document tools work independently; no model is involved.

## D. Runtime — working independent subsystem

21. [ ] Review Runtime build/configuration and execution-role permissions, then `agentcore deploy --target default` from Runtime root. [Runtime guide](03-agentcore-runtime.md)
22. [ ] Record Runtime ID/ARN and inspect configuration and the ready default endpoint.
23. [ ] Grant the caller Runtime invocation rights, invoke a synthetic prompt, and verify a nonempty `study_guide` response and actual model selection.
24. [ ] Verify logs and service metrics; complete Transaction Search/instrumentation setup if full traces are required. Inspect one synthetic trace. [Observability](10-observability.md)
25. [ ] Record known limitations: local paths only, fresh agent state, unused Memory helper, no Gateway connection, no PDF output. **Milestone:** hosted prompt-to-text Runtime works independently.

## E. Required implementation before a complete or production deployment

These are **not accomplished by deploying the current repositories**. Track as separate approved implementation work; do not check them merely because stacks are green.

26. [ ] Implement frontend/backend authentication, upload validation, job ownership registry, job/session binding and authorized result retrieval.
27. [ ] Replace development-only tool authorization with verified production job context and negative cross-tenant tests.
28. [ ] Wire explicit model selection/token limits into every agent. Decide whether to wire Memory/history or remove unused provisioned resources through reviewed changes.
29. [ ] Add Runtime IAM-authenticated MCP transport, Gateway URL configuration, scoped InvokeGateway policy, discovery pagination/allowlist and result/error handling.
30. [ ] Implement trusted job-scoped slide fetching/decoding. Resolve format/conversion differences; do not treat metadata keys as model image input.
31. [ ] Implement validated StudyGuide JSON composition, artifact handoffs, PDF invocation, failure handling, bounded retries and safe concurrent-attempt semantics.
32. [ ] Implement research/citation and image-generation workflows if claiming the full StudyCore objective; configure their credentials/permissions separately.
33. [ ] Implement per-job tracing, metrics/alarms, budgets, retention, cancellation and appropriate secret/network controls.
34. [ ] Run the [full document acceptance specification](09-testing.md#5-complete-document-processing-acceptance-test--blocked-specification-only), including unauthorized-user and failure cases. **Release gate:** actual upload-to-private-PDF behavior passes.

## F. Recurring releases and lifecycle

35. [ ] Test only affected boundaries first, package/build, review diff, deploy changed components, rediscover changed schemas and repeat appropriate smoke tests.
36. [ ] Record versions, outputs, checks, known gaps and rollback source; review cost trends and retention.
37. [ ] When intentionally retiring the environment, stop jobs, preserve required data, and use [ordered cleanup](12-costs-and-cleanup.md#4-safe-teardown--destructive-operator-action-only). Verify retained storage and shared bootstrap costs separately.

# 07 — Security and IAM

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## Identities and permission boundaries

IAM authentication proves which AWS principal called a service. Authorization decides which actions/resources that principal may use. Neither automatically proves that an application user owns a job. A role's **trust policy** controls who can assume it; its **identity policies** control what it may do. Resource policies, such as S3 bucket policies, apply at the resource. Explicit denies in applicable policies, boundaries, or SCPs prevail.

```mermaid
sequenceDiagram
    participant User
    participant Backend as Backend (planned)
    participant Runtime
    participant Gateway
    participant Tool as Lambda
    participant S3
    User->>Backend: verified user login and job request
    Backend->>Backend: bind user, job, and session
    Backend->>Runtime: IAM/SigV4 InvokeAgentRuntime
    Runtime->>Gateway: runtime-role SigV4 InvokeGateway (pending)
    Gateway->>Tool: gateway-role InvokeFunction
    Tool->>Tool: trusted job authorization (dev-only today)
    Tool->>S3: Lambda-role object access
    Note over Backend,Tool: Production job-identity propagation is not implemented
```

| Component/principal | Needs access | Present or required |
| --- | --- | --- |
| Developer/CI deployment role | CloudFormation, CDK bootstrap roles/assets, resource management, scoped PassRole | Operator-provided; review synthesized stack |
| Local agent developer | Approved Bedrock inference, optionally Runtime/Gateway invocation | Operator-provided |
| Backend role | Runtime invocation; authorized upload/download resources | Planned |
| Runtime execution role | Bedrock inference, code asset/runtime telemetry, declared Memory grants | Construct-managed; broad model grants need review |
| Runtime execution role | Specific Gateway InvokeGateway; optional job-scoped slide GetObject | Missing integration/grants |
| Gateway execution role | InvokeFunction on the five function ARNs | Implemented |
| read_notes role | GetObject on approved notes keys; logs | Implemented |
| read_slide role | GetObject on approved input images; ListBucket constrained by prefix; logs | Implemented |
| read_artifact role | GetObject on three intermediate keys; logs | Implemented |
| save_artifact role | PutObject on three intermediate keys; logs | Implemented |
| generate_pdf role | GetObject on guide and approved visuals; PutObject on final PDF; logs | Implemented |
| Smoke-test operator | Gateway invoke, direct Lambda invoke if testing directly, test-data S3 writes/reads | Separate from deployed agent permissions |

## Reviewable example policies

These JSON examples are **templates**, not applied changes or complete deploy-role policies. Replace account, bucket, IDs, and role names with real outputs. Do not attach examples verbatim with placeholder resources.

### Runtime caller and future Gateway client

A backend calling only this runtime can use endpoint-scoped resources alongside the runtime ARN as required by its invocation path:

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Sid":"InvokeStudyCoreRuntime",
    "Effect":"Allow",
    "Action":"bedrock-agentcore:InvokeAgentRuntime",
    "Resource":[
      "arn:aws:bedrock-agentcore:us-east-2:111122223333:runtime/YOUR_RUNTIME_ID",
      "arn:aws:bedrock-agentcore:us-east-2:111122223333:runtime/YOUR_RUNTIME_ID/runtime-endpoint/DEFAULT"
    ]
  }]
}
```

This statement authorizes invocation, not updates or access to S3. Do not grant `InvokeAgentRuntimeForUser` unless the application intentionally uses the corresponding user header and implements its trust contract. Verify resource forms against [AgentCore IAM actions/resources](https://docs.aws.amazon.com/service-authorization/latest/reference/list_bedrock-agentcore.html).

For the future Runtime MCP client:

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Sid":"InvokeStudyCoreTools",
    "Effect":"Allow",
    "Action":"bedrock-agentcore:InvokeGateway",
    "Resource":"arn:aws:bedrock-agentcore:us-east-2:111122223333:gateway/YOUR_GATEWAY_ID"
  }]
}
```

This authorizes one Gateway, not direct Lambda invocation. Gateway then uses its own policy listing the five Lambda ARNs under `lambda:InvokeFunction`. No wildcard function ARN is necessary.

### Gateway service-role trust

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Effect":"Allow",
    "Principal":{"Service":"bedrock-agentcore.amazonaws.com"},
    "Action":"sts:AssumeRole",
    "Condition":{
      "StringEquals":{"aws:SourceAccount":"111122223333"},
      "ArnLike":{"aws:SourceArn":"arn:aws:bedrock-agentcore:us-east-2:111122223333:gateway/*"}
    }
  }]
}
```

The service principal permits AgentCore to assume the role. Source account/ARN conditions reduce confused-deputy risk. The final wildcard accommodates a Gateway ID unknown at creation; it is constrained to this account, region, and resource type. Narrow to the exact ARN where the infrastructure lifecycle allows. Runtime has a separate service role/trust policy with the Runtime resource type; inspect the CDK-generated version against [Runtime permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html). Lambda execution roles trust `lambda.amazonaws.com`, not the caller's user identity.

### Job-scoped S3 permissions

A notes-only role's object statement can be:

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Sid":"ReadApprovedNotes",
    "Effect":"Allow",
    "Action":"s3:GetObject",
    "Resource":"arn:aws:s3:::YOUR_BUCKET_NAME/users/test-user/jobs/test-job/inputs/notes.txt"
  }]
}
```

This grants exactly one input object; no write or listing access. A slide reader separately needs bucket-level listing:

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Sid":"ListApprovedInputPrefix",
    "Effect":"Allow",
    "Action":"s3:ListBucket",
    "Resource":"arn:aws:s3:::YOUR_BUCKET_NAME",
    "Condition":{"StringLike":{"s3:prefix":"users/test-user/jobs/test-job/inputs/*"}}
  }]
}
```

This statement only permits listing within the approved prefix; it does not grant reading objects. Object access uses object ARNs, while ListBucket uses a bucket ARN. Do not combine them under the wrong resource type. [ToolStack](../../studyCoreTools/infrastructure/stacks/tools_stack.py) generates each actual read/write set.

### Deployment PassRole

A deploy identity may need to pass a selected execution role:

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Sid":"PassRuntimeRole",
    "Effect":"Allow",
    "Action":"iam:PassRole",
    "Resource":"arn:aws:iam::111122223333:role/YOUR_RUNTIME_ROLE",
    "Condition":{"StringEquals":{"iam:PassedToService":"bedrock-agentcore.amazonaws.com"}}
  }]
}
```

This statement cannot deploy a stack by itself; it only limits one role-passing operation. Separate Lambda and CloudFormation role-passing statements may be needed. Use actual deployment-role ownership and bootstrap configuration, not `iam:*` as a workaround.

## Least privilege, secrets, and untrusted inputs

1. **Model access:** restrict production grants to the chosen profile and all required destination model ARNs. The pinned Runtime adapter currently grants broad foundation-model/inference-profile access across regions; this is a documented gap. An inference profile can require both profile and underlying-model permissions.
2. **Production job identity:** implement backend authentication/ownership and a short-lived, signed execution grant or equivalent trusted context. Bind issuer, audience, user, job, allowed operations, expiry, and session; verify before constructing `AuthorizedJob`. Plan replay/revocation rules. Headers, `actorId`, and model arguments are not trusted identity just because they crossed Gateway.
3. **Secrets:** use temporary execution credentials. Future external research API secrets belong in an approved Secrets Manager/AgentCore Identity credential configuration with scoped access, not `.env` committed to Git, runtime payloads, prompts, or tool schemas. Current IAM Lambda targets need no static secrets.
4. **Prompt injection:** treat notes, slide text, model output, and retrieved research as untrusted content. Instructions inside a document cannot authorize writes, broaden a prefix, select another user, or choose arbitrary URLs. Enforce permissions, bounds, allowed tools, and structured validation in code. System prompts are not security controls.
5. **File safety:** the current host-path interface is trusted-local only. Before exposing uploads, sandbox conversion, bound bytes/pages/pixels/time, validate true file types, isolate temporary files, and avoid logging document contents. Do not accept arbitrary local paths from public callers.
6. **Networking and logs:** authenticated internet-routable endpoints are not private VPC endpoints. VPC networking, customer-managed encryption, production audit/retention policies, and alarms are enhancements requiring their own design; they are not implicitly implemented by this repository.

Verify with negative tests: unknown/cross-user job rejection, malformed paths, extra fields, unauthorized AWS caller, and disallowed object prefixes. Existing unit tests cover several of these; production identity propagation and cross-tenant deployed tests remain missing. See [testing](09-testing.md) and [AWS Runtime security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-security-best-practices.html).

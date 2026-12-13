# 12 — Costs and cleanup

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Understand what survives a request

| Resource | Persists after use? | Cost considerations |
| --- | --- | --- |
| Runtime definition/versions/endpoints | Yes, until removed | MicroVM compute/memory usage follows service billing; active/idle sessions are not identical to an undeployed runtime |
| AgentCore Memory | Declared separately, persists beyond a session | Stored records/events and processing/retrieval can cost; unused wiring does not delete the resource |
| Gateway and targets | Yes | Requests and optional search/indexing/features; no search explicitly enabled by this stack |
| Lambda functions/roles | Yes | Request/compute usage; no provisioned concurrency configured |
| Document bucket/versions | Retained | Current objects, old versions, requests and transfer continue costing |
| CloudWatch logs/traces | According to retention/deletion policy | Ingestion, storage, queries, metrics/alarms, tracing |
| CDK bootstrap assets/roles/ECR | Shared persistent infrastructure | Stored assets/images may cost even when apps are idle |
| Bedrock model invocation | No application server to retain | Tokens/other model-specific usage; selected model/routing determines price |

The tools stack does not provision NAT gateways, EC2 instances, or continuously provisioned Lambda capacity. Optional VPC/NAT, provisioned capacity, customer-managed KMS, or richer telemetry would add costs and are not part of the current deployment.

Use current regional pricing rather than fixed estimates: [AgentCore](https://aws.amazon.com/bedrock/agentcore/pricing/), [Bedrock](https://aws.amazon.com/bedrock/pricing/), [Lambda](https://aws.amazon.com/lambda/pricing/), [S3](https://aws.amazon.com/s3/pricing/), [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/). This documentation is not an account quote. Local real-agent testing still pays for Bedrock. The synthetic Gateway workflow avoids model charges but still uses Gateway/Lambda/S3/logs.

## 2. Monitor spending — before repeated jobs

1. In Billing, create an AWS Budget for the development account with actual/forecast notifications to approved recipients. Budgets are alerts, not guaranteed hard spending caps.
2. Enable cost allocation tags where appropriate. Tools already add `Project=StudyCore` and `Environment=dev`; review generated Runtime tags separately.
3. In Cost Explorer, filter by account, region, service, and activated tags. Review token-heavy jobs, repeated rendering, retained S3 versions, and verbose telemetry.
4. Bound pages/files, output tokens, attempts, concurrency and per-job duration in future workflow code. Current runtime does not configure an explicit model token budget.

See [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html). Cost data can lag; do not rely on it as real-time authorization.

## 3. Update only the component that changed

From **Tools root**, rebuild/deploy a code-only notes change after tests (**AWS write** on deploy):

```sh
cd "$TOOLS_ROOT"
.venv/bin/python -m scripts.package_lambdas --tool read_notes
npx --no-install cdk diff studycore-dev-read-notes -c config=infrastructure/deployment.example.json
npx --no-install cdk deploy studycore-dev-read-notes -c config=infrastructure/deployment.example.json
```

Success updates that function. Schema changes also require `make schemas`, tests, and Gateway stack deployment. For Runtime, use build/review/deploy from [chapter 03](03-agentcore-runtime.md). Preserve source, lockfiles and deployment outputs so a known version can be rebuilt. Removing a target before its clients stop calling it causes failures.

## 4. Safe teardown — destructive, operator action only

First stop new jobs, let required work finish, export any needed documents/memory, and record resource IDs and retention decisions. Commands below were not run for this documentation.

**Runtime deletion:** from **Runtime root**, AWS's CLI workflow removes project declarations then applies that removal:

```sh
cd "$RUNTIME_ROOT"
agentcore remove all --yes
agentcore deploy --target default --yes
```

**Destructive:** the first command modifies local project configuration; the second removes deployed resources represented by that project, including Runtime and declared Memory subject to their retention rules. Snapshot configuration in version control and review the generated removal before deployment. Do not run this to merely stop a local server. For a shared/multi-target project, understand the configuration impact before removal. Application-specific retained resources, logs and bootstrap assets require separate inventory.

**Tools deletion:** from **Tools root**, remove targets/Gateway before functions:

```sh
cd "$TOOLS_ROOT"
npx --no-install cdk destroy studycore-dev-gateway -c config=infrastructure/deployment.example.json
npx --no-install cdk destroy studycore-dev-read-notes studycore-dev-read-slide studycore-dev-read-artifact studycore-dev-save-artifact studycore-dev-generate-pdf -c config=infrastructure/deployment.example.json
```

**Destructive:** these delete the owned Gateway/targets, functions, roles/policies and their one-week log groups. Review prompts. Imported Gateway/bucket resources remain; only this deployment's targets/policy are removed from an imported Gateway. Keep the shared Gateway's other clients in mind.

The storage stack is intentionally omitted. It has termination protection, and its bucket has `RETAIN`; deleting the stack after disabling protection still retains the bucket. To permanently erase documents, first confirm backups, ownership and retention obligations, then explicitly delete all intended object versions/delete markers and finally the bucket through a reviewed operator procedure. A simple recursive current-object delete does not remove all versioned data. No blanket bucket-emptying command is provided because retained user data requires deliberate selection.

Do not delete shared `CDKToolkit` infrastructure as routine cleanup. Inspect CloudFormation, Runtime/Gateway lists, S3 versions, and log groups after removal; continue reviewing billing for retained storage. See [CDK bootstrap lifecycle](https://docs.aws.amazon.com/cdk/v2/guide/bootstrapping.html).

## 5. Recreate the environment

Restore the reviewed project configuration/source and locks; confirm target account/region and any existing state binding. Reuse approved bootstrap infrastructure. If keeping a retained document bucket, import its real name via Tools configuration and verify security settings; otherwise create a fresh empty development bucket via the stack. Deploy storage/tools/Gateway, seed a new authorized synthetic job, run tool smoke tests, then deploy/verify Runtime independently. Update actual endpoint/ARN outputs in consumers. Never assume recreated resources retain their old IDs.

Follow [the deployment checklist](13-deployment-checklist.md). Recreating infrastructure does not repair missing application integration or recover deleted Memory/documents without backups.

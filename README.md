# StudyCore Runtime

StudyCore is intended to turn notes and lecture slides into a researched, illustrated study guide. This repository currently runs a Strands orchestrator with intake and composition agents on Amazon Bedrock AgentCore Runtime. It returns study-guide **text**. The sibling `studyCoreTools` repository implements five document tools and their Gateway, Lambda, and S3 infrastructure.

**Runtime now uses Gateway for artifact composition, review, and PDF generation, but does not yet implement uploads or direct S3 fetching.** The model loader and memory helper are not wired into active agents. Frontend/backend, research, visual generation, and production job authorization are not present in this workspace. Start with the [implementation inventory and gaps](docs/01-architecture.md#implementation-inventory-and-gaps).

```mermaid
flowchart LR
    Caller --> Runtime[AgentCore Runtime: main.invoke]
    Runtime --> Agents[Strands intake and composition]
    Agents --> Bedrock[Amazon Bedrock]
    Agents --> Gateway[AgentCore Gateway]
    Gateway --> Lambda[Five studyCoreTools Lambdas]
    Lambda --> S3[(Private job documents)]
```

## Invoke the deployed runtime

From this repository, with your deployment AWS credentials active:

```sh
agentcore invoke --runtime agent --target default --region us-east-2 \
  --payload '{"prompt":"Create a short study guide about cell membranes."}'
```

See [invoking the deployed agent](docs/03-agentcore-runtime.md#6-invoke-the-deployed-agent)
for job/PDF payloads, response files, the AWS CLI alternative, and permission troubleshooting.

## Recommended reading order

Follow chapters 00–07 for concepts and setup, 08–11 for development and operation, and 12–13 for lifecycle and the consolidated deployment order.

| Chapter | Purpose |
| --- | --- |
| [00 Getting started](docs/00-getting-started.md) | Scope, conventions, and safe first run |
| [01 Architecture](docs/01-architecture.md) | Current behavior, intended workflow, and gaps |
| [02 AWS prerequisites](docs/02-aws-prerequisites.md) | Accounts, credentials, region, CLI, models |
| [03 AgentCore Runtime](docs/03-agentcore-runtime.md) | Entry point, packaging, deployment, sessions |
| [04 AgentCore Gateway](docs/04-agentcore-gateway.md) | IAM authentication, targets, console and CDK setup |
| [05 Tool integration](docs/05-tool-integration.md) | Five real contracts and integration examples |
| [06 Document storage](docs/06-document-storage.md) | Private S3 layout and job isolation |
| [07 Security and IAM](docs/07-security-and-iam.md) | Trust boundaries, roles, policy examples |
| [08 Local development](docs/08-local-development.md) | Independent development and mocks |
| [09 Testing](docs/09-testing.md) | Offline tests and deployed smoke checks |
| [10 Observability](docs/10-observability.md) | Logs, metrics, traces, and remaining instrumentation |
| [11 Troubleshooting](docs/11-troubleshooting.md) | Diagnose and resolve failures by layer |
| [12 Costs and cleanup](docs/12-costs-and-cleanup.md) | Persistent resources, spending, teardown |
| [13 Deployment checklist](docs/13-deployment-checklist.md) | Ordered setup and acceptance gates |

## Source and verification

Reviewed on **2026-12-10**, against the checked-in implementation, installed AgentCore CLI **1.6.0**, and linked official AWS documentation. The CLI reports 1.7.0 available; an upgrade was not performed. Instructions distinguish verified interfaces from steps requiring account-specific validation. No AWS resources were deployed and no account permissions were changed for this documentation.

The [AWS CLI workflow](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-cli.html) matches this repository's `agentcore/agentcore.json` project. Do not mix it with older Python starter-toolkit `configure`/`launch` tutorials. Existing [agent notes](app/agent/README.md) contain historical template sections: the code and this documentation take precedence where those sections describe unwired memory or message-history behavior.

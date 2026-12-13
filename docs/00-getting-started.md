# 00 — Getting started

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## What you can build today

1. A local or hosted agent that receives a text prompt, optionally analyzes files already on its host, and returns `{"study_guide":"..."}`.
2. A separate private document tool service: five Lambda functions behind an IAM-authenticated Gateway, backed by S3.
3. A synthetic tool workflow that reads notes/slides, saves artifacts, and generates a PDF without an LLM.

You cannot yet run a real frontend upload through Runtime to a PDF. The missing connections are tracked in [Architecture](01-architecture.md#implementation-inventory-and-gaps). Deployment success is not proof of product completeness.

## Conventions for all chapters

Commands use a POSIX shell (macOS/Linux) and explicitly identify their working directory. The repositories are siblings:

```text
StudyCore/
  studyCoreRuntime/
  studyCoreTools/
```

From the `StudyCore/` directory, set these paths once per terminal:

```sh
export STUDYCORE_WORKSPACE="$PWD"
export RUNTIME_ROOT="$STUDYCORE_WORKSPACE/studyCoreRuntime"
export TOOLS_ROOT="$STUDYCORE_WORKSPACE/studyCoreTools"
test -f "$RUNTIME_ROOT/app/agent/main.py"
test -f "$TOOLS_ROOT/infrastructure/app.py"
```

Both `test` commands succeed silently; otherwise correct the workspace path before continuing. Subsequent `cd` commands use these variables. They are shell conveniences, not application settings.

Use `us-east-2` (Ohio), stage `dev`, synthetic user `test-user`, and job `test-job`. Replace `YOUR_EXISTING_PROFILE`, `YOUR_APPROVED_MODEL_OR_PROFILE_ID`, and deployment-output placeholders before running commands. `111122223333` is an example account in policy JSON, never a deployment destination. Do not copy the repository's existing target account into a different account.

**One-time:** prerequisites, model access, bootstrap, infrastructure. **Recurring:** activate credentials, tests, package/build, review changes, deploy, smoke test. Commands marked **AWS write** create/update resources or data and can incur charges. They are instructions for the operator; preparing these documents did not execute them.

## First learning milestone

1. Complete [prerequisites](02-aws-prerequisites.md), including model/default-model checks.
2. Follow [local development](08-local-development.md) to install dependencies and run offline tests.
3. Run `agentcore dev` from Runtime root and the documented local HTTP request. Success is a JSON `study_guide` string. This invokes Bedrock and is billable even though the server is local.
4. Stop the local server with Ctrl+C. Follow [Gateway](04-agentcore-gateway.md) for the independent tool deployment.
5. Use the [checklist](13-deployment-checklist.md) to record each deployment gate.

If a command fails, stop at that layer and use [Troubleshooting](11-troubleshooting.md). In particular, do not broaden IAM policies to compensate for a wrong region, incorrect tool arguments, or an unimplemented runtime feature.

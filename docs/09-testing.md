# 09 — Testing

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## Test layers and what they prove

| Layer | Requires AWS? | Evidence |
| --- | --- | --- |
| Runtime unit tests | No | File decoding, structured intake, mocked entrypoint, helper region configuration |
| Tools unit tests | No | Validation, authorization, storage bounds/errors, PDF rendering, schema/CDK assertions |
| Package/build | No deployment; may download dependencies | Linux asset assembly and template generation |
| Local real agents | Yes, Bedrock | Selected/default model behavior with developer credentials |
| Direct deployed Lambda | Yes | Handler packaging, execution role, S3 |
| Gateway smoke workflow | Yes | IAM signing, discovery, target serialization, five tools |
| Hosted Runtime prompt | Yes | Runtime package/role/model invocation |
| Complete uploaded-document job | Not available yet | Requires missing Runtime/backend integration |

## 1. Offline tests — recurring

From **`app/agent`**:

```sh
cd "$RUNTIME_ROOT/app/agent"
.venv/bin/python -m unittest discover -s tests -v
```

Success ends in `OK`. The suite performs real image/PDF decoding, mocks model calls and LibreOffice subprocesses, and tests model/memory helpers independently. Passing helper tests does not mean the main application uses those helpers.

From **Tools root**:

```sh
cd "$TOOLS_ROOT"
make test
make lint
make sample
```

Success includes passing unit tests; AWS integration tests skip by default. Tests include unauthorized job/path rejection, size bounds, round trips, renderer behavior, schema generation consistency, and IAM assertions. CDK unit tests inject test-only Lambda code; they do not validate deployed ZIPs. Inspect the sample PDF visually as well as checking tests.

## 2. Validate real artifacts before deployment

From **Tools root**, `make package` then `npx --no-install cdk synth '*' --strict -c config=infrastructure/deployment.example.json` builds real ZIPs and templates. From **Runtime root**, `agentcore build` packages/synthesizes Runtime. Success proves build-time compatibility only; Linux loading and live service behavior still require deployed checks.

## 3. AWS integration — explicit opt-in, synthetic data only

Deploy Tools and seed the job using [Gateway instructions](04-agentcore-gateway.md). Export actual outputs from **Tools root**:

```sh
cd "$TOOLS_ROOT"
export TEST_BUCKET="$DOCUMENT_BUCKET"
export TEST_JOB_ID=test-job
export TEST_READ_NOTES_FUNCTION=studycore-dev-read-notes
export TEST_GATEWAY_URL="$GATEWAY_URL"
RUN_AWS_INTEGRATION=1 .venv/bin/pytest tests/integration -q
```

This invokes real Lambda/Gateway/S3, writes artifacts/PDF, and incurs charges. Success validates a notes call plus the Gateway workflow and PDF metadata. The test does not clean up data. The caller needs the [test-operator permissions](07-security-and-iam.md), including direct Lambda invocation and S3 PDF inspection. Keep the test identity/job dedicated and never substitute a real user's job.

For diagnosis, use the individual [tool invocations](05-tool-integration.md), then `scripts.test_gateway --discover-only`, then the full smoke workflow. This separates a Lambda failure from a Gateway failure.

## 4. Hosted Runtime smoke test

Use [Runtime invocation](03-agentcore-runtime.md#6-invoke-the-deployed-agent). Expect a nonempty `study_guide` string. Inspect logs to verify the actual model, region, and intended specialist behavior. A successful answer does not prove `BEDROCK_MODEL_ID` was honored: the loader remains unwired. Do not claim multi-turn memory or PDF integration from this test.

## 5. Complete document-processing acceptance test — blocked, specification only

After implementing the [gaps](01-architecture.md#implementation-inventory-and-gaps), add a test that:

1. Authenticates a synthetic user, creates a job, and uploads notes plus a uniquely named slide through the backend's authorized flow.
2. Invokes Runtime with backend-bound job/session context; verifies no caller-controlled path/user override is possible.
3. Confirms extraction references the uploaded slide pixels, intermediate JSON is saved, and any researched additions have verifiable sources.
4. Validates the composed `StudyGuide`, runs `generate_pdf`, and checks the final private S3 object and rendered content.
5. Downloads through the authorized backend; rejects another user, an expired grant, wrong job, and arbitrary-key access.
6. Exercises transient retries, duplicate requests, model failure, cancellation, and concurrent attempts without mixing jobs or silently marking failures complete.

No command for this full application flow exists today. The tool smoke workflow is the available storage-to-PDF demonstration, not a substitute for this acceptance test.

## Documentation verification record

This documentation was checked against source, schemas, existing scripts, CLI 1.6.0 help and current linked AWS references on 2026-12-10. No AWS deployment, model inference, integration test, or destructive cleanup was executed for the documentation task. Account-specific role grants, model availability, regional quotas, and full production behavior remain operator checks. Local validation: Runtime unit tests **28 passed**; Tools tests **69 passed, 1 AWS integration test skipped**. The initial Tools run hit a sandbox restriction on the existing jsii cache; the permitted rerun passed. A documentation checker verified 15 files, local links/anchors, fenced JSON, and shell syntax. An additional offline check confirmed 22 AWS API command names against installed service models, and deployment/invocation/removal flags were checked with CLI help. These checks do not execute deployment snippets. Runtime tests used the existing Python 3.15 environment; Tools used Python 3.12. Python 3.14 hosted compatibility still requires the documented build and deployment checks. Existing historical tool verification is in [verification.md](../../studyCoreTools/docs/verification.md).

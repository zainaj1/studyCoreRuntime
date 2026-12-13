# 08 — Local development

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Install independent environments

After [prerequisites](02-aws-prerequisites.md), from **Runtime root**:

```sh
cd "$RUNTIME_ROOT/app/agent"
uv sync --python 3.14
.venv/bin/python -c 'import bedrock_agentcore, strands, PIL, pypdfium2; print("Runtime imports OK")'
cd "$RUNTIME_ROOT/agentcore/cdk"
npm ci
npm run build
```

`uv sync` installs the SDK and application dependencies; inspect any lockfile change it makes. `npm ci` installs the committed dependency resolution; `npm run build` type-checks/compiles the CDK app. Expect successful imports and TypeScript compilation. This is local installation, not AWS deployment. For frozen reproducibility once a compatible lock exists, use `uv sync --frozen --python 3.14`.

From **Tools root**:

```sh
cd "$TOOLS_ROOT"
uv sync --frozen --all-extras
npm ci
make test
make lint
make sample
```

Success: offline tests/lint pass and `build/sample-study-guide.pdf` is created. Sample rendering demonstrates the deterministic layout without Bedrock or AWS. Do not use one repository's virtual environment for the other: Tools constrains Python to 3.12 and has different dependencies.

## 2. Run the agent or one specialist

From **Runtime root**, `agentcore dev --agent agent` starts the local server; see the [HTTP request](03-agentcore-runtime.md#4-local-test--recurring). The server is local but its real model calls use AWS credentials and incur inference charges. Do not expose the development listener to untrusted networks.

From **`app/agent`**, after verifying the default model, invoke individual specialists (billable):

```sh
cd "$RUNTIME_ROOT/app/agent"
.venv/bin/python -c 'from studycore_runtime.agents.intakes_agent import analyze_slide; print(analyze_slide("/path/to/slide.png").model_dump_json())'
.venv/bin/python -c 'from studycore_runtime.agents.composition_agent import compose_notes; print(compose_notes("Cells have membranes."))'
```

Expected outputs: extraction JSON with `concepts`, `knowledge_gaps`, `suggested_visuals`, and then study-note text. For a trusted local slide, call `analyze_slide` with an existing path; [visual-file notes](../app/agent/README.md#visual-source-files) describe formats/limits. Install LibreOffice and fonts only if testing PowerPoint; mocked conversion tests do not establish real rendering fidelity.

## 3. Mock the agent boundary without a model

From **`app/agent`**, this executable example makes no inference call:

```sh
.venv/bin/python - <<'PYTHON'
from unittest.mock import Mock, patch
from studycore_runtime.runtime import invoke
with patch("studycore_runtime.runtime.create_orchestrator", return_value=Mock(return_value="Fixture guide")):
    assert invoke({"prompt": "Synthetic notes"}) == {"study_guide": "Fixture guide"}
print("Mocked entrypoint OK")
PYTHON
```

This verifies entrypoint response handling, not tool ordering or model quality. To test intake structured output, follow [test_visual_intake.py](../app/agent/tests/test_visual_intake.py): patch `agents.intakes_agent.Agent` to return an object whose `structured_output` is `ExtractedContent`. To mock file/tool work, patch `main.analyze_slide` and assert the extraction reaches the orchestrator. Patch symbols where the consuming module imports them.

Tools services accept `Dependencies` with injected storage/authorization. Follow [tests/conftest.py](../../studyCoreTools/tests/conftest.py) and [test_tools.py](../../studyCoreTools/tests/unit/test_tools.py) for an in-memory store and approved fixture owner. Storage tests use botocore Stubber to validate request shapes/errors without live S3. Future Runtime MCP mocks should test paginated discovery, tool errors, and job-context isolation; they do not exist yet.

## 4. Iterate at the smallest boundary

Prompt/loader changes: run Runtime tests and local calls. Renderer changes: run Tools tests and `make sample`. Handler changes: run unit tests, package only that Lambda, deploy its stack when ready. Gateway schema changes: regenerate schemas and deploy target configuration as well. Infrastructure changes: synthesize, review diff, then deploy intentionally. A local unit test does not require rebuilding all AWS resources.

Keep `.env.local`, temporary credentials, generated PDFs with private data, and deployment logs out of commits. The project root's `.gitignore` documents generated-state handling. Do not assume template claims about `.env` or `LOCAL_DEV` imply the current Python code reads them.

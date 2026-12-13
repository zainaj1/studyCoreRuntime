# 05 — Tool integration

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


The sibling repository is available and implements all five requested tools. This chapter describes actual contracts, not speculative APIs. Each [handler](../../studyCoreTools/tools/read_notes/handler.py) delegates to [shared.handle](../../studyCoreTools/shared/handler.py): validate direct JSON arguments, authorize `job_id`, execute a service with injected dependencies, bound response size, and return JSON. There is no `statusCode`/`body` envelope.

## Shared schema and deployment rules

1. Use the committed `tools/<name>/schema.json` as the Gateway tool definition. Its name, description, inputSchema and outputSchema are consumed by [GatewayStack](../../studyCoreTools/infrastructure/stacks/gateway_stack.py), one inline definition per Lambda target.
2. All inputs are objects with required string `job_id`. `source_id` and `job_id` match `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`; unknown fields are rejected. No input accepts a user ID, bucket, raw key, URL, or path.
3. `artifact_type` accepts exactly `extracted`, `research`, or `study_guide`. `save_artifact.content` is a JSON object. Full rules come from [Pydantic models](../../studyCoreTools/shared/models.py); the Gateway schema subset cannot encode every constraint, so Lambda enforces them.
4. Each target uses `GATEWAY_IAM_ROLE` and the matching function ARN. Functions use Python 3.12/x86_64, independent ZIPs/roles/log groups. Most have 256 MB and 30-second timeouts; PDF has 1024 MB and 90 seconds.
5. Discover actual prefixed names, not just short names. MCP calls use the discovered `name` and the same `arguments` objects shown below. The existing smoke client performs this mapping; Runtime does not yet do so.

The examples use synthetic `test-user`/`test-job`. Response sizes/content are illustrative, not recorded live responses. `size_bytes` is computed from actual serialized content and varies.

## read_notes

**Purpose:** return bounded UTF-8 text from the fixed notes key. **Schema:** [read_notes/schema.json](../../studyCoreTools/tools/read_notes/schema.json), required `job_id`; output fields `job_id`, `artifact_key`, `source_id`, `content`, `content_type` (or `error`). **Permissions:** `s3:GetObject` only on approved jobs' `inputs/notes.txt`, plus log writes. No listing or writes.

From **Tools root**, after seeding, independently invoke its Lambda:

```sh
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-read-notes --arguments '{"job_id":"test-job"}'
```

Example result:

```json
{"job_id":"test-job","source_id":"notes","content":"Cells are the basic units of life.","content_type":"text/plain","artifact_key":"users/test-user/jobs/test-job/inputs/notes.txt"}
```

Missing objects yield `not_found` when S3 exposes that distinction, otherwise `storage_error`; invalid UTF-8/content or oversized responses fail explicitly. See [service](../../studyCoreTools/tools/read_notes/service.py).

## read_slide

**Purpose:** find one PNG/JPEG slide and return metadata/reference, **not pixels or extracted text**. **Schema:** [read_slide/schema.json](../../studyCoreTools/tools/read_slide/schema.json), required `job_id`, `source_id`; output `job_id`, `source_id`, `content_type`, `size_bytes`, `artifact_key` (or `error`). **Permissions:** scoped `s3:ListBucket` for inputs and `s3:GetObject` on permitted image extensions (also authorizes metadata/HEAD access).

From **Tools root**:

```sh
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-read-slide --arguments '{"job_id":"test-job","source_id":"slide-01"}'
```

```json
{"job_id":"test-job","source_id":"slide-01","content_type":"image/png","size_bytes":1024,"artifact_key":"users/test-user/jobs/test-job/inputs/slide-01.png"}
```

`ambiguous_source` means multiple matching extensions; fix the upload inventory. Missing, oversized, or incorrect MIME metadata fails. The [service](../../studyCoreTools/tools/read_slide/service.py) does not validate actual pixels. Runtime needs a trusted, job-scoped fetch and decoding path before attaching image bytes to its model. A key string alone cannot enable vision. Tool slides exclude GIF, WebP, PDF, and PowerPoint even though the local Runtime loader supports them.

## read_artifact

**Purpose:** read a fixed intermediate JSON object. **Schema:** [read_artifact/schema.json](../../studyCoreTools/tools/read_artifact/schema.json), required `job_id`, `artifact_type`; output `job_id`, `artifact_type`, `content`, `artifact_key` (or `error`). **Permissions:** `s3:GetObject` on the three intermediate filenames only.

From **Tools root**:

```sh
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-read-artifact --arguments '{"job_id":"test-job","artifact_type":"extracted"}'
```

```json
{"job_id":"test-job","artifact_type":"extracted","content":{"concepts":[],"knowledge_gaps":[],"suggested_visuals":[]},"artifact_key":"users/test-user/jobs/test-job/intermediate/extracted.json"}
```

Invalid JSON, non-object content, missing storage, and size limits return errors. This reads stored JSON; it does not redo extraction. See [service](../../studyCoreTools/tools/read_artifact/service.py).

## save_artifact

**Purpose:** save canonical JSON at one of three fixed intermediate keys. **Schema:** [save_artifact/schema.json](../../studyCoreTools/tools/save_artifact/schema.json), required `job_id`, `artifact_type`, `content`; output `job_id`, `artifact_type`, `status`, `artifact_key`, `size_bytes` (or `error`). **Permissions:** `s3:PutObject` on those three keys only. It cannot write inputs, arbitrary images, or the final PDF.

From **Tools root** (**AWS data write**):

```sh
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-save-artifact --arguments '{"job_id":"test-job","artifact_type":"research","content":{"topics":[],"findings":[],"sources":[]}}'
```

```json
{"job_id":"test-job","artifact_type":"research","status":"saved","artifact_key":"users/test-user/jobs/test-job/intermediate/research.json","size_bytes":40}
```

Extracted/research content must be JSON objects; their domain schema is owned by Runtime. Study-guide content is validated against `StudyGuide`. Oversized/invalid content fails before writing. Repeating the same save yields the same current bytes but may create another S3 version; simultaneous writers are last-writer-wins. See [service](../../studyCoreTools/tools/save_artifact/service.py).

## generate_pdf

**Purpose:** read validated study-guide JSON, render via ReportLab, and save a private PDF. **Schema:** [generate_pdf/schema.json](../../studyCoreTools/tools/generate_pdf/schema.json), required `job_id`; output `job_id`, `status`, `artifact_key`, `content_type`, `size_bytes` (or `error`). **Permissions:** read `intermediate/study-guide.json`, approved PNG/JPEG images under inputs and outputs/visuals, write `outputs/study-guide.pdf`, plus logs.

From **Tools root**, first save the required structured guide, then render (**AWS data writes**):

```sh
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-save-artifact --arguments '{"job_id":"test-job","artifact_type":"study_guide","content":{"title":"Cells","sections":[{"heading":"Overview","paragraphs":["Cells are the basic units of life."]}]}}'
.venv/bin/python -m scripts.invoke_tool --function studycore-dev-generate-pdf --arguments '{"job_id":"test-job"}'
```

```json
{"job_id":"test-job","status":"generated","artifact_key":"users/test-user/jobs/test-job/outputs/study-guide.pdf","content_type":"application/pdf","size_bytes":2048}
```

Missing guide/images, invalid guide shape, bad image bytes, size limits, and impossible layout fail. It does not accept raw Markdown or generate new diagrams. [Study-guide schema](../../studyCoreTools/docs/study_guide.schema.json) defines sections, tables, concepts, references and bounded image references; [renderer](../../studyCoreTools/tools/generate_pdf/renderer.py) escapes text and rejects arbitrary external fetches. Latin-font typography is implemented; full multilingual glyph coverage and LaTeX are not guaranteed.

## Errors and independent testing

All tools use this application-level error form:

```json
{"error":{"code":"unauthorized","message":"This job is not authorized","retryable":false}}
```

Codes include `invalid_request`, `unauthorized`, `not_found`, `invalid_content`, `size_limit`, `ambiguous_source`, `storage_error`, and `internal_error`. Check errors even after successful HTTP/MCP transport. Retry only bounded transient errors marked retryable; do not retry invalid arguments/authorization unchanged. Do not expose raw SDK errors or document content in logs. Defaults are 200,000 bytes per serialized response, 150,000 per artifact, 5,000,000 per image, and 10,000,000 per PDF.

The direct commands above bypass Gateway, proving handler/IAM/storage behavior only. [Gateway smoke testing](04-agentcore-gateway.md#4-discover-and-test-without-runtime) proves discovery and target serialization. [Unit tests](09-testing.md) inject authorizers/storage without AWS. Direct Lambda test callers need `lambda:InvokeFunction`; the deployed Runtime should use `InvokeGateway` instead.

## Add a tool in the future

1. Implement request/response models, thin handler, and dependency-injected service; reject arbitrary paths/URLs and authorize jobs before storage.
2. Add the tool to schema generation, packaging, the infrastructure app's tool list, and its least-privilege permission branch. These lists are explicit today; adding a directory alone does nothing.
3. Generate `schema.json`, add meaningful schema/security/service tests, package, synthesize and review. Use a clear description so the model knows when and when not to call it.
4. Deploy the function and target, verify direct invocation then MCP discovery/call, and update the agent's allowed capabilities/workflow if needed.
5. Once Runtime uses dynamic discovery, compatible added tools need no hardcoded transport change. Semantic workflow changes, new credentials, or new output types still require deliberate Runtime changes.

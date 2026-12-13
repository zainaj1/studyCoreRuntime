# 06 — Document storage

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Create private storage through the tools stack

The [StorageStack](../../studyCoreTools/infrastructure/stacks/storage_stack.py) in the [Gateway deployment sequence](04-agentcore-gateway.md) creates the document bucket. Do not separately create a bucket with the literal name `studycore-documents`: S3 bucket names are globally unique, and CDK generates the actual name. Use the `BucketName` output as `DOCUMENT_BUCKET` in shell commands.

The stack enables all S3 public-access blocks, SSE-S3 encryption, HTTPS-only access, versioning, and retention on deletion. The storage stack itself has termination protection. It sets a seven-day current/noncurrent expiration rule **only** for objects tagged `studycore-temporary=true` under `users/`; tools never apply that tag, so artifacts do not automatically expire.

An `existing_bucket_name` in Tools deployment configuration imports storage instead. Importing does not remediate its settings. Verify encryption, public access, TLS policy, versioning, region, and retention yourself. SSE-KMS imports additionally need explicit key permissions for each reader/writer and a compatible KMS key policy; the current MVP does not add them.

## 2. Object layout and application settings

```text
s3://<DOCUMENT_BUCKET>/
  users/test-user/jobs/test-job/
    inputs/notes.txt
    inputs/slide-01.png
    intermediate/extracted.json
    intermediate/research.json
    intermediate/study-guide.json
    outputs/study-guide.pdf
    outputs/visuals/<source-id>.png   # future trusted visual producer
```

These are object-key prefixes, not real directories. [JobKeys](../../studyCoreTools/shared/key_resolver.py) is the only tools key builder. Agents provide logical identifiers and enums. `study_guide` maps to `study-guide.json`; raw filenames are not tool arguments.

CDK supplies Lambda `BUCKET_NAME`, `AUTH_MODE`, `DEV_USER_ID`, and comma-separated `DEV_JOB_IDS`. [Settings](../../studyCoreTools/shared/config.py) supports `MAX_RESPONSE_BYTES`, `MAX_ARTIFACT_BYTES`, `MAX_IMAGE_BYTES`, and `MAX_PDF_BYTES`; the stack uses defaults unless extended. Shell `DOCUMENT_BUCKET` is only a documentation/helper variable. `.env.example` is not automatically loaded. Runtime currently has no document bucket consumer.

## 3. Verify configuration and seed a job

From **any directory**, after exporting deployed bucket output:

```sh
aws s3api get-bucket-location --bucket "$DOCUMENT_BUCKET"
aws s3api get-public-access-block --bucket "$DOCUMENT_BUCKET"
aws s3api get-bucket-encryption --bucket "$DOCUMENT_BUCKET"
aws s3api get-bucket-versioning --bucket "$DOCUMENT_BUCKET"
aws s3api get-bucket-policy --bucket "$DOCUMENT_BUCKET"
```

These are read-only administrative checks. Expect Ohio, all public-access blocks true, AES256/SSE-S3, versioning enabled, and a deny for non-TLS access. A denied inspection call means your operator lacks that administrative read permission; it does not establish an insecure bucket.

From **Tools root**, write synthetic fixtures and verify their presence:

```sh
cd "$TOOLS_ROOT"
.venv/bin/python -m scripts.seed_test_job --bucket "$DOCUMENT_BUCKET" --confirm-test-data
aws s3api list-objects-v2 --bucket "$DOCUMENT_BUCKET" --prefix users/test-user/jobs/test-job/
```

The seeder writes fixture notes, an image, and artifacts without overwriting existing keys. Listing is an operator verification, not a permission every tool needs. A rerun may refuse existing objects; do not delete real data to make seeding pass. Use the existing fixtures or explicitly configure a new approved test job.

## 4. Sharing and retrieving results

Intended integration: intake saves `extracted`; research saves `research`; composition reads those and saves `study_guide`; rendering writes the final PDF. Today the smoke workflow performs this sequence with fixture content; Runtime shares local tool results in its prompt, not S3. Validate the composed JSON against `StudyGuide` before saving. Serialize workflow stages; fixed-key writes have no transaction or conflict detection.

After the Gateway workflow, from **any directory** (operator with authorized `GetObject`):

```sh
aws s3api head-object --bucket "$DOCUMENT_BUCKET" --key users/test-user/jobs/test-job/outputs/study-guide.pdf
aws s3 cp "s3://$DOCUMENT_BUCKET/users/test-user/jobs/test-job/outputs/study-guide.pdf" ./study-guide.pdf
```

Expect `ContentType: application/pdf` and a nonzero size, then a local PDF. Open it using your preferred viewer to inspect layout. This command retrieves the object without making it public. A future backend may issue a short-lived presigned download only after checking ownership; such a URL is a bearer credential and must not enter prompts or logs.

## 5. Isolation is more than a prefix

The application authorizer chooses the trusted user/job pair; IAM separately restricts tool access to the configured test-job objects. A guessed `job_id`, returned `artifact_key`, Gateway routing header, or session ID does not establish ownership. In production, derive identity from verified authentication and check a trusted job registry or signed execution grant before key construction. Validate returned slide keys against this context before Runtime fetches bytes; grant only those objects.

No tool accepts arbitrary user IDs/keys, but all permitted IAM callers in the development configuration share `test-user`. This is useful for synthetic testing, not multi-tenant security. Do not simply widen S3 policies to `users/*` for production. See [security](07-security-and-iam.md) for the missing authorization design.

References: [S3 Block Public Access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html), [S3 encryption](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingServerSideEncryption.html), [versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Versioning.html).

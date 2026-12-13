# 02 — AWS prerequisites

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## 1. Account and human access — one time

**What/why:** use a dedicated development AWS account with billing enabled and an IAM role for development. Root credentials are for account administration, not local agent execution. Follow [AWS account creation](https://docs.aws.amazon.com/accounts/latest/reference/manage-acct.html), enable root MFA, and have the account administrator grant an appropriate development permission set.

Install AWS CLI v2 using the [official OS-specific installer](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). For an organization, configure IAM Identity Center and assign your user to the account/permission set. The administrator supplies the SSO start URL and SSO region. From **any directory**, first-time configuration and recurring login are:

```sh
aws --version
aws configure sso --profile YOUR_EXISTING_PROFILE
export AWS_PROFILE=YOUR_EXISTING_PROFILE
aws sso login --profile "$AWS_PROFILE"
aws sts get-caller-identity
```

Skip `configure sso` if the profile already exists. Success: CLI v2, browser login succeeds, and STS prints the expected account and assumed-role ARN. Never paste keys into code. [SSO configuration](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html) explains session and account selections. Expired credentials require a new login, not new infrastructure. A non-SSO environment should use its approved temporary-role credential provider.

## 2. Region and account — every shell

From **any directory** after login:

```sh
export AWS_DEFAULT_REGION=us-east-2
export AWS_REGION="$AWS_DEFAULT_REGION"
export CDK_DEFAULT_ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
export CDK_DEFAULT_REGION="$AWS_DEFAULT_REGION"
aws configure list
aws bedrock-agentcore-control list-agent-runtimes --region "$AWS_REGION"
aws bedrock-agentcore-control list-gateways --region "$AWS_REGION"
```

The last two commands are read-only endpoint/access checks; empty lists are valid for a new account. An access denial may mean missing list permission, not unavailable service. Check [AgentCore endpoints](https://docs.aws.amazon.com/general/latest/gr/bedrock_agentcore.html) for Runtime and Gateway separately and [Bedrock model availability](https://docs.aws.amazon.com/bedrock/latest/userguide/models-regions.html) for your selected model. Ohio is the repository's infrastructure target. The SSO sign-in region may differ; preserve it.

Before Runtime deployment, review [aws-targets.json](../agentcore/aws-targets.json) and replace its account with your actual account, keeping region and CDK environment consistent. This is an operator configuration step, not performed by this documentation. The [CDK entry point](../agentcore/cdk/bin/cdk.ts) rejects mismatches. Do not edit historical deployed-state identifiers to impersonate another account.

## 3. Local software — one time

Use a supported Node.js LTS release satisfying both CLI and CDK requirements (AWS CLI documentation for AgentCore specifies Node 20.12+; use a maintained release). Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python. Tools require Python **3.12**; Runtime declares Python >=3.10 but deploys **3.14**, so use 3.14 locally to catch compatibility issues.

From **any directory**:

```sh
node --version
npm --version
uv --version
uv python install 3.12 3.14
npm install -g @aws/agentcore@1.6.0
agentcore --version
aws bedrock-agentcore-control help
```

These install local software, not AWS resources. Success: both Python versions install, `agentcore` reports 1.6.0, and AWS CLI recognizes the service. Update AWS CLI v2 if it does not. The pinned CLI matches the repository's CDK adapter 1.6.0; evaluate newer releases deliberately. The [official AgentCore installation guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html) uses the npm package. The separate Python `bedrock-agentcore` SDK and Strands dependencies are installed by `uv sync` in [local development](08-local-development.md). Avoid installing two incompatible programs named `agentcore` onto PATH.

## 4. Bedrock access and model choice — one time plus verification

A region supporting Runtime does not guarantee access to every model. From **any directory**, list models and inference profiles:

```sh
aws bedrock list-foundation-models --region "$AWS_REGION"
aws bedrock list-inference-profiles --region "$AWS_REGION"
export BEDROCK_MODEL_ID=YOUR_APPROVED_MODEL_OR_PROFILE_ID
```

For a chosen inference profile, inspect routing destinations:

```sh
aws bedrock get-inference-profile --inference-profile-identifier "$BEDROCK_MODEL_ID" --region "$AWS_REGION"
```

Use the last command only for a profile, not a base model ID. Confirm image input, tool use, and structured-output compatibility. Listing is not an inference permission test. **Billable verification**, from any directory:

```sh
aws bedrock-runtime converse --region "$AWS_REGION"   --model-id "$BEDROCK_MODEL_ID"   --messages '[{"role":"user","content":[{"text":"Reply with OK."}]}]'   --inference-config '{"maxTokens":32,"temperature":0}'
```

Success includes `output.message` and usage information. This verifies text inference for this identity/model, not Runtime's role or image handling. Current agents do not use the repository model loader; the selected environment variable does **not** change their actual model. Inspect the default separately as explained in [Runtime](03-agentcore-runtime.md), or implement explicit model wiring before release.

[Current model access guidance](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html) enables most commercial-region models on first use, subject to permissions and terms. Marketplace-backed models may require an administrator with subscription permissions. Anthropic first-time use-case requirements depend on the model and endpoint; the current documentation requires submission for models earlier than Claude Opus 4.7 via this path. Open the selected model in Bedrock's model catalog/playground and complete any requested form. Do not assume a successful form submission means subscription activation has finished. Runtime roles need inference rights, not ongoing Marketplace administration rights.

## 5. Permission and organization review — before deployment

Developer credentials identify you. Deployment permissions let CDK/CloudFormation provision resources and pass execution roles. Execution roles are the identities Runtime, Gateway, and Lambda assume **after** deployment. They are separate and should have different privileges.

Have an administrator review [the permission matrix](07-security-and-iam.md) and the synthesized templates. CDK needs bootstrap-role access, CloudFormation operations, asset publishing, scoped `iam:PassRole`, and permission to create the declared services. `sts get-caller-identity` does not prove deploy rights. No universal least-privilege deploy policy fits every account; boundaries and bootstrap configuration differ.

An AWS Organizations service control policy (SCP) is an organization-level permission ceiling. An explicit deny cannot be overridden by adding an identity policy. Ask the organization administrator to verify permitted regions/services and all cross-region inference destinations. `global.` profiles may route outside the US; Ohio infrastructure does not enforce Ohio-only inference. See [cross-region authorization](https://docs.aws.amazon.com/bedrock/latest/userguide/geographic-cross-region-inference.html). Never remove guardrails to make a smoke test pass.

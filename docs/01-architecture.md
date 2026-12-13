# 01 — Architecture

> Historical reference: generation payloads, tool contracts and IAM have changed.
> Use the [current status.json setup guide](../../studyCoreBackend/docs/agentcore-lambda-setup.md) for deployment.


## Vocabulary

| Term | Meaning in StudyCore |
| --- | --- |
| Foundation model | The model performing inference through Amazon Bedrock; it does not itself deploy application code |
| Agent | A Strands `Agent` combining a model, instructions, conversation state, and callable tools |
| Runtime | Managed hosting for the Python application; HTTP requests enter `main.invoke` |
| Gateway | An authenticated MCP endpoint aggregating callable backends |
| Gateway target | Configuration connecting a Gateway to a backend, here one Lambda and one tool definition |
| MCP tool | A named operation with a description and input/output schema, discovered with `tools/list` and invoked with `tools/call` |
| Execution role | IAM identity assumed by an AWS service to access downstream resources |
| Session | Runtime execution-isolation boundary; not automatically a durable conversation or proof of job ownership |

A local `@tool` function such as `process_notes` is not automatically a Gateway MCP tool. It runs in the Python process. The five document tools run in separate Lambda functions.

## System responsibilities

```mermaid
flowchart TD
    UI[Frontend: planned] -. upload request .-> API[Backend: planned authentication and job registry]
    API -. authorized uploads .-> S3[(Private S3 documents)]
    API -. IAM invocation .-> RT[AgentCore Runtime]
    RT --> O[Orchestrator]
    O --> I[Intake agent]
    O --> C[Composition agent]
    I --> B[Amazon Bedrock]
    C --> B
    O --> B
    RT -. MCP connection missing .-> G[AgentCore Gateway]
    G --> L[Five Lambda tools]
    L --> S3
    RT -. not wired .-> M[AgentCore Memory declared]
    RT --> CW[CloudWatch service telemetry]
    L --> CW
```

Solid application edges exist in source; dashed edges require integration. Runtime infrastructure is defined by [agentcore.json](../agentcore/agentcore.json) and the [CDK stack](../agentcore/cdk/lib/cdk-stack.ts). Tool infrastructure is in the sibling [CDK app](../../studyCoreTools/infrastructure/app.py). No frontend/backend source is present here.

## Current execution lifecycle

```mermaid
sequenceDiagram
    participant Caller
    participant Entry as main.invoke
    participant Intake as analyze_slide
    participant Orch as create_orchestrator
    participant Specialists as process_notes / compose_notes
    participant Model as Bedrock
    Caller->>Entry: prompt and optional host-local files
    Entry->>Entry: validate types and at most 10 files
    loop Each file and each page/frame
        Entry->>Intake: local path
        Intake->>Model: normalized image + source label
        Model-->>Intake: ExtractedContent
    end
    Entry->>Orch: prompt + serialized extraction
    Orch->>Model: decide tool calls
    Model-->>Orch: tool request
    Orch->>Specialists: local Python tool
    Specialists->>Model: analyze or compose
    Orch-->>Entry: agent result
    Entry-->>Caller: study_guide string
```

[main.invoke](../app/agent/main.py) creates a fresh orchestrator for each request. It does not call [parse_payload](../app/agent/studycore_runtime/parse.py), so `messages` and `actorId` are not active input features. [create_orchestrator](../app/agent/studycore_runtime/agents/orchestrator.py) asks the model to call intake before composition; this is a prompt instruction, not a deterministic state machine or guaranteed ordering.

[analyze_slide](../app/agent/studycore_runtime/agents/intakes_agent.py) clears agent messages between pages and combines `ExtractedContent`; it preserves file/page provenance. [compose_notes](../app/agent/studycore_runtime/agents/composition_agent.py) returns prose. There are no research or image-generation tools. Identifying a knowledge gap or suggesting a visual does not fill or generate it.

## Intended document workflow — not yet end to end

```mermaid
flowchart LR
    A[Authenticate user and create job] --> B[Upload notes and slides to private S3]
    B --> C[Invoke Runtime with trusted job context]
    C --> D[Read notes and slide references through Gateway]
    D --> E[Fetch authorized slide bytes and extract]
    E --> F[Save extracted artifact]
    F --> G[Research missing context: planned]
    G --> H[Generate visuals: planned]
    H --> I[Produce validated StudyGuide JSON]
    I --> J[save_artifact then generate_pdf]
    J --> K[Backend authorizes PDF download]
```

The backend must derive user identity from authentication, create the job ownership record, constrain upload keys and size/type, and issue scoped download access. Runtime would use tools to persist intermediate results for later agents. PDF generation is deterministic rendering, not another model. The final S3 reference is not a public URL; the backend must authorize retrieval. None of those backend endpoints exists in these repositories.

## Implementation inventory and gaps

| Area | Evidence/current status | Required improvement or verification |
| --- | --- | --- |
| Agents | [orchestrator](../app/agent/studycore_runtime/agents/orchestrator.py), intake, composition exist | Enforce workflow steps outside prompts where completion matters |
| Model configuration | Every active agent uses `Agent(...)` without `model=` | Wire [load_model](../app/agent/studycore_runtime/model/load.py) to all agents and set explicit token budgets; `BEDROCK_MODEL_ID` currently has no effect on them |
| Model ID | Unused loader defaults to `global.amazon.ergo-1-0` | Verify an approved supported ID/profile; this exact default was not confirmed in public docs |
| Memory/history | Memory resource declared; [helper](../app/agent/studycore_runtime/memory/session.py) and parser exist | Connect verified actor/session context and a session manager if persistence is wanted |
| Gateway client | No MCP transport/dependency or tool registration in Runtime | Add IAM transport, pagination, allowlisting, and error handling |
| Document input | `files` means local paths; no S3 fetch or upload API | Add trusted job-scoped fetching; never expose arbitrary host paths to users |
| Output | `study_guide` is text | Produce/validate tools' `StudyGuide` JSON before saving/rendering |
| Tool authorization | [authorizers](../../studyCoreTools/shared/authorization.py) deny by default; sample enables one test identity | Implement production identity-to-job binding before real multi-user data |
| Slide transport | `read_slide` returns metadata/key only | Fetch and decode bytes through trusted, narrowly scoped runtime/backend code |
| Format support | Runtime images/PDF/PowerPoint; tools PNG/JPEG slides | Define a conversion pipeline; CodeZip does not bundle LibreOffice |
| Research/visual generation | Absent | Implement approved sources, citations, generation, and bounded asset writes |
| Operations | SDK telemetry dependency and Lambda outcome logs exist | Verify trace activation, correlation, alarms, budgets, retries, and cancellation |
| Tests | Offline unit suites; tools AWS smoke scripts | Add a combined Runtime-to-Gateway acceptance test after integration |

These are documented recommendations, not application or infrastructure changes made by this task. A production release remains blocked on identity isolation, explicit model selection, the integration contract, and end-to-end verification.

See [AWS Runtime sessions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html) and [Gateway concepts](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-core-concepts.html) for service boundaries.

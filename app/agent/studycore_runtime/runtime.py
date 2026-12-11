from bedrock_agentcore.runtime import BedrockAgentCoreApp

from studycore_runtime.agents.intakes_agent import analyze_slide
from studycore_runtime.agents.orchestrator import create_orchestrator

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("prompt", ""), str):
        raise ValueError("payload must be an object with a string prompt")
    files = payload.get("files", [])
    if not isinstance(files, list) or not all(isinstance(path, str) for path in files):
        raise ValueError("files must be a list of local file paths")
    if len(files) > 10:
        raise ValueError("At most 10 files may be supplied per request")
    job_id = payload.get("job_id")
    if job_id is not None and (not isinstance(job_id, str) or not job_id.strip()):
        raise ValueError("job_id must be a nonempty string")
    prompt = payload.get("prompt", "")
    if job_id is not None:
        prompt += f"\n\nDocument workflow job_id: {job_id}"

    for index, path in enumerate(files, 1):
        extracted_content = analyze_slide(path)
        prompt += f"\n\nSource file {index}:\n{extracted_content.model_dump_json()}"
    orchestrator = create_orchestrator()

    result = orchestrator(prompt)

    return {
        "study_guide": str(result)
    }


if __name__ == "__main__":
    app.run()

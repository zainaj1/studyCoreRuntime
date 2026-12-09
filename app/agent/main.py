from bedrock_agentcore.runtime import BedrockAgentCoreApp

from agents.orchestrator import create_orchestrator


app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    orchestrator = create_orchestrator()

    result = orchestrator(payload["prompt"])

    return {
        "study_guide": str(result)
    }


if __name__ == "__main__":
    app.run()
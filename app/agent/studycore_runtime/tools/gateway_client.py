from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from strands.tools.mcp import MCPClient

from studycore_runtime.config import gateway_settings


def create_gateway_client() -> MCPClient:
    url, region = gateway_settings()
    return MCPClient(
        lambda: aws_iam_streamablehttp_client(
            endpoint=url,
            aws_region=region,
            aws_service="bedrock-agentcore",
        )
    )


def list_gateway_tools(
    client: MCPClient,
    *,
    allowed_names: frozenset[str] | None = None,
) -> list:
    """Discover every page while the caller keeps the MCP session open."""
    tools = []
    token = None
    seen_tokens = set()
    while True:
        page = client.list_tools_sync(pagination_token=token)
        tools.extend(page)
        token = page.pagination_token
        if not token:
            if allowed_names is None:
                return tools
            selected = [tool for tool in tools if tool.tool_name in allowed_names]
            missing = allowed_names - {tool.tool_name for tool in selected}
            if missing:
                raise ValueError(
                    "Gateway is missing required tools: " + ", ".join(sorted(missing))
                )
            return selected
        if token in seen_tokens:
            raise RuntimeError("Gateway tool discovery repeated a pagination token")
        seen_tokens.add(token)

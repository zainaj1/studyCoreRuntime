from studycore_runtime.tools.gateway_client import (
    create_gateway_client,
)

def main():
    with create_gateway_client() as client:
        tools = []
        page = client.list_tools_sync()
        tools.extend(page)

        while page.pagination_token:
            page = client.list_tools_sync(
                pagination_token=page.pagination_token
            )
            tools.extend(page)

        print(f"Discovered {len(tools)} tools")

        for tool in tools:
            print(tool.tool_name)


if __name__ == "__main__":
    main()
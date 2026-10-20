"""Official MCP SDK stdio contract stub. Every domain call fails explicitly."""

import asyncio
import json
from uuid import uuid4

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from pydantic import AnyUrl, JsonValue

from app.registry import BY_NAME, TOOLS
from app.schemas import ErrorDetail, ErrorEnvelope, MCPEnvelope

server: Server[None] = Server("JailDocs stage 0")


def tool_definitions() -> list[types.Tool]:
    return [
        types.Tool(
            name=tool.name,
            description=f"[NOT IMPLEMENTED; stage {tool.stage}] {tool.description}",
            inputSchema=tool.request.model_json_schema(),
            outputSchema=MCPEnvelope.model_json_schema(),
            annotations=types.ToolAnnotations(
                readOnlyHint=tool.read_only,
                destructiveHint=False,
                idempotentHint=tool.read_only or tool.name == "create_work_revision",
                openWorldHint=False,
            ),
        )
        for tool in TOOLS
    ]


async def list_tools() -> list[types.Tool]:
    return tool_definitions()


async def call_tool(name: str, arguments: dict[str, JsonValue]) -> types.CallToolResult:
    contract = BY_NAME.get(name)
    if contract is None:
        raise ValueError("Unknown tool")
    contract.request.model_validate(arguments)
    error = ErrorEnvelope(
        error=ErrorDetail(code="NOT_IMPLEMENTED", message="Stage 0 contract stub"),
        request_id=uuid4(),
    )
    return types.CallToolResult(
        isError=True,
        content=[types.TextContent(type="text", text=error.model_dump_json())],
    )


async def list_resource_templates() -> list[types.ResourceTemplate]:
    return [
        types.ResourceTemplate(
            uriTemplate=f"idoc://{kind}/{{id}}", name=f"{kind} (not implemented)"
        )
        for kind in ("blob", "work-revision", "export")
    ]


async def read_resource(uri: AnyUrl) -> str:
    raise ValueError(json.dumps({"code": "NOT_IMPLEMENTED", "resource": str(uri)}))


# SDK 1.x exposes untyped registration factories; retain typed handlers above.
server.list_tools()(list_tools)  # type: ignore[no-untyped-call]
server.call_tool()(call_tool)
server.list_resource_templates()(list_resource_templates)  # type: ignore[no-untyped-call]
server.read_resource()(read_resource)  # type: ignore[no-untyped-call]


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())

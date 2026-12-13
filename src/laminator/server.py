"""Local MCP stdio transport. No HTTP listener and no native command passthrough."""

import asyncio

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import __version__
from .api import operations, run
from .core import encode

server = Server(
    "laminator",
    version=__version__,
    instructions=(
        "Trabajá con rutas absolutas. Consultá doctor, current, profiles y capabilities. "
        "Pedí primero slice con execute=false. Revisá perfiles, opciones y salida antes de ejecutar. "
        "Usá verify, gcode, view y preview para inspeccionar. No envía nada a una impresora."
    ),
)


@server.list_tools()
async def list_tools():
    return [
        types.Tool(
            name=name,
            description=op.description,
            inputSchema=op.model.model_json_schema(),
            annotations=types.ToolAnnotations(
                readOnlyHint=op.readonly,
                destructiveHint=False,
                openWorldHint=False,
                idempotentHint=op.readonly,
            ),
        )
        for name, op in operations.items()
    ]


@server.call_tool(validate_input=False)
async def call_tool(name: str, arguments: dict):
    payload = await asyncio.to_thread(run, name, arguments)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=encode(payload))],
        structuredContent=payload,
        isError=not payload["ok"],
    )


async def serve():
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    asyncio.run(serve())


if __name__ == "__main__":
    main()

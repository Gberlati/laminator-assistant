import asyncio
import json
import subprocess
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from laminator.api import operations


def cli(*args):
    proc = subprocess.run(
        [sys.executable, "-m", "laminator.cli", *args], capture_output=True, text=True
    )
    return proc.returncode, json.loads(proc.stdout)


def test_cli_error_and_schema():
    status, result = cli("gcode", "missing.gcode")
    assert status == 2 and result["error"]["code"] == "missing_file"
    assert cli("slice", "in", "out", "--bad")[1]["error"]["code"] == "arguments"
    schema = cli("schema", "slice")[1]["result"]["slice"]["inputSchema"]
    assert schema["properties"]["execute"]["default"] is False


def test_mcp_stdio(tmp_path):
    async def session():
        params = StdioServerParameters(command=sys.executable, args=["-m", "laminator.server"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            assert (await client.initialize()).serverInfo.name == "laminator"
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == set(operations)
            assert all(t.name != "native" for t in tools)
            file = tmp_path / "test.gcode"
            fail = await client.call_tool("view", {"input": str(file)})
            assert fail.isError and fail.structuredContent["error"]["code"] == "missing_file"
            file.write_text(";LAYER_CHANGE\nG1 X3 E2")
            result = await client.call_tool("gcode", {"input": str(file)})
            assert not result.isError
            assert result.structuredContent == cli("gcode", str(file))[1]

    asyncio.run(session())

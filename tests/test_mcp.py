"""MCP 工具适配层的单元测试。

这些测试使用 FakeClient，不连接真实 MCP Server。
"""

import asyncio
from types import SimpleNamespace

from mcp.types import CallToolResult, ImageContent, TextContent
from mcp.types import Tool as MCPToolDefinition

from miniagent.tools.base import ToolResult
from miniagent.tools.mcp import MCPTool, convert_mcp_result, load_mcp_tools


class FakeClient:
    """记录调用并返回预设结果的 MCP Client 替身。"""

    def __init__(self, *, tools=None, call_result=None, call_error=None):
        self.tools = tools or []
        self.call_result = call_result
        self.call_error = call_error
        self.list_tools_calls = 0
        self.call_tool_calls = []

    async def list_tools(self):
        self.list_tools_calls += 1
        return SimpleNamespace(tools=self.tools)

    async def call_tool(self, name, arguments=None):
        self.call_tool_calls.append((name, arguments))
        if self.call_error is not None:
            raise self.call_error
        return self.call_result


def make_definition(
    name="maps_weather",
    description="查询天气",
    input_schema=None,
):
    """创建测试用的 MCP 工具定义。"""
    return MCPToolDefinition(
        name=name,
        description=description,
        inputSchema=input_schema or {"type": "object"},
    )


class TestConvertMCPResult:
    def test_structured_content_becomes_json(self):
        result = CallToolResult(
            content=[],
            structuredContent={"city": "北京"},
        )

        content = convert_mcp_result(result)

        assert content == '{"city": "北京"}'

    def test_empty_structured_content_is_preserved(self):
        result = CallToolResult(content=[], structuredContent={})

        assert convert_mcp_result(result) == "{}"

    def test_multiple_text_blocks_are_joined(self):
        result = CallToolResult(
            content=[
                TextContent(text="天气晴朗"),
                TextContent(text="温度 25℃"),
            ]
        )

        assert convert_mcp_result(result) == "天气晴朗\n温度 25℃"

    def test_non_text_content_returns_explanation(self):
        result = CallToolResult(
            content=[ImageContent(data="abc", mimeType="image/png")]
        )

        assert convert_mcp_result(result) == "MCP 工具没有返回可用的文本内容"


class TestMCPTool:
    def test_schema_uses_server_definition(self):
        definition = make_definition(
            input_schema={
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            }
        )
        tool = MCPTool(FakeClient(), definition)

        schema = tool.to_openai_schema()

        assert schema == {
            "type": "function",
            "function": {
                "name": "maps_weather",
                "description": "查询天气",
                "parameters": definition.input_schema,
            },
        }

    def test_execute_returns_text_and_passes_arguments(self):
        client = FakeClient(
            call_result=CallToolResult(
                content=[TextContent(text="晴，25℃")]
            )
        )
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="北京"))

        assert result == ToolResult(content="晴，25℃", is_error=False)
        assert client.call_tool_calls == [("maps_weather", {"city": "北京"})]

    def test_execute_preserves_server_error_status(self):
        client = FakeClient(
            call_result=CallToolResult(
                content=[TextContent(text="找不到城市")],
                isError=True,
            )
        )
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="不存在"))

        assert result.content == "找不到城市"
        assert result.is_error is True

    def test_execute_converts_client_exception(self):
        client = FakeClient(call_error=RuntimeError("连接断开"))
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="北京"))

        assert result.is_error is True
        assert "连接断开" in result.content


class TestMCPToolFailureClassification:
    def test_empty_text_result_is_classified_as_empty(self):
        client = FakeClient(
            call_result=CallToolResult(
                content=[ImageContent(data="abc", mimeType="image/png")]
            )
        )
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="北京"))

        assert result.is_error is False
        assert result.error_type == "empty"

    def test_connection_error_is_classified(self):
        client = FakeClient(
            call_error=RuntimeError(
                "Client must be used within an async context manager"
            )
        )
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="北京"))

        assert result.error_type == "mcp_connection"

    def test_other_client_error_is_mcp_error(self):
        client = FakeClient(call_error=ValueError("bad request"))
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="北京"))

        assert result.error_type == "mcp_error"

    def test_server_reported_error_is_mcp_error(self):
        client = FakeClient(
            call_result=CallToolResult(
                content=[TextContent(text="找不到城市")],
                isError=True,
            )
        )
        tool = MCPTool(client, make_definition())

        result = asyncio.run(tool.execute(city="不存在"))

        assert result.is_error is True
        assert result.error_type == "mcp_error"


class TestLoadMCPTools:
    def test_definitions_become_tools_with_shared_client(self):
        definitions = [
            make_definition(name="maps_weather"),
            make_definition(name="maps_route", description="规划路线"),
        ]
        client = FakeClient(tools=definitions)

        tools = asyncio.run(load_mcp_tools(client))

        assert client.list_tools_calls == 1
        assert [tool.name for tool in tools] == ["maps_weather", "maps_route"]
        assert all(isinstance(tool, MCPTool) for tool in tools)
        assert all(tool.client is client for tool in tools)

    def test_empty_server_tool_list_returns_empty_list(self):
        client = FakeClient(tools=[])

        assert asyncio.run(load_mcp_tools(client)) == []

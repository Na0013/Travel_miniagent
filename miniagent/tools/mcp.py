import json
from mcp import Client, MCPError
from mcp.types import CallToolResult, TextContent, Tool as MCPToolDefinition
from miniagent.tools.base import Tool, ToolResult

EMPTY_MCP_RESULT = "MCP 工具没有返回可用的文本内容"

#第二步
#只处理MCP 原始结果 → 字符串,只返回 str
def convert_mcp_result(result:CallToolResult) -> str:
    if result.structured_content is not None:
        return json.dumps(
            result.structured_content,
            ensure_ascii=False,
        )

    texts = []
    for  item in result.content:
        if isinstance(item, TextContent):
            texts.append(item.text)
    if texts:
        return "\n".join(texts)

    return EMPTY_MCP_RESULT

#第一步
class MCPTool(Tool):
    def __init__(
        self,
        client:Client,
        definition:MCPToolDefinition,
    ) -> None:
        self.client = client
        self.name = definition.name
        self.description = definition.description or ""
        self.input_schema = definition.input_schema

    def to_openai_schema(self) -> dict:
        return {
        "type":"function",
        "function":{
            "name": self.name,
            "description": self.description,
            "parameters":self.input_schema
            },
        }
    #第三步，因为execute需要convert_mcp_result
    async def execute(self, **kwargs) -> ToolResult:
        #先拿到结果
        try:
            result = await self.client.call_tool(
                self.name,
                arguments=kwargs,
            )
        except Exception as exc:
            # 区分“连接已失效”和“工具调用本身出错”，方便日志排查。
            if "context manager" in str(exc) or "closed" in str(exc).lower():
                error_type = "mcp_connection"
            elif isinstance(exc, MCPError):
                error_type = "mcp_error"
            else:
                error_type = "mcp_error"
            return ToolResult(
                content=f"MCP 工具执行失败: {exc}",
                is_error=True,
                error_type=error_type,
            )
        #最后再返回ToolResult对象
        content = convert_mcp_result(result)
        if result.is_error:
            return ToolResult(
                content=content,
                is_error=True,
                error_type="mcp_error",
            )
        if content == EMPTY_MCP_RESULT:
            return ToolResult(content=content, error_type="empty")
        return ToolResult(content=content)
#因为MCP有多个工具，所以需要一个方法来加载所有工具，不属于MCPTool类
async def load_mcp_tools(client: Client) -> list[MCPTool]:
    #对MCP里面的工具进行收集
    result = await client.list_tools()
    tools  = []
    for definition in result.tools:
        tool = MCPTool(
            client = client,
            definition = definition,
        )
        tools.append(tool)
    return tools


    



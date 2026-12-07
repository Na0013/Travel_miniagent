# 07 - MCP 工具集成

> Week 3 学习文档。本文档会随着 `miniagent/tools/mcp.py` 的实现持续更新。

## 1. 学习目标

完成本章后，应当能够独立解释并实现：

1. MCP 在 MiniAgent 工具系统中的位置。
2. 为什么 MCP 工具需要适配成现有的 `Tool`。
3. MCP `Client` 的连接生命周期。
4. MCP 工具定义到 OpenAI tool schema 的转换。
5. MCP 调用结果到 `ToolResult` 的转换。
6. MCP 工具发现、注册、执行和错误恢复。

最终目标不是单纯让高德 MCP 可以运行，而是能够说明每一层为什么存在。

## 2. 当前环境

- Python：3.14.6
- MiniAgent 项目虚拟环境：`.venv`
- MCP Python SDK：2.2.0
- 全局 Anaconda 环境保留 MCP 1.30.0，避免与其他项目发生依赖冲突
- 当前测试基线：84 passed

当前 Anaconda Python 3.14 创建的 `.venv` 没有生成 PowerShell 激活脚本，因此直接使用项目环境中的 Python：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_mcp.py -v -p no:cacheprovider
```

确认 MCP 版本：

```powershell
.\.venv\Scripts\python.exe -c "from importlib.metadata import version; print(version('mcp'))"
```

激活脚本只是帮助修改当前终端的 PATH，不是使用虚拟环境的必要条件。直接调用 `.venv\Scripts\python.exe` 同样会使用项目隔离环境，并且在当前机器上更稳定。

## 3. MCP 在 MiniAgent 中的位置

MiniAgent 已有的工具调用链：

```text
ReActAgent
    -> ToolRegistry
    -> Tool.execute(arguments)
    -> ToolResult
```

接入 MCP 后的调用链：

```text
ReActAgent
    -> ToolRegistry
    -> MCPTool.execute(arguments)
    -> MCP Client.call_tool(...)
    -> MCP Server
    -> ToolResult
```

`ReActAgent` 不应该区分本地 Python 工具和 MCP 工具。它只认识统一的 `Tool` 接口。这使 MCP SDK 的变化被限制在 `tools/mcp.py` 内部。

## 4. 为什么集成现有 Tool

`MCPTool` 应当继承 MiniAgent 已有的 `Tool`：

```python
class MCPTool(Tool):
    ...
```

继承的目标是遵守相同接口：

```python
to_openai_schema()
execute(**kwargs)
```

它不需要复用 `Tool.__init__()`。普通 `Tool` 从 Python 函数读取名称、docstring 和类型注解；MCP 工具的信息由服务器直接提供。

两类工具的数据来源：

```text
普通 Tool
    Python 函数名       -> name
    docstring          -> description
    Python 类型注解     -> parameters schema
    func(**kwargs)     -> 执行

MCPTool
    definition.name         -> name
    definition.description  -> description
    definition.input_schema -> parameters schema
    client.call_tool(...)   -> 执行
```

## 5. 模块职责

文件位置：

```text
miniagent/tools/mcp.py
```

第一版计划包含：

```python
class MCPTool(Tool):
    ...

def convert_mcp_result(...):
    ...

async def load_mcp_tools(...):
    ...
```

职责划分：

- `MCPTool`：把一个远程 MCP 工具适配成 MiniAgent 的 `Tool`。
- `convert_mcp_result()`：把 MCP SDK 返回内容转换成字符串。
- `load_mcp_tools()`：从已连接的服务器读取工具，并创建 `MCPTool` 列表。

## 6. 先设计外部用法

预期调用方式：

```python
from mcp import Client, StdioServerParameters

from miniagent.tools.mcp import load_mcp_tools
from miniagent.tools.registry import ToolRegistry


server = StdioServerParameters(
    command="...",
    args=["..."],
)

registry = ToolRegistry()

async with Client(server) as client:
    mcp_tools = await load_mcp_tools(client)

    for tool in mcp_tools:
        registry.register(tool)

    result = await agent.run("帮我规划北京旅行")
```

先设计调用方式，是为了明确 `mcp.py` 应该提供什么接口，而不是写完内部代码后再猜调用者如何使用。

## 7. Client 生命周期

MCP 连接不能在加载工具后立刻关闭。

错误示例：

```python
async def load_mcp_tools(server):
    async with Client(server) as client:
        tools = ...
        return tools

# 到这里 client 已关闭，之后无法执行 MCPTool
```

正确原则：Agent 的运行过程必须位于 `Client` 的异步上下文中。

```python
async with Client(server) as client:
    tools = await load_mcp_tools(client)
    # 注册工具
    # 在连接仍然存活时运行 Agent
    await agent.run(...)
```

第一版职责分配：

```text
调用者
    决定何时连接和关闭

load_mcp_tools
    读取服务器工具

MCPTool
    使用已有连接执行一个工具
```

## 8. 当前实现步骤：MCPTool.__init__

一个 `MCPTool` 最少保存：

```text
client         MCP 调用通道
name           工具名称
description    工具用途
input_schema   工具参数的 JSON Schema
```

计划代码：

```python
from mcp import Client
from mcp.types import Tool as MCPToolDefinition

from miniagent.tools.base import Tool


class MCPTool(Tool):
    def __init__(
        self,
        client: Client,
        definition: MCPToolDefinition,
    ) -> None:
        self.client = client
        self.name = definition.name
        self.description = definition.description or ""
        self.input_schema = definition.input_schema
```

这里不调用 `super().__init__()`，因为父类需要本地 Python 函数，而 MCP 工具没有本地函数。

导入 MCP SDK 的 `Tool` 时使用别名：

```python
from mcp.types import Tool as MCPToolDefinition
```

这样可以避免它和 MiniAgent 自己的 `Tool` 重名。

需要能够独立解释：

> `MCPTool` 保存的是远程工具的描述信息和调用通道，本身并不拥有一个本地 Python 函数。

## 9. 已确认的设计决定

1. `MCPTool` 集成现有的 `Tool`，不建立第二套工具系统。
2. `ReActAgent` 和 `ToolRegistry` 不直接依赖 MCP SDK。
3. `MCPTool.execute()` 最终返回 MiniAgent 的 `ToolResult`。
4. `Client` 由外部异步上下文管理，第一版不在 `load_mcp_tools()` 内创建连接。
5. `load_mcp_tools()` 返回 `list[MCPTool]`，由调用者决定注册到哪个 `ToolRegistry`。
6. `convert_mcp_result()` 只负责内容转换，错误状态由 `MCPTool.execute()` 负责。

## 10. 后续实现顺序

- [x] 创建 `miniagent/tools/mcp.py`
- [x] 实现 `MCPTool.__init__()`
- [x] 实现 `MCPTool.to_openai_schema()`
- [x] 实现 `convert_mcp_result()`
- [x] 实现 `MCPTool.execute()`
- [x] 实现 `load_mcp_tools()`
- [x] 编写单元测试
- [x] 连接真实 MCP Server
- [x] 将 MCP 工具注册进 `ToolRegistry`
- [ ] 通过 `ReActAgent` 完成端到端调用

## 11. 当前理解检查

1. 为什么不能让 `ReActAgent` 直接处理 `CallToolResult`？
2. 为什么 `MCPTool` 继承 `Tool`，却不调用 `Tool.__init__()`？
3. 为什么 Agent 必须在 `async with Client(...)` 内运行？
4. 为什么 `load_mcp_tools()` 返回列表，而不是直接修改全局注册表？

## 12. convert_mcp_result：结构化结果

函数职责：只把 MCP 原始结果转换成字符串，不负责创建 `ToolResult`。

```python
def convert_mcp_result(result: CallToolResult) -> str:
    if result.structured_content is not None:
        return json.dumps(
            result.structured_content,
            ensure_ascii=False,
        )

    return ""
```

关键点：

1. 返回类型是 `str`，不是 `ToolResult`。
2. 使用 `is not None`，这样 `{}`、`[]`、`0` 和 `False` 仍会被视为有效结果。
3. `json.dumps()` 把 Python 对象转换成 JSON 字符串。
4. `ensure_ascii=False` 保留中文，不将中文转义为 Unicode 编码。
5. `ToolResult` 将在之后的 `MCPTool.execute()` 中创建。

已验证：

- 普通字典可以转换。
- 空字典可以转换，证明没有错误使用真假值判断。
- 中文列表可以转换并保留中文。

### 文本结果分支

当 `structured_content` 为 `None` 时，继续遍历 `result.content`：

```python
texts = []

for item in result.content:
    if isinstance(item, TextContent):
        texts.append(item.text)

if texts:
    return "\n".join(texts)
```

关键点：

1. `result.content` 是内容块列表，不保证每一项都是文本。
2. 使用 `isinstance(item, TextContent)` 后才能安全读取 `item.text`。
3. 保存的是 `item.text`，不是整个 `TextContent` 对象。
4. `texts` 是多段文本组成的列表，因此使用复数名称。
5. 多段文本使用换行连接，保留内容块之间的边界。

已验证：

- 单段文本。
- 多段文本。
- 文本与图片混合。
- 只有非文本内容。
- 同时存在结构化结果和文本时，结构化结果优先。

### 非文本和空内容分支

如果既没有结构化结果，也没有可提取的 `TextContent`，返回明确说明：

```python
return "MCP 工具没有返回可用的文本内容"
```

不返回空字符串，因为空工具消息无法帮助模型判断发生了什么。这里也不应写成“工具执行失败”，因为服务器可能成功返回了图片或音频，只是当前 MiniAgent 的 `ToolResult.content` 仅支持文本。

至此，`convert_mcp_result()` 的决策顺序为：

```text
structured_content 不为 None
    -> JSON 字符串

否则存在 TextContent
    -> 多段文本按换行拼接

否则
    -> 返回没有可用文本内容的说明
```

`convert_mcp_result()` 已完成最终验收。

## 13. MCPTool.execute

方法签名：

```python
async def execute(self, **kwargs) -> ToolResult:
```

使用 `**kwargs` 是为了匹配 `ToolRegistry` 的调用方式：

```python
await tool.execute(**arguments)
```

模型参数经过字典展开进入 `execute()`，随后重新收集为 `kwargs` 字典，并传给 MCP Client：

```python
result = await self.client.call_tool(
    self.name,
    arguments=kwargs,
)
```

完整执行逻辑：

```python
async def execute(self, **kwargs) -> ToolResult:
    try:
        result = await self.client.call_tool(
            self.name,
            arguments=kwargs,
        )
    except Exception as exc:
        return ToolResult(
            content=f"MCP 工具执行失败: {exc}",
            is_error=True,
        )

    return ToolResult(
        content=convert_mcp_result(result),
        is_error=result.is_error,
    )
```

这里有两类错误：

```text
通信或协议异常
    call_tool() 抛出异常
    -> except 转换为 ToolResult(is_error=True)

工具业务错误
    call_tool() 正常返回
    但 result.is_error=True
    -> 原样保留服务器的错误状态
```

不能在成功返回分支固定写 `is_error=False`，否则会丢失服务器返回的业务错误。

已验证：

- 正常文本结果。
- 正常结构化结果。
- MCP Server 返回业务错误。
- Client 抛出通信异常。
- Week 2 原有测试 84 项全部通过。

## 15. 正式单元测试

测试文件：

```text
tests/test_mcp.py
```

测试使用 `FakeClient` 代替真实 MCP Server，因此不需要网络、API Key 或外部进程。核心代码由学习者亲手实现，测试由协作者维护并在每次功能完成后补充。

当前覆盖：

- 结构化内容转 JSON。
- 空结构化内容不会被错误忽略。
- 多段文本按换行拼接。
- 非文本内容返回明确说明。
- MCP Tool schema 使用服务器定义。
- 工具名称和参数正确传给 `call_tool()`。
- 服务器业务错误状态得到保留。
- Client 异常转换成 `ToolResult`。
- 多个工具定义转换成多个 `MCPTool`。
- 空工具列表返回空列表。

测试结果：

```text
tests/test_mcp.py: 10 passed
完整测试集: 94 passed
```

## 16. 高德 MCP：创建 stdio 启动配置

示例文件：

```text
examples/check_amap_mcp.py
```

高德 Node.js MCP Server 的启动方式：

```text
npx -y @amap/amap-maps-mcp-server
```

本项目上一级 `.env` 使用 `AMAP_API_KEY`，高德 MCP 子进程要求 `AMAP_MAPS_API_KEY`。启动时只做进程内映射，不复制或打印密钥：

```python
server = StdioServerParameters(
    command="npx",
    args=["-y", "@amap/amap-maps-mcp-server"],
    env={
        **os.environ,
        "AMAP_MAPS_API_KEY": api_key,
    },
)
```

`StdioServerParameters` 只是服务器启动说明书，本身不会启动进程。字段含义：

- `command`：启动的程序。
- `args`：命令行参数。
- `env`：传给子进程的环境变量。

保留 `os.environ` 可以让子进程继续获得 PATH、Node 和 npm 所需的系统环境。

已验证：

```text
高德 MCP Server 启动配置创建成功
```

## 17. 连接真实高德 MCP Server

连接结构：

```python
async with Client(server) as client:
    tools = await load_mcp_tools(client)
```

`async with` 进入时根据 `StdioServerParameters` 启动 Node.js MCP Server 并建立 stdio 通信，退出时自动关闭连接和子进程。

真实连接结果：

```text
连接成功，共发现 12 个工具
maps_regeocode
maps_geo
maps_ip_location
maps_weather
maps_search_detail
maps_bicycling
maps_direction_walking
maps_direction_driving
maps_direction_transit_integrated
maps_distance
maps_text_search
maps_around_search
```

项目早期计划中的“验证 16 个工具”与当前服务器版本不一致。高德官方当前说明为 12 大核心服务，真实运行也发现 12 个工具，因此验收标准更新为“能够动态发现服务器当前提供的全部工具”，不把数量硬编码为 16。

这一结果同时完成了以下端到端验证：

```text
.env Key
-> StdioServerParameters
-> npx 启动高德 MCP Server
-> Client 建立连接
-> client.list_tools()
-> load_mcp_tools()
-> 12 个 MCPTool
```

## 18. 读取真实工具 Schema

真实 `maps_weather` 工具说明：

```json
{
  "type": "function",
  "function": {
    "name": "maps_weather",
    "description": "根据城市名称或者标准adcode查询指定城市的天气",
    "parameters": {
      "type": "object",
      "properties": {
        "city": {
          "type": "string",
          "description": "城市名称或者adcode"
        }
      },
      "required": ["city"]
    }
  }
}
```

从 schema 可以读出：

- 工具名是 `maps_weather`。
- 工具接收一个字符串参数 `city`。
- `city` 可以是城市名称或标准 adcode。
- `required` 中包含 `city`，因此调用时不能省略。

客户端应先读取 schema，再按照服务器给出的契约调用工具，不应凭经验猜测参数名和类型。

## 19. 第一次真实工具调用

调用方式：

```python
weather_result = await weather_tool.execute(city="北京")
```

真实调用链：

```text
MCPTool.execute(city="北京")
-> kwargs = {"city": "北京"}
-> client.call_tool("maps_weather", arguments=kwargs)
-> 高德 MCP Server
-> CallToolResult
-> convert_mcp_result()
-> ToolResult
```

运行结果：

```text
is_error = False
返回北京市未来四天的结构化天气预报
```

服务器返回的结构化数据成功通过 `json.dumps(..., ensure_ascii=False)` 转成中文 JSON 字符串。

### Client 生命周期错误

第一次调用曾返回：

```text
Client must be used within an async context manager
```

原因是 `MCPTool` 虽然仍然存在，但执行代码已经离开 `async with Client(...)`，Client 连接已关闭。

```text
MCPTool 对象存在
不等于
MCPTool 内保存的 Client 连接仍然存活
```

修复方法是让工具查找和执行都保持在 `async with` 的缩进范围内。修复后真实天气调用成功。

## 20. 接入现有 ToolRegistry

真实服务器返回的所有工具被注册进 Week 2 的注册表：

```python
registry = ToolRegistry()

for tool in tools:
    registry.register(tool)
```

天气工具通过注册表执行：

```python
weather_result = await registry.execute(
    "maps_weather",
    {"city": "北京"},
)
```

调用链：

```text
ToolRegistry.execute(name, arguments)
-> 按 name 找到 MCPTool
-> MCPTool.execute(**arguments)
-> Client.call_tool()
-> 高德 MCP Server
-> ToolResult
```

真实运行结果为 `is_error=False`，并返回北京市天气预报。这证明 `ToolRegistry` 不需要区分本地 Python 工具和 MCP 工具，Week 2 的抽象能够直接承载 Week 3 的 MCP 接入。

至此，MCP 第一阶段验收完成：

- MCP 2.x Client 可以启动高德 stdio Server。
- 可以动态发现当前服务器提供的 12 个工具。
- MCP 工具可以转换成 MiniAgent 的 `MCPTool`。
- MCP 工具可以注册到现有 `ToolRegistry`。
- 可以通过统一的 `registry.execute()` 完成真实工具调用。

至此，`MCPTool` 的 `__init__()`、`to_openai_schema()` 和 `execute()` 均已完成。

## 14. load_mcp_tools

这个函数负责把服务器提供的多个 MCP 工具定义转换成 `MCPTool` 列表：

```python
async def load_mcp_tools(client: Client) -> list[MCPTool]:
    result = await client.list_tools()

    tools = []

    for definition in result.tools:
        tool = MCPTool(
            client=client,
            definition=definition,
        )
        tools.append(tool)

    return tools
```

`client.list_tools()` 返回的是完整的 `ListToolsResult`，真正的工具定义列表位于 `result.tools`。

每个工具使用不同的 `definition`，但共享同一个 `client`：

```text
MCPTool(weather) --+
MCPTool(route)   ---+--> Client --> MCP Server
MCPTool(search) --+
```

这是因为它们来自同一个 MCP Server，需要通过同一条仍然存活的连接执行。

已验证：

- `list_tools()` 只调用一次。
- 两个工具定义转换成两个 `MCPTool`。
- 工具名称正确。
- 工具参数 schema 正确。
- 多个工具共享传入的 Client。
- 服务器返回空工具列表时得到 `[]`。
- Week 2 原有测试 84 项全部通过。

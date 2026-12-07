# 11 - 多 Agent 旅行规划器

> Week 3 Day 6 学习文档。目标是把已有模块组合成一个可运行的旅行规划场景，而不是重新实现底层框架。

## 1. Day 6 成品

新增：

```text
examples/travel_planner.py
```

它将串联：

- `LLMClient`：调用模型。
- `ReActAgent`：完成推理与工具循环。
- `MCPTool`：使用高德地图、天气、地点和路线能力。
- `AgentTool` 与 `Orchestrator`：由主控 Agent 调度专业 Agent。
- `FileMemory`：读取用户长期旅行偏好。
- Day 4 历史：支持同一运行过程中的连续追问。

## 2. 第一版架构

```text
用户需求 + FileMemory 中的旅行偏好
                |
                v
        Orchestrator 主控 Agent
           /             \
          v               v
地图信息 Agent          行程规划 Agent
高德 MCP 工具           无外部工具
          \               /
           v             v
             主控汇总答案
```

地图信息 Agent 负责查询天气、地点、距离和路线；行程规划 Agent 负责把已知信息组织成合理日程；主控 Agent 决定调用顺序并汇总最终答案。

## 3. 为什么从 `examples/` 开始？

Day 6 的重点是演示框架如何被组合使用，不是在核心包中新增通用底层能力。因此先把场景入口放在 `examples/travel_planner.py`：

- `miniagent/` 保存可复用框架代码。
- `examples/` 保存某个具体业务场景如何组装框架。

以后做 CLI 或 Web API 时，可以复用同一套核心模块，而不需要把“旅行”逻辑硬编码进 `ReActAgent`。

## 4. MCP Client 生命周期

`load_mcp_tools(client)` 创建的 `MCPTool` 保存了该 client。真正执行工具时仍要通过它调用 MCP Server，因此整个 Agent 运行必须放在：

```python
async with Client(server) as client:
    tools = await load_mcp_tools(client)
    # 创建 Agent
    # 在这里执行 agent.run(...)
```

离开 `async with` 后再调用 MCPTool，会因为 client 已关闭而失败。

## 5. 实现顺序

- [x] 创建旅行规划示例入口。
- [x] 加载 LLM 与高德配置。
- [x] 在 MCP 生命周期内加载工具。
- [x] 创建地图信息 Agent。
- [x] 创建行程规划 Agent。
- [x] 使用 `AgentTool` 注册专业 Agent。
- [x] 读取 FileMemory 并注入任务上下文。
- [x] 支持连续输入与退出。
- [x] 使用替身测试组合逻辑。
- [x] 使用真实模型完成一次旅行规划并检查回答。

每次只完成其中一个连接点。

## 6. 创建异步程序入口

```python
import asyncio


async def main() -> None:
    pass


if __name__ == "__main__":
    asyncio.run(main())
```

MCP 连接、模型请求和 Agent 执行都是异步操作，因此应用入口使用 `async def main()`。`asyncio.run()` 负责创建事件循环并运行它。

`if __name__ == "__main__"` 保证只有直接运行脚本时才启动程序；测试或其他模块导入 `travel_planner.py` 时不会自动连接 API。

已验证空入口运行后无报错并以退出码 0 结束。编写时曾将 `asyncio` 拼成 `asynci`，模块名和后续调用名称必须完全一致，否则导入阶段就会出现 `ModuleNotFoundError`。

## 7. 配置文件位置

当前 `.env` 位于：

```text
AI-Agent/.env
```

旅行脚本位于：

```text
AI-Agent/MiniAgent/examples/travel_planner.py
```

脚本不应依赖用户从哪个终端目录启动。应基于 `__file__` 计算配置路径：

```python
env_path = Path(__file__).resolve().parents[2] / ".env"
```

`resolve()` 得到脚本绝对路径，`parents[2]` 回到 `AI-Agent` 目录，再拼接 `.env`。

加载代码：

```python
env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(env_path)
```

已验证即使从 `AI-Agent` 外层工作目录启动脚本，也能加载 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL` 和 `AMAP_API_KEY`。验证只检查变量是否存在，不输出密钥值。

## 8. 初始化模型与高德配置

```python
llm_config = LLMConfig.load()
llm = LLMClient(llm_config)

amap_api_key = os.getenv("AMAP_API_KEY")
if not amap_api_key:
    raise RuntimeError("AMAP_API_KEY 未设置")
```

`.env` 先由 `load_dotenv()` 写入 `os.environ`，随后 `LLMConfig.load()` 读取模型配置，`os.getenv()` 读取高德配置。高德 Key 不属于模型连接参数，因此不放入 `LLMConfig`。

配置读取必须放在 `main()` 中并位于 `load_dotenv()` 之后。若在模块全局先调用 `os.getenv()`，脚本会在环境文件尚未加载时得到 `None`；而且其他代码只想导入该模块时，也会意外触发配置校验。调整后已验证脚本正常退出，且此阶段没有发送网络请求。

## 9. 描述高德 MCP Server

```python
server = StdioServerParameters(
    command="npx",
    args=["-y", "@amap/amap-maps-mcp-server"],
    env={
        **os.environ,
        "AMAP_MAPS_API_KEY": amap_api_key,
    },
)
```

这一步只创建启动参数对象，并未启动 Server。项目 `.env` 使用 `AMAP_API_KEY`，高德 MCP 子进程要求 `AMAP_MAPS_API_KEY`，因此需要显式映射。保留 `os.environ` 可以让子进程继续获得 `PATH` 等系统环境，否则可能无法找到 Node 或 npm。

括号内的参数和闭合符号按层级对齐。Python 在括号内允许较自由的缩进，但清晰的层级对后续 `async with` 生命周期非常重要。

## 10. 连接并加载真实 MCP 工具

```python
async with Client(server) as client:
    mcp_tools = await load_mcp_tools(client)
```

`Client.__aenter__()` 启动并连接子进程，`load_mcp_tools()` 请求工具清单并包装成 `MCPTool`。之后所有会调用这些工具的 Agent 代码都必须留在 `async with` 内；离开代码块后 client 与 Server 会被关闭。

曾将 `await` 单独放在行尾，导致 `SyntaxError`。`await` 后必须紧跟可等待表达式，可写成一行，或将函数调用放进括号后换行。

真实连接已成功，当前高德 Server 返回 12 个工具。沙箱内首次运行因 Windows 子进程权限失败，授权在沙箱外启动同一脚本后成功，说明该失败属于运行环境权限，不是业务代码错误。

## 11. 创建地图信息 Agent

```python
map_registry = ToolRegistry()
for tool in mcp_tools:
    map_registry.register(tool)

map_agent = ReActAgent(
    llm=llm,
    registry=map_registry,
    max_steps=6,
)
```

`ReActAgent` 依赖 `ToolRegistry` 提供统一的 schema 导出和按名称执行能力，不能直接接收普通工具列表。地图 Agent、Registry 和 MCPTool 都在 `async with Client(...)` 内创建并使用，确保工具执行期间 client 仍保持连接。

当前高德返回的 12 个工具全部注册给地图 Agent，它负责根据任务自行选择天气、地点、距离或路线工具。

## 12. 创建行程规划 Agent

```python
planner_registry = ToolRegistry()
planner_agent = ReActAgent(
    llm=llm,
    registry=planner_registry,
    max_steps=3,
)
```

规划 Agent 的 Registry 为空，因此它不能调用高德工具，只能根据收到的任务文本组织行程。它仍然提供异步 `run(str) -> str`，所以之后可以像地图 Agent 一样包装成 `AgentTool`。

两个 Agent 的 Registry 分开，主控才可以按职责选择：需要实时地点、天气或路线时调用地图 Agent；需要整理已知事实时调用规划 Agent。规划 Agent 不会自动看到地图 Agent 查到的结果，主控需要把相关结果写进交给它的 `task`。

## 13. 把专业 Agent 包装成工具

```python
map_tool = AgentTool(
    name="map_research",
    description="查询目的地天气、景点、距离和路线，返回查到的事实。",
    agent=map_agent,
)
planner_tool = AgentTool(
    name="plan_itinerary",
    description="根据任务中提供的旅行需求和已查询的事实，编排每日行程。",
    agent=planner_agent,
)
```

`name` 是主控调用时使用的工具名；`description` 帮助主控判断何时调用；`agent` 指定实际接收任务的专业 Agent。包装本身不会执行任务，只有主控发出工具调用后，`AgentTool.execute()` 才会把 `task` 转交给对应 Agent 的 `run()`。

### 问：这里是不是创建两个处理不同内容的 Agent 工具？

是。`map_agent` 和 `planner_agent` 已经在前面创建；这两段代码没有再创建新的 Agent，而是分别创建一个 `AgentTool` 包装器：

```text
map_tool     -> 内部引用 map_agent     -> 可使用高德工具查询事实
planner_tool -> 内部引用 planner_agent -> 根据已有事实编排行程
```

主控看到的是两个工具的 `name` 和 `description`，并据此决定调用哪一个。调用时 `AgentTool.execute(task=...)` 把任务字符串交给对应的 `agent.run(task)`。`description` 只是说明职责，不会自动保证规划 Agent 收到地图结果；主控仍需把结果写进交给规划 Agent 的任务中。

## 14. 创建主控 Agent

```python
orchestrator = Orchestrator(
    llm=llm,
    specialists=[map_tool, planner_tool],
    max_steps=8,
)
```

`Orchestrator` 将两个 `AgentTool` 注册给内部主控 `ReActAgent`。主控直接看到的工具只有 `map_research` 和 `plan_itinerary`；高德工具仅在地图 Agent 的 Registry 中。

```text
主控 ReActAgent
-> AgentTool.execute(task=...)
-> 对应专业 Agent.run(task)
-> 地图 Agent 需要事实时再通过 MCPTool.execute(...) 调用高德
```

主控、专业 Agent 和 MCP 工具是三层委派关系。`Orchestrator` 被创建时没有调用模型；只有执行 `orchestrator.run(...)` 才开始 ReAct 循环。

## 15. 读取长期旅行偏好

```python
memory_path = Path(__file__).resolve().parents[1] / "data" / "travel_memory.json"
memory = FileMemory(memory_path)
```

记忆文件路径固定在项目 `data/` 目录下。首次运行没有文件时从空字典开始；执行 `/remember 键=值` 后，`FileMemory.set()` 会写入文件，重启脚本仍能加载。

`build_task(user_input, memory)` 将当前问题和 `memory.data` 序列化为一段任务文本，传入 `orchestrator.run()`。这是记忆进入模型上下文的实际位置。单纯创建 `FileMemory` 或写入磁盘，模型并不会自动知道偏好。

该示例不会从普通聊天中自动提取偏好。需要用户显式输入 `/remember travel_style=轻松`。记忆文件 `data/travel_memory.json` 被加入 `.gitignore`，避免提交个人偏好。

## 16. 交互循环

进入 `async with Client(server)` 后调用 `chat(orchestrator, memory)`，因此用户输入和后续 MCP 工具调用都发生在连接有效期间。`chat()` 中每次调用同一个 `Orchestrator`，主控的 Day 4 历史会帮助理解连续追问。

可用命令：

```text
/remember 键=值   保存或更新偏好
/memory           查看当前文件记忆
/forget 键        删除一条偏好
/clear            清空主控和两个专业 Agent 的会话历史
/exit             退出并关闭 MCP 连接
```

`/clear` 不删除文件记忆；会话历史与长期记忆是两种不同状态。退出后重启，文件记忆保留，但 Agent 实例会重新创建，所以会话历史从空开始。

## 17. 验证状态

应用层替身测试覆盖任务中注入偏好、保存偏好、连续请求、清空历史和退出，共 2 项通过。全项目测试共 119 项通过。真实高德 MCP 启动与 `/exit` 退出检查通过，发现 12 个工具。

真实调用也已完成：一条天气请求经过主控 `map_research`、地图 Agent `maps_weather`，得到回答；一条北京一日游请求依次调用 `map_research`、多项高德地图工具及 `plan_itinerary`，最终生成行程。由此确认了主控、两个专业 Agent 和 MCP 工具的完整调用链。

真实回答仍需在 Day 7 检查事实质量。例如高德路线返回的步行距离与模型“出门即到、步行几分钟”的描述不完全一致，景点开放时间和票务也应以官方渠道复核。程序能够完成调用，不代表生成内容的每个事实都已经核实。

## 18. 建议的阅读顺序

1. 文件底部 `if __name__ == "__main__"`：找到程序入口。
2. `main()`：沿执行顺序看配置、文件记忆、MCP 生命周期和 Agent 组装。
3. `chat()`：看用户输入如何进入应用；普通需求如何调用主控。
4. `build_task()`：追踪长期记忆如何变成模型可见的任务文本。
5. `Orchestrator.run()`、`AgentTool.execute()`、`ReActAgent.run()`：追踪主控到专业 Agent、再到 MCP 工具的委派过程。

## Day 7 后续补充

本节前面的 119 项测试和命令列表记录的是 Day 6 当时的状态。Day 7 新增 `/json` 命令：普通问题仍返回自然语言；完成一次规划后输入 `/json`，会把上一份回答转换为 `CompleteTravelPlan`，经 Pydantic 校验后打印 JSON。格式错误时最多尝试修复 2 次；`/clear`、`/remember`、成功的 `/forget` 会清除上一份可导出的回答。

`CompleteTravelPlan` 要求至少一天行程，导出使用 `exclude_unset=True`，因此未填写的票价不会变成默认的 0。它检查的是结构，不是景点和路线的真实性。Day 7 全项目 127 项测试通过，真实多 Agent + MCP 行程和 `/json` 导出已跑通；详细问题与处理见 `12-day7-debugging.md`，面试复盘见 `笔记/Week3问题发现与解决-面试.md`。
6. 导入区：遇到不认识的名字时再回来看它来自哪里。

脚本已经完整，可逐行阅读。有疑问时把具体代码行或概念提出来，答案继续追加到本文档。

## 19. 学习问答：为什么连接后直接退出？

曾出现以下现象：

```text
正在连接高德 MCP Server...
连接成功，共发现 12 个工具
随后立即返回 PowerShell
```

原因是脚本只创建了 `orchestrator` 对象，却没有调用它，也没有进入读取用户输入的循环。Python 执行完 `async with` 后会关闭 MCP Client，然后 `main()` 正常结束。`Orchestrator(...)` 只完成组装，真正的工作从 `await orchestrator.run(task)` 开始。

修复方法是在 `async with Client(server)` 内调用 `await chat(orchestrator, memory)`。`chat()` 的 `while True` 等待用户输入；普通旅行问题交给主控，输入 `/exit` 才退出循环并关闭连接。

修复后已验证连接成功会出现 `你>` 提示，输入 `/exit` 可正常退出。运行命令必须在 PowerShell 提示符下整行输入：

```powershell
.\.venv\Scripts\python.exe .\examples\travel_planner.py
```

如果先只运行 `python.exe`，看到 `>>>` 就表示进入了 Python 交互模式；此时应先输入 `exit()` 返回 PowerShell，再运行完整命令。

## 20. 导入区速查

`travel_planner.py` 的 1-15 行只导入后面会用到的模块和类，不会因此自动连接模型或高德。

- `asyncio`：在脚本底部执行异步的 `main()`。
- `json`：把文件记忆转换成任务文本，以及显示 `/memory` 的内容。
- `os`：从环境变量读取 `AMAP_API_KEY`，并把环境传给 MCP 子进程。
- `Path`：基于脚本所在位置计算 `.env` 和记忆文件的路径。
- `load_dotenv`：把 `.env` 中的配置加载到环境变量。
- `Client`、`StdioServerParameters`：连接 MCP Server 及描述它的启动方式。
- `AgentTool`、`Orchestrator`、`ReActAgent`：构建主控与专业 Agent。
- `LLMConfig`、`LLMClient`：构建模型客户端。
- `FileMemory`：读取和保存长期旅行偏好。
- `load_mcp_tools`、`ToolRegistry`：发现并注册高德工具。

`from ... import ...` 只是把名字带入当前脚本；真正创建对象或发起连接发生在后面的 `main()` 中。

## 21. 按执行顺序阅读：程序入口

```python
if __name__ == "__main__":
    asyncio.run(main())
```

从 PowerShell 直接运行脚本时，`__name__` 为 `"__main__"`，条件成立。`asyncio.run(main())` 创建事件循环并运行异步 `main()`；然后才进入配置加载、MCP 连接和交互循环。

如果测试文件只导入 `travel_planner`，条件不成立，`main()` 不会启动。因此导入模块不会自动连接高德或读取用户输入。

## 22. 按执行顺序阅读：`main()` 的初始化

`main()` 的第一段对应脚本 80-90 行：

```python
env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(env_path)

memory_path = Path(__file__).resolve().parents[1] / "data" / "travel_memory.json"
memory = FileMemory(memory_path)
llm_config = LLMConfig.load()
llm = LLMClient(llm_config)
amap_api_key = os.getenv("AMAP_API_KEY")
if not amap_api_key:
    raise RuntimeError("AMAP_API_KEY 未设置")
```

执行顺序：

1. 根据脚本本身的位置找到外层 `AI-Agent/.env`，并加载其中的环境变量。
2. 在项目根目录的 `data/travel_memory.json` 处创建 `FileMemory`。它的构造函数会尝试读取已有文件；第一次运行没有文件时得到空记忆。
3. `LLMConfig.load()` 读取模型配置，`LLMClient(...)` 创建模型客户端对象；此时还没有向模型发送请求。
4. 读取高德 Key。缺失时及时抛出可理解的配置错误，避免稍后启动 MCP Server 才发现问题。

这里两个 `parents` 的数字不同：`parents[2]` 指向外层 `AI-Agent`，`parents[1]` 指向当前 `MiniAgent` 项目根目录。两条路径都根据 `__file__` 计算，不依赖 PowerShell 当前所在目录。

### 问：为什么把 `memory_path` 传给 `FileMemory`？

`FileMemory` 是通用的文件记忆类，它不知道旅行规划器应该把记忆放在哪个文件。应用层先选定 `data/travel_memory.json`，再将路径传给构造函数：

```python
memory = FileMemory(memory_path)
```

构造函数把路径保存为 `self.path`，并立即调用 `_load()` 从这个路径读取旧记忆。以后 `memory.set(...)` 通过 `_save()` 把新数据写回同一个路径。因此路径同时决定“从哪里恢复”和“往哪里保存”。

`memory_path` 本身只是一个 `Path` 对象，不包含记忆内容；真正的内容在 `FileMemory.data` 中。把路径由应用层传入，也使同一个类可以用于不同文件，而无须把旅行场景的文件名写死在 `FileMemory` 内部。

## 23. 组件串联复习：启动并发现 MCP 工具

阅读旅行脚本中的 `server = StdioServerParameters(...)` 到 `mcp_tools = await load_mcp_tools(client)`：

```text
StdioServerParameters
-> 描述启动命令、参数和子进程环境
-> async with Client(server)
-> 启动高德 MCP Server 并保持连接
-> load_mcp_tools(client)
-> client.list_tools() 请求工具定义
-> 每个定义包装成一个 MCPTool
-> 返回 list[MCPTool]
```

`StdioServerParameters` 只是配置对象，创建时不会调用高德。进入 `async with` 才建立连接；离开代码块会关闭连接。`load_mcp_tools()` 只发现和包装工具，不会执行天气或路线查询。

`MCPTool` 同时保存 `client` 和工具定义。之后真正执行工具时，其 `execute()` 会调用 `client.call_tool(...)`，再把 MCP 返回值转换为框架统一的 `ToolResult`。因此 Agent 运行必须仍在这个 `async with` 内。

### 问：`Orchestrator` 这个名字抽象，它实际上做什么？

可以先把它理解为“主控 Agent 的组装器”。当前实现只有两个实际动作：

1. 创建一个 `ToolRegistry`，把传入的 `AgentTool` 注册进去。
2. 用这个 Registry 和 LLM 创建一个主控 `ReActAgent`，保存在 `self.supervisor`；自己的 `run()` 只转调 `self.supervisor.run(user_input)`。

所以它不包含手写的“先查地图、再排行程”算法。主控 ReActAgent 调用模型，模型根据工具描述决定调用 `map_research` 或 `plan_itinerary`。`AgentTool.execute()` 再把任务交给对应专业 Agent，并把结果返回主控；主控可继续调用别的工具或给用户最终回答。

```text
orchestrator.run(用户需求)
-> supervisor.run(用户需求)
-> 模型选择 map_research / plan_itinerary
-> AgentTool.execute(task=...)
-> 专业 Agent.run(task)
-> ToolResult 回到 supervisor
-> supervisor 汇总回答
```

当前类主要把“注册专业 Agent + 创建主控 + 对外提供统一 run 接口”封装在一起。即使不用这个类，也可以在示例脚本里手动写相同的 Registry 和 ReActAgent 组装代码；保留它的价值是让这套多 Agent 组装方式可复用。

### 问：`Orchestrator` 和两个 `AgentTool` 到底有什么区别？

`AgentTool` 是**单个专业 Agent 的工具包装器**。一个实例只引用一个专业 Agent：`map_tool.agent is map_agent`，`planner_tool.agent is planner_agent`。它继承 `Tool`，提供 `to_openai_schema()` 让主控模型看见工具说明，提供 `execute(task=...)` 将一项子任务交给该专业 Agent。主控通过 Registry 调用它。

`Orchestrator` 是**主控的组装与运行入口**。它接收两个 `AgentTool`，把它们放入主控的 Registry，创建 `self.supervisor = ReActAgent(...)`，并提供面向应用的 `run(user_input)`。它本身不是 `Tool`，没有 `to_openai_schema()` 或 `execute()`；应用直接调用 `orchestrator.run(...)`。

```text
应用调用：orchestrator.run(用户需求)
主控选择：map_tool 或 planner_tool
工具转交：map_tool.execute(task=...) -> map_agent.run(task)
         planner_tool.execute(task=...) -> planner_agent.run(task)
```

所以 `AgentTool` 解决的是“主控如何调用某一个专业 Agent”；`Orchestrator` 解决的是“谁来持有主控，以及主控有哪些专业 Agent 可调用”。

## 25. 逐行阅读：进入交互循环

```python
await chat(orchestrator, memory)
```

`chat` 是本脚本前面定义的异步函数，形参是 `orchestrator` 和 `memory`。这里把已经创建好的主控对象与文件记忆对象传给它。`await` 使 `main()` 等待 `chat()` 结束；在此期间 `chat()` 可以持续读取用户输入、调用主控并输出回答。

这行仍位于 `async with Client(server)` 内，因此用户交互期间高德 MCP 连接保持有效。输入 `/exit` 或终端结束输入后，`chat()` 返回，程序才离开 `async with` 并关闭连接。

## 26. 逐行阅读：`chat()` 接收输入

```python
async def chat(orchestrator: Orchestrator, memory: FileMemory) -> None:
    print("输入旅行需求……")
    print("/clear 清空本次对话；/exit 退出。")

    while True:
        try:
            user_input = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见")
            return

        if not user_input:
            continue
```

`chat()` 接收已经创建的主控和记忆对象。它声明为异步函数，是因为后面会用 `await orchestrator.run(...)`。开头的 `print()` 只显示可用命令。`while True` 使程序处理多次输入；`input()` 等待终端输入，`.strip()` 去掉首尾空白。终端输入结束或用户按 Ctrl+C 时，函数打印“再见”并返回；空输入则用 `continue` 回到循环顶部，重新等待下一条输入。

## 27. 普通输入怎样到达模型？

跳过斜杠命令分支，普通旅行问题会走到：

```python
answer = await orchestrator.run(build_task(user_input, memory))
```

Python 先执行内层 `build_task(user_input, memory)`，将用户问题和 `memory.data` 组成一个字符串。然后把这个字符串传入 `orchestrator.run(...)`；`await` 等待主控完成。`Orchestrator.run()` 转调 `self.supervisor.run(...)`，主控 `ReActAgent.run()` 将任务封装成 `Message.user(...)`，连同已有会话历史和可用 `AgentTool` schema 交给 `LLMClient.complete()`。真正的模型网络请求发生在 `LLMClient.complete()` 内部调用 SDK 的 `chat.completions.create(...)` 时。

```text
input() 得到 user_input
-> build_task() 拼入旅行偏好
-> orchestrator.run(task)
-> supervisor.run(task)
-> Message.user(task) + 历史 + AgentTool 清单
-> llm.complete(...)
-> SDK 发出模型请求
```

模型最终返回文本后，`await` 表达式得到字符串并赋给 `answer`，最后 `print()` 显示给用户。如果中途抛异常，`except` 打印失败原因，`continue` 回到输入循环。

## 28. 问：需要做聊天网页来美化界面吗？

当前阶段不是必须。命令行版已能演示多 Agent、MCP、记忆和连续对话的核心链路；Day 7 应先处理事实一致性、错误恢复和完整验收。

如果希望简历项目更容易展示，核心稳定后可以增加一个轻量网页界面，至少显示用户与助手消息、输入框、旅行偏好、运行中状态和错误信息。界面只是新的入口，应继续调用现有的旅行规划组装逻辑，而不是重新实现 ReAct、MCP 或记忆。

可选实现路线：Streamlit 提供 `st.chat_input` 和 `st.chat_message` 等聊天组件；Gradio 提供快速封装聊天函数的 `ChatInterface`。选择任一方案即可，优先考虑与当前异步 MCP Client 的生命周期和会话状态如何配合。网页化是后续展示增强，不应被误认为 Agent 核心功能是否完成的标准。

### 问：规划 Agent 没有工具，为什么也要传 `ToolRegistry`？

`ReActAgent.__init__()` 的接口要求传入 `registry: ToolRegistry`，它在 `run()` 中总会调用 `registry.to_openai_schemas()`，需要执行工具时才调用 `registry.execute(...)`。因此规划 Agent 也要有 Registry，只是它保持为空：

```python
planner_registry = ToolRegistry()
planner_agent = ReActAgent(llm=llm, registry=planner_registry)
```

空 Registry 的 `to_openai_schemas()` 返回 `[]`；`LLMClient.complete()` 将空列表转换为 `tools=None` 传给模型。因此规划 Agent 只根据任务文本生成回答，不会看到高德工具。地图 Agent 的 Registry 则注册了 MCP 工具，可以查询事实。

使用同一个 `ReActAgent` 类使两个专业 Agent 都提供 `async run(str) -> str`，能被 `AgentTool` 统一包装。以后也可以专门实现一个无工具的 Agent，但当前示例无需增加新类。

## 24. 逐行阅读：模型配置

```python
llm_config = LLMConfig.load()
```

`LLMConfig.load()` 是类方法，会从当前环境变量读取 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL` 和 `DEEPSEEK_MODEL`，返回一个 `LLMConfig` 对象。前面的 `load_dotenv(env_path)` 已把外层 `.env` 加载到环境变量，所以这里能读到配置。这个调用只准备配置数据，没有向模型发送请求。

下一行：

```python
llm = LLMClient(llm_config)
```

`LLMClient.__init__()` 保存配置并创建底层 `AsyncOpenAI` 客户端对象。`llm` 是之后交给主控和专业 Agent 共用的模型访问对象。创建对象时没有向模型发消息；真正发请求发生在 `ReActAgent.run()` 调用 `await llm.complete(messages, ...)` 时。

接着是高德配置校验：

```python
amap_api_key = os.getenv("AMAP_API_KEY")
if not amap_api_key:
    raise RuntimeError("AMAP_API_KEY 未设置")
```

`os.getenv()` 从已加载的环境变量取出高德 Key；缺失时返回 `None`。`if not amap_api_key` 也会拦住空字符串。立即报错可以在启动 MCP 子进程之前指出配置问题。与 `LLMConfig` 分开，是因为模型配置和高德服务配置属于两个不同组件。

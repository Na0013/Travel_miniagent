# Week 4 Day 1 - CLI 接入旅行应用

## 本日目标

让 `miniagent.cli` 从输入回显变成可运行的旅行助手，同时保持旧示例与正式 CLI 使用同一套旅行规则。Day 2 再处理流式输出和工具调用展示。

## 为什么有两个入口

- `examples/travel_planner.py` 是学习和演示入口，使用普通 `input()`、`print()`。
- `miniagent/cli.py` 是包内的命令行入口，由 `pyproject.toml` 的 `miniagent = "miniagent.cli:main"` 指向，使用 Rich 的 `Prompt` 和 `Console`。
- `miniagent/travel_app.py` 放两个入口都要用的旅行规则：构造任务、清理旧会话、导出计划、组装 Agent 和处理聊天命令。

安装后的包不保证包含 `examples/` 目录，因此正式 CLI 不应从示例脚本导入业务逻辑。移动共用函数时，要同时移动它依赖的导入，并用已有测试确认行为没有改变。

## CLI 的调用顺序

```text
miniagent 命令 / python -m miniagent.cli
-> main() 用 asyncio.run() 启动 run_cli()
-> 加载配置、创建 FileMemory 和 LLMClient
-> async with Client(server) 保持 MCP 连接有效
-> load_mcp_tools() 发现地图工具
-> build_travel_orchestrator() 创建地图 Agent、规划 Agent 与主控
-> chat() 处理用户输入和命令
-> /exit 后离开 async with，关闭连接
```

`build_travel_orchestrator(llm, mcp_tools)` 只负责组装并返回主控，不在模块顶层自动运行。地图 Agent 的注册表有高德工具；规划 Agent 的注册表为空；主控注册的是包裹两位专业 Agent 的 `AgentTool`，不是直接注册专业 Agent。

## 为什么 `chat()` 接收输入输出函数

旧示例与 Rich CLI 的显示方式不同，但 `/remember`、`/forget`、`/clear`、`/json` 和普通问题的处理规则相同。`chat()` 因此接收可选的 `read_input`、`write_output`：旧示例默认使用 `input`、`print`；CLI 传入 Rich 的 `Prompt.ask` 和 `Console.print`。这让命令行为只有一份实现。

## 本次调试点

- `from miniagent.llm import LLMClient` 不是本项目的模块路径；实际路径是 `miniagent.core.llm`。复制函数时要核对其依赖。
- 函数外写 `await` 会触发语法错误；模块顶层调用尚未创建的 `llm` 会触发 `NameError`。函数负责定义，入口负责调用。
- `ReActAgent(...)` 的参数列表里不能插入三引号说明文字；说明应写在调用前的注释或函数文档中。
- `Orchestrator` 的 `specialists` 参数需要 `AgentTool` 列表。组装函数必须 `return` 创建好的对象，否则调用方得到 `None`。
- 当前环境限制 Python 创建 MCP 子进程与 pytest 默认临时目录；普通沙箱执行会报 `WinError 5`，在获准的环境中验证通过。这是执行权限问题，不是通过改 Agent 逻辑解决的。

## 验收与边界

- 全项目 129 项自动化测试通过；新增 CLI 替身测试覆盖连接生命周期、偏好写入和普通任务入口。
- 真实 CLI 连接高德 MCP Server，发现 12 个工具；一条简短天气请求经过主控、地图 Agent 和 `maps_weather` 后返回回答，并通过 `/exit` 正常关闭。
- 当前 CLI 的模型回答仍为非流式输出；ReAct 的工具事件已由 Rich 展示，见下方 Day 2 记录。长文本折行尚未打磨。

## Day 2 学习记录：工具调用可视化（已完成）

当前调用链是 `cli.py -> travel_app.chat() -> Orchestrator.run() -> ReActAgent.run() -> ToolRegistry.execute()`。`chat()` 只拿到最终字符串；`ReActAgent.run()` 内部却直接 `print()` 轮次和工具结果。因此要在 Rich CLI 中展示工具过程，首先需要让执行层把过程信息交给界面层。执行层负责产生工具开始、完成或失败等事实；CLI 负责决定如何显示。旧示例仍可使用普通输出。

`ReActAgent` 通过可选的 `on_tool_event` 回调发出 `start`、`success`、`error` 事件；事件包含工具名，结束事件还包含耗时和结果文本。主控和专业 Agent 共用回调，CLI 用 Rich 显示工具开始、完成、失败及耗时。旧入口不传回调仍可运行。CLI 不显示工具参数和成功时的原始结果，减少噪声和敏感信息暴露；动态名称及错误文本按普通文本渲染。

流式输出评估：`LLMClient.complete()` 目前等待完整的模型响应后才返回；ReAct 每一轮还可能是工具调用或中间响应。直接把 token 显示出来可能暴露中间推理内容，因此本日完成工具事件可视化，不伪装成模型流式输出。若后续要做真流式，需要设计“仅呈现最终答案”的响应接口，并处理工具调用的流式参数拼装。

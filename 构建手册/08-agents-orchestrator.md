# 08 - 多 Agent 调度

> Week 3 Day 3 学习文档。本文档会随着 `agents/orchestrator.py` 的实现逐步更新。

## 1. 今日范围

今天只学习和实现：

- 专业 Agent 的统一描述方式。
- 如何把专业 Agent 适配成主 Agent 可以调用的工具。
- Orchestrator 如何选择并调用专业 Agent。
- 多 Agent 调度的单元测试。

今天不实现：

- 对话历史管理（Day 4）。
- 文件记忆（Day 5）。
- 完整旅行规划案例（Day 6）。

## 2. 为什么需要多 Agent

单个 `ReActAgent` 可以使用很多工具，但随着任务和工具增多，会出现：

- 一个 Agent 的职责过多。
- 提示词越来越复杂。
- 所有工具都暴露给同一个模型，选择难度增加。
- 不同任务难以设置不同角色和处理策略。

多 Agent 将职责拆开：

```text
Orchestrator（主 Agent）
    -> WeatherAgent（天气）
    -> RouteAgent（路线）
    -> AttractionAgent（景点）
```

Orchestrator 负责选择和协调，专业 Agent 负责完成自己的子任务。

## 3. 第一版设计：Agent 作为 Tool

MiniAgent 已有稳定调用链：

```text
ReActAgent
    -> ToolRegistry
    -> Tool.execute()
    -> ToolResult
```

因此可以增加一个适配器，把专业 Agent 包装成工具：

```text
用户任务
    -> Orchestrator 的 ReActAgent
    -> AgentTool
    -> 专业 Agent.run(task)
    -> ToolResult
    -> Orchestrator 汇总回答
```

核心关系：

```text
AgentTool 是一种 Tool
AgentTool 拥有一个专业 Agent
```

这和 MCP 的设计相似：

```text
MCPTool 是一种 Tool，并拥有 Client
AgentTool 是一种 Tool，并拥有 Agent
```

主 Agent 不需要知道工具背后是普通函数、MCP Server，还是另一个 Agent。

## 4. 今日实现顺序

- [x] 定义专业 Agent 的最小接口。
- [x] 实现 `AgentTool.__init__()`。
- [x] 实现 `AgentTool.to_openai_schema()`。
- [x] 实现 `AgentTool.execute()`。
- [x] 实现 `Orchestrator`。
- [x] 编写单元测试。

## 5. 第一条设计原则

专业 Agent 的最小能力是：

```python
async def run(task: str) -> str:
    ...
```

Orchestrator 不应该依赖某个具体专业 Agent 类，只需要知道对方可以异步接收任务并返回文本。

实际定义：

```python
class RunnableAgent(Protocol):
    async def run(self, task: str) -> str:
        pass
```

已验证 `run()` 是异步方法。`Protocol` 使用结构化类型判断：对象不必显式继承 `RunnableAgent`，只要提供兼容的异步 `run()` 方法，就可以作为专业 Agent 使用。

核心结论：

> `RunnableAgent` 定义了 `AgentTool` 所需要的能力合同。任何提供兼容异步 `run(str) -> str` 方法的对象，即使没有继承 `RunnableAgent`，也在类型结构上符合这个合同。

这里判断的是对象具备什么能力，而不是它继承了哪个具体父类。类型注解主要帮助编辑器、类型检查器和代码阅读者理解约束；Python 运行时不会自动阻止不符合合同的对象被传入。

## 6. AgentTool.__init__

`AgentTool` 保存三个字段：

```python
class AgentTool(Tool):
    def __init__(
        self,
        name: str,
        description: str,
        agent: RunnableAgent,
    ) -> None:
        self.name = name
        self.description = description
        self.agent = agent
```

- `name`：主 Agent 调用专业 Agent 时使用的工具名。
- `description`：告诉主 Agent 这个专业 Agent 适合处理什么任务。
- `agent`：真正接收并执行子任务的对象。

`AgentTool` 与 `RunnableAgent` 是模块中的两个同级类。前者通过 `agent: RunnableAgent` 使用后者定义的能力合同，不是定义在 `RunnableAgent` 内部的嵌套类。

## 7. AgentTool.to_openai_schema

所有专业 Agent 统一接收一个自然语言子任务：

```json
{
  "task": "查询北京未来三天的天气，并给出穿衣建议"
}
```

`name` 和 `description` 帮助主 Agent 选择专业 Agent，`task` 用来传递具体工作内容。`task` 是必填字符串。

已验证生成的 schema 可以直接通过现有 `ToolRegistry.to_openai_schemas()` 导出。

## 8. AgentTool.execute

执行逻辑：

```python
async def execute(self, **kwargs) -> ToolResult:
    try:
        task = kwargs["task"]
        result = await self.agent.run(task)

        return ToolResult(content=result, is_error=False)
    except Exception as exc:
        return ToolResult(
            content=f"专业 Agent 执行失败: {exc}",
            is_error=True,
        )
```

使用 `**kwargs` 可以让缺少 `task` 的错误发生在方法内部，并被转换成 `ToolResult`；如果直接把 `task` 写成必填形参，参数绑定错误会在进入方法前抛出。

已验证：

- 正常委托任务并返回结果。
- 子任务原样传给专业 Agent。
- 缺少 `task` 时返回错误结果。
- 专业 Agent 抛异常时返回错误结果。

至此 `AgentTool` 已完整实现。

## 9. Orchestrator.__init__

`Orchestrator` 通过组合已有组件建立多 Agent 调度器：

```text
Orchestrator
-> supervisor: ReActAgent
-> registry: ToolRegistry
-> 多个 AgentTool
-> 多个专业 Agent
```

初始化时创建独立的 `ToolRegistry`，注册所有 `AgentTool`，再把同一个 Registry 交给主 `ReActAgent`。

已验证：

- 所有专业 Agent 工具成功注册。
- `supervisor` 和 `Orchestrator` 共享同一个 Registry。
- `max_steps` 正确传入主 Agent。
- 重名专业 Agent 沿用 `ToolRegistry` 的重复名称保护并抛出 `ValueError`。

## 10. Orchestrator.run

`Orchestrator` 对外提供稳定的运行接口：

```python
async def run(self, user_input: str) -> str:
    return await self.supervisor.run(user_input)
```

它把任务委托给内部主 `ReActAgent`。外部调用者不需要知道 Orchestrator 内部的 Registry 和 supervisor 结构。

完整委托链已经验证：

```text
用户输入
-> Orchestrator.run()
-> supervisor ReActAgent
-> 主 LLM 选择 ask_weather_agent
-> AgentTool.execute(task=...)
-> 专业 Agent.run(task)
-> ToolResult 回到 supervisor
-> 主 LLM 生成最终回答
```

假的主 LLM 在第 1 轮选择专业 Agent，第 2 轮读取专业结果并生成最终回答，测试通过。

## 11. Windows 日志兼容

真实委托测试发现 Windows GBK 终端不能编码 `✓`、`✗` 和 `→`，会导致业务逻辑正确但日志打印使程序崩溃。

日志标记改为 ASCII：

```text
[OK]
[ERR]
->
```

这样日志可以在不同终端编码下稳定输出。

## 12. 正式测试

测试文件：

```text
tests/test_orchestrator.py
```

覆盖 7 个场景：

- AgentTool schema。
- 正常委托任务。
- 缺少 task。
- 专业 Agent 抛异常。
- Orchestrator 注册和 max_steps。
- 专业 Agent 重名保护。
- 完整两轮多 Agent 委托。

测试结果：

```text
tests/test_orchestrator.py: 7 passed
tests/test_llm.py: 1 passed
完整测试集: 102 passed
```

## 13. 真实 LLM 接口契约修复

`ReActAgent` 会把自身的 `temperature` 传给：

```python
self.llm.complete(..., temperature=self.temperature)
```

原 `LLMClient.complete()` 没有接收和下传这个参数，使用真实 Client 时会发生接口错误。修复后：

```python
async def complete(
    self,
    messages,
    *,
    tools=None,
    temperature: float = 0.0,
) -> LLMResponse:
```

并继续传给底层 SDK：

```python
temperature=temperature
```

正式测试验证 `temperature=0.35` 确实到达 SDK 请求，而不是仅被上层接收后丢弃。

## 14. Day 3 验收

- [x] 定义专业 Agent 的统一能力合同。
- [x] 将专业 Agent 适配为 `AgentTool`。
- [x] 专业 Agent 可以进入现有 `ToolRegistry`。
- [x] `Orchestrator` 组装主 `ReActAgent` 和专业 Agent。
- [x] 主 Agent 可以选择专业 Agent 并读取返回结果。
- [x] 工具错误不会中断主循环。
- [x] 修复真实 LLM temperature 接口契约。
- [x] Windows 终端日志不再因 Unicode 标记崩溃。
- [x] 完整测试集 102 项通过。

## 15. 从用户输入到最终输出

示例用户需求：

```text
帮我判断北京未来三天是否适合旅游
```

### 第一步：进入 Orchestrator

外部调用：

```python
result = await orchestrator.run(
    "帮我判断北京未来三天是否适合旅游"
)
```

`Orchestrator.run()` 把输入交给内部主控 Agent：

```python
return await self.supervisor.run(user_input)
```

Orchestrator 自己不分析用户文字，它负责提供统一入口和组装好的多 Agent 系统。

### 第二步：主 ReActAgent 创建消息

主 Agent 创建：

```python
messages = [
    Message.user("帮我判断北京未来三天是否适合旅游")
]
```

然后从自己的 `ToolRegistry` 导出所有专业 Agent 的工具 schema。

### 第三步：主 LLM 选择专业 Agent

主 LLM 同时看到用户问题和专业 Agent 描述。例如：

```text
ask_weather_agent
负责天气查询和出行建议
```

模型判断需要天气信息，返回工具调用：

```python
ToolCall(
    name="ask_weather_agent",
    arguments={
        "task": "查询北京未来三天天气，并判断是否适合旅游"
    },
    id="call_weather_1",
)
```

### 第四步：主 Agent 记录工具调用

主 ReActAgent 将带有 `tool_calls` 的 assistant 消息加入 `messages`。这让下一轮模型知道该工具调用是它自己提出的。

### 第五步：ToolRegistry 找到 AgentTool

主 Agent 执行：

```python
result = await self.registry.execute(
    "ask_weather_agent",
    {
        "task": "查询北京未来三天天气，并判断是否适合旅游"
    },
)
```

Registry 按名称找到对应的 `AgentTool`，再调用它的 `execute()`。

### 第六步：AgentTool 委托专业 Agent

```python
task = kwargs["task"]
result = await self.agent.run(task)
```

`self.agent` 是创建 `AgentTool` 时绑定的具体专业 Agent，例如 `WeatherAgent`。

```text
ask_weather_agent
-> AgentTool
-> WeatherAgent.run(task)
```

### 第七步：专业 Agent 完成子任务

如果专业 Agent 也是 `ReActAgent`，它会运行自己的内层循环：

```text
WeatherAgent 收到子任务
-> 查看自己的工具
-> 选择 maps_weather
-> MCPTool 调用高德 MCP Server
-> 获取天气数据
-> 分析并返回天气结论
```

因此系统可以形成两层：

```text
主 ReActAgent
-> AgentTool
-> 专业 ReActAgent
-> MCPTool
-> 高德 MCP Server
```

### 第八步：专业结果返回主 Agent

`AgentTool` 将专业结果包装成：

```python
ToolResult(
    content="北京未来三天以晴天为主，适合户外旅行。",
    is_error=False,
)
```

主 Agent 再把结果转换成带有对应 `tool_call_id` 的 tool 消息，加入 `messages`。

### 第九步：主 Agent 进入下一轮

主 LLM 现在可以看到：

```text
原始用户问题
-> 自己发起的专业 Agent 调用
-> 专业 Agent 返回的结果
```

它可以继续调用路线 Agent、景点 Agent，或者直接生成最终答案。

当模型不再返回 `tool_calls` 时，主 ReActAgent 返回普通文本：

```text
北京未来三天天气晴朗，温度适宜，可以安排户外景点游览。
```

结果经 `Orchestrator.run()` 返回给最初的调用者。

### 完整链路

```text
用户输入
-> Orchestrator.run()
-> 主 ReActAgent
-> 主 LLM 选择 AgentTool
-> ToolRegistry.execute()
-> AgentTool.execute()
-> 专业 Agent.run()
-> 专业结果包装成 ToolResult
-> 回填主 Agent 的 messages
-> 主 LLM 读取专业结果
-> 生成最终回答
-> Orchestrator 返回给用户
```

两层 Agent 的职责：

```text
主 Agent
-> 决定任务交给哪个专业 Agent

专业 Agent
-> 决定为了完成子任务要调用哪些具体工具
```

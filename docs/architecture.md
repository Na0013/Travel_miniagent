# MiniAgent 架构设计

> 版本：2026-10-29
> 定位：从零实现的轻量级 AI Agent 框架 + 旅行规划应用
> 目标岗位方向：AI 应用开发 / Agent 工程

---

## 1. 项目定位

MiniAgent 用**原生 function calling** 实现 Agent 主循环，不依赖 LangChain / AutoGen 等框架。它解决的是三类工程问题：

1. **模型如何真正执行动作**：工具注册、Schema 自动生成、参数校验、结果回喂。
2. **模型输出如何可靠**：Pydantic 契约 + 错误翻译 + 有限重试。
3. **多来源信息如何组织**：MCP 接实时数据（高德）、本地资料检索（RAG）、多 Agent 分工。

对外交付的是一个能跑的旅行规划助手：用户给需求，主控调度专业 Agent 查实时地图、查资料、排行程，并支持 `/json` 导出结构化结果。

---

## 2. 技术边界（"从零"的范围）

| 允许使用 | 自己实现 |
|---|---|
| `openai` SDK（OpenAI 兼容接口） | ReAct 循环 |
| `pydantic`（数据校验） | 工具系统（注册 / Schema / 执行） |
| `mcp` SDK（MCP 协议） | 多 Agent 调度 |
| `sentence-transformers` / `faiss`（向量化与近邻检索） | 输出解析与校验重试层 |
| `rich`（CLI 渲染） | 会话历史与记忆管理 |
| `python-dotenv` | 检索工具与来源引用 |

**不用**：LangChain、AutoGen、hello-agents 等 Agent 框架。

面试口径：选择自研是为了理解循环机制并精确控制行为；生产环境会按需评估框架。

---

## 3. 目录结构

```
MiniAgent/
├── miniagent/
│   ├── core/
│   │   ├── message.py          Message / ToolCall（双向转换）
│   │   ├── config.py           LLMConfig（从 .env 读）
│   │   ├── trace.py            Agent 轨迹（轮次 / 工具 / 耗时 / 状态）
│   │   └── llm.py              LLMClient（AsyncOpenAI）/ LLMResponse
│   ├── tools/
│   │   ├── base.py             Tool / @tool / ToolResult / Schema 生成
│   │   ├── registry.py         ToolRegistry（注册、查找、执行）
│   │   └── mcp.py              MCPTool 适配器 / load_mcp_tools
│   ├── agents/
│   │   ├── react_agent.py      ReActAgent（循环、历史、工具事件）
│   │   └── orchestrator.py     AgentTool / RunnableAgent / Orchestrator
│   ├── models/
│   │   └── schemas.py          数据契约、错误翻译、校验重试
│   ├── memory/
│   │   ├── file_memory.py      FileMemory（偏好，JSON）
│   │   └── session_store.py    SessionStore（会话与消息，SQLite）
│   ├── knowledge/
│   │   ├── loader.py           Markdown 分段 + 关键词提取
│   │   └── search.py           检索工具（Embedding + FAISS + 来源）
│   ├── travel_app.py           旅行应用：任务构造、命令、结构化导出
│   └── cli.py                  Rich CLI 入口
├── examples/
│   ├── travel_planner.py       多 Agent 旅行规划示例（脚本版）
│   ├── evaluate_retrieval.py   检索评测（Hit@k / MRR / 拒答）
│   ├── d4_embedding_demo.py    Embedding 演示
│   ├── d4_faiss_demo.py        FAISS 演示
│   └── d5_retrieval_compare.py 关键词 vs 向量对比
├── data/
│   ├── travel_docs/            本地旅行资料 + manifest.json
│   └── eval/                   检索评测集
├── tests/                      167 个测试
├── docs/                       架构、范围、评测记录
└── 构建手册/                    逐组件重建手册（学习用）
```

---

## 4. 分层架构

```
                    ┌─────────────────────────┐
                    │        cli.py           │  Rich 交互 / 工具事件展示
                    └───────────┬─────────────┘
                                │
                    ┌───────────▼─────────────┐
                    │      travel_app.py      │  命令、偏好、/json 导出
                    └───────────┬─────────────┘
                                │
                    ┌───────────▼─────────────┐
                    │      Orchestrator       │  主控 Agent
                    │  ┌───────────────────┐  │
                    │  │ map_research      │──┼── ReActAgent + MCPTool
                    │  │ lookup_travel_docs│──┼── ReActAgent + 检索工具
                    │  │ plan_itinerary    │──┼── ReActAgent（无工具）
                    │  └───────────────────┘  │
                    └───────────┬─────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
┌───────────────┐     ┌─────────────────┐     ┌─────────────────┐
│ LLMClient     │     │ ToolRegistry    │     │ Message/ToolCall│
│ LLMResponse   │     │ Tool / MCPTool  │     │ tool_call_id 配对│
└───────┬───────┘     └────────┬────────┘     └─────────────────┘
        │                      │
        ▼                      ▼
┌───────────────┐     ┌──────────────────────┐
│ LLMConfig     │     │ Tool.execute          │
│ .env          │     │ 同步/异步分发 + 错误包装│
└───────────────┘     └──────────┬───────────┘
                                 │
                     ┌───────────┴────────────┐
                     ▼                        ▼
              ┌─────────────┐          ┌──────────────┐
              │ 高德 MCP    │          │ 本地资料检索  │
              │ stdio 子进程│          │ FAISS + 来源  │
              └─────────────┘          └──────────────┘
```

---

## 5. 核心组件

### 5.1 Message / ToolCall（`core/message.py`）

- `ToolCall.arguments` 内部是 **dict**，出入 API 时与 JSON 字符串互转。
- `Message.to_openai_dict()` 按角色决定字段：`tool_calls` 非空才输出；`tool_call_id` 只在 `role="tool"` 时输出。
- 工厂方法 `user()` / `assistant()` / `tool_result()` 固定参数顺序，减少 `content` 与 `tool_call_id` 写反。

### 5.2 LLMClient（`core/llm.py`）

- 用 `AsyncOpenAI`：同步客户端会阻塞事件循环，多 Agent 并发会退化成串行。
- `LLMResponse` 把 SDK 的四层嵌套压平成 `content` + `tool_calls`，并在这一层完成 `ToolCall` 转换（SDK 细节不外泄）。
- `temperature` 是调用参数，不进 `LLMConfig`；模型名归 `LLMConfig`。

### 5.3 工具系统（`tools/base.py`、`tools/registry.py`）

- `@tool` 用 `inspect.signature` + docstring 生成 OpenAI Schema；`Args:` 里的说明成为参数描述。
- `Tool.execute` **绝不抛异常**：失败转 `ToolResult(is_error=True)`，错误信息回喂给模型自纠。
- **超时**：每个工具有 `timeout`（默认 30 秒）；同步工具放到线程执行，超时才会真正生效。
- **失败分类**：`ToolResult.error_type` 区分 `timeout / exception / not_found / mcp_error / mcp_connection / empty`，日志和评测可以据此统计，而不是只看 `is_error`。
- `ToolRegistry.get()` 抛 `KeyError`（面向开发者），`execute()` 返回错误（面向模型）。
- `register` 重名默认报错（fail fast），`replace=True` 才覆盖。

### 5.4 ReActAgent（`agents/react_agent.py`）

- 每轮：调模型 → 无 `tool_calls` 则返回 → 否则回填**一条** assistant（含全部 `tool_calls`）+ **N 条** tool 结果 → 下一轮。
- `max_steps` 限制模型轮次（注意不是工具调用次数）。
- 会话历史 `history` 只保存"用户消息 + 最终助手消息"，按 `max_history_turns` 裁剪。
- `on_tool_event` 回调暴露 `start/success/error` 与耗时，CLI 用它渲染工具调用。
- `last_trace`：一次 `run` 的结构化轨迹（轮次、每次工具调用的名称/耗时/状态/失败分类），供调试和评测读取；日志走 `miniagent.agent` logger，**不记录配置和 API Key**。

### 5.5 Orchestrator（`agents/orchestrator.py`）

- `RunnableAgent` 是结构化协议：有 `async run(str) -> str` 即可被 `AgentTool` 包装。
- `AgentTool` 继承 `Tool`，把一次 Agent 调用暴露成 `{task: str}` 的工具。
- 主控也是 `ReActAgent`，专家 Agent 就是它的工具；调度顺序由模型决定。

### 5.6 MCP 适配（`tools/mcp.py`）

- `load_mcp_tools(client)` 把 MCP 工具定义转换为 `MCPTool`。
- `MCPTool` 持有 **client 引用**，所以加载、组装、执行必须都在同一个 `async with Client(...)` 内；否则报 "Client must be used within an async context manager"。
- stdio 子进程不继承父进程环境变量，高德 Key 必须通过 `env=` 显式传入。
- `convert_mcp_result` 优先取 `structured_content`，否则拼接 `TextContent`。

### 5.7 数据契约（`models/schemas.py`）

三层防线：

1. **契约**：Pydantic 模型 + `Field` 约束；`mode="before"` 的 validator 清洗模型常见噪音（如 `"25℃"`）。
2. **错误翻译**：把 Pydantic 英文错误翻成中文，带字段路径、实际值、上下限、枚举候选。
3. **校验重试**：`validate_or_retry_async` 把错误 + 原始任务发回模型修复，最多 2 次，超限抛 `ContractError`。

应用侧用 `CompleteTravelPlan` 强制至少一天行程，`/json` 导出时 `exclude_unset=True` 避免把默认 0 当成真实票价。

### 5.8 记忆（`memory/`）

- **FileMemory**：旅行偏好，JSON 文件持久化；`set/delete/clear` 立即落盘。
- **SessionStore**：会话与消息，SQLite（`sessions` / `messages` 两张表）。持久化主控对话历史，按 `(session_id, seq)` 排序；每轮整体替换（历史有长度上限）。
- **职责划分**：偏好是全局的（跨会话），会话是独立的；不把偏好塞进 messages 表，也不把对话塞进偏好文件。
- **只持久化主控历史**：专业 Agent 视为无状态工人，每次请求重新组装；代价是专家 Agent 不保留自己的上下文。
- 偏好变更（`/remember`、`/forget`）与 `/clear` 会同时清空主控、专家历史和当前会话记录，避免旧偏好残留在上下文里。
- SQLite 当前是单进程使用，没有并发写保护和锁重试；多用户/并发场景需要升级（连接池、WAL、或换 PostgreSQL/MySQL）。

### 5.9 旅行资料检索（`knowledge/`）

- `loader.read_sections` 按 `##` 分小节、按空行分段；`extract_keywords` 生成中文二字组合（关键词基线）。
- `search.py`：
  - manifest.json 维护 `source_id / title / source_url / recorded_at / note`；
  - 片段带 `chunk_id`、小节、来源，保证可追溯；
  - Embedding 模型与 FAISS 索引**延迟导入 + 进程内缓存**；
  - `MIN_RELEVANCE = 0.45` 过滤明显无关候选；没有命中时返回"资料未覆盖"且不给链接。
  - **限定词一致性检查**：`QUALIFIER_GROUPS`（旺季/淡季、园区/单独收费景点）+ `qualifier_conflict()`；问题提到某组限定词时，片段必须包含问题提到的词，否则丢弃。这是**领域规则**，用于挡住“语义近但事实边界不同”的候选，换领域需重新配置。

### 5.10 旅行应用与 CLI（`travel_app.py`、`cli.py`）

- 命令：`/remember` `/memory` `/forget` `/clear` `/json` `/exit`（`/json` 与 `/clear` 语义见代码）。
- `build_task` 把偏好与路由规则写进任务：资料类先查 `lookup_travel_docs`，实时信息查 `map_research`，排程查 `plan_itinerary`。
- `cli.py` 负责 MCP 连接、Rich 渲染与工具事件展示。

---

## 6. 关键数据流

### 6.1 单 Agent + 工具

```
用户输入
  → Message.user
  → LLMClient.complete(messages, tools=schemas)
  ← LLMResponse(tool_calls=[...])
  → ToolRegistry.execute(name, args)
  → Tool.execute(**args) → 真实函数
  ← ToolResult(content)
  → Message.tool_result(tool_call_id, content)
  → 回到 LLMClient.complete（下一轮）
  ← LLMResponse(content=最终答案)
```

### 6.2 多 Agent + MCP + RAG

```
主控 ReActAgent
  ├─ map_research(city=北京)        → 地图 Agent → 高德 MCP 工具 → 事实
  ├─ lookup_travel_docs(task=...)   → 资料 Agent → 检索工具 → 片段 + 来源
  └─ plan_itinerary(task=事实+需求) → 计划 Agent → 行程文本
  → 主控汇总 → /json → CompleteTravelPlan 校验导出
```

### 6.3 MCP 生命周期

```
async with Client(server) as client:      # 子进程在此启动
    mcp_tools = await load_mcp_tools(client)
    orchestrator = build_travel_orchestrator(llm, mcp_tools)
    await chat(orchestrator, memory)      # 工具调用必须仍在这个 with 内
```

---

## 7. 设计决策与取舍

| 决策 | 理由 | 代价 |
|---|---|---|
| 自研 ReAct 循环 | 理解底层、行为可控 | 需要自己处理协议细节（配对、回填） |
| `Tool.execute` 永不抛异常 | 错误回喂让模型自纠 | 开发者需要靠日志发现问题 |
| `get` 抛异常 / `execute` 返回错误 | 区分"写代码的人"和"运行时模型" | 接口语义需要团队约定 |
| 一条 assistant + N 条 tool | 忠于模型的一次回应 | 容易写成 N 条 assistant（已用测试锁住） |
| 模型名归 `LLMConfig` | 换 provider 只改配置 | Agent 不能按调用切换模型 |
| 历史只存用户/助手消息 | 控制上下文长度 | 工具调用细节不保留 |
| 检索索引进程内缓存 | 避免每次调用重建 | 资料更新需重启进程 |
| 相似度阈值拒答 | 防止把无关片段当证据 | 阈值需数据校准，挡不住"语义近但事实错" |
| 文件记忆 + 清空历史 | 简单、可解释 | 无多会话隔离、无并发写保护 |

---

## 8. 可靠性设计

1. **协议层**：`tool_call_id` 严格配对；assistant 消息必须回填。
2. **工具层**：异常转 `ToolResult`；MCP 连接失败与工具失败都变成可回喂的错误。
3. **契约层**：Pydantic 校验 + 中文错误 + 有限重试。
4. **检索层**：来源字段（URL / 记录日期 / 说明）+ 阈值 + 未命中明确拒答。
5. **测试层**：167 个测试覆盖循环、配对、历史、契约、MCP、记忆、CLI、检索格式化、超时/失败分类、轨迹日志与评测指标。

---

## 9. 已知边界（不写成已实现能力）

- 记忆拆成文件偏好 + SQLite 会话；SQLite 单进程使用，无并发写保护。
- SQLite 只存主控历史，专业 Agent 不保留自己的上下文。
- `max_steps` 限制模型轮次，不限制单轮工具调用数量（无成本预算）。
- 没有程序化事实核验：回答可能把未返回的信息写成已确认。
- 主控的专业 Agent 调用顺序由模型决定，代码不保证"先查证据再规划"。
- 结构化输出只校验格式，不校验字段间语义或与外部事实的一致性。
- 检索评测集 v2 为 28 条问题 / 17 个片段，指标不能外推；限定词检查是针对该语料的领域规则，有过拟合风险。
- 无 README 之外的部署说明；无 Web 界面。

---

## 10. 验证现状

| 项 | 结果 |
|---|---|
| 单元测试 | 167 passed |
| 检索评测 | v2（17 片段 / 28 问题）：关键词 Hit@1 0.739 / MRR 0.848；向量 0.565 / 0.710；向量+限定词 0.739 / 0.812；无答案误报 1.000 / 0.600 / 0.400。v1 冻结可复现（见 `docs/week6-retrieval-baseline.md`） |
| 真实调用 | Week 3 曾跑通多 Agent + 高德 MCP 与 `/json` 导出；本轮离线环境未能复跑 |
| 运行环境 | conda env `miniagent`（Python 3.12），`pip install -e .` |



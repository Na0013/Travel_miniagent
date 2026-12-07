# MiniAgent 项目计划书

> **目标**：4 周内做出一个能写进简历、能在面试中讲透的 AI Agent 项目
> **目标岗位**：AI 应用开发 / Agent 工程师
> **投入**：每天 2~3 小时，持续 4 周
> **策略**：自己从零写（不是读别人源码），nanobot 只作参照

---

## 一、为什么是这个方案

### 简历项目需要三样东西

| 要素 | 说明 | 本方案如何满足 |
|---|---|---|
| **可量化的产出** | 做了什么具体东西 | 一个完整的 Agent 框架 + 应用 |
| **可展示的证据** | GitHub 仓库 / demo | 推到 GitHub，带 README 和示例 |
| **能深挖的技术故事** | 难点、选型、解决过程 | 每行代码自己写的，细节都答得上 |

### 为什么"自己写"比"读源码"强 10 倍

| | 读 nanobot 源码 | 自己从零写 |
|---|---|---|
| 简历写法 | "阅读并分析开源项目源码" ❌ | "从零实现 Agent 框架，未依赖成熟框架" ✅ |
| 面试追问 | "你负责了什么？"→ 答不上 | 每个细节都是你写的 |
| 体现能力 | 学习能力 | **架构设计 + 工程实现能力** |

### nanobot 的定位：参照物

读它是为了**看真实项目怎么组织代码**，然后把思路用在自己项目里——**不是主角**。

---

## 二、最终产出

### 项目名
`MiniAgent`（轻量级 AI Agent 框架）

### 功能清单（每一项都是面试考点）

- [ ] 从零实现 ReAct 循环（不依赖 LangChain 等框架）
- [ ] 工具系统：注册 + Schema 自动生成 + 执行
- [ ] MCP 集成：接入真实 MCP Server（高德 16 工具）
- [ ] 多 Agent 协作：专职 Agent + 主控调度
- [ ] 结构化输出 + Pydantic 校验（**重点突出**）
- [ ] 会话历史 + 简单记忆
- [ ] 多模型支持（OpenAI 兼容，配置切换）
- [ ] CLI 交互界面
- [ ] README + 架构图 + 可运行示例

### 交付物

1. **GitHub 仓库**（代码 + README + 架构文档）
2. **可运行示例**：`examples/travel_planner.py`（多Agent旅行规划）
3. **架构设计文档**
4. **简历项目经历文案** + 面试问答准备

---

## 三、技术边界（"从零"的范围）

面试必问："为什么不用 LangChain？"——所以要提前定好边界。

| 可以用 ✅ | 必须自己实现 ❌ |
|---|---|
| `openai` SDK（调 LLM） | ReAct 循环 |
| `pydantic`（数据校验） | 工具系统（注册/发现/Schema） |
| `mcp` SDK（MCP 协议） | 多 Agent 调度 |
| `rich`（CLI 界面） | 输出解析与校验层 |
| `fastapi`（如需 Web） | 会话/记忆管理 |
| ~~LangChain~~ ~~AutoGen~~ ~~hello-agents~~ | — |

**标准答案**（面试用）：
> "我选择自己实现循环和工具系统，一是想理解 Agent 的底层运行机制，二是避免框架的过度抽象导致行为不可控。实际生产中我会评估是否用框架，但在学习和需要精确控制行为的场景下，自研更合适。"

---

## 四、目标架构（Week 1 的产出雏形）

### 目录结构

```
miniagent/
├── README.md                       # 项目说明 + 快速开始
├── requirements.txt
├── docs/
│   └── architecture.md             # 架构文档（简历素材）
├── examples/
│   └── travel_planner.py           # 多Agent旅行规划示例
├── miniagent/
│   ├── __init__.py
│   ├── core/
│   │   ├── llm.py                  # LLM客户端（多provider，配置切换）
│   │   ├── message.py              # 消息结构（role/content）
│   │   └── config.py               # 配置管理（读.env）
│   ├── agents/
│   │   ├── base.py                 # Agent抽象基类
│   │   ├── react_agent.py          # ★ ReAct循环实现
│   │   └── simple_agent.py         # 简单Agent（单轮+工具）
│   ├── tools/
│   │   ├── base.py                 # 工具基类 + schema
│   │   ├── registry.py             # 工具注册表
│   │   └── mcp.py                  # MCP集成
│   ├── models/
│   │   └── schemas.py              # Pydantic数据契约
│   └── cli.py                      # CLI入口
└── tests/
```

### 核心数据流

```
用户输入
   ↓
Agent.run()                          ← agents/react_agent.py
   ├─ 构建 messages（system + user）
   ├─ while 循环：
   │    ├─ 调 LLM                      ← core/llm.py
   │    ├─ 解析输出（工具调用 or 最终答案）
   │    ├─ 若调工具 → 执行 → 结果回喂     ← tools/
   │    └─ 若最终答案 → 退出循环
   └─ 返回结果
   ↓
（多Agent场景）主控调度多个Agent        ← examples/
   ↓
结构化输出 + Pydantic 校验             ← models/schemas.py
   ↓
CLI 展示                              ← cli.py
```

---

## 五、4 周详细计划

### 📅 Week 1：参照 + 设计（搞清"真实项目长什么样"）

| 天 | 任务 | 勾选 |
|---|---|---|
| D1 | 安装 nanobot（`pip install nanobot-ai` / `uv tool install`），配 Key（用 DeepSeek） | [x] 已从官方 PyPI 安装；Key 待你本地配置 |
| D2 | 跑通：`nanobot -m "Hello!"`，打开 WebUI（`nanobot webui`），看它调用工具 | [ ] 缺 API Key，待补 |
| D3 | 读 `nanobot/agent/runner.py`（**核心：模型/工具循环**），记笔记 | [x] `MiniAgent/docs/week1-nanobot-notes.md` |
| D4 | 读 `nanobot/agent/tools/`（base/registry/schema）+ `tools/mcp.py` | [x] 同上 |
| D5 | 设计自己的框架：确定目录结构、核心类、数据流 | [x] 见架构文档第 2–3、7 节 |
| D6 | 写架构设计文档 | [x] `MiniAgent/docs/architecture.md` |
| D7 | 初始化 GitHub 仓库 + 搭项目骨架（空文件+接口定义） | [x] 骨架已具备；本机未装 git，GitHub 待环境就绪后推 |

**Week 1 验收**：能讲清 nanobot 的核心循环 + 有自己项目的架构文档

---

### 📅 Week 2：核心实现（最难也最关键）

| 天 | 任务 | 勾选 |
|---|---|---|
| D1 | `core/llm.py`：封装 OpenAI 兼容接口，支持切换模型和 provider | [ ] |
| D2 | `tools/base.py` + `tools/registry.py`：工具基类和注册表 | [ ] |
| D3 | `agents/react_agent.py`：**ReAct 主循环**（调LLM→解析→执行→回喂） | [ ] |
| D4 | 输出解析：从 LLM 文本里解析工具调用（对照你手搓的 ReAct） | [ ] |
| D5 | `models/schemas.py`：Pydantic 数据契约 | [ ] |
| D6 | 校验层：结构化输出校验 + 失败重试 + 兜底 | [ ] |
| D7 | 整合测试：跑通「单Agent + 工具调用 + 结构化输出」 | [ ] |

**Week 2 验收**：`python -m miniagent "北京天气怎么样"` 能跑通（含工具调用）

---

### 📅 Week 3：进阶功能

| 天 | 任务 | 勾选 |
|---|---|---|
| D1 | `tools/mcp.py`：MCP 协议集成（连接 MCP Server） | [x] |
| D2 | 接入高德 MCP Server，实际发现 12 个工具 | [x] |
| D3 | 多 Agent 支持：专职 Agent + 主控调度 | [x] |
| D4 | 会话历史管理（messages 累积 + 长度控制） | [x] |
| D5 | 简单记忆（文件持久化） | [x] |
| D6 | 串联：多 Agent 旅行规划场景 | [x] |
| D7 | 调试 + 修 bug | [x] |

**Week 3 验收**：`examples/travel_planner.py` 跑通（多Agent + MCP + 结构化输出）

---

### 📅 Week 4：产品化 + 简历化

| 天 | 任务 | 勾选 |
|---|---|---|
| D1 | `cli.py`：CLI 交互界面（用 `rich`） | [x] |
| D2 | 打磨 CLI（流式输出、工具调用可视化） | [ ] |
| D3 | README（项目介绍 + 架构图 + 快速开始 + 示例） | [x] |
| D4 | 代码整理：删死代码、统一风格、补注释 | [ ] |
| D5 | 推送 GitHub（含 docs/ 和 examples/） | [ ] |
| D6 | **写简历项目经历**（见第八节模板） | [ ] |
| D7 | **准备面试问答**（见第七节清单） | [ ] |

**Week 4 验收**：GitHub 上有完整项目 + 简历文案 + 面试问答

---

## 六、里程碑（4 个）

| 里程碑 | 时间 | 验收标准 |
|---|---|---|
| **M1 设计完成** | Week 1 末 | 架构文档 + GitHub 骨架 |
| **M2 核心跑通** | Week 2 末 | 单Agent + 工具调用 + 校验 能跑 |
| **M3 功能完整** | Week 3 末 | 多Agent + MCP + 旅行规划 demo 跑通 |
| **M4 可展示** | Week 4 末 | GitHub 完整项目 + 简历文案 |

---

## 七、面试准备清单

### 必答问题

| 问题 | 你的答案要点 |
|---|---|
| 介绍你的项目 | 定位 + 架构 + 解决的核心问题 |
| ReAct 循环怎么实现的？ | Thought→Action→Observation，代码如何解析、如何回喂 |
| 为什么不用 LangChain？ | 想懂底层机制 + 精确控制行为（第三节的标准答案） |
| **怎么保证 LLM 输出可靠？** | **Pydantic 校验 + 失败重试 + 兜底**（你的实战经验） |
| MCP 是什么？怎么接入？ | 协议 + auto_expand 机制 + stdio 通信（你验证过） |
| 多 Agent 怎么协作？ | 专职分工 + 主控调度 + 结果传递（你写过 mini） |
| 遇到过什么难点？ | 讲真实踩坑（prompt 格式、字段对不上、校验迭代） |
| 异步怎么用的？ | async/await + asyncio.gather 并发（你写过 test2） |

### 你已有的素材（第13章 + mini 实战）

- ✅ 手搓 ReAct 循环（北京/上海都验证）
- ✅ 多Agent协作（mini_multi_agent.py）
- ✅ MCP 实战（auto_expand 0/1/16 实验、共享实例、expandable）
- ✅ Pydantic 实战（手写9个模型 + field_validator）
- ✅ 踩坑经验（prompt 格式不一致、校验迭代3轮）
- ✅ 排障经验（uvx 缺失、高德Key平台、stdio）

**这些全是面试素材**，别的候选人未必有。

---

## 八、简历文案模板（Week 4 填）

> **MiniAgent — 轻量级 AI Agent 框架**（个人项目）
> GitHub: [链接]
>
> - 从零实现 ReAct 循环与工具调用机制，未依赖 LangChain 等成熟框架，深入掌握 Agent 底层运行原理
> - 设计工具系统（注册 / 发现 / Schema 自动生成），集成 MCP 协议接入高德地图 16 个工具
> - 实现多 Agent 协作调度，完成旅行规划场景落地，端到端跑通「并行查数据 → 整合 → 结构化输出」
> - 使用 Pydantic 构建数据契约层，通过校验 + 重试 + 兜底解决 LLM 输出结构不稳定的工程问题
> - 技术栈：Python · MCP · Pydantic · OpenAI 兼容 API · Rich(CLI)

**（按实际完成情况调整）**

---

## 九、执行原则

1. **产出导向**：每天问"今天我产出了什么可展示的东西"
2. **跑通优先**：能跑 > 完美，先跑通再优化（你的学习风格）
3. **对照学习**：读 nanobot 时问"如果是我会怎么写"
4. **踩坑即素材**：每个 bug 都是面试故事，记到导图里
5. **不死磕**：卡超过 1 小时就求助/跳过，别陷在细节里
6. **每天收尾**：把进展和踩的坑记进 `Agent学习.xmind`

---

## 十、风险与对策

| 风险 | 对策 |
|---|---|
| 从零写框架太难，卡住 | 参考 nanobot/hello-agents 的**思路**（不抄代码），或先写最小可跑版本 |
| 时间不够 | 砍功能优先级：ReAct+工具 > MCP > 多Agent > CLI |
| 中途失去动力 | 每周看里程碑，M2 跑通后就会有成就感 |
| 项目太"学习向"，不够实用 | 最后用旅行规划场景包装成"能用的应用" |

---

**计划书版本**：v1.1
**制定日期**：2026-09-14
**最近更新**：2026-10-19（新增 Week 4 收尾与 Week 5–7 进阶计划）

---

## 十一、进阶计划：把旅行 Demo 做成有证据的简历项目

> 2026-10-19 更新。以下是学习顺序，不要求按日历赶工；每个 D 只学一个主要概念、完成一个可检查的小结果。保持原有教学方式：先讲用途和数据流，再由你动手写关键代码，我检查并解释。预计每天 2~3 小时。

### Week 4 状态：暂缓收尾，后续补齐

- [x] D1：Rich CLI 已跑通。
- [x] D2：CLI 展示工具调用、错误和耗时；确认当前 LLM 接口返回完整响应，本阶段暂不呈现内部中间 token。
- [ ] D3-D7：README、工程整理、仓库发布、简历与面试准备；先推进 Week 5，之后补齐。

### Week 5：旅行资料 RAG（先把检索做对）

场景：用户提供旅行攻略、景点规则等资料；系统需要找到相关原文，结合高德 MCP 的实时信息回答。资料检索结果必须能追溯到来源。

- [x] D1：确定北京旅行资料范围、5 个官方来源候选和 10 个可验证问题；数据流及来源注意事项见 `MiniAgent/docs/week5-d1-scope.md`。D2 前再决定是否保留英文页面作为跨语言检索实验。
- [x] D2：完成 Markdown 读取与按空行分段；片段保留来源 ID、标题、路径、小节和片段 ID，并已用 BJ01、BJ02 验证输出。实现见 `miniagent/knowledge/loader.py`。
- [x] D3：完成二字组合关键词提取、关键词重叠计分、排序和 Top-k 输出；已用颐和园问题命中 BJ02-0001/0002，并显示来源路径和小节。实现目前在 `miniagent/knowledge/loader.py` 的演示入口中。
- [x] D4（进行中）：学习 Embedding；为相同片段生成向量并存入本地索引，原文与元数据单独保存。先用 FAISS 做小规模实验，不把它当成完整文档数据库。
- [x] D5：对照同一组问题比较关键词与向量检索，分析错误检索案例，再决定是否需要混合检索。
- [x] D6：把检索封装成现有工具接口，注册给需要它的专业 Agent。验收：Agent 能自主调用，答案标出资料来源。
- [x] D7：端到端演示“用户资料 + 高德实时信息”，并测试无命中、过期资料、相互矛盾的资料。
  - 2026-10-29：资料侧五类边界真实调用 5/5（`examples/d7_boundary_check.py`）；高德实时信息此前已跑通，本轮未复跑。

### Week 6：评测与可靠性

- [x] D1：扩充为约 20~30 条标注问题；记录预期来源、预期工具和可接受答案要点。
  - 2026-10-29：语料扩到 BJ01–BJ05（17 片段），问题扩到 28 条（23 有答案 + 5 应拒答）；v1 语料与 15 条问题冻结在 `data/eval/corpus_v1` 供复现。
- [x] D2：实现检索评测 Hit Rate@k、MRR；保存基线结果和误差案例。
  - 实现：`examples/evaluate_retrieval.py`；基线：`docs/week6-retrieval-baseline.md`。
- [x] D3：评测 Agent 工具选择、来源引用、事实错误和任务完成情况；不能用检索命中率冒充答案正确率。
  - 2026-10-29：8 条真实调用，工具选择 1.000、来源引用 0.750、事实正确 0.750、任务完成 1.000；失败根因（K04 检索召回、K05 模型漏读）见 `docs/week6-eval-report.md`。
- [x] D4：给工具调用添加超时与明确的失败反馈，区分 MCP 连接失败、工具执行失败和无结果。
  - 实现：`Tool.timeout`（默认 30s，同步工具走线程）+ `ToolResult.error_type`（timeout / exception / not_found / mcp_error / mcp_connection / empty）。
- [x] D5：记录每轮 Agent 调用的工具、耗时、状态和错误；注意日志不保存 API Key。
  - 实现：`core/trace.py` + `ReActAgent.last_trace` + `miniagent.agent` logger；测试断言日志不含 Key。
- [x] D6：针对评测发现的一个主要问题改进检索或提示词，复测同一数据集，比较改动前后。
  - 改动：`QUALIFIER_GROUPS` + `qualifier_conflict()`（限定词一致性检查），修复 Q15 误报。
  - 复测：向量+限定词 Hit@1 0.833→1.000、MRR 0.917→1.000、无答案误报 0.667→0.333（v1 语料；扩语料后的 v2 数字见评测文档第 6 节）；局限见 `docs/week6-retrieval-baseline.md` 第 5 节。
- [x] D7：整理评测报告：测试集规模、指标定义、前后结果、失败案例。没有测到的数字不写进简历。
  - 报告：`docs/week6-eval-report.md`（检索 v1/v2 对比 + 答案层 8 条 + 失败根因 + 复现命令）。

### Week 7：多会话持久化与求职材料

> **2026-10-30 状态**：`SessionStore` 的存储本体（A 批 10 项）由你按手册 15 自己实现；`travel_app.chat` 的接入与 4 个命令（B 批 4 项）由助手补齐。`check_15_sessions.py` **14/14**，pytest 167 通过。参考实现仍在 `archive/reference/week7/`，用于对照复习。

- [x] D1：梳理 FileMemory 的数据结构，明确会话 ID、消息、用户偏好各自的职责。
  - 结论：偏好（FileMemory，全局 JSON）与会话（SessionStore，SQLite）分离；只持久化主控历史，专业 Agent 视为无状态。
- [x] D2：设计 SQLite 表结构和读取接口；解释何时从文件存储升级到数据库。
  - 表：`sessions(id, title, created_at, updated_at)`、`messages(session_id, seq, role, content, tool_calls, tool_call_id)`。
- [x] D3：实现按会话 ID 保存、加载、继续对话。验收：重启程序后可以恢复指定会话。
  - `SessionStore`（你写）+ `chat` 启动恢复与回写（助手补）；验收 A 批 10/10、B 批前 2 项通过。
- [x] D4：实现会话列表与新建会话；验证不同会话互不串线。
  - `/session` `/sessions` `/new [标题]` `/switch ID`；验收 B 批 4/4。
- [x] D5：完成集成测试和一次完整演示：新建会话 -> 查询资料/高德 -> 保存 -> 重启 -> 继续。
  - 2026-11-03：`examples/week7_session_demo.py` 两阶段（两个进程）真实验证：Phase 1 新建会话、两轮资料问答、写入 4 条消息；Phase 2 重启后恢复历史并正确复述上一轮内容（消息 4→6）。高德 MCP 部分在沙箱内被禁止创建子进程管道，需在普通终端运行。
  - 顺带修复：`search_travel_knowledge.timeout = 120`，避免首次加载 Embedding 模型被默认 30 秒超时打断。
- [x] D6：更新 README 和架构图，写最终版简历项目经历，所有技术词与指标都能在代码或评测中找到证据。
  - 2026-11-04：README / `docs/architecture.md` 已更新；简历文案与证据索引见 `docs/resume-miniagent.md`（含“不要写”的红线与 6 个追问要点）。GitHub 链接仍缺（本机未装 git）。
- [ ] D7：模拟面试：讲架构、设计取舍、一个真实故障、一次有数据的改进。

**优先级**：Week 4 展示材料 -> Week 5 RAG -> Week 6 评测与可靠性 -> Week 7 多会话。时间不足时先完成前三项；数据库、Web 页面和更多框架均不作为 RAG 阶段的前置条件。

**最终验收**：他人能根据 README 运行；能展示实时工具调用和带来源的资料回答；有可复现的评测；你能解释每个组件为什么存在。简历只写实际完成的部分，不使用未经测量的百分比。

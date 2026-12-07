# MiniAgent

从零实现的轻量级 AI Agent 框架，外加一个能跑的旅行规划助手。

不依赖 LangChain / AutoGen：ReAct 循环、工具系统、多 Agent 调度、输出校验层全部自己写。
只用 `openai`（模型调用）、`pydantic`（校验）、`mcp`（协议）、`rich`（终端渲染）、`sentence-transformers` / `faiss`（检索）这些"不该自己造"的部分。

## 能做什么

- **ReAct 循环**：模型调工具 → 执行 → 结果回喂 → 再推理，带轮次上限与会话历史。
- **工具系统**：`@tool` 装饰器自动从函数签名和 docstring 生成 OpenAI Schema。
- **MCP 集成**：接入高德地图 MCP Server，把实时天气/路线/POI 变成 Agent 工具。
- **多 Agent 协作**：主控 + 三个专业 Agent（地图 / 资料 / 行程），专家 Agent 本身作为工具暴露。
- **结构化输出**：Pydantic 契约 + 中文错误翻译 + 有限重试，`/json` 导出合法行程。
- **资料检索（RAG）**：本地 Markdown 资料 → 分块 → Embedding + FAISS → 带来源的回答。
- **会话记忆**：偏好持久化到 JSON，`/remember` `/memory` `/forget`；对话按会话存入 SQLite，重启后可恢复、切换（`/sessions` `/new` `/switch`）。
- **CLI**：Rich 渲染，实时显示工具调用与耗时。
- **超时与失败分类**：工具默认 30 秒超时；`error_type` 区分 timeout / exception / not_found / mcp_error / mcp_connection / empty。
- **结构化轨迹**：每轮记录工具名、耗时、状态和错误，日志不含 API Key。

## 架构

```
CLI (rich)
  └─ 旅行应用（命令 / 偏好 / 结构化导出）
       └─ 主控 Agent（ReAct）
            ├─ map_research          → 地图 Agent → 高德 MCP（stdio 子进程）
            ├─ lookup_travel_docs    → 资料 Agent → Embedding + FAISS
            └─ plan_itinerary        → 行程 Agent
                 ↑
        工具结果回喂给主控 → 最终回答 → /json 校验导出
```

详细设计见 [docs/architecture.md](docs/architecture.md)。

## 快速开始

```powershell
# 1. 环境（Python 3.12；本项目验证于 conda env `miniagent`）
conda create -n miniagent python=3.12 -y
conda activate miniagent

# 2. 安装（rag extra 可选，不装则没有资料检索工具）
pip install -e ".[dev,rag]"

# 3. 配置 .env（放在项目根目录）
#    DEEPSEEK_API_KEY=sk-...
#    DEEPSEEK_BASE_URL=https://api.deepseek.com
#    DEEPSEEK_MODEL=deepseek-chat
#    AMAP_API_KEY=...          # 高德 MCP 需要

# 4. 启动
python -X utf8 -m miniagent.cli
# 或（安装后）
miniagent
```

首次使用资料检索会下载 Embedding 模型
（`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`），离线环境需预先准备模型缓存。

## CLI 命令

| 命令 | 作用 |
|---|---|
| 直接输入 | 交给旅行主控处理 |
| `/remember 键=值` | 保存旅行偏好（并清空旧对话历史） |
| `/memory` | 查看已保存偏好 |
| `/forget 键` | 删除偏好 |
| `/json` | 把上一份行程导出为结构化 JSON |
| `/session` | 显示当前会话 ID |
| `/sessions` | 列出所有会话（含消息数、更新时间） |
| `/new [标题]` | 新建并切换到新会话 |
| `/switch 会话ID` | 切换到指定会话并恢复其历史 |
| `/clear` | 清空当前会话历史（保留偏好） |
| `/exit` | 退出 |

## 示例

```text
你> 帮我规划北京一日游，想去故宫和颐和园
调用工具 lookup_travel_docs ...
工具完成 lookup_travel_docs (0.31s)
调用工具 map_research ...
工具完成 map_research (1.72s)
...
旅行助手> 上午故宫（午门入院，神武门离院）…… 来源：https://ticket.dpm.org.cn/
```

## 项目结构

```
miniagent/
├── core/        消息、配置、LLM 客户端
├── tools/       工具基类、注册表、MCP 适配
├── agents/      ReAct 循环、多 Agent 调度
├── models/      Pydantic 契约、校验重试
├── memory/      文件记忆
├── knowledge/   Markdown 分块、检索工具
├── travel_app.py
└── cli.py
tests/           167 个测试
docs/            架构、阶段范围、评测基线
examples/        可运行示例与实验脚本
```

## 测试与评测

```powershell
python -m pytest

# 检索评测：Hit@k / MRR / 无答案误报
python -X utf8 examples/evaluate_retrieval.py
```

当前基线（17 个片段、28 条问题、K=3）：

| 方法 | Hit@1 | Hit@3 | MRR | 无答案误报率 |
|---|---|---|---|---|
| 关键词 | 0.739 | 1.000 | 0.848 | 1.000 |
| 向量 | 0.565 | 0.913 | 0.710 | 0.600 |
| 向量 + 限定词检查 | **0.739** | 0.913 | **0.812** | **0.400** |

旧的 6 片段 / 15 问题基线已冻结在 `data/eval/corpus_v1` + `retrieval_questions_v1.json`，可用
`--corpus` / `--questions` 复现。数值与失败案例见 [docs/week6-retrieval-baseline.md](docs/week6-retrieval-baseline.md)。

## 设计取舍

- **自研循环**：为了理解协议细节与精确控制；生产环境会按需评估框架。
- **工具错误不抛异常**：把错误回喂给模型，让它自己纠正参数。
- **开发者接口 raise / 模型接口 return**：`registry.get()` 抛异常，`registry.execute()` 返回错误。
- **索引进程内缓存**：资料更新需重启进程；换取每次调用不重建模型。

## 已知限制

- 记忆是本地 JSON：无多用户隔离、无并发写保护。
- `max_steps` 限制模型轮次，不限制单轮工具数量（无成本预算）。
- 回答没有程序化事实核验；结构化输出只校验格式。
- 检索语料只有故宫、颐和园两页；评测集规模小，指标不能外推。限定词检查是领域规则，有过拟合风险。
- 主控的调度顺序由模型决定，代码不保证"先查证据再规划"。

完整边界见 [docs/architecture.md](docs/architecture.md) 第 9 节。

## 技术栈

Python 3.12 · OpenAI 兼容 API（DeepSeek）· MCP 2.x · Pydantic 2 · sentence-transformers + FAISS · Rich



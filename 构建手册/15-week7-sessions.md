# 构建手册 15：Week 7 多会话持久化

> **目标**：不看现成实现，自己写出 `SessionStore`（SQLite 会话存储）并接入 CLI，做到「重启后能恢复指定会话」。
> **前置**：Week 1–6 已完成；`FileMemory`、`ReActAgent.history`、`travel_app.chat` 都已存在。
> **产出**：`miniagent/memory/session_store.py` + `travel_app.py` 会话命令 + `cli.py` 接入 + 验收 14/14。
>
> **已有的骨架**：`miniagent/memory/session_store.py` 里只有类和方法签名（`raise NotImplementedError`）。按下面步骤填。
> **参考实现**：`archive/reference/week7/`。**写完再看**，否则学不到东西。
>
> 用法：按「实现步骤」自己写，写完跑 `check_15_sessions.py`。卡住看「关键提示」。

---

# 一、这个组件解决什么问题

当前对话历史只存在内存里（`ReActAgent.history`）：

- 进程一退出，历史就没了；
- 开了新窗口，无法接着上次聊；
- 想同时保留「北京行程」和「上海行程」两份上下文，也做不到。

所以要有一个**按会话 ID 持久化的对话存储**。它要能回答四个问题：

```
1. 新建一个会话，ID 是什么？
2. 往会话里写一段历史，重启后还能按顺序读出来吗？
3. 现在有哪些会话？最近聊的是哪个？
4. 切到另一个会话，上下文会不会串？
```

---

# 二、设计（Week 7 D1/D2，先想清楚再写代码）

## 2.1 三种数据各自的职责

| 数据 | 例子 | 生命周期 | 放哪 |
|---|---|---|---|
| **旅行偏好** | `travel_style=轻松` | 跨会话，全局 | `FileMemory`（JSON） |
| **会话** | 「北京三日游」「上海周末」 | 长期，可多个 | `SessionStore`（SQLite） |
| **消息** | 某次对话的 user / assistant | 属于某个会话 | `SessionStore`（SQLite） |

**不要混**：偏好不是消息，不应该塞进消息表；对话也不是偏好，不应该写进 JSON 偏好文件。混在一起的后果是：清空对话时把偏好也删了，或者切换会话时偏好跟着变。

## 2.2 为什么从 JSON 升级到 SQLite

你的 `FileMemory` 是「一个键值对文件」，它擅长**整份读写**。但会话需要：

- 按 `session_id` 查询（不是读整份文件再筛）；
- 按 `seq` 保证消息顺序；
- 原子地整体替换一个会话的历史；
- 未来多进程/并发访问时至少有事务和锁。

SQLite 是标准库自带、单文件、支持 SQL 和事务，正好覆盖这些需求，不需要额外依赖。

## 2.3 表结构（你来定，下面是约束）

**`sessions` 表**：至少包含

| 列 | 说明 |
|---|---|
| `id` | 主键，字符串（例如 `uuid4().hex[:12]`） |
| `title` | 会话标题，允许空串时给默认标题 |
| `created_at` / `updated_at` | 时间字符串，用于排序 |

**`messages` 表**：至少包含

| 列 | 说明 |
|---|---|
| `session_id` | 属于哪个会话 |
| `seq` | 会话内的顺序，从 0 开始 |
| `role` / `content` | 消息本身 |
| `tool_calls` | JSON 字符串，默认 `"[]"` |
| `tool_call_id` | 可空 |

**主键用 `(session_id, seq)`**：这样同一个会话内顺序唯一，插入重复 seq 会报错（是好事）。

> 提示：外键约束在 SQLite 里默认不启用。要么显式 `PRAGMA foreign_keys=ON`，要么像本手册这样在删除会话时手动删消息。

## 2.4 接口清单

```
SessionStore(path)
├── create(title="") -> str
├── exists(session_id) -> bool
├── get_or_create() -> str          # 最近一个；没有就新建
├── list_sessions() -> list[dict]   # 含 id/title/created_at/updated_at/message_count
├── messages(session_id) -> list[Message]
├── replace_messages(session_id, messages)
└── clear(session_id)               # 只清消息
```

## 2.5 一个关键取舍：整体替换，而不是增量追加

历史长度本来就有上限（`max_history_turns`）。**每轮把整段历史重写进库**，比追踪「这轮新增了哪几条」简单得多，也不会因为异常产生重复或缺失。

代价：每轮多写几条记录。在这个数据量下可以忽略。

---

# 三、文件位置与依赖

```
miniagent/
├── memory/
│   ├── __init__.py          ← 需要导出 SessionStore
│   ├── file_memory.py       已完成
│   └── session_store.py     ← 本手册
├── travel_app.py            ← 接入会话（启动恢复 + 命令 + 回写）
└── cli.py                   ← 创建 SessionStore 并传给 chat
```

依赖：

```python
import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from miniagent.core.message import Message, ToolCall
```

**被谁依赖**：`travel_app.chat`、`cli`、验收脚本。

---

# 四、实现步骤

## 步骤 1：`__init__` 与建表

```
① 保存 self.path = Path(path)
② self.path.parent.mkdir(parents=True, exist_ok=True)   # 目录不存在时创建
③ 建表（用 CREATE TABLE IF NOT EXISTS）
```

**关键提示**

- **连接怎么开**：建议写一个 `_connect()` helper：

  ```python
  def _connect(self):
      conn = sqlite3.connect(self.path)
      conn.row_factory = sqlite3.Row      # 让查询结果能按列名取
      return conn
  ```

- **`with sqlite3.connect(...)` 不会关闭连接**，它只负责提交/回滚事务。连接会一直开着直到垃圾回收。小项目能跑，但更稳的写法是：

  ```python
  from contextlib import closing

  with closing(self._connect()) as conn, conn:
      conn.execute(...)
  ```

  本手册的验收不检查连接泄漏，但你要知道自己选的是哪种。

- 时间统一用 ISO 字符串，便于排序和阅读。

## 步骤 2：`create` / `exists` / `get_or_create`

```
create: 生成 uuid 字符串 → INSERT sessions → return id
exists: SELECT 1 FROM sessions WHERE id=?
get_or_create: 查最近一个；没有就 create()
```

**关键提示**

- `get_or_create` 的「最近」：`ORDER BY updated_at DESC`。**时间戳的精度要想清楚**（见「常见错误」第 2 条）。
- 空标题时给个默认值（例如 `会话 {id[:6]}`），不要让列表里出现空白行。

## 步骤 3：`messages`

```
SELECT * FROM messages WHERE session_id=? ORDER BY seq
→ 逐行转成 Message
```

**关键提示**

- `tool_calls` 存的是 JSON 字符串，读出来要先 `json.loads`，再对每一项调用 `ToolCall.from_openai_dict(...)`。
- 写入时对每个 call 调 `call.to_openai_dict()`，然后 `json.dumps(..., ensure_ascii=False)`。
- 别忘 `tool_call_id`（只在 `role="tool"` 时有值，其他时候是 `None`）。

## 步骤 4：`replace_messages`

```
① DELETE FROM messages WHERE session_id=?
② 逐条 INSERT，seq 用 enumerate 从 0 开始
③ UPDATE sessions SET updated_at=? WHERE id=?
```

**关键提示**

- **必须在同一事务里**（`with conn:`），否则删完插入失败会丢历史。
- 第 ③ 步容易漏。漏了以后：会话列表里这个会话永远排不到前面。
- 如果 `messages` 是空列表，等价于清空。

## 步骤 5：`list_sessions`

```
SELECT s.id, s.title, s.created_at, s.updated_at, COUNT(m.seq) AS message_count
FROM sessions s LEFT JOIN messages m ON m.session_id = s.id
GROUP BY s.id
ORDER BY s.updated_at DESC
```

**关键提示**

- 要用 **LEFT JOIN**：没有消息的会话也要出现在列表里（`message_count=0`），否则新建的空会话会「消失」。
- 返回 `[dict(row) for row in rows]`，交给上层渲染。

## 步骤 6：`clear`

```
DELETE FROM messages WHERE session_id=?
UPDATE sessions SET updated_at=? WHERE id=?
```

**关键提示**

- `clear` 是「清空对话」，不是「删除会话」。会话本身要留着，否则用户就找不到了。

## 步骤 7：导出

在 `miniagent/memory/__init__.py` 里加：

```python
from miniagent.memory.session_store import SessionStore

__all__ = ["FileMemory", "SessionStore"]
```

## 步骤 8：接入 `travel_app.chat`

### 8.1 函数签名

```python
async def chat(
    orchestrator,
    memory,
    *,
    read_input=None,
    write_output=None,
    session_store: SessionStore | None = None,
    session_id: str = "",
) -> None:
```

### 8.2 启动时恢复

```
if session_store:
    ① 如果传了 session_id 但不存在 → 提示并新建
    ② 否则用 get_or_create()
    ③ history = session_store.messages(current)
    ④ orchestrator.supervisor.history = history
    ⑤ 告诉用户当前会话 ID 和可用命令
else:
    提示「未启用会话存储」
```

**注意**：`ReActAgent.run` 每次会自己把「本轮用户消息 + 最终回答」追加到 history。恢复历史时**只放旧消息**，不要把当前输入提前塞进去。

### 8.3 每轮回写

在 `answer = await orchestrator.run(task)` 成功之后：

```python
session_store.replace_messages(current, orchestrator.supervisor.history)
```

失败的那一轮不要写（异常路径直接 `continue`）。

### 8.4 四个命令

| 命令 | 行为 |
|---|---|
| `/session` | 显示当前会话 ID |
| `/sessions` | 列出全部会话（`*` 标记当前），含消息数和更新时间 |
| `/new [标题]` | 新建会话、切换过去、清空各 Agent 历史 |
| `/switch ID` | 校验存在 → 切换 → 清空各 Agent 历史 → 载入目标历史 |

**关键提示**

- `/new` 和 `/switch` 都要调用 `clear_conversation_history(orchestrator)`，否则专家 Agent 的旧上下文会带到新会话。
- 切换后 `last_task` / `last_answer` 要清空，避免 `/json` 导出上一个会话的行程。
- `/clear`、`/remember`、`/forget` 也要顺带 `session_store.clear(current)`：偏好或对话变了，持久化里的旧历史就不该再被恢复。

## 步骤 9：接入 `cli.py`

```
sessions = SessionStore(Path.cwd() / "data" / "sessions.db")
...
await chat(orchestrator, memory, session_store=sessions, ...)
```

---

# 五、验收脚本

已提供 `check_15_sessions.py`（项目根目录）。分两批：

- **A. SessionStore 本体（10 项）**：建库、create/exists、消息往返、工具调用往返、跨实例持久化、列表与消息数、倒序、clear、get_or_create、replace 语义。
- **B. 接入 chat（4 项）**：启动恢复、每轮回写、`/new` 隔离、`/switch` 恢复。

运行：

```powershell
cd C:\Users\admin\Desktop\AI-Agent\MiniAgent
conda activate miniagent
python -X utf8 check_15_sessions.py
```

**期望：14/14。**

---

# 六、常见错误

| # | 错误 | 症状 |
|---|---|---|
| 1 | 方法名叫 `list` | 类体里 `list[Message]` 注解报 `TypeError: 'function' object is not subscriptable`；改名 `list_sessions` |
| 2 | 时间戳只到秒 | 同一秒内「新建 B」和「更新 A」无法排序，列表第一项不对；用微秒，或在排序里加 `rowid` 兜底 |
| 3 | `replace_messages` 只 INSERT 不 DELETE | 历史越滚越长、重复消息 |
| 4 | 忘了更新 `updated_at` | 会话列表顺序不对；刚聊过的会话排不到第一 |
| 5 | `list_sessions` 用 INNER JOIN | 空会话消失，`message_count` 也统计不到 0 |
| 6 | `tool_calls` 没做 JSON 转换 | 读出来是字符串；或 `ToolCall` 字段对不上 |
| 7 | `sqlite3.connect` 后没提交 | 新实例读不到数据（`with conn:` 才能提交） |
| 8 | 启动恢复时把「当前输入」也塞进 history | 下一轮模型看到重复的用户消息 |
| 9 | `/switch` 忘了清专家历史 | 新会话带着旧会话的上下文 |
| 10 | 删会话只删 `sessions` | 留下孤儿消息，下次统计/查询出错 |

---

# 七、思维陷阱（本组件特有）

## 陷阱 1：把「历史」当成「日志」

日志要保留每一条；对话历史只需要「用户 + 最终回答」，中间的工具调用消息不进 history。

所以持久化的也是**已经裁剪过的 history**，不是完整对话流水。这决定了 `replace_messages` 是合适的选择。

## 陷阱 2：恢复历史 ≠ 恢复全部状态

恢复的是主控的历史。专业 Agent 的历史没存——这是取舍：

- 好处：实现简单，专家 Agent 无状态、可复用；
- 坏处：跨会话恢复后，专家 Agent 不记得自己上次查过什么。

面试被问到时，要说清这是取舍，而不是「忘了做」。

## 陷阱 3：会话 ID 和偏好键是两种东西

`session_id` 标识一段对话；偏好键（`travel_style`）是全局配置。

不要用「会话 ID 当前缀」去存偏好，也不要让 `/new` 清空偏好。

## 陷阱 4：并发写

SQLite 默认是「库级锁」。单进程 CLI 没问题；多用户/多进程需要：

- 连接池或每次新建连接；
- 重试 `database is locked`；
- 或换 PostgreSQL。

当前不处理并发是**明确的边界**，要写进 README，而不是假装支持。

## 陷阱 5：标题与内容

`/new 上海` 的标题是「上海」，不是整句命令；`/switch` 后面跟的是 ID，不是标题。

命令行参数解析要 `startswith` + 切片，并且处理「只输了命令没带参数」的情况。

---

# 八、完成标志

- [ ] `check_15_sessions.py` **14/14**
- [ ] 真实演示：`/new 北京` → 聊一轮 → `/exit` → 重新启动 → `/sessions` 能看到 → `/switch ID` → 继续追问，模型知道上文
- [ ] 能回答：
  - [ ] 为什么偏好和会话要分开放？
  - [ ] 为什么消息表要用 `(session_id, seq)` 做主键？
  - [ ] 为什么用「整体替换」而不是「增量追加」？
  - [ ] 同秒创建和更新，怎么保证列表顺序？
  - [ ] 专业 Agent 的历史没存，这个取舍的代价是什么？
  - [ ] 什么时候该从 SQLite 换成真正的数据库/服务？

**全部打勾后，Week 7 的代码部分完成；剩下的 D5–D7 是演示、简历材料与模拟面试。**

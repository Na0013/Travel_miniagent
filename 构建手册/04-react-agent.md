# 构建手册 04：agents/react_agent.py

> **目标**：不看任何现成代码，从空白文件重建 ReAct 循环。
> **前置**：手册 01/02/03 完成并通过验收
> **产出**：`miniagent/agents/react_agent.py` + 验收通过
>
> ⚠️ **本手册的验收脚本需要「假的 LLM 客户端」，所以本组件依赖一个接口约定：
> `llm.complete(messages, tools=..., temperature=...)` 返回一个有 `.content` 和 `.tool_calls` 的对象。**
> 如果你还没写 `core/llm.py`（手册 06），先按这个约定在验收脚本里用假的实现。

---

# 一、这个组件的职责

**一句话：把"手动跑一轮"变成"跑到模型不再要工具为止"的循环。**

**它解决的核心问题：**

```
用户问 "北京天气怎么样?"
   ↓ 模型说"我要调 get_weather"     ← 第 1 轮
   ↓ 你执行工具,把结果回喂
   ↓ 模型说"北京晴,25℃"              ← 第 2 轮
   ↓ 结束
```

**这个"问 → 调工具 → 回喂 → 再问"的过程，就是 ReAct 循环。**

**循环伪代码：**

```
messages = [Message.user(用户输入)]

for step in range(max_steps):
    调模型(messages, tools=所有工具的 schema)
    如果 模型没要工具:
        return 模型的回答              ← 出口 1
    对每个 tool_call:
        执行工具 → 结果回喂成 tool 消息

return "达到最大轮数"                   ← 出口 2
```

---

# 二、文件位置与依赖

```
miniagent/
└── agents/
    ├── __init__.py      空文件(可选,导出 ReActAgent)
    └── react_agent.py   ← 本手册
```

**依赖：**

```
- import asyncio                         (可选)
- from miniagent.core.message import Message, ToolCall
- from miniagent.tools.registry import ToolRegistry
- from miniagent.core.llm import LLMClient        ← 手册 06 才有
```

**⚠️ 为了先做本手册，你可以把 `LLMClient` 的类型标注去掉，或者写成 `Any`。**

**被谁依赖：** 未来的 `orchestrator.py`（多 Agent 调度）

---

# 三、要定义什么

```
react_agent.py
└── class ReActAgent
    ├── __init__(llm, registry, max_steps)
    └── run(user_input) -> str          ← 全部逻辑在这
```

**只有两个方法。核心在 `run`。**

---

# 四、实现步骤

## 步骤 1：文件头 + 导入 + 文档

**需要：**

```
- from miniagent.core.message import Message, ToolCall
- from miniagent.tools.registry import ToolRegistry
```

**写一个模块 docstring。这个文件是项目核心，docstring 要写清楚：**

- 循环伪代码
- 几个关键设计决策（为什么 assistant 在 for 外面、为什么要 max_steps 等）

---

## 步骤 2：`__init__`

**目标：存三个东西。**

```python
def __init__(self, llm, registry: ToolRegistry, max_steps: int = 10) -> None:
    self.llm = llm                  # LLM 客户端
    self.registry = registry        # 工具注册表
    self.max_steps = max_steps
```

**关键提示：**

- **`llm` 只要求有 `.complete()` 方法** —— 不绑定具体类型（方便测试时传假的）
- **`max_steps` 默认 10** —— 防止死循环

**⚠️ 关于要不要传 `model` 参数：**

**不要传。** 模型名归 `LLMClient` 的配置管，`ReActAgent` 不该操心。

---

## 步骤 3：`run` —— 构造初始消息

```python
async def run(self, user_input: str) -> str:
    messages: list[Message] = [Message.user(user_input)]
```

**一行。把用户输入包成一条 user 消息。**

**关键提示：**

- **`run` 必须是 `async def`** —— 因为要 `await` 调模型和执行工具
- **`messages` 是**局部变量**（当前设计）**

  ⚠️ 这意味着**没有会话历史** —— 每次 `run()` 都从头开始。

  **多轮对话是 Week 3 的任务**（把 `messages` 存到 `self` 上）。

---

## 步骤 4：`run` —— 循环骨架

```python
    for step in range(1, self.max_steps + 1):
        # 循环体
        ...
    # 循环外:达到上限的处理
    return "已达到最大推理轮数..."
```

**关键提示：**

- **`range(1, max_steps + 1)`** —— 从 1 开始，因为给人看的轮次从 1 数起
- **`step` 只用于打印**（比如 `print(f"--- 第 {step} 轮 ---")`）
- **循环是 `for` 不是 `while`** —— 自动计数，不会忘递增

---

## 步骤 5：`run` —— 调模型

```python
        response = await self.llm.complete(
            messages,
            tools=self.registry.to_openai_schemas(),
        )
```

**关键提示：**

- **`await`** —— `complete` 是异步方法
- **`tools=` 传的是所有工具的 schema** —— `registry.to_openai_schemas()` 一次性给全
- **`messages` 直接传（不转字典）** —— 转换在 `LLMClient.complete` 内部做

**如果 `tools` 是空列表会怎样：** `LLMClient` 内部会 `tools or None`，不会传空列表给 API。

---

## 步骤 6：`run` —— 判断是否结束（出口 1）

```python
        if not response.tool_calls:
            return response.content
```

**关键提示：**

- **`response.tool_calls` 是 `list[ToolCall]`**
- **空列表是假值** —— 所以 `not []` 是 `True`
- **这是整个函数**唯一的 `return`**（出口 1）**

**为什么"没有 tool_calls"就是结束：**

```
没有 tool_calls = 模型在【说话】,不是要调工具
                = 这就是最终答案
```

**⚠️ 区分：**

| 情况 | 含义 |
|---|---|
| `response.tool_calls` 为空 | 模型在说话 → **结束** |
| 工具**执行结果**为空 | 模型只是在等结果 → **继续** |

**这两个别搞混。**

---

## 步骤 7：`run` —— 取出 tool_calls

```python
        tool_calls: list[ToolCall] = response.tool_calls
```

**一行。**

**关键提示：**

- **`response.tool_calls` 已经是 `ToolCall` 对象了** —— 因为 `LLMClient` 内部做了 `from_openai_dict` 转换

**如果你的 `LLMClient` 没做转换**（返回的是 SDK 原始对象），这里才需要手动转：

```python
tool_calls = [
    ToolCall.from_openai_dict({
        "id": raw.id,
        "function": {"name": raw.function.name,
                     "arguments": raw.function.arguments},
    })
    for raw in response.tool_calls
]
```

**但更好的设计是让 `LLMClient` 做掉这件事** —— 上层不该碰 SDK。

---

## 步骤 8：`run` —— 回填 assistant 消息 ★

```python
        messages.append(Message.assistant(response.content or "", tool_calls))
```

**★ 这是整个循环最容易写错的地方。**

**关键提示：**

### ① 为什么必须加这条消息

**API 硬规则：出现 `role="tool"` 的消息时，前面必须有带匹配 `tool_call_id` 的 assistant 消息。**

**不加的话：**

```
messages = [user, tool, tool, ...]        ← 没有 assistant
# → 400: "Messages with role 'tool' must be a response to a
#         preceding message with 'tool_calls'"
```

### ② 为什么 `content` 是空字符串也要加

**模型要求调工具时 `content` 通常是空的。很多人看到空就 `continue`，结果忘了 append —— 直接 400。**

**这就是那个经典坑。**

### ③ 为什么 `or ""`

```python
response.content or ""
```

**因为 `content` 可能是 `None`（不是空字符串）。**

**而 `Message.content` 声明是 `str`，传 `None` 进去会让 API 拒绝。**

```python
None or ""     → ""        (None 是假值)
""   or ""     → ""
"你好" or ""    → "你好"
```

### ④ ★ 为什么这行在 `for` 循环**外面**

**因为 assistant 消息代表"模型的**一次发言**"。**

**模型一次回复可能要求调 3 个工具 —— 那是**一次**发言里的**三个要求**，不是三次发言。**

```python
# ✅ 正确:一条 assistant,含全部 tool_calls
messages.append(Message.assistant("", tool_calls))

# ❌ 错误:每个工具一条 assistant
for tc in tool_calls:
    messages.append(Message.assistant("", [tc]))     # 生成 N 条!
```

**错误写法生成的 2 工具场景：**

```
assistant(tool_calls=[tc1])
tool(tc1)
assistant(tool_calls=[tc2])      ← 不该有
tool(tc2)
```

**正确结构：**

```
assistant(tool_calls=[tc1, tc2])  ← 1 条
tool(tc1)
tool(tc2)
```

**★ 实测补充：** DeepSeek **接受**错误写法（不报 400），因为每个 `tool_call_id` 都能找到归属。

**但依然要写对的，因为：**

1. **忠于模型行为** —— 一次发言记成两条是篡改历史
2. **可移植性** —— 换 provider 可能就炸
3. **content 会被重复** —— 模型有文字时，同一句话会被复制 N 遍

---

## 步骤 9：`run` —— 执行工具并回喂

```python
        for tc in tool_calls:
            result = await self.registry.execute(tc.name, tc.arguments)

            # 打印(可选)
            mark = "✗" if result.is_error else "✓"
            print(f"  {mark} {tc.name}({tc.arguments}) → {result.content[:60]}")

            messages.append(Message.tool_result(tc.id, result.content))
```

**关键提示：**

### ① `await` 不能少

`registry.execute` 是 `async def`。

### ② `tc.name` 和 `tc.arguments`

**`tc` 是 `ToolCall` 对象：**

```python
tc.name          # "get_weather"
tc.arguments     # {"city": "北京"}      ← 已经是 dict
tc.id            # "call_abc"
```

### ③ ★ 工具失败**不会中断**循环

**因为 `registry.execute` 和 `Tool.execute` 两层都是 `return` 而不是 `raise`。**

```python
result = await self.registry.execute(...)
# ↑ 永远返回 ToolResult,不管成功失败
```

**所以错误信息**也照样回喂**：**

```python
messages.append(Message.tool_result(tc.id, result.content))
#                                    ↑ 即使是错误也回喂
```

**模型看到 "工具 'get_wether' 不存在。可用工具：add, get_weather" 就能自己纠正。**

### ④ `tc.id` 必须传对

**`tool_call_id` 要和 assistant 里那个对应。**

```python
messages.append(Message.tool_result(tc.id, result.content))
#                                  ↑ 就是这条 assistant 里那个调用
```

---

## 步骤 10：`run` —— 循环外的兜底（出口 2）

```python
    return (
        f"已达到最大推理轮数（{self.max_steps}），未能得出结论。"
        "请换一种问法，或调大 max_steps。"
    )
```

**关键提示：**

- **这是出口 2，在 `for` **外面** —— 只有循环跑完（没被 `return` 打断）才执行**
- **为什么需要 max_steps：** 模型会陷入"调工具 → 看结果 → 又调同一个工具"的死循环，没有硬上限会持续烧 token

**★ 更好的做法（可选改进）：**

**参考 nanobot 的两级降级：**

```
① 先再调一次模型,把已有信息强行总结成答案
② 实在不行才用兜底文案
```

**因为已经积累了那么多轮工具结果，直接丢掉可惜。**

---

# 五、验收脚本

**保存为 `check_04_react.py`，放在项目根目录：**

**⚠️ 这个脚本自带一个假的 LLM 客户端，所以不依赖 `core/llm.py`。**

```python
"""构建手册 04 的验收脚本 —— agents/react_agent.py"""

import asyncio
import json

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.message import Message, ToolCall
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# 测试工具
# ---------------------------------------------------------------------------

@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    return f"{city}：晴，25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两数之和。

    Args:
        a: 第一个数
        b: 第二个数
    """
    return a + b


@tool
def always_fails() -> str:
    """总是失败的工具。"""
    raise ValueError("故意失败")


# ---------------------------------------------------------------------------
# 假的 LLM 客户端
# ---------------------------------------------------------------------------
# 只需要实现 complete(),返回一个有 .content 和 .tool_calls 的对象

class FakeResponse:
    def __init__(self, content="", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []


class FakeLLM:
    """按脚本依次返回响应，并记录每次收到的参数。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls.append({
            "messages": [m.to_openai_dict() for m in messages],
            "tools": tools,
            "temperature": temperature,
        })
        if not self._responses:
            raise AssertionError("脚本用尽了,但循环还在请求模型")
        return self._responses.pop(0)

    @property
    def last_messages(self):
        return self.calls[-1]["messages"]


def tool_call_resp(*calls):
    """构造「模型要求调工具」的响应。

    calls: (id, 工具名, 参数字典) 的可变参数
    """
    return FakeResponse(
        content="",
        tool_calls=[ToolCall(name=n, arguments=a, id=i) for i, n, a in calls],
    )


def final_resp(content):
    return FakeResponse(content=content, tool_calls=[])


def make_registry():
    reg = ToolRegistry()
    reg.register(get_weather)
    reg.register(add)
    reg.register(always_fails)
    return reg


def run_agent(agent, user_input):
    return asyncio.run(agent.run(user_input))


# ---------------------------------------------------------------------------
print("=" * 60); print("正常路径"); print("=" * 60)

def t1():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("北京今天晴,25℃"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "北京天气怎么样?")
    assert answer == "北京今天晴,25℃", answer
    assert len(llm.calls) == 2, f"应该调 2 次模型,实际 {len(llm.calls)}"
check("★ 调一次工具后给答案", t1)

def t2():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "北京天气?")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 1, tool_msgs
    assert tool_msgs[0]["content"] == "北京：晴，25℃", tool_msgs
check("★ 工具结果被回喂", t2)

def t3():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "北京天气?")
    roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert roles == ["user", "assistant", "tool"], \
        f"★ 顺序必须是 user→assistant→tool,实际 {roles}"
check("★ assistant 消息被回填且顺序正确", t3)

def t4():
    llm = FakeLLM([
        tool_call_resp(("cXYZ", "add", {"a": 1, "b": 2})),
        final_resp("3"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "1+2?")
    msgs = llm.calls[1]["messages"]
    a_id = msgs[1]["tool_calls"][0]["id"]
    t_id = msgs[2]["tool_call_id"]
    assert a_id == t_id == "cXYZ", f"★ id 必须配对: {a_id} vs {t_id}"
check("★ tool_call_id 和 assistant 里的 id 一致", t4)

def t5():
    llm = FakeLLM([final_resp("你好,有什么可以帮你?")])
    agent = ReActAgent(llm=llm, registry=ToolRegistry())
    answer = run_agent(agent, "你好")
    assert answer == "你好,有什么可以帮你?", answer
    assert len(llm.calls) == 1, "没工具时应该只调 1 次"
check("没有工具时直接回答", t5)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多个工具调用(★重点)"); print("=" * 60)

def t6():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("都好了"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "上海天气和1+2")
    roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert roles == ["user", "assistant", "tool", "tool"], \
        f"★ 应该是 1 assistant + 2 tool,实际 {roles}"
check("★ 一次两个工具:1 assistant + 2 tool", t6)

def t7():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    assistant = llm.calls[1]["messages"][1]
    assert len(assistant["tool_calls"]) == 2, \
        f"★ 两个调用应该在【同一条】assistant 里: {assistant}"
check("★ 两个调用装在同一条 assistant 消息里", t7)

def t8():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    msgs = llm.calls[1]["messages"]
    a_ids = {t["id"] for t in msgs[1]["tool_calls"]}
    t_ids = {m["tool_call_id"] for m in msgs if m["role"] == "tool"}
    assert a_ids == t_ids, f"★ id 必须完全配对: {a_ids} vs {t_ids}"
check("★ 两个 id 都配对", t8)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多轮循环"); print("=" * 60)

def t9():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        tool_call_resp(("c2", "add", {"a": 1, "b": 2})),
        final_resp("两步都完成"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "先查天气再算数")
    assert answer == "两步都完成", answer
    assert len(llm.calls) == 3, f"应该调 3 次,实际 {len(llm.calls)}"
check("★ 连续两轮工具调用", t9)

def t10():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        tool_call_resp(("c2", "add", {"a": 1, "b": 2})),
        final_resp("完成"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    counts = [len(c["messages"]) for c in llm.calls]
    assert counts == [1, 3, 5], f"★ 消息数应该递增: {counts}"
check("★ 消息在循环中累积不重置", t10)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("max_steps 保护"); print("=" * 60)

def t11():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"}))
        for _ in range(10)
    ])
    agent = ReActAgent(llm=llm, registry=make_registry(), max_steps=3)
    answer = run_agent(agent, "陷入循环")
    assert "最大推理轮数" in answer, answer
    assert len(llm.calls) == 3, f"★ 应该只调 3 次,实际 {len(llm.calls)}"
check("★ max_steps 生效", t11)

def t12():
    llm = FakeLLM([tool_call_resp(("c1", "get_weather", {"city": "北京"}))])
    agent = ReActAgent(llm=llm, registry=make_registry(), max_steps=1)
    answer = run_agent(agent, "只跑一轮")
    assert "最大推理轮数" in answer, answer
    assert len(llm.calls) == 1, len(llm.calls)
check("max_steps=1", t12)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("失败可恢复(★重点)"); print("=" * 60)

def t13():
    llm = FakeLLM([
        tool_call_resp(("c1", "always_fails", {})),
        final_resp("工具失败了,我换个方式回答"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "调用会失败的工具")
    assert answer == "工具失败了,我换个方式回答", answer
    assert len(llm.calls) == 2, f"★ 循环不该中断,应该继续调: {len(llm.calls)}"
check("★ 工具报错不中断循环", t13)

def t14():
    llm = FakeLLM([
        tool_call_resp(("c1", "always_fails", {})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "调用会失败的工具")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "故意失败" in tool_msgs[0]["content"], \
        f"★ 错误信息应该被回喂: {tool_msgs[0]['content']}"
check("★ 错误信息回喂给模型", t14)

def t15():
    llm = FakeLLM([
        tool_call_resp(("c1", "not_a_real_tool", {})),
        final_resp("我换个工具"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "调用不存在的工具")
    assert answer == "我换个工具", answer
check("★ 幻觉工具名不崩", t15)

def t16():
    llm = FakeLLM([
        tool_call_resp(("c1", "nope", {})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "调用不存在的工具")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "get_weather" in tool_msgs[0]["content"], \
        f"★ 错误信息里应该列出可用工具: {tool_msgs[0]['content']}"
check("★ 幻觉工具名的错误里列出可用工具", t16)

def t17():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"wrong": "北京"})),
        final_resp("参数错了"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "参数写错")
    assert answer == "参数错了", answer
check("★ 参数名错不崩", t17)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("请求内容"); print("=" * 60)

def t18():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    tools = llm.calls[0]["tools"]
    assert len(tools) == 3, f"应该带 3 个工具的 schema: {len(tools) if tools else 0}"
    names = {t["function"]["name"] for t in tools}
    assert names == {"get_weather", "add", "always_fails"}, names
check("工具 schema 被发给模型", t18)

def t19():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    for m in llm.calls[0]["messages"]:
        assert isinstance(m, dict), f"★ 发出前应该是字典: {type(m)}"
        assert "role" in m, m
check("★ 消息发出前转成字典", t19)

def t20():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    assert "temperature" in llm.calls[0], "temperature 应该被传递"
check("temperature 被传递", t20)


# ---------------------------------------------------------------------------
print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    print()
    print("失败项:")
    for name, err in failed:
        print(f"  ❌ {name}")
        print(f"     {err}")
else:
    print(f"✅ 全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望结果：20/20。**

---

# 六、常见错误

| # | 错误 | 症状 |
|---|---|---|
| 1 | `assistant` 写在 `for` 里面 | 测试 6/7 失败：出现多条 assistant |
| 2 | `run` 忘了 `async def` | 调用时返回协程，`await` 报错 |
| 3 | 调模型忘了 `await` | `response` 是协程对象，`.tool_calls` 报错 |
| 4 | `response.content` 忘了 `or ""` | content 是 `None` 时后续报错 |
| 5 | `if not response.tool_calls:` 写成 `if response.tool_calls:` | 逻辑反了，立刻返回空 |
| 6 | `Message.assistant(...)` 忘了传 `tool_calls` | `AttributeError` 或 400 |
| 7 | 忘了 `messages.append(Message.tool_result(...))` | 测试 2 失败：没有 tool 消息 |
| 8 | `tc.id` 传成了 `tc.name` | 测试 4 失败：id 不配对 |
| 9 | `range(1, max_steps)` 少了 `+1` | 测试 11 失败：少跑一轮 |
| 10 | 兜底 `return` 写在循环**里面** | 永远执行不到，或者提前返回 |
| 11 | `registry.execute` 忘了 `await` | `result` 是协程，`.is_error` 报错 |

---

# 七、写代码时的思维陷阱（本组件特有）

## 陷阱 1：`assistant` 在 `for` 外还是内

**这是本组件最核心的一个判断。**

**记法："assistant 代表模型的一次发言"。**

```
模型一次说"我要调 A、B、C"
    ↓
记成【一条】assistant 消息,里面装 3 个 tool_calls
    ↓
不对:每个 tool_call 一条 assistant
```

## 陷阱 2：两个出口的机制不同

```python
for step in ...:
    if not response.tool_calls:
        return response.content        # ← 出口 1:return 跳出

# ← 循环自然结束
return "达到上限"                       # ← 出口 2:循环外
```

**不要把出口 2 写进循环里。**

## 陷阱 3：`tool_calls` 为空 ≠ 工具结果为空

| 什么为空 | 含义 | 怎么做 |
|---|---|---|
| `response.tool_calls` 为空 | 模型在**说话** | **return 结束** |
| 工具**执行结果**为空 | 模型在**等结果** | **继续循环** |

**这两个别搞混。**

## 陷阱 4：`step` 变量只用于打印

```python
for step in range(1, self.max_steps + 1):
    print(f"--- 第 {step} 轮 ---")      # ← step 只在这里用
```

**别想着用它判断"是不是最后一轮"** —— 那用 `step == self.max_steps`，但本组件不需要。

---

# 八、完成标志

- [ ] 20 个验收测试全过
- [ ] 对照"常见错误"表自查过一遍
- [ ] 能回答：为什么 `assistant` 消息必须在 `for` 外面？
- [ ] 能回答：两个出口分别是什么机制？
- [ ] 能回答：工具执行失败时循环会中断吗？为什么？
- [ ] 能回答：`response.content or ""` 防的是什么？

**全部打勾后，进入构建手册 05（schemas.py，最难的一个）。**

# 构建手册 01：core/message.py

> **目标**：不看任何现成代码，从空白文件重建这个组件。
> **前置**：无（这是第一个组件）
> **产出**：`miniagent/core/message.py` + 验收通过
>
> 用法：按"实现步骤"自己写，写完跑验收脚本。卡住了看"关键提示"，不要直接看别处的代码。

---

# 一、这个组件的职责

**一句话：定义"消息"和"工具调用"两个数据结构，并负责把它们跟 OpenAI API 的字典格式互相转换。**

**它解决的核心问题：**

```
你的程序内部                API 要的格式
─────────────              ─────────────
Message 对象          ←→   {"role": ..., "content": ...}
ToolCall 对象         ←→   {"id": ..., "function": {...}}
```

**两个方向的转换：**

| 方向 | 什么时候用 | 转换结果 |
|---|---|---|
| 对象 → 字典 | **发请求前** | `to_openai_dict()` |
| 字典 → 对象 | **收到响应后** | `from_openai_dict()` |

**为什么需要这一层（而不是到处手写字典）：**

```python
# 手写的话,这种嵌套字典要在循环里反复构造
{
    "role": "assistant",
    "content": "",
    "tool_calls": [{
        "id": tc.id,
        "type": "function",
        "function": {"name": ..., "arguments": ...},
    }],
}
# 写错一个字段就是 400。封装一次,到处复用。
```

---

# 二、文件位置与依赖

```
miniagent/
└── core/
    ├── __init__.py      空文件
    └── message.py       ← 本手册
```

**依赖：** 无（只用标准库 `json` 和 `dataclasses`）

**被谁依赖：**

```
message.py
   ↑
   ├── tools/base.py       (用 ToolCall)
   ├── core/llm.py         (用 Message 和 ToolCall)
   └── agents/react_agent.py (用 Message)
```

**所以它必须第一个写** —— 后面所有组件都依赖它。

---

# 三、要定义什么

```
message.py
├── class ToolCall
│   ├── 字段: name, arguments, id
│   ├── to_openai_dict()          ← 对象 → 字典
│   └── from_openai_dict(payload) ← 字典 → 对象(类方法)
│
└── class Message
    ├── 字段: role, content, tool_calls, tool_call_id
    ├── to_openai_dict()
    └── 三个快捷构造:
        ├── user(content)
        ├── assistant(content, tool_calls)
        └── tool_result(tool_call_id, content)
```

---

# 四、实现步骤

## 步骤 1：文件头 + 导入

**需要：**

```
- 导入 json(序列化用)
- 从 dataclasses 导入 dataclass, field
- 从 typing 导入 Any(类型标注用)
```

**写一个模块 docstring**，说明这个文件干什么。

---

## 步骤 2：定义 `ToolCall` 类

**字段：**

| 字段 | 类型 | 默认值 |
|---|---|---|
| `name` | `str` | 无（必填） |
| `arguments` | `dict` | 无（必填） |
| `id` | `str \| None` | `None` |

**关键提示：**

- **用 `@dataclass` 装饰** —— 省掉 `__init__`、`__repr__`
- **`arguments` 存 dict 不存字符串** —— 因为执行工具要用 `**args` 解包，`**` 只接受 dict

**⚠️ 注意：`id` 有默认值，`name`/`arguments` 没有。dataclass 要求"有默认值的字段不能排在无默认值字段前面"，所以顺序必须是 `name` → `arguments` → `id`。**

---

## 步骤 3：`ToolCall.to_openai_dict()`

**目标输出：**

```python
{
    "id": "call_1",
    "type": "function",                              # ← 固定值
    "function": {
        "name": "get_weather",
        "arguments": '{"city": "北京"}',              # ← 字符串!
    },
}
```

**输入输出示例：**

```python
tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
tc.to_openai_dict()
# → 上面那个字典
```

**实现步骤：**

```
① 返回一个字典
② id 字段 → 用 self.id
③ type 字段 → 写死 "function"
④ function.name → 用 self.name
⑤ function.arguments → 把 self.arguments 转成【字符串】
```

**关键提示：**

- **第 ⑤ 步是关键**：dict → 字符串用 `json.dumps`
- **加 `ensure_ascii=False`** —— 不加的话中文会变成 `\u5317\u4eac`
- 这是一个**普通方法**（不需要 `@classmethod`）—— 因为它要读 `self` 的数据

---

## 步骤 4：`ToolCall.from_openai_dict(payload)`

**输入：**

```python
payload = {
    "id": "call_1",
    "type": "function",
    "function": {
        "name": "get_weather",
        "arguments": '{"city": "北京"}',              # ← 字符串
    },
}
```

**输出：**

```python
ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
```

**实现步骤：**

```
① 用 cls(...) 构造一个新实例
② name       ← payload["function"]["name"]
③ arguments  ← payload["function"]["arguments"] 转成【dict】
④ id         ← payload["id"]
```

**关键提示：**

- **第 ③ 步是关键**：字符串 → dict 用 `json.loads`
- **必须用 `@classmethod`** —— 因为它的任务是"造一个新实例"，此时还没有 `self`
- **返回值类型标注写 `"ToolCall"`（带引号）** —— 因为类还没定义完

**为什么必须有这个方法：**

**因为模型返回的工具调用是**字符串形式的 arguments**，你执行工具前必须转成 dict。**

---

## 步骤 5：定义 `Message` 类

**字段：**

| 字段 | 类型 | 默认值 |
|---|---|---|
| `role` | `str` | 无（必填） |
| `content` | `str` | `""` |
| `tool_calls` | `list[ToolCall]` | `field(default_factory=list)` |
| `tool_call_id` | `str \| None` | `None` |

**关键提示：**

- **`tool_calls` 必须用 `field(default_factory=list)`，不能写 `= []`**

  **为什么：** Python 的可变默认值**所有实例共享**。

  ```python
  # ❌ 错误
  tool_calls: list[ToolCall] = []
  # a = Message(role="x"); b = Message(role="y")
  # a.tool_calls.append(tc) → b.tool_calls 里也有!

  # ✅ 正确
  tool_calls: list[ToolCall] = field(default_factory=list)
  # 每次创建实例都调用一次 list() 生成新的
  ```

- **字段顺序**：有默认值的不能排在无默认值前面。`role` 必填放第一，其余都有默认值。

---

## 步骤 6：`Message.to_openai_dict()`

**目标：根据 role 和有没有 tool_calls，输出**不同结构**的字典。**

**三种情况：**

```python
# ① user 消息 —— 最简单
Message.user("你好").to_openai_dict()
# → {"role": "user", "content": "你好"}

# ② assistant 带工具调用
Message.assistant("", [tc]).to_openai_dict()
# → {"role": "assistant", "content": "",
#    "tool_calls": [{"id": ..., "type": "function", "function": {...}}]}

# ③ tool 消息 —— 必须带 tool_call_id
Message.tool_result("call_1", "晴,25℃").to_openai_dict()
# → {"role": "tool", "content": "晴,25℃", "tool_call_id": "call_1"}
```

**实现步骤：**

```
① 先造基础字典: {"role": self.role, "content": self.content}
② 如果有 tool_calls → 加上 "tool_calls" 键
     - 值是一个列表
     - 列表里每个元素 = 对每个 ToolCall 调 .to_openai_dict()
③ 如果 role == "tool" → 加上 "tool_call_id" 键
④ 返回字典
```

**关键提示：**

- **第 ② 步的判断用 `if self.tool_calls:`** —— 空列表是假值，所以"空的时候不加那个键"

  **为什么要这样：** `user` 消息不该有 `tool_calls` 字段。有些兼容接口看到多余字段会 400。

- **第 ② 步里调的是 `ToolCall.to_openai_dict()`** —— 这是**嵌套调用**。`Message` 不关心 `ToolCall` 怎么转，只负责调用它。

- **第 ③ 步的条件是 `if self.role == "tool":`** —— 只有 tool 消息才带 id，其他 role 不带

---

## 步骤 7：三个快捷构造方法

**目的：让构造更省事、少写错。**

```python
# 不用构造器
msg = Message(role="user", content="你好")        # 每次都要写 role=

# 用构造器
msg = Message.user("你好")                         # 简洁
```

**三个方法：**

| 方法 | 参数 | 内部做什么 |
|---|---|---|
| `user(content)` | content | `cls(role="user", content=content)` |
| `assistant(content="", tool_calls=None)` | content, tool_calls | `cls(role="assistant", content=content, tool_calls=???)` |
| `tool_result(tool_call_id, content)` | tool_call_id, content | `cls(role="tool", content=content, tool_call_id=tool_call_id)` |

**关键提示：**

- **三个都用 `@classmethod`** —— 都是"造新实例"
- **`assistant` 里的 `???` 要写成 `tool_calls or []`**

  **为什么：** 参数默认是 `None`，但字段类型是 `list`。

  ```python
  tool_calls or []
  # None or []   → []        (None 是假值)
  # [tc] or []   → [tc]      (非空是真值)
  ```

  **不写的话，`a.tool_calls` 会是 `None`，后面 `for tc in a.tool_calls` 直接崩。**

- **`tool_result` 的价值是"用参数列表逼你传 id"** —— 少传一个参数 Python 直接报错

---

# 五、验收脚本

**把下面内容保存为 `check_01_message.py`，放在项目根目录（和 `miniagent/` 同级），跑：**

```powershell
cd C:\Users\admin\Desktop\AI-Agent\MiniAgent
$env:PYTHONIOENCODING="utf-8"
python check_01_message.py
```

```python
"""构建手册 01 的验收脚本 —— core/message.py"""

import json

from miniagent.core.message import Message, ToolCall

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


print("=" * 60)
print("ToolCall")
print("=" * 60)

def t1():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    d = tc.to_openai_dict()
    assert d["id"] == "call_1", d
    assert d["type"] == "function", d
    assert d["function"]["name"] == "get_weather", d
check("to_openai_dict 结构正确", t1)

def t2():
    tc = ToolCall(name="f", arguments={"city": "北京"}, id="x")
    d = tc.to_openai_dict()
    assert isinstance(d["function"]["arguments"], str), \
        f"arguments 应该是字符串,实际是 {type(d['function']['arguments'])}"
check("arguments 出对象时是字符串", t2)

def t3():
    tc = ToolCall(name="f", arguments={"city": "北京"}, id="x")
    d = tc.to_openai_dict()
    assert "北京" in d["function"]["arguments"], \
        f"中文被转义了: {d['function']['arguments']}"
check("中文不被转义(ensure_ascii=False)", t3)

def t4():
    payload = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "get_weather", "arguments": '{"city": "北京"}'},
    }
    tc = ToolCall.from_openai_dict(payload)
    assert tc.name == "get_weather", tc
    assert tc.id == "call_1", tc
    assert isinstance(tc.arguments, dict), \
        f"arguments 应该是 dict,实际是 {type(tc.arguments)}"
    assert tc.arguments == {"city": "北京"}, tc
check("from_openai_dict 把字符串解析成 dict", t4)

def t5():
    original = ToolCall(name="f", arguments={"a": 1}, id="x")
    restored = ToolCall.from_openai_dict(original.to_openai_dict())
    assert restored.name == original.name
    assert restored.arguments == original.arguments
    assert restored.id == original.id
check("往返转换数据不变", t5)

print()
print("=" * 60)
print("Message")
print("=" * 60)

def t6():
    d = Message.user("你好").to_openai_dict()
    assert d == {"role": "user", "content": "你好"}, d
check("user 消息不含 tool_calls 键", t6)

def t7():
    d = Message.tool_result("call_1", "晴").to_openai_dict()
    assert d["role"] == "tool", d
    assert d["tool_call_id"] == "call_1", d
    assert d["content"] == "晴", d
check("tool 消息带 tool_call_id", t7)

def t8():
    d = Message.user("你好").to_openai_dict()
    assert "tool_call_id" not in d, d
check("非 tool 消息不带 tool_call_id", t8)

def t9():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    d = Message.assistant("", [tc]).to_openai_dict()
    assert d["role"] == "assistant", d
    assert d["content"] == "", d
    assert len(d["tool_calls"]) == 1, d
    assert d["tool_calls"][0]["id"] == "call_1", d
check("assistant 带一个工具调用", t9)

def t10():
    tc1 = ToolCall(name="a", arguments={}, id="c1")
    tc2 = ToolCall(name="b", arguments={}, id="c2")
    d = Message.assistant("", [tc1, tc2]).to_openai_dict()
    assert len(d["tool_calls"]) == 2, \
        f"★ 一条 assistant 消息应该能装多个 tool_calls,实际 {len(d['tool_calls'])}"
check("★ assistant 一条消息装多个调用", t10)

def t11():
    m = Message.assistant("你好")
    assert m.tool_calls == [], f"应该是空列表,实际 {m.tool_calls!r}"
    assert m.tool_calls is not None
check("★ 不传 tool_calls 时是空列表不是 None", t11)

def t12():
    d = Message.assistant("你好").to_openai_dict()
    assert "tool_calls" not in d, f"空列表不该输出该键: {d}"
check("★ 空 tool_calls 不输出该键", t12)

def t13():
    tc = ToolCall(name="f", arguments={"a": 1}, id="x")
    d = Message.assistant("", [tc]).to_openai_dict()
    assert isinstance(d["tool_calls"][0]["function"]["arguments"], str), \
        "嵌套的 arguments 也应该是字符串"
check("嵌套转换:Message 内部 arguments 也是字符串", t13)

print()
print("=" * 60)
print("完整对话结构")
print("=" * 60)

def t14():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    messages = [
        Message.user("北京天气怎么样?"),
        Message.assistant("", [tc]),
        Message.tool_result("call_1", "晴,25℃"),
    ]
    payload = [m.to_openai_dict() for m in messages]

    assert [m["role"] for m in payload] == ["user", "assistant", "tool"], payload
    assert payload[1]["tool_calls"][0]["id"] == "call_1", payload
    assert payload[2]["tool_call_id"] == payload[1]["tool_calls"][0]["id"], \
        "★ tool_call_id 必须和 assistant 里的 id 一致"
check("★ 完整调用序列(user/assistant/tool)", t14)

def t15():
    tc1 = ToolCall(name="a", arguments={}, id="c1")
    tc2 = ToolCall(name="b", arguments={}, id="c2")
    messages = [
        Message.user("两件事"),
        Message.assistant("", [tc1, tc2]),
        Message.tool_result("c1", "结果1"),
        Message.tool_result("c2", "结果2"),
    ]
    payload = [m.to_openai_dict() for m in messages]
    roles = [m["role"] for m in payload]
    assert roles == ["user", "assistant", "tool", "tool"], roles
    assert roles.count("assistant") == 1, \
        "★ 只能是 1 条 assistant"
check("★ 1 assistant + 2 tool 结构", t15)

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

**期望输出：**

```
============================================================
ToolCall
============================================================
  ✅ to_openai_dict 结构正确
  ✅ arguments 出对象时是字符串
  ✅ 中文不被转义(ensure_ascii=False)
  ✅ from_openai_dict 把字符串解析成 dict
  ✅ 往返转换数据不变

============================================================
Message
============================================================
  ✅ user 消息不含 tool_calls 键
  ✅ tool 消息带 tool_call_id
  ✅ 非 tool 消息不带 tool_call_id
  ✅ assistant 带一个工具调用
  ✅ ★ assistant 一条消息装多个调用
  ✅ ★ 不传 tool_calls 时是空列表不是 None
  ✅ ★ 空 tool_calls 不输出该键
  ✅ 嵌套转换:Message 内部 arguments 也是字符串

============================================================
完整对话结构
============================================================
  ✅ ★ 完整调用序列(user/assistant/tool)
  ✅ ★ 1 assistant + 2 tool 结构

============================================================
✅ 全部通过 (15/15)
============================================================
```

---

# 六、常见错误

**写完跑之前，先对照这份清单自查：**

| # | 错误 | 症状 |
|---|---|---|
| 1 | `arguments` 没转字符串 | 测试 2 失败：`arguments 应该是字符串` |
| 2 | 忘了 `ensure_ascii=False` | 测试 3 失败：中文变成 `\u5317\u4eac` |
| 3 | `from_openai_dict` 忘了 `json.loads` | 测试 4 失败：`arguments 应该是 dict` |
| 4 | `from_openai_dict` 没用 `@classmethod` | 报错：`missing 1 required positional argument: 'self'` |
| 5 | `tool_calls` 写成 `= []` | 测试 11 可能通过，但多个实例会共享列表（隐性 bug） |
| 6 | `assistant` 忘了 `or []` | 测试 11 失败：`应该是空列表,实际 None` |
| 7 | `if self.tool_calls:` 写成了无条件 | 测试 6/12 失败：user 消息里出现了 `tool_calls: []` |
| 8 | `tool_call_id` 无条件输出 | 测试 8 失败：user 消息里出现了 `tool_call_id` |
| 9 | `lines.append` 顺序错 | 见下方"写代码时的思维陷阱" |

---

# 七、写代码时的思维陷阱（本组件特有）

## 陷阱 1：先 append 再补内容

**在 `to_openai_dict` 里，`line`（这里是 `d`）是**逐步构建**的：**

```python
d = {"role": ..., "content": ...}      # ① 基础
if self.tool_calls:
    d["tool_calls"] = ...              # ② 补充
if self.role == "tool":
    d["tool_call_id"] = ...            # ③ 补充
return d                               # ④ 最后返回
```

**⚠️ 不存在的"先存后补"问题** —— 因为它操作的是**同一个字典对象**，`d["x"] = ...` 是就地修改。

**（这个陷阱在 `format_validation_errors` 里真实出现过：那里用的是 `lines.append(line)`，如果先 append 再 `line += ...` 就白改了。）**

## 陷阱 2：两个 `to_openai_dict` 混淆

**`ToolCall` 和 `Message` 各有一个同名方法。**

**判断归属：看点号前面是谁。**

```python
tc.to_openai_dict()        # tc 是 ToolCall → 调 ToolCall 的
m.to_openai_dict()         # m 是 Message  → 调 Message 的
```

**返回值形状不同：**

```
ToolCall 的 → 有 "id" / "type" / "function"
Message 的  → 有 "role" / "content"
```

**`Message` 内部会调用 `ToolCall` 的（嵌套）。**

## 陷阱 3：`arguments` 到底该是字符串还是字典

**这个最容易绕晕。记住一句话：**

> **API 边界永远是字符串，你的代码内部永远是字典。**

```python
# 从 API 拿到(字符串) → json.loads → 存进对象(dict)
# 对象里(dict) → 用 ** 执行工具
# 发给 API 前(dict) → json.dumps → 字符串
```

**对应到两个方法：**

| 方法 | arguments 处理 |
|---|---|
| `to_openai_dict` | `json.dumps`（dict → 字符串） |
| `from_openai_dict` | `json.loads`（字符串 → dict） |

---

# 八、完成标志

- [ ] 15 个验收测试全过
- [ ] 对照"常见错误"表自查过一遍
- [ ] 能回答：为什么 `tool_calls` 要用 `field(default_factory=list)`？
- [ ] 能回答：为什么 `from_openai_dict` 要 `@classmethod`，`to_openai_dict` 不用？
- [ ] 能回答：一轮里模型调 3 个工具，产生几条 assistant、几条 tool？

**全部打勾后，可以进行构建手册 02。**

# react_agent.py 复盘笔记

> 文件：`miniagent/agents/react_agent.py`
> 自测成绩：**5.5 / 12**（核心文件，题目偏难）
> 一句话概括：**把「手动跑一轮」变成「跑到模型不再要工具为止」的循环**

---

## 这个文件在项目中的位置

```
用户输入
   ↓
ReActAgent.run()          ← 本文件
   ├─ Message / ToolCall          (core/message.py)
   ├─ ToolRegistry.to_openai_schemas()   (tools/registry.py)
   ├─ ToolRegistry.execute()             (tools/registry.py)
   └─ Tool.execute()                     (tools/base.py)
   ↓
最终答案
```

**它本身没有新数据结构，全部工作是「把已有零件串成循环」。**

---

# 一、核心循环骨架

```python
async def run(self, user_input: str) -> str:
    messages = [Message.user(user_input)]                  # ① 初始消息

    for step in range(1, self.max_steps + 1):              # ② 循环边界
        resp = self.client.chat.completions.create(        # ③ 调模型
            model=self.model,
            messages=[m.to_openai_dict() for m in messages],
            tools=self.registry.to_openai_schemas(),
        )
        msg = resp.choices[0].message

        if not msg.tool_calls:                             # ④ 唯一出口
            return msg.content

        tool_calls = [ToolCall.from_openai_dict(...)       # ⑤ 解析
                      for raw in msg.tool_calls]

        messages.append(Message.assistant(msg.content or "", tool_calls))  # ⑥ 一条!

        for tc in tool_calls:                              # ⑦ 执行 + 回喂
            result = await self.registry.execute(tc.name, tc.arguments)
            messages.append(Message.tool_result(tc.id, result.content))

    return f"已达到最大推理轮数（{self.max_steps}），未能得出结论。"   # ⑧ 兜底
```

**整个文件就这一个方法（加 `__init__`）。**

---

# 二、带例子的完整流程

**工具：** `get_weather(city)` + `search_hotel(city)`

**用户输入：** `"上海天气怎么样？然后帮我找一下上海的酒店"`

## 第 1 轮

**① 构造初始消息**

```python
messages = [Message(role="user", content="上海天气怎么样？然后帮我找一下上海的酒店")]
# 只有 1 条
```

**③ 调模型**

```python
messages=[{"role": "user", "content": "上海天气怎么样？然后帮我找一下上海的酒店"}]
tools=[get_weather的schema, search_hotel的schema]
```

**④ 模型返回**

```python
resp.choices[0].finish_reason = "tool_calls"
resp.choices[0].message.content = ""                    # ← 空!
resp.choices[0].message.tool_calls = [
    FunctionToolCall(id="call_aaa", name="get_weather",  arguments='{"city": "上海"}'),
    FunctionToolCall(id="call_bbb", name="search_hotel", arguments='{"city": "上海"}'),
]
#                                                        ↑ 字符串,不是 dict
```

**⚠️ 三个关键点：**

1. `content` 是空字符串
2. `arguments` 是字符串
3. **一次返回了 2 个 tool_calls**

**⑤ 解析成自己的对象**

```python
tool_calls = [
    ToolCall(name="get_weather",  arguments={"city": "上海"}, id="call_aaa"),
    ToolCall(name="search_hotel", arguments={"city": "上海"}, id="call_bbb"),
]
#                                ↑ json.loads 转成了 dict
```

**⑥ 回填 assistant（一条！）**

```python
messages.append(Message.assistant("", tool_calls))
#                                        ↑ 整个列表
```

**现在 messages 是 2 条：**

```python
[
    Message(role="user", content="上海天气怎么样？..."),
    Message(role="assistant", content="", tool_calls=[tc1, tc2]),   # ← 一条含两个
]
```

**⑦ 逐个执行 + 回喂**

```python
# 第 1 个
result = await self.registry.execute("get_weather", {"city": "上海"})
# → ToolResult(content="上海：晴，25℃", is_error=False)
messages.append(Message.tool_result("call_aaa", "上海：晴，25℃"))

# 第 2 个
result = await self.registry.execute("search_hotel", {"city": "上海"})
# → ToolResult(content="上海找到 3 家酒店", is_error=False)
messages.append(Message.tool_result("call_bbb", "上海找到 3 家酒店"))
```

**第 1 轮结束，messages 共 4 条：**

```
[0] user
[1] assistant(tool_calls=[call_aaa, call_bbb])     ← 1 条
[2] tool(tool_call_id=call_aaa)
[3] tool(tool_call_id=call_bbb)
```

## 第 2 轮

**③ 再调模型**（4 条消息全部转成 dict 发过去）

**④ 模型返回**

```python
resp.choices[0].finish_reason = "stop"          # ← 变了!
resp.choices[0].message.content = "已经帮你查好了：..."
resp.choices[0].message.tool_calls = None       # ← 没有了
```

**⑤ 判断：没有 tool_calls → `return msg.content`**

**循环结束。**

---

# 三、六个关键设计点

## ① `max_steps` 是硬上限

```python
for step in range(1, self.max_steps + 1):
```

**防止模型陷入「调工具 → 看结果 → 又调同一个工具」的死循环。**

**用满后掉出循环，返回提示文案。**

---

## ② `step` 只用于打印

```python
for step in range(1, self.max_steps + 1):
    print(f"\n--- 第 {step} 轮 ---")
```

**`step` 在代码里出现的唯一位置就是这行 print。**

**`range(1, max_steps + 1)` 从 1 开始，因为给人看的轮次从 1 数起。**

---

## ③ 唯一的 `return` 在循环内

```python
if not msg.tool_calls:
    return msg.content
```

**这是**正常出口** —— 模型不再要工具，给出最终答案。**

**对比：`max_steps` 用满不是 `return`，而是 `for` 循环**自然结束**，走到函数末尾那一行。**

| 情况 | 机制 |
|---|---|
| 模型给出答案 | **`return` 跳出循环** |
| max_steps 用满 | **`for` 跑完，自然结束** |

---

## ④ `msg.content or ""` 防的是 `None`

```python
Message.assistant(msg.content or "", tool_calls)
```

**模型要求调工具时，`content` 可能是 `None` 或 `""`（两种都可能）。**

**而 `Message.content` 声明是 `str`：**

```python
content: str = ""
```

**传 `None` 进去会导致 `to_openai_dict()` 输出 `"content": None`，API 可能拒绝。**

**`or ""` 的效果：**

```python
None or ""    → ""        （None 是假值）
""   or ""    → ""        （空字符串是假值）
"你好" or ""   → "你好"    （非空是真值）
```

**保证 content 一定是字符串。**

---

## ⑤ assistant 必须在 `for` **外面**（★ 最易错）

```python
# ✅ 正确
messages.append(Message.assistant(msg.content or "", tool_calls))   # for 外,一条
for tc in tool_calls:
    messages.append(Message.tool_result(tc.id, result.content))

# ❌ 错误
for tc in tool_calls:
    messages.append(Message.assistant(msg.content or "", [tc]))      # for 内,多条
    messages.append(Message.tool_result(tc.id, result.content))
```

### ⚠️ 实测纠正：错误写法**不会**直接 400

**我原先的判断是错的。实测（`exp_assistant_position.py`）结果：**

| 写法 | 消息条数 | API 结果 |
|---|---|---|
| 正确（1 assistant） | 4 条 | ✅ 成功 |
| 错误（2 assistant） | 5 条 | ✅ **也成功** |

**DeepSeek 接受了错误写法。**

**原因：协议真正的要求是「每条 tool 消息的 `tool_call_id` 能在**前面某条** assistant 里找到」，而不是「必须紧随其后」。**

**错误写法的 id 也都对上了，所以服务端认为合法。**

### 那为什么还要写对的

**① 忠于模型行为** —— 模型**一次**说了两件事，就该记成**一条**消息。写成两条是**篡改历史**。

**② 可移植性** —— DeepSeek 宽容，不代表其他 provider 也宽容：

| Provider | 校验严格度 |
|---|---|
| DeepSeek | 宽松（实测通过）|
| OpenAI 官方 | **更严格**，可能拒绝 |
| 企业网关 | 更严 |

**③ `content` 会被重复** —— 如果模型那次发言有文字：

```python
messages.append(Message.assistant("我来帮你查一下", [tc1]))   # 第 1 条
messages.append(Message.assistant("我来帮你查一下", [tc2]))   # 第 2 条 ← 同一句话重复!
```

### 语义对比

```
正确写法:
  assistant: "我要查天气，还要查酒店"     ← 一次发言,两个要求
  tool: 天气结果
  tool: 酒店结果

错误写法:
  assistant: "我要查天气"                ← 第 1 次发言
  tool: 天气结果
  assistant: "我要查酒店"                ← 第 2 次发言(模型没这么说过!)
  tool: 酒店结果
```

**面试可以讲这个：**

> "我是靠**实测**发现这点的。我原以为多写 assistant 会 400，实测发现 DeepSeek 接受了。但正确的理由不是'会不会报错'，而是**是否忠于模型的实际行为** —— 模型一次说了两件事，就该记成一条消息。而且换 provider 可能就不宽容了。"

---

## ⑥ 工具失败**不中断**循环

```python
result = await self.registry.execute(tc.name, tc.arguments)
#       ↑ 永远返回 ToolResult,不抛异常
messages.append(Message.tool_result(tc.id, result.content))
#                                    ↑ 错误信息也照样回喂
```

**两层保护：**

```python
# registry.execute
if name not in self._tools:
    return ToolResult(content="工具不存在...", is_error=True)     # return,不是 raise

# Tool.execute
try:
    ...
except Exception as e:
    return ToolResult(content=f"工具执行失败: {e}", is_error=True)  # return,不是 raise
```

**所以即使模型幻觉工具名、参数写错、工具内部报错，循环都不断。**

**模型看到错误信息后能自己纠正 —— 这就是「失败可恢复」的完整闭环。**

---

# 四、缺失的功能

**当前 `run()` 是个能用的最小实现，但有明显缺口：**

## 缺口 1：没有会话历史（最关键）

```python
async def run(self, user_input: str) -> str:
    messages: list[Message] = [Message.user(user_input)]      # ← 每次都重建!
```

**每次调 `run()` 都把历史清空：**

```python
await agent.run("北京天气怎么样？")     # messages = [user, assistant, tool, assistant]
await agent.run("那上海呢？")           # messages = [user("那上海呢？")]  ← 前面全丢了!
```

**模型不知道"那"指什么。**

**正确做法是存在 `self` 上：**

```python
def __init__(self, ...):
    self.messages: list[Message] = []

async def run(self, user_input):
    self.messages.append(Message.user(user_input))     # 累加,不重建
```

**这就是计划书 Week 3「会话历史 + 简单记忆」要补的。**

## 缺口 2：没有 trace

**现在只有 `print`：**

```python
print(f"\n--- 第 {step} 轮 ---")
print(f"finish_reason = {resp.choices[0].finish_reason}")
print(f"  {mark} {tc.name}({tc.arguments}) → {result.content[:60]}")
```

**问题：输出混在业务代码里、无法落盘分析、无法统计耗时。**

## 缺口 3：没有 usage 统计

```python
resp = self.client.chat.completions.create(...)
# resp.usage 里有 token 用量,但代码没用
```

**跑完不知道花了多少 token / 多少钱。**

## 缺口 4：返回类型太贫瘠

**只返回 `str`，调用方拿不到：**

- 用了哪些工具
- 跑了几轮
- token 用量
- trace

**计划书里的 `AgentResult` 就是解决这个的。**

---

# 五、答疑记录

## Q：为什么 registry 会返回 base.py 里的 `to_openai_schema`？

**两个方法只差一个字母：**

| 类 | 方法 | 返回 |
|---|---|---|
| `Tool` | `to_openai_schema()` | **一个 dict** |
| `ToolRegistry` | `to_openai_schemas()` | **一个 list[dict]** |

**调用链：**

```
react_agent.py
    self.registry.to_openai_schemas()
         ↓
    ToolRegistry.to_openai_schemas()          (registry.py)
        return [t.to_openai_schema() for t in self.tools()]
                 ↓
        Tool.to_openai_schema()                (base.py)
            return {"type": "function", "function": {...}}
```

**registry 只负责「收集」，具体转换是每个 Tool 自己做的。**

**这和 `message.py` 里是同一套模式：**

```python
Message.to_openai_dict()
    └─ 内部调 ToolCall.to_openai_dict()
```

**都是「外层收集，内层转换」。**

## Q：`[m.to_openai_dict() for m in messages]` 调的是哪个？

**`Message.to_openai_dict`。**

**判断方法：`m` 是 `messages` 列表的元素，而 `messages` 装的是 `Message` 对象。**

**`ToolCall.to_openai_dict` 是 `Message.to_openai_dict` **内部**调用的 —— 你看不到，但它在执行。**

## Q：为什么每轮都要重新算 `to_openai_schemas()`？

**因为要保证「万一 registry 变了，能拿到最新清单」—— 正确性优先于微优化。**

**代价极小（16 个工具就是 16 次字典构造），相比一次 API 调用可忽略。**

**真要优化应该缓存 `Tool.to_openai_schema()` 的结果，但那属于过早优化。**

---

# 六、面试可讲点

**① ReAct 循环怎么实现的**

> "循环体很短：调模型 → 看有没有 tool_calls → 有就执行并回喂 → 没有再问一次 → 直到模型给出最终答案，或者用满 max_steps。
>
> 真正的工程量不在骨架，在**容错**：模型返回空 content、参数是字符串要转 dict、工具失败要能回喂、模型可能死循环。"

**② 最经典的坑**

> "模型要求调工具时 `content` 是空字符串。很多人看到空就 `continue`，结果忘了把 assistant 消息加回去 —— 下一次请求直接 400。这条 assistant 消息必须带 `tool_calls`，而且要在 tool 消息**之前**。"

**③ 一次多个工具调用**

> "模型一次可能返回多个 tool_calls。这时候要回填**一条** assistant 消息（含全部 tool_calls），再跟 **N 条** tool 消息。
>
> 我实测过把 assistant 写在循环里（生成 N 条）的情况 —— DeepSeek 居然接受了，不会 400。但那是**篡改模型行为**：模型一次说了两件事，记成两条消息就失真了，而且换到校验更严的 provider 可能会失败。"

**④ 失败可恢复设计**

> "工具执行失败我不让它抛异常，而是转成 `ToolResult(is_error=True)`，把错误信息作为 Observation 回喂给模型。模型看到'缺少参数 b'往往能自己改对重试。
>
> 因为 `registry.execute` 和 `Tool.execute` 两层都是 return 而不是 raise，所以整个循环不会因为工具失败而中断。"

---

# 七、遗留 TODO

- [ ] **会话历史**：`messages` 存到 `self` 上，支持多轮对话（Week 3）
- [ ] **trace**：把 print 换成结构化的 `AgentTrace`
- [ ] **usage 统计**：收集 `resp.usage`
- [ ] **返回 `AgentResult`**：不只返回字符串
- [ ] **system prompt**：现在没有系统提示词
- [ ] **`exp_assistant_position.py`** 是实验脚本，验证完可以删或挪到 `tests/`

---

# 八、附：本次复盘用的验证脚本

**`exp_assistant_position.py`** —— 对比"assistant 在 for 内/外"两种写法的 API 行为。

**这个脚本的价值：它推翻了一个想当然的结论。**

**教训：**

> **只推理不实测，会以为错了；只 print 不验证，会以为对了。**

**两种错误都要靠「跑一下」来避免。**

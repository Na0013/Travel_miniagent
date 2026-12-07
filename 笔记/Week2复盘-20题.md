# Week 2 复盘：20 题自测 + 详解

> 范围：`core/` + `tools/` + `agents/react_agent.py` + `models/schemas.py`
> 成绩：**7 题完全正确，9 题需补充，4 题不会**
>
> 用法：先自己答题，再对照答案。带 ★ 的是面试高频点。

---

# 目录

```
第一组  数据结构（Q1-Q5）
第二组  工具系统（Q6-Q10）
第三组  ReAct 循环（Q11-Q15）
第四组  LLM 客户端 + 校验层（Q16-Q20）
附录    Week 2 完整数据流
附录    需要重点补的 4 个点
```

---

# Week 2 造出了什么

```
core/
├── config.py     LLMConfig                   从 .env 加载配置
├── llm.py        LLMClient / LLMResponse     封装 SDK
└── message.py    Message / ToolCall          数据结构

tools/
├── base.py       Tool / @tool / ToolResult   单个工具
└── registry.py   ToolRegistry                管理多个工具

agents/
└── react_agent.py  ReActAgent                循环

models/
└── schemas.py    数据契约 + 错误翻译 + 校验重试
```

**84 个单元测试全过，全部离线运行（不需要 API Key）。**

---

# 第一组：数据结构

## Q1. `Message` 和 `ToolCall` 各管什么？什么关系？

**答：**

| 类 | 管什么 |
|---|---|
| `Message` | **一条消息**（谁说的、说了什么） |
| `ToolCall` | **一次工具调用请求**（调哪个、传什么、id） |

**关系是**嵌套**（包含），不是并列：**

```python
Message(role="assistant", content="", tool_calls=[tc1, tc2, tc3])
#                                                ↑ 可以有 0~N 个
```

**⚠️ 常见误区：** 说成"ToolCall 管工具函数"不准确 —— 它管的是**调用请求**，不是函数本身。

---

## Q2. `ToolCall.arguments` 在三个时刻分别是什么类型？

**答：**

| 时刻 | 类型 | 转换动作 |
|---|---|---|
| **A. API 刚返回** | **字符串** | — |
| **B. 你的对象里** | **dict** | `json.loads` |
| **C. 发给 API 前** | **字符串** | `json.dumps` |

**完整链路：**

```
A 字符串  ──loads──►  B dict  ──dumps──►  C 字符串
```

**为什么存 dict（B）？**

因为执行工具要用 `**` 解包：

```python
get_weather(**tc.arguments)      # ** 只接受 mapping,字符串不行
```

**⚠️ 记忆法：** API 边界永远是字符串。

---

## Q3. 模型要求调工具时 content 是空字符串，能跳过 assistant 消息吗？★

**答：不能。**

**但要注意，真正的关键不是"content 要写成空字符串"，而是"assistant 消息必须带 `tool_calls`"。**

```python
messages.append(Message.assistant(msg.content or "", tool_calls))
#                             ↑ content 可空        ↑ 这才是重点
```

**为什么不能跳过：**

```
跳过 = 不 append assistant 消息
     ↓
messages 里只有 tool 消息,没有对应的 assistant
     ↓
API 400:
  "Messages with role 'tool' must be a response to a
   preceding message with 'tool_calls'"
```

**这是 Agent 循环最经典的坑** —— 很多人看到 content 为空就 `continue`，结果下一次请求直接 400。

---

## Q4. 一轮里模型要调 3 个工具：几条 assistant、几条 tool？

**答：1 条 assistant + 3 条 tool。**

**为什么 assistant 只有 1 条：**

**因为 assistant 消息代表"模型的**一次发言**"。**

```
模型的这次回复:
  "我要调 get_weather、search_hotel、add 这三个工具"
  ↑ 这是一次发言,包含三个要求
```

```python
Message(role="assistant", tool_calls=[tc1, tc2, tc3])
#                        ↑ 一条消息里装三个 tool_calls
```

**错误写法（等于模型说了三次话）：**

```python
Message(role="assistant", tool_calls=[tc1])   # ❌
Message(role="assistant", tool_calls=[tc2])
Message(role="assistant", tool_calls=[tc3])
```

**为什么 tool 是 3 条：**

**因为每个工具执行一次产生一个结果，要一对一说明"这是回复哪个调用的"。**

```python
Message(role="tool", tool_call_id="call_a", content="...")   # 对应 tc1
Message(role="tool", tool_call_id="call_b", content="...")   # 对应 tc2
Message(role="tool", tool_call_id="call_c", content="...")   # 对应 tc3
```

**类比：**

```
一次会议记录(assistant)  →  里面列了 3 项待办
3 条完成汇报(tool)       →  每项单独汇报
```

---

## Q5. `tool_call_id` 必须等于什么？★

**答：必须等于 assistant 消息里对应那个 `tool_calls` 元素的 `id`。**

```python
[
  {"role": "assistant",
   "tool_calls": [{"id": "call_abc", ...}]},     # ← 这里声明了 call_abc
  {"role": "tool",
   "tool_call_id": "call_abc", ...}              # ← 这里必须对上
]
```

**为什么需要 id 配对：**

**因为模型一次可能返回 3 个调用，服务端要知道"每条 tool 结果是回复哪个调用的"。**

**★ 重要区分：两个配对机制**

| 机制 | 谁在用 | 作用 |
|---|---|---|
| **位置**（`zip`） | **你自己的代码** | 找到"这个结果属于哪个调用" |
| **id** | **API 服务端** | 告诉服务端"这条结果回复哪个调用" |

**你自己的代码流程：**

```python
results = execute(all_calls)                    # 拿到 3 个结果
for call, result in zip(tool_calls, results):   # ← 位置配对
    {"tool_call_id": call.id, "content": result}  # ← 填 id
```

**先用位置找到对应关系，再把 id 填进去。两个都需要。**

---

# 第二组：工具系统

## Q6. 为什么要自动生成 schema？手写会出什么问题？★

**答：手写有两个问题 —— 拼写错误、以及更严重的"漂移"。**

**① 拼写/漏写**

```python
"name": "get_wether"      # ❌ 拼错了,模型找不到这个工具
"required": ["city"]      # ❌ 漏了 unit
```

**② 漂移（更隐蔽）**

```python
# 你把 unit 改成必填
def get_weather(city: str, unit: str) -> str:      # ← 改了这里
    ...

# 但 TOOLS 里忘了改
"required": ["city"]                                # ← ❌ 还是旧的说 unit 可选
```

**后果：** 模型以为 unit 可选 → 不传 → 函数报 `missing required argument`。

**为什么漂移比拼写错误更严重：**

**因为 schema 和函数签名在**两个不同的地方**，改了一处忘了另一处。测试也不一定覆盖到。**

**自动生成就杜绝了这个问题 —— schema 从函数签名和 docstring 推导，不可能不一致。**

---

## Q7. `build_parameters` 从哪两个来源拿信息？各拿到什么？★

**答：**

| 来源 | 用什么拿 | 拿到什么 |
|---|---|---|
| **函数签名** | `inspect.signature(func)` | 参数名、**类型**、**默认值** |
| **docstring** | `parse_docstring(func.__doc__)` | 参数**说明** |

**图示：**

```
def get_weather(city: str, unit: str = "celsius") -> str:
                └────────┬─────────┘
                         │
                 ① 函数签名
                         ↓
        city: annotation=str,  default=empty
        unit: annotation=str,  default="celsius"
                         │
                         │  类型 ✓   默认值 ✓
                         │  说明 ✗   ← 签名里没有!
                         │
"""查询指定城市的当前天气。              ┌──────────────┐
                                    │   合并        │
Args:                               │              │
    city: 城市名，如 北京  ──②──►    │  properties  │
    unit: 温度单位                   │  required    │
"""                                 └──────────────┘
         │
   func.__doc__
         │
  parse_docstring(...)
         ↓
   {"city": "城市名，如 北京", "unit": "温度单位"}
         │
         │  说明 ✓   ← 只有这里有!
```

**★ 这不是设计选择，是 Python 的语言事实** —— 两类信息存在不同地方。

**所以任何"自动生成 schema"的工具（包括 FastAPI）都得解析这两个来源。**

---

## Q8. 参数有默认值，该不该进 `required`？

**答：不该。**

```python
def get_weather(city: str, unit: str = "celsius") -> str:
#               ↑ 没默认值 → 必填      ↑ 有默认值 → 可选
```

**判断代码：**

```python
if param.default is inspect.Parameter.empty:
    required.append(name)
```

**`is inspect.Parameter.empty` 的判断：**

| 参数 | `param.default` | 结果 |
|---|---|---|
| `city` | `inspect._empty` | 进 required |
| `unit` | `"celsius"` | 不进 |

**为什么用 `is` 不用 `==`：**

**因为 `empty` 是个**单例标记对象**。Python 惯例：单例（`None`/`True`/`False`/`empty`）用 `is` 比较。**

---

## Q9. `get()` 抛异常，`execute()` 返回错误 —— 为什么不一样？★★★

**这是本组最重要的一题。**

**答：判断依据是"谁在调用"。**

| 方法 | 谁调用 | 出错怎么办 |
|---|---|---|
| `get(name)` | **你**（写代码时） | **raise** —— **你**要立刻改代码 |
| `execute(name, args)` | **模型**（运行时） | **return 错误** —— **模型**要自己纠正 |

**具体场景：**

```python
# ① get：你在写代码时用
tool = registry.get("get_wether")        # 打错字了
# → KeyError 立刻炸,你马上发现并改对 ✅


# ② execute：模型触发的
# 模型返回 ToolCall(name="get_wether", ...)   ← 模型幻觉
result = await registry.execute("get_wether", {})
# → ToolResult(is_error=True, "工具不存在。可用工具：add, get_weather")
# → 回喂给模型 → 模型看到后重选正确的工具 ✅
```

**如果 `execute` 也抛异常：**

```
模型幻觉工具名 → 异常冒泡 → ReAct 循环断掉 → 用户看到崩溃
```

**★ 一句话总结：**

> **面向开发者的接口 → 抛异常（要你立刻修）**
> **面向模型的接口 → 返回错误（让它自己改）**

**同样的原则也体现在 `Tool.execute` 里的 `try/except`。**

---

## Q10. `Tool.execute` 里为什么判断 `iscoroutinefunction`？★

**答：因为被包装的函数可能是同步的，也可能是异步的。**

```python
@tool
def get_weather(city: str) -> str:          # 同步函数
    return "晴"

@tool
async def mcp_tool(city: str) -> str:       # 异步函数(Week 3 的 MCP 工具)
    return await something()
```

**不判断会怎样：**

```python
result = self.func(**kwargs)      # 如果 func 是 async,result 是【协程对象】
return ToolResult(content=str(result))
# → content = "<coroutine object at 0x...>"     ← 工具根本没跑!
```

**三个后果：**

| 后果 | 严重性 |
|---|---|
| 工具**根本没执行** | ⚠️⚠️⚠️ |
| 模型收到乱码 → 开始编造答案 | ⚠️⚠️⚠️ |
| **Week 3 接 MCP 时全部失效**（MCP 工具全是 async） | ⚠️⚠️⚠️ |

**而且这个 bug **不崩溃**，只是"结果不对" —— 最难查的那种。**

**还会看到警告：**

```
RuntimeWarning: coroutine 'mcp_tool' was never awaited
```

**★ 设计价值：接口归一化**

```python
# 上层(registry / ReAct 循环)只需要:
result = await tool.execute(...)
# 不用关心底层是 sync 还是 async
```

**好处：**

- 写工具时可以随便选 sync 或 async
- MCP 工具（async）和本地工具（sync）在 registry 里**一视同仁**
- ReAct 循环不用写 `if 是MCP: await ... else: ...`

---

# 第三组：ReAct 循环

## Q11. 循环的两个出口分别在哪？★

**答：两个出口机制不同 —— 一个是 `return`，一个是循环自然结束。**

| 情况 | 机制 | 代码位置 |
|---|---|---|
| **模型没要工具** | **`return` 跳出** | 循环内 |
| **max_steps 用满** | **`for` 跑完，自然结束** | 循环外 |

```python
for step in range(1, self.max_steps + 1):
    response = await self.llm.complete(...)
    if not response.tool_calls:
        return response.content        # ← 出口 1：循环内 return
    ...

# ← 循环自然结束（没被 return 打断）
return f"已达到最大推理轮数（{self.max_steps}）..."    # ← 出口 2
```

**⚠️ 常见混淆：** 说"两个都退出循环"不够精确 —— 一个是**提前 return**，一个是**跑完整个 range**。

---

## Q12. `messages.append(Message.assistant(...))` 为什么在 `for` 外面？★

**答：因为 assistant 消息只能有一条，要包含**全部** `tool_calls`。**

```python
# ✅ 正确
messages.append(Message.assistant(response.content or "", tool_calls))   # for 外,一条
for tc in tool_calls:
    messages.append(Message.tool_result(tc.id, result.content))

# ❌ 错误
for tc in tool_calls:
    messages.append(Message.assistant(response.content or "", [tc]))     # for 内,多条
```

**错误写法（3 个工具时）会生成：**

```
assistant(tool_calls=[tc1])     ← 第 1 条
tool(tc1)
assistant(tool_calls=[tc2])     ← 第 2 条!不该有
tool(tc2)
assistant(tool_calls=[tc3])     ← 第 3 条!不该有
tool(tc3)
```

**正确结构：**

```
assistant(tool_calls=[tc1, tc2, tc3])   ← 只有 1 条
tool(tc1)
tool(tc2)
tool(tc3)
```

**★ 实测补充（重要）：**

**DeepSeek **接受了**错误写法，没有 400。**

**原因：** 协议真正的要求是「每条 tool 消息的 `tool_call_id` 能在**前面某条** assistant 里找到」，而不是「必须紧随其后」。错误写法的 id 也都对上了。

**那为什么还要写对的：**

| 理由 | 说明 |
|---|---|
| **① 忠于模型行为** | 模型**一次**说了两件事，就该记成**一条**消息。写成两条是**篡改历史** |
| **② 可移植性** | DeepSeek 宽容，不代表 OpenAI/企业网关也宽容 |
| **③ content 会被重复** | 模型发言有文字时，同一句话会被复制 N 遍 |

---

## Q13. 工具执行失败时，循环会中断吗？★★

**答：不会。因为 `execute` 两层都是 `return` 而不是 `raise`。**

**第一层 —— `registry.execute`：**

```python
async def execute(self, name: str, arguments: dict) -> ToolResult:
    if name not in self._tools:
        return ToolResult(                    # ← return,不是 raise
            content=f"工具 {name!r} 不存在。可用工具：{', '.join(self.names())}",
            is_error=True,
        )
    return await self._tools[name].execute(**arguments)
```

**第二层 —— `Tool.execute`：**

```python
async def execute(self, **kwargs) -> ToolResult:
    try:
        if inspect.iscoroutinefunction(self.func):
            result = await self.func(**kwargs)
        else:
            result = self.func(**kwargs)
        return ToolResult(content=str(result))
    except Exception as e:
        return ToolResult(                     # ← return,不是 raise
            content=f"工具执行失败: {e}", is_error=True
        )
```

**所以在 `react_agent` 里：**

```python
for tc in tool_calls:
    result = await self.registry.execute(tc.name, tc.arguments)
#           ↑ 永远返回 ToolResult,不管成功失败
    messages.append(Message.tool_result(tc.id, result.content))
#                                    ↑ 错误信息也照样回喂!
```

**走一遍"模型幻觉工具名"的场景：**

```python
# 模型返回 ToolCall(name="get_wether", ...)   ← 拼错了

result = await self.registry.execute("get_wether", {"city": "北京"})
# → ToolResult(content="工具 'get_wether' 不存在。可用工具：add, get_weather",
#              is_error=True)

messages.append(Message.tool_result("call_xxx",
    "工具 'get_wether' 不存在。可用工具：add, get_weather"))
# ↑ 错误信息回喂给模型

# 回到循环顶部,再调模型
# 模型看到 Observation 后想:"哦,我拼错了" → 下一轮用 get_weather
```

**★ 这就是"失败可恢复"的完整闭环。**

**如果 `execute` 抛异常，循环就断了，模型根本没机会纠正。**

**对照：`registry.get()` 找不到工具时**抛 `KeyError`** —— 因为那是**你**写代码时用的。**

---

## Q14. `max_steps` 用满时返回什么？有更好的做法吗？

**答：现在返回一句提示文案。**

```python
return (
    f"已达到最大推理轮数（{self.max_steps}），未能得出结论。"
    "请换一种问法，或调大 max_steps。"
)
```

**★ 用户视角的问题：**"已达到最大推理轮数" → 不知所云。

**更好的做法（两级降级）—— 参考 nanobot：**

```python
if spec.finalize_on_max_iterations:
    terminal_content = await self._try_finalize_after_max_iterations(...)  # ①
if terminal_content is None:
    terminal_content = self._max_iterations_fallback(spec)                 # ②
```

**① 再调一次模型** —— "基于以上信息给个答案"（已经积累了那么多轮工具结果，丢掉可惜）
**② 实在不行用兜底文案**

**收益：**

| 做法 | 用户看到 |
|---|---|
| 现在 | "已达到最大推理轮数"（？？？） |
| 改进后 | 一份基于已有信息的答案（至少有用） |

**★ 面试可讲：** "失败也要给用户一个可用的结果，而不是一个错误码。"

**→ 加进 TODO。**

---

## Q15. 现在这个循环缺什么功能？★

**答：最主要的是**会话历史**。**

**问题：**

```python
async def run(self, user_input: str) -> str:
    messages: list[Message] = [Message.user(user_input)]      # ← 每次都重建!
```

**每次调 `run()` 历史都清空：**

```python
await agent.run("北京天气怎么样？")     # 正常
await agent.run("那上海呢？")           # messages 只有 [user("那上海呢？")]
                                       # 模型不知道"那"指什么
```

**修法：存到 `self` 上：**

```python
def __init__(self, ...):
    self.messages: list[Message] = []

async def run(self, user_input):
    self.messages.append(Message.user(user_input))     # 累加,不重建
    ...
```

**这是计划书 Week 3「会话历史 + 简单记忆」的任务。**

**其他缺失：**

| 缺失 | 影响 |
|---|---|
| **trace 可观测性** | 现在只有 `print`，无法落盘分析 |
| **usage 统计** | 不知道花了多少 token / 多少钱 |
| **返回 `AgentResult`** | 只返回字符串，调用方拿不到中间信息（用了哪些工具、跑了几轮） |

---

# 第四组：LLM 客户端 + 校验层

## Q16. 为什么要抽 `LLMClient` 这一层？★

**答：三个理由。**

**① 换 provider 只改一处**

```python
# 不抽:react_agent 里硬编码
from openai import OpenAI
client = OpenAI(api_key=..., base_url="https://api.deepseek.com")
# 换成通义 → 要改 react_agent

# 抽了:改 config 就行
cfg = LLMConfig.load()      # .env 里改 DEEPSEEK_BASE_URL
```

**② 隔离 SDK 细节**

```python
# 不抽:react_agent 要懂这些
resp = self.client.chat.completions.create(...)
msg = resp.choices[0].message
tool_calls = [ToolCall.from_openai_dict({...}) for raw in msg.tool_calls]

# 抽了:react_agent 只看到
response = await self.llm.complete(messages, tools=schemas)
response.tool_calls      # 已经是 ToolCall 对象
```

**③ 测试变简单（亲身经历）**

**重构后 `FakeClient` 从"伪造四层嵌套 SDK 对象"变成"直接构造 `LLMResponse`"：**

```python
# 改造前:要伪造四层
SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
    content="", tool_calls=[SimpleNamespace(
        id=..., function=SimpleNamespace(name=..., arguments=...)
    )]
))])

# 改造后:直接构造
LLMResponse(content="", tool_calls=[ToolCall(name=..., arguments=..., id=...)])
```

---

## Q17. `LLMClient` 用 `AsyncOpenAI` 而不是 `OpenAI`，为什么？

**答：因为同步调用会**阻塞事件循环**，而且 Week 3 要并发。**

```python
# 同步客户端
resp = self._client.chat.completions.create(...)      # 阻塞!整个事件循环停住

# 异步客户端
resp = await self._client.chat.completions.create(...)   # 让出控制权
```

**为什么 Week 3 会出问题：**

```python
# 多 Agent 并发
results = await asyncio.gather(
    weather_agent.run(...),
    hotel_agent.run(...),
    route_agent.run(...),
)
# 如果里面用同步客户端 → 三个"并发"实际变成串行
# 耗时 = 3 倍,而不是 1 倍
```

**一句话：** 异步系统里用同步客户端，等于放弃了并发能力。

---

## Q18. 数据契约的三层防线是什么？★★

**答：**

```
① 契约       Pydantic 模型定义"什么叫合法"
              ↓ 失败
② 校验+重试   validate_or_retry：把具体错误回喂给模型,让它自己改
              ↓ 重试耗尽
③ 兜底       调用方捕获 ContractError 后降级
```

**对应到代码：**

| 层 | 代码 |
|---|---|
| ① | `WeatherInfo` / `Attraction` / `DayPlan` / `TravelPlan` |
| ② | `validate_or_retry` |
| ③ | 调用方的 `except ContractError` |

**★ 核心认知：**

> **错误信息越具体，模型自我修正的成功率越高。**
>
> "格式不对" → 模型瞎猜，可能又错一遍
> "字段 days 期望整数，实际收到 '三天'" → 模型基本一次改对

**这段就是你简历里那句"校验 + 重试 + 兜底"的实质。**

---

## Q19. `format_validation_errors` 输出的"三块信息"是哪三块？★

**答：**

```
字段 temperature_c        期望数字...              实际收到 'abc'
     ↑                        ↑                        ↑
   哪里错了                错在哪                  现在是什么
   (_format_loc)        (_TYPE_HINTS)          (_format_value)
```

**主干三块 + 两个"按错误类型补充"：**

| 补充 | 触发条件 | 加什么 |
|---|---|---|
| 允许的值 | `err["type"] == "enum"` | `允许的值：'relaxed', 'balanced' / 'intensive'` |
| 上下限 | 四种范围错误 | `上限是 24.0` |

**完整输出示例：**

```
数据校验失败（目标结构：TravelPlan），共 3 处问题：
  - 字段 days：期望整数，但收到的值无法解析成整数（实际收到 '三天'）
  - 字段 style：值不在允许的选项内（实际收到 '超级紧凑'），允许的值：'relaxed', 'balanced' / 'intensive'
  - 字段 itinerary[0].day：数值低于下限（实际收到 0），下限是 1
请修正后重新输出完整的 JSON
```

**★ 这个"三块信息"框架是理解整个校验层的钥匙。**

---

## Q20. `missing` 类型为什么不打印 `input`？★

**答：因为 `missing` 类型的 `input` 是**父级对象**，不是那个字段的值。**

**看 Pydantic 给的结构：**

```python
WeatherInfo.model_validate({"city": "北京", "condition": "晴"})
# → {
#     "type": "missing",
#     "loc": ["temperature_c"],                           # 说这个字段缺了
#     "input": {"city": "北京", "condition": "晴"},         # 但 input 是整个对象!
#   }
```

**为什么 Pydantic 这样设计：**

**因为 `missing` 的意思是"**这个字段不存在**"，所以没有"这个字段的值"可给。只能给父对象。**

**不排除的话：**

```
字段 temperature_c：缺少这个字段（必填）（实际收到 {'city': '北京', 'condition': '晴'})
                                                  ↑ 模型困惑:"我明明给了 city 和 condition 啊?"
```

**排除后：**

```
字段 temperature_c：缺少这个字段（必填）
```

**判断代码：**

```python
value = err.get("input")
if value is not None and err["type"] != "missing":
#                           ↑ 排除 missing
    line += f"（实际收到 {_format_value(value)}）"
```

**这个坑是开发时调试出来的** —— 一开始没排除，输出里带着整个对象，读起来很误导。

---

# 附录 A：Week 2 完整数据流

**这是最重要的一张图。**

```
用户输入 "北京天气怎么样?"
   │
   ↓ Message.user(...)                      ← core/message.py
messages = [Message(role="user", ...)]
   │
   ↓ ReActAgent.run()                       ← agents/react_agent.py
   │
   ├─→ self.llm.complete(messages, tools=...)    ← core/llm.py
   │        │
   │        ├─ [m.to_openai_dict() for m in messages]    ← core/message.py
   │        ├─ registry.to_openai_schemas()              ← tools/registry.py
   │        │         └─ 每个 Tool.to_openai_schema()     ← tools/base.py
   │        ├─ await AsyncOpenAI.chat.completions.create(...)
   │        └─ ToolCall.from_openai_dict(...)   ← 把 SDK 对象转成自己的
   │        ↓
   │   LLMResponse(content="", tool_calls=[ToolCall(...)])
   │
   ├─ 没有 tool_calls? → return content        ★ 出口 1
   │
   ├─ 有 tool_calls:
   │     registry.execute(name, args)          ← tools/registry.py
   │        └─ Tool.execute(**args)            ← tools/base.py
   │             └─ 真的调用你的 Python 函数
   │        ↓ ToolResult(content="晴,25℃")
   │
   ├─ messages.append(Message.assistant("", tool_calls))     ← 1 条
   ├─ messages.append(Message.tool_result(tc.id, content))   ← N 条
   │
   └─ 回到循环顶部，再调一次模型
```

**依赖方向（严格单向）：**

```
core  ←  tools  ←  agents
   ↑
models（独立）
```

**`react_agent` 里没有一处提到 `choices` / `OpenAI` / `from_openai_dict`。**

---

# 附录 B：需要重点补的 4 个点

**这四处是本轮自测暴露的薄弱环节，都带 ★：**

## ① Q9：两种错误处理的设计

```
面向开发者(get)     → raise   —— 你要立刻改代码
面向模型(execute)   → return  —— 让模型自己改
```

**判断方法：问"谁在调用这个接口"。**

## ② Q13：失败可恢复的代码机制

```
registry.execute 和 Tool.execute
两层都是 return ToolResult(is_error=True)
不是 raise
```

**所以循环不断，错误信息照常回喂。**

## ③ Q18：三层防线

```
契约(Pydantic) → 校验重试(validate_or_retry) → 兜底(调用方 except)
```

## ④ Q20：`missing` 的 input 是父对象

```
missing 的 loc 说"这个字段缺了"
但 input 给的是整个父对象
所以不能照常打印
```

---

# 附录 C：开发过程中踩过的关键坑

**从上到下按时间顺序，都是真实遇到的：**

| # | 坑 | 教训 |
|---|---|---|
| 1 | 模型返回 content 为空，差点没回填 assistant | 空 content 也要 append assistant |
| 2 | `arguments` 没转字符串 → `json.loads` 报 TypeError | API 边界永远是字符串 |
| 3 | `_FENCE_RE.sub("", text)` 结果为空 | `sub` 是替换，提取要用 `match+group` |
| 4 | `_TYPE_HINTS` 用了方括号 | 字典用 `{}` 不是 `[]` |
| 5 | `err.get("value")` 应为 `err.get("input")` | 不报错但 `if` 永远不成立，最难查 |
| 6 | `missing` 打印了父对象 | 要按错误类型区分处理 |
| 7 | 断言写"实际收到"，实现写"收到的值是" | **先 `print(repr(实际输出))` 再改代码** |
| 8 | `llm in None` 应为 `llm is None` | `in` 是成员判断，`is` 是身份判断 |
| 9 | `original_task is not None` 想判断空 | `if x:` 才会把 `""` 当假值 |
| 10 | 重构后忘记改测试的 `client=` | 改接口要同步改调用方 |

**★ 最重要的一条：**

> **写完立刻跑。**"以为对"和"真的对"差别很大 —— 第 5 条那种 bug，`if` 永远不成立但完全不报错。

---

# 附录 D：面试可讲点汇总

## ① ReAct 循环怎么实现的

> "循环体很短：调模型 → 看有没有 tool_calls → 有就执行并回喂 → 没有再问一次 → 直到模型给出最终答案，或者用满 max_steps。
>
> 真正的工程量不在骨架，在**容错**：模型返回空 content、参数是字符串要转 dict、工具失败要能回喂、模型可能死循环。"

## ② 最经典的坑

> "模型要求调工具时 `content` 是空字符串。很多人看到空就 `continue`，结果忘了把 assistant 消息加回去 —— 下一次请求直接 400。这条 assistant 消息必须带 `tool_calls`，而且要在 tool 消息前面。"

## ③ 一次多个工具调用

> "模型一次可能返回多个 tool_calls。这时候要回填**一条** assistant 消息（含全部 tool_calls），再跟 **N 条** tool 消息。
>
> 我实测过把 assistant 写在循环里（生成 N 条）的情况 —— DeepSeek 居然接受了，不会 400。但那是**篡改模型行为**，而且换到校验更严的 provider 可能会失败。"

## ④ 两种错误处理的设计

> "我的注册表里有两套错误处理：`get()` 找不到工具时抛 `KeyError`，因为那是我写代码时用的，错了要立刻知道；`execute()` 找不到工具时返回 `ToolResult(is_error=True)`，因为那是模型触发的，模型幻觉工具名不是致命错误，把可用工具列表回喂给它，它就能重选。
>
> 这是'面向开发者的接口'和'面向模型的接口'的区别。"

## ⑤ 为什么抽 LLMClient

> "我最初 `ReActAgent` 直接用 OpenAI SDK，后来抽了一层 `LLMClient`。好处是：换 provider 只改 config，`react_agent` 里没有任何 SDK 细节，测试也变简单了 —— 之前要伪造四层嵌套的 SDK 对象，现在直接构造 `LLMResponse` 就行。"

## ⑥ 怎么保证 LLM 输出可靠

> "三层防线：用 Pydantic 定义契约；校验失败时把**具体字段错误**回喂重试；重试耗尽由调用方降级。
>
> 核心认知是：'格式不对'模型不知道该改什么，'字段 days 期望整数，实际收到三天'它基本一次就能改对。"

---

# 附录 E：Week 2 遗留 TODO

**代码：**

- [ ] **会话历史** —— `messages` 存到 `self` 上（Week 3）
- [ ] **trace** —— 把 print 换成结构化 `AgentTrace`
- [ ] **usage 统计** —— 收集 `resp.usage`
- [ ] **返回 `AgentResult`** —— 不只返回字符串
- [ ] **max_steps 兜底** —— 再调一次模型强行总结（Q14）
- [ ] `Basecontrol` → `BaseContract`（命名规范）
- [ ] `_FENCE_RE` 提到模块级
- [ ] `replace(" or ", " / ")` 带空格
- [ ] 各 `__init__.py` 补导出

**测试：**

- [ ] 84 个测试，但 `build_repair_prompt` 没有独立测试

**文档：**

- [ ] README（Week 4）

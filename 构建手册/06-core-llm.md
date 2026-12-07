# 构建手册 06：core/config.py + core/llm.py

> **目标**：不看任何现成代码，重建 LLM 客户端封装。
> **前置**：手册 01-05 完成（本组件要用 `Message` 和 `ToolCall`）
> **产出**：`miniagent/core/config.py` + `miniagent/core/llm.py` + 改造 `react_agent.py`
>
> **这是最后一份，做完整个 Week 2 就重建完了。**

---

# 一、这两个组件的职责

**合起来一件事：把"调模型"封装成一个干净的方法，隔离 SDK 细节。**

**`config.py`：管配置**

```python
cfg = LLMConfig.load()      # 从 .env 读
cfg.api_key / cfg.base_url / cfg.model
```

**`llm.py`：管调用**

```python
llm = LLMClient(cfg)
response = await llm.complete(messages, tools=schemas)
response.content      # 字符串
response.tool_calls   # list[ToolCall] ← 已经是你的对象了
```

**★ 它解决什么问题（这是关键的架构收益）：**

**改造前 —— `react_agent` 直接调 SDK：**

```python
resp = self.client.chat.completions.create(...)
msg = resp.choices[0].message                       # ← SDK 细节
if not msg.tool_calls:
    return msg.content
tool_calls = [ToolCall.from_openai_dict({...})      # ← 手动转换
              for raw in msg.tool_calls]
```

**改造后：**

```python
response = await self.llm.complete(messages, tools=schemas)
if not response.tool_calls:
    return response.content
tool_calls = response.tool_calls                    # ← 已经转好了
```

**三个收益：**

| # | 收益 |
|---|---|
| 1 | **换 provider 只改 config** —— `.env` 里换 base_url 就行 |
| 2 | **`react_agent` 不碰 SDK** —— 没有 `choices` / `OpenAI` / `from_openai_dict` |
| 3 | **测试变简单** —— 假客户端只要实现 `complete()`，不用伪造四层嵌套 SDK 对象 |

---

# 二、文件位置与依赖

```
miniagent/
└── core/
    ├── __init__.py      空文件
    ├── message.py       ✅ 已完成
    ├── config.py        ← 本手册第一部分
    └── llm.py           ← 本手册第二部分
```

**依赖：**

```python
# config.py
- import os
- from dataclasses import dataclass
- from dotenv import load_dotenv            (python-dotenv)

# llm.py
- from dataclasses import dataclass, field
- from openai import AsyncOpenAI            ★ 异步客户端
- from miniagent.core.config import LLMConfig
- from miniagent.core.message import Message, ToolCall
```

**被谁依赖：** `agents/react_agent.py`（改造后用它）

---

# 第一部分：`core/config.py`

## 步骤 1：文件头 + 导入

```
- import os
- from dataclasses import dataclass
- from dotenv import load_dotenv
```

---

## 步骤 2：`LLMConfig` 类

**目标：**

```python
cfg = LLMConfig.load()
cfg.api_key      # "sk-xxx"
cfg.base_url     # "https://api.deepseek.com"
cfg.model        # "deepseek-chat"
cfg.timeout      # 60.0
cfg.max_retries  # 3
```

**字段：**

| 字段 | 类型 | 默认值 |
|---|---|---|
| `api_key` | `str` | 无（必填） |
| `base_url` | `str` | 无（必填） |
| `model` | `str` | 无（必填） |
| `timeout` | `float` | `60.0` |
| `max_retries` | `int` | `3` |

**实现步骤：**

```
① 用 @dataclass 装饰
② 定义五个字段(注意有默认值的排后面)
③ 加一个 @classmethod load()
```

---

## 步骤 3：`LLMConfig.load()`

**目标：从 `.env` 读取配置。**

**你的 `.env` 长这样：**

```
DEEPSEEK_API_KEY=sk-785...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

**实现步骤：**

```
① 调 load_dotenv() 把 .env 里的键值对塞进 os.environ
② 用 cls(...) 构造并返回:
     api_key  ← os.environ["DEEPSEEK_API_KEY"]           ★ 必填
     base_url ← os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
     model    ← os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
```

**关键提示：**

### ① `load_dotenv()` 必须在读 `os.environ` **之前**

**它的作用是把 `.env` 文件里的内容加载到环境变量。**

### ② ★ `os.environ["X"]` vs `os.environ.get("X", 默认值)`

```python
os.environ["DEEPSEEK_API_KEY"]                    # 没有 → KeyError(崩)
os.environ.get("DEEPSEEK_MODEL", "deepseek-chat") # 没有 → 用默认值
```

| 用哪个 | 什么时候 |
|---|---|
| `[...]` | **必须配的**（api_key）—— 缺了就该崩 |
| `.get(k, 默认值)` | **有合理默认值的**（base_url / model） |

### ③ ★★ 绝对不要把 API Key 明文写进代码

**错误示例（真实踩过）：**

```python
api_key=os.environ["sk-785ab2b4e6f84b25934e8044d7e52717"],
#                    ↑ 这是 Key 本身,不是环境变量的名字!
```

**两个问题：**

1. **`os.environ[Key]` 会 `KeyError`** —— 环境变量名是 `DEEPSEEK_API_KEY`
2. **★★ Key 写进代码 = 泄露风险** —— 推到 GitHub 别人就能刷你的额度

**正确写法：**

```python
api_key=os.environ["DEEPSEEK_API_KEY"],
#                    ↑ 环境变量的【名字】
```

---

## 【config 验收】

**保存为 `check_06a_config.py`：**

```python
"""构建手册 06 第一部分验收 —— config.py"""

import os

from miniagent.core.config import LLMConfig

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


print("=" * 60); print("LLMConfig"); print("=" * 60)

def t1():
    cfg = LLMConfig.load()
    assert cfg.api_key, "api_key 不该为空"
    assert cfg.base_url, "base_url 不该为空"
    assert cfg.model, "model 不该为空"
check("load() 能读到三个必填字段", t1)

def t2():
    cfg = LLMConfig.load()
    assert cfg.api_key.startswith("sk-"), \
        f"★ api_key 看起来不对: {cfg.api_key[:10]}..."
check("★ api_key 是从环境变量读的", t2)

def t3():
    cfg = LLMConfig.load()
    assert "http" in cfg.base_url, cfg.base_url
check("base_url 是 URL", t3)

def t4():
    cfg = LLMConfig.load()
    assert cfg.timeout == 60.0, cfg.timeout
    assert cfg.max_retries == 3, cfg.max_retries
check("默认值生效", t4)

def t5():
    """★ 代码里不该有明文 Key。"""
    import inspect
    src = inspect.getsource(LLMConfig)
    import re
    found = re.findall(r"sk-[a-zA-Z0-9]{20,}", src)
    assert not found, f"★★ 代码里有明文 Key! {found}"
check("★★ 没有明文 API Key", t5)

def t6():
    """★ 用的是环境变量的名字,不是 Key 本身。"""
    import inspect
    src = inspect.getsource(LLMConfig)
    assert "DEEPSEEK_API_KEY" in src, \
        "应该读环境变量 DEEPSEEK_API_KEY"
check("★ 读的是环境变量名", t6)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ config.py 全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望：6/6**

**⚠️ 如果测试 5 失败（发现明文 Key），立刻改掉并考虑更换 Key。**

---

# 第二部分：`core/llm.py`

## 步骤 4：文件头 + 导入

```
- from dataclasses import dataclass, field
- from openai import AsyncOpenAI              ★ 注意是 Async 版本
- from miniagent.core.config import LLMConfig
- from miniagent.core.message import Message, ToolCall
```

---

## 步骤 5：`LLMResponse` 数据类

**目标：归一化的响应。**

```python
@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def wants_tool_call(self) -> bool:
        return bool(self.tool_calls)
```

**关键提示：**

- **`tool_calls` 用 `field(default_factory=list)`**

  **因为这是 `@dataclass`（不是 Pydantic），可变默认值必须用 factory。**

  ⚠️ 对比：手册 05 的 Pydantic 模型可以直接写 `= []`。

- **`wants_tool_call` 是便捷属性**（可选，但读代码更清楚）

---

## 步骤 6：`LLMClient.__init__`

```python
class LLMClient:
    def __init__(self, config: LLMConfig):
        self.config = config
        self._client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout,
            max_retries=config.max_retries,
        )
```

**关键提示：**

### ★ 为什么用 `AsyncOpenAI` 而不是 `OpenAI`

```python
# 同步客户端
resp = self._client.chat.completions.create(...)        # 阻塞!整个事件循环停住

# 异步客户端
resp = await self._client.chat.completions.create(...)  # 让出控制权
```

**为什么必须异步：**

**你的项目全是 async 的（`Tool.execute` / `ReActAgent.run` 都是）。而且 Week 3 要用 `asyncio.gather` 并发多 Agent：**

```python
results = await asyncio.gather(
    weather_agent.run(...),
    hotel_agent.run(...),
)
# 如果里面用同步客户端 → "并发"实际变成串行,耗时 3 倍
```

**`AsyncOpenAI` 和 `OpenAI` 的 API 完全一样，只差 `await`。**

---

## 步骤 7：`LLMClient.complete()`

**★ 这是本组件的核心。**

**目标：**

```python
response = await llm.complete(messages, tools=schemas)
# → LLMResponse(content="", tool_calls=[ToolCall(...)])
```

**实现步骤：**

```
① 调 API:
     resp = await self._client.chat.completions.create(
         model=self.config.model,
         messages=[把每个 Message 转成字典],
         tools=tools or None,                   ★ 空列表传 None
         temperature=temperature,
     )

② 取出消息对象:
     msg = resp.choices[0].message

③ ★ 转换工具调用:
     tool_calls = [
         ToolCall.from_openai_dict({
             "id": raw.id,
             "function": {
                 "name": raw.function.name,
                 "arguments": raw.function.arguments,
             },
         })
         for raw in (msg.tool_calls or [])
     ]

④ 返回: LLMResponse(content=msg.content or "", tool_calls=tool_calls)
```

**签名：**

```python
async def complete(
    self,
    messages: list[Message],
    *,
    tools: list[dict] | None = None,
    temperature: float = 0.0,
) -> LLMResponse:
```

**关键提示：**

### ① ★ `await` 不能少

**`AsyncOpenAI` 的方法是异步的，忘了 `await` 会拿到协程对象。**

### ② ★ 第 ③ 步是"封装"的核心价值

**SDK 返回的 `raw` 是嵌套对象：**

```python
raw.id                              # "call_abc"
raw.function.name                   # "get_weather"
raw.function.arguments              # '{"city": "北京"}'    ← 字符串!
```

**要把它变成你的 `ToolCall`：**

```python
ToolCall.from_openai_dict({...})
# 内部会 json.loads,把 arguments 转成 dict
```

**这一步做在这里，`react_agent` 拿到的就是现成的 `list[ToolCall]`。**

### ③ `msg.tool_calls or []`

**没工具调用时 `msg.tool_calls` 是 `None`，`or []` 保证是空列表。**

```python
None or []     → []
[tc] or []     → [tc]
```

### ④ `msg.content or ""`

**防 `content` 是 `None`**（模型要求调工具时通常是空字符串或 None）。

### ⑤ `tools or None`

**没工具时传 `None` 而不是 `[]`** —— 某些兼容接口不认空列表。

### ⑥ `temperature` 参数

**不写进 config，而是每次调用传** —— 因为不同场景要不同的温度（生成用高一点，重试/校验用 0）。

---

## 【llm 验收】

**保存为 `check_06b_llm.py`：**

**⚠️ 这个脚本会**真实调用 DeepSeek**，需要网络和 API Key。**

```python
"""构建手册 06 第二部分验收 —— llm.py（真实调用）"""

import asyncio

from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.core.message import Message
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


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    return "晴，25℃"


async def main():
    cfg = LLMConfig.load()
    print(f"模型: {cfg.model} @ {cfg.base_url}")
    print(f"Key : {cfg.api_key[:6]}***\n")

    llm = LLMClient(cfg)

    print("=" * 60); print("LLMClient"); print("=" * 60)

    # ① 不带工具
    r = await llm.complete([Message.user("你好")])
    check("不带工具能返回文本", lambda: (
        None if r.content else (_ for _ in ()).throw(AssertionError("content 为空"))
    ))
    check("不带工具时 tool_calls 是空列表", lambda: (
        None if r.tool_calls == []
        else (_ for _ in ()).throw(AssertionError(f"应该是 [],实际 {r.tool_calls}"))
    ))

    # ② 带工具
    reg = ToolRegistry()
    reg.register(get_weather)

    r = await llm.complete(
        [Message.user("北京天气怎么样?")],
        tools=reg.to_openai_schemas(),
    )

    def c3():
        assert len(r.tool_calls) == 1, f"应该返回 1 个工具调用,实际 {len(r.tool_calls)}"
    check("★ 带工具时返回 tool_calls", c3)

    def c4():
        assert r.tool_calls[0].name == "get_weather", r.tool_calls[0].name
    check("★ 工具名正确", c4)

    def c5():
        args = r.tool_calls[0].arguments
        assert isinstance(args, dict), \
            f"★★ arguments 应该是 dict(已转换),实际 {type(args)}"
    check("★★ arguments 已被转成 dict", c5)

    def c6():
        assert r.tool_calls[0].id, "★ 应该有 id"
    check("★ 有 id", c6)

    print()
    print("=" * 60)
    if failed:
        print(f"通过 {passed}/{passed + len(failed)}")
        for name, err in failed:
            print(f"  ❌ {name}: {err}")
    else:
        print(f"✅ llm.py 全部通过 ({passed}/{passed})")
    print("=" * 60)


asyncio.run(main())
```

**期望：6/6**

**★ 测试 5（`arguments` 是 dict）是关键** —— 它验证"SDK 对象转成你的对象"这一步真的做了。

---

# 第三部分：改造 `react_agent.py`

**做完前两部分，`react_agent` 可以直接用新接口。**

## 步骤 8：改三处

### ① 导入

```python
# 之前(如果用过裸 SDK)
from openai import OpenAI

# 现在
from miniagent.core.llm import LLMClient
```

**删掉不需要的导入**（`LLMConfig` 也可以删，`react_agent` 不需要它）。

### ② `__init__` 参数

```python
# 之前
def __init__(self, client, registry, model, max_steps=10):
    self.client = client
    self.model = model
    ...

# 现在
def __init__(self, llm: LLMClient, registry: ToolRegistry,
             max_steps: int = 10, temperature: float = 0.0):
    self.llm = llm
    self.registry = registry
    self.max_steps = max_steps
    self.temperature = temperature
```

**★ `model` 参数删掉** —— 模型名归 `LLMConfig` 管。

### ③ `run` 里的调用

```python
# 之前
resp = self.client.chat.completions.create(
    model=self.model,
    messages=[m.to_openai_dict() for m in messages],
    tools=self.registry.to_openai_schemas(),
)
msg = resp.choices[0].message
if not msg.tool_calls:
    return msg.content
tool_calls = [ToolCall.from_openai_dict({...}) for raw in msg.tool_calls]

# 现在
response = await self.llm.complete(
    messages,
    tools=self.registry.to_openai_schemas(),
    temperature=self.temperature,
)
if not response.tool_calls:
    return response.content
tool_calls = response.tool_calls
```

**注意后面 `messages.append(Message.assistant(...))` 里的变量名也要改（`msg.content` → `response.content`）。**

---

## 【端到端验收】

**把下面保存为 `check_06c_e2e.py`，这是最终的端到端测试：**

```python
"""构建手册 06 最终验收 —— 端到端（真实调用 DeepSeek）"""

import asyncio

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    fake = {"北京": "晴，25℃", "上海": "多云，18℃"}
    return f"{city}：{fake.get(city, '数据缺失')}"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


async def main():
    cfg = LLMConfig.load()
    llm = LLMClient(cfg)

    registry = ToolRegistry()
    registry.register(get_weather)
    registry.register(add)

    agent = ReActAgent(llm=llm, registry=registry, max_steps=6)

    print(f"模型: {cfg.model}")
    print(f"工具: {registry.names()}\n")

    print("=" * 60); print("① 单工具"); print("=" * 60)
    print(await agent.run("北京天气怎么样？"))

    print(); print("=" * 60); print("② 计算"); print("=" * 60)
    print(await agent.run("123 加 456 等于多少？"))

    print(); print("=" * 60); print("③ 一次两个工具"); print("=" * 60)
    print(await agent.run("北京天气怎么样？另外 100 加 200 等于多少？"))

    print(); print("=" * 60)
    print("✅ 端到端验收完成 —— Week 2 全部重建完毕")
    print("=" * 60)


asyncio.run(main())
```

**期望：三个场景都正常，第三个能看到一次调用两个工具。**

---

# 三、常见错误

## config.py

| # | 错误 | 症状 |
|---|---|---|
| 1 | `load_dotenv()` 写在读 `os.environ` 之后 | `KeyError` |
| 2 | `os.environ["DEEPSEEK_MODEL"]` 用了 `[]` | 没配该变量时崩 |
| 3 | **★★ 明文写 API Key** | `KeyError`（而且泄露） |
| 4 | Key 写成 `os.environ["sk-xxx"]` | `KeyError: 'sk-xxx'` |

## llm.py

| # | 错误 | 症状 |
|---|---|---|
| 5 | 忘了 `from dataclasses import dataclass, field` | `NameError` |
| 6 | `tool_calls: list = []` | 多个实例共享列表（隐性 bug） |
| 7 | 用 `OpenAI` 不是 `AsyncOpenAI` | `await` 报错 |
| 8 | 忘了 `await` | `resp` 是协程对象，`.choices` 报错 |
| 9 | 忘了导入 `ToolCall` | `NameError` |
| 10 | 没做 `ToolCall.from_openai_dict` 转换 | 测试 5 失败：`arguments` 还是字符串 |
| 11 | `msg.tool_calls or []` 忘了 `or []` | 没工具时 `TypeError` |

## react_agent 改造

| # | 错误 | 症状 |
|---|---|---|
| 12 | 只改了 `__init__` 没改 `run` | `self.client` 不存在 / `self.llm` 不存在 |
| 13 | `msg.content` 没改成 `response.content` | `NameError: msg` |
| 14 | 保留了 `model=` 参数但没删 | 不影响跑，但冗余 |
| 15 | 测试文件没跟着改 | `TypeError: unexpected keyword argument 'client'` |

---

# 四、写代码时的思维陷阱

## 陷阱 1：配置 vs 硬编码

**判断标准：这个值会不会因为环境/用户不同而变？**

| 值 | 放哪 |
|---|---|
| api_key / base_url / model | **config**（会变） |
| temperature | **调用参数**（不同场景不同） |
| max_steps | **Agent 构造参数** |

## 陷阱 2：`AsyncOpenAI` 的 API 和 `OpenAI` 一样

**只差 `await`：**

```python
from openai import OpenAI, AsyncOpenAI

# 同步
client = OpenAI(...)
resp = client.chat.completions.create(...)

# 异步
client = AsyncOpenAI(...)
resp = await client.chat.completions.create(...)
```

**所以改造时只要换类名 + 加 `await`。**

## 陷阱 3：转换应该放在哪一层

**问自己：这个转换是"SDK 细节"还是"业务逻辑"？**

```
SDK 对象 → 你的对象
   ↑
   这是 SDK 细节 → 放在 LLMClient 里
```

**如果放在 `react_agent` 里，那 `react_agent` 就又依赖 SDK 了 —— 封装白做。**

## 陷阱 4：改造后要同步改测试

**改接口必然影响调用方。** 清单：

```
- react_agent.py          创建 agent 的地方
- d3_check.py             创建 client 的地方
- tests/test_react_agent.py   FakeClient 和所有 agent 构造
```

**这就是"重构的代价"** —— 但一次改完，长期收益大。

---

# 五、完成标志

**最终验收：**

- [ ] config 验收 6/6
- [ ] llm 验收 6/6（真实调用成功）
- [ ] 端到端验收：三个场景都正常
- [ ] `react_agent.py` 里搜不到 `choices` / `OpenAI` / `from_openai_dict`
- [ ] 全部单元测试通过（84 个）

**并且能回答：**

- [ ] 为什么 `api_key` 用 `os.environ[...]` 而 `model` 用 `.get(...)`？
- [ ] 为什么用 `AsyncOpenAI`？
- [ ] `ToolCall` 的转换为什么放在 `LLMClient` 里？
- [ ] 抽 `LLMClient` 这一层带来哪三个收益？

---

# 六、Week 2 重建完成

**六个组件全部重建完毕后，你的项目应该能：**

```
✅ 跑通 ReAct 循环（含工具调用）
✅ 84 个单元测试全过
✅ 端到端真实调用 DeepSeek
```

**项目结构：**

```
MiniAgent/
├── miniagent/
│   ├── core/
│   │   ├── config.py       LLMConfig
│   │   ├── llm.py          LLMClient / LLMResponse
│   │   └── message.py      Message / ToolCall
│   ├── tools/
│   │   ├── base.py         Tool / @tool / ToolResult
│   │   └── registry.py     ToolRegistry
│   ├── agents/
│   │   └── react_agent.py  ReActAgent
│   └── models/
│       └── schemas.py      数据契约 + 校验重试
└── tests/                  84 个测试
```

**下一步：Week 3（MCP 集成 + 多 Agent 调度）**

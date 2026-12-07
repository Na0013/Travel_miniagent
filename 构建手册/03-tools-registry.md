# 构建手册 03：tools/registry.py

> **目标**：不看任何现成代码，从空白文件重建这个组件。
> **前置**：构建手册 01（message.py）+ 02（tools/base.py）已完成并通过验收
> **产出**：`miniagent/tools/registry.py` + 验收通过
>
> 用法：按"实现步骤"自己写，写完跑验收脚本。

---

# 一、这个组件的职责

**一句话：管理一堆工具，让上层能"按名字找到并执行"。**

**它解决的核心问题：**

```
模型返回的是:  ToolCall(name="get_weather", arguments={...})
                        ↑ 这是一个【字符串名字】

你的程序要:    根据这个名字找到对应的 Tool 对象,然后执行
                        ↑ Python 没法用字符串直接找变量
```

**所以要有一张"名字 → 对象"的表：**

```python
registry._tools = {"get_weather": <Tool对象>, "add": <Tool对象>}
```

**注册表就是这个字典 + 一组操作它的方法。**

---

# 二、文件位置与依赖

```
miniagent/
└── tools/
    ├── __init__.py      空文件
    ├── base.py          ✅ 已完成
    └── registry.py      ← 本手册
```

**依赖：**

```
from miniagent.tools.base import Tool, ToolResult
```

**被谁依赖：**

```
registry.py
   ↑
   ├── agents/react_agent.py     (用 to_openai_schemas 和 execute)
   └── core/llm.py               (不直接用)
```

---

# 三、要定义什么

```
registry.py
└── class ToolRegistry
    ├── __init__()                      造空字典
    ├── register(tool, *, replace)      往字典加
    ├── unregister(name)                从字典删
    ├── get(name)                       按名字取(找不到抛异常)
    ├── has(name)                       判断存在
    ├── names()                         所有名字(排序)
    ├── tools()                         所有对象(有序)
    ├── to_openai_schemas()             批量导出
    ├── execute(name, arguments)        按名字执行(失败返回错误)
    ├── __len__                         len(registry)
    ├── __contains__                    "x" in registry
    └── __repr__                        print(registry)
```

**8 个核心方法 + 3 个魔术方法，全在操作同一个字典。**

---

# 四、实现步骤

## 步骤 1：文件头 + 导入

```
- from __future__ import annotations     (可选,让类型标注延迟解析)
- from miniagent.tools.base import Tool, ToolResult
```

**写一个模块 docstring，说明这个注册表为什么存在。**

---

## 步骤 2：`__init__`

```python
def __init__(self) -> None:
    self._tools: dict[str, Tool] = {}
```

**就一行。**

**关键提示：**

- **`dict[str, Tool]` 是类型标注**（键是字符串，值是 Tool 对象）—— 不强制，但给人看
- **`self` 保证每个注册表有自己的一份字典**

  ```python
  reg1 = ToolRegistry()      # reg1._tools = {}
  reg2 = ToolRegistry()      # reg2._tools = {}      ← 独立的
  ```

- **`_tools` 的单下划线**是约定："内部用的，别从外面直接改"

---

## 步骤 3：`register(tool, *, replace=False)`

**目标：往字典里加一项，重名默认报错。**

```python
registry.register(get_weather)
# → registry._tools = {"get_weather": <Tool对象>}
```

**实现步骤：**

```
① 检查: 如果 tool.name 已经在字典里 【并且】 没有允许覆盖
     → raise ValueError(带说明的错误信息)
② 存进字典: self._tools[tool.name] = tool
```

**关键提示：**

### ① 两个条件的写法

```python
if tool.name in self._tools and not replace:
#  ↑ 名字已存在            ↑ 没有允许覆盖
    raise ValueError(...)
```

**真值表：**

| 名字已存在 | `replace` | 结果 |
|---|---|---|
| 是 | False（默认） | **报错** |
| 是 | True | 不报错，覆盖 |
| 否 | 任意 | 不报错，新增 |

### ② 为什么报错不静默覆盖

**静默覆盖会造成"改了代码没生效"的诡异 bug：**

```python
reg.register(get_weather_v1)      # 注册 v1
reg.register(get_weather_v2)      # 悄悄覆盖成 v2 —— 你不知道

# 某天你改了 v1 的逻辑,发现没生效 → 查半天才想到被覆盖了
```

**原则：Fail fast —— 宁可启动时炸，也不要留一个几天后才发现的 bug。**

### ③ 为什么还留 `replace` 参数

**因为"覆盖"有时候是合理需求：**

```python
# 测试时替换成 mock
reg.register(get_weather)
reg.register(mock_weather, replace=True)      # 显式说明"我就是要覆盖"
```

**区别不在结果，在"你有没有明确表达意图"。**

### ④ 那个 `*` 是什么

```python
def register(self, tool: Tool, *, replace: bool = False) -> None:
#                            ↑
#                      星号后面的必须关键字传参
```

```python
reg.register(tool, True)              # ❌ TypeError
reg.register(tool, replace=True)      # ✅
```

**因为 `True` 单独看不知道什么意思。**

### ⑤ 报错信息要自解释

```python
raise ValueError(
    f"工具 {tool.name!r} 已注册。当前已注册：{self.names()}"
)
```

**`!r` 让字符串带引号，一眼看出是字符串。而且列出已有的工具名，方便定位。**

---

## 步骤 4：`unregister(name)`

```python
def unregister(self, name: str) -> None:
    self._tools.pop(name, None)
```

**关键提示：**

- **必须用 `pop(name, None)`，不能 `pop(name)`**

  ```python
  self._tools.pop(name)          # ❌ 不存在 → KeyError
  self._tools.pop(name, None)    # ✅ 不存在 → 返回 None,不报错
  ```

**这个方法叫"幂等"（idempotent）—— 删一次和删两次结果一样。**

---

## 步骤 5：`get(name)`

**目标：按名字取工具，找不到抛异常。**

```python
def get(self, name: str) -> Tool:
    if name not in self._tools:
        raise KeyError(...)
    return self._tools[name]
```

**三段：检查 → 报错 → 返回。**

**关键提示：**

- **这里**抛异常**，不是返回错误** —— 和后面的 `execute` 不同
- **错误信息里要列出可用工具：**

  ```python
  raise KeyError(f"工具 {name!r} 不存在。可用工具：{self.names()}")
  ```

  **为什么：** 最常触发这个错误的是"模型幻觉工具名"，列出清单能一眼看出问题。

---

## 步骤 6：`has(name)`

```python
def has(self, name: str) -> bool:
    return name in self._tools
```

**和 `get` 的区别：`has` 不报错，只返回真假。**

**用在"我想先检查一下再决定"的场景。**

---

## 步骤 7：`names()`

```python
def names(self) -> list[str]:
    return sorted(self._tools)
```

**关键提示：**

- **`sorted(字典)` 返回排序后的**键列表****

  ```python
  self._tools = {"get_weather": ..., "add": ...}
  sorted(self._tools)        # → ['add', 'get_weather']
  ```

- **为什么排序：输出稳定**

  ```python
  # 不排序的话
  reg.names()      # 第一次: ['get_weather', 'add']
  reg.names()      # 第二次: ['add', 'get_weather']     ← 顺序变了

  # 测试就会莫名失败
  assert reg.names() == ['add', 'get_weather']
  ```

---

## 步骤 8：`tools()`

```python
def tools(self) -> list[Tool]:
    return [self._tools[n] for n in self.names()]
```

**列表推导：对每个名字，取出对应的 Tool 对象。**

**关键提示：**

- **用 `self.names()` 而不是 `self._tools.values()`**

  ```python
  # 用 names() —— 有序
  [self._tools[n] for n in self.names()]
  # → [add的Tool, get_weather的Tool]      和 names() 顺序一致 ✅

  # 用 values() —— 顺序不保证
  list(self._tools.values())                # ❌ 可能不一致
  ```

  **好处：`names()` 和 `tools()` 顺序始终对得上。**

---

## 步骤 9：`to_openai_schemas()`

```python
def to_openai_schemas(self) -> list[dict]:
    return [t.to_openai_schema() for t in self.tools()]
```

**对每个 Tool 对象，调它的 `to_openai_schema()`，收集成列表。**

**关键提示：**

- **⚠️ 注意方法名单复数：**
  - `Tool.to_openai_schema()`（单数）→ 返回**一个 dict**
  - `ToolRegistry.to_openai_schemas()`（复数）→ 返回**一个 list**

- **这个列表直接塞给 API：**

  ```python
  client.chat.completions.create(
      messages=...,
      tools=registry.to_openai_schemas(),
  )
  ```

---

## 步骤 10：`execute(name, arguments)` ★

**这是最重要的方法，也是面试会问的设计点。**

**目标：**

```python
r = await registry.execute("get_weather", {"city": "北京"})
# → ToolResult(content="晴,25℃", is_error=False)

r = await registry.execute("不存在的工具", {})
# → ToolResult(content="工具 '不存在的工具' 不存在。可用工具：...", is_error=True)
```

**实现步骤：**

```
① 如果 name 不在字典里:
     → return ToolResult(content="工具不存在...(列出可用工具)", is_error=True)
② 否则:
     → return await self._tools[name].execute(**arguments)
```

**关键提示：**

### ① 为什么是 `async def`

**因为 `Tool.execute` 是 `async def`，调用它必须 `await`。而 `await` 只能写在 `async def` 里。**

### ② 分步①：工具不存在时**返回错误**，不是抛异常

**★ 这是本组件最重要的设计点。**

**对比 `get` 和 `execute`：**

| 方法 | 谁调用 | 出错怎么办 |
|---|---|---|
| `get(name)` | **你**（写代码时） | **raise** —— 你要立刻改代码 |
| `execute(name, args)` | **模型**（运行时） | **return 错误** —— 模型要自己纠正 |

**具体场景：**

```python
# get：你写代码时用
tool = registry.get("get_wether")        # 打错字了
# → KeyError 立刻炸,你马上发现 ✅

# execute：模型触发的
# 模型返回 ToolCall(name="get_wether", ...)   ← 幻觉
result = await registry.execute("get_wether", {})
# → 返回错误 → 回喂给模型 → 模型看到可用工具列表 → 重选 ✅
```

**★ 一句话：面向开发者的接口抛异常，面向模型的接口返回错误。**

### ③ 分步②：`**arguments` 是字典解包

```python
arguments = {"city": "北京"}

self._tools[name].execute(**arguments)
# 等价于
self._tools[name].execute(city="北京")
```

**不加 `**` 会怎样：**

```python
self._tools[name].execute(arguments)
# → TypeError: execute() got an unexpected keyword argument 'arguments'
```

### ④ 错误信息的写法

```python
return ToolResult(
    content=f"工具 {name!r} 不存在。可用工具：{', '.join(self.names())}",
    is_error=True,
)
```

**`', '.join(...)` 把列表拼成字符串：**

```python
self.names()              # ['add', 'get_weather']
', '.join(...)            # 'add, get_weather'
```

---

## 步骤 11：三个魔术方法

**它们不提供新功能，只是让对象用起来像内置类型。**

### `__len__`

```python
def __len__(self) -> int:
    return len(self._tools)
```

**让 `len(registry)` 生效。**

**没有它会报：`TypeError: object of type 'ToolRegistry' has no len()`**

### `__contains__`

```python
def __contains__(self, name: object) -> bool:
    return name in self._tools
```

**让 `"x" in registry` 生效。**

### `__repr__`

```python
def __repr__(self) -> str:
    return f"<ToolRegistry {len(self._tools)} tools: {self.names()}>"
```

**让 `print(registry)` 输出有用的信息。**

```python
# 没有它
print(registry)
# <__main__.ToolRegistry object at 0x7f8a...>        ← 什么信息都没有

# 有它
print(registry)
# <ToolRegistry 2 tools: ['add', 'get_weather']>     ← 一目了然
```

**调试时非常方便。**

---

# 五、验收脚本

**保存为 `check_03_registry.py`，放在项目根目录：**

```python
"""构建手册 03 的验收脚本 —— tools/registry.py"""

import asyncio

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
    return f"{city}：晴，25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


def make_reg():
    reg = ToolRegistry()
    reg.register(get_weather)
    reg.register(add)
    return reg


# ---------------------------------------------------------------------------
print("=" * 60); print("注册 / 删除"); print("=" * 60)

def t1():
    reg = make_reg()
    assert reg.names() == ["add", "get_weather"], reg.names()
check("register 后 names 有序", t1)

def t2():
    reg = make_reg()
    try:
        reg.register(get_weather)
        raise AssertionError("★ 重名应该报错")
    except ValueError as e:
        assert "get_weather" in str(e), f"错误信息里应有工具名: {e}"
check("★ 重名默认报错", t2)

def t3():
    reg = make_reg()
    other = tool(lambda city: "别的")
    other.name = "get_weather"
    reg.register(other, replace=True)          # 不该报错
    assert reg.get("get_weather") is other
check("replace=True 允许覆盖", t3)

def t4():
    reg = make_reg()
    reg.unregister("add")
    reg.unregister("add")                      # 第二次不该炸
    assert reg.names() == ["get_weather"], reg.names()
check("unregister 幂等", t4)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("查询"); print("=" * 60)

def t5():
    reg = make_reg()
    assert reg.get("add") is add
check("get 返回正确对象", t5)

def t6():
    reg = make_reg()
    try:
        reg.get("nope")
        raise AssertionError("★ get 找不到应该抛异常")
    except KeyError as e:
        assert "add" in str(e), f"★ 错误信息里要列出可用工具: {e}"
check("★ get 找不到抛异常且列出可用工具", t6)

def t7():
    reg = make_reg()
    assert reg.has("add") is True
    assert reg.has("nope") is False
check("has 判断存在", t7)

def t8():
    reg = make_reg()
    assert len(reg) == 2, len(reg)
check("__len__", t8)

def t9():
    reg = make_reg()
    assert "add" in reg
    assert "nope" not in reg
check("__contains__", t9)

def t10():
    reg = make_reg()
    r = repr(reg)
    assert "add" in r and "get_weather" in r, f"__repr__ 应显示工具: {r}"
check("__repr__ 显示工具列表", t10)

def t11():
    reg = make_reg()
    objs = reg.tools()
    assert len(objs) == 2, objs
    names_from_objs = [t.name for t in objs]
    assert names_from_objs == reg.names(), \
        f"★ tools() 顺序应该和 names() 一致: {names_from_objs} vs {reg.names()}"
check("★ tools() 顺序和 names() 一致", t11)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("导出 schema"); print("=" * 60)

def t12():
    reg = make_reg()
    schemas = reg.to_openai_schemas()
    assert isinstance(schemas, list), type(schemas)
    assert len(schemas) == 2, len(schemas)
    names = {s["function"]["name"] for s in schemas}
    assert names == {"add", "get_weather"}, names
check("to_openai_schemas 返回列表", t12)

def t13():
    reg = ToolRegistry()
    assert reg.to_openai_schemas() == []
check("空注册表返回空列表", t13)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("执行"); print("=" * 60)

def t14():
    reg = make_reg()
    r = asyncio.run(reg.execute("add", {"a": 1, "b": 2}))
    assert r.content == "3", r
    assert r.is_error is False, r
check("execute 成功", t14)

def t15():
    reg = make_reg()
    r = asyncio.run(reg.execute("nope", {}))
    assert r.is_error is True, f"★ 工具不存在应该返回错误,不抛异常: {r}"
    assert "nope" in r.content, r
    assert "add" in r.content, f"★ 错误信息里要有可用工具: {r.content}"
check("★ 工具不存在返回错误且列出可用工具", t15)

def t16():
    reg = make_reg()
    r = asyncio.run(reg.execute("add", {"a": 1}))       # 缺 b
    assert r.is_error is True, f"★ 参数错应该返回错误: {r}"
check("★ 参数错返回错误不抛异常", t16)

def t17():
    reg = make_reg()
    r = asyncio.run(reg.execute("get_weather", {"city": "北京"}))
    assert r.content == "北京：晴，25℃", r
check("★ 参数被正确解包(**arguments)", t17)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多个注册表互不影响"); print("=" * 60)

def t18():
    reg1 = ToolRegistry()
    reg2 = ToolRegistry()
    reg1.register(add)
    reg2.register(get_weather)
    assert reg1.names() == ["add"], reg1.names()
    assert reg2.names() == ["get_weather"], reg2.names()
check("★ 每个注册表有独立的字典", t18)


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

**期望结果：18/18。**

---

# 六、常见错误

| # | 错误 | 症状 |
|---|---|---|
| 1 | `register` 忘了检查重名 | 测试 2 失败（没报错） |
| 2 | `and not replace` 漏了一半 | 测试 3 失败（`replace=True` 也报错） |
| 3 | `pop(name)` 没给默认值 | 测试 4 第二次 `unregister` 报 `KeyError` |
| 4 | `get` 里没检查就 `self._tools[name]` | 测试 6 报 `KeyError` 但不是你抛的（信息里没可用工具） |
| 5 | `names()` 忘了 `sorted` | 测试 1 可能通过（顺序碰巧对），但不稳定 |
| 6 | `tools()` 用了 `.values()` | 测试 11 可能失败（顺序不一致） |
| 7 | `execute` 里对不存在的工具用 `self._tools[name]` | 测试 15 报 `KeyError`，不是返回错误 |
| 8 | `execute` 忘了 `**arguments` | 测试 17 报 `TypeError` |
| 9 | `execute` 忘了 `async def` | 调用时返回协程对象，`await` 报错 |
| 10 | 三个魔术方法名字写错 | `len()` / `in` / `print` 报 `TypeError` |
| 11 | `_tools` 写成全局变量 | 测试 18 失败（互相污染） |

---

# 七、写代码时的思维陷阱（本组件特有）

## 陷阱 1：`get` 和 `execute` 的错误处理**故意不一样**

**这是最容易"顺手写成一样"的地方。**

```python
# get：抛异常
if name not in self._tools:
    raise KeyError(...)

# execute：返回错误
if name not in self._tools:
    return ToolResult(..., is_error=True)
```

**判断依据：** 谁在调用？

```
你写代码时  →  错了要立刻知道  →  raise
模型运行时  →  错了要能自纠    →  return 错误让它看到
```

## 陷阱 2：`to_openai_schema` vs `to_openai_schemas`

**单数和复数差一个 `s`，但一个返回 dict 一个返回 list。**

```python
t.to_openai_schema()            # Tool → dict
registry.to_openai_schemas()    # ToolRegistry → list[dict]
```

**判断方法：看点号前面是什么类型的对象。**

## 陷阱 3：`**arguments` 容易忘

**在 `execute` 里：**

```python
return await self._tools[name].execute(**arguments)
#                                       ↑↑ 别忘了
```

**忘了的话，字典会被当成一个叫 `arguments` 的关键字参数传进去 → `TypeError`。**

## 陷阱 4：`self._tools` 不是全局的

**不要写成：**

```python
_tools = {}                    # ❌ 模块级全局

class ToolRegistry:
    def register(self, tool):
        _tools[tool.name] = tool
```

**这样两个注册表会共享同一个字典，互相污染。**

**必须 `self._tools`，在 `__init__` 里初始化。**

---

# 八、完成标志

- [ ] 18 个验收测试全过
- [ ] 对照"常见错误"表自查过一遍
- [ ] 能回答：为什么 `get` 抛异常而 `execute` 返回错误？
- [ ] 能回答：为什么重名要报错而不是静默覆盖？
- [ ] 能回答：`to_openai_schemas` 内部调用了谁？
- [ ] 能回答：为什么 `tools()` 用 `names()` 而不是 `values()`？

**全部打勾后，进入构建手册 04。**

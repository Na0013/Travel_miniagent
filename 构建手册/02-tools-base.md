# 构建手册 02：tools/base.py

> **目标**：不看任何现成代码，从空白文件重建这个组件。
> **前置**：构建手册 01（`core/message.py` 已完成并通过验收）
> **产出**：`miniagent/tools/base.py` + 验收通过
>
> 用法：按"实现步骤"自己写，写完跑验收脚本。卡住了看"关键提示"。

---

# 一、这个组件的职责

**一句话：把普通的 Python 函数，包装成"模型能理解、能调用"的工具。**

**它解决三个问题：**

| # | 问题 | 解决方案 |
|---|---|---|
| 1 | 模型不知道你有哪些函数 | 从函数**自动生成** JSON Schema |
| 2 | 模型说"我要调 get_weather"，谁来执行 | `execute()` 方法 |
| 3 | 工具报错会不会让 Agent 挂掉 | 捕获异常，返回 `ToolResult` |

**核心认知：工具描述就是 prompt。**

```python
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。        ← 这段会被送进 prompt
                                       
    Args:
        city: 城市名，如 北京          ← 这段也是
    """
```

**所以 docstring 不是"注释"，是"给模型看的说明"。写得好，模型调用准确率就高。**

---

# 二、文件位置与依赖

```
miniagent/
└── tools/
    ├── __init__.py      空文件
    └── base.py          ← 本手册
```

**依赖：**

```
- 标准库: inspect(读函数签名)、re(正则)
- 标准库: dataclasses(dataclass)
- 自己写的: miniagent.core.message(ToolCall)

⚠️ 注意:base.py 其实【不需要】ToolCall —— 它只负责生成 schema 和执行函数。
   但如果后面要给 Tool 加"转成 ToolCall"的能力,就需要。先不加。
```

**被谁依赖：**

```
base.py
   ↑
   ├── registry.py      (用 Tool 和 ToolResult)
   └── core/llm.py      (不直接用,但执行链路经过)
```

---

# 三、要定义什么

```
base.py
├── JSON_TYPES              类型映射表
├── ToolResult              装执行结果
├── Tool                    核心类
│   ├── __init__(func)      包装函数
│   ├── spec / _build_spec()  构建工具元信息(缓存)
│   ├── to_openai_schema()  生成说明书
│   └── execute(**kwargs)   执行
├── tool(func)              装饰器
│
└── 三个辅助函数(可以放前面)
    ├── parse_docstring(doc)              解析 docstring
    ├── annotation_to_schema(annotation, description)  类型 → JSON Schema
    └── build_parameters(func)            组装 parameters 部分
```

**依赖顺序（写代码的顺序）：**

```
JSON_TYPES
    ↓
parse_docstring
    ↓
annotation_to_schema
    ↓
build_parameters          ← 用上面三个
    ↓
ToolResult
    ↓
Tool                      ← 用 build_parameters
    ↓
tool(装饰器)
```

---

# 四、实现步骤

## 步骤 1：文件头 + 导入

**需要：**

```
- import inspect         读函数签名
- import re              正则(解析 docstring 里的参数说明)
- from dataclasses import dataclass, field
- from typing import Any
```

---

## 步骤 2：定义 `JSON_TYPES` 映射表

**目标：Python 类型 → JSON Schema 类型字符串。**

| Python | JSON Schema |
|---|---|
| `str` | `"string"` |
| `int` | `"integer"` |
| `float` | `"number"` |
| `bool` | `"boolean"` |

**实现：一个字典，键是 Python 类型对象，值是字符串。**

**关键提示：**

- **键用类型对象本身**（`str`，不是 `"str"`）
- 这是一个**模块级常量**，放在类外面

**为什么需要它：**

```python
str           # <class 'str'>       ← Python 的对象
"string"      # 'string'            ← JSON Schema 要的字符串
```

**两者不是一回事，必须翻译。**

---

## 步骤 3：`parse_docstring(doc)`

**输入：**

```python
"查询指定城市的当前天气。\n\nArgs:\n    city: 城市名，如 北京\n    unit: 温度单位"
```

**输出：**

```python
("查询指定城市的当前天气。",                    # 工具描述(字符串)
 {"city": "城市名，如 北京", "unit": "温度单位"})  # 参数说明(字典)
```

**实现步骤：**

```
① 把 doc 按行切开               → list[str]
② 准备两个容器: 描述列表(装字符串)、参数字典
③ 准备一个开关变量 in_args = False
④ 遍历每一行:
     - 先把行 strip 掉首尾空白
     - 如果这行是 "Args:"  → 翻开关为 True,然后 continue(跳过这行)
     - 如果开关还是 False  → 这行是描述的一部分,收集起来(空行跳过)
     - 如果开关是 True     → 这行是参数,解析它
⑤ 描述列表用空格拼成字符串返回
⑥ 返回 (描述字符串, 参数字典)
```

**解析参数行的细节：**

```
输入行: "    city: 城市名，如 北京"
① strip 之后 → "city: 城市名，如 北京"
② 用 ":" 分割，但【最多切一刀】
③ 得到 ["city", " 城市名，如 北京"]
④ 左边当 key,右边 strip 后当 value
⑤ 存进字典: params["city"] = "城市名，如 北京"
```

**关键提示：**

- **`split(":", 1)` 里的 `1` 至关重要**

  ```python
  "time: 格式为 HH:MM".split(":")        # → ['time', ' 格式为 HH', 'MM']   ❌ 切成三段
  "time: 格式为 HH:MM".split(":", 1)     # → ['time', ' 格式为 HH:MM']       ✅ 只切一刀
  ```

  **参数说明里可能有冒号，不加 `1` 就会被切碎。**

- **`continue` 用在 `"Args:"` 那一行** —— 它本身不是参数，跳过

- **空行要跳过** —— `if not stripped: continue`

- **描述用空格拼（`" ".join`）不是空字符串**

  ```python
  " ".join(["第一句。", "第二句。"])    # → "第一句。 第二句。"   ✅ 有分隔
  "".join(["第一句。", "第二句。"])     # → "第一句。第二句。"    ❌ 粘连
  ```

---

## 步骤 4：`annotation_to_schema(annotation, description="")`

**输入输出：**

```python
annotation_to_schema(str, "城市名")
# → {"type": "string", "description": "城市名"}

annotation_to_schema(int)
# → {"type": "integer"}
```

**实现步骤：**

```
① 用 JSON_TYPES.get(annotation, "string") 查表
     - 查不到时兜底成 "string"
② 造字典: {"type": 查到的类型}
③ 如果 description 非空 → 加 "description" 键
④ 返回
```

**关键提示：**

- **用 `.get(key, 默认值)` 不用 `[key]`**

  ```python
  JSON_TYPES[list]                # ❌ KeyError
  JSON_TYPES.get(list, "string")  # ✅ "string"
  ```

  **类型太多不可能全列,查不到时兜底比崩掉好。**

- **`if description:` 有条件加，不是无条件加空字符串**

  ```python
  {"type": "string"}                              # 没说明 → 不加那个键
  {"type": "string", "description": "城市名"}      # 有说明 → 加
  ```

  **原则：不该输出的字段别输出。**

---

## 步骤 5：`build_parameters(func)`

**这是本组件最关键的函数。**

**输入输出：**

```python
def get_weather(city: str, unit: str = "celsius") -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
        unit: 温度单位
    """
    ...

build_parameters(get_weather)
# → {
#     "type": "object",
#     "properties": {
#         "city": {"type": "string", "description": "城市名，如 北京"},
#         "unit": {"type": "string", "description": "温度单位"},
#     },
#     "required": ["city"],          ← unit 有默认值,不在这里
#   }
```

**★ 核心：信息来自两个地方**

| 信息 | 来源 | 怎么拿 |
|---|---|---|
| 参数名 | 函数签名 | 循环变量 |
| **类型** | 函数签名 | `param.annotation` |
| **默认值** | 函数签名 | `param.default` |
| **说明** | **docstring** | `params.get(name, "")` |

**实现步骤：**

```
① 读函数签名:    sig = inspect.signature(func)
② 解析 docstring: _, params = parse_docstring(func.__doc__ or "")
③ 准备两个容器: properties = {}, required = []
④ 遍历 sig.parameters 的每一项 (name, param):
     - 类型 = param.annotation
     - 说明 = params.get(name, "")
     - properties[name] = annotation_to_schema(类型, 说明)
     - 如果 param.default 是"空标记" → required.append(name)
⑤ 返回 {"type": "object", "properties": properties, "required": required}
```

**关键提示：**

### ① `func.__doc__ or ""` 的 `or ""` 为什么必须

**因为函数可能没写 docstring：**

```python
def f(x): return x
f.__doc__      # None
```

**`None.splitlines()` 会崩 —— 所以要有 `or ""` 兜底。**

### ② `inspect.signature` 是什么

**"在运行时读取函数的参数信息"。**

```python
sig = inspect.signature(get_weather)
sig.parameters
# → {'city': <Parameter "city: str">, 'unit': <Parameter "unit: str = 'celsius'">}

for name, param in sig.parameters.items():
    name              # 参数名
    param.annotation  # <class 'str'>        类型
    param.default     # inspect._empty 或 'celsius'   默认值
```

### ③ 怎么判断"有没有默认值"

```python
if param.default is inspect.Parameter.empty:
    required.append(name)
```

**`inspect.Parameter.empty` 是 Python 用来表示"没有默认值"的**特殊单例**。**

**为什么不用 `None`：** 因为 `None` 本身可能是合法默认值：

```python
def f(x: str = None):     # 默认值是 None
def f(x):                 # 根本没有默认值
# 两者必须能区分
```

**⚠️ 用 `is` 不用 `==`** —— 单例比较用 `is`。

### ④ `.get(name, "")` 不是 `[name]`

**因为参数可能没写说明：**

```python
def search(city: str, date: str) -> str:
    """搜索。

    Args:
        city: 城市名
    """
    # ← date 没写说明
```

**`params` 里就没有 `date` 这个键。**

```python
params["date"]           # ❌ KeyError
params.get("date", "")   # ✅ ""
```

---

## 步骤 6：定义 `ToolResult`

**目标：装执行结果。**

```python
@dataclass
class ToolResult:
    content: str              # 结果内容,或错误信息
    is_error: bool = False    # 是不是错误
```

**关键提示：**

- **只有两个字段，很简单**
- **为什么需要它而不是直接返回字符串：**

  ```python
  # 只返回字符串 —— 分不清成功失败
  "晴,25℃"                      # 成功?还是工具返回的内容?
  "工具执行失败: 缺少参数"        # 这是错误吗?

  # 有 is_error 就能判断
  if result.is_error:
      ...
  ```

**额外便利（可选）：加两个类方法**

```python
@classmethod
def ok(cls, content: str) -> "ToolResult":
    return cls(content=content)

@classmethod
def error(cls, message: str) -> "ToolResult":
    return cls(content=message, is_error=True)
```

---

## 步骤 7：定义 `Tool` 类 —— `__init__`

**目标：包装一个函数。**

```python
class Tool:
    def __init__(self, func):
        self.func = func                        # 存原始函数
        self.name = func.__name__               # 从函数取名字
        desc, _ = parse_docstring(func.__doc__ or "")
        self.description = desc                 # 工具描述
```

**关键提示：**

- **`self.name = func.__name__`** —— 从原始函数取名字。**注意是 `__name__`（双下划线）**
- **只取描述不取参数** —— `parse_docstring` 返回两个值，第二个（参数字典）在 `to_openai_schema` 里才需要
- **`or ""` 防 `None`** —— 同步骤 5

---

## 步骤 8：`Tool.to_openai_schema()`

**目标输出：**

```python
{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查询指定城市的当前天气。",
        "parameters": {                       # ← 步骤 5 的产物
            "type": "object",
            "properties": {...},
            "required": [...],
        },
    },
}
```

**实现步骤：**

```
返回一个字典:
  "type"        → 写死 "function"
  "function"    → 嵌套字典:
      "name"        → self.name
      "description" → self.description
      "parameters"  → build_parameters(self.func)
```

**关键提示：**

- **这是**三层嵌套**结构，注意括号配对**
- **`parameters` 的值就是 `build_parameters` 的返回值** —— 不用再加工

---

## 步骤 9：`Tool.execute(**kwargs)`

**这是本组件第二关键的部分。**

作用：**把模型给的东西喂给我自己的函数，再把返回值包装成模型能读的东西。**真正的调模型这一步

**目标：**

```python
result = await tool.execute(city="北京")
# → ToolResult(content="晴,25℃", is_error=False)

result = await tool.execute(wrong="x")
# → ToolResult(content="工具执行失败: ...", is_error=True)
```

**实现步骤：**

```
① 用 try 包住:
     - 判断 self.func 是不是异步函数
     - 是 → result = await self.func(**kwargs)
     - 否 → result = self.func(**kwargs)
     - return ToolResult(content=str(result))
② except Exception as e:
     - return ToolResult(content=f"工具执行失败: {e}", is_error=True)
```

**关键提示：**

### ① 为什么要 `try/except`

**因为工具失败是**可恢复的**，不该让整个 Agent 挂掉。**

```
模型传错参数 → 你把错误告诉它 → 它改对重试
```

**如果抛异常：**

```
模型传错参数 → 异常冒泡 → ReAct 循环断掉 → 用户看到"程序崩溃"
```

**所以契约是：`execute` **永远不抛异常**，所有失败都变成 `ToolResult(is_error=True)`。**

### ② 为什么判断 `iscoroutinefunction`

**因为被包装的函数可能是异步的：**

```python
@tool
def sync_tool(city: str) -> str: ...        # 同步

@tool
async def mcp_tool(city: str) -> str: ...   # 异步(Week 3 的 MCP 工具)
```

**不判断会怎样：**

```python
result = self.func(**kwargs)      # async 函数 → result 是【协程对象】
return ToolResult(content=str(result))
# → content = "<coroutine object at 0x...>"     ← 工具根本没跑!
```

**后果：**

| 后果 | 严重性 |
|---|---|
| 工具根本没执行 | ⚠️⚠️⚠️ |
| 模型收到乱码开始编造 | ⚠️⚠️⚠️ |
| **Week 3 接 MCP 时全部失效** | ⚠️⚠️⚠️ |

**而且**不崩溃**，只是结果不对 —— 最难查的 bug。**

**判断方法：`inspect.iscoroutinefunction(self.func)`**

### ③ 为什么 `str(result)`

**因为 `ToolResult.content` 声明是 `str`，但函数可能返回 `int`：**

```python
@tool
def add(a: int, b: int) -> int:
    return a + b        # ← 返回 int
```

**`str()` 保证一定是字符串。**

### ④ `**kwargs` 是什么

**`execute(city="北京")` 时，`kwargs = {"city": "北京"}`。**

**`self.func(**kwargs)` 就是 `self.func(city="北京")` —— 把字典解包成关键字参数。**

---

## 步骤 10：装饰器 `tool`

```python
def tool(func):
    return Tool(func)
```

**就两行。**

**关键提示：**

- **`@tool` 等价于 `get_weather = tool(get_weather)`**
- **装饰后，`get_weather` 是 `Tool` 对象，不是函数**

  ```python
  type(get_weather)      # <class 'Tool'>
  get_weather.name       # "get_weather"
  get_weather.func       # 原始函数还留在这
  ```

- **为什么用装饰器而不是手动包装：**

  ```python
  # 手动包装(容易忘)
  get_weather = Tool(get_weather)       # 写第 10 个工具时必忘

  # 装饰器(不会忘)
  @tool
  def get_weather(...): ...
  ```

---

# 五、验收脚本

**保存为 `check_02_base.py`，放在项目根目录，跑：**

```powershell
cd C:\Users\admin\Desktop\AI-Agent\MiniAgent
$env:PYTHONIOENCODING="utf-8"
python check_02_base.py
```

```python
"""构建手册 02 的验收脚本 —— tools/base.py"""

import asyncio

from miniagent.tools.base import (
    ToolResult,
    annotation_to_schema,
    parse_docstring,
    tool,
)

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
print("=" * 60); print("parse_docstring"); print("=" * 60)

def t1():
    doc = """查询指定城市的当前天气。

Args:
    city: 城市名，如 北京
    unit: 温度单位
"""
    desc, params = parse_docstring(doc)
    assert desc == "查询指定城市的当前天气。", f"描述错了: {desc!r}"
    assert params == {"city": "城市名，如 北京", "unit": "温度单位"}, f"参数错了: {params}"
check("解析标准 docstring", t1)

def t2():
    desc, params = parse_docstring("获取当前时间。")
    assert desc == "获取当前时间。", f"描述错了: {desc!r}"
    assert params == {}, f"应该是空字典: {params}"
check("没有 Args 段时参数是空字典", t2)

def t3():
    doc = """格式化时间。

Args:
    fmt: 时间格式，如 HH:MM:SS
"""
    _, params = parse_docstring(doc)
    assert params["fmt"] == "时间格式，如 HH:MM:SS", \
        f"★ 冒号被切碎了: {params['fmt']!r}"
check("★ split 只切一刀(说明里的冒号保留)", t3)

def t4():
    doc = """第一行描述。
第二行描述。

Args:
    x: 参数
"""
    desc, _ = parse_docstring(doc)
    assert desc == "第一行描述。 第二行描述。", f"多行拼接错了: {desc!r}"
check("多行描述用空格拼接", t4)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("annotation_to_schema"); print("=" * 60)

def t5():
    for py_type, json_type in [(str, "string"), (int, "integer"),
                                (float, "number"), (bool, "boolean")]:
        got = annotation_to_schema(py_type)["type"]
        assert got == json_type, f"{py_type} 应该是 {json_type},实际 {got}"
check("四种基础类型映射", t5)

def t6():
    s = annotation_to_schema(str, "城市名")
    assert s == {"type": "string", "description": "城市名"}, s
check("带 description", t6)

def t7():
    s = annotation_to_schema(str)
    assert "description" not in s, f"★ 空说明不该有该键: {s}"
check("★ 空 description 不输出该键", t7)

def t8():
    s = annotation_to_schema(list)
    assert s["type"] == "string", f"★ 未知类型应该兜底成 string: {s}"
check("★ 未知类型兜底", t8)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("Tool schema 生成"); print("=" * 60)

@tool
def get_weather(city: str, unit: str = "celsius") -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
        unit: 温度单位
    """
    return "晴,25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


@tool
def no_args() -> str:
    """没有参数的工具。"""
    return "ok"


@tool
async def async_echo(text: str) -> str:
    """异步回显。

    Args:
        text: 要回显的文本
    """
    return f"echo: {text}"


@tool
def always_fails() -> str:
    """总是失败的工具。"""
    raise ValueError("故意失败")


def t9():
    s = get_weather.to_openai_schema()
    assert s["type"] == "function", s
    assert s["function"]["name"] == "get_weather", s
    assert s["function"]["description"] == "查询指定城市的当前天气。", s
check("schema 顶层结构", t9)

def t10():
    props = get_weather.to_openai_schema()["function"]["parameters"]["properties"]
    assert props["city"]["type"] == "string", props
    assert props["city"]["description"] == "城市名，如 北京", props
    assert props["unit"]["type"] == "string", props
check("parameters.properties 正确", t10)

def t11():
    params = get_weather.to_openai_schema()["function"]["parameters"]
    assert params["required"] == ["city"], \
        f"★ unit 有默认值,不该进 required: {params['required']}"
check("★ 有默认值的参数不进 required", t11)

def t12():
    params = add.to_openai_schema()["function"]["parameters"]
    assert set(params["required"]) == {"a", "b"}, params
check("没有默认值时都在 required", t12)

def t13():
    params = no_args.to_openai_schema()["function"]["parameters"]
    assert params == {"type": "object", "properties": {}, "required": []}, params
check("无参数工具结构完整", t13)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("Tool.execute"); print("=" * 60)

def t14():
    r = asyncio.run(get_weather.execute(city="北京"))
    assert isinstance(r, ToolResult), type(r)
    assert r.content == "晴,25℃", r
    assert r.is_error is False, r
check("同步工具执行成功", t14)

def t15():
    r = asyncio.run(async_echo.execute(text="你好"))
    assert r.content == "echo: 你好", r
    assert "coroutine" not in r.content, f"★ async 没被 await: {r.content}"
check("★ 异步工具被正确 await", t15)

def t16():
    r = asyncio.run(get_weather.execute(wrong_param="x"))
    assert r.is_error is True, f"★ 参数错应该返回错误,不抛异常: {r}"
    assert "wrong_param" in r.content, r
check("★ 参数名错返回错误不抛异常", t16)

def t17():
    r = asyncio.run(get_weather.execute())
    assert r.is_error is True, r
check("缺参数返回错误", t17)

def t18():
    r = asyncio.run(always_fails.execute())
    assert r.is_error is True, f"★ 内部异常应该被捕获: {r}"
    assert "故意失败" in r.content, r
check("★ 工具内部异常被捕获", t18)

def t19():
    r = asyncio.run(add.execute(a=1, b=2))
    assert r.content == "3", r
    assert isinstance(r.content, str), f"★ 应该转成字符串: {type(r.content)}"
check("★ 返回值被转成字符串", t19)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("装饰器行为"); print("=" * 60)

def t20():
    from miniagent.tools.base import Tool
    assert isinstance(get_weather, Tool), \
        f"★ 装饰后应该是 Tool 对象,实际 {type(get_weather)}"
check("★ 装饰后是 Tool 对象不是函数", t20)

def t21():
    assert get_weather.name == "get_weather", get_weather.name
    assert get_weather.description == "查询指定城市的当前天气。", get_weather.description
check("Tool 有 name 和 description", t21)

def t22():
    assert callable(get_weather.func), "原始函数应该能通过 .func 访问"
    assert get_weather.func("北京", "celsius") == "晴,25℃"
check("原始函数保留在 .func", t22)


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

**期望结果：22/22。**

---

# 六、常见错误

| # | 错误 | 症状 |
|---|---|---|
| 1 | `split(":")` 忘了加 `1` | 测试 3 失败：说明被切碎 |
| 2 | 描述用 `"".join` 拼接 | 测试 4 失败：句子粘连 |
| 3 | `annotation_to_schema` 用 `[key]` 不用 `.get` | 测试 8 报 `KeyError` |
| 4 | 无条件加 `description` | 测试 7 失败：出现空 description 键 |
| 5 | 忘了 `func.__doc__ or ""` | 函数没 docstring 时报 `AttributeError` |
| 6 | `param.default == inspect.Parameter.empty` | 用 `==` 可能不准，**要用 `is`** |
| 7 | `params[name]` 而非 `.get(name, "")` | 参数没写说明时 `KeyError` |
| 8 | `execute` 里忘了 `str(result)` | 测试 19 失败：`content` 是 int |
| 9 | `execute` 里 `except` 后忘了 `return` | 函数返回 `None` |
| 10 | `iscoroutinefunction` 忘了判断 | 测试 15 失败：content 是 `<coroutine object>` |
| 11 | `@tool` 忘了 return | 装饰后 `get_weather` 变成 `None` |
| 12 | 类名/函数名拼写错 | `NameError` |

---

# 七、写代码时的思维陷阱（本组件特有）

## 陷阱 1：`build_parameters` 的信息来自两个地方

**最容易忘的是"说明来自 docstring，类型来自签名"。**

```
签名  →  参数名、类型、默认值
docstring  →  参数说明
```

**所以必须调两个函数：`inspect.signature` 和 `parse_docstring`。**

**如果只调一个，要么没类型，要么没说明。**

## 陷阱 2：`is` 还是 `==`

```python
param.default is inspect.Parameter.empty     # ✅
param.default == inspect.Parameter.empty     # ⚠️ 可能不准
```

**`empty` 是单例标记对象，用 `is` 比较。**

## 陷阱 3：`execute` 里的 return 位置

**错误写法：**

```python
try:
    if inspect.iscoroutinefunction(self.func):
        result = await self.func(**kwargs)
    else:
        result = self.func(**kwargs)
        return ToolResult(content=str(result))     # ← 只在 else 分支返回!
except Exception as e:
    return ToolResult(content=..., is_error=True)
```

**问题：走 `if` 分支（async）时，没有 return，函数返回 `None`。**

**正确：`return` 放在 `if/else` **外面**，两个分支共用：**

```python
try:
    if inspect.iscoroutinefunction(self.func):
        result = await self.func(**kwargs)
    else:
        result = self.func(**kwargs)
    return ToolResult(content=str(result))         # ← 移出来
except Exception as e:
    return ToolResult(content=..., is_error=True)
```

**为什么：两种函数"怎么拿到 result"不同，但"拿到之后怎么办"是一样的。**

## 陷阱 4：`@dataclass` 要写对位置

**`@dataclass` 必须紧贴 `class` 定义：**

```python
@dataclass                # ✅
class ToolResult:
    content: str

@dataclass
                    # ← 空行可以
class ToolResult:
```

**但不能写在类里面。**

---

# 八、完成标志

- [ ] 22 个验收测试全过
- [ ] 对照"常见错误"表自查过一遍
- [ ] 能回答：为什么 `build_parameters` 要调两个函数？
- [ ] 能回答：`param.default is inspect.Parameter.empty` 在判断什么？
- [ ] 能回答：`execute` 为什么不能抛异常？
- [ ] 能回答：为什么判断 `iscoroutinefunction`？

**全部打勾后，进入构建手册 03。**

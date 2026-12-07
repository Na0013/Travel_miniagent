# base.py 复盘笔记

> 复盘日期：Week 2 期间
> 文件：`miniagent/tools/base.py`
> 自测成绩：**11 / 16**（对比 message.py 首次复盘 3.5 / 12，进步明显）

---

## 文件结构总览

```
① parse_docstring        解析 docstring，拿工具描述 + 参数说明
② JSON_TYPES             类型映射表（str → "string"）
③ annotation_to_schema   Python 类型 → JSON Schema 片段
④ build_parameters       组装 parameters 部分
⑤ ToolResult             装执行结果（内容 + 是否错误）
⑥ Tool                   核心类
    ├─ __init__           包装函数，提取 name / description
    ├─ to_openai_schema   生成工具说明书
    └─ execute            执行工具（同步/异步都支持）
⑦ tool                   装饰器
```

**全文件的共同目标：把 Python 函数翻译成模型能读的 JSON。**

---

# 第一部分：parse_docstring

## Q1. 接收什么、返回什么？

**输入：** 一整段 docstring 文本

```python
"查询指定城市的当前天气。\n\nArgs:\n    city: 城市名，如 北京\n    unit: 温度单位"
```

**输出：** 元组，两个值

```python
("查询指定城市的当前天气。",              # ① 工具描述（字符串）
 {"city": "城市名，如 北京",              # ② 参数说明（字典）
  "unit": "温度单位"})
```

**分界点：`Args:` 这一行。**

- `Args:` **之前** → 工具描述
- `Args:` **之后** → 参数说明

---

## Q2. 为什么要用 `in_args` 开关变量？

**因为要区分"两段区域"。**

```
查询指定城市的当前天气。       ← in_args = False，这部分是描述
                              ← （空行）
Args:                         ← 到这里翻开关
    city: 城市名，如 北京      ← in_args = True，这部分是参数
    unit: 温度单位
```

**代码：**

```python
if stripped == "Args:":
    in_args = True
    continue          # Args: 这一行本身不是参数，跳过

if not in_args:
    description_part.append(stripped)      # 开关没翻 → 描述
else:
    key, value = stripped.split(":", 1)    # 开关翻了 → 参数
    param_part[key] = value.strip()
```

**这是"状态机"的最简形式** —— 用一个变量记住"我现在在哪一段"。

同类模式：解析 XML、解析配置文件、解析日志。

---

## Q3. `split(":", 1)` 里的 `1` 是什么意思？

**`1` = 最多切 1 刀。**

**不加 `1`（错误）：**

```python
"time: 格式为 HH:MM".split(":")
# → ['time', ' 格式为 HH', 'MM']        ← 切成了 3 段！
```

**加了 `1`（正确）：**

```python
"time: 格式为 HH:MM".split(":", 1)
# → ['time', ' 格式为 HH:MM']           ← 只切第一刀，后面完整保留
```

**为什么必须加？** 因为参数说明里**可能也有冒号**（比如"格式为 HH:MM"）。

**不加 → 说明被切碎 → 只能拿到前半段。**

---

## Q4. 为什么用 `" ".join(...)` 而不是 `"".join(...)`？

**对比多行描述：**

```python
parts = ["查询指定城市的当前天气。", "支持国内城市。"]

" ".join(parts)     # → "查询指定城市的当前天气。 支持国内城市。"    ← 有空格 ✅
"".join(parts)      # → "查询指定城市的当前天气。支持国内城市。"     ← 粘连 ❌
```

**描述是给模型看的短说明，句子之间要有分隔。**

---

# 第二部分：annotation_to_schema

## Q5. 为什么需要这个函数？

**因为 Python 类型和 JSON Schema 类型不是一回事。**

| Python | JSON Schema | 差别 |
|---|---|---|
| `str`（类对象） | `"string"`（字符串） | **类型不同** |
| `int` | `"integer"` | |
| `float` | `"number"` | |
| `bool` | `"boolean"` | |

```python
type(str)          # <class 'type'>       ← Python 里的类
'{"type": "string"}'                       ← JSON 里必须写字符串 "string"
```

**模型不认识 `<class 'str'>`，只认识 `"string"`。所以要翻译。**

---

## Q6. `JSON_TYPES.get(annotation, "string")` 的第二个参数？

**是"查不到时的兜底值"。**

```python
JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}

JSON_TYPES.get(str, "string")        # str 在表里 → "string"
JSON_TYPES.get(list, "string")       # list 不在表里 → "string"（兜底）
JSON_TYPES.get(object, "string")     # 不在 → "string"（兜底）
```

**为什么不写 `JSON_TYPES[annotation]`？**

```python
JSON_TYPES[list]        # ❌ KeyError → 整个工具系统崩了
JSON_TYPES.get(list, "string")   # ✅ 不崩
```

**类型太多，不可能全覆盖。兜底成 string 至少能用，比崩掉好。**

---

## Q7. `if description:` 为什么加？

**因为没说明时**不加那个键**，而不是加空字符串。**

```python
# 有条件加（你的做法）
{"type": "string"}                              # 没说明
{"type": "string", "description": "城市名"}      # 有说明

# 无条件加
{"type": "string", "description": ""}           # ← 空字符串是噪音
```

**原则：不该输出的字段别输出。**

**这个原则在项目里出现多次：**

| 位置 | 体现 |
|---|---|
| `Message.to_openai_dict` | `if self.tool_calls:` 空列表不输出该键 |
| `annotation_to_schema` | `if description:` 空说明不加该字段 |

**面试可以讲这个一致的设计习惯。**

---

# 第三部分：build_parameters

## Q8. 从哪两个地方拿信息？各拿到什么？

**这是本文件最核心的一点。**

```
def get_weather(city: str, unit: str = "celsius") -> str:
                └────────┬─────────┘
                         │
                 ① 函数签名（signature）
                         │
          inspect.signature(func)
                         │
                         ↓
        city: annotation=str,  default=empty
        unit: annotation=str,  default="celsius"
                         │
                         │  类型 ✓   默认值 ✓
                         │  说明 ✗   ← 签名里没有！
                         │
    ┌────────────────────┴────────────────────┐
    ↓                                          ↓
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
         │
         ↓
   {"city": "城市名，如 北京", "unit": "温度单位"}
         │
         │  说明 ✓   ← 只有这里有！
```

**汇总表：**

| 信息 | 来源 | 怎么读 |
|---|---|---|
| 参数名 | ① 签名 | 循环变量 `name` |
| 类型 | ① 签名 | `param.annotation` |
| 默认值 | ① 签名 | `param.default` |
| **说明** | **② docstring** | `params.get(name, "")` |

**这不是设计选择，是 Python 的语言事实** —— 两类信息存在不同地方。

> **FastAPI 也是同样思路**：用参数注解做校验，用 docstring 生成文档。

---

## Q9. `param.default is inspect.Parameter.empty` 在判断什么？

**判断"这个参数有没有默认值"。**

```python
def f(city: str, unit: str = "celsius"):
#                ↑ 没默认值        ↑ 有默认值
```

**运行时看：**

```python
inspect.signature(f).parameters["city"].default    # <class 'inspect._empty'>
inspect.signature(f).parameters["unit"].default    # 'celsius'
```

**为什么用 `is` 不用 `==`？**

**因为 `inspect.Parameter.empty` 是个**单例标记对象**（全程序只有一份）。**

**Python 惯例：**

| 比较什么 | 用什么 |
|---|---|
| 值（数字、字符串、列表） | `==` |
| **单例**（`None` / `True` / `False` / `empty`） | **`is`** |

**你写 `if x is None` 就是同一道理。**

**为什么不用 `None` 表示"没有默认值"？** 因为 `None` 本身可能是合法默认值：

```python
def f(x: str = None):     # 默认值就是 None
def f(x):                 # 根本没有默认值
# 两者必须能区分 → 所以用 empty 这个特殊单例
```

---

## Q10. `params.get(name, "")` 为什么用 `.get()`？

**因为参数可能没有写说明。**

```python
def search(city: str, date: str) -> str:
    """搜索。

    Args:
        city: 城市名
    """
    # ← date 没写说明
```

**`parse_docstring` 返回：**

```python
params = {"city": "城市名"}      # 没有 date！
```

**循环到 `date` 时：**

```python
params["date"]           # ❌ KeyError → 整个工具系统崩了
params.get("date", "")   # ✅ "" → 不崩
```

**`.get(key, 默认值)` 的第二个参数 = 查不到时的兜底。**

**这就是健壮性：不让"某个参数忘了写注释"变成"程序崩溃"。**

---

# 第四部分：ToolResult 和 Tool

## Q11. 为什么需要 `ToolResult` 类？

**因为要区分"成功"和"失败"。**

```python
# 只返回字符串 —— 分不清
"晴,25℃"                       # 成功？还是工具本来就返回这句话？
"工具执行失败: 缺少参数"         # 这是错误？还是工具的返回值？
```

**有 `is_error` 就能判断：**

```python
result = await tool.execute(city="北京")

if result.is_error:
    print("工具失败:", result.content)
else:
    print("工具成功:", result.content)
```

**下游用途：**

- ReAct 循环据此决定怎么回喂（错误信息也可回喂，让模型自纠）
- trace 里标记这一步是成功还是失败
- CLI 展示时用不同颜色

---

## Q12. `self.name = func.__name__` 干什么？

**从原始函数取名字，存到 Tool 对象上。**

```python
self.name = func.__name__
#           ↑ "get_weather"
```

**为什么需要？** 因为注册表要用它当字典的键：

```python
self._tools[tool.name] = tool
#                ↑ 就是这个
```

**注意区别：**

| 情况 | 怎么取名字 |
|---|---|
| 原始函数 | `func.__name__`（双下划线） |
| Tool 对象 | `tool.name`（`__init__` 里转过一手） |

---

## Q13. `execute` 里为什么要有 `try/except`？

**因为工具执行失败是**可恢复的**，不该让整个 Agent 挂掉。**

**两种做法的对比：**

```python
# 让异常抛出去
模型传错参数 → TypeError 冒泡 → ReAct 循环断掉 → 用户看到"程序崩溃"

# 捕获转成 ToolResult
模型传错参数 → 返回 ToolResult(is_error=True, "缺少参数 b")
            → 回喂给模型 → 模型看到错误 → 改对重试 ✅
```

**核心认知：**

> **工具失败对模型是"有效信息"，回喂给它往往能自己纠正。**

**同一个原则在 `registry.execute` 里也出现**（工具不存在时返回错误而非抛异常）。

**对比：`registry.get()` 找不到工具时**抛 KeyError** —— 因为那是**你**写代码时用的，错了要立刻知道。**

---

## Q14. `inspect.iscoroutinefunction(self.func)` 判断什么？

**判断这个函数是不是 `async def`。**

**不判断会怎样：**

```python
async def search(city: str) -> str:
    return f"{city}：结果"

result = self.func(city="北京")     # 不 await
print(result)
# → <coroutine object search at 0x...>     ← 协程对象，不是结果！
```

**然后：**

```python
return ToolResult(content=str(result))
# → content = "<coroutine object search at 0x7f...>"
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
RuntimeWarning: coroutine 'search' was never awaited
```

**设计价值：接口归一化**

```python
# 上层（registry / ReAct 循环）只需要：
result = await tool.execute(...)
# 不用关心底层是 sync 还是 async
```

**好处：**

- 写工具时可以随便选 sync 或 async
- MCP 工具（async）和本地工具（sync）在 registry 里**一视同仁**
- ReAct 循环不用写 `if 是MCP: await ... else: ...`

**面试可讲：**

> "我的 `Tool.execute` 会判断底层函数是不是协程函数，分别用 `await` 或直接调用。这样上层只需要 `await tool.execute(...)`，不用关心工具是同步还是异步。这个设计在接入 MCP 时验证了价值：MCP 工具全是异步的，但接入后和本地同步工具在调用方完全一致。"

---

# 第五部分：装饰器

## Q15. `@tool` 和 `def tool(func): return Tool(func)` 什么关系？

**`@tool` 是语法糖，等价于手动调用。**

```python
@tool
def get_weather(...):
    ...
```

**完全等价于：**

```python
def get_weather(...):
    ...
get_weather = tool(get_weather)      # ← 装饰器展开后的样子
```

**执行流程：**

```
① 定义函数 get_weather
② tool(get_weather) 被调用 → 内部 return Tool(get_weather)
③ Tool.__init__ 执行：
     self.func = 原函数
     self.name = func.__name__            → "get_weather"
     self.description = parse_docstring(...) → "查询指定城市的当前天气。"
④ 返回 Tool 对象，覆盖 get_weather 这个名字
```

**为什么要装饰器？**

```python
# 手动包装（容易忘）
def get_weather(...): ...
def search_hotel(...): ...
get_weather = Tool(get_weather)      # ← 写第 10 个工具时必忘
search_hotel = Tool(search_hotel)

# 装饰器（不会忘）
@tool
def get_weather(...): ...

@tool
def search_hotel(...): ...
```

**包装动作和函数定义在一起，不会漏。**

---

## Q16. 装饰后 `get_weather` 指向什么？

**指向一个 `Tool` 实例，不是函数。**

**验证：**

```python
print(type(get_weather))
# → <class 'miniagent.tools.base.Tool'>      ← 是 Tool，不是 function
```

**所以它能用 Tool 的属性和方法：**

```python
get_weather.name                   # "get_weather"
get_weather.description            # "查询指定城市的当前天气。"
get_weather.to_openai_schema()     # 生成说明书
await get_weather.execute(...)     # 执行
get_weather.func                   # 原始函数还留在这
```

---

# 需要补的 5 个点（自测时的薄弱环节）

| # | 题 | 要点 |
|---|---|---|
| 1 | Q3 | `split(":", 1)` 的 `1` = **最多切 1 刀**（不是"保留"） |
| 2 | Q7 | 条件加字段 = 避免噪音（和 `if self.tool_calls` 同一原则） |
| 3 | Q8 | 两个来源：**签名**给类型/默认值，**docstring**给说明 |
| 4 | Q9 | `is` 用于**单例比较**，不是"判断句" |
| 5 | Q10 | `.get(k, default)` 防 KeyError |

---

# 全文件的设计原则总结

**贯穿 `base.py` 的四个原则：**

## 1. 不该输出的字段别输出

```python
if description:                        # annotation_to_schema
    schema["description"] = description
```

## 2. 失败不要中断流程

```python
except Exception as e:                 # Tool.execute
    return ToolResult(content=f"工具执行失败: {e}", is_error=True)
```

## 3. 消歧义的设计

```python
param.default is inspect.Parameter.empty    # 用单例标记区分"没默认值"和"默认值是 None"
```

## 4. 接口归一化

```python
if inspect.iscoroutinefunction(self.func):   # 抹平 sync / async 差异
    result = await self.func(**kwargs)
else:
    result = self.func(**kwargs)
```

---

# 面试可讲点（从本文件提炼）

**① 为什么自动生成 schema？**

> "手写 schema 会和实现漂移：改了函数签名忘了改 schema，模型就会传错参数。自动生成保证两者永远一致。
>
> 另一个收益是 docstring 成了 prompt 的一部分 —— 我开始按'给模型看'的标准写参数说明，比如标明日期格式。"

**② 工具执行失败怎么处理？**

> "不抛异常，转成 `ToolResult(is_error=True)` 作为 Observation 回喂给模型。工具失败对模型是有效信息，模型往往能自己改对参数重试。"

**③ 同步工具和异步工具怎么统一？**

> "`Tool.execute` 判断底层函数是不是协程函数，分别 await 或直接调用。这样上层是统一的 `await tool.execute(...)`。接 MCP 时验证了这个设计 —— MCP 工具全是异步的，但调用方没有特殊分支。"

**④ 为什么用 `inspect` 做反射？**

> "Python 的动态特性让工具系统变得简单。我用 `inspect.signature` 在运行时读取函数签名，把类型注解转成 JSON Schema。其他语言里这更难（C++ 基本做不到，Java 要注解处理器）。"

---

# 遗留问题（下次复盘检查）

- [ ] `base.py` 底部的验证代码（`asyncio.run(main())`）在顶层，**import 时会执行**，需要挪到 `tests/`
- [ ] `import asyncio` / `import json` 应该和其他标准库 import 放一起
- [ ] `execute` 的 docstring 位置错了（在 `return` 后面，不是函数第一行）

# registry.py 复盘笔记

> 文件：`miniagent/tools/registry.py`
> 自测成绩：**9 / 16**
> 一句话概括：**一个字典 + 围绕它的增删查改方法**

---

## 文件结构总览

```
① __init__            造一个空字典
② register            往字典加（重名默认报错）
③ unregister          从字典删（幂等）
④ get / has / names / tools       查
⑤ to_openai_schemas   批量导出 schema
⑥ execute             按名字执行（失败返回错误，不抛异常）
⑦ __len__ / __contains__ / __repr__    魔术方法
```

**所有方法都在操作同一个字典：**

```python
self._tools = {"工具名": Tool对象, "工具名": Tool对象}
```

---

# 核心认知：为什么需要注册表

**问题：模型返回的是**字符串名字**，而 Python 没法用字符串直接找到代码里的变量。**

```python
# 模型返回的
ToolCall(name="get_weather", arguments={"city": "北京"})
#             ↑ 字符串

# 你想执行它，但怎么从字符串 "get_weather" 找到那个 Tool 对象？
eval(name)          # ❌ 危险且丑陋
# 直接按变量名找     # ❌ Python 做不到
```

**所以需要一张"名字 → 对象"的表：**

```python
registry._tools = {"get_weather": <Tool对象>}
#                   ↑ 名字做键      ↑ 对象做值

tool = registry._tools["get_weather"]     # 一步找到 ✅
```

**这就是注册表存在的全部意义。**

---

# 第一部分：核心结构

## Q1. 内部用什么数据结构？键值分别是什么？

**字典。`{工具名: Tool对象}`**

```python
class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
#                   ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑
#                   键是 str（工具名），值是 Tool 对象
```

**⚠️ 常见误解：`replace` 不是字典的键。**

```python
def register(self, tool: Tool, *, replace: bool = False) -> None:
#                          ↑↑↑↑↑↑       ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑
#                          参数          另一个【参数】
```

**`replace` 是**方法参数**，跟字典无关：**

| | 是什么 |
|---|---|
| `self._tools` | 类的**属性**（一个字典） |
| `replace` | 方法的**参数**（一个布尔值） |

---

## Q2. 为什么用字典而不是列表？

**因为查找是高频操作。**

```python
# 字典：一步到位
self._tools["get_weather"]        # O(1)

# 列表：要遍历
for t in tool_list:               # O(n)
    if t.name == "get_weather":
        ...
```

**注释里写得很清楚：**

> 用字典而不是列表，因为查找是高频操作，dict 是 O(1)

**ReAct 循环里每次执行工具都要查一次，所以这个优化有意义。**

---

## Q3. `self` 指什么？为什么不能写全局变量？

**`self` = "当前这个 ToolRegistry 实例"。**

```python
reg1 = ToolRegistry()      # reg1._tools = {}     ← 独立的
reg2 = ToolRegistry()      # reg2._tools = {}     ← 另一个
```

**每个注册表有自己的一份字典。**

**如果写成全局变量：**

```python
_tools = {}                    # ❌ 全局，所有实例共用

class ToolRegistry:
    def register(self, tool):
        _tools[tool.name] = tool     # ← 全部塞进同一个字典
```

**后果：**

```python
reg1 = ToolRegistry()
reg2 = ToolRegistry()

reg1.register(get_weather)
print(reg2.names())
# → ['get_weather']        ← reg2 里也有！被污染了
```

**`self` 保证"各存各的"。**

**这是面向对象的核心价值之一：让每个实例有自己的状态。**

---

# 第二部分：register

## Q4. 重名检查在判断什么？

```python
if tool.name in self._tools and not replace:
#  ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑   ↑↑↑↑↑↑↑↑↑↑↑
#  条件1:名字【已存在】       条件2:【没有】允许覆盖
    raise ValueError(...)
self._tools[tool.name] = tool
```

**两个条件**同时**成立才报错。**

**真值表：**

| 名字已存在 | `replace` | `not replace` | 整体 | 结果 |
|---|---|---|---|---|
| True | False | True | **True and True = True** | ✅ 报错 |
| True | True | False | True and False = False | 不报错，**覆盖** |
| False | 任意 | 任意 | **False and ... = False** | 不报错，**新增** |

**读作：**

> "如果名字已存在 **并且** 没允许覆盖 → 报错"

---

## Q5. 为什么不静默覆盖？

**看静默覆盖的版本：**

```python
if tool.name in self._tools:
    pass                              # 什么都不做
self._tools[tool.name] = tool         # 直接覆盖
```

**后果：**

```python
reg.register(get_weather_v1)      # 注册 v1
reg.register(get_weather_v2)      # 悄悄覆盖成 v2 —— 你不知道
```

**你不会发现** —— 没有报错、没有警告、代码看起来完全正常。

**直到某天：你改了 `get_weather_v1` 的逻辑，跑起来发现**没生效**。**

**然后开始怀疑人生：**

```
"我明明改了代码啊？"
"是不是缓存问题？"
"是不是没重启？"
```

**可能查半天才想到"是不是被覆盖了"。**

**这就是 Fail fast 原则：**

> **出了问题，越早暴露越好。**

| | 静默覆盖 | 抛异常 |
|---|---|---|
| 什么时候发现 | 几天后，行为诡异 | **注册那一瞬间** |
| 定位难度 | 翻遍所有注册代码 | 报错直接指到那一行 |
| 修复成本 | 高 | 几乎为零 |

**注释原文：**

> 静默覆盖会造成"你以为工具是 A，实际是 B"的诡异 bug——改了代码没生效，很容易查半天。宁可启动时就炸掉。

---

## Q6. 既然报错，为什么还留 `replace=True`？

**因为 `replace` 是**调用者传进来的开关**，不是"报错的结果"。**

**它的作用：**

| 值 | 含义 |
|---|---|
| `False`（默认） | 不允许覆盖 —— 重名就报错 |
| `True` | 允许覆盖 —— 重名时用新的替换旧的 |

**三种调用场景：**

```python
# ① 正常注册
reg.register(get_weather)
# 名字不存在 → 存进去 ✅


# ② 重名 + 没允许覆盖
reg.register(get_weather)          # replace=False
# → raise ValueError: 工具 'get_weather' 已注册


# ③ 重名 + 明确允许覆盖
reg.register(mock_weather, replace=True)
# → 不报错，新的替换旧的 ✅
```

**为什么需要它？因为"覆盖"有时候是合理需求：**

```python
# 测试时替换成 mock
reg.register(get_weather)                          # 真实工具
reg.register(mock_get_weather, replace=True)       # 测试时替换
```

**关键：区别不在"结果"，在"你有没有明确表达意图"。**

```python
reg.register(x)                    # 你没说要覆盖 → 报错保护你（可能手滑）
reg.register(x, replace=True)      # 你明确说要覆盖 → 允许（有意为之）
```

**设计哲学：默认安全，需要时显式说明。**

---

## Q7. `*,` 那个星号是什么意思？

```python
def register(self, tool: Tool, *, replace: bool = False) -> None:
#                            ↑
#                          这个星号
```

**= 后面的参数必须用"关键字"传。**

**对比：**

```python
# 没有 * 时，两种调用都行
reg.register(tool, True)              # ✅ 位置传参
reg.register(tool, replace=True)      # ✅ 关键字传参

# 有 * 时，只能关键字传
reg.register(tool, replace=True)      # ✅
reg.register(tool, True)              # ❌ TypeError!
```

**为什么这样设计？**

```python
reg.register(get_weather, True)
# ↑ True 是什么意思？允许覆盖？跳过检查？强制注册？

reg.register(get_weather, replace=True)
# ↑ 一眼看懂
```

**这个符号叫 "keyword-only 参数标记"。**

**类似的例子：**

```python
print(*objects, sep=' ', end='\n')
#            ↑ 后面也是 keyword-only
```

---

# 第三部分：两种错误处理（重点）

## Q8. `get` 和 `execute` 都是"工具不存在"，处理有什么不同？

```python
def get(self, name: str) -> Tool:
    if name not in self._tools:
        raise KeyError(...)                    # ← 抛异常
    return self._tools[name]


async def execute(self, name: str, arguments: dict) -> ToolResult:
    if name not in self._tools:
        return ToolResult(..., is_error=True)  # ← 返回错误
    return await self._tools[name].execute(**arguments)
```

| | `get` | `execute` |
|---|---|---|
| 找不到时 | **`raise KeyError`** | **`return ToolResult(is_error=True)`** |
| 程序会崩吗 | ✅ 会 | ❌ 不会 |

---

## Q9. 为什么这样设计？

**判断依据：看"谁在调用"。**

| 方法 | 谁调用 | 出错怎么办 |
|---|---|---|
| `get(name)` | **你**（写代码时） | **raise** —— 你要立刻改代码 |
| `execute(name, args)` | **模型**（运行时） | **return 错误** —— 模型要自己纠正 |

**具体场景：**

```python
# ① get 是你在写代码时用的
tool = registry.get("get_wether")        # 打错字了
# → KeyError 立刻炸，你马上发现并改对 ✅


# ② execute 是模型触发的
# 模型返回 ToolCall(name="get_wether", ...)      ← 模型幻觉
result = await registry.execute("get_wether", {})
# → 返回 ToolResult(is_error=True, content="工具 'get_wether' 不存在。可用工具：add, get_weather")
# → 回喂给模型 → 模型看到后重选正确的工具 ✅
```

**如果 `execute` 也抛异常：**

```
模型幻觉工具名 → 异常冒泡 → ReAct 循环断掉 → 用户看到"程序崩溃"
```

**一句话总结：**

> **面向开发者的接口 → 抛异常（要你立刻修）**
> **面向模型的接口 → 返回错误（让它自己改）**

**这是本文件最值得讲的设计点，面试可以深入展开。**

**同样的原则在 `Tool.execute` 里也出现** —— 用 `try/except` 把工具内部异常转成 `ToolResult`。

---

## Q10. `get` 报错信息里为什么列出可用工具？

```python
raise KeyError(f"工具 {name!r} 不存在。可用工具：{self.names()}")
```

**输出：**

```
KeyError: 工具 'get_wether' 不存在。可用工具：['add', 'get_weather']
```

**一眼看出是拼写错误。**

**为什么需要？因为最常触发这个错误的是**模型幻觉工具名**。**

**好的报错信息应该"自解释" —— 不用翻代码就知道问题在哪。**

**对比：**

```python
# 差的报错
raise KeyError("工具不存在")
# → 哪个工具？有哪些可用的？全靠猜

# 好的报错
raise KeyError(f"工具 {name!r} 不存在。可用工具：{self.names()}")
# → 一眼定位
```

---

# 第四部分：细节

## Q11. `names()` 里为什么用 `sorted()`？

```python
def names(self) -> list[str]:
    return sorted(self._tools)
```

**`sorted(字典)` 返回排序后的**键列表**。**

```python
self._tools = {"get_weather": ..., "add": ...}
sorted(self._tools)
# → ['add', 'get_weather']        按字母排序
```

**为什么排序？注释写得很清楚：**

> 排序是为了输出稳定——日志、测试断言、CLI 展示时不会因为字典顺序变化而"看起来不一样"。

**具体场景：**

```python
# 不排序的话
reg.names()      # 第一次跑: ['get_weather', 'add']
reg.names()      # 第二次跑: ['add', 'get_weather']     ← 顺序变了

# 测试就会莫名失败
assert reg.names() == ['add', 'get_weather']    # ❌ 有时过有时不过
```

---

## Q12. `tools()` 为什么用 `self.names()` 而不是 `_tools.values()`？

```python
def tools(self) -> list[Tool]:
    return [self._tools[n] for n in self.names()]
#                               ↑↑↑↑↑↑↑↑↑↑↑↑↑
#                               用排过序的名字
```

**因为 `names()` 已经排过序了，所以 `tools()` 也跟着有序。**

```python
# 用 names() —— 有序
[self._tools[n] for n in self.names()]
# → [add的Tool, get_weather的Tool]      和 names() 顺序一致 ✅

# 用 values() —— 顺序不保证
list(self._tools.values())
# → 顺序依赖字典内部，可能变 ❌
```

**好处：两个方法顺序**始终一致**。**

```python
reg.names()                       # ['add', 'get_weather']
[t.name for t in reg.tools()]     # ['add', 'get_weather']    ← 对得上
```

**否则会遇到"名字列表和对象列表顺序不一致"的诡异问题。**

---

## Q13. `**arguments` 是什么意思？

```python
return await self._tools[name].execute(**arguments)
#                                       ↑↑
```

**`**` = 字典解包，把字典的键值对变成关键字参数。**

```python
arguments = {"city": "北京"}

execute(**arguments)
# 等价于
execute(city="北京")
```

**不加会怎样：**

```python
self._tools[name].execute(arguments)
# → execute({"city": "北京"})
# → TypeError: execute() got an unexpected keyword argument 'arguments'
```

**对比单个 `*`：**

| 符号 | 用于 | 效果 |
|---|---|---|
| `*list` | 列表/元组 | 展开成**位置**参数 |
| `**dict` | 字典 | 展开成**关键字**参数 |

**⚠️ 注意区分两种 `*`：**

```python
def register(self, tool, *, replace=False):    # 这里在【定义】时声明 keyword-only
    ...
execute(**arguments)                            # 这里在【调用】时解包字典
```

---

## Q14. `', '.join(self.names())` 干什么？

**拼接成可读的字符串。**

```python
self.names()              # ['add', 'get_weather']
', '.join(...)            # 'add, get_weather'      ← 用 逗号+空格 连接
```

**为什么需要？因为要拼进错误信息：**

```python
f"可用工具：{', '.join(self.names())}"
# → "可用工具：add, get_weather"
```

**`join` 是字符串的方法：**

```python
"-".join(["a", "b", "c"])     # → "a-b-c"
"".join(["a", "b", "c"])      # → "abc"
", ".join(["a", "b"])         # → "a, b"
```

**注意调用方向：`分隔符.join(列表)`，不是 `列表.join(分隔符)`。** 容易写反。

---

# 第五部分：魔术方法与细节

## Q15. `__len__` / `__contains__` / `__repr__` 分别让什么生效？

| 方法 | 让什么生效 | 效果 |
|---|---|---|
| `__len__` | `len(reg)` | → 工具数量 |
| `__contains__` | `"x" in reg` | → True/False |
| `__repr__` | `print(reg)` | → `<ToolRegistry 2 tools: ['add', 'get_weather']>` |

**没有它们会怎样：**

```python
len(reg)              # ❌ TypeError: object of type 'ToolRegistry' has no len()
"x" in reg            # ❌ TypeError: argument of type 'ToolRegistry' is not iterable
print(reg)            # → <__main__.ToolRegistry object at 0x7f8a...>    ← 看不懂
```

**`__repr__` 特别值得加** —— 调试时 `print(reg)` 直接看到内容。

---

## Q16. `unregister` 为什么用 `pop(name, None)`？

```python
def unregister(self, name: str) -> None:
    self._tools.pop(name, None)
#                       ↑↑↑↑
#                       兜底值
```

**对比：**

```python
self._tools.pop(name)          # ❌ 不存在 → KeyError
self._tools.pop(name, None)    # ✅ 不存在 → 返回 None，不报错
```

**第二个参数 = "删不到时的兜底返回值"。**

**这个方法叫"幂等"（idempotent）—— 删一次和删两次结果一样，不会报错。**

---

# 补充知识：魔术方法（dunder methods）

**= "让自定义对象支持内置语法"的钩子。名字前后各两个下划线。**

| 你想支持的语法 | 要实现的方法 |
|---|---|
| `len(obj)` | `__len__` |
| `x in obj` | `__contains__` |
| `print(obj)` / `repr(obj)` | `__repr__` |
| `obj1 == obj2` | `__eq__` |
| `obj[key]` | `__getitem__` |
| `for x in obj` | `__iter__` |
| `with obj:` | `__enter__` / `__exit__` |
| `obj()` | `__call__` |

**你在 `message.py` 里已经用过一批** —— `@dataclass` 自动生成了 `__init__` / `__repr__` / `__eq__`。

**`__repr__` 的实用场景：**

```python
# 没有 __repr__
print(registry)
# <__main__.ToolRegistry object at 0x7f8a1c2b3d40>     ← 什么信息都没有

# 有 __repr__
print(registry)
# <ToolRegistry 2 tools: ['add', 'get_weather']>        ← 一目了然
```

---

# 全文件方法速查表

| 方法 | 操作字典的方式 | 出错时 |
|---|---|---|
| `register` | `self._tools[name] = tool` | **raise** ValueError（重名） |
| `unregister` | `self._tools.pop(name, None)` | 静默（幂等） |
| `get` | `self._tools[name]` | **raise** KeyError |
| `has` | `name in self._tools` | 返回 False |
| `names` | `sorted(self._tools)` | — |
| `tools` | `[self._tools[n] for n in names()]` | — |
| `to_openai_schemas` | `[t.to_openai_schema() for t in tools()]` | — |
| `execute` | `self._tools[name].execute(**args)` | **返回** ToolResult(is_error=True) |
| `__len__` | `len(self._tools)` | — |
| `__contains__` | `name in self._tools` | — |
| `__repr__` | 显示工具列表 | — |

**8 个核心方法 + 3 个魔术方法，全在操作同一个字典。**

---

# 设计原则总结

## 1. Fail fast（快速失败）

```python
raise ValueError(f"工具 {tool.name!r} 已注册...")     # register
raise KeyError(f"工具 {name!r} 不存在...")            # get
```

**宁可启动时炸，也不要留下几天后才发现的问题。**

## 2. 按调用者区分错误处理

```python
get()       →  raise         ← 面向"你"（开发者）
execute()   →  return 错误    ← 面向"模型"
```

## 3. 报错信息要自解释

```python
f"工具 {name!r} 不存在。可用工具：{self.names()}"
#    ↑ 哪个工具              ↑ 有哪些可用的
```

## 4. 输出顺序要稳定

```python
return sorted(self._tools)        # 测试断言、日志、CLI 展示都依赖稳定顺序
```

## 5. 该有的语法糖加上

```python
__len__ / __contains__ / __repr__    # 让对象用起来像内置类型
```

---

# 面试可讲点

**① 注册表的作用**

> "模型返回的工具调用里，工具名是一个**字符串**。Python 没法用字符串直接找到代码里的对象，所以需要一张'名字 → 对象'的表。注册表就是这个映射，用字典实现，查找是 O(1)。"

**② 两种错误处理的设计**

> "我的注册表里有两套错误处理：`get()` 找不到工具时抛 `KeyError`，因为那是我写代码时用的，错了要立刻知道；`execute()` 找不到工具时返回 `ToolResult(is_error=True)`，因为那是模型触发的，模型幻觉工具名不是致命错误，把可用工具列表回喂给它，它就能重选。
>
> 这是'面向开发者的接口'和'面向模型的接口'的区别。"

**③ 为什么重名要报错**

> "默认报错而不是静默覆盖，是因为静默覆盖会造成'改了代码没生效'的诡异 bug。想要覆盖就显式写 `replace=True`——默认安全，需要时明确表达意图。"

---

# 遗留问题

- [ ] `to_openai_schemas` 每次调用都会重新生成所有 schema，如果工具多且频繁调用，可以考虑缓存
- [ ] 目前没有"按标签筛选工具"的能力（多 Agent 场景可能每个 Agent 只用一部分工具）

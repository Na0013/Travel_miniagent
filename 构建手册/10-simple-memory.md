# 10 - 简单记忆系统

> Week 3 Day 5 学习文档。目标是实现一个 JSON 文件记忆，并在理解每一步后再把它接入 Agent。

## 1. Day 4 历史与 Day 5 记忆的区别

对话历史 `history` 保存最近几轮完整问答，主要作用是让模型理解当前会话的上下文：

```text
user: 我准备去北京
assistant: 好的
```

记忆 `memory` 保存从对话中提取出的、以后仍然有用的信息：

```json
{
  "preferred_city": "北京"
}
```

两者的主要区别：

- 历史按时间顺序保存消息，通常只保留最近若干轮。
- 记忆按键读取事实，可以跨程序重启保留。
- 历史解决“刚才说了什么”，记忆解决“以后需要记住什么”。

## 2. Day 5 最小目标

- [x] 创建 `FileMemory` 类。
- [x] 从 JSON 文件加载记忆。
- [x] 写入或更新一条记忆。
- [x] 按 key 读取记忆。
- [x] 删除和清空记忆。
- [x] 处理文件不存在和内容损坏。
- [x] 编写正式单元测试。
- [x] 明确它如何与 Agent 配合。

今天先使用 JSON 文件，不引入数据库。这个版本适合学习持久化边界，后续可以在不改变上层用途的前提下替换为 SQLite。

## 3. 文件位置

记忆属于独立能力，不属于工具调用，也不属于某个具体 Agent 实现。因此计划新增：

```text
miniagent/
└── memory/
    ├── __init__.py
    └── file_memory.py
```

### 3.1 为什么创建 `memory/` 文件夹？

`memory/` 用来集中管理“记忆的保存和读取”。单独建立这一层，可以让 Agent 只负责推理，让存储模块只负责数据持久化，避免所有逻辑都堆进 `react_agent.py`。

它也不应该放在 `tools/` 中：Tool 是提供给大模型选择和调用的外部能力；Memory 是 Agent 自己维护状态的内部组件。两者用途不同。

未来从 JSON 文件升级到 SQLite 时，可以在同一目录增加新的实现：

```text
memory/
├── file_memory.py
└── sqlite_memory.py
```

上层 Agent 不需要承担具体文件或数据库操作。

### 3.2 `__init__.py` 的目的

`miniagent/memory/__init__.py` 表示 `memory` 是 MiniAgent 的一个 Python 包。后续可以在这里统一导出公开类，让外部使用更简洁：

```python
from miniagent.memory import FileMemory
```

而不必依赖内部文件路径：

```python
from miniagent.memory.file_memory import FileMemory
```

当前先保留为空，等 `FileMemory` 完成后再决定公开导出内容。

### 3.3 `file_memory.py` 的目的

`file_memory.py` 负责 JSON 文件版记忆的具体实现，包括：

- 知道记忆文件保存在哪里。
- 从磁盘读取 JSON 数据。
- 在内存中维护已经加载的记忆。
- 修改记忆后写回文件。
- 处理文件不存在或内容损坏等情况。

当前只创建：

```python
class FileMemory:
    pass
```

`pass` 表示先确定类的名称和归属位置，暂时不实现行为。后续会从 `__init__()` 开始逐个增加方法。

## 4. 计划中的最小接口

```python
memory = FileMemory("data/memory.json")

memory.set("preferred_city", "北京")
city = memory.get("preferred_city")
memory.delete("preferred_city")
memory.clear()
```

我们会逐个实现这些方法，不一次写完整个类。

## 5. 初始化 `FileMemory`

```python
from pathlib import Path
from typing import Any


class FileMemory:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {}
```

### 5.1 为什么使用 `Path`？

构造参数允许调用者传入字符串或 `Path`：

```python
FileMemory("data/memory.json")
FileMemory(Path("data/memory.json"))
```

内部通过 `Path(path)` 统一为 `Path` 对象。之后可以直接使用 `exists()`、`parent`、`read_text()` 和 `write_text()` 等路径操作，避免手动拼接字符串。

### 5.2 `self.data` 的作用

`self.data` 是已经加载到内存中的记忆字典。key 使用字符串，value 使用 `Any`，因此以后可以保存字符串、数字、列表或字典等 JSON 支持的数据。

它在 `__init__()` 内创建，所以每个 `FileMemory` 实例都会得到独立字典，不会和其他实例共享数据。

已验证字符串路径和 `Path` 参数都会转换为 `Path`，初始数据为空，两个实例的 `data` 不是同一个对象。

## 6. 文件不存在是不是错误？

不是。第一次运行程序时还没有记忆文件，这是正常状态，应该从空记忆开始：

```python
if not self.path.exists():
    return {}
```

如果把文件不存在视为异常，用户第一次启动功能就会失败。用户主动删除记忆文件后，也应该能够重新从空状态开始。

但“文件不存在”和“读取失败”不是一回事：没有访问权限、JSON 内容损坏等情况需要单独处理，不能全部伪装成空记忆。我们会在基础读取完成后再学习这些异常边界。

## 7. 实现 `_load()`

```python
import json

def _load(self) -> dict[str, Any]:
    if not self.path.exists():
        return {}

    text = self.path.read_text(encoding="utf-8")
    return json.loads(text)
```

`_load()` 是内部辅助方法，负责把磁盘数据转换成 Python 数据：

```text
JSON 文件
-> read_text(encoding="utf-8")
-> JSON 字符串
-> json.loads(text)
-> Python 字典
```

方法名以 `_` 开头，表示主要供 `FileMemory` 内部调用，而不是希望使用者直接操作的公开接口。

需要区分两个概念：

- 文件不存在：`path.exists()` 返回 `False`，当前实现返回空字典。
- 文件存在但内容为空：`path.exists()` 返回 `True`，`json.loads("")` 会产生 JSON 解析错误。

已验证 `_load()` 的两个基础分支：文件不存在时返回 `{}`；存在合法中文 JSON 时正确返回对应字典。空文件和损坏 JSON 的处理将在后续步骤完成。

## 8. 创建对象时自动加载

`__init__()` 不应让 `data` 永远从空字典开始，而应接收 `_load()` 的结果：

```python
def __init__(self, path: str | Path) -> None:
    self.path = Path(path)
    self.data: dict[str, Any] = self._load()
```

初始化顺序不能交换。`_load()` 会使用 `self.path`，所以必须先创建路径属性，再调用加载方法：

```text
保存 self.path
-> 调用 self._load()
-> 将加载结果保存到 self.data
```

如果先调用 `_load()`，此时对象还没有 `self.path`，将产生 `AttributeError`。

已验证只创建 `FileMemory` 对象、不手动调用 `_load()` 时，已有 JSON 记忆会自动进入 `memory.data`。

## 9. 保存前为什么要创建父目录？

假设目标路径是：

```text
data/user/memory.json
```

`Path.write_text()` 可以创建 `memory.json` 文件，但不会自动创建缺失的 `data/user/` 目录。父目录不存在时直接写入会产生 `FileNotFoundError`。

因此保存顺序应为：

```text
确保父目录存在
-> 将 Python 数据转换为 JSON 字符串
-> 写入目标文件
```

创建目录使用：

```python
self.path.parent.mkdir(parents=True, exist_ok=True)
```

- `parents=True`：缺少多层父目录时逐层创建。
- `exist_ok=True`：目录已经存在时不报错。

## 10. 实现 `_save()`

```python
def _save(self) -> None:
    self.path.parent.mkdir(parents=True, exist_ok=True)

    text = json.dumps(
        self.data,
        ensure_ascii=False,
        indent=2,
    )
    self.path.write_text(text, encoding="utf-8")
```

`_save()` 与 `_load()` 的方向相反：

```text
_load：磁盘 JSON -> JSON 字符串 -> Python 字典
_save：Python 字典 -> JSON 字符串 -> 磁盘 JSON
```

`ensure_ascii=False` 让中文以原字符写入文件；`indent=2` 让 JSON 文件便于人工查看。`_save()` 只产生写入这一副作用，不需要返回结果，因此返回类型为 `None`。

已验证 `_save()` 能自动创建多层父目录，能直接保存中文，并且生成的文件可以被 `json.loads()` 正确解析回原数据。

## 11. 为什么修改后要立即保存？

只执行：

```python
self.data[key] = value
```

只会修改当前 Python 进程中的内存字典，磁盘文件仍然是旧内容。当前对象可以读到新值，但程序退出并重新创建对象后，`_load()` 读取的仍是旧文件，新值就会丢失。

简单版本采用“写穿”策略：每次公开的修改操作完成后立即调用 `_save()`。

```text
修改 self.data
-> 立即写入 JSON 文件
-> 程序重启后仍能恢复
```

这种策略实现简单、数据不容易因正常退出而丢失；代价是频繁修改时会产生较多磁盘写入。当前项目的数据量很小，因此这个取舍合适。

## 12. 实现 `set()`

```python
def set(self, key: str, value: Any) -> None:
    """新增或更新一条记忆，并立即持久化。"""
    self.data[key] = value
    self._save()
```

字典赋值同时支持新增 key 和覆盖已有 key。`set()` 是公开接口，调用者不需要知道内部 `_save()` 的存在。

Python 的 docstring 必须是函数体中的第一条语句。如果三引号字符串写在赋值和 `_save()` 后面，它不会成为该方法的说明文档，只是一个没有被使用的普通字符串。

已验证第一个实例调用 `set()` 后，第二个全新实例能从同一文件加载最新数据，说明修改已经真正写入磁盘，而不只存在于第一个对象的内存中。

### 12.1 缩进必须保持同一层级

docstring、赋值和 `_save()` 都属于 `set()` 的函数体，因此必须使用相同缩进：

```python
def set(self, key: str, value: Any) -> None:
    """新增或更新一条记忆，并立即持久化。"""
    self.data[key] = value
    self._save()
```

如果其中一行多一个或少一个空格，Python 可能在导入模块时直接产生 `IndentationError`，此时文件中的任何类和函数都无法使用。修复后已验证模块可以导入，且 `FileMemory.set.__doc__` 能取得正确说明。

## 13. 实现 `get()`

```python
def get(self, key: str, default: Any = None) -> Any:
    """读取一条记忆，key 不存在时返回默认值。"""
    return self.data.get(key, default)
```

`self.data[key]` 在 key 不存在时会抛出 `KeyError`；`self.data.get(key, default)` 则返回指定默认值。没有传默认值时，默认返回 `None`。

`get()` 只读取内存数据，不修改任何状态，因此不需要调用 `_save()`。已验证已有 key、缺失 key、调用者指定默认值三种读取方式，并确认读取前后磁盘文件内容不变。

## 14. `del` 和 `pop()` 删除字典元素的区别

以下两种写法都能删除 key，但用途不同：

```python
del self.data[key]
```

`del` 只负责删除，不返回被删除的值；key 不存在时会抛出 `KeyError`。

```python
self.data.pop(key, None)
```

`pop()` 会删除并返回原来的值；传入默认值后，key 不存在时返回默认值而不报错。

如果 `delete()` 不需要告诉调用者是否真的删除成功，`pop(key, None)` 是可行的。但当前接口希望返回 `bool`：成功返回 `True`，不存在返回 `False`。由于合法记忆值也可能是 `None`，`pop(key, None)` 的返回值无法区分以下两种情况：

```text
key 存在，保存的值就是 None
key 不存在，返回默认值 None
```

因此先使用 `if key not in self.data` 判断，再执行 `del`，语义最直接。也可以在相同的存在性判断后使用 `pop(key)`，功能没有区别；这里选择 `del` 是因为不需要被删除的旧值。

## 15. 实现 `delete()`

```python
def delete(self, key: str) -> bool:
    """删除一条记忆，返回是否成功删除。"""
    if key not in self.data:
        return False

    self.data.pop(key)
    self._save()
    return True
```

不存在时直接返回 `False`，因此不会进行没有意义的磁盘写入；存在时删除并持久化，然后返回 `True`。

返回类型必须标注为 `bool`，不能写成 `None`。类型标注是接口合同，应与真实的 `return True/False` 保持一致。

已验证：存在的 key 返回 `True`，不存在的 key 返回 `False`，值为 `None` 的 key 也能正确删除，而且新建实例后不会重新加载到已删除数据。

## 16. 实现 `clear()`

```python
def clear(self) -> None:
    """清空全部记忆并立即持久化。"""
    self.data.clear()
    self._save()
```

使用 `clear()` 修改原字典对象，而不是通过 `self.data = {}` 换成新对象。因此外部代码若持有旧的 `data` 引用，也能观察到清空结果。

清空后调用 `_save()`，磁盘文件会保留并写成合法的空 JSON 对象 `{}`。已验证当前对象、旧引用、磁盘文件以及重新创建的实例都会得到空记忆。

## 17. 损坏的 JSON 为什么不能静默当成空记忆？

文件不存在属于正常的首次运行状态，可以返回 `{}`。文件存在但 JSON 语法损坏，则说明原有数据或人工编辑出现问题。

如果把损坏文件静默当成空记忆，下一次 `set()` 可能直接覆盖原文件，用户既不知道发生过错误，也失去了修复旧数据的机会。因此应明确报错，并在错误信息中包含文件路径，方便定位和修改。

把底层的 `json.JSONDecodeError` 转换为带业务含义的 `ValueError`，也可以让 `FileMemory` 的调用者不必了解 JSON 解析库的所有内部细节，同时通过异常链保留原始原因。

实现方式：

```python
try:
    return json.loads(text)
except json.JSONDecodeError as exc:
    raise ValueError(
        f"记忆文件不是有效的 JSON：{self.path}；原因：{exc}"
    ) from exc
```

`self.path` 告诉使用者应检查哪个文件，`exc` 提供具体解析位置；`raise ... from exc` 将原始 `JSONDecodeError` 保存在新异常的 `__cause__` 中。

已验证损坏 JSON 会转换成 `ValueError`，提示包含文件路径，异常链保留原始原因，并且读取失败不会覆盖损坏文件。

## 18. 合法 JSON 也需要验证数据结构

JSON 数组也是合法 JSON，`json.loads()` 会把它转换成 Python 列表。但 `FileMemory` 的 `set()` 和 `get()` 都按照字典设计，所以记忆文件的顶层必须是 JSON 对象，也就是 Python `dict`。

```python
try:
    data = json.loads(text)
except json.JSONDecodeError as exc:
    raise ValueError(
        f"记忆文件不是有效的 JSON：{self.path}；原因：{exc}"
    ) from exc

if not isinstance(data, dict):
    raise ValueError(
        f"记忆文件的顶层结构必须是 JSON 对象：{self.path}"
    )

return data
```

不能在 `try` 中直接写 `return json.loads(text)`，因为 `return` 会立即结束函数，后面的类型检查将成为不可达代码。需要继续验证或加工结果时，应先赋值给变量，完成所有处理后再统一返回。

已验证三种情况：文件不存在返回空字典，JSON 对象正常加载，JSON 数组即使语法合法也会因结构错误被拒绝。

## 19. 公开包入口

在 `miniagent/memory/__init__.py` 中统一导出：

```python
"""MiniAgent 记忆模块。"""

from miniagent.memory.file_memory import FileMemory

__all__ = ["FileMemory"]
```

这样使用者可以通过 `from miniagent.memory import FileMemory` 使用公开接口，不必依赖 `file_memory.py` 这个内部文件名。`__all__` 明确列出该包希望公开的名字。

已验证从包入口导入和从内部文件导入得到的是同一个 `FileMemory` 类对象。

## 20. 存储模块验收

正式测试覆盖：文件缺失、已有 JSON 加载、嵌套目录创建、中文持久化、新增与更新、默认值读取、删除结果、清空引用、损坏 JSON 和错误顶层结构。

验收结果：`test_memory.py` 共 8 项通过；全项目共 117 项测试通过。

## 21. `FileMemory` 如何与 Agent 配合？

调用 `memory.set()` 只表示数据已经写入记忆文件。`FileMemory` 创建时也会把磁盘数据读取到自己的 `data`，但 `ReActAgent` 是另一个独立对象；如果 `run()` 构造的消息中没有记忆内容，模型就看不到它。

```text
保存到磁盘 != 自动进入模型上下文
```

当前采用应用层组合：

```python
travel_style = memory.get("travel_style", "未设置")

task = f"""
用户旅行偏好：{travel_style}
当前任务：规划北京三日游
"""

answer = await agent.run(task)
```

职责划分：

- `FileMemory` 负责保存和读取数据。
- `ReActAgent` 负责根据收到的消息推理。
- 旅行规划应用负责读取记忆，并把相关内容加入当前任务上下文。

不把 `FileMemory` 硬编码进 `ReActAgent`，可以让不需要长期记忆的 Agent 继续独立使用，也方便未来把 JSON 存储替换成 SQLite。Day 6 串联旅行规划场景时再实现这层组合。

## 22. Day 5 完成状态

Day 5 已完成 JSON 文件持久化记忆、公开接口、异常边界、正式测试，以及与 Agent 的职责边界设计。自动提取记忆、数据库存储、按用户隔离和并发写入属于后续增强范围。

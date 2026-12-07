# 09 - 对话历史管理

> Week 3 Day 4 学习文档。今天只实现消息累积、清空和长度控制，不实现文件持久化记忆。

## 1. 当前问题

当前 `ReActAgent.run()` 每次都会重新创建消息列表：

```python
messages = [Message.user(user_input)]
```

因此连续调用：

```python
await agent.run("我准备去北京")
await agent.run("那里明天天气怎么样？")
```

第二次调用只看到：

```text
那里明天天气怎么样？
```

它不知道“那里”指北京。

## 2. Day 4 目标

- [x] Agent 保存跨多次 `run()` 的历史消息。
- [x] 新一轮对话携带之前的上下文。
- [x] 最终 assistant 回答进入历史。
- [x] 提供清空历史的方法。
- [x] 限制历史长度，避免上下文无限增长。
- [x] 保证工具调用消息结构不被错误截断。
- [x] 编写正式单元测试。

## 3. 两种不同的“历史”

单次运行中的临时消息：

```text
user
-> assistant(tool_calls)
-> tool
-> assistant 最终回答
```

跨多次 `run()` 保存的会话历史：

```text
第一轮 user
-> 第一轮 assistant
-> 第二轮 user
-> 第二轮 assistant
```

不能把“单次 ReAct 工具轨迹”和“跨轮会话历史”混为一谈。Day 4 会先明确保存边界，再实现长度控制。

## 4. 第一条原则

历史属于一个 Agent 实例，而不是 `run()` 的局部变量。因此需要保存在：

```python
self.history
```

而不是每次只创建一个新的局部 `messages`。

## 5. 初始化历史

在 `ReActAgent.__init__()` 中：

```python
self.history: list[Message] = []
```

历史属于具体 Agent 实例。已验证两个 `ReActAgent` 的 `history` 是不同列表，修改其中一个不会影响另一个。

## 6. 新一轮读取旧历史

本轮工作消息由旧历史和新用户消息组成：

```python
messages: list[Message] = [
    *self.history,
    Message.user(user_input),
]
```

这里创建新列表，而不是让 `messages` 和 `self.history` 指向同一个列表。这样本轮工具调用和中间结果不会在运行尚未完成时直接污染永久历史。

已验证 LLM 收到的顺序为：旧 user、旧 assistant、新 user；本轮结束前 `self.history` 保持不变。

## 7. 保存完成的对话轮次

当模型不再请求工具并产生最终回答时，保存本轮用户消息和最终 assistant 回答：

```python
self.history.extend([
    Message.user(user_input),
    Message.assistant(final_answer),
])
```

第一版跨轮历史只保存用户可见的问答，不保存内部 `assistant(tool_calls)` 和 `tool` 执行轨迹。这样历史更短，也不会因长度裁剪破坏工具调用配对。

已验证连续两次 `run()` 后，历史顺序为：

```text
第一轮 user
第一轮 assistant
第二轮 user
第二轮 assistant
```

## 8. 清空历史

```python
def clear_history(self) -> None:
    self.history.clear()
```

`clear()` 清空原列表对象，因此外部若持有该列表引用，也会观察到历史已被清空。重复调用不会报错。

## 9. 历史轮数配置

`ReActAgent.__init__()` 增加：

```python
max_history_turns: int = 10
```

并要求该值大于等于 1。一轮历史包含一条 user 和一条最终 assistant，因此 10 轮对应最多 20 条消息。按轮次限制可以避免裁剪后留下不完整的 user/assistant 配对。

## 10. 裁剪历史

```python
def _trim_history(self) -> None:
    max_messages = self.max_history_turns * 2

    if len(self.history) > max_messages:
        del self.history[:-max_messages]
```

方法删除超出限制的最旧消息，保留最新的完整轮次。使用 `del` 修改原列表对象，不替换 `history` 引用。

已验证四轮历史在限制为两轮时，最终只保留第 3、4 轮；重复裁剪不会继续删除。

`_trim_history()` 应在当前轮保存完成后、返回答案前调用：

```python
self.history.extend([
    Message.user(user_input),
    Message.assistant(final_answer),
])
self._trim_history()
return final_answer
```

裁剪发生在一轮回答完成之后。以最多保留两轮为例：第 3 次调用模型时，模型仍能看到第 1、2 轮和当前问题；第 3 轮完成并写入历史后，才删除最旧的第 1 轮，最终保留第 2、3 轮。

已用连续三次 `run()` 验证自动裁剪生效，且始终保留完整的 user/assistant 配对。

## 11. 正式验收

Day 4 的正式测试覆盖：

- 下一次 `run()` 能收到上一轮上下文。
- 工具调用完成后，长期历史只保存用户可见的 user/assistant 消息。
- 超过轮数上限时，按完整轮次保留最新历史。
- `clear_history()` 清空内容但不替换列表对象。
- 不同 Agent 实例之间不会共享历史。
- `max_history_turns` 小于 1 时抛出配置错误。

验收结果：`test_react_agent.py` 共 28 项通过；全项目共 109 项测试通过。

## 12. 学习问答

### 12.1 为什么检查 `max_history_turns < 1`？

```python
if max_history_turns < 1:
    raise ValueError("max_history_turns 必须大于等于 1")
```

这里检查的是调用者传入的配置，不是在检查历史有没有成功保存。

`max_history_turns` 表示“最多保留多少轮历史”。例如传入 `2`，最多保留两组 user/assistant；传入 `0` 或负数就无法表示正常的保留轮数，因此在创建 Agent 时立即抛出 `ValueError`。

刚创建 Agent 时 `history == []` 是正常状态，并不代表保存失败。只有成功完成一次 `run()` 后，才会把这一轮加入历史。

### 12.2 `_trim_history()` 在做什么？

```python
def _trim_history(self) -> None:
    max_messages = self.max_history_turns * 2

    if len(self.history) > max_messages:
        del self.history[:-max_messages]
```

这个方法负责在历史超过上限时，删除最旧的消息，只保留最新的完整轮次。

一轮包含两条消息：一条 user 和一条 assistant，所以允许保留的消息数是：

```python
max_messages = max_history_turns * 2
```

例如 `max_history_turns = 2`，则 `max_messages = 4`。如果当前有三轮共六条消息：

```text
索引 0：user 问题1
索引 1：assistant 回答1
索引 2：user 问题2
索引 3：assistant 回答2
索引 4：user 问题3
索引 5：assistant 回答3
```

此时：

```python
del self.history[:-4]
```

`self.history[:-4]` 选中“倒数四条之前的所有消息”，也就是索引 0、1。`del` 将它们从原列表删除，最后留下问题2、回答2、问题3、回答3。

如果历史没有超过四条，`if` 条件不成立，什么都不删除。

## 13. 面试重点

历史记录是 Agent 面试的常见问题，因为它不只是“把消息放进列表”，还涉及状态边界、上下文窗口、费用、消息协议和并发安全。

### 13.1 如何区分工作消息和长期历史？

本项目把两者分开：

- `messages` 是单次 `run()` 的工作上下文，包含本轮工具调用和工具结果。
- `self.history` 是跨多次 `run()` 的对话历史，只保存用户问题和最终回答。

这样可以避免长期历史被内部工具轨迹撑大，也避免裁剪时破坏 assistant tool call 与 tool result 的配对关系。

### 13.2 为什么要限制历史长度？

模型上下文窗口有限。历史无限增长会增加 token 消耗、延迟和费用，最终还可能超过模型的上下文限制。因此本项目通过 `max_history_turns` 保留最近若干完整轮次。

### 13.3 为什么按轮裁剪，而不是随便删除若干消息？

一轮由 user 和最终 assistant 两条消息组成。按完整轮次裁剪可以避免只留下一个问题或一个回答。若长期历史包含工具消息，还必须保证 assistant(tool_calls) 和对应 tool 消息一起保留或一起删除。

### 13.4 当前方案有什么局限？

- 只按轮数限制，没有按真实 token 数限制。
- 旧消息被直接删除，没有先做摘要。
- 历史只存在内存中，进程结束后会丢失。
- 同一个 Agent 实例不适合直接服务多个用户，否则历史可能串话。
- 同一实例被并发调用时，还需要锁或独立会话状态来避免写入顺序混乱。

这些不是当前 Day 4 的错误，而是简单版本为后续记忆、持久化和会话隔离留下的升级方向。

### 13.5 项目面试回答示例

> 我在 ReActAgent 中区分了单次运行的工作消息和跨轮对话历史。工作消息包含工具调用轨迹，长期历史只保存用户输入和最终回答。每轮开始时复制历史并加入当前问题；成功得到最终回答后，再将完整问答写入历史。为了控制上下文长度，我按完整对话轮次保留最近 N 轮，避免切断 user/assistant 配对。目前是内存和轮数限制版本，后续可以升级为按 token 裁剪、摘要压缩、数据库持久化以及按 session_id 隔离。

### 13.6 完整项目一定需要数据库持久化吗？

取决于项目定位：

- 教学项目、命令行演示或单次运行工具：内存历史可以构成完整闭环。
- 多用户 Web 应用、需要重启恢复或长期会话的产品：数据库持久化非常重要。

当前 MiniAgent 实现的是内存级短期会话历史。程序退出、Agent 实例被销毁或服务重启后，历史都会丢失；也没有通过 `session_id` 隔离和恢复不同会话，因此不能称为已经具备数据库持久化。

作为求职项目，可以先保证 Agent、工具、MCP、多 Agent 和内存历史的核心链路正确，再增加一个轻量的持久化层。适合的最小升级是 SQLite：使用 `session_id` 标识会话，将 `role`、`content` 和 `created_at` 写入消息表，并在每次运行前读取对应会话的最近历史。之后若需要部署为多人服务，再考虑 PostgreSQL、并发事务和数据清理策略。

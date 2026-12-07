"""ReAct Agent：从零实现的「推理 + 行动」循环。

这是整个项目的核心，也是面试必问的部分。

循环伪代码：

    messages = [Message.user(用户输入)]
    for step in range(max_steps):
        resp = 调模型(messages, tools=registry.to_openai_schemas())
        if 模型没有要工具:
            return 模型回答                       # ← 结束
        for tc in resp.tool_calls:
            执行工具 → 回喂结果
        # 回到循环顶部

关键设计决策（面试可讲）：

1. **必须回填 assistant 消息**
   模型要求调工具时，content 是空字符串。很多人看到空就 continue，
   结果忘了 append assistant(tool_calls) → 下一次请求直接 400。
   这是 Agent 循环最经典的坑。

2. **一条 assistant + N 条 tool**
   模型一次可以要求调多个工具。assistant 只有一条（含全部 tool_calls），
   tool 消息有 N 条（每个调用一条）。

3. **max_steps 必须有**
   模型会陷入「调工具 → 看结果 → 又调同一个工具」的死循环。
   没有硬上限会持续烧 token。

4. **工具失败也回喂**
   registry.execute 不抛异常，返回 ToolResult(is_error=True)。
   错误对模型是有效信息（"参数名写错了"），回喂给它往往能自己纠正。
"""

from collections.abc import Callable
import logging
from time import perf_counter
from typing import Any
from miniagent.core.llm import LLMClient 
from miniagent.core.message import Message, ToolCall
from miniagent.core.trace import AgentTrace, ToolCallTrace
from miniagent.tools.registry import ToolRegistry

# 事件类型 + 事件数据；由 CLI 等调用方决定如何显示。
ToolEventCallback = Callable[[str, dict[str, Any]], None]

# 轨迹日志：只记录轮次、工具名、耗时、状态和错误，不记录配置或 API Key。
logger = logging.getLogger("miniagent.agent")


class ReActAgent:
    """ReAct 循环 Agent。

    Examples:
        >>> agent = ReActAgent(llm=llm, registry=registry, max_steps=10)
        >>> print(await agent.run("北京天气怎么样？"))
    """

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        max_steps: int = 10,
        temperature: float = 0.0,
        max_history_turns: int = 10,
        on_tool_event: ToolEventCallback | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.max_steps = max_steps
        self.temperature = temperature
        self.on_tool_event = on_tool_event
        if max_history_turns < 1:
            raise ValueError("max_history_turns 必须大于等于 1")
        self.max_history_turns = max_history_turns
        self.history: list[Message] = []
        # 最近一次 run 的结构化轨迹，供日志/调试/评测读。
        self.last_trace = AgentTrace()

    #这个函数的作用是：历史消息太长时，删除最旧的轮次
    def _trim_history(self) -> None:
        #为什么要*2：因为每个轮次包含一个用户消息和一个助手消息
        max_messages = self.max_history_turns * 2

        if len(self.history) > max_messages:
            del self.history[:-max_messages]

    async def run(self, user_input: str) -> str:
        """跑 ReAct 循环，返回最终答案。

        Args:
            user_input: 用户输入文本。

        Returns:
            模型的最终回答。达到 max_steps 时返回提示文案。
        """
        # ① 构造初始消息
        trace = AgentTrace()
        self.last_trace = trace
        messages: list[Message] = [
            # 将历史消息添加到消息列表中
            *self.history,
            Message.user(user_input)
            ]

        for step in range(1, self.max_steps + 1):
            trace.rounds = step
            # ② 调模型（把消息和工具清单一起发过去）
            response = await self.llm.complete(
                messages,
                tools=self.registry.to_openai_schemas(),
                temperature=self.temperature,
            )
            logger.info(
                "round %d: content=%s, tool_calls=%d",
                step,
                bool(response.content),
                len(response.tool_calls),
            )

            # ③ 模型没有要求调工具 → 这是最终答案
            if not response.tool_calls:
                final_answer = response.content

                self.history.extend([
                    #这是添加新的用户消息和助手消息到历史消息列表中
                    Message.user(user_input),
                    Message.assistant(final_answer),
                ])
                self._trim_history()
                logger.info("done after %d round(s)", step)
                return final_answer

            # ④ 模型要求调工具 → 解析成自己的对象
            tool_calls=response.tool_calls

            # ⑤ 先回填【一条】assistant 消息（含全部 tool_calls）
            #    ★ 这一步最容易漏！content 可能是空字符串，但消息必须加
            messages.append(Message.assistant(response.content or "", tool_calls))

            # ⑥ 逐个执行工具，每个结果回喂成一条 tool 消息
            for tc in tool_calls:
                started_at = perf_counter()
                if self.on_tool_event:
                    self.on_tool_event("start", {"name": tc.name})

                result = await self.registry.execute(tc.name, tc.arguments)
                elapsed = perf_counter() - started_at

                if result.is_error:
                    status = "error"
                elif result.error_type == "empty":
                    status = "empty"
                else:
                    status = "ok"
                trace.tool_calls.append(
                    ToolCallTrace(
                        step=step,
                        name=tc.name,
                        elapsed_seconds=elapsed,
                        status=status,
                        error_type=result.error_type,
                        error=result.content[:200] if result.is_error else None,
                    )
                )
                if status == "error":
                    logger.warning(
                        "tool %s failed after %.2fs (%s): %s",
                        tc.name,
                        elapsed,
                        result.error_type,
                        result.content[:200],
                    )
                else:
                    logger.info("tool %s %s in %.2fs", tc.name, status, elapsed)

                if self.on_tool_event:
                    self.on_tool_event(
                        "error" if result.is_error else "success",
                        {
                            "name": tc.name,
                            "elapsed_seconds": elapsed,
                            "content": result.content,
                        },
                    )

                messages.append(Message.tool_result(tc.id, result.content))


            # ⑦ 回到循环顶部，带着工具结果再问一次模型

        # ⑧ 用满 max_steps 还没得出答案
        logger.warning("stopped: reached max_steps=%d", self.max_steps)
        return (
            f"已达到最大推理轮数（{self.max_steps}），未能得出结论。"
            "请换一种问法，或调大 max_steps。"
        )

    def clear_history(self) -> None:
        self.history.clear()

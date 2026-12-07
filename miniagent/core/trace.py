"""Agent 调用的结构化轨迹。

只记录轮次、工具名、耗时、状态和失败分类；
不记录模型请求体、配置对象，也不读取任何 API Key。
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ToolCallTrace:
    """一次工具调用的记录。"""

    step: int
    name: str
    elapsed_seconds: float
    status: str  # "ok" | "error" | "empty"
    error_type: str | None = None
    error: str | None = None


@dataclass
class AgentTrace:
    """一次 Agent.run 的完整记录。"""

    rounds: int = 0
    tool_calls: list[ToolCallTrace] = field(default_factory=list)

    @property
    def errors(self) -> list[ToolCallTrace]:
        return [call for call in self.tool_calls if call.status == "error"]

    @property
    def total_elapsed_seconds(self) -> float:
        return sum(call.elapsed_seconds for call in self.tool_calls)

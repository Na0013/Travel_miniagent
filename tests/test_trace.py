"""Agent 结构化轨迹与日志的测试。

验证：轨迹记录轮次/工具/耗时/状态/失败分类；日志不含 API Key。
"""

import asyncio
import logging

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.llm import LLMResponse
from miniagent.core.message import ToolCall
from miniagent.core.trace import AgentTrace
from miniagent.tools.base import DEFAULT_TOOL_TIMEOUT, tool
from miniagent.tools.registry import ToolRegistry


@tool
def ok_tool(city: str) -> str:
    """成功的工具。

    Args:
        city: 城市名
    """
    return f"{city}：晴，25℃"


@tool
async def slow_tool(seconds: float = 0.2) -> str:
    """会超时的异步工具。

    Args:
        seconds: 睡眠秒数
    """
    await asyncio.sleep(seconds)
    return "done"


@tool
def fail_tool() -> str:
    """总是失败的工具。"""
    raise RuntimeError("坏了")


class ScriptedLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls += 1
        if not self._responses:
            raise AssertionError("脚本用尽")
        return self._responses.pop(0)


def tool_call(call_id: str, name: str, arguments: dict) -> LLMResponse:
    return LLMResponse(
        tool_calls=[ToolCall(name=name, arguments=arguments, id=call_id)]
    )


def final(text: str) -> LLMResponse:
    return LLMResponse(content=text)


def make_agent(responses, *tools) -> ReActAgent:
    registry = ToolRegistry()
    for item in tools:
        registry.register(item)
    return ReActAgent(ScriptedLLM(responses), registry=registry)


def test_trace_records_successful_tool_call():
    agent = make_agent(
        [tool_call("c1", "ok_tool", {"city": "北京"}), final("完成")],
        ok_tool,
    )

    answer = asyncio.run(agent.run("北京天气"))

    assert answer == "完成"
    trace = agent.last_trace
    assert isinstance(trace, AgentTrace)
    assert trace.rounds == 2
    assert len(trace.tool_calls) == 1
    call = trace.tool_calls[0]
    assert call.step == 1
    assert call.name == "ok_tool"
    assert call.status == "ok"
    assert call.error_type is None
    assert call.elapsed_seconds >= 0
    assert trace.errors == []


def test_trace_records_tool_failure():
    agent = make_agent([tool_call("c1", "fail_tool", {}), final("完成")], fail_tool)

    asyncio.run(agent.run("随便"))

    call = agent.last_trace.tool_calls[0]
    assert call.status == "error"
    assert call.error_type == "exception"
    assert "坏了" in call.error
    assert agent.last_trace.errors == [call]


def test_trace_records_timeout():
    slow_tool.timeout = 0.01
    try:
        agent = make_agent([tool_call("c1", "slow_tool", {}), final("完成")], slow_tool)
        asyncio.run(agent.run("随便"))
    finally:
        slow_tool.timeout = DEFAULT_TOOL_TIMEOUT

    call = agent.last_trace.tool_calls[0]
    assert call.status == "error"
    assert call.error_type == "timeout"


def test_logs_contain_tool_info_but_not_api_key(monkeypatch, caplog):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-super-secret-value")
    caplog.set_level(logging.INFO, logger="miniagent.agent")

    agent = make_agent(
        [tool_call("c1", "ok_tool", {"city": "北京"}), final("完成")],
        ok_tool,
    )
    asyncio.run(agent.run("北京天气"))

    assert "ok_tool" in caplog.text
    assert "round 1" in caplog.text
    assert "sk-super-secret-value" not in caplog.text
    assert "DEEPSEEK_API_KEY" not in caplog.text


def test_tool_failure_is_logged_as_warning(caplog):
    caplog.set_level(logging.WARNING, logger="miniagent.agent")
    agent = make_agent([tool_call("c1", "fail_tool", {}), final("完成")], fail_tool)

    asyncio.run(agent.run("随便"))

    assert "fail_tool" in caplog.text
    assert "exception" in caplog.text

"""多 Agent 调度层的单元测试。"""

import asyncio

import pytest

from miniagent.agents.orchestrator import AgentTool, Orchestrator
from miniagent.core.llm import LLMResponse
from miniagent.core.message import ToolCall
from miniagent.tools.base import ToolResult


class FakeSpecialist:
    def __init__(self, *, result="专业结果", error=None):
        self.result = result
        self.error = error
        self.tasks = []

    async def run(self, task: str) -> str:
        self.tasks.append(task)
        if self.error is not None:
            raise self.error
        return self.result


class DelegatingLLM:
    """第一轮委托专业 Agent，第二轮生成最终回答。"""

    def __init__(self):
        self.calls = 0

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls += 1

        if self.calls == 1:
            assert tools[0]["function"]["name"] == "ask_weather_agent"
            return LLMResponse(
                tool_calls=[
                    ToolCall(
                        name="ask_weather_agent",
                        arguments={"task": "查询北京未来三天天气"},
                        id="call_weather_1",
                    )
                ]
            )

        assert messages[-1].role == "tool"
        assert "适合出行" in messages[-1].content
        return LLMResponse(content="北京未来三天天气晴朗，可以安排户外行程。")


def make_agent_tool(agent=None):
    return AgentTool(
        "ask_weather_agent",
        "负责天气查询和天气建议",
        agent or FakeSpecialist(),
    )


class TestAgentTool:
    def test_schema_describes_required_task(self):
        schema = make_agent_tool().to_openai_schema()
        function = schema["function"]

        assert function["name"] == "ask_weather_agent"
        assert function["parameters"]["properties"]["task"]["type"] == "string"
        assert function["parameters"]["required"] == ["task"]

    def test_execute_delegates_task(self):
        specialist = FakeSpecialist(result="天气晴朗")
        tool = make_agent_tool(specialist)

        result = asyncio.run(tool.execute(task="查询北京天气"))

        assert result == ToolResult(content="天气晴朗", is_error=False)
        assert specialist.tasks == ["查询北京天气"]

    def test_missing_task_returns_error(self):
        result = asyncio.run(make_agent_tool().execute())

        assert result.is_error is True

    def test_specialist_exception_returns_error(self):
        specialist = FakeSpecialist(error=RuntimeError("专业模型不可用"))

        result = asyncio.run(make_agent_tool(specialist).execute(task="查询天气"))

        assert result.is_error is True
        assert "专业模型不可用" in result.content


class TestOrchestrator:
    def test_registers_specialists_and_preserves_max_steps(self):
        tool = make_agent_tool()
        orchestrator = Orchestrator(DelegatingLLM(), [tool], max_steps=6)

        assert orchestrator.registry.get("ask_weather_agent") is tool
        assert orchestrator.supervisor.registry is orchestrator.registry
        assert orchestrator.supervisor.max_steps == 6

    def test_duplicate_specialist_name_is_rejected(self):
        tool = make_agent_tool()

        with pytest.raises(ValueError):
            Orchestrator(DelegatingLLM(), [tool, tool])

    def test_run_completes_full_delegation_loop(self):
        specialist = FakeSpecialist(result="北京未来三天晴，适合出行")
        orchestrator = Orchestrator(
            llm=DelegatingLLM(),
            specialists=[make_agent_tool(specialist)],
            max_steps=3,
        )

        result = asyncio.run(
            orchestrator.run("帮我判断北京未来三天是否适合出游")
        )

        assert specialist.tasks == ["查询北京未来三天天气"]
        assert result == "北京未来三天天气晴朗，可以安排户外行程。"

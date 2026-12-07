"""旅行规划示例的应用层交互测试。"""

import asyncio

from examples.travel_planner import build_task, chat, export_plan
from miniagent.core.llm import LLMResponse
from miniagent.tools.base import Tool
from miniagent.travel_app import build_travel_orchestrator


class FakeMemory:
    def __init__(self):
        self.data = {}

    def set(self, key, value):
        self.data[key] = value

    def delete(self, key):
        if key not in self.data:
            return False
        del self.data[key]
        return True


class FakeAgent:
    def __init__(self):
        self.clear_count = 0

    def clear_history(self):
        self.clear_count += 1


class FakeOrchestrator:
    def __init__(self):
        self.supervisor = FakeAgent()
        self.specialists = [FakeAgent(), FakeAgent()]
        self.registry = self
        self.tasks = []

    def tools(self):
        return [type("Specialist", (), {"agent": agent})() for agent in self.specialists]

    async def run(self, task):
        self.tasks.append(task)
        return "行程已生成"


class FakeAsyncLLM:
    def __init__(self, response):
        self.response = response
        self.prompts = []

    async def complete(self, messages, *, temperature=0.0):
        self.prompts.append(messages[0].content)
        return LLMResponse(content=self.response)


def test_build_travel_orchestrator_separates_specialist_tools():
    def fake_map(city: str) -> str:
        return city

    orchestrator = build_travel_orchestrator(FakeAsyncLLM(""), [Tool(fake_map)])

    assert orchestrator.registry.names() == [
        "lookup_travel_docs",
        "map_research",
        "plan_itinerary",
    ]
    map_agent = orchestrator.registry.get("map_research").agent
    knowledge_agent = orchestrator.registry.get("lookup_travel_docs").agent
    planner_agent = orchestrator.registry.get("plan_itinerary").agent
    assert map_agent.registry.names() == ["fake_map"]
    assert knowledge_agent.registry.names() == ["search_travel_knowledge"]
    assert planner_agent.registry.names() == []


def test_build_task_includes_user_request_and_saved_preferences():
    memory = FakeMemory()
    memory.set("travel_style", "轻松")

    task = build_task("规划北京三日游", memory)

    assert "规划北京三日游" in task
    assert '"travel_style": "轻松"' in task
    assert "lookup_travel_docs" in task
    assert "map_research" in task
    assert "plan_itinerary" in task
    assert "资料未覆盖" in task
    assert "未返回的开放时间、票价" in task
    assert "未提供出行日期" in task
    assert "闭馆日" in task


def test_chat_saves_preferences_and_keeps_follow_up_context(monkeypatch, capsys):
    inputs = iter([
        "/remember travel_style=轻松",
        "规划北京三日游",
        "第二天能晚点出发吗？",
        "/clear",
        "/memory",
        "/exit",
    ])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()
    memory = FakeMemory()

    asyncio.run(chat(orchestrator, memory))

    assert len(orchestrator.tasks) == 2
    assert all('"travel_style": "轻松"' in task for task in orchestrator.tasks)
    assert "第二天能晚点出发吗？" in orchestrator.tasks[1]
    assert orchestrator.supervisor.clear_count == 2
    assert [agent.clear_count for agent in orchestrator.specialists] == [2, 2]
    assert memory.data == {"travel_style": "轻松"}
    assert "行程已生成" in capsys.readouterr().out


def test_forget_removes_preference_from_next_task_and_clears_history(monkeypatch):
    inputs = iter([
        "/remember travel_style=轻松",
        "规划北京一日游",
        "/forget travel_style",
        "现在规划上海一日游",
        "/exit",
    ])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()
    memory = FakeMemory()

    asyncio.run(chat(orchestrator, memory))

    assert '"travel_style": "轻松"' in orchestrator.tasks[0]
    assert "已保存的旅行偏好：{}" in orchestrator.tasks[1]
    assert orchestrator.supervisor.clear_count == 2
    assert [agent.clear_count for agent in orchestrator.specialists] == [2, 2]
    assert memory.data == {}


def test_export_plan_produces_valid_structured_itinerary():
    llm = FakeAsyncLLM(
        '{"destination":"北京","days":1,"itinerary":[{"day":1,"theme":"故宫"}]}'
    )

    plan = asyncio.run(export_plan(llm, "规划北京一日游", "上午游览故宫"))

    assert plan.destination == "北京"
    assert plan.itinerary[0].theme == "故宫"
    assert "JSON Schema" in llm.prompts[0]
    assert "上午游览故宫" in llm.prompts[0]
    assert "ticket_price" not in plan.model_dump_json(exclude_unset=True)


def test_json_command_exports_last_answer(monkeypatch, capsys):
    inputs = iter(["规划北京一日游", "/json", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()
    orchestrator.supervisor.llm = FakeAsyncLLM(
        '{"destination":"北京","days":1,"itinerary":[{"day":1}]}'
    )

    asyncio.run(chat(orchestrator, FakeMemory()))

    output = capsys.readouterr().out
    assert '"destination": "北京"' in output
    assert len(orchestrator.supervisor.llm.prompts) == 1


def test_json_command_requires_a_previous_answer(monkeypatch, capsys):
    inputs = iter(["/json", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()

    asyncio.run(chat(orchestrator, FakeMemory()))

    assert "还没有可导出的行程" in capsys.readouterr().out
    assert orchestrator.tasks == []

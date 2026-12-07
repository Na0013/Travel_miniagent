import asyncio
import json

from miniagent import cli


def test_cli_connects_tools_runs_chat_and_closes_client(monkeypatch, workdir):
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("AMAP_API_KEY", "test-key")
    inputs = iter(["/remember travel_style=轻松", "规划北京一日游", "/exit"])
    monkeypatch.setattr(cli.Prompt, "ask", lambda *args, **kwargs: next(inputs))

    llm = object()
    monkeypatch.setattr(cli.LLMConfig, "load", lambda: object())
    monkeypatch.setattr(cli, "LLMClient", lambda config: llm)

    class FakeClient:
        active = False

        async def __aenter__(self):
            self.active = True
            return self

        async def __aexit__(self, *args):
            self.active = False

    client = FakeClient()
    monkeypatch.setattr(cli, "Client", lambda server: client)

    async def fake_load_mcp_tools(active_client):
        assert active_client is client
        assert client.active
        return ["fake-map-tool"]

    monkeypatch.setattr(cli, "load_mcp_tools", fake_load_mcp_tools)

    class FakeAgent:
        def clear_history(self):
            pass

    class FakeOrchestrator:
        def __init__(self):
            self.supervisor = FakeAgent()
            self.registry = self
            self.tasks = []

        def tools(self):
            return []

        async def run(self, task):
            assert client.active
            self.tasks.append(task)
            return "行程已生成"

    orchestrator = FakeOrchestrator()

    def fake_build(llm_arg, tools, *, on_tool_event=None):
        assert llm_arg is llm
        assert tools == ["fake-map-tool"]
        assert callable(on_tool_event)
        return orchestrator

    monkeypatch.setattr(cli, "build_travel_orchestrator", fake_build)

    asyncio.run(cli.run_cli())

    assert len(orchestrator.tasks) == 1
    assert '"travel_style": "轻松"' in orchestrator.tasks[0]
    assert json.loads(
        (workdir / "data" / "travel_memory.json").read_text(encoding="utf-8")
    ) == {"travel_style": "轻松"}
    assert not client.active

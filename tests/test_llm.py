"""LLMClient 与底层 OpenAI 兼容 SDK 之间的参数契约测试。"""

import asyncio
from types import SimpleNamespace

from miniagent.core.llm import LLMClient
from miniagent.core.config import LLMConfig
from miniagent.core.message import Message


class FakeCompletions:
    def __init__(self):
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        message = SimpleNamespace(content="完成", tool_calls=[])
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_temperature_is_forwarded_to_sdk():
    completions = FakeCompletions()
    client = object.__new__(LLMClient)
    client.config = SimpleNamespace(model="test-model")
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )

    response = asyncio.run(
        client.complete([Message.user("你好")], temperature=0.35)
    )

    assert completions.kwargs["temperature"] == 0.35
    assert response.content == "完成"


def test_connection_settings_are_forwarded_to_sdk(monkeypatch):
    captured = {}

    def fake_async_openai(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("miniagent.core.llm.AsyncOpenAI", fake_async_openai)
    config = LLMConfig(
        api_key="test-key",
        base_url="https://example.test",
        model="test-model",
        timeout=12.5,
        max_retries=1,
    )

    LLMClient(config)

    assert captured["timeout"] == 12.5
    assert captured["max_retries"] == 1

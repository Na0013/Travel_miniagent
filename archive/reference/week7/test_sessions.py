"""SQLite 会话存储与 /new、/switch、重启恢复的测试。"""

import asyncio

from miniagent.core.message import Message, ToolCall
from miniagent.memory import SessionStore
from miniagent.travel_app import chat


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


class FakeSupervisor:
    def __init__(self):
        self.history = []
        self.llm = None
        self.clear_count = 0

    def clear_history(self):
        self.history.clear()
        self.clear_count += 1

    async def run(self, task):
        self.history.extend([Message.user(task), Message.assistant(f"答：{task}")])
        return f"答：{task}"


class FakeOrchestrator:
    def __init__(self):
        self.supervisor = FakeSupervisor()
        self.registry = self
        self.tasks = []

    def tools(self):
        return []

    async def run(self, task):
        self.tasks.append(task)
        return await self.supervisor.run(task)


def test_store_roundtrip_and_persistence(workdir):
    path = workdir / "sessions.db"
    store = SessionStore(path)
    session_id = store.create("北京")
    store.replace_messages(
        session_id,
        [Message.user("你好"), Message.assistant("你好，有什么可以帮你？")],
    )

    reopened = SessionStore(path)
    messages = reopened.messages(session_id)

    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[1].content == "你好，有什么可以帮你？"


def test_store_tool_calls_roundtrip(workdir):
    store = SessionStore(workdir / "sessions.db")
    session_id = store.create()
    call = ToolCall(name="search", arguments={"q": "故宫"}, id="call_1")
    store.replace_messages(session_id, [Message.assistant("", [call])])

    message = store.messages(session_id)[0]

    assert message.tool_calls[0].name == "search"
    assert message.tool_calls[0].arguments == {"q": "故宫"}
    assert message.tool_calls[0].id == "call_1"


def test_list_sessions_has_counts_and_order(workdir):
    store = SessionStore(workdir / "sessions.db")
    first = store.create("第一个")
    second = store.create("第二个")
    store.replace_messages(first, [Message.user("a"), Message.assistant("b")])

    rows = store.list_sessions()

    assert {row["id"] for row in rows} == {first, second}
    counts = {row["id"]: row["message_count"] for row in rows}
    assert counts[first] == 2
    assert counts[second] == 0
    assert rows[0]["id"] == first  # 最近更新在前


def test_clear_and_delete(workdir):
    store = SessionStore(workdir / "sessions.db")
    session_id = store.create()
    store.replace_messages(session_id, [Message.user("hi")])

    store.clear(session_id)
    assert store.messages(session_id) == []

    assert store.delete(session_id) is True
    assert store.exists(session_id) is False


def test_chat_persists_turns_and_new_session_is_isolated(monkeypatch, workdir):
    inputs = iter(["北京一日游", "/new 上海", "上海一日游", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    store = SessionStore(workdir / "sessions.db")
    orchestrator = FakeOrchestrator()

    asyncio.run(chat(orchestrator, FakeMemory(), session_store=store))

    rows = store.list_sessions()
    assert len(rows) == 2
    assert all(row["message_count"] == 2 for row in rows)
    assert [row["title"] for row in rows][0] == "上海"  # 新建的会话最近


def test_chat_resumes_latest_session(monkeypatch, workdir):
    store = SessionStore(workdir / "sessions.db")
    session_id = store.create("旧会话")
    store.replace_messages(
        session_id, [Message.user("上一轮问题"), Message.assistant("上一轮答案")]
    )
    inputs = iter(["/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()

    asyncio.run(chat(orchestrator, FakeMemory(), session_store=store))

    assert [message.content for message in orchestrator.supervisor.history] == [
        "上一轮问题",
        "上一轮答案",
    ]


def test_chat_switch_loads_target_history(monkeypatch, workdir, capsys):
    store = SessionStore(workdir / "sessions.db")
    first = store.create("甲")
    store.replace_messages(first, [Message.user("甲的问题"), Message.assistant("甲的答案")])
    store.create("乙")
    inputs = iter([f"/switch {first}", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    orchestrator = FakeOrchestrator()

    asyncio.run(chat(orchestrator, FakeMemory(), session_store=store))

    assert [message.content for message in orchestrator.supervisor.history] == [
        "甲的问题",
        "甲的答案",
    ]
    assert f"已切换到会话：{first}" in capsys.readouterr().out

"""构建手册 15 的验收脚本 —— Week 7 多会话持久化。

用法（项目根目录、conda miniagent 环境）：
    python -X utf8 check_15_sessions.py

分两批：
  A. SessionStore 本体（10 项）
  B. 接入 travel_app.chat（4 项）
"""

import asyncio
import shutil
import time
from pathlib import Path

from miniagent.core.message import Message, ToolCall
from miniagent.memory.session_store import SessionStore
from miniagent.travel_app import chat

ROOT = Path(__file__).resolve().parent
TMP = ROOT / "_check15_tmp"
passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


def fresh_store(name):
    TMP.mkdir(parents=True, exist_ok=True)
    path = TMP / f"{name}.db"
    if path.exists():
        path.unlink()
    return SessionStore(path), path


# ---------------------------------------------------------------------------
print("=" * 60); print("A. SessionStore 本体"); print("=" * 60)

def t1():
    store, path = fresh_store("t1")
    assert path.exists(), "初始化后应该存在数据库文件"
check("初始化会创建数据库文件", t1)

def t2():
    store, _ = fresh_store("t2")
    session_id = store.create("北京")
    assert session_id, "create 应返回非空 ID"
    assert store.exists(session_id) is True
    assert store.exists("nope") is False
check("create / exists", t2)

def t3():
    store, _ = fresh_store("t3")
    sid = store.create()
    store.replace_messages(sid, [Message.user("你好"), Message.assistant("你好呀")])
    messages = store.messages(sid)
    assert [m.role for m in messages] == ["user", "assistant"], messages
    assert messages[1].content == "你好呀"
check("消息往返（role / content / 顺序）", t3)

def t4():
    store, _ = fresh_store("t4")
    sid = store.create()
    call = ToolCall(name="search", arguments={"q": "故宫"}, id="call_1")
    store.replace_messages(sid, [Message.assistant("", [call])])
    message = store.messages(sid)[0]
    assert message.tool_calls[0].name == "search"
    assert message.tool_calls[0].arguments == {"q": "故宫"}
    assert message.tool_calls[0].id == "call_1"
check("工具调用序列化/反序列化", t4)

def t5():
    store, path = fresh_store("t5")
    sid = store.create()
    store.replace_messages(sid, [Message.user("hi")])
    reopened = SessionStore(path)
    assert [m.content for m in reopened.messages(sid)] == ["hi"], "新实例应能读到旧数据"
check("跨实例持久化（模拟重启）", t5)

def t6():
    store, _ = fresh_store("t6")
    first = store.create("甲")
    second = store.create("乙")
    store.replace_messages(first, [Message.user("a"), Message.assistant("b")])
    rows = store.list_sessions()
    assert {row["id"] for row in rows} == {first, second}, rows
    counts = {row["id"]: row["message_count"] for row in rows}
    assert counts[first] == 2, counts
    assert counts[second] == 0, counts
    for key in ("title", "created_at", "updated_at"):
        assert key in rows[0], f"列表项缺少字段 {key}"
check("会话列表与消息数", t6)

def t7():
    store, _ = fresh_store("t7")
    first = store.create("甲")
    store.create("乙")
    time.sleep(1.05)                      # 跨秒，兼容秒级时间戳实现
    store.replace_messages(first, [Message.user("更新")])
    rows = store.list_sessions()
    assert rows[0]["id"] == first, "最近更新的会话应排第一"
check("列表按更新时间倒序", t7)

def t8():
    store, _ = fresh_store("t8")
    sid = store.create()
    store.replace_messages(sid, [Message.user("hi")])
    store.clear(sid)
    assert store.messages(sid) == [], "clear 后消息应为空"
    assert store.exists(sid) is True, "clear 不应删除会话本身"
check("clear 只清消息、保留会话", t8)

def t9():
    store, _ = fresh_store("t9")
    created = store.get_or_create()
    assert store.exists(created)
    assert store.get_or_create() == created, "已有会话时应复用最近的"
check("get_or_create 复用最近会话", t9)

def t10():
    store, _ = fresh_store("t10")
    sid = store.create()
    store.replace_messages(sid, [Message.user("第一次")])
    store.replace_messages(sid, [Message.user("第二次")])
    messages = store.messages(sid)
    assert [m.content for m in messages] == ["第二次"], "replace 应整体替换而不是追加"
check("replace_messages 是替换而非追加", t10)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("B. 接入 travel_app.chat"); print("=" * 60)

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

    def clear_history(self):
        self.history.clear()

    async def run(self, task):
        self.history.extend([Message.user(task), Message.assistant(f"答：{task}")])
        return f"答：{task}"


class FakeOrchestrator:
    def __init__(self):
        self.supervisor = FakeSupervisor()
        self.registry = self

    def tools(self):
        return []

    async def run(self, task):
        return await self.supervisor.run(task)


def run_chat(inputs, store, orchestrator):
    iterator = iter(inputs)

    def fake_input(_):
        return next(iterator)

    async def main():
        await chat(
            orchestrator,
            FakeMemory(),
            session_store=store,
            read_input=fake_input,
            write_output=lambda _: None,
        )

    asyncio.run(main())


def t11():
    store, _ = fresh_store("t11")
    sid = store.create("旧会话")
    store.replace_messages(sid, [Message.user("上一轮"), Message.assistant("上一答")])
    orchestrator = FakeOrchestrator()
    run_chat(["/exit"], store, orchestrator)
    assert [m.content for m in orchestrator.supervisor.history] == ["上一轮", "上一答"], \
        orchestrator.supervisor.history
check("启动时恢复最近会话", t11)

def t12():
    store, _ = fresh_store("t12")
    orchestrator = FakeOrchestrator()
    run_chat(["北京一日游", "/exit"], store, orchestrator)
    sid = store.list_sessions()[0]["id"]
    assert len(store.messages(sid)) == 2, store.messages(sid)
check("每轮回答后写入会话", t12)

def t13():
    store, _ = fresh_store("t13")
    orchestrator = FakeOrchestrator()
    run_chat(["北京", "/new 上海", "上海", "/exit"], store, orchestrator)
    rows = store.list_sessions()
    assert len(rows) == 2, rows
    assert all(row["message_count"] == 2 for row in rows), rows
check("/new 新建会话且互不串线", t13)

def t14():
    store, _ = fresh_store("t14")
    target = store.create("目标")
    store.replace_messages(target, [Message.user("甲的提问"), Message.assistant("甲的回答")])
    store.create("其他")
    orchestrator = FakeOrchestrator()
    run_chat([f"/switch {target}", "/exit"], store, orchestrator)
    assert [m.content for m in orchestrator.supervisor.history] == ["甲的提问", "甲的回答"], \
        orchestrator.supervisor.history
check("/switch 恢复指定会话", t14)


# ---------------------------------------------------------------------------
print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    print()
    print("失败项:")
    for name, error in failed:
        print(f"  ❌ {name}")
        print(f"     {error}")
else:
    print(f"✅ 全部通过 ({passed}/{passed})")
print("=" * 60)

shutil.rmtree(TMP, ignore_errors=True)

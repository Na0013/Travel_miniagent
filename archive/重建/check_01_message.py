"""构建手册 01 的验收脚本 —— core/message.py"""

import json

from miniagent.core.message import Message, ToolCall

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  OK   {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  FAIL {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  FAIL {name}: {type(e).__name__}: {e}")


print("=" * 60)
print("ToolCall")
print("=" * 60)


def t1():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    d = tc.to_openai_dict()
    assert d["id"] == "call_1", d
    assert d["type"] == "function", d
    assert d["function"]["name"] == "get_weather", d
check("to_openai_dict 结构正确", t1)


def t2():
    tc = ToolCall(name="f", arguments={"city": "北京"}, id="x")
    d = tc.to_openai_dict()
    assert isinstance(d["function"]["arguments"], str), \
        f"arguments 应该是字符串,实际是 {type(d['function']['arguments'])}"
check("arguments 出对象时是字符串", t2)


def t3():
    tc = ToolCall(name="f", arguments={"city": "北京"}, id="x")
    d = tc.to_openai_dict()
    assert "北京" in d["function"]["arguments"], \
        f"中文被转义了: {d['function']['arguments']}"
check("中文不被转义(ensure_ascii=False)", t3)


def t4():
    payload = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "get_weather", "arguments": '{"city": "北京"}'},
    }
    tc = ToolCall.from_openai_dict(payload)
    assert tc.name == "get_weather", tc
    assert tc.id == "call_1", tc
    assert isinstance(tc.arguments, dict), \
        f"arguments 应该是 dict,实际是 {type(tc.arguments)}"
    assert tc.arguments == {"city": "北京"}, tc
check("from_openai_dict 把字符串解析成 dict", t4)


def t5():
    original = ToolCall(name="f", arguments={"a": 1}, id="x")
    restored = ToolCall.from_openai_dict(original.to_openai_dict())
    assert restored.name == original.name
    assert restored.arguments == original.arguments
    assert restored.id == original.id
check("往返转换数据不变", t5)


print()
print("=" * 60)
print("Message")
print("=" * 60)


def t6():
    d = Message.user("你好").to_openai_dict()
    assert d == {"role": "user", "content": "你好"}, d
check("user 消息不含 tool_calls 键", t6)


def t7():
    d = Message.tool_result("call_1", "晴").to_openai_dict()
    assert d["role"] == "tool", d
    assert d["tool_call_id"] == "call_1", d
    assert d["content"] == "晴", d
check("tool 消息带 tool_call_id", t7)


def t8():
    d = Message.user("你好").to_openai_dict()
    assert "tool_call_id" not in d, d
check("非 tool 消息不带 tool_call_id", t8)


def t9():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    d = Message.assistant("", [tc]).to_openai_dict()
    assert d["role"] == "assistant", d
    assert d["content"] == "", d
    assert len(d["tool_calls"]) == 1, d
    assert d["tool_calls"][0]["id"] == "call_1", d
check("assistant 带一个工具调用", t9)


def t10():
    tc1 = ToolCall(name="a", arguments={}, id="c1")
    tc2 = ToolCall(name="b", arguments={}, id="c2")
    d = Message.assistant("", [tc1, tc2]).to_openai_dict()
    assert len(d["tool_calls"]) == 2, \
        f"★ 一条 assistant 消息应该能装多个 tool_calls,实际 {len(d['tool_calls'])}"
check("★ assistant 一条消息装多个调用", t10)


def t11():
    m = Message.assistant("你好")
    assert m.tool_calls == [], f"应该是空列表,实际 {m.tool_calls!r}"
    assert m.tool_calls is not None
check("★ 不传 tool_calls 时是空列表不是 None", t11)


def t12():
    d = Message.assistant("你好").to_openai_dict()
    assert "tool_calls" not in d, f"空列表不该输出该键: {d}"
check("★ 空 tool_calls 不输出该键", t12)


def t13():
    tc = ToolCall(name="f", arguments={"a": 1}, id="x")
    d = Message.assistant("", [tc]).to_openai_dict()
    assert isinstance(d["tool_calls"][0]["function"]["arguments"], str), \
        "嵌套的 arguments 也应该是字符串"
check("嵌套转换:Message 内部 arguments 也是字符串", t13)


print()
print("=" * 60)
print("完整对话结构")
print("=" * 60)


def t14():
    tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
    messages = [
        Message.user("北京天气怎么样?"),
        Message.assistant("", [tc]),
        Message.tool_result("call_1", "晴,25℃"),
    ]
    payload = [m.to_openai_dict() for m in messages]

    assert [m["role"] for m in payload] == ["user", "assistant", "tool"], payload
    assert payload[1]["tool_calls"][0]["id"] == "call_1", payload
    assert payload[2]["tool_call_id"] == payload[1]["tool_calls"][0]["id"], \
        "★ tool_call_id 必须和 assistant 里的 id 一致"
check("★ 完整调用序列(user/assistant/tool)", t14)


def t15():
    tc1 = ToolCall(name="a", arguments={}, id="c1")
    tc2 = ToolCall(name="b", arguments={}, id="c2")
    messages = [
        Message.user("两件事"),
        Message.assistant("", [tc1, tc2]),
        Message.tool_result("c1", "结果1"),
        Message.tool_result("c2", "结果2"),
    ]
    payload = [m.to_openai_dict() for m in messages]
    roles = [m["role"] for m in payload]
    assert roles == ["user", "assistant", "tool", "tool"], roles
    assert roles.count("assistant") == 1, "★ 只能是 1 条 assistant"
check("★ 1 assistant + 2 tool 结构", t15)


print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    print()
    print("失败项:")
    for name, err in failed:
        print(f"  FAIL {name}")
        print(f"       {err}")
else:
    print(f"全部通过 ({passed}/{passed})")
print("=" * 60)

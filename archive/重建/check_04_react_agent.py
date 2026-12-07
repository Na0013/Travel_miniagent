"""构建手册 04 的验收脚本 —— agents/react_agent.py"""

import asyncio
import json

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.message import Message, ToolCall
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry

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


# ---------------------------------------------------------------------------
# 测试工具
# ---------------------------------------------------------------------------

@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    return f"{city}：晴，25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两数之和。

    Args:
        a: 第一个数
        b: 第二个数
    """
    return a + b


@tool
def always_fails() -> str:
    """总是失败的工具。"""
    raise ValueError("故意失败")


# ---------------------------------------------------------------------------
# 假的 LLM 客户端
# ---------------------------------------------------------------------------
# 只需要实现 complete(),返回一个有 .content 和 .tool_calls 的对象

class FakeResponse:
    def __init__(self, content="", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []


class FakeLLM:
    """按脚本依次返回响应，并记录每次收到的参数。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls.append({
            "messages": [m.to_openai_dict() for m in messages],
            "tools": tools,
            "temperature": temperature,
        })
        if not self._responses:
            raise AssertionError("脚本用尽了,但循环还在请求模型")
        return self._responses.pop(0)

    @property
    def last_messages(self):
        return self.calls[-1]["messages"]


def tool_call_resp(*calls):
    """构造「模型要求调工具」的响应。

    calls: (id, 工具名, 参数字典) 的可变参数
    """
    return FakeResponse(
        content="",
        tool_calls=[ToolCall(name=n, arguments=a, id=i) for i, n, a in calls],
    )


def final_resp(content):
    return FakeResponse(content=content, tool_calls=[])


def make_registry():
    reg = ToolRegistry()
    reg.register(get_weather)
    reg.register(add)
    reg.register(always_fails)
    return reg


def run_agent(agent, user_input):
    return asyncio.run(agent.run(user_input))


# ---------------------------------------------------------------------------
print("=" * 60); print("正常路径"); print("=" * 60)

def t1():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("北京今天晴,25℃"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "北京天气怎么样?")
    assert answer == "北京今天晴,25℃", answer
    assert len(llm.calls) == 2, f"应该调 2 次模型,实际 {len(llm.calls)}"
check("★ 调一次工具后给答案", t1)

def t2():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "北京天气?")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 1, tool_msgs
    assert tool_msgs[0]["content"] == "北京：晴，25℃", tool_msgs
check("★ 工具结果被回喂", t2)

def t3():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "北京天气?")
    roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert roles == ["user", "assistant", "tool"], \
        f"★ 顺序必须是 user→assistant→tool,实际 {roles}"
check("★ assistant 消息被回填且顺序正确", t3)

def t4():
    llm = FakeLLM([
        tool_call_resp(("cXYZ", "add", {"a": 1, "b": 2})),
        final_resp("3"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "1+2?")
    msgs = llm.calls[1]["messages"]
    a_id = msgs[1]["tool_calls"][0]["id"]
    t_id = msgs[2]["tool_call_id"]
    assert a_id == t_id == "cXYZ", f"★ id 必须配对: {a_id} vs {t_id}"
check("★ tool_call_id 和 assistant 里的 id 一致", t4)

def t5():
    llm = FakeLLM([final_resp("你好,有什么可以帮你?")])
    agent = ReActAgent(llm=llm, registry=ToolRegistry())
    answer = run_agent(agent, "你好")
    assert answer == "你好,有什么可以帮你?", answer
    assert len(llm.calls) == 1, "没工具时应该只调 1 次"
check("没有工具时直接回答", t5)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多个工具调用(★重点)"); print("=" * 60)

def t6():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("都好了"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "上海天气和1+2")
    roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert roles == ["user", "assistant", "tool", "tool"], \
        f"★ 应该是 1 assistant + 2 tool,实际 {roles}"
check("★ 一次两个工具:1 assistant + 2 tool", t6)

def t7():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    assistant = llm.calls[1]["messages"][1]
    assert len(assistant["tool_calls"]) == 2, \
        f"★ 两个调用应该在【同一条】assistant 里: {assistant}"
check("★ 两个调用装在同一条 assistant 消息里", t7)

def t8():
    llm = FakeLLM([
        tool_call_resp(
            ("ca", "get_weather", {"city": "上海"}),
            ("cb", "add", {"a": 1, "b": 2}),
        ),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    msgs = llm.calls[1]["messages"]
    a_ids = {t["id"] for t in msgs[1]["tool_calls"]}
    t_ids = {m["tool_call_id"] for m in msgs if m["role"] == "tool"}
    assert a_ids == t_ids, f"★ id 必须完全配对: {a_ids} vs {t_ids}"
check("★ 两个 id 都配对", t8)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多轮循环"); print("=" * 60)

def t9():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        tool_call_resp(("c2", "add", {"a": 1, "b": 2})),
        final_resp("两步都完成"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "先查天气再算数")
    assert answer == "两步都完成", answer
    assert len(llm.calls) == 3, f"应该调 3 次,实际 {len(llm.calls)}"
check("★ 连续两轮工具调用", t9)

def t10():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"})),
        tool_call_resp(("c2", "add", {"a": 1, "b": 2})),
        final_resp("完成"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "两件事")
    counts = [len(c["messages"]) for c in llm.calls]
    assert counts == [1, 3, 5], f"★ 消息数应该递增: {counts}"
check("★ 消息在循环中累积不重置", t10)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("max_steps 保护"); print("=" * 60)

def t11():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"city": "北京"}))
        for _ in range(10)
    ])
    agent = ReActAgent(llm=llm, registry=make_registry(), max_steps=3)
    answer = run_agent(agent, "陷入循环")
    assert "最大推理轮数" in answer, answer
    assert len(llm.calls) == 3, f"★ 应该只调 3 次,实际 {len(llm.calls)}"
check("★ max_steps 生效", t11)

def t12():
    llm = FakeLLM([tool_call_resp(("c1", "get_weather", {"city": "北京"}))])
    agent = ReActAgent(llm=llm, registry=make_registry(), max_steps=1)
    answer = run_agent(agent, "只跑一轮")
    assert "最大推理轮数" in answer, answer
    assert len(llm.calls) == 1, len(llm.calls)
check("max_steps=1", t12)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("失败可恢复(★重点)"); print("=" * 60)

def t13():
    llm = FakeLLM([
        tool_call_resp(("c1", "always_fails", {})),
        final_resp("工具失败了,我换个方式回答"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "调用会失败的工具")
    assert answer == "工具失败了,我换个方式回答", answer
    assert len(llm.calls) == 2, f"★ 循环不该中断,应该继续调: {len(llm.calls)}"
check("★ 工具报错不中断循环", t13)

def t14():
    llm = FakeLLM([
        tool_call_resp(("c1", "always_fails", {})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "调用会失败的工具")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "故意失败" in tool_msgs[0]["content"], \
        f"★ 错误信息应该被回喂: {tool_msgs[0]['content']}"
check("★ 错误信息回喂给模型", t14)

def t15():
    llm = FakeLLM([
        tool_call_resp(("c1", "not_a_real_tool", {})),
        final_resp("我换个工具"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "调用不存在的工具")
    assert answer == "我换个工具", answer
check("★ 幻觉工具名不崩", t15)

def t16():
    llm = FakeLLM([
        tool_call_resp(("c1", "nope", {})),
        final_resp("好"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "调用不存在的工具")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "get_weather" in tool_msgs[0]["content"], \
        f"★ 错误信息里应该列出可用工具: {tool_msgs[0]['content']}"
check("★ 幻觉工具名的错误里列出可用工具", t16)

def t17():
    llm = FakeLLM([
        tool_call_resp(("c1", "get_weather", {"wrong": "北京"})),
        final_resp("参数错了"),
    ])
    agent = ReActAgent(llm=llm, registry=make_registry())
    answer = run_agent(agent, "参数写错")
    assert answer == "参数错了", answer
check("★ 参数名错不崩", t17)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("请求内容"); print("=" * 60)

def t18():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    tools = llm.calls[0]["tools"]
    assert len(tools) == 3, f"应该带 3 个工具的 schema: {len(tools) if tools else 0}"
    names = {t["function"]["name"] for t in tools}
    assert names == {"get_weather", "add", "always_fails"}, names
check("工具 schema 被发给模型", t18)

def t19():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    for m in llm.calls[0]["messages"]:
        assert isinstance(m, dict), f"★ 发出前应该是字典: {type(m)}"
        assert "role" in m, m
check("★ 消息发出前转成字典", t19)

def t20():
    llm = FakeLLM([final_resp("好")])
    agent = ReActAgent(llm=llm, registry=make_registry())
    run_agent(agent, "你好")
    assert "temperature" in llm.calls[0], "temperature 应该被传递"
check("temperature 被传递", t20)


# ---------------------------------------------------------------------------
print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    print()
    print("失败项:")
    for name, err in failed:
        print(f"  ❌ {name}")
        print(f"     {err}")
else:
    print(f"✅ 全部通过 ({passed}/{passed})")
print("=" * 60)

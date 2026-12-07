"""ReAct 循环的单元测试。

用 pytest 跑：
    pytest tests/test_react_agent.py -v

关键设计：用 FakeClient 冒充 OpenAI 客户端,按预设脚本返回响应。
这样测循环**不需要网络、不需要 API Key**,而且能精确断言每一步行为。
（这正是不把循环和 SDK 耦合的价值所在。）

本文件不依赖网络和 API Key。
"""

import asyncio
import json

import pytest

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.llm import LLMResponse
from miniagent.core.message import Message, ToolCall
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry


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
# 重构后 ReActAgent 只依赖 LLMClient.complete()，所以这里的 FakeClient
# 只要实现同一个接口就行 —— 不用再伪造 OpenAI SDK 的嵌套结构。

def make_tool_call_response(calls: list[tuple[str, str, dict]]):
    """构造「模型要求调工具」的响应。

    Args:
        calls: [(call_id, 工具名, 参数字典), ...]

    注意：arguments 直接是 dict —— 因为 LLMClient 内部已经做过
    字符串 → dict 的转换了。
    """
    return LLMResponse(
        content="",
        tool_calls=[
            ToolCall(name=name, arguments=args, id=cid)
            for cid, name, args in calls
        ],
    )


def make_final_response(content: str):
    """构造「模型给出最终答案」的响应。"""
    return LLMResponse(content=content, tool_calls=[])


class FakeClient:
    """假的 LLMClient —— 接口和真实的一致:只有 complete()。

    按脚本依次返回响应，同时记录每次收到的消息，方便断言「回喂了什么」。
    """

    def __init__(self, responses: list):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls.append({
            # 转成 dict 方便断言（和真实请求发出时一致）
            "messages": [m.to_openai_dict() for m in messages],
            "tools": tools,
            "temperature": temperature,
        })
        if not self._responses:
            raise AssertionError("FakeClient 的脚本用尽了,但循环还在请求模型")
        return self._responses.pop(0)

    @property
    def last_messages(self) -> list[dict]:
        """最后一次请求发出的 messages。"""
        return self.calls[-1]["messages"]


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(get_weather)
    reg.register(add)
    reg.register(always_fails)
    return reg


def run_agent(agent: ReActAgent, user_input: str) -> str:
    """把 async 的 run 跑成同步（本环境没装 pytest-asyncio）。"""
    return asyncio.run(agent.run(user_input))


# ---------------------------------------------------------------------------
# 正常路径
# ---------------------------------------------------------------------------

class TestReActHappyPath:
    def test_single_tool_call(self, registry):
        """★ 黄金路径:调一次工具 → 给最终答案。"""
        client = FakeClient([
            make_tool_call_response([("call_1", "get_weather", {"city": "北京"})]),
            make_final_response("北京今天晴,25℃"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        answer = run_agent(agent, "北京天气怎么样?")

        assert answer == "北京今天晴,25℃"
        assert len(client.calls) == 2                       # 调了两次模型

    def test_tool_result_is_fed_back(self, registry):
        """★ 核心断言:工具执行结果必须回喂给模型。"""
        client = FakeClient([
            make_tool_call_response([("call_1", "get_weather", {"city": "北京"})]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "北京天气?")

        # 第二次请求应该能看到工具结果
        second = client.calls[1]["messages"]
        tool_msgs = [m for m in second if m["role"] == "tool"]

        assert len(tool_msgs) == 1
        assert tool_msgs[0]["content"] == "北京：晴，25℃"

    def test_assistant_message_backfilled_with_tool_calls(self, registry):
        """★ 最经典的坑:assistant 消息必须带 tool_calls,且排在 tool 之前。"""
        client = FakeClient([
            make_tool_call_response([("call_1", "get_weather", {"city": "北京"})]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "北京天气?")

        roles = [m["role"] for m in client.calls[1]["messages"]]
        assert roles == ["user", "assistant", "tool"]        # ← 顺序严格

        assistant = client.calls[1]["messages"][1]
        assert "tool_calls" in assistant                     # ← 必须带
        assert assistant["tool_calls"][0]["id"] == "call_1"

    def test_tool_call_id_matches(self, registry):
        """★ tool_call_id 必须和 assistant 里的 id 一致,否则 400。"""
        client = FakeClient([
            make_tool_call_response([("call_xyz", "add", {"a": 1, "b": 2})]),
            make_final_response("3"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "1+2?")

        msgs = client.calls[1]["messages"]
        assistant_id = msgs[1]["tool_calls"][0]["id"]
        tool_id = msgs[2]["tool_call_id"]

        assert assistant_id == tool_id == "call_xyz"

    def test_no_tools_registered(self):
        """没有工具时,模型直接回答,不进入工具分支。"""
        client = FakeClient([make_final_response("你好,有什么可以帮你?")])
        agent = ReActAgent(llm=client, registry=ToolRegistry())

        answer = run_agent(agent, "你好")

        assert answer == "你好,有什么可以帮你?"
        assert len(client.calls) == 1


# ---------------------------------------------------------------------------
# 多个工具调用（★ 最容易写错的地方）
# ---------------------------------------------------------------------------

class TestMultipleToolCalls:
    def test_two_tool_calls_in_one_round(self, registry):
        """★ 一次返回 2 个 tool_calls:1 条 assistant + 2 条 tool。"""
        client = FakeClient([
            make_tool_call_response([
                ("call_a", "get_weather", {"city": "上海"}),
                ("call_b", "add", {"a": 1, "b": 2}),
            ]),
            make_final_response("都查好了"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "上海天气和1+2")

        roles = [m["role"] for m in client.calls[1]["messages"]]

        # ★ 关键:assistant 只有 1 条,不是 2 条
        assert roles == ["user", "assistant", "tool", "tool"]
        assert roles.count("assistant") == 1

    def test_single_assistant_holds_both_calls(self, registry):
        """两个 tool_call 装在【同一条】 assistant 消息里。"""
        client = FakeClient([
            make_tool_call_response([
                ("call_a", "get_weather", {"city": "上海"}),
                ("call_b", "add", {"a": 1, "b": 2}),
            ]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "上海天气和1+2")

        assistant = client.calls[1]["messages"][1]
        assert len(assistant["tool_calls"]) == 2             # ← 两个都在里面

    def test_both_tool_results_fed_back(self, registry):
        client = FakeClient([
            make_tool_call_response([
                ("call_a", "get_weather", {"city": "上海"}),
                ("call_b", "add", {"a": 1, "b": 2}),
            ]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "上海天气和1+2")

        tool_msgs = [m for m in client.calls[1]["messages"] if m["role"] == "tool"]
        contents = {m["content"] for m in tool_msgs}

        assert contents == {"上海：晴，25℃", "3"}

    def test_all_ids_paired(self, registry):
        """每个 tool 消息的 id 都能在 assistant 里找到对应。"""
        client = FakeClient([
            make_tool_call_response([
                ("call_a", "get_weather", {"city": "上海"}),
                ("call_b", "add", {"a": 1, "b": 2}),
            ]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "上海天气和1+2")

        msgs = client.calls[1]["messages"]
        assistant_ids = {t["id"] for t in msgs[1]["tool_calls"]}
        tool_ids = {m["tool_call_id"] for m in msgs if m["role"] == "tool"}

        assert assistant_ids == tool_ids                     # ★ 完全配对


# ---------------------------------------------------------------------------
# 多轮循环
# ---------------------------------------------------------------------------

class TestLoopIterations:
    def test_multiple_rounds(self, registry):
        """★ 连续两轮工具调用 —— 验证循环真的在循环。"""
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"city": "北京"})]),
            make_tool_call_response([("c2", "add", {"a": 1, "b": 2})]),
            make_final_response("两步都完成了"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        answer = run_agent(agent, "先查天气再算数")

        assert answer == "两步都完成了"
        assert len(client.calls) == 3                        # 调了三次模型

    def test_messages_grow_across_rounds(self, registry):
        """每轮都在累积消息,不重置。"""
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"city": "北京"})]),
            make_tool_call_response([("c2", "add", {"a": 1, "b": 2})]),
            make_final_response("完成"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "两件事")

        # 三次请求的消息数应该递增
        counts = [len(c["messages"]) for c in client.calls]
        assert counts == [1, 3, 5]                           # user / +a+t / +a+t


class TestMaxSteps:
    def test_stops_at_max_steps(self, registry):
        """★ 模型死循环时要能停住,不会无限跑。"""
        # 准备 10 个「要求调工具」的响应,但 max_steps=3
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"city": "北京"})])
            for _ in range(10)
        ])
        agent = ReActAgent(llm=client, registry=registry, max_steps=3)

        answer = run_agent(agent, "陷入循环")

        assert "最大推理轮数" in answer
        assert len(client.calls) == 3                        # ← 只调了 3 次

    def test_max_steps_one(self, registry):
        """max_steps=1 时只跑一轮。"""
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"city": "北京"})]),
        ])
        agent = ReActAgent(llm=client, registry=registry, max_steps=1)

        answer = run_agent(agent, "只跑一轮")

        assert "最大推理轮数" in answer
        assert len(client.calls) == 1


# ---------------------------------------------------------------------------
# 失败可恢复
# ---------------------------------------------------------------------------

class TestFailureRecovery:
    def test_tool_error_does_not_break_loop(self, registry):
        """★ 工具内部报错 → 循环继续,错误回喂给模型。"""
        client = FakeClient([
            make_tool_call_response([("c1", "always_fails", {})]),
            make_final_response("工具失败了,我换个方式回答"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        answer = run_agent(agent, "调用会失败的工具")

        assert answer == "工具失败了,我换个方式回答"
        assert len(client.calls) == 2                        # 循环没断

    def test_tool_error_message_is_fed_back(self, registry):
        """错误信息作为 Observation 回喂,模型才能自己纠正。"""
        client = FakeClient([
            make_tool_call_response([("c1", "always_fails", {})]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "调用会失败的工具")

        tool_msgs = [m for m in client.calls[1]["messages"] if m["role"] == "tool"]
        assert "故意失败" in tool_msgs[0]["content"]          # ← 错误内容回喂了

    def test_hallucinated_tool_name_does_not_crash(self, registry):
        """★ 模型幻觉出不存在的工具名 → 不崩,返回错误让它重选。"""
        client = FakeClient([
            make_tool_call_response([("c1", "not_a_real_tool", {})]),
            make_final_response("我换个工具"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        answer = run_agent(agent, "调用不存在的工具")

        assert answer == "我换个工具"                          # ← 循环存活

    def test_hallucinated_tool_error_lists_available(self, registry):
        """错误信息里应该列出可用工具,模型才知道该选哪个。"""
        client = FakeClient([
            make_tool_call_response([("c1", "nope", {})]),
            make_final_response("好"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "调用不存在的工具")

        tool_msgs = [m for m in client.calls[1]["messages"] if m["role"] == "tool"]
        assert "get_weather" in tool_msgs[0]["content"]       # 可用工具被列出

    def test_wrong_arguments_does_not_crash(self, registry):
        """参数名写错 → 不崩。"""
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"wrong": "北京"})]),
            make_final_response("参数错了"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        answer = run_agent(agent, "参数写错")

        assert answer == "参数错了"


# ---------------------------------------------------------------------------
# 请求内容正确性
# ---------------------------------------------------------------------------

class TestRequestPayload:
    def test_tools_are_sent(self, registry):
        """每次请求都要带工具清单。"""
        client = FakeClient([make_final_response("好")])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "你好")

        tools = client.calls[0]["tools"]
        assert len(tools) == 3
        names = {t["function"]["name"] for t in tools}
        assert names == {"get_weather", "add", "always_fails"}

    def test_messages_converted_to_dicts(self, registry):
        """发出前必须是普通字典,不是 Message 对象。"""
        client = FakeClient([make_final_response("好")])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "你好")

        for m in client.calls[0]["messages"]:
            assert isinstance(m, dict)                       # ← 不是 Message 对象
            assert "role" in m

    def test_temperature_is_passed_through(self, registry):
        """★ temperature 要传给 LLMClient（重试/生成都用它）。

        注意：模型名现在由 LLMClient 的 config 管理，
        ReActAgent 不再关心，所以原来的 test_model_name_is_passed 已删除。
        """
        client = FakeClient([make_final_response("好")])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "你好")

        assert "temperature" in client.calls[0]


# ---------------------------------------------------------------------------
# 跨 run() 的对话历史
# ---------------------------------------------------------------------------

class TestConversationHistory:
    def test_next_run_receives_previous_turn(self, registry):
        """第二轮请求应携带第一轮的 user/assistant 消息。"""
        client = FakeClient([
            make_final_response("你准备去北京"),
            make_final_response("北京明天晴"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "我准备去北京")
        run_agent(agent, "那里明天天气怎么样？")

        assert [m["role"] for m in client.calls[1]["messages"]] == [
            "user", "assistant", "user"
        ]
        assert [m["content"] for m in client.calls[1]["messages"]] == [
            "我准备去北京", "你准备去北京", "那里明天天气怎么样？"
        ]

    def test_history_keeps_only_visible_messages_after_tool_call(self, registry):
        """长期历史不保存内部 tool_calls 和 tool result。"""
        client = FakeClient([
            make_tool_call_response([("c1", "get_weather", {"city": "北京"})]),
            make_final_response("北京今天晴"),
        ])
        agent = ReActAgent(llm=client, registry=registry)

        run_agent(agent, "北京天气如何？")

        assert [(m.role, m.content) for m in agent.history] == [
            ("user", "北京天气如何？"),
            ("assistant", "北京今天晴"),
        ]
        assert all(not m.tool_calls for m in agent.history)
        assert all(m.role != "tool" for m in agent.history)

    def test_history_is_trimmed_by_complete_turn(self, registry):
        """超过上限后删除最旧整轮，保留最新两轮。"""
        client = FakeClient([
            make_final_response("回答1"),
            make_final_response("回答2"),
            make_final_response("回答3"),
        ])
        agent = ReActAgent(
            llm=client,
            registry=registry,
            max_history_turns=2,
        )

        run_agent(agent, "问题1")
        run_agent(agent, "问题2")
        run_agent(agent, "问题3")

        assert [(m.role, m.content) for m in agent.history] == [
            ("user", "问题2"),
            ("assistant", "回答2"),
            ("user", "问题3"),
            ("assistant", "回答3"),
        ]

    def test_clear_history_preserves_list_identity(self, registry):
        """clear() 清空原列表，而不是把 history 绑定到新列表。"""
        client = FakeClient([make_final_response("回答")])
        agent = ReActAgent(llm=client, registry=registry)
        run_agent(agent, "问题")
        old_history = agent.history

        agent.clear_history()

        assert agent.history == []
        assert old_history is agent.history

    def test_agents_do_not_share_history(self, registry):
        """history 是实例状态，不是所有 Agent 共用的类状态。"""
        first = ReActAgent(
            llm=FakeClient([make_final_response("回答")]),
            registry=registry,
        )
        second = ReActAgent(
            llm=FakeClient([make_final_response("另一个回答")]),
            registry=registry,
        )

        run_agent(first, "问题")

        assert len(first.history) == 2
        assert second.history == []
        assert first.history is not second.history

    @pytest.mark.parametrize("invalid_turns", [0, -1])
    def test_max_history_turns_must_be_positive(self, registry, invalid_turns):
        """轮数小于 1 时应尽早报告配置错误。"""
        with pytest.raises(ValueError, match="max_history_turns"):
            ReActAgent(
                llm=FakeClient([]),
                registry=registry,
                max_history_turns=invalid_turns,
            )

"""Message / ToolCall 的单元测试。

用 pytest 跑：
    pytest tests/test_message.py -v

注意：本文件不依赖网络和 API Key，全部是纯逻辑测试。
"""

import json

import pytest

from miniagent.core.message import Message, ToolCall


# ---------------------------------------------------------------------------
# ToolCall
# ---------------------------------------------------------------------------

class TestToolCall:
    def test_to_openai_dict_structure(self):
        """转出来的结构必须符合 API 要求。"""
        tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
        d = tc.to_openai_dict()

        assert d["id"] == "call_1"
        assert d["type"] == "function"                    # 固定值
        assert d["function"]["name"] == "get_weather"

    def test_arguments_is_serialized_to_string(self):
        """★ 核心：arguments 出对象时必须是字符串。"""
        tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
        d = tc.to_openai_dict()

        assert isinstance(d["function"]["arguments"], str)
        # 而且能被反解析回来
        assert json.loads(d["function"]["arguments"]) == {"city": "北京"}

    def test_arguments_keeps_chinese_readable(self):
        """ensure_ascii=False 让中文不被转义成 \\u5317\\u4eac。"""
        tc = ToolCall(name="f", arguments={"city": "北京"}, id="x")
        d = tc.to_openai_dict()

        assert "北京" in d["function"]["arguments"]

    def test_from_openai_dict_parses_arguments(self):
        """★ 核心：从 API 来的字符串必须转成 dict。"""
        payload = {
            "id": "call_1",
            "type": "function",
            "function": {
                "name": "get_weather",
                "arguments": '{"city": "北京"}',
            },
        }
        tc = ToolCall.from_openai_dict(payload)

        assert tc.name == "get_weather"
        assert tc.id == "call_1"
        assert isinstance(tc.arguments, dict)              # ← 是 dict,不是字符串
        assert tc.arguments == {"city": "北京"}

    def test_roundtrip(self):
        """往返测试：对象 → 字典 → 对象，数据必须不变。"""
        original = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")

        restored = ToolCall.from_openai_dict(original.to_openai_dict())

        assert restored.name == original.name
        assert restored.arguments == original.arguments
        assert restored.id == original.id

    def test_id_can_be_none(self):
        """id 是可选字段。"""
        tc = ToolCall(name="f", arguments={})
        assert tc.id is None


# ---------------------------------------------------------------------------
# Message
# ---------------------------------------------------------------------------

class TestMessageBasics:
    def test_user_message_has_no_tool_calls_key(self):
        """★ 普通消息不该出现 tool_calls 键（不是空数组，是压根没有）。"""
        d = Message.user("北京天气怎么样?").to_openai_dict()

        assert "tool_calls" not in d
        assert d == {"role": "user", "content": "北京天气怎么样?"}

    def test_tool_message_has_tool_call_id(self):
        """★ tool 消息必须带 tool_call_id。"""
        d = Message.tool_result("call_1", "晴,25℃").to_openai_dict()

        assert d["role"] == "tool"
        assert d["tool_call_id"] == "call_1"
        assert d["content"] == "晴,25℃"

    def test_user_message_has_no_tool_call_id(self):
        """非 tool 消息不该带 tool_call_id。"""
        d = Message.user("你好").to_openai_dict()
        assert "tool_call_id" not in d

    def test_assistant_message_is_blank_by_default(self):
        """assistant 不传 content 时是空字符串（不是 None）。"""
        d = Message.assistant().to_openai_dict()

        assert d["role"] == "assistant"
        assert d["content"] == ""
        assert "tool_calls" not in d


class TestMessageWithToolCalls:
    def test_assistant_with_one_tool_call(self):
        tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
        d = Message.assistant("", [tc]).to_openai_dict()

        assert d["role"] == "assistant"
        assert d["content"] == ""
        assert len(d["tool_calls"]) == 1
        assert d["tool_calls"][0]["id"] == "call_1"
        assert d["tool_calls"][0]["function"]["name"] == "get_weather"

    def test_assistant_with_multiple_tool_calls(self):
        """★ 一次多个工具调用：1 条 assistant 消息里装 N 个 tool_calls。"""
        tc1 = ToolCall(name="get_weather", arguments={"city": "上海"}, id="call_a")
        tc2 = ToolCall(name="search_hotel", arguments={"city": "上海"}, id="call_b")

        d = Message.assistant("", [tc1, tc2]).to_openai_dict()

        assert len(d["tool_calls"]) == 2                      # 一条消息,两个调用
        assert [t["id"] for t in d["tool_calls"]] == ["call_a", "call_b"]

    def test_assistant_tool_calls_is_list_not_none(self):
        """★ 不传 tool_calls 时应该是空列表,不是 None（防 for 循环崩溃）。"""
        m = Message.assistant("你好")

        assert m.tool_calls == []
        assert m.tool_calls is not None

    def test_tool_calls_serialized_arguments_are_strings(self):
        """嵌套转换：Message 转出来时,内部每个 arguments 也必须是字符串。"""
        tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
        d = Message.assistant("", [tc]).to_openai_dict()

        assert isinstance(d["tool_calls"][0]["function"]["arguments"], str)


# ---------------------------------------------------------------------------
# 完整的一轮对话结构（集成测试）
# ---------------------------------------------------------------------------

class TestFullConversation:
    def test_complete_tool_calling_sequence(self):
        """构造「用户提问 → 模型要工具 → 工具结果」的完整消息序列。

        这是 ReAct 循环里最核心的结构,顺序和字段错一个就是 400。
        """
        tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")

        messages = [
            Message.user("北京天气怎么样?"),
            Message.assistant("", [tc]),
            Message.tool_result("call_1", "晴,25℃"),
        ]
        payload = [m.to_openai_dict() for m in messages]

        # 顺序必须是 user → assistant → tool
        assert [m["role"] for m in payload] == ["user", "assistant", "tool"]

        # assistant 必须带 tool_calls
        assert payload[1]["tool_calls"][0]["id"] == "call_1"

        # tool 消息的 id 必须和 assistant 里的一致  ★ 配对检查
        assert payload[2]["tool_call_id"] == payload[1]["tool_calls"][0]["id"]

    def test_multi_tool_sequence(self):
        """★ 1 条 assistant + N 条 tool —— 这是最容易写错的结构。"""
        tc1 = ToolCall(name="get_weather", arguments={"city": "上海"}, id="call_a")
        tc2 = ToolCall(name="search_hotel", arguments={"city": "上海"}, id="call_b")

        messages = [
            Message.user("上海天气和酒店"),
            Message.assistant("", [tc1, tc2]),            # ← 一条,含两个
            Message.tool_result("call_a", "上海：晴"),
            Message.tool_result("call_b", "找到3家"),
        ]
        payload = [m.to_openai_dict() for m in messages]

        assert [m["role"] for m in payload] == ["user", "assistant", "tool", "tool"]

        # 每个 tool 的 id 都能在 assistant 里找到对应
        assistant_ids = {t["id"] for t in payload[1]["tool_calls"]}
        tool_ids = {payload[2]["tool_call_id"], payload[3]["tool_call_id"]}
        assert assistant_ids == tool_ids                          # ★ 完全配对

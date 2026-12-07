import json
from dataclasses import dataclass, field
from typing import Any

#第二步，把函数变成类：
#这是工具调用的类
@dataclass
class ToolCall:
    name:str
    arguments:dict
    id:str|None=None
    #第一步 先写函数
    def to_openai_dict(self):
        """把工具调用变成 API 要的格式"""
        return {
                    "id": self.id,                    # ★ 原样带回去
                    "type": "function",
                    "function": {
                        "name": self.name,
                        "arguments": json.dumps(self.arguments, ensure_ascii=False),
                    },
                }
    @classmethod
    def from_openai_dict(cls, payload: dict) -> "ToolCall":
        return cls(
            name=payload["function"]["name"],
            arguments=json.loads(payload["function"]["arguments"]),
            id=payload["id"],
        )

@dataclass
class Message:
    role:str
    content:str = ""
    tool_call_id:str|None=None
    tool_calls:list[ToolCall]=field(default_factory=list)

    def to_openai_dict(self):
        d = {"role":self.role,"content":self.content}

        if self.tool_calls: # 判断 1:为空不输出
            d["tool_calls"] = [tc.to_openai_dict() for tc in self.tool_calls]

        if self.role == "tool": # 判断 2:工具消息需要有 tool_call_id
            d["tool_call_id"] = self.tool_call_id

        return d
    @classmethod
    def user(cls,content:str) -> "Message":
        return cls(role="user", content=content)
    @classmethod
    def assistant(cls, content: str = "", tool_calls: list[ToolCall] | None = None) -> "Message":
        return cls(role="assistant", content=content, tool_calls=tool_calls or [])
    @classmethod
    def tool_result(cls,tool_call_id:str,content:str) -> "Message":
        return cls(role="tool", content=content, tool_call_id=tool_call_id)

if __name__ == "__main__":
    print("\n--- Message 测试 ---")
    messages.append(Message.assistant(msg.content or "", [tc]))

# # 1. 普通消息不该有 tool_calls 键
# u = Message.user("北京天气怎么样?")
# d1 = u.to_openai_dict()
# assert "tool_calls" not in d1, f"失败: {d1}"
# assert d1 == {"role": "user", "content": "北京天气怎么样?"}
# print("测试1 通过 ✅")

# # 2. tool 消息必须带 tool_call_id
# t = Message.tool_result("call_1", "晴,25℃")
# d2 = t.to_openai_dict()
# assert d2["tool_call_id"] == "call_1", f"失败: {d2}"
# assert d2["role"] == "tool"
# print("测试2 通过 ✅")

# # 3. assistant 带工具调用(最关键!)
# tc = ToolCall(name="get_weather", arguments={"city": "北京"}, id="call_1")
# a = Message.assistant("", [tc])
# d3 = a.to_openai_dict()
# assert len(d3["tool_calls"]) == 1, f"失败: {d3}"
# assert d3["tool_calls"][0]["function"]["name"] == "get_weather"
# assert d3["tool_calls"][0]["id"] == "call_1"
# print("测试3 通过 ✅")

# # 4. 不传 tool_calls 时应该是空列表而不是 None
# a2 = Message.assistant("你好")
# assert a2.tool_calls == [], f"失败: {a2.tool_calls}"
# assert "tool_calls" not in a2.to_openai_dict(), "空列表不该输出该键"
# print("测试4 通过 ✅")

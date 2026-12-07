from dataclasses import dataclass, field
from openai import AsyncOpenAI
from miniagent.core.config import LLMConfig
from miniagent.core.message import Message, ToolCall

@dataclass
class LLMResponse:
    """归一化的模型响应。"""
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def wants_tool_call(self) -> bool:
        return bool(self.tool_calls)


class LLMClient:
    """封装 OpenAI 兼容接口。"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self._client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout,
            max_retries=config.max_retries,
        )

    async def complete(
        self,
        messages: list[Message],
        *,
        tools: list[dict] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """调模型,返回归一化结果。"""
        resp = await self._client.chat.completions.create(
            model=self.config.model,
            messages=[m.to_openai_dict() for m in messages],
            tools=tools or None,
            temperature=temperature,
        )
        msg = resp.choices[0].message

        # ★ 关键:把 SDK 对象转成你自己的对象
        tool_calls = [
            ToolCall.from_openai_dict({
                "id": raw.id,
                "function": {
                    "name": raw.function.name,
                    "arguments": raw.function.arguments,
                },
            })
            for raw in (msg.tool_calls or [])
        ]

        return LLMResponse(content=msg.content or "", tool_calls=tool_calls)
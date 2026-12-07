"""测试 validate_or_retry 的三层防线。

不依赖网络：重试用 FakeClient 模拟。
"""

import json
from types import SimpleNamespace

import pytest

from miniagent.models.schemas import (
    CompleteTravelPlan,
    ContractError,
    TravelPlan,
    validate_or_retry,
    validate_or_retry_async,
)
from miniagent.core.llm import LLMResponse
import asyncio


class FakeClient:
    """按脚本返回响应的假客户端。"""

    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if not self._responses:
            raise AssertionError("脚本用尽了，但还在请求")
        return SimpleNamespace(
            choices=[SimpleNamespace(
                message=SimpleNamespace(content=self._responses.pop(0))
            )]
        )


GOOD = json.dumps(
    {"destination": "北京", "days": 3, "style": "relaxed"},
    ensure_ascii=False,
)

BAD_DAYS = json.dumps(
    {"destination": "北京", "days": "三天", "style": "relaxed"},
    ensure_ascii=False,
)


def test_first_attempt_succeeds():
    """第一次就对 → 不调用 LLM。"""
    fake = FakeClient([])
    plan = validate_or_retry(TravelPlan, GOOD, llm=fake)

    assert plan.destination == "北京"
    assert plan.days == 3
    assert len(fake.calls) == 0                     # ← 没重试


def test_strips_code_fence():
    """被 markdown 包裹的 JSON 也能解析。"""
    raw = f"```json\n{GOOD}\n```"
    plan = validate_or_retry(TravelPlan, raw)

    assert plan.destination == "北京"


def test_retry_once_then_succeed():
    """第一次字段类型错 → 重试一次 → 成功。"""
    fake = FakeClient([GOOD])

    plan = validate_or_retry(
        TravelPlan, BAD_DAYS, llm=fake, original_task="规划北京三日游"
    )

    assert plan.days == 3
    assert len(fake.calls) == 1                     # ← 重试了 1 次


def test_retry_prompt_contains_specific_error():
    """★ 核心：重试提示里必须包含【具体错误】,模型才知道怎么改。"""
    fake = FakeClient([GOOD])

    validate_or_retry(TravelPlan, BAD_DAYS, llm=fake, original_task="规划北京三日游")

    prompt = fake.calls[0]["messages"][0]["content"]

    assert "days" in prompt                          # 出错的字段名
    assert "三天" in prompt                          # 实际收到的值
    assert "规划北京三日游" in prompt                  # 原始任务
    assert "整数" in prompt                          # 期望的类型


def test_exhausted_retries_raises():
    """★ 一直错 → 重试耗尽 → 抛 ContractError。"""
    fake = FakeClient([BAD_DAYS, BAD_DAYS, BAD_DAYS])

    with pytest.raises(ContractError) as exc:
        validate_or_retry(TravelPlan, BAD_DAYS, llm=fake, max_retries=2)

    assert "days" in str(exc.value)
    assert len(fake.calls) == 2                      # ← 重试 2 次就放弃


def test_no_llm_raises_immediately():
    """没传 llm → 纯校验模式,失败直接抛,不重试。"""
    with pytest.raises(ContractError):
        validate_or_retry(TravelPlan, BAD_DAYS)


def test_invalid_json_raises():
    """不是 JSON 也一样处理。"""
    with pytest.raises(ContractError):
        validate_or_retry(TravelPlan, "这不是 JSON")


def test_invalid_json_can_be_retried():
    """不是 JSON 时,重试能救回来。"""
    fake = FakeClient([GOOD])
    plan = validate_or_retry(TravelPlan, "这不是 JSON", llm=fake)

    assert plan.days == 3
    assert len(fake.calls) == 1


def test_extra_fields_ignored():
    """模型多加字段 → 不失败（extra=ignore 生效）。"""
    raw = json.dumps(
        {"destination": "北京", "days": 3, "humidity": 40}, ensure_ascii=False
    )
    plan = validate_or_retry(TravelPlan, raw)

    assert plan.destination == "北京"
    assert not hasattr(plan, "humidity")


def test_max_retries_zero():
    """max_retries=0 → 不重试。"""
    fake = FakeClient([])

    with pytest.raises(ContractError):
        validate_or_retry(TravelPlan, BAD_DAYS, llm=fake, max_retries=0)

    assert len(fake.calls) == 0


def test_complete_plan_requires_an_itinerary():
    with pytest.raises(ContractError):
        validate_or_retry(CompleteTravelPlan, GOOD)


def test_async_repair_uses_existing_contract_errors():
    class FakeAsyncLLM:
        def __init__(self):
            self.prompts = []

        async def complete(self, messages, *, temperature=0.0):
            self.prompts.append(messages[0].content)
            return LLMResponse(content=json.dumps({
                "destination": "北京",
                "days": 1,
                "itinerary": [{"day": 1, "theme": "故宫"}],
            }, ensure_ascii=False))

    fake = FakeAsyncLLM()
    plan = asyncio.run(validate_or_retry_async(
        CompleteTravelPlan,
        '{"destination": "北京", "days": "三天"}',
        llm=fake,
        original_task="规划北京一日游",
    ))

    assert plan.days == 1
    assert len(plan.itinerary) == 1
    assert len(fake.prompts) == 1
    assert "days" in fake.prompts[0]
    assert "规划北京一日游" in fake.prompts[0]


def test_async_repair_stops_after_retry_limit():
    class AlwaysInvalidLLM:
        def __init__(self):
            self.calls = 0

        async def complete(self, messages, *, temperature=0.0):
            self.calls += 1
            return LLMResponse(content="not json")

    fake = AlwaysInvalidLLM()
    with pytest.raises(ContractError):
        asyncio.run(validate_or_retry_async(
            CompleteTravelPlan,
            "not json",
            llm=fake,
            max_retries=2,
        ))

    assert fake.calls == 2


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v", "--no-header"]))

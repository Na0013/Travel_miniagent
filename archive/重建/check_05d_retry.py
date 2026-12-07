"""构建手册 05 第四批验收 —— 校验重试"""

import json

from miniagent.models.schemas import (
    ContractError, TravelPlan, _build_repair_prompt, validate_or_retry,
)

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


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.tool_calls = []


class FakeLLM:
    """假的 LLM 客户端 —— 只实现 complete()。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls.append({
            "messages": [m.to_openai_dict() for m in messages],
            "temperature": temperature,
        })
        if not self._responses:
            raise AssertionError("脚本用尽了")
        return FakeResponse(self._responses.pop(0))


import asyncio


def run(client=None, raw="", **kw):
    """把 async 的 complete 包成同步,让 validate_or_retry 能用。"""

    class SyncLLM:
        def __init__(self, inner):
            self.inner = inner
            self.calls = inner.calls

        def complete(self, messages, *, tools=None, temperature=0.0):
            return asyncio.run(
                self.inner.complete(messages, tools=tools, temperature=temperature)
            )

    if client is None:
        return validate_or_retry(TravelPlan, raw, **kw)
    sync = SyncLLM(client)
    return validate_or_retry(TravelPlan, raw, llm=sync, **kw)


GOOD = json.dumps({"destination": "北京", "days": 3, "style": "relaxed"},
                  ensure_ascii=False)
BAD = json.dumps({"destination": "北京", "days": "三天", "style": "relaxed"},
                 ensure_ascii=False)


print("=" * 60); print("_build_repair_prompt"); print("=" * 60)

def t1():
    p = _build_repair_prompt("规划北京三日游", '{"days": "三天"}', "字段 days 期望整数")
    assert "规划北京三日游" in p, "★ 要有原始任务"
    assert '{"days": "三天"}' in p, "★ 要有上次输出"
    assert "字段 days 期望整数" in p, "★ 要有具体错误"
check("★ 三要素齐全", t1)

def t2():
    p = _build_repair_prompt("", "bad", "err")
    assert "【原始任务】" not in p, f"★ 空任务不该出现标签: {p}"
    assert "【你上一次的输出】" in p, p
check("★ 空任务时省略该段", t2)


print(); print("=" * 60); print("validate_or_retry"); print("=" * 60)

def t3():
    plan = run(raw=GOOD)
    assert plan.days == 3, plan.days
check("第一次就成功", t3)

def t4():
    """★ 第一次就对时,不调 LLM。"""
    client = FakeLLM([])
    plan = run(client=client, raw=GOOD)
    assert plan.days == 3
    assert len(client.calls) == 0, f"★ 不该调 LLM,实际 {len(client.calls)} 次"
check("★ 首次成功不调 LLM", t4)

def t5():
    client = FakeLLM([GOOD])
    plan = run(client=client, raw=BAD, original_task="规划北京")
    assert plan.days == 3
    assert len(client.calls) == 1, f"★ 应该重试 1 次,实际 {len(client.calls)}"
check("★ 重试一次后成功", t5)

def t6():
    """★ 重试提示里必须含具体错误。"""
    client = FakeLLM([GOOD])
    run(client=client, raw=BAD, original_task="规划北京")
    prompt = client.calls[0]["messages"][0]["content"]
    assert "days" in prompt, prompt
    assert "三天" in prompt, prompt
    assert "规划北京" in prompt, prompt
check("★ 重试提示含具体错误和任务", t6)

def t7():
    client = FakeLLM([BAD, BAD, BAD])
    try:
        run(client=client, raw=BAD, max_retries=2)
        raise AssertionError("★ 应该抛 ContractError")
    except ContractError:
        pass
    assert len(client.calls) == 2, f"★ 重试次数应该等于 max_retries: {len(client.calls)}"
check("★ 重试耗尽抛异常", t7)

def t8():
    try:
        run(raw=BAD)
        raise AssertionError("★ 不传 llm 应该直接抛")
    except ContractError:
        pass
check("★ 不传 llm 时不重试", t8)

def t9():
    plan = validate_or_retry(TravelPlan, f"```json\n{GOOD}\n```")
    assert plan.destination == "北京"
check("markdown 包裹也能过", t9)

def t10():
    client = FakeLLM([GOOD])
    plan = run(client=client, raw="这不是JSON")
    assert plan.days == 3
    assert len(client.calls) == 1
check("★ 不是 JSON 也能重试", t10)

def t11():
    client = FakeLLM([])
    try:
        run(client=client, raw=BAD, max_retries=0)
        raise AssertionError("应该抛异常")
    except ContractError:
        pass
    assert len(client.calls) == 0, "★ max_retries=0 时不该调 LLM"
check("★ max_retries=0", t11)

def t12():
    raw = json.dumps({"destination": "北京", "days": 3, "humidity": 40},
                     ensure_ascii=False)
    plan = validate_or_retry(TravelPlan, raw)
    assert plan.destination == "北京"
check("多余字段被忽略", t12)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ 第四批全部通过 ({passed}/{passed})")
print("=" * 60)

"""构建手册 06 第二部分验收 —— llm.py（真实调用）"""

import asyncio

from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.core.message import Message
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


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    return "晴，25℃"


async def main():
    cfg = LLMConfig.load()
    print(f"模型: {cfg.model} @ {cfg.base_url}")
    print(f"Key : {cfg.api_key[:6]}***\n")

    llm = LLMClient(cfg)

    print("=" * 60); print("LLMClient"); print("=" * 60)

    # ① 不带工具
    r = await llm.complete([Message.user("你好")])
    check("不带工具能返回文本", lambda: (
        None if r.content else (_ for _ in ()).throw(AssertionError("content 为空"))
    ))
    check("不带工具时 tool_calls 是空列表", lambda: (
        None if r.tool_calls == []
        else (_ for _ in ()).throw(AssertionError(f"应该是 [],实际 {r.tool_calls}"))
    ))

    # ② 带工具
    reg = ToolRegistry()
    reg.register(get_weather)

    r = await llm.complete(
        [Message.user("北京天气怎么样?")],
        tools=reg.to_openai_schemas(),
    )

    def c3():
        assert len(r.tool_calls) == 1, f"应该返回 1 个工具调用,实际 {len(r.tool_calls)}"
    check("★ 带工具时返回 tool_calls", c3)

    def c4():
        assert r.tool_calls[0].name == "get_weather", r.tool_calls[0].name
    check("★ 工具名正确", c4)

    def c5():
        args = r.tool_calls[0].arguments
        assert isinstance(args, dict), \
            f"★★ arguments 应该是 dict(已转换),实际 {type(args)}"
    check("★★ arguments 已被转成 dict", c5)

    def c6():
        assert r.tool_calls[0].id, "★ 应该有 id"
    check("★ 有 id", c6)

    print()
    print("=" * 60)
    if failed:
        print(f"通过 {passed}/{passed + len(failed)}")
        for name, err in failed:
            print(f"  ❌ {name}: {err}")
    else:
        print(f"✅ llm.py 全部通过 ({passed}/{passed})")
    print("=" * 60)


asyncio.run(main())

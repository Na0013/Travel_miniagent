"""构建手册 06 最终验收 —— 端到端（真实调用 DeepSeek）"""

import asyncio

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    fake = {"北京": "晴，25℃", "上海": "多云，18℃"}
    return f"{city}：{fake.get(city, '数据缺失')}"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


async def main():
    cfg = LLMConfig.load()
    llm = LLMClient(cfg)

    registry = ToolRegistry()
    registry.register(get_weather)
    registry.register(add)

    agent = ReActAgent(llm=llm, registry=registry, max_steps=6)

    print(f"模型: {cfg.model}")
    print(f"工具: {registry.names()}\n")

    print("=" * 60); print("① 单工具"); print("=" * 60)
    print(await agent.run("北京天气怎么样？"))

    print(); print("=" * 60); print("② 计算"); print("=" * 60)
    print(await agent.run("123 加 456 等于多少？"))

    print(); print("=" * 60); print("③ 一次两个工具"); print("=" * 60)
    print(await agent.run("北京天气怎么样？另外 100 加 200 等于多少？"))

    print(); print("=" * 60)
    print("✅ 端到端验收完成 —— Week 2 全部重建完毕")
    print("=" * 60)


asyncio.run(main())

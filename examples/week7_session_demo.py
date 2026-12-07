"""Week 7 D5 真实演示：会话持久化。

分两个进程运行（模拟“退出后重新启动”）：

    python -X utf8 examples/week7_session_demo.py --phase 1
    python -X utf8 examples/week7_session_demo.py --phase 2

Phase 1：新建会话 -> 真实高德天气 -> 资料检索 -> 退出（历史写入 SQLite）
Phase 2：重新启动 -> /sessions -> 继续追问（证明历史被恢复）

需要：网络、DEEPSEEK_API_KEY、AMAP_API_KEY、npx。
"""

import argparse
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters

from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.memory import FileMemory, SessionStore
from miniagent.tools.mcp import load_mcp_tools
from miniagent.travel_app import build_travel_orchestrator, chat

ROOT = Path(__file__).resolve().parents[1]

PHASES_MCP = {
    1: [
        "/new 北京演示",
        "北京今天天气怎么样？",
        "故宫从哪个门入院？",
        "/exit",
    ],
    2: [
        "/sessions",
        "我刚才问的是哪里的天气？根据上次的回答告诉我。",
        "/exit",
    ],
}

PHASES_LOCAL = {
    1: [
        "/new 北京资料演示",
        "故宫从哪个门入院？",
        "颐和园旺季园区大门几点停止入园？",
        "/exit",
    ],
    2: [
        "/sessions",
        "我刚才问了哪两个景点？分别说了什么？",
        "/exit",
    ],
}


async def run(phase: int, use_mcp: bool) -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT.parent / ".env")

    llm = LLMClient(LLMConfig.load())
    memory = FileMemory(ROOT / "data" / "travel_memory.json")
    sessions = SessionStore(ROOT / "data" / "sessions.db")
    phases = PHASES_MCP if use_mcp else PHASES_LOCAL

    print(f"\n========== PHASE {phase}（{'高德 MCP' if use_mcp else '仅本地检索'}）==========")
    if use_mcp:
        amap_key = os.getenv("AMAP_API_KEY")
        if not amap_key:
            raise RuntimeError("AMAP_API_KEY 未设置")
        server = StdioServerParameters(
            command="npx",
            args=["-y", "@amap/amap-maps-mcp-server"],
            env={**os.environ, "AMAP_MAPS_API_KEY": amap_key},
        )
        async with Client(server) as client:
            tools = await load_mcp_tools(client)
            print(f"[demo] 已连接高德 MCP，工具数：{len(tools)}")
            await _run_chat(sessions, memory, llm, tools, phases[phase])
    else:
        print("[demo] 未连接 MCP（沙箱不允许子进程管道）")
        await _run_chat(sessions, memory, llm, [], phases[phase])

    print("\n[demo] 数据库里的会话：")
    for row in sessions.list_sessions():
        print(
            f"  - {row['id']} | {row['title']} | "
            f"消息 {row['message_count']} | {row['updated_at']}"
        )
    print(f"========== PHASE {phase} DONE ==========\n")


async def _run_chat(sessions, memory, llm, tools, inputs_list) -> None:
    orchestrator = build_travel_orchestrator(llm, tools)
    inputs = iter(inputs_list)

    def read_input(_prompt: str) -> str:
        try:
            return next(inputs)
        except StopIteration:
            return "/exit"

    await chat(
        orchestrator,
        memory,
        session_store=sessions,
        read_input=read_input,
        write_output=lambda message: print(message),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", type=int, choices=[1, 2], required=True)
    parser.add_argument(
        "--no-mcp",
        action="store_true",
        help="不连接高德 MCP（用于不允许子进程管道的环境）",
    )
    args = parser.parse_args()
    asyncio.run(run(args.phase, use_mcp=not args.no_mcp))

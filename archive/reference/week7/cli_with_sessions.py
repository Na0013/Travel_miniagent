import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters
from rich.console import Console
from rich.prompt import Prompt
from rich.text import Text

from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.memory import FileMemory, SessionStore
from miniagent.tools.mcp import load_mcp_tools
from miniagent.travel_app import build_travel_orchestrator, chat


def main() -> None:
    asyncio.run(run_cli())


def display_tool_event(console: Console, event: str, details: dict) -> None:
    """Render tool lifecycle events without exposing their arguments or results."""
    name = details["name"]
    if event == "start":
        console.print(Text("调用工具 ", style="cyan") + Text(name) + Text(" ..."))
    elif event == "success":
        elapsed = details["elapsed_seconds"]
        console.print(
            Text("工具完成 ", style="green")
            + Text(name)
            + Text(f" ({elapsed:.2f}s)")
        )
    elif event == "error":
        elapsed = details["elapsed_seconds"]
        content = details["content"].replace("\n", " ")[:180]
        console.print(
            Text("工具失败 ", style="red")
            + Text(name)
            + Text(f" ({elapsed:.2f}s): ")
            + Text(content)
        )


async def run_cli() -> None:
    console = Console()
    console.print("MiniAgent 已启动")
    load_dotenv(Path.cwd() / ".env")
    # 优先读项目根目录（MiniAgent/.env），再兼容上一层（当前工作区的 .env）。
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")

    memory = FileMemory(Path.cwd() / "data" / "travel_memory.json")
    sessions = SessionStore(Path.cwd() / "data" / "sessions.db")
    llm = LLMClient(LLMConfig.load())
    amap_api_key = os.getenv("AMAP_API_KEY")
    if not amap_api_key:
        raise RuntimeError("AMAP_API_KEY 未设置")

    server = StdioServerParameters(
        command="npx",
        args=["-y", "@amap/amap-maps-mcp-server"],
        env={**os.environ, "AMAP_MAPS_API_KEY": amap_api_key},
    )
    console.print("正在连接高德 MCP Server...")
    async with Client(server) as client:
        mcp_tools = await load_mcp_tools(client)
        console.print(f"连接成功，共发现 {len(mcp_tools)} 个工具")
        orchestrator = build_travel_orchestrator(
            llm,
            mcp_tools,
            on_tool_event=lambda event, details: display_tool_event(
                console, event, details
            ),
        )
        await chat(
            orchestrator,
            memory,
            session_store=sessions,
            read_input=lambda _: Prompt.ask("你", console=console),
            write_output=lambda message: console.print(Text(message)),
        )


if __name__ == "__main__":
    main()

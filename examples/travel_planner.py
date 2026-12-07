import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters

from miniagent.agents.orchestrator import Orchestrator
from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.memory import FileMemory
from miniagent.tools.mcp import load_mcp_tools
from miniagent.travel_app import (
    build_task,
    build_travel_orchestrator,
    chat,
    clear_conversation_history,
    export_plan,
)


async def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    memory_path = Path(__file__).resolve().parents[1] / "data" / "travel_memory.json"
    memory = FileMemory(memory_path)
    llm_config = LLMConfig.load()
    llm = LLMClient(llm_config)
    amap_api_key = os.getenv("AMAP_API_KEY")
    if not amap_api_key:
        raise RuntimeError("AMAP_API_KEY 未设置")
    # 高德 MCP 子进程的启动参数
    server = StdioServerParameters(
        command="npx",
        args=["-y", "@amap/amap-maps-mcp-server"],
        env={
            **os.environ,
            "AMAP_MAPS_API_KEY": amap_api_key,
        },
    )
    print("正在连接高德 MCP Server...")
    async with Client(server) as client:
        #这里只是执行把mcp工具加载到内存中，并不是真正执行工具
        mcp_tools = await load_mcp_tools(client)
        print(f"连接成功，共发现 {len(mcp_tools)} 个工具")
        orchestrator = build_travel_orchestrator(llm, mcp_tools)
        await chat(orchestrator, memory)


if __name__ == "__main__":
    asyncio.run(main())

import os
from pathlib import Path
import asyncio
from dotenv import load_dotenv
from mcp import Client, StdioServerParameters
from miniagent.tools.mcp import load_mcp_tools
import json
from miniagent.tools.registry import ToolRegistry

env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(env_path)

api_key = os.getenv("AMAP_API_KEY")

if not api_key:
    raise RuntimeError("没有找到 AMAP_API_KEY")

server = StdioServerParameters(
    command="npx",
    args=["-y", "@amap/amap-maps-mcp-server"],
    env={
        **os.environ,
        "AMAP_MAPS_API_KEY": api_key,
    },
)

async def main():
    print("正在连接高德 MCP Server...")

    async with Client(server) as client:
        tools = await load_mcp_tools(client)

        registry = ToolRegistry()

        for tool in tools:
            registry.register(tool)

        print(f"连接成功，共发现 {len(tools)} 个工具")

        for tool in tools:
            print(f"- {tool.name}")

        weather_tool = None

        for tool in tools:
            if tool.name == "maps_weather":
                weather_tool = tool
                break

        if weather_tool is None:
            raise RuntimeError("没有找到 maps_weather 工具")

        print(
            json.dumps(
                weather_tool.to_openai_schema(),
                ensure_ascii=False,
                indent=2,
            )
        )
        
        weather_result = await registry.execute(
                "maps_weather",
                {"city": "北京"},
            )

        print("天气工具执行结果：")
        print(f"is_error = {weather_result.is_error}")
        print(weather_result.content)

if __name__ == "__main__":
    asyncio.run(main())
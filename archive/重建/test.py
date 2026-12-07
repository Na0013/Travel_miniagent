import asyncio
from miniagent.tools.base import Tool, ToolResult,tool

@tool
def add(a: int, b: int) -> int:
    """两数相加。

    Args:
        a: 第一个数
        b: 第二个数
    """
    return a + b

@tool
async def boom(x: int) -> str:
    """会失败的异步工具。

    Args:
        x: 随便
    """
    raise ValueError(f"故意的 {x}")

async def main():
    r1 = await add.execute(a=1, b=2)
    print("1:", repr(r1))
    print("2:", repr(await boom.execute(x=1)))
    print("3:", add.to_openai_schema())

asyncio.run(main())
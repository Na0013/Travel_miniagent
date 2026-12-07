"""工具注册表：统一管理多个工具。

为什么需要它：
    D3 的 ReAct 循环里，模型返回的是一个 ToolCall：
        ToolCall(name="get_weather", arguments={"city": "北京"})
    循环需要根据 name 找到工具、用 arguments 执行。
    注册表就是负责"按名字找工具"的那个地方。
"""

from __future__ import annotations

from miniagent.tools.base import Tool, ToolResult


class ToolRegistry:
    """工具注册表。

    核心职责：
        ① 登记 —— register(tool)
        ② 查找 —— get(name) / names()
        ③ 导出 —— to_openai_schemas() 给 API
        ④ 执行 —— execute(name, arguments)
    """

    def __init__(self) -> None:
        # 用字典存：{工具名: Tool对象}
        # 用字典而不是列表，因为查找是高频操作，dict 是 O(1)
        self._tools: dict[str, Tool] = {}

    # ---------- ① 登记 ----------

    def register(self, tool: Tool, *, replace: bool = False) -> None:
        """注册一个工具。

        重名默认报错，不静默覆盖。

        为什么？静默覆盖会造成"你以为工具是 A，实际是 B"的
        诡异 bug——改了代码没生效，很容易查半天。
        宁可启动时就炸掉。

        Args:
            tool: Tool 对象。
            replace: 显式允许覆盖（默认 False）。
        """
        if tool.name in self._tools and not replace:
            # 报错信息里列出已有的，方便定位是哪个工具重名了
            raise ValueError(
                f"工具 {tool.name!r} 已注册。"
                f"当前已注册：{self.names()}"
            )
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        """移除工具。不存在时静默返回（幂等）。"""
        # pop 带默认值 None，不存在也不报错
        self._tools.pop(name, None)

    # ---------- ② 查找 ----------

    def get(self, name: str) -> Tool:
        """按名字取工具。

        Raises:
            KeyError: 工具不存在。错误信息里列出可用工具，
                因为最常触发这个错误的是"模型幻觉出不存在的工具名"，
                列出可用清单能一眼看出问题。
        """
        if name not in self._tools:
            raise KeyError(
                f"工具 {name!r} 不存在。可用工具：{self.names()}"
            )
        return self._tools[name]

    def has(self, name: str) -> bool:
        """判断工具是否已注册。"""
        return name in self._tools

    def names(self) -> list[str]:
        """返回所有工具名（排序）。

        排序是为了输出稳定——日志、测试断言、CLI 展示时
        不会因为字典顺序变化而"看起来不一样"。
        """
        return sorted(self._tools)

    def tools(self) -> list[Tool]:
        """返回所有 Tool 对象（按名字排序）。"""
        return [self._tools[n] for n in self.names()]

    # ---------- ③ 导出 ----------

    def to_openai_schemas(self) -> list[dict]:
        """导出所有工具的 schema。

        这个列表可以直接塞给 API 的 tools 参数：

            client.chat.completions.create(
                messages=...,
                tools=registry.to_openai_schemas(),
            )
        """
        return [t.to_openai_schema() for t in self.tools()]

    # ---------- ④ 执行 ----------

    async def execute(self, name: str, arguments: dict) -> ToolResult:
        """按名字执行工具。

        这是 D3 循环里最常用的方法——因为模型返回的 ToolCall
        就是 name + arguments 两个东西。

        设计要点：任何失败都返回 ToolResult(is_error=True)，
        绝不向上抛异常。理由：
            - 工具失败对模型是"有效信息"（参数写错了），
              回喂给它往往能自己纠正。
            - 如果抛异常，整个 Agent 循环就断了。
        """
        # ① 工具不存在 —— 不抛异常，返回错误让模型重选
        if name not in self._tools:
            return ToolResult(
                content=(
                    f"工具 {name!r} 不存在。"
                    f"可用工具：{', '.join(self.names())}"
                ),
                is_error=True,
                error_type="not_found",
            )

        # ② 工具存在 —— 委托给它自己执行
        #    **arguments 把字典解包成关键字参数：
        #    {"city": "北京"} → execute(city="北京")
        return await self._tools[name].execute(**arguments)

    # ---------- 便捷方法 ----------

    def __len__(self) -> int:
        """len(registry) → 工具数量。"""
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        """'get_weather' in registry → True/False。"""
        return name in self._tools

    def __repr__(self) -> str:
        """print(registry) 时显示工具列表，方便调试。"""
        return f"<ToolRegistry {len(self._tools)} tools: {self.names()}>"
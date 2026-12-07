from __future__ import annotations
from miniagent.tools.base import Tool, ToolResult

class ToolRegistry:
    def __init__(self)->None:
        self._tools:dict[str,Tool] = {}

    def register(self,tool:Tool,*,replace:bool = False)->None:
        #先检查是否存在
        if tool.name in self._tools and not replace:
            raise ValueError(f"Tool {tool.name} 已经注册")
        self._tools[tool.name] = tool

    def unregister(self,name:str)->None:
        self._tools.pop(name,None)
    
    def get(self,name:str)->Tool:
        if name not in self._tools:
            raise KeyError(f"工具 {name!r} 不存在。可用工具：{self.names()}")   # 手册要求
        return self._tools[name]
    
    def has(self,name:str)->bool:
        return name in self._tools

    def names(self)->list[str]:
        return sorted(self._tools)

    def tools(self)->list[Tool]:
        return [self._tools[name] for name in self.names()]
    
    def to_openai_schemas(self)->list[dict]:
        return [tool.to_openai_schema() for tool in self.tools()]
    
    async def execute(self,name:str,arguments:dict)->ToolResult:
        if name not in self._tools:
            return ToolResult(
                content=f"工具 {name!r} 不存在。可用工具：{', '.join(self.names())}",
                is_error=True,
            )
        return await self._tools[name].execute(**arguments)

    def __len__(self) -> int:
        """len(registry) → 工具数量。"""
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        """'get_weather' in registry → True/False。"""
        return name in self._tools

    def __repr__(self) -> str:
        """print(registry) 时显示工具列表，方便调试。"""
        return f"<ToolRegistry {len(self._tools)} tools: {self.names()}>"
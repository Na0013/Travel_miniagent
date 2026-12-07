from typing import Protocol
from miniagent.tools.base import Tool, ToolResult
from miniagent.agents.react_agent import ReActAgent, ToolEventCallback
from miniagent.core.llm import LLMClient
from miniagent.tools.registry import ToolRegistry
# 定义一个协议，用于定义专业 Agent 的接口,专业 Agent必须要有这样的结构
"""
RunnableAgent 定义了 AgentTool 所需要的能力合同。任何提供兼容异步 run(str) -> str 方法的对象
即使没有继承 RunnableAgent，也在类型结构上符合这个合同。
"""
class RunnableAgent(Protocol):
    async def run(self, task: str) -> str:
        pass

#定义AgentTool类，用于将专业 Agent 转换为 OpenAI 的工具
class AgentTool(Tool):
    def __init__(self,name:str,description:str,agent:RunnableAgent)->None:
        self.name = name
        self.description = description
        #为什么要在初始化中加入agent参数
        #告诉这个 AgentTool：当你被调用时，应该把任务交给哪个具体的专业 Agent 对象
        self.agent = agent

    def to_openai_schema(self)->dict:
        return {
            "type":"function",
            "function":{
                "name":self.name,
                "description":self.description,
                "parameters":{
                    "type":"object",
                    "properties":{
                        "task":{
                            "type":"string",
                            "description":"交给专业 Agent 的具体任务"
                        }
                    },
                    "required":["task"]
                }
            },
        }
    
    async def execute(self, **kwargs) -> ToolResult:
        try:
            task = kwargs["task"]
            result = await self.agent.run(task)

            return ToolResult(
                content=result,
                is_error=False,
            )
        except Exception as exc:
            return ToolResult(
                content=f"专业 Agent 执行失败: {exc}",
                is_error=True,
            )

class Orchestrator:
    def __init__(
        self,
        llm: LLMClient,
        specialists: list[AgentTool],
        max_steps: int = 10,
        on_tool_event: ToolEventCallback | None = None,
    ) -> None:
        registry = ToolRegistry()

        for specialist in specialists:
            registry.register(specialist)

        self.registry = registry
        self.supervisor = ReActAgent(
            llm=llm,
            registry=registry,
            max_steps=max_steps,
            on_tool_event=on_tool_event,
        )
    async def run(self, user_input: str) -> str:
        return await self.supervisor.run(user_input)

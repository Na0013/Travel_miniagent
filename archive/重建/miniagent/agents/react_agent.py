import asyncio
from miniagent.core.message import Message, ToolCall
from miniagent.tools.registry import ToolRegistry
from miniagent.core.llm import LLMClient

class ReActAgent:
    def __init__(self,llm:LLMClient,registry:ToolRegistry,max_steps:int = 10,temperature:float = 0.0):
        self.llm = llm
        self.registry = registry
        self.max_steps = max_steps
        self.temperature = temperature

    async def run(self,user_input:str)->str:
        #肯定要先存用户的输入
        messages:list[Message] = [Message(role="user",content=user_input)]
        for step in range(self.max_steps):
            #先调模型
            response = await self.llm.complete(
                messages,
                tools=self.registry.to_openai_schemas(),
                temperature=self.temperature,
            )
            #判断出口1，模型没有调用工具
            if not response.tool_calls:
                #返回内容 
                return response.content
            #调用了工具,那就去除tool_calls
            tool_calls:list[ToolCall] = response.tool_calls #为什么要这样取出工具的信息
            #一条assistant
            messages.append(Message(role="assistant", content=response.content or "", tool_calls=tool_calls))
            #多条工具
            for tc in tool_calls:
                result = await self.registry.execute(tc.name,tc.arguments)
                # result拿到的是ToolResult对象 {content:str,is_error:bool}
                messages.append(Message(role = "tool",content = result.content or "",tool_call_id = tc.id))
               
        return (
                f"已达到最大推理轮数（{self.max_steps}），未能得出结论。"
                "请换一种问法，或调大 max_steps。"
                )
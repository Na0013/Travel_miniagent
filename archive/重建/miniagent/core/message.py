import json
from dataclasses import dataclass, field


@dataclass
class ToolCall():
    name:str
    arguments:dict
    id:str|None=None

    def to_openai_dict(self):
        return{
            "id":self.id,
            "type":"function",
            "function":{
                "name":self.name,
                "arguments":json.dumps(self.arguments, ensure_ascii=False)
            }
        }
    
    @classmethod
    def from_openai_dict(cls,data:dict):
        return  cls(
            name=data["function"]["name"],
            arguments=json.loads(data["function"]["arguments"]),
            id=data["id"]
        )

@dataclass
class Message():
    role:str
    content:str=""
    tool_calls:list[ToolCall]=field(default_factory=list)
    tool_call_id: str|None = None

    def to_openai_dict(self):
        d = {"role":self.role,"content":self.content}
        if self.tool_calls:
            d["tool_calls"]=[tc.to_openai_dict() for tc in self.tool_calls]
        if self.role == "tool": #只有tool角色需要tool_call_id
            d["tool_call_id"]=self.tool_call_id
        return d

    @classmethod
    def user(cls,content:str)->Message:
        return cls(role="user",content=content)
    
    @classmethod
    def assistant(cls,content:str = "",tool_calls:list[ToolCall] | None = None)->Message:
        return cls(role="assistant",content=content,tool_calls=tool_calls or [])

    @classmethod
    def tool_result(cls,tool_call_id:str,content:str)->Message:
        return cls(role="tool",content=content,tool_call_id=tool_call_id)

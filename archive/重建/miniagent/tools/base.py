import inspect
import json
from typing import Any
from dataclasses import dataclass, field

#============这都是对function的解析============
JSON_TYPES = {
    str:"string",
    int:"integer",
    float:"number",
    bool:"boolean",
    list:"array",
    dict:"object",
}
#返回值tuple[str, dict[str, str]]
def parse_docstring(doc:str)->tuple[str, dict[str, str]]:
    doc = doc.splitlines()
    params_part = {}
    description_part = []
    in_args = False
    for line in doc:
        line = line.strip()
        if line=="Args:":
            in_args = True
            continue
        
        if not in_args:
            #判断空行
            if line:
                description_part.append(line)
        else:
            #卡住的第一个地方
            #判断是不是空行
            if line:
                key,value = line.split(":",1)
                params_part[key.strip()]=value.strip()
    return " ".join(description_part),params_part
#转换成看得懂的
def annotation_to_schema(annotation:Any,description="")->dict:
    json_type = JSON_TYPES.get(annotation,"string")
    schema = {"type":json_type}
    if description:
        schema["description"] = description
    return schema
#构建参数
def build_parameters(func):
    #拿到函数签名
    signature = inspect.signature(func)
    _,params = parse_docstring(func.__doc__ or  "")
    properties = {}
    required = []
    for name,param in signature.parameters.items():
        properties[name] = annotation_to_schema(param.annotation,params.get(name,""))
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {"type":"object","properties":properties,"required":required}

#==================工具处理===============
@dataclass
class ToolResult:
    content:str
    is_error:bool = False

class Tool:
    def __init__(self,func):
        self.func = func
        self.name = func.__name__
        desc,_ = parse_docstring(func.__doc__ or "")
        self.description = desc
#转换成openai的schema
    def to_openai_schema(self)->dict:
        return {
            "type":"function",
            "function":{
                "name":self.name,
                "description":self.description,
                "parameters":build_parameters(self.func)
            }     
        }
    
    async def execute(self,**kwargs)->ToolResult:
        try:
            #判断这个函数是否是异步函数
            if inspect.iscoroutinefunction(self.func):
                result = await self.func(**kwargs)
            else:
                result = self.func(**kwargs)
        except Exception as e:
            #永不报错，直接返回异常给模型自己判断
            return ToolResult(content=f"Error: {e}",is_error=True)
        
        if isinstance(result,ToolResult):
            return result
        return ToolResult(str(result))
    

def tool(func):
    return Tool(func)

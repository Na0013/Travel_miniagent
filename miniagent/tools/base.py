import asyncio
import inspect
import json
from dataclasses import dataclass


#先写解析文本
def parse_docstring(doc:str)->tuple[str,dict[str,str]]:
    lines = doc.splitlines()
    description_part = []
    param_part = {}
    in_args = False
    
    for line in lines:
        stripped = line.strip()

        if stripped == "Args:":
            in_args = True
            continue
        
        if not in_args:
            if stripped:
                description_part.append(stripped)
            
        else:#到Args:下一行了
            if not stripped:
                continue
            key,value = stripped.split(":",1)
            param_part[key] = value.strip()
    return " ".join(description_part), param_part
JSON_TYPES = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
}
#再写类型注解转JSON Schema
def annotation_to_schema(annotation, description:str = ""):
    json_type = JSON_TYPES.get(annotation, "string")
    schema = {"type": json_type}
    if description:
        schema["description"] = description
    return schema

#写构建模型json要求的parameters部分
def build_parameters(func) -> dict:
    sig = inspect.signature(func)
    #sig.parameters =  {'city': <Parameter "city: str">, 'unit': <Parameter "unit: str = 'celsius'">}
    #我们要拿到具体的，比如北京，广州，具体描述，所以得解析工具文本
    _,params = parse_docstring(func.__doc__ or "")
    properties = {}
    required = []
    for name,param in sig.parameters.items():
        properties[name] = annotation_to_schema(param.annotation,params.get(name,""))
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {"type": "object", "properties": properties, "required": required}

@dataclass
class ToolResult:
#判断工具执行结果的类,包括结果内容和是否错误
    content: str              # 结果内容,或错误信息
    is_error: bool = False    # 是不是错误
    # 失败分类，供日志/评测区分：timeout / exception / not_found / mcp_error / mcp_connection / empty
    error_type: str | None = None

# 单个工具默认允许的执行时间（秒）。工具可设置实例属性 timeout 覆盖。
DEFAULT_TOOL_TIMEOUT = 30.0

#tool
class Tool:
    timeout: float = DEFAULT_TOOL_TIMEOUT

    def __init__(self,func):
        self.func = func
        self.name = func.__name__
        #需要func的docstring解析
        desc,_ = parse_docstring(func.__doc__ or "")
        self.description = desc

    def to_openai_schema(self) -> dict:
        return{
            "type": "function",
            "function":{
                "name": self.name,
                "description": self.description,
                "parameters":build_parameters(self.func)
            },
        }

    #工具执行一定是异步
    async def execute(self,**kwargs) -> ToolResult:
        """执行工具。

        要点:
        ① 调用 self.func(**kwargs)
        ② 异步函数直接 await；同步函数放到线程里，避免阻塞事件循环
        ③ 超时 → error_type="timeout"
        ④ 其他异常 → error_type="exception"
        ⑤ 关键: 不向上抛异常
        ⑥ 空结果 → error_type="empty"（不算错误，但日志要能看出来）
        """
        try:
            if inspect.iscoroutinefunction(self.func):
                result = await asyncio.wait_for(
                    self.func(**kwargs), timeout=self.timeout
                )
            else:
                # 同步工具用线程执行，否则超时无法生效（同步调用不会让出事件循环）。
                result = await asyncio.wait_for(
                    asyncio.to_thread(self.func, **kwargs), timeout=self.timeout
                )
        except asyncio.TimeoutError:
            return ToolResult(
                content=f"工具执行超时（超过 {self.timeout:g} 秒）",
                is_error=True,
                error_type="timeout",
            )
        except Exception as e:
            return ToolResult(
                content=f"工具执行失败: {e}",
                is_error=True,
                error_type="exception",
            )

        if isinstance(result, ToolResult):
            return result
        text = str(result)
        if not text.strip():
            return ToolResult(content=text, error_type="empty")
        return ToolResult(content=text)


def tool(func):
    return Tool(func)


# ---------------------------------------------------------------------------
# 自测（只有直接运行本文件时才执行，被 import 时不会跑）
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    @tool
    def get_weather(city: str, unit: str = "celsius") -> str:
        """查询指定城市的当前天气。

        Args:
            city: 城市名，如 北京
            unit: 温度单位
        """
        return "晴,25℃"

    async def main():
        # ---------- schema 生成 ----------
        print(json.dumps(get_weather.to_openai_schema(), ensure_ascii=False, indent=2))
        assert get_weather.to_openai_schema()["function"]["parameters"]["required"] == ["city"]
        print("✅ schema 生成通过")

        # ---------- execute ----------
        # ① 同步函数
        r = await get_weather.execute(city="北京")
        print("①", r.content, "| is_error =", r.is_error)
        assert r.content == "晴,25℃" and not r.is_error

        # ② 参数错 → 不崩
        r = await get_weather.execute(wrong="x")
        print("②", r.content[:60])
        assert r.is_error

        # ③ 异步函数
        @tool
        async def async_search(city: str) -> str:
            """异步搜索。

            Args:
                city: 城市名
            """
            return f"{city}：结果"

        r = await async_search.execute(city="上海")
        print("③", r.content, "| is_error =", r.is_error)
        assert r.content == "上海：结果"        # ← 这条专门抓"漏 return"的 bug

        print("\n✅ execute 通过")

    asyncio.run(main())

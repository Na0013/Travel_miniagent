import re
import json
from pydantic import BaseModel,Field,ValidationError,ConfigDict,field_validator
from enum import Enum
from miniagent.core.message import Message
#========数据契约=================
class BaseContract(BaseModel):
    #这是处理多余字段
    model_config = ConfigDict(
        extra="ignore",# 多余字段直接忽略
        str_strip_whitespace=True # 字符串自动去空格
        ) 

class TravelStyle(str,Enum):
    RELAXED = "relaxed"
    BALANCED = "balanced"
    INTENSIVE = "intensive"

class WeatherInfo(BaseContract):
    city:str
    condition:str
    temperature_c:float
    suggestion:str=""
    #对温度进行清洗，只需要整数
    @field_validator("temperature_c", mode="before")
    @classmethod
    def _strip_unit(cls,v):
        if isinstance(v,str):
            m = re.search(r"-?\d+(?:\.\d+)?", v)
            if m:
                return float(m.group())
        return v

class Attraction(BaseContract):
    name:str
    duration_hours:float = Field(gt=0,le=24)
    ticker_price:float = 0.0
    reason:str = ""

class DayPlan(BaseContract):
    day:int = Field(ge=1)
    theme:str = ""
    attractions:list[Attraction] = []
    meals:list[str] = []

class TravelPlan(BaseContract):
    destination:str
    days:int = Field(ge=1,le=30)
    style:TravelStyle = TravelStyle.BALANCED
    weather:list[WeatherInfo] = []
    itinerary:list[DayPlan] = []
    budget:float = 0.0
    tips:list[str] = []

#========工具调用=================
#去掉markdown代码块的外包装
def strip_code_fence(text: str) -> str:
    _FENCE_RE = re.compile(
        r"\s*```[a-zA-Z]*\s*\n(.*?)\n?\s*```\s*",
        re.DOTALL,
    ) 
    m = _FENCE_RE.match(text)
    if m:
        return m.group(1)
    return text.strip()

#进行路径格式化
def _format_loc(loc) -> str:
    parts:list[str] = []
    if not loc:
        return "(整个输入)"
    for item in loc:
        if isinstance(item,int):
            if parts:
                parts[-1] += f"[{item}]"
            else:
                parts.append(f"[{item}]")
        else:
            parts.append(str(item))
    return ".".join(parts)

#转成可读文本，超过80字符就截断
def _format_value(value) -> str:
    text = repr(value)
    if len(text)>80:
        text = text[:77] + "..."
    return text

_TYPE_HINTS:dict[str,str] = {
    "missing": "缺少这个字段（必填）",
    "float_parsing": "期望数字，但收到的值无法解析成数字",
    "int_parsing": "期望整数，但收到的值无法解析成整数",
    "int_type": "期望整数",
    "float_type": "期望数字",
    "string_type": "期望字符串",
    "bool_type": "期望布尔值（true/false）",
    "model_type": "期望一个 JSON 对象（{...}）",
    "list_type": "期望一个列表（[...]）",
    "dict_type": "期望一个 JSON 对象（{...}）",
    "enum": "值不在允许的选项内",
    "literal_error": "值不在允许的选项内",
    "less_than": "数值必须小于上限",
    "less_than_equal": "数值超出了上限",
    "greater_than": "数值必须大于下限",
    "greater_than_equal": "数值低于下限",
    "value_error": "值不符合预期",
    "model_error": "模型内部错误",
    "model_validation_error": "模型验证错误",
}

def format_validation_errors(model:type[BaseContract], errors:list[dict]) -> str:
    lines = [f"数据校验失败（目标结构：{model.__name__}），共 {len(errors)} 处问题："]
    for err in errors:
        #获取字段路径
        path = _format_loc(err["loc"])
        #获取错误提示
        hint = _TYPE_HINTS.get(err["type"], err["msg"])
        #把path和hint拼在一起
        line = f"  - 字段 {path}:{hint}"
        #获取实际值
        value = err.get("input")
        if value is not None and err["type"] != "missing":
            line += f"（实际收到 {_format_value(value)})"
        #如果是枚举错误，显示允许的选项
        if value is not None and err["type"] == "enum":
            expected = err.get("ctx", {}).get("expected")
            if expected:
                expected = expected.replace(" or ", " / ")
                line += f"（允许的选项：{expected}）"
        #数值边界
        for type_name, ctx_key, label in (
             ("less_than_equal", "le", "上限"),
             ("less_than", "lt", "上限（不含）"),
             ("greater_than_equal", "ge", "下限"),
             ("greater_than", "gt", "下限（不含）"),
        ):
            if err["type"] == type_name:
                limit = err.get("ctx", {}).get(ctx_key)
                if limit is not None:
                    line += f"，{label}是 {limit}"
        lines.append(line)
    lines.append("请修正后重新输出完整的 JSON")
    return "\n".join(lines)

#==============校验重试==========================
class ContractError(RuntimeError):
    def __init__(self, model, message):
        self.model = model            # 哪个模型失败的
        self.message = message        # 失败原因
        super().__init__(message)     # 让异常本身也带上 message
    

def _build_repair_prompt(original_task:str,bad_output:str,error_msg:str) -> str:
    parts = ["你上一次的输出不符合要求，请修正。", ""]

    if original_task:
        parts += ["【原始任务】",original_task,""]

    parts += ["【你上一次的输出】",bad_output.strip(),""]
    parts += ["【校验失败的原因】",error_msg,""]
    parts += ["【要求】只输出修正后的 JSON，不要任何解释文字、不要 markdown 代码块。"]
    return "\n".join(parts)

def validate_or_retry(
    model,
    raw:str,
    *,
    llm=None,
    original_task:str = "",
    max_retries:int = 2,
    temperature:float = 0.0,
):
    current = raw
    last_output = raw
    last_error = ""
    for attempt in range(max_retries + 1):
        #首先剥壳
        text = strip_code_fence(current)
        #解析JSON：
        data = None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            last_error = f"输出不是合法的 JSON：{e}\n请输出严格的 JSON。"
            data = None
        #校验
        if data is not None:
            try:
                return model.model_validate(data)
            except ValidationError as e:
                last_error = format_validation_errors(model, e.errors())
        #校验完成，对失败进行处理
        last_output = text
        if llm is None or attempt == max_retries:
            raise ContractError(model, last_error)
        #开始重新生成
        prompt = _build_repair_prompt(original_task,last_output,last_error)
        resp = llm.complete([Message.user(prompt)],temperature=temperature)
        current = resp.content or ""
    raise ContractError(model, last_error or "校验失败")




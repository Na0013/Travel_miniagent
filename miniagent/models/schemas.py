"""自己从零实现,不许看原文件。"""
import re
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator,ValidationError
from types import SimpleNamespace
import json
from miniagent.core.llm import LLMClient
from miniagent.core.message import Message
# 所有模型共享的配置:忽略多余字段 + 字符串自动去空格
class Basecontrol(BaseModel):
    model_config = ConfigDict(extra="ignore",str_strip_whitespace=True)
# ============ ① strip_code_fence ============
# 需求:把 markdown 代码块的外包装剥掉
# 输入输出:
#   '```json\n{"a": 1}\n```'        → '{"a": 1}'
#   '```\n{"a": 1}\n```'            → '{"a": 1}'
#   '{"a": 1}'                      → '{"a": 1}'      (没有代码块)
#   '  ```json\n{"a": 1}\n```  '    → '{"a": 1}'      (前后有空格)
# 提示:可以用正则,也可以用字符串方法

def strip_code_fence(text: str) -> str:
    _FENCE_RE = re.compile(
        r"\s*```[a-zA-Z]*\s*\n(.*?)\n?\s*```\s*",
        re.DOTALL,
    ) 
    m = _FENCE_RE.match(text)
    if m:
        return m.group(1)
    return text.strip()


# ============ ② _format_loc ============
# 需求:把字段路径列表拼成可读字符串
# 关键:列表里混着字符串(字段名)和整数(索引)
# 输入输出:
#   ["temperature_c"]              → "temperature_c"
#   ["itinerary", 0, "name"]       → "itinerary[0].name"
#   ["a", 0, "b", 1, "c"]          → "a[0].b[1].c"
#   []                             → "(整个输入)"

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


# ============ ③ _format_value ============
# 需求:把值转成可读文本,超过 80 字符就截断
# 输入输出:
#   "25℃"    → "'25℃'"     (带引号!能看出是字符串)
#   30       → "30"         (不带引号)
#   长字符串  → 前 77 字 + "..."
# 提示:想想哪个内置函数能给字符串加引号

def _format_value(value) -> str:
    text = repr(value)
    if len(text)>80:
        text = text[:77] + "..."
    return text


# ============ ④ 数据契约 ============
# 需求:定义旅行规划的 Pydantic 模型
#
# TravelStyle 枚举:relaxed / balanced / intensive
class TravelStyle(str,Enum):
    RELAXED = "relaxed"
    BALANCED = "balanced"
    INTENSIVE = "intensive"
#
# WeatherInfo:
#   city: str, condition: str, temperature_c: float, suggestion: str = ""
#   要求:temperature_c 可能是 "25℃" / "约28度" 这种,要能清洗成数字
class WeatherInfo(Basecontrol):
    city:str
    condition:str
    temperature_c: float
    suggestion: str = ""
    @field_validator("temperature_c", mode="before")
    @classmethod
    def _strip_unit(cls, v):
        if isinstance(v,str):
            m = re.search(r"-?\d+(?:\.\d+)?", v)
            if m:
                return float(m.group())
        return v

#
# Attraction:
#   name: str, duration_hours: float (>0 且 <=24), ticket_price: float = 0.0
class Attraction(Basecontrol):
    name:str
    duration_hours: float = Field(gt=0,le=24)
    ticket_price: float = 0.0
#
# DayPlan:
#   day: int (>=1), theme: str = "", attractions: list[Attraction] = [], meals: list[str] = []
class DayPlan(Basecontrol):
    day: int = Field(ge=1)
    theme: str = ""
    attractions: list[Attraction] = []
    meals: list[str] = []
#
# TravelPlan:
#   destination: str, days: int (1~30), style: TravelStyle = BALANCED
#   weather: list[WeatherInfo] = [], itinerary: list[DayPlan] = []
#   budget_estimate: float = 0.0, tips: list[str] = []
class TravelPlan(Basecontrol):
    destination: str
    days: int = Field(ge=1,le=30)
    style: TravelStyle = TravelStyle.BALANCED
    weather: list[WeatherInfo] = []
    itinerary: list[DayPlan] = []
    budget_estimate: float = 0.0
    tips: list[str] = []
#


class CompleteTravelPlan(TravelPlan):
    """旅行应用导出的行程必须至少包含一天。"""
    itinerary: list[DayPlan] = Field(min_length=1)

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

def format_validation_errors(model:type[Basecontrol], errors:list[dict]) -> str:
    lines = [f"数据校验失败（目标结构：{model.__name__}），共 {len(errors)} 处问题："]
    for err in errors:
        path = _format_loc(err["loc"])
        hint = _TYPE_HINTS.get(err["type"], err["msg"])
        line = f"  - 字段 {path}：{hint}"
        value = err.get("input")
        if value is not None and err["type"]!="missing":
            value = _format_value(value)
            line += f"（实际收到 {value}）"
        if err["type"] == "enum":
            expected = err.get("ctx",{}).get("expected")
            if expected:
                expected = expected.replace("or","/")
                line += f"，允许的值：{expected}"
        for type_name, ctx_key, label in (
            ("less_than_equal", "le","上限"),
            ("less_than", "lt","上限不含"),
            ("greater_than_equal", "ge","下限"),
            ("greater_than", "gt","下限不含"),
        ):
            if err["type"] == type_name:
                limit = err.get("ctx",{}).get(ctx_key)
                if limit is not None:
                    line += f"，{label}是{limit}"
        lines.append(line)
    lines.append("请修正后重新输出完整的 JSON")
    return "\n".join(lines)

def build_repair_prompt(original_task:str,bad_output:str,error_msg:str) -> str:
    parts = ["你上一次的输出不符合要求，请修正。", ""]

    if original_task:
        parts += ["【原始任务】",original_task,""]

    parts += ["【你上一次的输出】",bad_output.strip(),""]
    parts += ["【校验失败的原因】",error_msg,""]
    parts += ["【要求】只输出修正后的 JSON，不要任何解释文字、不要 markdown 代码块。"]
    return "\n".join(parts)

class ContractError(RuntimeError):
    def __init__(self, model, message):
        self.model = model
        self.message = message
        super().__init__(message)

def validate_or_retry(
    model,
    raw:str,
    *,
    llm = None,
    model_name:str = "deepseek-chat",
    original_task:str = "",
    max_retries = 2,
    temperature:float = 0.0,
    ):
    #第一步，三个信息
    current = raw
    last_output = raw
    last_error = ""
    for attempt in range(max_retries + 1):
        #剥壳
        text = strip_code_fence(current)
        #解析JSON，看是否合法
        data = None
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError) as e:
            last_error = f"输出不是合法的 JSON：{e}\n请输出严格的 JSON。"
        #校验
        #判断data，如果data是None，那证明JSON不合法，跳过校验，如果data是字典，那就就行校验
        if data is not None:
            try:
                return model.model_validate(data)
            except ValidationError as e:
                last_error = format_validation_errors(model, e.errors())
        last_output = text
        
        #判断是否继续
        if llm is None or attempt == max_retries:
            raise ContractError(model, last_error)
        
        #进行retry，重新调模型
        prompt = build_repair_prompt(original_task, last_output, last_error)
        resp = llm.chat.completions.create(
            model=model_name,
            messages=[{"role":"user","content":prompt}],
            temperature=temperature, 
        )
        current = resp.choices[0].message.content or ""
    raise ContractError(model, last_error)


async def validate_or_retry_async(
    model: type[Basecontrol],
    raw: str,
    *,
    llm: LLMClient,
    original_task: str = "",
    max_retries: int = 2,
) -> Basecontrol:
    """用现有契约校验异步模型输出，并按错误原因请求修复。"""
    current = raw
    for attempt in range(max_retries + 1):
        try:
            return validate_or_retry(model, current, max_retries=0)
        except ContractError as exc:
            if attempt == max_retries:
                raise
            prompt = build_repair_prompt(original_task, current, str(exc))
            response = await llm.complete([Message.user(prompt)], temperature=0.0)
            current = response.content

    raise AssertionError("校验循环应在成功或重试耗尽时结束")

# #============================================================================================

# def test_build_repair_prompt():
#     prompt = build_repair_prompt(
#         original_task="帮我规划北京三日游",
#         bad_output='{"destination": "北京", "days": "三天"}',
#         error_msg="数据校验失败：字段 days 期望整数（实际收到 '三天'）",
#     )
#     print(prompt)
#     print("=" * 60)

#     # 三块信息都在
#     assert "帮我规划北京三日游" in prompt          # ① 原始任务
#     assert '"days": "三天"' in prompt              # ② 上次输出
#     assert "期望整数" in prompt                    # ③ 具体错误

#     # 空 original_task 时不出现那个标签
#     prompt2 = build_repair_prompt("", "bad", "err")
#     assert "【原始任务】" not in prompt2

#     print("✅ _build_repair_prompt 通过")

# # ============ ⑤ 验收 ============
# if __name__ == "__main__":
    # test_build_repair_prompt()
    # # ①②③
    # assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    # assert strip_code_fence('{"a": 1}') == '{"a": 1}'
    # assert _format_loc(["itinerary", 0, "name"]) == "itinerary[0].name"
    # assert _format_loc([]) == "(整个输入)"
    # assert _format_value("25℃") == "'25℃'"
    # assert _format_value(30) == "30"
    # print("①②③ 通过")

    # # ④
    # w = WeatherInfo(city="北京", condition="晴", temperature_c="25℃")
    # assert w.temperature_c == 25.0
    # assert WeatherInfo(city="上海", condition="多云", temperature_c="约28度").temperature_c == 28.0



    # print("=" * 60)

    # # 1. 字段缺失
    # try:
    #     WeatherInfo.model_validate({"city": "北京", "condition": "晴"})
    # except ValidationError as e:
    #     msg = format_validation_errors(WeatherInfo, e.errors())
    #     print(msg); print()
    #     assert "缺少这个字段" in msg
    #     assert "实际收到" not in msg          # missing 不带 input

    # # 2. 类型错误
    # try:
    #     WeatherInfo.model_validate({"city": "北京", "condition": "晴", "temperature_c": "abc"})
    # except ValidationError as e:
    #     msg = format_validation_errors(WeatherInfo, e.errors())
    #     print(msg); print()
    #     assert "实际收到 'abc'" in msg

    # # 3. 枚举
    # try:
    #     TravelPlan(destination="北京", days=3, style="超级紧凑")
    # except ValidationError as e:
    #     msg = format_validation_errors(TravelPlan, e.errors())
    #     print(msg); print()
    #     assert "允许的值" in msg
    #     assert "relaxed" in msg

    # # 4. 数值越界（嵌套路径）
    # try:
    #     DayPlan.model_validate({"day": 1, "attractions": [{"name": "故宫", "duration_hours": 30}]})
    # except ValidationError as e:
    #     msg = format_validation_errors(DayPlan, e.errors())
    #     print(msg); print()
    #     assert "attractions[0].duration_hours" in msg     # 嵌套路径
    #     assert "上限" in msg                               # ← 注意是"上限"
    #     assert "24" in msg

    # # 5. 多错误
    # try:
    #     WeatherInfo.model_validate({"temperature_c": "abc"})
    # except ValidationError as e:
    #     msg = format_validation_errors(WeatherInfo, e.errors())
    #     print(msg); print()
    #     assert "共 3 处问题" in msg

    # print("=" * 60)
    # print("✅ format_validation_errors 全部通过")

    #     # ============ validate_or_retry 测试 ============
    

    # class FakeClient:
    #     def __init__(self, responses):
    #         self._responses = list(responses)
    #         self.calls = []
    #         self.chat = SimpleNamespace(
    #             completions=SimpleNamespace(create=self._create)
    #         )
    #     def _create(self, **kwargs):
    #         self.calls.append(kwargs)
    #         return SimpleNamespace(choices=[SimpleNamespace(
    #             message=SimpleNamespace(content=self._responses.pop(0))
    #         )])

    # GOOD = '{"destination": "北京", "days": 3, "style": "relaxed"}'
    # BAD = '{"destination": "北京", "days": "三天", "style": "relaxed"}'

    # # ① 第一次就对
    # fake = FakeClient([])
    # plan = validate_or_retry(TravelPlan, GOOD, llm=fake)
    # assert plan.days == 3
    # assert len(fake.calls) == 0
    # print("① 首次成功")

    # # ② 重试一次后成功
    # fake = FakeClient([GOOD])
    # plan = validate_or_retry(TravelPlan, BAD, llm=fake, original_task="规划旅行")
    # assert plan.days == 3
    # assert len(fake.calls) == 1
    # print("② 重试成功")

    # # ③ 重试耗尽 → 抛异常
    # fake = FakeClient([BAD, BAD, BAD])
    # try:
    #     validate_or_retry(TravelPlan, BAD, llm=fake, max_retries=2)
    #     assert False, "应该抛异常"
    # except ContractError:
    #     pass
    # assert len(fake.calls) == 2
    # print("③ 重试耗尽抛异常")

    # # ④ 不传 llm → 直接抛
    # try:
    #     validate_or_retry(TravelPlan, BAD)
    #     assert False, "应该抛异常"
    # except ContractError:
    #     pass
    # print("④ 纯校验模式")

    # # ⑤ markdown 包裹
    # plan = validate_or_retry(TravelPlan, f"```json\n{GOOD}\n```")
    # assert plan.destination == "北京"
    # print("⑤ markdown 剥壳")

    # # print("✅ validate_or_retry 通过")

    # class BaseContract(BaseModel):
    #     model_config = ConfigDict(extra="ignore")

    # class Plan(BaseContract):
    #     destination: str
    #     days: int = Field(ge=1, le=30)
    # # ---- 假的 LLM 客户端 ----
    # class FakeClient:
    #     def __init__(self, responses):
    #         self._responses = list(responses)
    #         self.calls = []
    #         self.chat = SimpleNamespace(
    #             completions=SimpleNamespace(create=self._create)
    #         )

    #     def _create(self, **kwargs):
    #         self.calls.append(kwargs)
    #         return SimpleNamespace(choices=[SimpleNamespace(
    #             message=SimpleNamespace(content=self._responses.pop(0))
    #         )])

    # GOOD = '{"destination": "北京", "days": 3}'
    # BAD = '{"destination": "北京", "days": "三天"}'

    # # ① 第一次就对 → 不调 LLM
    # fake = FakeClient([])
    # plan = validate_or_retry(Plan, GOOD, llm=fake)
    # assert plan.days == 3
    # assert len(fake.calls) == 0
    # print("① 首次成功")

    # # ② 第一次错,第二次对 → 调 1 次 LLM
    # fake = FakeClient([GOOD])
    # plan = validate_or_retry(Plan, BAD, llm=fake, original_task="规划北京")
    # assert plan.days == 3
    # assert len(fake.calls) == 1
    # print("② 重试后成功")

    # # ③ 重试提示里有具体错误
    # fake = FakeClient([GOOD])
    # validate_or_retry(Plan, BAD, llm=fake, original_task="规划北京")
    # prompt = fake.calls[0]["messages"][0]["content"]
    # assert "days" in prompt
    # assert "三天" in prompt
    # print("③ 修复提示含具体错误")

    # # ④ 一直错 → 抛异常,且只调 max_retries 次
    # fake = FakeClient([BAD, BAD, BAD])
    # try:
    #     validate_or_retry(Plan, BAD, llm=fake, max_retries=2)
    #     assert False, "应该抛异常"
    # except ContractError:
    #     pass
    # assert len(fake.calls) == 2
    # print("④ 重试耗尽抛异常")

    # # ⑤ 不传 llm → 直接抛,不重试
    # fake = FakeClient([])
    # try:
    #     validate_or_retry(Plan, BAD)
    #     assert False
    # except ContractError:
    #     pass
    # print("⑤ 纯校验模式")

    # # ⑥ markdown 包裹也能处理
    # plan = validate_or_retry(Plan, f"```json\n{GOOD}\n```")
    # assert plan.destination == "北京"
    # print("⑥ markdown 剥壳")

    # # ⑦ 不是 JSON 也能重试
    # fake = FakeClient([GOOD])
    # plan = validate_or_retry(Plan, "这不是JSON", llm=fake)
    # assert plan.days == 3
    # assert len(fake.calls) == 1
    # print("⑦ JSON 解析失败也能重试")

    # # ⑧ max_retries=0 → 不重试
    # fake = FakeClient([])
    # try:
    #     validate_or_retry(Plan, BAD, llm=fake, max_retries=0)
    #     assert False
    # except ContractError:
    #     pass
    # assert len(fake.calls) == 0
    # print("⑧ max_retries=0")

    # print("\n✅ validate_or_retry 全部通过")

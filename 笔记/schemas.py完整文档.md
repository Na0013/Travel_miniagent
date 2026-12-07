# schemas.py 完整文档 + 复盘笔记

> 文件：`miniagent/models/schemas.py`（474 行）
> 覆盖：数据契约 + 错误翻译 + 校验重试
> 测试：`tests/test_contracts.py`（10 个）+ `tests/test_schemas.py` 相关部分
>
> **这份文档结合了实际开发过程中踩过的坑和讨论。**

---

# 目录

```
第一部分  这个文件解决什么问题
第二部分  数据契约（4 个模型 + 1 个基类）
第三部分  strip_code_fence —— 剥 markdown
第四部分  _format_loc —— 字段路径
第五部分  _format_value —— 值的显示
第六部分  _TYPE_HINTS —— 错误类型翻译表
第七部分  format_validation_errors —— 错误翻译主体
第八部分  build_repair_prompt —— 构造修复提示
第九部分  ContractError —— 自定义异常
第十部分  validate_or_retry —— 校验重试主循环
第十一部分  贯穿全文的设计原则
第十二部分  踩过的坑清单
第十三部分  面试可讲点
```

---

# 第一部分：这个文件解决什么问题

## 问题

**让模型返回结构化输出时，它经常不听话：**

```python
# ① 字段类型错
'{"destination": "北京", "days": "三天"}'          # days 应该是数字

# ② 缺字段
'{"destination": "北京"}'                          # 没有 days

# ③ 被 markdown 包裹
'```json\n{"destination": "北京", "days": 3}\n```'

# ④ 根本不是 JSON
'好的，我帮你规划：北京三日游...'

# ⑤ 多了字段
'{"destination": "北京", "days": 3, "humidity": 40}'

# ⑥ 数值越界
'{"destination": "北京", "days": 99}'              # 上限 30

# ⑦ 枚举值瞎编
'{"destination": "北京", "days": 3, "style": "超级紧凑"}'

# ⑧ 数值带单位
'{"city": "北京", "temperature_c": "25℃"}'         # 应该是 25
```

## 三层防线

```
① 契约       Pydantic 模型定义"什么叫合法"
              ↓
② 校验+重试   validate_or_retry（失败时把具体错误回喂给模型）
              ↓
③ 兜底       调用方捕获 ContractError 后降级
```

## 核心认知

> **错误信息越具体，模型自我修正的成功率越高。**
>
> "格式不对" → 模型瞎猜，可能又错一遍
> "字段 days 期望整数，实际收到 '三天'" → 模型基本一次改对

**这句话是整个文件存在的理由，也是简历里那句"校验 + 重试 + 兜底"的实质。**

---

# 第二部分：数据契约

## 2.1 `Basecontrol` —— 所有模型的基类

```python
class Basecontrol(BaseModel):
    model_config = ConfigDict(
        extra="ignore",              # 多余字段直接忽略,不报错
        str_strip_whitespace=True,   # 字符串自动去空格
    )
```

### `extra="ignore"` 解决什么

**模型经常自作主张加字段：**

```json
{"destination": "北京", "days": 3, "humidity": 40}
```

**`humidity` 不在契约里。有三种处理方式：**

| 值 | 行为 | 说明 |
|---|---|---|
| `"ignore"` | 忽略多余字段 | **Pydantic v2 默认值** |
| `"forbid"` | 报错 | 严格模式 |
| `"allow"` | 保留为额外属性 | 少用 |

**为什么选 `ignore`：** 多一个无关字段不影响数据可用性，报错反而会让整个流程失败重来。

**⚠️ 注意：`ignore` 本来就是 v2 的默认行为，显式写出来不影响功能。**

**但显式写有两个价值：**

1. **明确表达意图** —— 读代码的人知道你考虑过
2. **防止将来默认值变化** —— 万一 v3 改了

**面试可以讲："我显式配置了 `extra='ignore'`，因为模型会自作主张加字段。"**

### `str_strip_whitespace=True`

**模型返回的字符串常带前后空格：**

```python
WeatherInfo(city="  北京  ", condition=" 晴 ")
# w.city      → "北京"     ← 自动去掉
# w.condition → "晴"
```

### ⚠️ 命名问题

**当前叫 `Basecontrol`，建议改成 `BaseContract`（驼峰规范）。**

**另外建议把说明写进 docstring：**

```python
class BaseContract(BaseModel):
    """所有数据契约的基类。

    为什么 extra="ignore"：
        模型经常自作主张多加字段，例如
        {"destination": "北京", "days": 3, "humidity": 40}
        humidity 不在契约里。直接忽略而不是报错。
    """
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
```

---

## 2.2 `TravelStyle` —— 枚举

```python
class TravelStyle(str, Enum):
    RELAXED = "relaxed"
    BALANCED = "balanced"
    INTENSIVE = "intensive"
```

### 为什么继承 `str, Enum` 两个父类

**只继承 `Enum` 会怎样：**

```python
class TravelStyle(Enum):
    RELAXED = "relaxed"

TravelStyle.RELAXED == "relaxed"       # False（枚举成员不等于字符串）
json.dumps(TravelStyle.RELAXED)        # ❌ TypeError：不是 JSON 可序列化的
```

**加上 `str` 之后：**

```python
class TravelStyle(str, Enum):
    RELAXED = "relaxed"

TravelStyle.RELAXED == "relaxed"       # ✅ True
json.dumps(TravelStyle.RELAXED)        # ✅ '"relaxed"'
```

**枚举成员本身就是字符串，能直接 JSON 序列化。**

### 为什么需要枚举

**拦住模型编造的值：**

```python
TravelPlan(destination="北京", days=3, style="超级紧凑")
# → ValidationError: Input should be 'relaxed', 'balanced' or 'intensive'
```

**如果写成 `style: str`，任何字符串都能通过，模型编一个你也发现不了。**

---

## 2.3 `WeatherInfo` —— 唯一带 validator 的模型

```python
class WeatherInfo(Basecontrol):
    city: str
    condition: str
    temperature_c: float          # ← 模型爱写成 "25℃"
    suggestion: str = ""

    @field_validator("temperature_c", mode="before")
    @classmethod
    def _strip_unit(cls, v):
        if isinstance(v, str):
            m = re.search(r"-?\d+(?:\.\d+)?", v)     # 抠出第一个数字
            if m:
                return float(m.group())
        return v
```

### `mode="before"` 是关键

| 部分 | 意思 |
|---|---|
| `"temperature_c"` | 只对这个字段生效 |
| **`mode="before"`** | **在类型转换之前**执行 |

**为什么必须 `before`？**

```python
# 默认是 mode="after"（类型转换【之后】）
# 但 "25℃" 转 float 这一步就已经失败了
# → validator 根本执行不到
```

**必须在"转换失败之前"拦截。**

### 正则 `r"-?\d+(?:\.\d+)?"`

| 片段 | 意思 |
|---|---|
| `-?` | 可选负号 |
| `\d+` | 一个或多个数字 |
| `(?:\.\d+)?` | 可选的小数部分 |

**`(?:...)` 是非捕获组 —— 只分组不提取。**

**各种输入的处理：**

```python
"25℃"     → "25"         → 25.0
"约28度"   → "28"         → 28.0      ← 前面的"约"被跳过
"-5°C"    → "-5"         → -5.0      ← 负号保留
"25.5度"   → "25.5"       → 25.5
"abc"     → None         → 原样返回,让 Pydantic 报错
```

**为什么用正则而不是 `v.replace("℃", "")`？**

```python
"25℃".replace("℃", "")      # → "25"      ✅
"约28度".replace("℃", "")    # → "约28度"   ❌ 没处理"度"和"约"
```

**正则一次覆盖所有变体。**

### `if isinstance(v, str)` 为什么需要

**因为模型有时给数字、有时给字符串：**

```json
{"temperature_c": 25}       ← 已经是数字，不用处理
{"temperature_c": "25℃"}    ← 字符串，要清洗
```

### 匹配失败时为什么 `return v` 而不是抛异常

**因为要让 Pydantic 抛标准的 `ValidationError`。**

**如果在这里 `raise ValueError`，错误信息格式就和 Pydantic 的不一样 —— 后面 `format_validation_errors` 就没法统一处理。**

---

## 2.4 `Attraction` / `DayPlan` / `TravelPlan`

```python
class Attraction(Basecontrol):
    name: str
    duration_hours: float = Field(gt=0, le=24)
    ticket_price: float = 0.0

class DayPlan(Basecontrol):
    day: int = Field(ge=1)
    theme: str = ""
    attractions: list[Attraction] = []      # ← 嵌套
    meals: list[str] = []

class TravelPlan(Basecontrol):
    destination: str
    days: int = Field(ge=1, le=30)
    style: TravelStyle = TravelStyle.BALANCED
    weather: list[WeatherInfo] = []         # ← 嵌套
    itinerary: list[DayPlan] = []           # ← 嵌套
    budget_estimate: float = 0.0
    tips: list[str] = []
```

### `Field` 的约束参数

| 参数 | 意思 |
|---|---|
| `gt` | greater than（>） |
| `ge` | greater or equal（>=） |
| `lt` | less than（<） |
| `le` | less or equal（<=） |

```python
Attraction(name="故宫", duration_hours=3)      # ✅
Attraction(name="故宫", duration_hours=0)      # ❌ 0 不 > 0
Attraction(name="故宫", duration_hours=30)     # ❌ 30 > 24
```

**这是"业务约束"** —— 一天只有 24 小时。

### 嵌套模型：Pydantic 会自动深入校验

```python
DayPlan(day=1, attractions=[{"name": "故宫", "duration_hours": 30}])
# → ValidationError，错误定位到 attractions[0].duration_hours
```

**这就是 `_format_loc` 要处理嵌套路径的原因。**

### ⚠️ 重要区别：Pydantic 和 dataclass 的可变默认值

```python
# Pydantic —— 可以直接写 []
attractions: list[Attraction] = []          # ✅ 安全

# dataclass（D1 的 message.py）—— 必须用 factory
tool_calls: list[ToolCall] = []                          # ❌ 所有实例共享!
tool_calls: list[ToolCall] = field(default_factory=list)  # ✅
```

**Pydantic 会自动为可变默认值做深拷贝，dataclass 不会。**

---

# 第三部分：`strip_code_fence`

```python
def strip_code_fence(text: str) -> str:
    _FENCE_RE = re.compile(
        r"\s*```[a-zA-Z]*\s*\n(.*?)\n?\s*```\s*",
        re.DOTALL,
    )
    m = _FENCE_RE.match(text)
    if m:
        return m.group(1)          # ← 取捕获组
    return text.strip()
```

## 作用：剥壳，不是"转换"

**输入是字符串，输出也是字符串** —— 只是去掉外包装：

```
输入:  "```json\n{\"a\": 1}\n```"       ← 带 markdown 包装
输出:  "{\"a\": 1}"                      ← 纯 JSON
```

**类比：带壳花生 → 剥壳 → 花生米（还是花生）。**

## 为什么需要

**模型返回 JSON 时几乎总会加代码块。直接 `json.loads` 会失败：**

```python
json.loads('```json\n{"a": 1}\n```')
# → JSONDecodeError: Expecting value: line 1 column 1 (char 0)
#                   ↑ 第一个字符是 ` 而不是 {
```

## 正则逐段拆

```
r"\s*```[a-zA-Z]*\s*\n(.*?)\n?\s*```\s*"
```

| 片段 | 意思 |
|---|---|
| `\s*` | 开头可能有空白 |
| ` ``` ` | 三个反引号 |
| `[a-zA-Z]*` | 语言标记（json / JSON / 无） |
| `\s*\n` | 空白 + 换行 |
| **`(.*?)`** | **捕获内容（非贪婪）** |
| `\n?` | 结尾可能有换行 |
| `\s*` ``` `\s*` | 收尾 |

## 两个关键点

**① `re.DOTALL`**

**没有它，`.` 不匹配换行 → 多行 JSON 会匹配失败。**

**② `.*?` 的 `?`（非贪婪）**

```python
# 贪婪 (.*)   → 匹配到【最后】一个 ```
# 非贪婪 (.*?) → 匹配到【最近】一个 ```
```

## 三种输入都要处理

```python
strip_code_fence('```json\n{"a": 1}\n```')      # → '{"a": 1}'
strip_code_fence('{"a": 1}')                    # → '{"a": 1}'    ← 没代码块
strip_code_fence('  ```json\n{"a": 1}\n```  ')  # → '{"a": 1}'    ← 前后空格
```

**第 2 种最重要** —— 不能假设模型一定会加代码块。

## ⚠️ 踩过的坑：`sub("")` vs `match+group`

**最初的错误写法：**

```python
return _FENCE_RE.sub("", text)
#                    ↑↑ 用空字符串替换 → 整个代码块被删掉,结果空字符串!
```

**正确写法：**

```python
# 方式 A：用捕获组替换
_FENCE_RE.sub(r"\1", text)

# 方式 B（推荐）：直接取捕获组，最直观
m = _FENCE_RE.match(text)
return m.group(1) if m else text.strip()
```

**`sub` 是"替换"，`match + group` 是"提取" —— 语义完全不同。**

## 改进点

**`_FENCE_RE` 应该提到模块级**（现在每次调用都重新 `compile`）：

```python
_FENCE_RE = re.compile(r"...", re.DOTALL)     # 模块顶部


def strip_code_fence(text: str) -> str:
    m = _FENCE_RE.match(text)
    ...
```

**虽然 Python 有正则缓存，但显式放外面是惯例，也更快。**

---

# 第四部分：`_format_loc`

```python
def _format_loc(loc) -> str:
    """把 Pydantic 的 loc 路径拼成可读形式。

        ("temperature_c",)                         → "temperature_c"
        ("itinerary", 0, "attractions", 0, "name") → "itinerary[0].attractions[0].name"
        ()                                         → "(整个输入)"
    """
    parts: list[str] = []
    if not loc:
        return "(整个输入)"
    for item in loc:
        if isinstance(item, int):
            if parts:
                parts[-1] += f"[{item}]"
            else:
                parts.append(f"[{item}]")
        else:
            parts.append(str(item))
    return ".".join(parts)
```

## `loc` 混着两种东西

```python
["temperature_c"]                                     # 字符串：字段名
["itinerary", 0, "attractions", 0, "duration_hours"]  # 混着整数：列表索引
[]                                                    # 空
```

**`isinstance(item, int)` 就是用来区分这两种的。**

## 空路径的情况

**什么时候 `loc` 是空的？**

```python
WeatherInfo.model_validate("这不是字典")
# → {
#     "type": "model_type",
#     "loc": [],        ← 空!错误不在"某个字段"上
#   }
```

**整个输入都不是字典 → 没有字段路径可拼 → 返回 `"(整个输入)"`。**

**`if not loc` 同时处理 `[]` 和 `None`（两者都是 falsy）。**

**⚠️ 这个空判断在开发时被漏掉过** —— 测试 `_format_loc([]) == "(整个输入)"` 失败，才发现。

**教训：边界情况写的时候最容易跳过，但错误信息恰恰经常出现在边界上。**

## 拼接逻辑：`parts[-1] += ...`

```python
item="itinerary" (str) → parts = ["itinerary"]
item=0 (int)           → parts[-1] += "[0]" → parts = ["itinerary[0]"]   ← 接在后面
item="attractions" (str)→ parts = ["itinerary[0]", "attractions"]        ← 新起一段
item=0 (int)           → parts = ["itinerary[0]", "attractions[0]"]
item="name" (str)      → parts = ["itinerary[0]", "attractions[0]", "name"]

join(".") → "itinerary[0].attractions[0].name"
```

**索引追加到前一个元素，字段名新起一段。**

**`if parts:` 那个分支是防御** —— 万一 `loc` 以整数开头（理论上不该发生）。

---

# 第五部分：`_format_value`

```python
def _format_value(value) -> str:
    """把错误里的实际值转成可读文本（太长就截断）。

    repr() 能让字符串带上引号，一眼看出类型：
        repr("25℃")  → "'25℃'"   （带引号 = 字符串）
        repr(30)      → "30"      （不带引号 = 数字）
    """
    text = repr(value)
    if len(text) > 80:
        text = text[:77] + "..."
    return text
```

## `repr()` vs `str()`

| 输入 | `str()` | `repr()` | 哪个清楚 |
|---|---|---|---|
| `"25℃"` | `25℃` | `'25℃'` | **repr**（看出是字符串） |
| `25` | `25` | `25` | 一样 |
| `""` | （空） | `''` | **repr** |
| `"  "` | （看不见） | `'  '` | **repr** |
| `"a\nb"` | 换行看不出 | `'a\nb'` | **repr** |
| `None` | `None` | `None` | 一样 |

**结论：字符串类型上 `repr` 明显更好，其他情况不差。**

### ⚠️ 要诚实：这个收益是边际的

**在"期望数字"这种错误里，你已经说了期望什么、也说了实际值。引号只是锦上添花。**

**真正关键的是（按重要性）：**

| 优先级 | 信息 |
|---|---|
| 🔴 1 | **哪个字段错了** |
| 🔴 2 | **期望什么** |
| 🔴 3 | **实际收到什么** |
| 🟢 4 | 值的类型（引号） |

**面试别把引号说得太重要** —— 更好的说法是"`repr` 主要方便**调试**，顺带对模型有点帮助"。

## 80 字符截断

```python
if len(text) > 80:
    text = text[:77] + "..."      # 77 + 3 = 80
```

**为什么需要？** `input` 可能是大对象：

```python
repr({"day": 1, "theme": "古迹", "attractions": [{...}, {...}], "meals": [...]})
# → 可能几百上千字符
```

**不截断的后果：**

| 问题 | 严重程度 |
|---|---|
| 烧 token | ⚠️⚠️ |
| **淹没重点**（模型在一堆数据里找不到哪错了） | ⚠️⚠️⚠️ |
| 可能被 API 截断（反而丢关键信息） | ⚠️⚠️⚠️ |

## ⚠️ 截断的边界问题（review 时发现）

**质疑：如果关键信息在 80 字符之后呢？**

**答案：风险比想象小，因为关键信息**不在**被截断的部分里：**

| 信息 | 来源 | 会截断吗 |
|---|---|---|
| 哪个字段错了 | `_format_loc` | ❌ 不截断 |
| 期望什么 | `_TYPE_HINTS` 固定文案 | ❌ 不截断 |
| **实际收到的值** | `_format_value` | ✅ **会截断** |

**而"实际值"一旦大到要截断，通常说明它是大对象 —— 内容对"改错"帮助有限。**

**可选改法（保留首尾）：**

```python
if len(text) > 80:
    text = text[:40] + " ... " + text[-37:]
# 关键信息可能在末尾（比如 dict 的最后几项）
```

## ⚠️ `repr(None)` 的坑

```python
repr(None)     # → "None"      ← 这是【字符串】,不是 None!
```

**所以判断必须放在调用**前**：**

```python
value = err.get("input")
if value is not None:          # ← 判原始值,不判 repr 的结果
    line += f"（实际收到 {_format_value(value)}）"
```

**如果先 `repr` 再判断，`repr(None)` 得到的 `"None"` 是非空字符串（真值），会拼出"实际收到 None"这种废话。**

---

# 第六部分：`_TYPE_HINTS`

```python
_TYPE_HINTS: dict[str, str] = {
    # 缺失
    "missing": "缺少这个字段（必填）",
    # 类型不符
    "float_parsing": "期望数字，但收到的值无法解析成数字",
    "int_parsing": "期望整数，但收到的值无法解析成整数",
    "int_type": "期望整数",
    "float_type": "期望数字",
    "string_type": "期望字符串",
    "bool_type": "期望布尔值（true/false）",
    "model_type": "期望一个 JSON 对象（{...}）",
    "list_type": "期望一个列表（[...]）",
    "dict_type": "期望一个 JSON 对象（{...}）",
    # 取值不合法
    "enum": "值不在允许的选项内",
    "literal_error": "值不在允许的选项内",
    # 数值范围
    "less_than": "数值必须小于上限",
    "less_than_equal": "数值超出了上限",
    "greater_than": "数值必须大于下限",
    "greater_than_equal": "数值低于下限",
    # 其他
    "value_error": "值不符合预期",
    "model_error": "模型内部错误",
    "model_validation_error": "模型验证错误",
}
```

## 为什么需要

**Pydantic 的原生错误是英文、面向程序员的：**

```python
{
    "type": "float_parsing",
    "msg": "Input should be a valid number, unable to parse string as a number",
    "url": "https://errors.pydantic.dev/2.13/v/float_parsing",
}
```

**这张表把 `type` 翻译成模型能懂的中文。**

**用法：**

```python
hint = _TYPE_HINTS.get(err["type"], err["msg"])
#                     ↑ 查表          ↑ 兜底（英文）
```

## 分组的意义

**分组（缺失 / 类型不符 / 取值不合法 / 数值范围）不是为了代码能跑，是为了**你能检查覆盖全不全**。**

**比如"数值范围"那组覆盖了四种：**

```
less_than           <
less_than_equal     <=
greater_than        >
greater_than_equal  >=
```

**漏掉一个，那种错误就退化成英文。**

## `int_parsing` vs `int_type` 的区别

```python
DayPlan(day="abc")       # → int_parsing（尝试解析但失败了）
DayPlan(day=[1, 2])      # → int_type（类型根本不是数字）
```

**Pydantic 用不同的 `type` 代码表示这两种情况，都要覆盖。**

## 兜底机制

```python
_TYPE_HINTS.get(err["type"], err["msg"])
```

**表里没有的类型 → 用英文 `msg` 兜底。**

**为什么安全？**

```
新版本 Pydantic 加了新错误类型
   ↓
_TYPE_HINTS 里没有
   ↓
用英文 msg 兜底 → 模型能看懂大概（大模型对英文一样熟）
   ↓
不会崩，只是提示质量差一点
```

**这就是"优雅降级"** —— 和 `annotation_to_schema` 里的 `JSON_TYPES.get(annotation, "string")` 是同一个模式。

## 可补充的类型

**当前 19 条，可以再补：**

```python
"string_too_short": "字符串太短",
"string_too_long": "字符串太长",
"too_short": "列表元素太少",
"too_long": "列表元素太多",
"json_invalid": "不是合法的 JSON",
```

---

# 第七部分：`format_validation_errors`

```python
def format_validation_errors(model, errors: list[dict]) -> str:
    lines = [f"数据校验失败（目标结构：{model.__name__}），共 {len(errors)} 处问题："]

    for err in errors:
        path = _format_loc(err["loc"])
        hint = _TYPE_HINTS.get(err["type"], err["msg"])
        line = f"  - 字段 {path}：{hint}"

        # 补"实际收到的值"
        value = err.get("input")
        if value is not None and err["type"] != "missing":
            value = _format_value(value)
            line += f"（实际收到 {value}）"

        # 枚举错误：列出允许的值
        if err["type"] == "enum":
            expected = err.get("ctx", {}).get("expected")
            if expected:
                expected = expected.replace("or", "/")
                line += f"，允许的值：{expected}"

        # 数值越界：补上具体限制
        for type_name, ctx_key, label in (
            ("less_than_equal", "le", "上限"),
            ("less_than", "lt", "上限不含"),
            ("greater_than_equal", "ge", "下限"),
            ("greater_than", "gt", "下限不含"),
        ):
            if err["type"] == type_name:
                limit = err.get("ctx", {}).get(ctx_key)
                if limit is not None:
                    line += f"，{label}是{limit}"

        lines.append(line)

    lines.append("请修正后重新输出完整的 JSON")
    return "\n".join(lines)
```

## 理解框架：三块信息

**这是理解这个函数的钥匙：**

```
字段 temperature_c        期望数字...              实际收到 'abc'
     ↑                        ↑                        ↑
   哪里错了                错在哪                  现在是什么
   (_format_loc)        (_TYPE_HINTS)          (_format_value)
```

**主干就是这三块，后面两个 `if` 是"按错误类型补充可操作信息"。**

## 逐段分析

### 标题行

```python
lines = [f"数据校验失败（目标结构：{model.__name__}），共 {len(errors)} 处问题："]
```

**为什么必须说"共 N 处"？**

```
不说 → 模型看到"字段 days 缺了" → 只补 days,又忘了 style
说   → 模型知道有 2 处 → 一次全改
```

### 主干：三块信息

```python
path = _format_loc(err["loc"])                      # 哪里错了
hint = _TYPE_HINTS.get(err["type"], err["msg"])     # 错在哪
line = f"  - 字段 {path}：{hint}"
```

**`"  - "` 前缀是缩进 + 列表符号，让多条错误看起来是列表。**

### 补充 ①：实际收到的值

```python
value = err.get("input")
if value is not None and err["type"] != "missing":
    line += f"（实际收到 {_format_value(value)}）"
```

**两个判断各防一件事：**

| 判断 | 防什么 |
|---|---|
| `value is not None` | 有些错误没有 `input` 键；且 `repr(None)` 会得到字符串 `"None"` |
| `err["type"] != "missing"` | **`missing` 的 `input` 是父对象，会误导模型** |

**`missing` 的具体问题：**

```python
{
    "type": "missing",
    "loc": ["temperature_c"],                              # 说这个字段缺了
    "input": {"city": "北京", "condition": "晴"},            # 但 input 是整个对象!
}
```

**不排除的话：**

```
字段 temperature_c：缺少这个字段（必填）（实际收到 {'city': '北京', 'condition': '晴'})
                                                  ↑ 模型困惑:"我明明给了 city 和 condition 啊?"
```

**这是开发时调试出来的坑。**

### 补充 ②：枚举允许值

```python
if err["type"] == "enum":
    expected = err.get("ctx", {}).get("expected")
    if expected:
        expected = expected.replace("or", "/")
        line += f"，允许的值：{expected}"
```

**为什么：**

```
不加 → "值不在允许的选项内"          模型:那应该填什么?
加   → "允许的值：'relaxed', ..."    模型:哦,填这三个之一
```

**⚠️ `.get("ctx", {}).get(...)` 的链式结构是关键：**

```python
err.get("ctx", {}).get("expected")
#   ↑ 不存在时返回 {}      ↑ 在 {} 上取 → None
```

**为什么给 `{}` 而不是让第一个 `.get()` 返回 `None`？**

```python
err.get("ctx").get("expected")
#   ↑ 返回 None
#   None.get(...) → ❌ AttributeError
```

**`{}` 是"能继续调 `.get()` 的桥梁" —— 这叫**空对象模式**。**

**⚠️ `replace("or", "/")` 有隐患** —— 没有空格，如果枚举值本身含 "or" 会被误替换：

```python
"'north', 'south' or 'east'".replace("or", "/")
# → "'n/ th', 'south' / 'east'"     ← 坏了!
```

**更安全：`replace(" or ", " / ")`（带空格）。**

### 补充 ③：数值边界（数据驱动）

```python
for type_name, ctx_key, label in (
    ("less_than_equal", "le", "上限"),
    ...
):
    if err["type"] == type_name:
        limit = err.get("ctx", {}).get(ctx_key)
        if limit is not None:
            line += f"，{label}是{limit}"
```

**如果不用循环，要写四个 `if`：**

```python
if err["type"] == "less_than_equal":
    line += f"，上限是 {err.get('ctx', {}).get('le')}"
if err["type"] == "less_than":
    line += f"，上限不含是 {err.get('ctx', {}).get('lt')}"
# ... 还有两个
```

**16 行，逻辑重复 4 遍。**

**用循环：把**变化的部分**（类型名 / ctx键 / 显示标签）抽成数据，**不变的部分**（判断+拼接）只写一次。**

**好处：加新类型只改一行数据：**

```python
("multiple_of", "multiple_of", "必须是倍数"),
```

**这叫"数据驱动编程"。**

## 完整输出示例

```
数据校验失败（目标结构：TravelPlan），共 3 处问题：
  - 字段 days：期望整数，但收到的值无法解析成整数（实际收到 '三天'）
  - 字段 style：值不在允许的选项内（实际收到 '超级紧凑'），允许的值：'relaxed', 'balanced' / 'intensive'
  - 字段 itinerary[0].day：数值低于下限（实际收到 0），下限是 1
请修正后重新输出完整的 JSON
```

**模型看到这三条具体问题，一次就能全改对。**

---

# 第八部分：`build_repair_prompt`

```python
def build_repair_prompt(original_task: str, bad_output: str, error_msg: str) -> str:
    parts = ["你上一次的输出不符合要求，请修正。", ""]

    if original_task:
        parts += ["【原始任务】", original_task, ""]

    parts += ["【你上一次的输出】", bad_output.strip(), ""]
    parts += ["【校验失败的原因】", error_msg, ""]
    parts += ["【要求】只输出修正后的 JSON，不要任何解释文字、不要 markdown 代码块。"]

    return "\n".join(parts)
```

## 三要素缺一不可

| 要素 | 不加会怎样 |
|---|---|
| **① 原始任务** | 模型忘了要干什么，可能生成完全不同的内容 |
| **② 上次输出** | 模型不知道自己写了什么，可能重新写一份而不是修正 |
| **③ 具体错误** | 模型不知道错在哪，可能又错一遍 |

**这就是它和 `format_validation_errors` 的**分工**：**

| 函数 | 只负责 | 输入 |
|---|---|---|
| `format_validation_errors` | 把错误翻译成人话 | Pydantic 错误列表 |
| `build_repair_prompt` | 把三样东西拼成完整请求 | 任务 + 上次输出 + 错误说明 |

**`error_msg` 参数**就是** `format_validation_errors` 的返回值。**

**为什么拆开？因为 `format_validation_errors` 可以单独用（打印给人看、写日志），而 `build_repair_prompt` 需要上下文。**

## 实际输出

```
你上一次的输出不符合要求，请修正。

【原始任务】
帮我规划北京三日游

【你上一次的输出】
{"destination": "北京", "days": "三天"}

【校验失败的原因】
数据校验失败（目标结构：TravelPlan），共 1 处问题：
  - 字段 days：期望整数，但收到的值无法解析成整数（实际收到 '三天'）
请修正后重新输出完整的 JSON

【要求】只输出修正后的 JSON，不要任何解释文字、不要 markdown 代码块。
```

## 三个细节

### ① `if original_task:` 为什么不是 `is not None`

**因为 `original_task` 的默认值是 `""`，不是 `None`。**

| 写法 | `""` 时 | 结果 |
|---|---|---|
| `if original_task is not None:` | `"" is not None` → True | **会加上空的一段** ❌ |
| `if original_task:` | `if "":` → False | 跳过 ✅ |

**开发时踩过这个坑** —— 用了 `is not None`，测试 `assert "【原始任务】" not in prompt2` 失败。

**判断原则：**

> **"空字符串"在这个场景里，算"有值"还是"没值"？**
> - 算"没值" → 用 `if x:`
> - 算"有值" → 用 `if x is not None:`

### ② `bad_output.strip()`

**去掉前后空白，避免拼出难看的空行。**

### ③ `parts += [...]` vs `parts.append(...)`

```python
parts.append("abc")              # 加【一个】元素
parts += ["abc", "def"]          # 加【多个】元素(列表拼接)
```

## ⚠️ 命名建议

**当前叫 `build_repair_prompt`，原版叫 `_build_repair_prompt`。**

**下划线开头是约定，表示"只在本模块内部用"。** 不影响功能，但更规范。

---

# 第九部分：`ContractError`

```python
class ContractError(RuntimeError):
    """契约校验在重试耗尽后仍然失败。"""
    def __init__(self, model, message):
        self.model = model            # 哪个模型失败的
        self.message = message        # 失败原因
        super().__init__(message)     # 让异常本身也带上 message
```

## 为什么需要自定义异常

**如果直接用 `Exception`：**

```python
raise Exception(last_error)
```

**调用方没法区分：**

| 异常来源 | 你想怎么处理 |
|---|---|
| **契约校验失败** | 降级（用默认值 / 告诉用户数据不完整） |
| 网络超时 | 重试整个请求 |
| API Key 失效 | 报错退出 |
| 代码 bug（TypeError） | 修代码 |

**全被 `Exception` 吃掉，只能"统一处理" —— 而那通常是错的。**

## 三个价值

### ① 调用方能精确捕获

```python
try:
    plan = validate_or_retry(TravelPlan, raw, llm=client)
except ContractError as e:
    # 只有契约失败走这
    plan = TravelPlan(destination="北京", days=3, tips=["数据缺失，请手动确认"])
    # ↑ 降级:流程继续
```

**网络错误自然上抛，不会被误捕获。**

### ② 能携带上下文

```python
except ContractError as e:
    logger.error("模型 %s 校验失败: %s", e.model.__name__, e.message)
    #                ↑ 能拿到模型名
```

### ③ 异常类型本身就是文档

```python
raise ContractError(model, last_error)     # 一目了然:契约问题
raise Exception(last_error)                # 什么错?不知道
```

## 为什么继承 `RuntimeError`

```
BaseException
├── SystemExit
├── KeyboardInterrupt
└── Exception
    ├── ValueError          ← 值不对
    ├── TypeError           ← 类型不对
    ├── KeyError            ← 找不到键
    └── RuntimeError        ← 运行时的其他问题
        └── ContractError   ← 你的自定义异常
```

**为什么不用 `ValueError`？** 因为它的语义是"传了个不合法的值"，而你的场景是"**重试多次后仍失败**" —— 这是运行时状态问题。

**为什么不用 `Exception`？** 太宽泛，`except Exception` 会捕获所有东西（包括代码 bug）。

## 项目里的同类设计

**`registry.py` 里也有两个自定义异常：**

```python
class ToolNotFoundError(KeyError):      # 找不到键,语义贴合
class DuplicateToolError(ValueError):   # 值重复,语义贴合
```

**而且注意这个模式：**

```python
raise DuplicateToolError(...)           # 自己抛
except ValueError as e:                 # 调用方捕获
    # DuplicateToolError 是 ValueError 的子类,能被这里捕获 ✅
```

**"继承合适基类"的实用价值 —— 调用方既能用具体类型捕获，也能用宽泛类型捕获。**

## 面试可讲的哲学

> **"异常类型是 API 的一部分。"**

**函数的签名告诉调用方"传什么"，但它**抛什么异常**告诉调用方"可能出什么错、该怎么接"。**

```python
def validate_or_retry(...) -> BaseModel:
    """...

    Raises:
        ContractError: 重试耗尽仍校验失败。
    """
```

**这个 `Raises:` 段落就是"接口契约"的一部分。**

---

# 第十部分：`validate_or_retry`

```python
def validate_or_retry(
    model,
    raw: str,
    *,
    llm=None,
    model_name: str = "deepseek-chat",
    original_task: str = "",
    max_retries: int = 2,
    temperature: float = 0.0,
):
    current = raw
    last_output = raw
    last_error = ""

    for attempt in range(max_retries + 1):
        # ① 剥壳
        text = strip_code_fence(current)

        # ② 解析 JSON
        data = None
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError) as e:
            last_error = f"输出不是合法的 JSON：{e}\n请输出严格的 JSON。"

        # ③ 校验
        if data is not None:
            try:
                return model.model_validate(data)
            except ValidationError as e:
                last_error = format_validation_errors(model, e.errors())

        # ④ 判断是否继续
        last_output = text
        if llm is None or attempt == max_retries:
            raise ContractError(model, last_error)

        # ⑤ 重试
        prompt = build_repair_prompt(original_task, last_output, last_error)
        resp = llm.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
        )
        current = resp.choices[0].message.content or ""

    raise ContractError(model, last_error)
```

## 签名分析

| 参数 | 说明 |
|---|---|
| `model` | Pydantic 模型**类**（不是实例） |
| `raw` | 模型返回的原始文本 |
| `*` | 后面必须关键字传参 |
| `llm` | OpenAI 客户端；`None` 则不重试 |
| `model_name` | 重试时用哪个模型 |
| `original_task` | 原始任务（拼进修复提示） |
| `max_retries` | **重试**次数（不含首次） |
| `temperature` | 重试温度，默认 0 |

**那个 `*` 的作用：**

```python
validate_or_retry(TravelPlan, raw, client)          # ❌ TypeError
validate_or_retry(TravelPlan, raw, llm=client)      # ✅
```

## 三个变量

| 变量 | 初值 | 什么时候更新 | 用途 |
|---|---|---|---|
| `current` | `raw` | ⑤ 重试后 | 下一轮要处理的文本 |
| `last_error` | `""` | ② 或 ③ 失败时 | 拼进修复提示 |
| `last_output` | `raw` | ④ 失败时 | 拼进修复提示 |

**为什么 `current` 和 `last_output` 要分开：**

```
【第 1 轮】
  current     = "原始文本"           ← 准备处理
        ↓ 处理,失败
  last_output = "处理后的文本"        ← 刚刚失败的
  current     = "模型的新输出"        ← 下一轮处理这个
        ↑ 两者在这里分岔了
```

**如果只有一个变量，就没法同时持有"要处理的"和"刚失败的"。**

**而 `build_repair_prompt` 需要的是**刚失败的那份**（让模型看到自己上次写了什么）。**

## 循环范围：`max_retries + 1`

**`max_retries=2` → `range(3)` → attempt = 0, 1, 2**

| attempt | 是什么 |
|---|---|
| 0 | **首次尝试**（不是重试！） |
| 1 | 第 1 次重试 |
| 2 | 第 2 次重试 |

**`max_retries` 指"重试次数"，不含首次，所以要 `+1`。**

**⚠️ 注意计数区别：**

| 计数 | 次数 |
|---|---|
| 循环次数 | 3（首次 + 2 次重试） |
| **调 LLM 次数** | **2**（只有重试才调） |

**测试里 `assert len(fake.calls) == 2` 验证的就是这个。**

## ① 剥壳

```python
text = strip_code_fence(current)
```

**调用你写的正则函数。注意它**不修改** `current`，只是算出 `text` 给下一步用。**

## ② 解析 JSON

```python
data = None
try:
    data = json.loads(text)
except (json.JSONDecodeError, ValueError) as e:
    last_error = f"输出不是合法的 JSON：{e}\n请输出严格的 JSON。"
```

### `data = None` 为什么在 `try` 外面

**因为它要当"解析成功没有"的标志：**

```python
if data is not None:        # ← 第 ③ 步开头用这个判断
```

**两种走法：**

```
解析成功                解析失败
  ↓                       ↓
data = {...}            data 保持 None
  ↓                       ↓
if data is not None:    if data is not None:
   True → 进入校验          False → 跳过校验
```

**标准写法是"默认值放在 try 外面"，保证无论走哪条路，变量都存在。**

### 为什么需要 `json.loads`

**因为 Pydantic 要字典，模型给的是字符串：**

```python
TravelPlan.model_validate('{"destination": "北京", "days": 3}')
# → ValidationError: Input should be a valid dictionary
#                     ↑ 它要字典,你给了字符串
```

**完整链路：**

```
模型返回的文本(字符串)
   ↓ strip_code_fence
还是字符串
   ↓ json.loads           ← 这一步把字符串变成 dict
字典
   ↓ model_validate       ← 这一步校验并转成模型实例
TravelPlan 实例
```

### 为什么不用 `model_validate_json`

**`model_validate_json` 能直接吃 JSON 字符串，但会让错误无法分类：**

```python
json.loads(text)              # 失败 → JSONDecodeError(JSON 语法问题)
model.model_validate(data)    # 失败 → ValidationError(内容不符合契约)
```

**两种错误的处理方式不同：**

| 失败在哪 | 错误信息 |
|---|---|
| `json.loads` | "输出不是合法的 JSON：..." |
| `model_validate` | **`format_validation_errors` 的产物** |

**用 `model_validate_json` 的话，两种错误都归为 `ValidationError`，你就分不清了。**

## ③ 校验

```python
if data is not None:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        last_error = format_validation_errors(model, e.errors())
```

### `return` 在 `try` 里面 —— 唯一的成功出口

```python
return model.model_validate(data)
```

**这是整个函数**唯一的 `return`**。校验通过就立刻返回，函数结束。**

### 失败时"掉出" if 块

**注意：失败时**没有 return 也没有 raise**，只是记录错误，然后自然流到第 ④ 步。**

**控制流：**

```
③ 校验
  ├─ 成功 → return（结束）
  └─ 失败 → 继续往下
             ↓
④ 判断
  ├─ 放弃 → raise（结束）
  └─ 继续 → ⑤ → 回到循环顶部
```

## ④ 放弃判断

```python
last_output = text
if llm is None or attempt == max_retries:
    raise ContractError(model, last_error)
```

### `last_output = text`（不是 `current`）

**因为 `text` 是"我们实际拿去解析的内容"，而 `current` 可能带 markdown 包装。**

**给模型看的是"实际处理的内容"。**

### 两个放弃条件

| 条件 | 含义 |
|---|---|
| `llm is None` | 没传客户端 → 没法重试（**纯校验模式**） |
| `attempt == max_retries` | 重试用完了 |

### 位置很关键：在调 LLM **之前**

```
④ 判断要不要放弃  ← 先判断
     ↓ 不放弃
⑤ 调 LLM 重试     ← 才去调
```

**所以最后一次失败时**不会**再调模型。**

**这就是为什么测试里 `len(fake.calls) == 2` 而不是 3。**

## ⑤ 重试

```python
prompt = build_repair_prompt(original_task, last_output, last_error)
resp = llm.chat.completions.create(
    model=model_name,
    messages=[{"role": "user", "content": prompt}],      # ← 只一条!
    temperature=temperature,                              # ← 0.0
)
current = resp.choices[0].message.content or ""
```

### 三个细节

**① 只发一条 `user` 消息**

**没有对话历史** —— 因为这是独立任务"修正这段 JSON"，该给的信息都在 prompt 里。

**② `temperature=0.0`**

**重试时追求确定性。** 温度高会让模型"发挥创意"，不利于改格式。同样的 prompt 应该得到同样的答案。

**③ `or ""`**

**防 `content` 是 `None`** —— 和 `react_agent.py` 里 `msg.content or ""` 一样。

## 最后的兜底 raise

```python
    raise ContractError(model, last_error)
```

**理论上永远执行不到** —— 循环内要么 `return` 要么 `raise`。

**两个作用：**

1. **让类型检查器满意**（函数声明返回 `BaseModel`，不能"可能什么都不返回"）
2. **防御性编程**（万一将来改循环逻辑改出 bug，这里能兜住）

## 完整时序（第一次失败、第二次成功）

```
current = BAD

═══════════ attempt = 0 ═══════════
① text = strip_code_fence(BAD) → BAD
② data = json.loads(BAD) → {"days": "三天", ...}
③ model_validate(data) → ❌
   last_error = "数据校验失败...字段 days..."
④ last_output = BAD
   0 == 2? 否 → 继续
⑤ prompt = build_repair_prompt(任务, BAD, last_error)
   current = GOOD                          ← 更新了

═══════════ attempt = 1 ═══════════
① text = strip_code_fence(GOOD) → GOOD
② data = json.loads(GOOD) → {"days": 3, ...}
③ model_validate(data) → ✅
   return TravelPlan(...)                   ★ 函数结束
```

---

# 第十一部分：贯穿全文的设计原则

## 1. 查表 + 兜底

```python
_TYPE_HINTS.get(err["type"], err["msg"])
JSON_TYPES.get(annotation, "string")
```

**表里没有的类型不崩，用兜底值。**

## 2. 链式安全访问（空对象模式）

```python
err.get("ctx", {}).get("le")
#   ↑ 不存在时返回 {}      ↑ 保证第二步能安全调用
```

**`{}` 是"能继续调 `.get()` 的桥梁"，不是随便的默认值。**

## 3. 数据驱动

```python
for type_name, ctx_key, label in (
    ("less_than_equal", "le", "上限"),
    ...
):
```

**把变化的部分抽成数据，逻辑只写一次。**

## 4. 按类型区分处理

```python
if value is not None and err["type"] != "missing":
#                           ↑ missing 的 input 是父对象,会误导
if err["type"] == "enum":
#   ↑ 只有枚举才需要列可选值
```

## 5. 错误信息要可操作

```
不加 → "值不在允许的选项内"           模型:那填什么?
加   → "允许的值：'relaxed', ..."     模型:哦,填这三个
```

**不只说"错了"，还说"正确范围是什么"。**

## 6. 分层：每层只管自己的事

```
底层: Pydantic 原始错误  →  format_validation_errors  →  中文说明
上层: 中文说明 + 上下文  →  build_repair_prompt       →  完整 prompt
```

**每层可以单独测试、单独使用。**

---

# 第十二部分：踩过的坑清单

**这份清单是实际开发过程中真实遇到的，按类型分组。**

## 语法类

| # | 错误 | 修正 |
|---|---|---|
| 1 | `_TYPE_HINTS: dict = [` 用了方括号 | 应该是 `{` `}`（字典） |
| 2 | `llm = None` 参数后少逗号 | 加逗号 |
| 3 | `if parts` 少冒号 | `if parts:` |
| 4 | `erros` 拼写错 | `errors` |

## 运算符类

| # | 错误 | 修正 |
|---|---|---|
| 5 | `llm in None` | `llm is None`（`in` 是成员判断，`is` 是身份判断） |
| 6 | `original_task is not None` 想判断空 | 用 `if original_task:`（空字符串也跳过） |
| 7 | `err[type]` 没加引号 | `err["type"]` |

## 键名类

| # | 错误 | 修正 |
|---|---|---|
| 8 | `err.get("value")` | **`err.get("input")`**（Pydantic 的键名是 `input`） |

## 逻辑类

| # | 错误 | 修正 |
|---|---|---|
| 9 | `_FENCE_RE.sub("", text)` 结果为空 | 用 `match + group(1)` 提取 |
| 10 | `text[6:]` 切片数错（` ```json ` 是 7 字符） | 用正则 |
| 11 | `_format_loc` 漏了空判断 | 补 `if not loc: return "(整个输入)"` |
| 12 | 所有模型继承 `BaseModel` 而不是 `BaseControl` | 改继承关系，且基类要在前面定义 |
| 13 | `missing` 类型打印了 `input`（父对象） | 加 `err["type"] != "missing"` |
| 14 | 断言和实现措辞不一致 | 先 `print(repr(实际输出))` 再改 |

## 关键教训

### 教训 1：不确定就打印出来看

```python
print(repr(value))      # 用 repr 能看出隐藏字符
print(err)              # 看数据结构
```

### 教训 2：断言失败先看实际输出

```
断言失败
   ↓
① 在断言【前面】加 print(repr(实际值))
② 拿实际输出和断言里的字符串【逐字】对比
③ 判断是【实现】的问题还是【断言】的问题
```

**这类失败的迷惑点：**

| 现象 | 第一反应 | 真相 |
|---|---|---|
| 断言失败 | "代码有 bug" | **可能是断言写错了** |
| 输出"看起来对" | "那应该没问题" | **断言检查的是别的字符串** |

### 教训 3：边界情况最容易漏

**`_format_loc([])` 的空判断、`ctx` 不存在、`input` 不存在 —— 这些都是"写的时候容易跳过"的地方。**

**但它们恰恰对应真实错误场景。**

### 教训 4：写完立刻跑

**"以为对"和"真的对"差别很大。**

```python
value = err.get("value")        # 看起来完全正常
# 但跑起来 if 永远不成立,输出和没改一样
```

**只有运行能暴露。**

---

# 第十三部分：面试可讲点

## ① 为什么用 Pydantic 做数据契约

> "模型返回的 JSON 经常不合法 —— 类型错、缺字段、值越界、枚举瞎编。我用 Pydantic 定义契约，把'什么叫合法'显式写出来。Pydantic 会自动校验嵌套结构，并且错误定位精确到 `itinerary[0].attractions[0].duration_hours`。"

## ② 三层防线

> "我的方案是三层：**契约层**用 Pydantic 定义合法结构；**校验重试层**在失败时把具体错误回喂给模型让它自己改；**兜底层**由调用方捕获 `ContractError` 后降级。
>
> 核心认知是：**错误信息越具体，模型自我修正的成功率越高**。说'格式不对'模型不知道该改什么；说'字段 days 期望整数，实际收到三天'它基本一次就能改对。"

## ③ 为什么要做错误翻译层

> "Pydantic 的原生报错是给程序员看的：英文、带文档链接、`input` 字段的含义还依赖错误类型。我写了一张类型映射表把它翻成中文，模型拿到的是'字段 XX 期望什么、实际收到什么'。
>
> 而且我按错误类型补充可操作信息 —— 枚举错误列出允许值，越界错误给出具体边界。这让模型不只是知道'错了'，还知道'该改成什么'。"

## ④ 处理过的具体坑（体现调试能力）

> "有几个细节是调试时发现的。一是 `missing` 类型的 `input` 是整个父对象而不是字段值，直接打印会误导模型，所以我排除了；二是没有 `input` 字段时不能简单判断真假，因为 `repr(None)` 会得到字符串 `'None'`，得先判原始值是不是 `None`。
>
> 这些细节决定了提示的质量，而提示质量直接决定重试成功率。"

## ⑤ 自定义异常的接口设计

> "`validate_or_retry` 失败时抛的是自定义的 `ContractError`，而不是通用的 `Exception`。因为调用方需要精确区分'契约失败'和'网络错误' —— 前者该降级，后者该重试整个请求。
>
> 用 `Exception` 的话，`except` 会把代码 bug 也一起吞掉。**异常类型其实是 API 的一部分。**"

## ⑥ 模型带单位的数值怎么处理

> "模型经常把温度写成 `\"25℃\"` 而不是 `25`。我用 `field_validator(mode='before')` 加正则清洗 —— `mode='before'` 很关键，因为要在类型转换**失败之前**拦截。
>
> 正则用 `-?\d+(?:\.\d+)?` 而不是简单替换，这样 `\"约28度\"`、`\"-5°C\"` 这些变体都能处理。"

---

# 遗留 TODO

- [ ] `Basecontrol` → `BaseContract`（命名规范）
- [ ] `_FENCE_RE` 提到模块级（避免每次重新编译）
- [ ] `replace("or", "/")` 改成 `replace(" or ", " / ")`（防止误替换）
- [ ] `_format_value` 可改成保留首尾的智能截断
- [ ] `build_repair_prompt` → `_build_repair_prompt`（内部函数约定）
- [ ] `limit` 前加空格：`f"，{label}是 {limit}"`
- [ ] 补 `_TYPE_HINTS` 的几条（`string_too_short` / `too_short` / `json_invalid`）
- [ ] 文件头部那个 `"""自己从零实现,不许看原文件。"""` 可以换成正式 docstring

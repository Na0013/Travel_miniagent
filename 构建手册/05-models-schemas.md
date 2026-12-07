# 构建手册 05：models/schemas.py

> **目标**：不看任何现成代码，从空白文件重建数据契约层。
> **前置**：手册 01-04 完成（本组件相对独立，但需要 `Message` 无关的基础设施）
> **产出**：`miniagent/models/schemas.py` + 验收通过
>
> ⚠️ **这是六份手册里最难的一份。建议分 4 次完成**（每次跑一次验收），不要一次写完。

---

# 一、这个组件的职责

**一句话：把模型返回的**不可靠文本**，变成**可靠的 Python 对象**。**

**它解决 8 种"模型不听话"：**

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

**三层防线：**

```
① 契约       Pydantic 模型定义"什么叫合法"
              ↓ 失败
② 校验+重试   validate_or_retry:把具体错误回喂给模型,让它自己改
              ↓ 重试耗尽
③ 兜底       调用方捕获 ContractError 后降级
```

**★ 核心认知（面试重点）：**

> **错误信息越具体，模型自我修正的成功率越高。**
>
> "格式不对" → 模型瞎猜
> "字段 days 期望整数，实际收到 '三天'" → 模型一次改对

---

# 二、文件位置与依赖

```
miniagent/
└── models/
    ├── __init__.py      空文件
    └── schemas.py       ← 本手册
```

**依赖：**

```
- import json                                 (解析 JSON)
- import re                                   (清洗带单位的数值)
- from enum import Enum                       (枚举)
- from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
```

**被谁依赖：** `examples/travel_planner.py`（未来的 demo）

---

# 三、要定义什么（按开发顺序）

```
schemas.py
│
├── 【第一批】数据契约
│   ├── BaseContract                基类(统一配置)
│   ├── TravelStyle                 枚举
│   ├── WeatherInfo                 带 validator 清洗
│   ├── Attraction
│   ├── DayPlan                     嵌套 Attraction
│   └── TravelPlan                  嵌套上述所有
│
├── 【第二批】工具函数
│   ├── strip_code_fence(text)      剥 markdown
│   ├── _format_loc(loc)            拼字段路径
│   └── _format_value(value)        值的显示
│
├── 【第三批】错误翻译
│   ├── _TYPE_HINTS                 类型映射表
│   └── format_validation_errors(model, errors)
│
└── 【第四批】校验重试
    ├── ContractError               自定义异常
    ├── _build_repair_prompt(...)   构造修复提示
    └── validate_or_retry(...)      主循环
```

**⚠️ 顺序很重要：** `BaseContract` 必须在所有模型**前面**（Python 要求基类先定义）。

---

# 第一批：数据契约

## 步骤 1：`BaseContract` 基类

**目标：所有模型共享的配置。**

```python
class BaseContract(BaseModel):
    """所有契约的基类，统一配置。"""
    model_config = ConfigDict(
        extra="ignore",              # 多余字段直接忽略
        str_strip_whitespace=True,   # 字符串自动去空格
    )
```

**关键提示：**

- **`extra="ignore"`** —— 模型经常多给字段（`{"days": 3, "humidity": 40}`），直接忽略而不是报错

  ⚠️ 这其实是 Pydantic v2 的**默认行为**，显式写出来是为了**表达意图**

- **`str_strip_whitespace=True`** —— 模型返回的字符串常带空格

- **`model_config = ConfigDict(...)`** 是 Pydantic v2 的写法（v1 是内部 `class Config`）

- **⚠️ 基类必须放在所有子类前面定义**

---

## 步骤 2：`TravelStyle` 枚举

```python
class TravelStyle(str, Enum):
    RELAXED = "relaxed"
    BALANCED = "balanced"
    INTENSIVE = "intensive"
```

**关键提示：**

- **★ 必须继承 `str, Enum` 两个父类**

  ```python
  class TravelStyle(Enum):          # ❌ 只有 Enum
      RELAXED = "relaxed"
  # TravelStyle.RELAXED == "relaxed"  → False
  # json.dumps(TravelStyle.RELAXED)   → TypeError

  class TravelStyle(str, Enum):     # ✅
      RELAXED = "relaxed"
  # TravelStyle.RELAXED == "relaxed"  → True
  # json.dumps(...)                    → '"relaxed"'
  ```

  **加了 `str` 之后，枚举成员本身就是字符串，能直接序列化。**

- **为什么需要枚举：** 拦住模型编造的值

  ```python
  TravelPlan(destination="北京", days=3, style="超级紧凑")
  # → ValidationError
  ```

  **如果写 `style: str`，任何字符串都能过，模型编一个你也发现不了。**

---

## 步骤 3：`WeatherInfo` —— 带 validator 清洗

**字段：**

| 字段 | 类型 | 默认值 |
|---|---|---|
| `city` | `str` | 无 |
| `condition` | `str` | 无 |
| `temperature_c` | `float` | 无 |
| `suggestion` | `str` | `""` |

**继承 `BaseContract`。**

**然后加 validator 清洗温度。**

**目标：**

```python
WeatherInfo(city="北京", condition="晴", temperature_c="25℃")
# → temperature_c == 25.0

WeatherInfo(city="上海", condition="多云", temperature_c="约28度")
# → temperature_c == 28.0
```

**实现步骤：**

```
① 用 @field_validator("temperature_c", mode="before") 装饰
② 再叠一个 @classmethod
③ 定义 def _strip_unit(cls, v):
     - 如果 v 是字符串:
         用正则抠出第一个数字
         如果抠到了 → 返回 float(数字)
     - 返回 v(原样)
```

**正则：`r"-?\d+(?:\.\d+)?"`**

| 片段 | 意思 |
|---|---|
| `-?` | 可选负号 |
| `\d+` | 一个或多个数字 |
| `(?:\.\d+)?` | 可选的小数部分 |

**关键提示：**

- **★ `mode="before"` 是最关键的**

  ```python
  # 默认是 mode="after"(类型转换之后)
  # 但 "25℃" 转 float 这一步就已经失败了 → validator 执行不到
  # 必须在"转换失败之前"拦截
  ```

- **为什么用正则不用 `v.replace("℃", "")`**

  ```python
  "25℃".replace("℃", "")      # → "25"      ✅
  "约28度".replace("℃", "")    # → "约28度"   ❌ 没处理"度"和"约"
  ```

  **正则一次覆盖所有变体。**

- **`if isinstance(v, str)` 判断**

  因为模型有时直接给数字 `{"temperature_c": 25}`，那时不用清洗。

- **匹配失败时 `return v` 而不是抛异常**

  **让 Pydantic 抛标准的 `ValidationError`** —— 否则错误格式不统一，后面 `format_validation_errors` 没法处理。

---

## 步骤 4：`Attraction` / `DayPlan` / `TravelPlan`

**`Attraction`：**

| 字段 | 类型 | 约束/默认 |
|---|---|---|
| `name` | `str` | 无 |
| `duration_hours` | `float` | `Field(gt=0, le=24)` |
| `ticket_price` | `float` | `0.0` |
| `reason` | `str` | `""` |

**`DayPlan`：**

| 字段 | 类型 | 约束/默认 |
|---|---|---|
| `day` | `int` | `Field(ge=1)` |
| `theme` | `str` | `""` |
| `attractions` | `list[Attraction]` | `[]` |
| `meals` | `list[str]` | `[]` |

**`TravelPlan`：**

| 字段 | 类型 | 约束/默认 |
|---|---|---|
| `destination` | `str` | 无 |
| `days` | `int` | `Field(ge=1, le=30)` |
| `style` | `TravelStyle` | `TravelStyle.BALANCED` |
| `weather` | `list[WeatherInfo]` | `[]` |
| `itinerary` | `list[DayPlan]` | `[]` |
| `budget_estimate` | `float` | `0.0` |
| `tips` | `list[str]` | `[]` |

**`Field` 的约束参数：**

| 参数 | 意思 |
|---|---|
| `gt` | greater than（>） |
| `ge` | greater or equal（>=） |
| `lt` | less than（<） |
| `le` | less or equal（<=） |

**关键提示：**

- **★ Pydantic 里 `list[X] = []` 可以直接写，不用 `field(default_factory=...)`**

  **Pydantic 会自动深拷贝。这和 dataclass 不一样：**

  ```python
  # Pydantic ✅
  attractions: list[Attraction] = []

  # dataclass(手册 01) ❌ 必须用 factory
  tool_calls: list[ToolCall] = field(default_factory=list)
  ```

- **嵌套模型 Pydantic 会自动深入校验**

  ```python
  DayPlan(day=1, attractions=[{"name": "故宫", "duration_hours": 30}])
  # → ValidationError,定位到 attractions[0].duration_hours
  ```

- **`Field` 要导入**

---

## 【第一批验收】

**保存为 `check_05a_contracts.py`：**

```python
"""构建手册 05 第一批验收 —— 数据契约"""

from pydantic import ValidationError

from miniagent.models.schemas import (
    Attraction, DayPlan, TravelPlan, TravelStyle, WeatherInfo,
)

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


print("=" * 60); print("数据契约"); print("=" * 60)

def t1():
    w = WeatherInfo(city="北京", condition="晴", temperature_c="25℃")
    assert w.temperature_c == 25.0, w.temperature_c
check("★ 清洗 25℃", t1)

def t2():
    w = WeatherInfo(city="上海", condition="多云", temperature_c="约28度")
    assert w.temperature_c == 28.0, w.temperature_c
check("★ 清洗 约28度", t2)

def t3():
    w = WeatherInfo(city="哈尔滨", condition="雪", temperature_c="-5°C")
    assert w.temperature_c == -5.0, w.temperature_c
check("★ 负温度也能清洗", t3)

def t4():
    w = WeatherInfo(city="北京", condition="晴", temperature_c=25)   # 直接给数字
    assert w.temperature_c == 25.0, w.temperature_c
check("直接给数字也能过", t4)

def t5():
    w = WeatherInfo.model_validate(
        {"city": "北京", "condition": "晴", "temperature_c": 25, "humidity": 40}
    )
    assert not hasattr(w, "humidity"), "★ 多余字段该被忽略"
check("★ extra 字段被忽略", t5)

def t6():
    w = WeatherInfo(city="  北京  ", condition=" 晴 ")
    assert w.city == "北京", f"★ 该去空格: {w.city!r}"
check("★ 字符串自动去空格", t6)

def t7():
    try:
        TravelPlan(destination="北京", days=3, style="超级紧凑")
        raise AssertionError("★ 非法枚举应该报错")
    except ValidationError:
        pass
check("★ 非法枚举被拦", t7)

def t8():
    p = TravelPlan(destination="北京", days=3, style="relaxed")
    assert p.style is TravelStyle.RELAXED, p.style
check("合法枚举能过", t8)

def t9():
    try:
        DayPlan(day=1, attractions=[{"name": "故宫", "duration_hours": 30}])
        raise AssertionError("★ 30 小时应该报错")
    except ValidationError:
        pass
check("★ duration_hours 上限", t9)

def t10():
    try:
        DayPlan(day=1, attractions=[{"name": "故宫", "duration_hours": 0}])
        raise AssertionError("★ 0 小时应该报错")
    except ValidationError:
        pass
check("★ duration_hours 下限", t10)

def t11():
    try:
        DayPlan(day=0)
        raise AssertionError("★ day=0 应该报错")
    except ValidationError:
        pass
check("★ day >= 1", t11)

def t12():
    try:
        TravelPlan(destination="北京", days=99)
        raise AssertionError("★ days=99 应该报错")
    except ValidationError:
        pass
check("★ days 上限 30", t12)

def t13():
    p = TravelPlan(destination="北京", days=3)
    assert p.style is TravelStyle.BALANCED, "默认风格应该是 balanced"
    assert p.weather == []
    assert p.itinerary == []
check("默认值生效", t13)

def t14():
    p = TravelPlan.model_validate({
        "destination": "北京", "days": 3,
        "weather": [{"city": "北京", "condition": "晴", "temperature_c": "25℃"}],
        "itinerary": [{"day": 1, "attractions": [
            {"name": "故宫", "duration_hours": 3}]}],
    })
    assert p.weather[0].temperature_c == 25.0, "★ 嵌套的 validator 也要生效"
    assert p.itinerary[0].attractions[0].name == "故宫"
check("★ 嵌套模型校验", t14)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ 第一批全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望：14/14**

---

# 第二批：工具函数

## 步骤 5：`strip_code_fence(text)`

**目标：**

```python
strip_code_fence('```json\n{"a": 1}\n```')      # → '{"a": 1}'
strip_code_fence('```\n{"a": 1}\n```')          # → '{"a": 1}'
strip_code_fence('{"a": 1}')                    # → '{"a": 1}'    (没有代码块)
strip_code_fence('  ```json\n{"a": 1}\n```  ')  # → '{"a": 1}'    (前后有空格)
```

**实现步骤（用正则）：**

```
① 编译正则(可以放模块级,只编译一次)
     模式: 开头空白 + ``` + 可选字母 + 可选空白 + 换行
           + 捕获组(任意内容,非贪婪)
           + 可选换行 + 可选空白 + ``` + 可选空白
     标志: re.DOTALL

② 用 .match() 尝试匹配
③ 匹配成功 → 返回 group(1)(捕获组的内容)
④ 匹配失败 → 返回 text.strip()
```

**正则拆解：**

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

**关键提示：**

- **★ `re.DOTALL` 必须有** —— 没有它，`.` 不匹配换行，多行 JSON 会失败

- **★ `(.*?)` 的 `?` 是非贪婪** —— 匹配到**最近**的 ` ``` ` 而不是最后一个

- **★ 用 `match` + `group(1)`，不要用 `sub`**

  ```python
  # ❌ 错误:sub 是"替换",会把整个代码块删掉
  _RE.sub("", text)          # → 空字符串

  # ⚠️ 能跑但绕:用捕获组替换
  _RE.sub(r"\1", text)

  # ✅ 推荐:直接提取
  m = _RE.match(text)
  return m.group(1) if m else text.strip()
  ```

---

## 步骤 6：`_format_loc(loc)`

**目标：把 Pydantic 的字段路径拼成可读字符串。**

```python
_format_loc(["temperature_c"])                            # → "temperature_c"
_format_loc(["itinerary", 0, "name"])                     # → "itinerary[0].name"
_format_loc(["a", 0, "b", 1, "c"])                        # → "a[0].b[1].c"
_format_loc([])                                           # → "(整个输入)"
```

**★ 关键：`loc` 里混着两种东西**

```python
["temperature_c"]                                     # 字符串:字段名
["itinerary", 0, "attractions", 0, "duration_hours"]  # 混着整数:列表索引
```

**实现步骤：**

```
① ★ 如果 loc 为空 → return "(整个输入)"
② 准备 parts = []
③ 遍历 loc 的每一项:
     - 如果 item 是 int(索引):
         如果 parts 非空 → 追加到 parts[-1] 末尾: parts[-1] += f"[{item}]"
         如果 parts 为空 → parts.append(f"[{item}]")
     - 否则(字段名):
         parts.append(str(item))
④ 用 "." 连接 parts 返回
```

**关键提示：**

- **★ `if not loc: return "(整个输入)"` 不能忘**

  **什么时候 `loc` 为空：** 错误不在"某个字段"上，而是整个输入都不对

  ```python
  WeatherInfo.model_validate("这不是字典")
  # → {"type": "model_type", "loc": []}      ← 空!
  ```

  **不加这个判断会返回空字符串，输出变成"字段 ：期望..."** —— 很难看。

- **`isinstance(item, int)` 是区分两种东西的关键**

- **`parts[-1] += ...` 表示"追加到上一个元素"**（索引接在字段名后面）

**走一遍：**

```
loc = ["itinerary", 0, "name"]

item="itinerary" (str) → parts = ["itinerary"]
item=0 (int)           → parts[-1] += "[0]" → parts = ["itinerary[0]"]
item="name" (str)      → parts = ["itinerary[0]", "name"]

join(".") → "itinerary[0].name"
```

---

## 步骤 7：`_format_value(value)`

**目标：把值转成可读文本，太长就截断。**

```python
_format_value("25℃")     # → "'25℃'"     (带引号)
_format_value(30)        # → "30"         (不带引号)
_format_value("x" * 100) # → 前 77 字 + "..."
```

**实现步骤：**

```
① text = repr(value)          ← 用 repr 不是 str
② 如果 len(text) > 80 → text = text[:77] + "..."
③ 返回 text
```

**关键提示：**

- **★ 用 `repr()` 不是 `str()`**

  | 输入 | `str()` | `repr()` |
  |---|---|---|
  | `"25℃"` | `25℃` | `'25℃'` ← **能看出是字符串** |
  | `25` | `25` | `25` |
  | `""` | （空） | `''` ← **能看出是空字符串** |

  **为什么有用：** 让"值的类型"可见，调试时方便，对模型也有点帮助。

  ⚠️ **但别夸大它的作用** —— 关键信息是"哪个字段/期望什么/实际是什么"，引号只是锦上添花。

- **为什么截断：** `input` 可能是大对象（嵌套 dict 可能有几千字符），会烧 token、淹没重点

- **`len(text) > 80` 然后 `text[:77] + "..."`** —— 77 + 3 = 80

---

## 【第二批验收】

**保存为 `check_05b_helpers.py`：**

```python
"""构建手册 05 第二批验收 —— 工具函数"""

from miniagent.models.schemas import _format_loc, _format_value, strip_code_fence

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


print("=" * 60); print("strip_code_fence"); print("=" * 60)

def t1():
    assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
check("标准 json 代码块", t1)

def t2():
    assert strip_code_fence('```\n{"a": 1}\n```') == '{"a": 1}'
check("无语言标记的代码块", t2)

def t3():
    assert strip_code_fence('{"a": 1}') == '{"a": 1}'
check("★ 没有代码块时原样返回", t3)

def t4():
    assert strip_code_fence('  ```json\n{"a": 1}\n```  ') == '{"a": 1}'
check("前后有空格", t4)

def t5():
    assert strip_code_fence('```JSON\n{"a": 1}\n```') == '{"a": 1}'
check("大写 JSON", t5)

def t6():
    raw = '```json\n{\n  "a": 1,\n  "b": 2\n}\n```'
    assert strip_code_fence(raw) == '{\n  "a": 1,\n  "b": 2\n}', \
        f"★ 多行 JSON 要保留换行: {strip_code_fence(raw)!r}"
check("★ 多行 JSON(re.DOTALL 生效)", t6)


print(); print("=" * 60); print("_format_loc"); print("=" * 60)

def t7():
    assert _format_loc(["temperature_c"]) == "temperature_c"
check("单个字段名", t7)

def t8():
    assert _format_loc(["itinerary", 0, "name"]) == "itinerary[0].name"
check("★ 嵌套路径", t8)

def t9():
    assert _format_loc(["a", 0, "b", 1, "c"]) == "a[0].b[1].c"
check("★ 多层索引", t9)

def t10():
    assert _format_loc([]) == "(整个输入)", \
        f"★ 空路径要特殊处理: {_format_loc([])!r}"
check("★ 空路径", t10)


print(); print("=" * 60); print("_format_value"); print("=" * 60)

def t11():
    assert _format_value("25℃") == "'25℃'", \
        f"★ 字符串要带引号: {_format_value('25℃')!r}"
check("★ 字符串带引号(repr)", t11)

def t12():
    assert _format_value(30) == "30", _format_value(30)
check("数字不带引号", t12)

def t13():
    assert _format_value("") == "''", f"空字符串: {_format_value('')!r}"
check("空字符串可见", t13)

def t14():
    long = "x" * 200
    out = _format_value(long)
    assert len(out) == 80, f"★ 截断后应该是 80 字符,实际 {len(out)}"
    assert out.endswith("..."), out
check("★ 长值截断到 80 字符", t14)

def t15():
    short = "x" * 50
    assert _format_value(short) == repr(short), "短值不该被截断"
check("短值不截断", t15)


print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ 第二批全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望：15/15**

---

# 第三批：错误翻译

## 步骤 8：`_TYPE_HINTS` 映射表

**目标：把 Pydantic 的错误类型代码翻译成中文。**

**格式：**

```python
_TYPE_HINTS: dict[str, str] = {
    "missing": "缺少这个字段（必填）",
    "float_parsing": "期望数字，但收到的值无法解析成数字",
    # ...
}
```

**⚠️ 用花括号 `{}`（字典），不是方括号 `[]`（列表）。**

**要覆盖的类型（分组写，方便检查覆盖全不全）：**

**缺失类：**
```
missing
```

**类型不符类：**
```
float_parsing    字符串转数字失败
int_parsing      字符串转整数失败
int_type         类型不是整数
float_type       类型不是数字
string_type      类型不是字符串
bool_type        类型不是布尔
model_type       期望一个对象
list_type        期望一个列表
dict_type        期望一个对象
```

**取值不合法类：**
```
enum
literal_error
```

**数值范围类（★ 四种都要）：**
```
less_than            <
less_than_equal      <=
greater_than         >
greater_than_equal   >=
```

**其他：**
```
string_too_short / string_too_long
too_short / too_long
json_invalid / value_error
```

**关键提示：**

- **分组写** —— 不是为了代码能跑，是为了**你能检查覆盖全不全**
- **兜底在调用处做**（`_TYPE_HINTS.get(type, msg)`），表里没有的用英文 `msg`

---

## 步骤 9：`format_validation_errors(model, errors)`

**★ 这是本组件的核心函数。理解它的钥匙是"三块信息"：**

```
字段 temperature_c        期望数字...              实际收到 'abc'
     ↑                        ↑                        ↑
   哪里错了                错在哪                  现在是什么
   (_format_loc)        (_TYPE_HINTS)          (_format_value)
```

**输入输出：**

```python
errors = [
    {"type": "missing", "loc": ["days"], "msg": "Field required",
     "input": {"destination": "北京"}},
    {"type": "enum", "loc": ["style"], "msg": "...",
     "input": "超级紧凑",
     "ctx": {"expected": "'relaxed', 'balanced' or 'intensive'"}},
]

format_validation_errors(TravelPlan, errors)
# →
# 数据校验失败（目标结构：TravelPlan），共 2 处问题：
#   - 字段 days：缺少这个字段（必填）
#   - 字段 style：值不在允许的选项内（实际收到 '超级紧凑'），允许的值：'relaxed', 'balanced' / 'intensive'
# 请修正后重新输出完整的 JSON
```

**实现步骤：**

```
① 标题行: f"数据校验失败（目标结构：{model.__name__}），共 {len(errors)} 处问题："
    收集到 lines 列表

② 遍历每个 err:
     path = _format_loc(err["loc"])                       ← 哪里错了
     hint = _TYPE_HINTS.get(err["type"], err["msg"])      ← 错在哪(查不到用英文兜底)
     line = f"  - 字段 {path}：{hint}"                     ← 拼前两块

     【补充 1】实际收到的值:
         value = err.get("input")
         if value is not None and err["type"] != "missing":
             line += f"（实际收到 {_format_value(value)}）"

     【补充 2】枚举的允许值:
         if err["type"] == "enum":
             expected = err.get("ctx", {}).get("expected")
             if expected:
                 expected = expected.replace(" or ", " / ")
                 line += f"，允许的值：{expected}"

     【补充 3】数值边界:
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

③ 最后加一行 "请修正后重新输出完整的 JSON"
④ return "\n".join(lines)
```

**关键提示：**

### ① 标题为什么要说"共 N 处"

**不说的话，模型可能改一处就交差：**

```
不说 → 模型看到"字段 days 缺了" → 只补 days,忘了 style
说   → 模型知道有 2 处 → 一次全改
```

### ② ★ 补充 1 的两个条件

```python
if value is not None and err["type"] != "missing":
```

| 判断 | 防什么 |
|---|---|
| `value is not None` | 有些错误没有 `input` 键；且 `repr(None)` 会得到字符串 `"None"` |
| **`err["type"] != "missing"`** | **`missing` 的 `input` 是父对象，会误导模型** |

**★ 为什么 `missing` 要排除：**

```python
{
    "type": "missing",
    "loc": ["temperature_c"],                              # 说这个字段缺了
    "input": {"city": "北京", "condition": "晴"},            # 但 input 是整个对象!
}
```

**不排除的话输出：**

```
字段 temperature_c：缺少这个字段（必填）（实际收到 {'city': '北京', 'condition': '晴'})
                                                  ↑ 模型困惑:"我明明给了 city 和 condition 啊?"
```

### ③ ★ 补充 2 的链式 `.get()` 是"桥梁"

```python
err.get("ctx", {}).get("expected")
#   ↑ 不存在时返回 {}      ↑ 在 {} 上取 → None
```

**为什么给 `{}` 而不是让第一个 `.get()` 返回 `None`：**

```python
err.get("ctx").get("expected")
#   ↑ 返回 None
#   None.get(...) → ❌ AttributeError
```

**`{}` 是"能继续调 `.get()` 的桥梁"。**

**`if expected:` 是兜底** —— 万一 `ctx` 里没有 `expected`。

### ④ ★ 补充 3 用循环而不是四个 if

**不用循环：**

```python
if err["type"] == "less_than_equal":
    line += f"，上限是 {err.get('ctx', {}).get('le')}"
if err["type"] == "less_than":
    line += f"，上限（不含）是 ..."
# 还有两个 —— 16 行,逻辑重复 4 遍
```

**用循环：把**变化的部分**（类型名 / ctx键 / 显示标签）抽成数据，**不变的部分**只写一次。**

**这叫"数据驱动"。**

### ⑤ `replace(" or ", " / ")` 为什么要带空格

```python
"'relaxed', 'balanced' or 'intensive'".replace("or", "/")
# → "'relaxed', 'balanced' / 'intensive'"     ✅ 看起来对

# 但如果枚举值本身含 "or":
"'north', 'south' or 'east'".replace("or", "/")
# → "'n/ th', 'south' / 'east'"               ❌ 坏了!

# 带空格就安全:
.replace(" or ", " / ")                        ✅
```

---

## 【第三批验收】

**保存为 `check_05c_errors.py`：**

```python
"""构建手册 05 第三批验收 —— 错误翻译"""

from pydantic import ValidationError

from miniagent.models.schemas import (
    DayPlan, TravelPlan, WeatherInfo, format_validation_errors,
)

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


def fmt(model, fn):
    try:
        fn()
        raise RuntimeError("本该报错")
    except ValidationError as e:
        return format_validation_errors(model, e.errors())


print("=" * 60); print("format_validation_errors"); print("=" * 60)

def t1():
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"city": "北京", "condition": "晴"}))
    assert "temperature_c" in msg, msg
    assert "缺少这个字段" in msg, msg
    assert msg.startswith("数据校验失败"), msg
    assert "共 1 处问题" in msg, msg
check("字段缺失", t1)

def t2():
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"city": "北京", "condition": "晴"}))
    assert "实际收到" not in msg, f"★ missing 不该带 input: {msg}"
check("★ missing 类型不打印 input", t2)

def t3():
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"city": "北京", "condition": "晴", "temperature_c": "abc"}))
    assert "'abc'" in msg, f"★ 实际值要带引号: {msg}"
check("★ 类型错误带实际值", t3)

def t4():
    msg = fmt(TravelPlan, lambda: TravelPlan(
        destination="北京", days=3, style="超级紧凑"))
    assert "允许的值" in msg, msg
    assert "relaxed" in msg, msg
check("★ 枚举列出允许值", t4)

def t5():
    msg = fmt(DayPlan, lambda: DayPlan.model_validate(
        {"day": 1, "attractions": [{"name": "故宫", "duration_hours": 30}]}))
    assert "上限" in msg, msg
    assert "24" in msg, msg
    assert "attractions[0]" in msg, f"★ 嵌套路径: {msg}"
check("★ 数值越界带上下限和嵌套路径", t5)

def t6():
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"temperature_c": "abc"}))
    assert "共 3 处问题" in msg, f"★ 多处错误: {msg}"
check("★ 多个错误", t6)

def t7():
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"city": "北京", "condition": "晴"}))
    assert "请修正后重新输出" in msg, msg
check("结尾有行动指引", t7)

def t8():
    """多错误消息里每条一行。"""
    msg = fmt(WeatherInfo, lambda: WeatherInfo.model_validate(
        {"temperature_c": "abc"}))
    lines = msg.strip().split("\n")
    assert len(lines) == 5, f"★ 应该是 1 标题 + 3 错误 + 1 结尾,实际 {len(lines)} 行:\n{msg}"
check("★ 多错误时每行一条", t8)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ 第三批全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望：8/8**

---

# 第四批：校验重试

## 步骤 10：`ContractError`

```python
class ContractError(RuntimeError):
    """契约校验在重试耗尽后仍然失败。"""
    def __init__(self, model, message):
        self.model = model            # 哪个模型失败的
        self.message = message        # 失败原因
        super().__init__(message)     # 让异常本身也带上 message
```

**关键提示：**

- **为什么继承 `RuntimeError`** —— 不是 `ValueError`（那是"参数不对"），也不是 `Exception`（太宽泛）
- **为什么自定义** —— 调用方要能**精确区分**"契约失败"和"网络错误"

  ```python
  try:
      plan = validate_or_retry(...)
  except ContractError:      # ← 只有契约失败走这
      # 降级处理
  # 网络错误自然上抛,不会被误捕获
  ```

- **`super().__init__(message)`** —— 让 `str(异常)` 能拿到消息

---

## 步骤 11：`_build_repair_prompt(original_task, bad_output, error_msg)`

**目标：构造回喂给模型的修复提示。**

**★ 三要素缺一不可：**

| 要素 | 不加会怎样 |
|---|---|
| **① 原始任务** | 模型忘了要干什么，可能生成完全不同的内容 |
| **② 上次输出** | 模型不知道自己写了什么，可能重新写而不是修正 |
| **③ 具体错误** | 模型不知道错在哪，可能又错一遍 |

**目标输出：**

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

**实现步骤：**

```
① parts = ["你上一次的输出不符合要求，请修正。", ""]
     注意第二个空字符串 —— 它制造空行(因为 "\n".join 只在元素之间加换行)

② 如果 original_task 非空:
     parts += ["【原始任务】", original_task, ""]

③ parts += ["【你上一次的输出】", bad_output.strip(), ""]
④ parts += ["【校验失败的原因】", error_msg, ""]
⑤ parts += ["【要求】只输出修正后的 JSON，不要任何解释文字、不要 markdown 代码块。"]
⑥ return "\n".join(parts)
```

**关键提示：**

- **★ 条件是 `if original_task:` 而不是 `if original_task is not None:`**

  **因为 `original_task` 的默认值是 `""`（空字符串），不是 `None`。**

  | 写法 | `""` 时 |
  |---|---|
  | `if original_task is not None:` | `"" is not None` → **True** → 会加上空的一段 ❌ |
  | `if original_task:` | `if "":` → **False** → 跳过 ✅ |

- **`bad_output.strip()`** —— 去掉首尾空白，避免拼出难看的空行

- **`parts += [...]` 是"列表拼接"（加多个），`parts.append(x)` 是"加一个"**

---

## 步骤 12：`validate_or_retry(...)` ★

**这是本组件最后、也是最难的一个。**

**签名：**

```python
def validate_or_retry(
    model,                          # Pydantic 模型【类】
    raw: str,                       # 模型返回的原始文本
    *,
    llm=None,                       # 有 complete() 的客户端;None 则不重试
    model_name: str = "deepseek-chat",
    original_task: str = "",
    max_retries: int = 2,           # 【重试】次数(不含首次)
    temperature: float = 0.0,
):
```

**实现步骤：**

```
① 初始化三个变量:
     current     = raw            当前要处理的文本
     last_output = raw            最后一次失败的那份
     last_error  = ""             最后一次的错误

② for attempt in range(max_retries + 1):        ← 首次 + N 次重试

     ③ 剥壳:  text = strip_code_fence(current)

     ④ 解析 JSON:
          data = None                          ← ★ 写在 try 外面!
          try:
              data = json.loads(text)
          except (json.JSONDecodeError, ValueError) as e:
              last_error = f"输出不是合法的 JSON：{e}\n请输出严格的 JSON。"

     ⑤ 校验:
          if data is not None:                 ← 用 data 判断"解析成功没有"
              try:
                  return model.model_validate(data)          ★ 出口 1
              except ValidationError as e:
                  last_error = format_validation_errors(model, e.errors())

     ⑥ 失败处理:
          last_output = text
          if llm is None or attempt == max_retries:
              raise ContractError(model, last_error)          ★ 出口 2

     ⑦ 重试:
          prompt = _build_repair_prompt(original_task, last_output, last_error)
          resp = llm.complete(...)  或  llm.chat.completions.create(...)
          current = resp.content or ""

⑧ (循环外) raise ContractError(model, last_error or "校验失败")
```

**关键提示：**

### ① ★ 循环范围为什么是 `max_retries + 1`

```
max_retries = "重试"次数
循环次数    = 首次 + 重试 = 1 + max_retries
```

**`max_retries=2` → `range(3)` → attempt = 0, 1, 2**

| attempt | 是什么 |
|---|---|
| 0 | **首次尝试** |
| 1 | 第 1 次重试 |
| 2 | 第 2 次重试 |

**★ 注意：调 LLM 的次数 = `max_retries`（因为首次不调，直接用 `raw`）**

### ② ★ `data = None` 为什么在 `try` 外面

**因为它要当"解析成功没有"的标志：**

```python
if data is not None:          # ← 后面用这个判断
```

**解析失败时 `data` 保持 `None`，就跳过校验直接进入失败处理。**

### ③ ★ `return` 在 `try` 里面

**这是唯一的成功出口。校验通过立刻返回。**

**失败时**没有 return 也没有 raise**，只是记录错误，然后"掉出" if 块继续往下。**

### ④ ★ 两个放弃条件

| 条件 | 含义 |
|---|---|
| `llm is None` | 没传客户端 → 没法重试（纯校验模式） |
| `attempt == max_retries` | 重试用完了 |

**⚠️ 这个判断在**调 LLM 之前**，所以最后一次失败不会再调模型。**

### ⑤ 重试时只发一条消息

```python
messages=[{"role": "user", "content": prompt}]
```

**没有对话历史** —— 因为这是独立任务"修正这段 JSON"，该给的信息都在 prompt 里。

### ⑥ `temperature=0.0`

**重试时追求确定性。** 温度高会让模型"发挥创意"，不利于改格式。

### ⑦ 循环外的兜底 `raise`

**理论上永远执行不到**（循环内要么 return 要么 raise）。

**但留着有两个作用：**

1. **让类型检查器满意**（函数声明返回 `BaseModel`）
2. **防御性编程**

---

## 【第四批验收】

**保存为 `check_05d_retry.py`：**

```python
"""构建手册 05 第四批验收 —— 校验重试"""

import json

from miniagent.models.schemas import (
    ContractError, TravelPlan, _build_repair_prompt, validate_or_retry,
)

passed = 0
failed = []


def check(name, fn):
    global passed
    try:
        fn()
        passed += 1
        print(f"  ✅ {name}")
    except AssertionError as e:
        failed.append((name, str(e)))
        print(f"  ❌ {name}: {e}")
    except Exception as e:
        failed.append((name, f"{type(e).__name__}: {e}"))
        print(f"  ❌ {name}: {type(e).__name__}: {e}")


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.tool_calls = []


class FakeLLM:
    """假的 LLM 客户端 —— 只实现 complete()。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def complete(self, messages, *, tools=None, temperature=0.0):
        self.calls.append({
            "messages": [m.to_openai_dict() for m in messages],
            "temperature": temperature,
        })
        if not self._responses:
            raise AssertionError("脚本用尽了")
        return FakeResponse(self._responses.pop(0))


import asyncio


def run(client=None, raw="", **kw):
    """把 async 的 complete 包成同步,让 validate_or_retry 能用。"""

    class SyncLLM:
        def __init__(self, inner):
            self.inner = inner
            self.calls = inner.calls

        def complete(self, messages, *, tools=None, temperature=0.0):
            return asyncio.run(
                self.inner.complete(messages, tools=tools, temperature=temperature)
            )

    if client is None:
        return validate_or_retry(TravelPlan, raw, **kw)
    sync = SyncLLM(client)
    return validate_or_retry(TravelPlan, raw, llm=sync, **kw)


GOOD = json.dumps({"destination": "北京", "days": 3, "style": "relaxed"},
                  ensure_ascii=False)
BAD = json.dumps({"destination": "北京", "days": "三天", "style": "relaxed"},
                 ensure_ascii=False)


print("=" * 60); print("_build_repair_prompt"); print("=" * 60)

def t1():
    p = _build_repair_prompt("规划北京三日游", '{"days": "三天"}', "字段 days 期望整数")
    assert "规划北京三日游" in p, "★ 要有原始任务"
    assert '{"days": "三天"}' in p, "★ 要有上次输出"
    assert "字段 days 期望整数" in p, "★ 要有具体错误"
check("★ 三要素齐全", t1)

def t2():
    p = _build_repair_prompt("", "bad", "err")
    assert "【原始任务】" not in p, f"★ 空任务不该出现标签: {p}"
    assert "【你上一次的输出】" in p, p
check("★ 空任务时省略该段", t2)


print(); print("=" * 60); print("validate_or_retry"); print("=" * 60)

def t3():
    plan = run(raw=GOOD)
    assert plan.days == 3, plan.days
check("第一次就成功", t3)

def t4():
    """★ 第一次就对时,不调 LLM。"""
    client = FakeLLM([])
    plan = run(client=client, raw=GOOD)
    assert plan.days == 3
    assert len(client.calls) == 0, f"★ 不该调 LLM,实际 {len(client.calls)} 次"
check("★ 首次成功不调 LLM", t4)

def t5():
    client = FakeLLM([GOOD])
    plan = run(client=client, raw=BAD, original_task="规划北京")
    assert plan.days == 3
    assert len(client.calls) == 1, f"★ 应该重试 1 次,实际 {len(client.calls)}"
check("★ 重试一次后成功", t5)

def t6():
    """★ 重试提示里必须含具体错误。"""
    client = FakeLLM([GOOD])
    run(client=client, raw=BAD, original_task="规划北京")
    prompt = client.calls[0]["messages"][0]["content"]
    assert "days" in prompt, prompt
    assert "三天" in prompt, prompt
    assert "规划北京" in prompt, prompt
check("★ 重试提示含具体错误和任务", t6)

def t7():
    client = FakeLLM([BAD, BAD, BAD])
    try:
        run(client=client, raw=BAD, max_retries=2)
        raise AssertionError("★ 应该抛 ContractError")
    except ContractError:
        pass
    assert len(client.calls) == 2, f"★ 重试次数应该等于 max_retries: {len(client.calls)}"
check("★ 重试耗尽抛异常", t7)

def t8():
    try:
        run(raw=BAD)
        raise AssertionError("★ 不传 llm 应该直接抛")
    except ContractError:
        pass
check("★ 不传 llm 时不重试", t8)

def t9():
    plan = validate_or_retry(TravelPlan, f"```json\n{GOOD}\n```")
    assert plan.destination == "北京"
check("markdown 包裹也能过", t9)

def t10():
    client = FakeLLM([GOOD])
    plan = run(client=client, raw="这不是JSON")
    assert plan.days == 3
    assert len(client.calls) == 1
check("★ 不是 JSON 也能重试", t10)

def t11():
    client = FakeLLM([])
    try:
        run(client=client, raw=BAD, max_retries=0)
        raise AssertionError("应该抛异常")
    except ContractError:
        pass
    assert len(client.calls) == 0, "★ max_retries=0 时不该调 LLM"
check("★ max_retries=0", t11)

def t12():
    raw = json.dumps({"destination": "北京", "days": 3, "humidity": 40},
                     ensure_ascii=False)
    plan = validate_or_retry(TravelPlan, raw)
    assert plan.destination == "北京"
check("多余字段被忽略", t12)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ 第四批全部通过 ({passed}/{passed})")
print("=" * 60)
```

**期望：12/12**

---

# 六、常见错误

## 第一批（数据契约）

| # | 错误 | 症状 |
|---|---|---|
| 1 | `BaseContract` 定义在子类后面 | `NameError` |
| 2 | `class TravelStyle(Enum)` 少了 `str` | 测试 8 失败 |
| 3 | validator 忘了 `mode="before"` | 测试 1 报类型错误（清洗不生效） |
| 4 | validator 写在类**外面** | 语法/缩进错误 |
| 5 | 忘了 `from pydantic import Field` | `NameError: Field` |
| 6 | 约束写成注释没实现 | 测试 9-12 不会报错（该报的没报） |
| 7 | `Field` 参数写错（`gt` 写成 `greater`） | `TypeError` |

## 第二批（工具函数）

| # | 错误 | 症状 |
|---|---|---|
| 8 | 正则忘了 `re.DOTALL` | 测试 6 失败：多行 JSON 匹配不上 |
| 9 | 用了 `sub("")` | 测试 1 返回空字符串 |
| 10 | `_format_loc` 忘了空判断 | 测试 10 失败：返回 `""` |
| 11 | `_format_value` 用了 `str()` | 测试 11 失败：字符串没引号 |
| 12 | 截断长度算错（`[:80] + "..."` 得 83） | 测试 14 失败 |

## 第三批（错误翻译）

| # | 错误 | 症状 |
|---|---|---|
| 13 | `_TYPE_HINTS` 用了方括号 `[]` | 语法错误 |
| 14 | 没排除 `missing` | 测试 2 失败 |
| 15 | `err.get("ctx").get(...)` 少了 `{}` | `AttributeError` |
| 16 | 边界用四个 `if` 复制粘贴 | 容易漏一个类型 |
| 17 | `replace("or", "/")` 没空格 | 值里含 "or" 时被误替换 |
| 18 | 循环里先 `lines.append(line)` 再补 `line` | 补的内容没生效 |

## 第四批（校验重试）

| # | 错误 | 症状 |
|---|---|---|
| 19 | `if original_task is not None:` | 测试 2 失败：空任务也加了标签 |
| 20 | `data = None` 写在 `try` 里 | 异常时可能 `NameError` |
| 21 | `range(max_retries)` 少了 `+1` | 重试次数少一次 |
| 22 | `raise` 写在调 LLM 之后 | 测试 7 失败：会多调一次 |
| 23 | 忘了循环外的兜底 `raise` | 函数可能返回 `None` |
| 24 | `current = resp.content` 忘了 `or ""` | content 为 `None` 时报错 |

---

# 七、写代码时的思维陷阱（本组件特有）

## 陷阱 1：`missing` 的 `input` 不是字段值

**这是调试时才发现的问题。**

```
Pydantic 的 input 字段含义【依赖错误类型】
  missing        → 父对象
  其他           → 字段值本身
```

**所以不能一律打印。**

## 陷阱 2：`repr(None)` 是字符串 `"None"`

```python
repr(None)     # → "None"      ← 字符串,不是 None!
```

**所以判断必须放在调用**前**：**

```python
value = err.get("input")
if value is not None:          # ← 判原始值
    line += f"（实际收到 {_format_value(value)}）"
```

**如果先 `repr` 再判断，`"None"` 是非空字符串（真值），会拼出废话。**

## 陷阱 3：链式 `.get()` 里 `{}` 是桥梁

```python
err.get("ctx", {}).get("expected")
#   ↑ 不是随便给默认值,是让第二步能安全调用
```

## 陷阱 4：`if x:` vs `if x is not None:`

| 判断 | `None` | `""` | `"abc"` |
|---|---|---|---|
| `if x:` | ❌ | ❌ | ✅ |
| `if x is not None:` | ❌ | **✅** | ✅ |

**问自己："空字符串在这个场景算不算有值？"**

## 陷阱 5：`return` 在 `try` 里还是外

**在 `validate_or_retry` 里：**

```python
try:
    return model.model_validate(data)      # ★ 在里面 —— 成功就立刻返回
except ValidationError as e:
    last_error = ...                        # 失败:只记错误
```

**失败时"掉出" if 块继续往下 —— 这就是控制流。**

## 陷阱 6：`data = None` 的位置

**必须在 `try` **外面**。**

**因为它要当"解析成功没有"的标志，异常时也要保持 `None`。**

---

# 八、完成标志

**四批全过：**

- [ ] 第一批 14/14
- [ ] 第二批 15/15
- [ ] 第三批 8/8
- [ ] 第四批 12/12

**并且能回答：**

- [ ] 为什么 validator 要 `mode="before"`？
- [ ] 为什么 `_format_loc` 要判空？
- [ ] 为什么 `missing` 不打印 `input`？
- [ ] 为什么链式 `.get()` 要给 `{}`？
- [ ] 为什么循环范围是 `max_retries + 1`？
- [ ] 为什么 `if original_task:` 不用 `is not None`？

**全部打勾后，进入构建手册 06（config.py + llm.py）。**

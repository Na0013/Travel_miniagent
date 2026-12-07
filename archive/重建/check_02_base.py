"""构建手册 02 的验收脚本 —— tools/base.py"""

import asyncio

from miniagent.tools.base import (
    ToolResult,
    annotation_to_schema,
    parse_docstring,
    tool,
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


# ---------------------------------------------------------------------------
print("=" * 60); print("parse_docstring"); print("=" * 60)

def t1():
    doc = """查询指定城市的当前天气。

Args:
    city: 城市名，如 北京
    unit: 温度单位
"""
    desc, params = parse_docstring(doc)
    assert desc == "查询指定城市的当前天气。", f"描述错了: {desc!r}"
    assert params == {"city": "城市名，如 北京", "unit": "温度单位"}, f"参数错了: {params}"
check("解析标准 docstring", t1)

def t2():
    desc, params = parse_docstring("获取当前时间。")
    assert desc == "获取当前时间。", f"描述错了: {desc!r}"
    assert params == {}, f"应该是空字典: {params}"
check("没有 Args 段时参数是空字典", t2)

def t3():
    doc = """格式化时间。

Args:
    fmt: 时间格式，如 HH:MM:SS
"""
    _, params = parse_docstring(doc)
    assert params["fmt"] == "时间格式，如 HH:MM:SS", \
        f"★ 冒号被切碎了: {params['fmt']!r}"
check("★ split 只切一刀(说明里的冒号保留)", t3)

def t4():
    doc = """第一行描述。
第二行描述。

Args:
    x: 参数
"""
    desc, _ = parse_docstring(doc)
    assert desc == "第一行描述。 第二行描述。", f"多行拼接错了: {desc!r}"
check("多行描述用空格拼接", t4)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("annotation_to_schema"); print("=" * 60)

def t5():
    for py_type, json_type in [(str, "string"), (int, "integer"),
                                (float, "number"), (bool, "boolean")]:
        got = annotation_to_schema(py_type)["type"]
        assert got == json_type, f"{py_type} 应该是 {json_type},实际 {got}"
check("四种基础类型映射", t5)

def t6():
    s = annotation_to_schema(str, "城市名")
    assert s == {"type": "string", "description": "城市名"}, s
check("带 description", t6)

def t7():
    s = annotation_to_schema(str)
    assert "description" not in s, f"★ 空说明不该有该键: {s}"
check("★ 空 description 不输出该键", t7)

def t8():
    class Whatever:
        pass
    s = annotation_to_schema(Whatever)
    assert s["type"] == "string", f"★ 未知类型应该兜底成 string: {s}"
check("★ 未知类型兜底", t8)

def t8b():
    assert annotation_to_schema(list)["type"] == "array"
    assert annotation_to_schema(dict)["type"] == "object"
check("★ list/dict 映射到 array/object", t8b)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("Tool schema 生成"); print("=" * 60)

@tool
def get_weather(city: str, unit: str = "celsius") -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
        unit: 温度单位
    """
    return "晴,25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


@tool
def no_args() -> str:
    """没有参数的工具。"""
    return "ok"


@tool
async def async_echo(text: str) -> str:
    """异步回显。

    Args:
        text: 要回显的文本
    """
    return f"echo: {text}"


@tool
def always_fails() -> str:
    """总是失败的工具。"""
    raise ValueError("故意失败")


def t9():
    s = get_weather.to_openai_schema()
    assert s["type"] == "function", s
    assert s["function"]["name"] == "get_weather", s
    assert s["function"]["description"] == "查询指定城市的当前天气。", s
check("schema 顶层结构", t9)

def t10():
    props = get_weather.to_openai_schema()["function"]["parameters"]["properties"]
    assert props["city"]["type"] == "string", props
    assert props["city"]["description"] == "城市名，如 北京", props
    assert props["unit"]["type"] == "string", props
check("parameters.properties 正确", t10)

def t11():
    params = get_weather.to_openai_schema()["function"]["parameters"]
    assert params["required"] == ["city"], \
        f"★ unit 有默认值,不该进 required: {params['required']}"
check("★ 有默认值的参数不进 required", t11)

def t12():
    params = add.to_openai_schema()["function"]["parameters"]
    assert set(params["required"]) == {"a", "b"}, params
check("没有默认值时都在 required", t12)

def t13():
    params = no_args.to_openai_schema()["function"]["parameters"]
    assert params == {"type": "object", "properties": {}, "required": []}, params
check("无参数工具结构完整", t13)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("Tool.execute"); print("=" * 60)

def t14():
    r = asyncio.run(get_weather.execute(city="北京"))
    assert isinstance(r, ToolResult), type(r)
    assert r.content == "晴,25℃", r
    assert r.is_error is False, r
check("同步工具执行成功", t14)

def t15():
    r = asyncio.run(async_echo.execute(text="你好"))
    assert r.content == "echo: 你好", r
    assert "coroutine" not in r.content, f"★ async 没被 await: {r.content}"
check("★ 异步工具被正确 await", t15)

def t16():
    r = asyncio.run(get_weather.execute(wrong_param="x"))
    assert r.is_error is True, f"★ 参数错应该返回错误,不抛异常: {r}"
    assert "wrong_param" in r.content, r
check("★ 参数名错返回错误不抛异常", t16)

def t17():
    r = asyncio.run(get_weather.execute())
    assert r.is_error is True, r
check("缺参数返回错误", t17)

def t18():
    r = asyncio.run(always_fails.execute())
    assert r.is_error is True, f"★ 内部异常应该被捕获: {r}"
    assert "故意失败" in r.content, r
check("★ 工具内部异常被捕获", t18)

def t19():
    r = asyncio.run(add.execute(a=1, b=2))
    assert r.content == "3", r
    assert isinstance(r.content, str), f"★ 应该转成字符串: {type(r.content)}"
check("★ 返回值被转成字符串", t19)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("装饰器行为"); print("=" * 60)

def t20():
    from miniagent.tools.base import Tool
    assert isinstance(get_weather, Tool), \
        f"★ 装饰后应该是 Tool 对象,实际 {type(get_weather)}"
check("★ 装饰后是 Tool 对象不是函数", t20)

def t21():
    assert get_weather.name == "get_weather", get_weather.name
    assert get_weather.description == "查询指定城市的当前天气。", get_weather.description
check("Tool 有 name 和 description", t21)

def t22():
    assert callable(get_weather.func), "原始函数应该能通过 .func 访问"
    assert get_weather.func("北京", "celsius") == "晴,25℃"
check("原始函数保留在 .func", t22)


# ---------------------------------------------------------------------------
print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    print()
    print("失败项:")
    for name, err in failed:
        print(f"  ❌ {name}")
        print(f"     {err}")
else:
    print(f"✅ 全部通过 ({passed}/{passed})")
print("=" * 60)

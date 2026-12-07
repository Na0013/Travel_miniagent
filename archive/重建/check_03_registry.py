"""构建手册 03 的验收脚本 —— tools/registry.py"""

import asyncio

from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry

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


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
    """
    return f"{city}：晴，25℃"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和。

    Args:
        a: 第一个整数
        b: 第二个整数
    """
    return a + b


def make_reg():
    reg = ToolRegistry()
    reg.register(get_weather)
    reg.register(add)
    return reg


# ---------------------------------------------------------------------------
print("=" * 60); print("注册 / 删除"); print("=" * 60)

def t1():
    reg = make_reg()
    assert reg.names() == ["add", "get_weather"], reg.names()
check("register 后 names 有序", t1)

def t2():
    reg = make_reg()
    try:
        reg.register(get_weather)
        raise AssertionError("★ 重名应该报错")
    except ValueError as e:
        assert "get_weather" in str(e), f"错误信息里应有工具名: {e}"
check("★ 重名默认报错", t2)

def t3():
    reg = make_reg()
    other = tool(lambda city: "别的")
    other.name = "get_weather"
    reg.register(other, replace=True)          # 不该报错
    assert reg.get("get_weather") is other
check("replace=True 允许覆盖", t3)

def t4():
    reg = make_reg()
    reg.unregister("add")
    reg.unregister("add")                      # 第二次不该炸
    assert reg.names() == ["get_weather"], reg.names()
check("unregister 幂等", t4)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("查询"); print("=" * 60)

def t5():
    reg = make_reg()
    assert reg.get("add") is add
check("get 返回正确对象", t5)

def t6():
    reg = make_reg()
    try:
        reg.get("nope")
        raise AssertionError("★ get 找不到应该抛异常")
    except KeyError as e:
        assert "add" in str(e), f"★ 错误信息里要列出可用工具: {e}"
check("★ get 找不到抛异常且列出可用工具", t6)

def t7():
    reg = make_reg()
    assert reg.has("add") is True
    assert reg.has("nope") is False
check("has 判断存在", t7)

def t8():
    reg = make_reg()
    assert len(reg) == 2, len(reg)
check("__len__", t8)

def t9():
    reg = make_reg()
    assert "add" in reg
    assert "nope" not in reg
check("__contains__", t9)

def t10():
    reg = make_reg()
    r = repr(reg)
    assert "add" in r and "get_weather" in r, f"__repr__ 应显示工具: {r}"
check("__repr__ 显示工具列表", t10)

def t11():
    reg = make_reg()
    objs = reg.tools()
    assert len(objs) == 2, objs
    names_from_objs = [t.name for t in objs]
    assert names_from_objs == reg.names(), \
        f"★ tools() 顺序应该和 names() 一致: {names_from_objs} vs {reg.names()}"
check("★ tools() 顺序和 names() 一致", t11)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("导出 schema"); print("=" * 60)

def t12():
    reg = make_reg()
    schemas = reg.to_openai_schemas()
    assert isinstance(schemas, list), type(schemas)
    assert len(schemas) == 2, len(schemas)
    names = {s["function"]["name"] for s in schemas}
    assert names == {"add", "get_weather"}, names
check("to_openai_schemas 返回列表", t12)

def t13():
    reg = ToolRegistry()
    assert reg.to_openai_schemas() == []
check("空注册表返回空列表", t13)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("执行"); print("=" * 60)

def t14():
    reg = make_reg()
    r = asyncio.run(reg.execute("add", {"a": 1, "b": 2}))
    assert r.content == "3", r
    assert r.is_error is False, r
check("execute 成功", t14)

def t15():
    reg = make_reg()
    r = asyncio.run(reg.execute("nope", {}))
    assert r.is_error is True, f"★ 工具不存在应该返回错误,不抛异常: {r}"
    assert "nope" in r.content, r
    assert "add" in r.content, f"★ 错误信息里要有可用工具: {r.content}"
check("★ 工具不存在返回错误且列出可用工具", t15)

def t16():
    reg = make_reg()
    r = asyncio.run(reg.execute("add", {"a": 1}))       # 缺 b
    assert r.is_error is True, f"★ 参数错应该返回错误: {r}"
check("★ 参数错返回错误不抛异常", t16)

def t17():
    reg = make_reg()
    r = asyncio.run(reg.execute("get_weather", {"city": "北京"}))
    assert r.content == "北京：晴，25℃", r
check("★ 参数被正确解包(**arguments)", t17)


# ---------------------------------------------------------------------------
print(); print("=" * 60); print("多个注册表互不影响"); print("=" * 60)

def t18():
    reg1 = ToolRegistry()
    reg2 = ToolRegistry()
    reg1.register(add)
    reg2.register(get_weather)
    assert reg1.names() == ["add"], reg1.names()
    assert reg2.names() == ["get_weather"], reg2.names()
check("★ 每个注册表有独立的字典", t18)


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

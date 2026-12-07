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
    assert "允许的选项" in msg, msg
    assert "relaxed" in msg, msg
    assert "intensive" in msg, msg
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

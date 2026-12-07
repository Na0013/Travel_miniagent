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
    w = WeatherInfo(city="  北京  ", condition=" 晴 ", temperature_c=25)
    assert w.city == "北京", f"★ 该去空格: {w.city!r}"
    assert w.condition == "晴", f"★ 该去空格: {w.condition!r}"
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

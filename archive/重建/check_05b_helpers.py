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

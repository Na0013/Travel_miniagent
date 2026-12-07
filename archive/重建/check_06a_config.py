"""构建手册 06 第一部分验收 —— config.py"""

import os

from miniagent.core.config import LLMConfig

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


print("=" * 60); print("LLMConfig"); print("=" * 60)

def t1():
    cfg = LLMConfig.load()
    assert cfg.api_key, "api_key 不该为空"
    assert cfg.base_url, "base_url 不该为空"
    assert cfg.model, "model 不该为空"
check("load() 能读到三个必填字段", t1)

def t2():
    cfg = LLMConfig.load()
    assert cfg.api_key.startswith("sk-"), \
        f"★ api_key 看起来不对: {cfg.api_key[:10]}..."
check("★ api_key 是从环境变量读的", t2)

def t3():
    cfg = LLMConfig.load()
    assert "http" in cfg.base_url, cfg.base_url
check("base_url 是 URL", t3)

def t4():
    cfg = LLMConfig.load()
    assert cfg.timeout == 60.0, cfg.timeout
    assert cfg.max_retries == 3, cfg.max_retries
check("默认值生效", t4)

def t5():
    """★ 代码里不该有明文 Key。"""
    import inspect
    src = inspect.getsource(LLMConfig)
    import re
    found = re.findall(r"sk-[a-zA-Z0-9]{20,}", src)
    assert not found, f"★★ 代码里有明文 Key! {found}"
check("★★ 没有明文 API Key", t5)

def t6():
    """★ 用的是环境变量的名字,不是 Key 本身。"""
    import inspect
    src = inspect.getsource(LLMConfig)
    assert "DEEPSEEK_API_KEY" in src, \
        "应该读环境变量 DEEPSEEK_API_KEY"
check("★ 读的是环境变量名", t6)

print()
print("=" * 60)
if failed:
    print(f"通过 {passed}/{passed + len(failed)}")
    for name, err in failed:
        print(f"  ❌ {name}: {err}")
else:
    print(f"✅ config.py 全部通过 ({passed}/{passed})")
print("=" * 60)

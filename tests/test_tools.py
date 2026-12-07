"""工具系统的单元测试：schema 自动生成 / 执行 / 注册表。

用 pytest 跑：
    pytest tests/test_tools.py -v

关于 async 测试：
    本环境没装 pytest-asyncio,所以用 asyncio.run() 把协程跑成同步测试。
    如果以后装了 pytest-asyncio,可以把这些函数改成 async def 并加
    @pytest.mark.asyncio,语义是一样的。

本文件不依赖网络和 API Key。
"""

import asyncio
import time

import pytest

from miniagent.tools.base import (
    DEFAULT_TOOL_TIMEOUT,
    ToolResult,
    annotation_to_schema,
    parse_docstring,
    tool,
)
from miniagent.tools.registry import ToolRegistry


# 统一的测试工具定义（写在模块级,方便多处复用）
@tool
def get_weather(city: str, unit: str = "celsius") -> str:
    """查询指定城市的当前天气。

    Args:
        city: 城市名，如 北京
        unit: 温度单位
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


@tool
async def async_echo(text: str) -> str:
    """异步回显。

    Args:
        text: 要回显的文本
    """
    return f"echo: {text}"


@tool
def always_fails() -> str:
    """一个总是失败的工具。"""
    raise ValueError("这个工具故意失败")


@tool
async def slow_async_tool(seconds: float = 0.2) -> str:
    """故意变慢的异步工具。

    Args:
        seconds: 睡眠秒数
    """
    await asyncio.sleep(seconds)
    return "done"


@tool
def blocking_tool(seconds: float = 0.2) -> str:
    """故意阻塞的同步工具。

    Args:
        seconds: 阻塞秒数
    """
    time.sleep(seconds)
    return "done"


@tool
def empty_tool() -> str:
    """返回空字符串的工具。"""
    return ""


# ---------------------------------------------------------------------------
# parse_docstring
# ---------------------------------------------------------------------------

class TestParseDocstring:
    def test_extracts_description_and_params(self):
        doc = """查询指定城市的当前天气。

Args:
    city: 城市名，如 北京
    unit: 温度单位
"""
        desc, params = parse_docstring(doc)

        assert desc == "查询指定城市的当前天气。"
        assert params == {"city": "城市名，如 北京", "unit": "温度单位"}

    def test_no_args_section(self):
        """没有 Args: 段时,描述照常提取,参数是空字典。"""
        desc, params = parse_docstring("获取当前时间。")

        assert desc == "获取当前时间。"
        assert params == {}

    def test_split_limit_keeps_colon_in_description(self):
        """★ split(":", 1) 只切一刀 —— 参数说明里有冒号也不会被切碎。"""
        doc = """格式化时间。

Args:
    fmt: 时间格式，如 HH:MM:SS
"""
        _, params = parse_docstring(doc)

        assert params["fmt"] == "时间格式，如 HH:MM:SS"      # ← 冒号完整保留

    def test_multiline_description_joined_with_space(self):
        """多行描述用空格拼接,不会粘连。"""
        doc = """第一行描述。
第二行描述。

Args:
    x: 参数
"""
        desc, _ = parse_docstring(doc)

        assert desc == "第一行描述。 第二行描述。"


# ---------------------------------------------------------------------------
# annotation_to_schema
# ---------------------------------------------------------------------------

class TestAnnotationToSchema:
    @pytest.mark.parametrize(
        "annotation,expected",
        [
            (str, "string"),
            (int, "integer"),
            (float, "number"),
            (bool, "boolean"),
        ],
    )
    def test_basic_type_mapping(self, annotation, expected):
        assert annotation_to_schema(annotation)["type"] == expected

    def test_includes_description(self):
        s = annotation_to_schema(str, "城市名")

        assert s == {"type": "string", "description": "城市名"}

    def test_omits_empty_description(self):
        """★ 没说明时不加 description 键（不是加空字符串）。"""
        s = annotation_to_schema(str)

        assert "description" not in s

    def test_unknown_type_falls_back_to_string(self):
        """★ 兜底：不认识类型时当字符串,不崩。"""
        assert annotation_to_schema(list)["type"] == "string"


# ---------------------------------------------------------------------------
# Tool.to_openai_schema
# ---------------------------------------------------------------------------

class TestToolSchema:
    def test_name_and_description(self):
        schema = get_weather.to_openai_schema()

        assert schema["type"] == "function"
        assert schema["function"]["name"] == "get_weather"
        assert schema["function"]["description"] == "查询指定城市的当前天气。"

    def test_parameters_structure(self):
        params = get_weather.to_openai_schema()["function"]["parameters"]

        assert params["type"] == "object"
        assert params["properties"]["city"]["type"] == "string"
        assert params["properties"]["city"]["description"] == "城市名，如 北京"
        assert params["properties"]["unit"]["type"] == "string"

    def test_required_excludes_params_with_default(self):
        """★ 有默认值的参数不进 required。"""
        params = get_weather.to_openai_schema()["function"]["parameters"]

        assert params["required"] == ["city"]                  # unit 不在里面

    def test_all_params_required_when_no_defaults(self):
        """没有默认值时,两个参数都进 required。"""
        params = add.to_openai_schema()["function"]["parameters"]

        assert set(params["required"]) == {"a", "b"}

    def test_tool_without_args_section(self):
        """函数没有 Args 段时,properties 为空但结构完整。"""
        params = always_fails.to_openai_schema()["function"]["parameters"]

        assert params == {"type": "object", "properties": {}, "required": []}


# ---------------------------------------------------------------------------
# Tool.execute
# ---------------------------------------------------------------------------

class TestToolExecute:
    def test_sync_tool_success(self):
        result = asyncio.run(get_weather.execute(city="北京"))

        assert isinstance(result, ToolResult)
        assert result.content == "北京：晴，25℃"
        assert result.is_error is False

    def test_async_tool_is_awaited(self):
        """★ async 工具必须被正确 await（不判断就会拿到协程对象）。"""
        result = asyncio.run(async_echo.execute(text="你好"))

        assert result.content == "echo: 你好"
        assert "coroutine" not in result.content              # ← 关键断言

    def test_wrong_param_name_returns_error_not_raises(self):
        """★ 参数名错 → 返回错误,不抛异常。"""
        result = asyncio.run(get_weather.execute(wrong_param="x"))

        assert result.is_error is True
        assert "wrong_param" in result.content

    def test_missing_param_returns_error(self):
        result = asyncio.run(get_weather.execute())

        assert result.is_error is True

    def test_tool_internal_exception_is_caught(self):
        """★ 工具内部抛异常 → 转成 ToolResult,循环不会断。"""
        result = asyncio.run(always_fails.execute())

        assert result.is_error is True
        assert "故意失败" in result.content

    def test_result_is_always_string(self):
        """整数返回值也要被转成字符串（ToolResult.content 声明是 str）。"""
        result = asyncio.run(add.execute(a=1, b=2))

        assert result.content == "3"
        assert isinstance(result.content, str)


# ---------------------------------------------------------------------------
# Tool.execute 的失败分类与超时
# ---------------------------------------------------------------------------

class TestToolExecuteFailureClassification:
    def test_exception_sets_error_type(self):
        result = asyncio.run(always_fails.execute())

        assert result.error_type == "exception"

    def test_sync_tool_timeout(self):
        """同步工具放到线程里执行，超时才能生效且不阻塞事件循环。"""
        blocking_tool.timeout = 0.01
        try:
            result = asyncio.run(blocking_tool.execute(seconds=0.2))
        finally:
            blocking_tool.timeout = DEFAULT_TOOL_TIMEOUT

        assert result.is_error is True
        assert result.error_type == "timeout"
        assert "超时" in result.content

    def test_async_tool_timeout(self):
        slow_async_tool.timeout = 0.01
        try:
            result = asyncio.run(slow_async_tool.execute(seconds=0.2))
        finally:
            slow_async_tool.timeout = DEFAULT_TOOL_TIMEOUT

        assert result.is_error is True
        assert result.error_type == "timeout"

    def test_timeout_does_not_break_agent_loop(self):
        """超时也只是 ToolResult，不会向上抛异常。"""
        blocking_tool.timeout = 0.01
        try:
            reg = ToolRegistry()
            reg.register(blocking_tool)
            result = asyncio.run(reg.execute("blocking_tool", {"seconds": 0.2}))
        finally:
            blocking_tool.timeout = DEFAULT_TOOL_TIMEOUT

        assert result.is_error is True
        assert result.error_type == "timeout"

    def test_empty_result_is_not_an_error_but_is_classified(self):
        result = asyncio.run(empty_tool.execute())

        assert result.is_error is False
        assert result.error_type == "empty"
        assert result.content == ""

    def test_unknown_tool_sets_not_found(self):
        reg = ToolRegistry()
        reg.register(add)

        result = asyncio.run(reg.execute("nope", {}))

        assert result.error_type == "not_found"


# ---------------------------------------------------------------------------
# ToolRegistry —— 增删查
# ---------------------------------------------------------------------------

class TestToolRegistryBasics:
    def test_register_and_names(self):
        reg = ToolRegistry()
        reg.register(get_weather)
        reg.register(add)

        assert reg.names() == ["add", "get_weather"]          # 有序

    def test_len_and_contains(self):
        reg = ToolRegistry()
        reg.register(add)

        assert len(reg) == 1
        assert "add" in reg
        assert "get_weather" not in reg

    def test_get_returns_tool(self):
        reg = ToolRegistry()
        reg.register(get_weather)

        assert reg.get("get_weather") is get_weather

    def test_has(self):
        reg = ToolRegistry()
        reg.register(add)

        assert reg.has("add") is True
        assert reg.has("nope") is False

    def test_get_unknown_raises_keyerror(self):
        """★ get 找不到会抛异常（面向开发者）。"""
        reg = ToolRegistry()
        reg.register(add)

        with pytest.raises(KeyError) as exc:
            reg.get("nope")

        assert "add" in str(exc.value)                        # 错误信息列出可用工具

    def test_unregister_is_idempotent(self):
        """重复 unregister 不报错。"""
        reg = ToolRegistry()
        reg.register(add)

        reg.unregister("add")
        reg.unregister("add")                                 # 第二次也不该炸
        assert reg.names() == []

    def test_repr_shows_tools(self):
        reg = ToolRegistry()
        reg.register(add)

        assert "add" in repr(reg)


class TestToolRegistryDuplicate:
    def test_duplicate_raises(self):
        """★ 重名默认报错（防止静默覆盖）。"""
        reg = ToolRegistry()
        reg.register(get_weather)

        with pytest.raises(ValueError):
            reg.register(get_weather)

    def test_duplicate_with_replace_true_is_allowed(self):
        """显式 replace=True 时允许覆盖。"""
        reg = ToolRegistry()
        reg.register(get_weather)

        other = tool(lambda city: "别的")                     # 造个同名工具
        other.name = "get_weather"

        reg.register(other, replace=True)                     # 不该报错
        assert reg.get("get_weather") is other


class TestToolRegistrySchemas:
    def test_to_openai_schemas_returns_list(self):
        reg = ToolRegistry()
        reg.register(get_weather)
        reg.register(add)

        schemas = reg.to_openai_schemas()

        assert isinstance(schemas, list)
        assert len(schemas) == 2
        assert {s["function"]["name"] for s in schemas} == {"get_weather", "add"}

    def test_empty_registry_returns_empty_list(self):
        assert ToolRegistry().to_openai_schemas() == []


# ---------------------------------------------------------------------------
# ToolRegistry.execute
# ---------------------------------------------------------------------------

class TestToolRegistryExecute:
    def test_execute_success(self):
        reg = ToolRegistry()
        reg.register(add)

        result = asyncio.run(reg.execute("add", {"a": 1, "b": 2}))

        assert result.content == "3"
        assert result.is_error is False

    def test_execute_unknown_tool_returns_error_not_raises(self):
        """★ 工具不存在 → 返回错误,不抛异常（面向模型）。"""
        reg = ToolRegistry()
        reg.register(add)

        result = asyncio.run(reg.execute("nope", {}))

        assert result.is_error is True
        assert "nope" in result.content
        assert "add" in result.content                        # 错误信息里有可用工具

    def test_execute_with_wrong_args_returns_error(self):
        reg = ToolRegistry()
        reg.register(add)

        result = asyncio.run(reg.execute("add", {"a": 1}))    # 缺 b

        assert result.is_error is True

    def test_execute_async_tool(self):
        reg = ToolRegistry()
        reg.register(async_echo)

        result = asyncio.run(reg.execute("async_echo", {"text": "hi"}))

        assert result.content == "echo: hi"

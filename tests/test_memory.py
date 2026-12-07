"""JSON 文件记忆的单元测试。"""

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from miniagent.memory import FileMemory


@pytest.fixture
def memory_root():
    """在项目内创建独立临时目录，避免测试之间共享文件。"""
    root = Path.cwd() / f".test-memory-{uuid4().hex}"
    root.mkdir()
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_missing_file_starts_empty(memory_root):
    memory = FileMemory(memory_root / "missing.json")

    assert memory.data == {}


def test_existing_json_is_loaded(memory_root):
    path = memory_root / "memory.json"
    path.write_text('{"preferred_city": "北京"}', encoding="utf-8")

    memory = FileMemory(path)

    assert memory.data == {"preferred_city": "北京"}


def test_set_persists_new_and_updated_values(memory_root):
    path = memory_root / "nested" / "memory.json"
    memory = FileMemory(path)

    memory.set("preferred_city", "北京")
    memory.set("preferred_city", "上海")
    memory.set("budget", 3000)

    reloaded = FileMemory(path)
    assert reloaded.data == {"preferred_city": "上海", "budget": 3000}
    assert "上海" in path.read_text(encoding="utf-8")


def test_get_supports_default_value(memory_root):
    memory = FileMemory(memory_root / "memory.json")
    memory.set("preferred_city", "北京")

    assert memory.get("preferred_city") == "北京"
    assert memory.get("missing") is None
    assert memory.get("transport", "未设置") == "未设置"


def test_delete_reports_result_and_persists(memory_root):
    path = memory_root / "memory.json"
    memory = FileMemory(path)
    memory.set("nullable", None)

    assert memory.delete("nullable") is True
    assert memory.delete("nullable") is False
    assert FileMemory(path).data == {}


def test_clear_preserves_dict_identity_and_persists(memory_root):
    path = memory_root / "memory.json"
    memory = FileMemory(path)
    memory.set("city", "北京")
    old_data = memory.data

    memory.clear()

    assert memory.data == {}
    assert old_data is memory.data
    assert json.loads(path.read_text(encoding="utf-8")) == {}
    assert FileMemory(path).data == {}


def test_broken_json_has_clear_error_and_is_not_overwritten(memory_root):
    path = memory_root / "broken.json"
    broken_text = '{"city": "北京"'
    path.write_text(broken_text, encoding="utf-8")

    with pytest.raises(ValueError, match="broken.json") as error:
        FileMemory(path)

    assert isinstance(error.value.__cause__, json.JSONDecodeError)
    assert path.read_text(encoding="utf-8") == broken_text


def test_top_level_json_must_be_object(memory_root):
    path = memory_root / "array.json"
    path.write_text('["北京", "上海"]', encoding="utf-8")

    with pytest.raises(ValueError, match="JSON 对象"):
        FileMemory(path)

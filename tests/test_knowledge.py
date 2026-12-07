"""旅行资料读取与检索的单元测试。

这些测试不加载 Embedding 模型：纯函数直接测，检索流程用假索引替换。
"""

import asyncio
import json
from pathlib import Path

from miniagent.knowledge import search as search_module
from miniagent.knowledge.loader import read_sections
from miniagent.knowledge.search import (
    format_hits,
    load_chunks,
    qualifier_conflict,
    search,
    search_travel_knowledge,
    select_hits,
)


def test_read_sections_groups_paragraphs_by_h2(workdir):
    path = workdir / "BJ99.md"
    path.write_text(
        "# 总标题\n\n"
        "## 第一节\n\n"
        "第一段。\n"
        "第二行。\n\n"
        "第二段。\n",
        encoding="utf-8",
    )

    assert read_sections(path) == [
        ("第一节", "第一段。 第二行。"),
        ("第一节", "第二段。"),
    ]


def test_load_chunks_reads_manifest_and_keeps_source_fields(workdir):
    (workdir / "BJA.md").write_text(
        "# 标题\n\n## 旺季\n\n旺季说明。\n", encoding="utf-8"
    )
    (workdir / "manifest.json").write_text(
        json.dumps(
            {
                "BJA": {
                    "title": "甲资料",
                    "source_url": "https://example.com/a",
                    "recorded_at": "2026-10-20",
                    "note": "学习摘要，出行前请复核官方公告。",
                },
                "BJB": {
                    "title": "缺文件",
                    "source_url": "https://example.com/b",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    chunks = load_chunks(workdir)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["chunk_id"] == "BJA-0001"
    assert chunk["source_id"] == "BJA"
    assert chunk["title"] == "甲资料"
    assert chunk["source_url"] == "https://example.com/a"
    assert chunk["recorded_at"] == "2026-10-20"
    assert chunk["note"] == "学习摘要，出行前请复核官方公告。"
    assert chunk["section"] == "旺季"
    assert chunk["content"] == "旺季说明。"


def test_project_corpus_has_unique_ids_and_sources():
    chunks = load_chunks()

    assert chunks, "项目资料不应为空"
    ids = [chunk["chunk_id"] for chunk in chunks]
    assert len(ids) == len(set(ids))
    assert {chunk["source_id"] for chunk in chunks} >= {"BJ01", "BJ02"}
    for chunk in chunks:
        assert chunk["content"]
        assert chunk["source_url"].startswith("http")
        assert chunk["section"]


def test_select_hits_filters_low_score_and_keeps_order():
    chunks = [
        {"chunk_id": "A-0001", "content": "一"},
        {"chunk_id": "A-0002", "content": "二"},
        {"chunk_id": "A-0003", "content": "三"},
    ]

    hits = select_hits([0.73, 0.44, 0.68], [0, 1, 2], chunks)

    assert [hit["chunk_id"] for hit in hits] == ["A-0001", "A-0003"]
    assert [round(hit["score"], 2) for hit in hits] == [0.73, 0.68]


def test_select_hits_skips_invalid_positions():
    chunks = [{"chunk_id": "A-0001", "content": "一"}]

    assert select_hits([0.9, 0.9], [-1, 5], chunks) == []


def test_qualifier_conflict_on_season():
    """问“淡季”，片段只写“旺季”→ 冲突。"""
    assert qualifier_conflict(
        "颐和园淡季园区大门几点停止入园？",
        "旺季园区大门 6:00 开放，19:00 停止入园。",
    ) is True
    assert qualifier_conflict(
        "颐和园旺季园区大门几点停止入园？",
        "旺季园区大门 6:00 开放，19:00 停止入园。",
    ) is False


def test_qualifier_conflict_on_ticket_area():
    """问“单独收费景点”，片段只写“园区大门”→ 冲突。"""
    assert qualifier_conflict(
        "旺季单独收费景点入口开放到几点？",
        "旺季园区大门 6:00 开放。",
    ) is True
    assert qualifier_conflict(
        "旺季单独收费景点入口开放到几点？",
        "旺季单独收费景点入口 8:00 至 17:30。",
    ) is False


def test_qualifier_absent_does_not_filter():
    """问题里没有限定词时不做判断（不能误伤）。"""
    assert qualifier_conflict(
        "香山红叶最佳观赏时间是什么？",
        "旺季园区大门 6:00 开放。",
    ) is False


def test_qualifier_missing_entirely_is_conflict():
    """问题有季节限定，片段完全没提季节 → 不合格。"""
    assert qualifier_conflict(
        "颐和园淡季园区大门几点停止入园？",
        "园区开放时间为 6:00 至 22:00。",
    ) is True


def test_load_chunks_accepts_manifest_with_bom(workdir):
    """Windows 编辑器保存的 manifest 可能带 BOM，读取不应失败。"""
    (workdir / "BJZ.md").write_text("## 小节\n\n内容。\n", encoding="utf-8")
    manifest = json.dumps(
        {"BJZ": {"title": "带 BOM", "source_url": "https://example.com/z"}},
        ensure_ascii=False,
    )
    (workdir / "manifest.json").write_text("\ufeff" + manifest, encoding="utf-8")

    chunks = load_chunks(workdir)

    assert len(chunks) == 1
    assert chunks[0]["chunk_id"] == "BJZ-0001"


def test_select_hits_drops_chunk_with_conflicting_qualifier():
    chunks = [
        {"chunk_id": "BJ02-0001", "content": "旺季园区大门 6:00 开放。"},
        {"chunk_id": "BJ02-0003", "content": "淡季单独收费景点周二至周日开放。"},
    ]

    hits = select_hits(
        [0.80, 0.72],
        [0, 1],
        chunks,
        question="颐和园淡季单独收费景点几点开放？",
    )

    assert [hit["chunk_id"] for hit in hits] == ["BJ02-0003"]


def test_select_hits_drops_all_when_no_chunk_matches_qualifiers():
    """问“淡季园区大门”：两个片段各错一个限定词，应全部丢弃 → 资料未覆盖。"""
    chunks = [
        {"chunk_id": "BJ02-0001", "content": "旺季园区大门 6:00 开放。"},
        {"chunk_id": "BJ02-0003", "content": "淡季单独收费景点周二至周日开放。"},
    ]

    hits = select_hits(
        [0.80, 0.72],
        [0, 1],
        chunks,
        question="颐和园淡季园区大门几点停止入园？",
    )

    assert hits == []


def test_format_hits_includes_chunk_id_and_source():
    hit = {
        "chunk_id": "BJ02-0001",
        "title": "颐和园",
        "section": "旺季园区",
        "source_url": "https://example.com/yhy",
        "recorded_at": "2026-10-20",
        "note": "摘要，请复核官方公告。",
        "content": "19:00 停止入园。",
        "score": 0.730,
    }

    text = format_hits("几点停止入园", [hit])

    assert "BJ02-0001" in text
    assert "https://example.com/yhy" in text
    assert "0.730" in text
    assert "请复核官方公告" in text
    assert "19:00 停止入园" in text


def test_format_hits_without_hits_says_uncovered():
    text = format_hits("香山红叶", [])

    assert "未在已收录的旅行资料中找到" in text
    assert "香山红叶" in text
    assert "不要引用任何来源链接" in text
    assert "http" not in text


class FakeModel:
    def encode(self, texts, **kwargs):
        return [[0.0]]


class FakeIndex:
    def __init__(self):
        self.k_seen = []

    def search(self, query_vector, k):
        self.k_seen.append(k)
        return [[0.90, 0.20]], [[0, 1]]


def test_search_applies_top_k_and_threshold(monkeypatch):
    chunks = [
        {
            "chunk_id": "A-0001",
            "title": "甲",
            "section": "小节",
            "source_url": "https://example.com/a",
            "recorded_at": "2026-10-20",
            "content": "命中内容。",
        },
        {
            "chunk_id": "A-0002",
            "title": "乙",
            "section": "小节",
            "source_url": "https://example.com/b",
            "recorded_at": "2026-10-20",
            "content": "无关内容。",
        },
    ]
    index = FakeIndex()
    monkeypatch.setattr(
        search_module, "_get_index", lambda directory, model_name: (chunks, index, FakeModel())
    )

    text = search("测试问题", top_k=2, directory=Path("."))

    assert index.k_seen == [2]
    assert "A-0001" in text
    assert "A-0002" not in text


def test_search_reports_empty_corpus(monkeypatch):
    monkeypatch.setattr(
        search_module, "_get_index", lambda directory, model_name: ([], None, None)
    )

    assert "旅行资料库为空" in search("测试问题", directory=Path("."))


def test_tool_returns_search_result(monkeypatch):
    monkeypatch.setattr(search_module, "search", lambda query: f"结果：{query}")

    result = asyncio.run(search_travel_knowledge.execute(query="颐和园"))

    assert result.content == "结果：颐和园"
    assert result.is_error is False


def test_format_hits_keeps_both_sides_of_conflict():
    """资料互相矛盾时，两个片段都要交给模型，不能只留一个。"""
    base = {
        "title": "示例资料",
        "section": "闭园时间",
        "source_url": "https://example.com/a",
        "recorded_at": "2026-10-20",
    }
    hits = [
        {**base, "chunk_id": "X-0001", "content": "闭园时间为 17:00。", "score": 0.70},
        {**base, "chunk_id": "X-0002", "content": "闭园时间为 18:00。", "score": 0.60},
    ]

    text = format_hits("几点闭园", hits)

    assert "X-0001" in text and "X-0002" in text
    assert "17:00" in text and "18:00" in text


def test_format_hits_shows_record_date_for_staleness():
    """过期风险靠“记录日期 + 说明”提示，而不是假装资料永远有效。"""
    hit = {
        "chunk_id": "X-0001",
        "title": "旧资料",
        "section": "开放时间",
        "source_url": "https://example.com/old",
        "recorded_at": "2020-01-01",
        "note": "请以官方最新公告为准。",
        "content": "开放时间 8:00-17:00。",
        "score": 0.66,
    }

    text = format_hits("开放时间", [hit])

    assert "记录日期：2020-01-01" in text
    assert "请以官方最新公告为准" in text

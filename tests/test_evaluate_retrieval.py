"""检索评测指标的定义测试（防止指标算错）。"""

import pytest

from examples.evaluate_retrieval import first_hit_rank, summarize


def test_first_hit_rank_returns_position_or_zero():
    assert first_hit_rank(["A-0001", "A-0002"], ["A-0002"]) == 2
    assert first_hit_rank(["A-0001"], ["B-0001"]) == 0
    assert first_hit_rank([], ["A-0001"]) == 0


def test_first_hit_rank_accepts_any_expected_id():
    assert first_hit_rank(["X", "B", "C"], ["C", "B"]) == 2


def test_summarize_computes_hit_mrr_and_false_positive():
    records = [
        {
            "expected": ["A"],
            "keyword": {"ranked": ["A"], "accepted": True},
            "vector": {"ranked": ["A"], "accepted": True},
        },
        {
            "expected": ["B"],
            "keyword": {"ranked": ["X", "B"], "accepted": True},
            "vector": {"ranked": ["X", "B"], "accepted": True},
        },
        {
            "expected": [],
            "keyword": {"ranked": ["X"], "accepted": True},
            "vector": {"ranked": [], "accepted": False},
        },
    ]

    hit1, hitk, mrr, false_positive = summarize(records, "vector")

    assert hit1 == pytest.approx(0.5)          # 只有第一条 Top1 命中
    assert hitk == pytest.approx(1.0)          # 两条都在 Top3 内
    assert mrr == pytest.approx((1 + 0.5) / 2)  # 名次 1 和 2
    assert false_positive == pytest.approx(0.0)  # 无答案问题被正确拒答


def test_summarize_without_unanswerable_questions():
    records = [
        {
            "expected": ["A"],
            "keyword": {"ranked": ["A"], "accepted": True},
            "vector": {"ranked": ["A"], "accepted": True},
        }
    ]

    assert summarize(records, "keyword")[3] == 0.0

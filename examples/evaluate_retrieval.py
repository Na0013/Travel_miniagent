"""Week 6 检索评测：关键词 / 向量 / 向量+限定词，Hit@k / MRR / 无答案误报。

用法（在 conda miniagent 环境、项目根目录）：
    python -X utf8 examples/evaluate_retrieval.py

评测集：data/eval/retrieval_questions.json
  - expected 非空：资料应命中的片段（可多个，任一命中即算对）
  - expected 为空：资料未覆盖，检索应拒答（无高于阈值的命中）
"""

import argparse
import json
from pathlib import Path

from miniagent.knowledge.loader import extract_keywords
from miniagent.knowledge.search import (
    MIN_RELEVANCE,
    get_index,
    qualifier_conflict,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = PROJECT_ROOT / "data" / "eval" / "retrieval_questions.json"
K = 3


def keyword_rank(chunks, question, k=K):
    """关键词基线：问题里的二字组合在片段正文中出现的种类数。"""
    keywords = extract_keywords(question)
    scored = []
    for chunk in chunks:
        score = sum(keyword in chunk["content"] for keyword in keywords)
        if score > 0:
            scored.append((score, chunk["chunk_id"]))
    scored.sort(key=lambda item: item[0], reverse=True)
    top_score = scored[0][0] if scored else 0
    return [chunk_id for _, chunk_id in scored[:k]], top_score


def vector_pairs(chunks, index, model, question, k=K):
    """向量检索：返回 [(相似度, 片段 ID), ...]，按相似度降序。"""
    query_vector = model.encode(
        [question], convert_to_numpy=True, normalize_embeddings=True
    )
    scores, positions = index.search(query_vector, k=min(k, len(chunks)))
    return [
        (float(score), chunks[int(position)]["chunk_id"])
        for score, position in zip(scores[0], positions[0])
        if int(position) >= 0
    ]


def first_hit_rank(ranked, expected):
    """返回第一个命中片段的名次（从 1 开始），未命中返回 0。"""
    for rank, chunk_id in enumerate(ranked, start=1):
        if chunk_id in expected:
            return rank
    return 0


def summarize(records, key):
    answerable = [record for record in records if record["expected"]]
    unanswerable = [record for record in records if not record["expected"]]

    ranks = [first_hit_rank(record[key]["ranked"], record["expected"]) for record in answerable]
    hit1 = sum(1 for rank in ranks if rank == 1) / len(answerable)
    hitk = sum(1 for rank in ranks if 0 < rank <= K) / len(answerable)
    mrr = sum((1 / rank) if rank else 0 for rank in ranks) / len(answerable)
    false_positive = sum(
        1 for record in unanswerable if record[key]["accepted"]
    ) / len(unanswerable) if unanswerable else 0.0
    return hit1, hitk, mrr, false_positive


def build_records(chunks, index, model, questions):
    content_by_id = {chunk["chunk_id"]: chunk["content"] for chunk in chunks}
    records = []
    for item in questions:
        question = item["question"]
        keyword_ids, keyword_score = keyword_rank(chunks, question)
        pairs = vector_pairs(chunks, index, model, question)
        kept_pairs = [
            (score, chunk_id)
            for score, chunk_id in pairs
            if not qualifier_conflict(question, content_by_id[chunk_id])
        ]
        records.append(
            {
                "id": item["id"],
                "question": question,
                "expected": item["expected"],
                "keyword": {
                    "ranked": keyword_ids,
                    "accepted": keyword_score > 0,
                },
                "vector": {
                    "ranked": [chunk_id for _, chunk_id in pairs],
                    "accepted": bool(pairs) and pairs[0][0] >= MIN_RELEVANCE,
                },
                "vector_qualifier": {
                    "ranked": [chunk_id for _, chunk_id in kept_pairs],
                    "accepted": bool(kept_pairs)
                    and kept_pairs[0][0] >= MIN_RELEVANCE,
                },
            }
        )
    return records


def parse_args():
    parser = argparse.ArgumentParser(description="检索评测：关键词 / 向量 / 向量+限定词")
    parser.add_argument(
        "--questions",
        type=Path,
        default=DEFAULT_QUESTIONS,
        help="评测集 JSON，默认 data/eval/retrieval_questions.json",
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=None,
        help="资料目录，默认 data/travel_docs；复现旧基线可用 data/eval/corpus_v1",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    chunks, index, model = get_index(args.corpus)
    payload = json.loads(args.questions.read_text(encoding="utf-8"))
    records = build_records(chunks, index, model, payload["questions"])

    print(
        f"评测集：{args.questions.name}；语料：{len(chunks)} 个片段；"
        f"问题：{len(records)} 条（K={K}）\n"
    )
    header = " | ".join(["ID", "期望", "关键词", "向量", "向量+限定词", "结果"])
    print(header)
    print("-" * len(header))
    for record in records:
        expected = ", ".join(record["expected"]) or "（应拒答）"
        keyword_ids = ", ".join(record["keyword"]["ranked"]) or "无"
        vector_ids = ", ".join(record["vector"]["ranked"]) or "无"
        filtered_ids = ", ".join(record["vector_qualifier"]["ranked"]) or "无"
        if record["expected"]:
            mark = (
                "✓"
                if first_hit_rank(record["vector_qualifier"]["ranked"], record["expected"])
                else "✗"
            )
        else:
            mark = "误报✗" if record["vector_qualifier"]["accepted"] else "拒答✓"
        print(
            " | ".join(
                [record["id"], expected, keyword_ids, vector_ids, filtered_ids, mark]
            )
        )

    print()
    for key, label in (
        ("keyword", "关键词"),
        ("vector", "向量"),
        ("vector_qualifier", "向量+限定词"),
    ):
        hit1, hitk, mrr, fp = summarize(records, key)
        print(
            f"{label}：Hit@1 {hit1:.3f}  Hit@{K} {hitk:.3f}  MRR {mrr:.3f}  "
            f"无答案误报率 {fp:.3f}"
        )

    print("\n失败与边界案例（以 向量+限定词 为准）：")
    for record in records:
        ranked = record["vector_qualifier"]["ranked"]
        if record["expected"] and not first_hit_rank(ranked, record["expected"]):
            print(f"  {record['id']} 未命中：{record['question']}")
        if not record["expected"] and record["vector_qualifier"]["accepted"]:
            print(f"  {record['id']} 应拒答却命中：{record['question']}")


if __name__ == "__main__":
    main()

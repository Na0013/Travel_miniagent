"""用同一组问题对比关键词检索和向量检索。"""

from pathlib import Path

import faiss
from sentence_transformers import SentenceTransformer

from miniagent.knowledge.loader import extract_keywords, read_sections


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
QUESTIONS = [
    "颐和园旺季园区大门几点停止入园？",  # 用词和资料接近
    "颐和园夏天晚上几点以后不让进？",  # 换一种说法
    "香山红叶最佳观赏时间是什么？",  # 当前资料没有答案
]


def load_chunks(project_root: Path) -> list[dict[str, str]]:
    chunks = []
    docs_dir = project_root / "data" / "travel_docs"
    for source_id in ("BJ01", "BJ02"):
        path = docs_dir / f"{source_id}.md"
        for number, (section, content) in enumerate(read_sections(path), start=1):
            chunks.append(
                {
                    "chunk_id": f"{source_id}-{number:04d}",
                    "section": section,
                    "content": content,
                }
            )
    return chunks


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    chunks = load_chunks(project_root)

    model = SentenceTransformer(MODEL_NAME)
    chunk_vectors = model.encode(
        [chunk["content"] for chunk in chunks],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    index = faiss.IndexFlatIP(chunk_vectors.shape[1])
    index.add(chunk_vectors)

    for question in QUESTIONS:
        print(f"\n问题：{question}")

        # 关键词基线：数一数问题里的二字组合在正文中出现了几次。
        keywords = extract_keywords(question)
        keyword_results = []
        for chunk in chunks:
            score = sum(keyword in chunk["content"] for keyword in keywords)
            if score > 0:
                keyword_results.append((score, chunk))
        keyword_results.sort(key=lambda item: item[0], reverse=True)
        print("关键词检索：")
        if keyword_results:
            for score, chunk in keyword_results[:2]:
                print(
                    f"  {score} | {chunk['chunk_id']} | {chunk['section']} "
                    f"| {chunk['content']}"
                )
        else:
            print("  没有命中")

        # 向量检索：把问题编码，再由 FAISS 找最接近的两个片段。
        question_vector = model.encode(
            [question],
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        scores, positions = index.search(question_vector, k=2)
        print("向量检索：")
        for score, position in zip(scores[0], positions[0]):
            chunk = chunks[position]
            print(
                f"  {score:.3f} | {chunk['chunk_id']} | {chunk['section']} "
                f"| {chunk['content']}"
            )


if __name__ == "__main__":
    main()

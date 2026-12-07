"""用 BJ02 的本地片段观察 Embedding 向量和余弦相似度。"""

from pathlib import Path

from sentence_transformers import SentenceTransformer

from miniagent.knowledge.loader import read_sections


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
QUESTION = "颐和园几点后不能再进园？"


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    document_path = project_root / "data" / "travel_docs" / "BJ02.md"

    sections = read_sections(document_path)
    chunks = [
        {
            "chunk_id": f"BJ02-{index:04d}",
            "section": section,
            "content": content,
        }
        for index, (section, content) in enumerate(sections, start=1)
    ]

    # 第 0 段是问题，后面的段落是资料片段；全部用同一个模型编码。
    texts = [QUESTION, *(chunk["content"] for chunk in chunks)]
    model = SentenceTransformer(MODEL_NAME)
    vectors = model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)

    question_vector = vectors[0]
    print(f"向量维度：{len(question_vector)}")
    print(f"问题向量前 8 个数：{question_vector[:8]}")
    print("\n与问题的相似度：")

    scored_chunks = []
    for chunk, chunk_vector in zip(chunks, vectors[1:]):
        # 已归一化的向量点积等于余弦相似度。
        score = float(question_vector @ chunk_vector)
        scored_chunks.append((score, chunk))

    scored_chunks.sort(key=lambda item: item[0], reverse=True)
    for score, chunk in scored_chunks:
        print(f"{score:.3f} {chunk['chunk_id']} {chunk['section']}: {chunk['content']}")


if __name__ == "__main__":
    main()

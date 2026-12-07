"""用 FAISS 搜索 BJ02 中与问题最相关的片段。"""

from pathlib import Path

import faiss
from sentence_transformers import SentenceTransformer

from miniagent.knowledge.loader import read_sections


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
QUESTION = "颐和园几点后不能再进园？"


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    document_path = project_root / "data" / "travel_docs" / "BJ02.md"

    # 先准备好片段原文。FAISS 只存向量，不存这些文字和来源信息。
    sections = read_sections(document_path)
    chunks = [
        {
            "chunk_id": f"BJ02-{index:04d}",
            "section": section,
            "content": content,
        }
        for index, (section, content) in enumerate(sections, start=1)
    ]

    # 片段和问题必须由同一个模型编码；归一化后，内积就是余弦相似度。
    model = SentenceTransformer(MODEL_NAME)
    chunk_vectors = model.encode(
        [chunk["content"] for chunk in chunks],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    question_vector = model.encode(
        [QUESTION],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    # IndexFlatIP 表示用内积比较，并精确检查当前放入的所有向量。
    index = faiss.IndexFlatIP(chunk_vectors.shape[1])
    index.add(chunk_vectors)

    # 搜索最接近的 2 个向量；位置是 FAISS 返回的数组下标，从 0 开始。
    scores, positions = index.search(question_vector, k=2)

    print(f"问题：{QUESTION}")
    print("FAISS 返回的分数和位置：")
    for score, position in zip(scores[0], positions[0]):
        chunk = chunks[position]
        print(
            f"分数 {score:.3f} | 位置 {position} | {chunk['chunk_id']} "
            f"| {chunk['section']} | {chunk['content']}"
        )


if __name__ == "__main__":
    main()

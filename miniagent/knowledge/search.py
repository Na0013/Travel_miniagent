"""旅行资料检索：把本地 Markdown 资料做成可引用的片段库。

离线：manifest.json + BJ*.md -> 分块 -> Embedding -> FAISS 索引（首次使用时建立并缓存）
在线：问题 -> Embedding -> Top-k 片段 -> 原文 + 片段编号 + 来源链接

设计说明：
- 重依赖（sentence_transformers、faiss）在函数内延迟导入，避免拖慢 CLI 启动。
- 索引按 (资料目录, 模型名) 缓存，进程内只建一次；资料变更需重启进程。
- 相似度阈值只用于挡掉明显无关片段，不是“答案正确”的证明。
"""

import json
from pathlib import Path

from miniagent.knowledge.loader import read_sections
from miniagent.tools.base import tool

DEFAULT_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_TOP_K = 3

# 小样本观测（2 份资料、6 个片段、3 个问题）：
#   命中片段 0.685~0.730；换说法但片段错 0.536~0.553；资料没有答案 0.436~0.437。
# 0.45 能挡掉“资料未覆盖”的明显无关片段，但挡不住“相似度高却答错”的排序问题。
# 这不是通用阈值，Week 6 需要用更大问题集重新校准。
MIN_RELEVANCE = 0.45


def project_root() -> Path:
    """返回项目根目录（MiniAgent/）。"""
    return Path(__file__).resolve().parents[2]


def docs_dir() -> Path:
    """返回旅行资料目录。"""
    return project_root() / "data" / "travel_docs"


def load_chunks(directory: Path | None = None) -> list[dict]:
    """按 manifest.json 读取全部资料，切分成带来源信息的片段。"""
    directory = directory or docs_dir()
    manifest_path = directory / "manifest.json"
    # utf-8-sig：兼容 Windows 编辑器保存时带的 BOM。
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))

    root = project_root()
    chunks: list[dict] = []
    for source_id in sorted(manifest):
        path = directory / f"{source_id}.md"
        if not path.exists():
            continue
        info = manifest[source_id]
        try:
            source_path = path.relative_to(root).as_posix()
        except ValueError:
            # 测试或临时目录不在项目内时，退回绝对路径。
            source_path = path.as_posix()
        for index, (section, content) in enumerate(read_sections(path), start=1):
            chunks.append(
                {
                    "chunk_id": f"{source_id}-{index:04d}",
                    "source_id": source_id,
                    "title": info.get("title", source_id),
                    "source_path": source_path,
                    "source_url": info.get("source_url", ""),
                    "recorded_at": info.get("recorded_at", ""),
                    "note": info.get("note", ""),
                    "section": section,
                    "content": content,
                }
            )
    return chunks


_INDEX_CACHE: dict[tuple[str, str], tuple[list[dict], object, object]] = {}
_MODEL_CACHE: dict[str, object] = {}


def _get_model(model_name: str):
    """按模型名缓存 Embedding 模型（模型很大，不能每个资料目录加载一次）。"""
    model = _MODEL_CACHE.get(model_name)
    if model is not None:
        return model

    from sentence_transformers import SentenceTransformer

    # 优先用本地缓存：默认行为会联网检查 HuggingFace Hub，网络抖动时可能
    # 抛空消息异常，导致一次检索偶发失败。首次使用（缓存不存在）才联网下载。
    try:
        model = SentenceTransformer(model_name, local_files_only=True)
    except Exception:
        model = SentenceTransformer(model_name)
    _MODEL_CACHE[model_name] = model
    return model


def _get_index(directory: Path, model_name: str):
    """返回 (chunks, index, model)，同一进程内复用。"""
    key = (str(directory), model_name)
    cached = _INDEX_CACHE.get(key)
    if cached is not None:
        return cached

    chunks = load_chunks(directory)
    if not chunks:
        _INDEX_CACHE[key] = (chunks, None, None)
        return _INDEX_CACHE[key]

    # 延迟导入重依赖：只有真正检索时才加载 FAISS。
    import faiss

    model = _get_model(model_name)
    vectors = model.encode(
        [chunk["content"] for chunk in chunks],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    _INDEX_CACHE[key] = (chunks, index, model)
    return _INDEX_CACHE[key]


def get_index(
    directory: Path | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
):
    """公开的索引入口，供评测脚本复用同一份缓存。"""
    return _get_index(directory or docs_dir(), model_name)


# 领域限定词组：同一组内互斥。问题提到某组的某个词时，片段必须包含问题提到的词，
# 否则视为冲突丢弃（只含同组其他词、或一个都没有，都算不合格）。
# 这是针对“旺季/淡季、园区/单独收费景点”这类事实边界的确定性检查，
# 不是通用语义理解；换领域需要重新配置，且要防止对小语料过拟合。
QUALIFIER_GROUPS: tuple[tuple[str, ...], ...] = (
    ("旺季", "淡季"),
    ("园区", "单独收费景点"),
)


def qualifier_conflict(question: str, content: str) -> bool:
    """片段是否缺少问题要求的限定词。"""
    for group in QUALIFIER_GROUPS:
        asked = [term for term in group if term in question]
        if not asked:
            continue
        if not any(term in content for term in asked):
            return True
    return False


def select_hits(
    scores,
    positions,
    chunks: list[dict],
    *,
    question: str | None = None,
    min_score: float = MIN_RELEVANCE,
) -> list[dict]:
    """把 FAISS 的分数/位置转换成片段，并过滤低分与限定词冲突的候选。"""
    hits: list[dict] = []
    for score, position in zip(scores, positions):
        position = int(position)
        if position < 0 or position >= len(chunks):
            continue
        score = float(score)
        if score < min_score:
            continue
        chunk = chunks[position]
        if question and qualifier_conflict(question, chunk["content"]):
            continue
        hits.append({**chunk, "score": score})
    return hits


def format_hits(query: str, hits: list[dict]) -> str:
    """把命中片段格式化成带回来源的文本；没有命中时明确说明未覆盖。"""
    if not hits:
        return (
            f"未在已收录的旅行资料中找到与“{query}”相关的片段。"
            "请说明资料未覆盖该问题，不要引用任何来源链接。"
        )

    blocks = [f"检索到 {len(hits)} 个片段（按相似度排序）："]
    for hit in hits:
        block = (
            f"【{hit['chunk_id']}｜{hit['title']}｜{hit['section']}"
            f"｜相似度 {hit['score']:.3f}】\n"
            f"来源：{hit['source_url']}\n"
            f"记录日期：{hit['recorded_at']}"
        )
        if hit.get("note"):
            block += f"\n说明：{hit['note']}"
        block += f"\n{hit['content']}"
        blocks.append(block)
    return "\n\n".join(blocks)


def search(
    query: str,
    *,
    top_k: int = DEFAULT_TOP_K,
    directory: Path | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
) -> str:
    """检索资料，返回带来源的文本。"""
    directory = directory or docs_dir()
    chunks, index, model = _get_index(directory, model_name)
    if index is None:
        return "旅行资料库为空：请先在 data/travel_docs 放入资料和 manifest.json。"

    query_vector = model.encode(
        [query],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    scores, positions = index.search(query_vector, k=min(top_k, len(chunks)))
    return format_hits(
        query,
        select_hits(scores[0], positions[0], chunks, question=query),
    )


@tool
def search_travel_knowledge(query: str) -> str:
    """检索已收录的官方旅行资料，返回原文片段、片段编号和来源链接。

    适用问题：景点开放时间、预约规则、票价、参观须知等资料类事实。
    只有在片段明确支持答案时才引用来源；没有命中时要说明资料未覆盖。

    Args:
        query: 用户提出的旅行资料问题，例如“颐和园旺季几点停止入园”
    """
    return search(query)


# 首次检索需要加载 Embedding 模型，可能超过默认的 30 秒；单独放宽。
search_travel_knowledge.timeout = 120.0


if __name__ == "__main__":
    # 手动检查：python -X utf8 -m miniagent.knowledge.search
    import asyncio

    result = asyncio.run(
        search_travel_knowledge.execute(query="颐和园旺季园区大门几点停止入园？")
    )
    print(result.content)

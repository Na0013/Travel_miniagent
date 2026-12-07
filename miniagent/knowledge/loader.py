from pathlib import Path
import json

def read_sections(path: Path) -> list[tuple[str, str]]:
    # 读取 UTF-8 文件
    text = path.read_text(encoding="utf-8")
    # 记录当前段落属于哪个小节
    section = ""
    # 暂存正在读取的段落
    content_lines: list[str] = []
    # 保存已经读完的段落
    results: list[tuple[str, str]] = []

    def save_paragraph() -> None:
        content = " ".join(line.strip() for line in content_lines).strip()
        if content:
            results.append((section, content))
        content_lines.clear()

    for line in text.splitlines():
        # 只把二级标题当作小节标题，忽略文件的一级总标题
        if line.startswith("## "):
            save_paragraph()
            section = line[3:].strip()
        elif not line.strip():
            save_paragraph()
        elif line.startswith("#"):
            continue
        else:
            content_lines.append(line)

    save_paragraph()
    return results

def extract_keywords(question):
    cleaned = "".join(char for char in question if char.isalnum())
    keywords = []

    for index in range(len(cleaned)-1):
        keyword = cleaned[index:index+2]
        if keyword.isalpha():
            keywords.append(keyword)
    return keywords


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    docs_dir = project_root / "data" / "travel_docs"

    doc = docs_dir / "BJ02.md"
    manifest_path = docs_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    source_id = doc.stem
    source = manifest[source_id]
    source_path = doc.relative_to(project_root).as_posix()

    chunks = []
    for index, (section, content) in enumerate(read_sections(doc), start=1):
        chunk = {
            "chunk_id": f"{source_id}-{index:04d}",
            "source_id": source_id,
            "title": source["title"],
            "source_path": source_path,
            "section": section,
            "content": content,
        }
        chunks.append(chunk)
    print(f"共加载 {len(chunks)} 个片段")
    question = "颐和园旺季园区大门几点停止入园？"
    keywords = extract_keywords(question)
    results = []
    for chunk in chunks:
        score = sum(keyword in chunk["content"] for keyword in keywords)
        if score > 0:
            results.append((score,chunk))
    results.sort(key=lambda item: item[0], reverse=True)
    top_k = 2
    for score, chunk in results[:top_k]:
        print(
            score,
            chunk["chunk_id"],
            chunk["source_path"],
            chunk["section"],
            chunk["content"],
        )

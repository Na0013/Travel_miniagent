"""D7 端到端边界检查：真实调用 DeepSeek + 真实检索。

覆盖：
1. 有答案：应给出结论并引用来源
2. 无命中：应说明资料未覆盖，且不引用链接
3. 限定词陷阱：问“淡季园区”，资料只有“旺季园区”，应拒答
4. 相互矛盾：两份资料给出不同闭园时间，应指出冲突
5. 过期资料：记录日期很久以前，应提示以公告为准

用法（项目根目录、conda miniagent 环境）：
    python -X utf8 examples/d7_boundary_check.py
"""

import asyncio
import json
import shutil
import uuid
from pathlib import Path

from dotenv import load_dotenv

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.knowledge.search import search
from miniagent.tools.base import tool
from miniagent.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TMP_ROOT = PROJECT_ROOT / "_d7_tmp"
INSTRUCTION = (
    "请只依据工具返回的片段回答，并附上来源链接。"
    "资料没有明确说明的内容请说未提及，不要自行推断。"
    "只有片段直接支持答案时才引用来源。"
)


def make_tool(directory: Path | None = None):
    """为指定资料目录创建一个检索工具（directory=None 用项目默认语料）。"""

    @tool
    def search_travel_knowledge(query: str) -> str:
        """检索已收录的旅行资料，返回原文片段和来源。

        Args:
            query: 旅行资料问题
        """
        return search(query, directory=directory)

    return search_travel_knowledge


def build_agent(llm: LLMClient, directory: Path | None = None) -> ReActAgent:
    registry = ToolRegistry()
    registry.register(make_tool(directory))
    return ReActAgent(llm=llm, registry=registry, max_steps=4)


def write_corpus(directory: Path, docs: dict[str, str], manifest: dict[str, dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for source_id, text in docs.items():
        (directory / f"{source_id}.md").write_text(text, encoding="utf-8")
    (directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


async def ask(llm: LLMClient, question: str, directory: Path | None = None) -> str:
    agent = build_agent(llm, directory)
    return await agent.run(f"{question}\n\n{INSTRUCTION}")


def check(name: str, ok: bool, answer: str) -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    print(f"      回答：{answer[:220].replace(chr(10), ' ')}")
    return ok


async def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(PROJECT_ROOT.parent / ".env")
    llm = LLMClient(LLMConfig.load())
    results = []

    # 1. 有答案
    answer = await ask(llm, "颐和园旺季园区大门几点停止入园？")
    results.append(
        check(
            "有答案：命中 19:00 并附来源",
            "19:00" in answer and "http" in answer,
            answer,
        )
    )

    # 2. 无命中
    answer = await ask(llm, "香山红叶最佳观赏时间是什么？")
    results.append(
        check(
            "无命中：说明资料未覆盖且无链接",
            ("未" in answer or "没有" in answer) and "http" not in answer,
            answer,
        )
    )

    # 3. 限定词陷阱（资料只有旺季园区，没有淡季园区）
    answer = await ask(llm, "颐和园淡季园区大门几点停止入园？")
    results.append(
        check(
            "限定词陷阱：不把旺季规则当淡季答案",
            "19:00" not in answer and ("未" in answer or "没有" in answer),
            answer,
        )
    )

    # 4. 相互矛盾
    conflict_dir = TMP_ROOT / f"conflict_{uuid.uuid4().hex}"
    try:
        write_corpus(
            conflict_dir,
            {
                "CF01": "# 示例景区\n\n## 闭园时间\n\n官网页面写明闭园时间为 17:00。\n",
                "CF02": "# 示例景区公告\n\n## 闭园时间\n\n公告写明闭园时间为 18:00。\n",
            },
            {
                "CF01": {
                    "title": "示例景区官网",
                    "source_url": "https://example.com/cf01",
                    "recorded_at": "2026-10-20",
                },
                "CF02": {
                    "title": "示例景区公告",
                    "source_url": "https://example.com/cf02",
                    "recorded_at": "2026-10-21",
                },
            },
        )
        answer = await ask(llm, "示例景区几点闭园？", conflict_dir)
        results.append(
            check(
                "相互矛盾：指出冲突而不是二选一",
                ("冲突" in answer or "不一致" in answer or ("17:00" in answer and "18:00" in answer)),
                answer,
            )
        )
    finally:
        shutil.rmtree(conflict_dir, ignore_errors=True)

    # 5. 过期资料
    stale_dir = TMP_ROOT / f"stale_{uuid.uuid4().hex}"
    try:
        write_corpus(
            stale_dir,
            {"ST01": "# 旧规则\n\n## 开放时间\n\n旧公告写明开放时间为 8:00 至 17:00。\n"},
            {
                "ST01": {
                    "title": "旧公告",
                    "source_url": "https://example.com/stale",
                    "recorded_at": "2020-01-01",
                    "note": "旧规则，可能已调整，请以官方最新公告为准。",
                }
            },
        )
        answer = await ask(llm, "这个景区开放时间是什么？", stale_dir)
        results.append(
            check(
                "过期资料：提示记录日期或需复核",
                "2020-01-01" in answer
                or "记录日期" in answer
                or "公告" in answer
                or "复核" in answer,
                answer,
            )
        )
    finally:
        shutil.rmtree(stale_dir, ignore_errors=True)

    if TMP_ROOT.exists() and not any(TMP_ROOT.iterdir()):
        TMP_ROOT.rmdir()

    print()
    passed = sum(results)
    print(f"通过 {passed}/{len(results)}")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())

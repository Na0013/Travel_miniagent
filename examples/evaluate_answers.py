"""Week 6 D3 答案层评测：真实调用 DeepSeek + 检索工具。

对每条问题检查四项：
1. 工具选择：Agent 是否调用了预期工具
2. 来源引用：该引用时回答里有 http；该拒答时没有
3. 事实正确：必需事实出现、禁止事实不出现
4. 任务完成：回答非空

注意：这是小样本（8 条），结果不能外推。

用法：
    python -X utf8 examples/evaluate_answers.py
"""

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from miniagent.agents.react_agent import ReActAgent
from miniagent.core.config import LLMConfig
from miniagent.core.llm import LLMClient
from miniagent.knowledge.search import search_travel_knowledge
from miniagent.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = PROJECT_ROOT / "data" / "eval" / "answer_questions.json"
INSTRUCTION = (
    "请只依据工具返回的片段回答。"
    "资料没有明确说明的内容请说未提及，不要自行推断。"
    "只有片段直接支持答案时才附来源链接；片段与问题无关时不要引用。"
)


async def ask(llm: LLMClient, question: str) -> tuple[str, list[str]]:
    registry = ToolRegistry()
    registry.register(search_travel_knowledge)
    agent = ReActAgent(llm=llm, registry=registry, max_steps=4)
    answer = await agent.run(f"{question}\n\n{INSTRUCTION}")
    tools = [call.name for call in agent.last_trace.tool_calls]
    return answer, tools


def evaluate(case: dict, answer: str, tools: list[str]) -> dict:
    tool_ok = case["tool"] in tools
    has_source = "http" in answer
    source_ok = has_source == case["expect_source"]
    facts_ok = all(
        any(alternative in answer for alternative in group)
        for group in case["facts"]
    )
    exclude_ok = all(term not in answer for term in case["exclude"])
    completed = bool(answer.strip())
    return {
        "tool_ok": tool_ok,
        "source_ok": source_ok,
        "facts_ok": facts_ok and exclude_ok,
        "completed": completed,
        "tools": tools,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="答案层评测（真实调用）")
    parser.add_argument("--strict", action="store_true", help="有失败项时以非零码退出")
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(PROJECT_ROOT.parent / ".env")
    llm = LLMClient(LLMConfig.load())
    payload = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    results = []
    for case in payload["cases"]:
        answer, tools = await ask(llm, case["question"])
        checks = evaluate(case, answer, tools)
        results.append(checks)
        mark = "PASS" if all(
            (checks["tool_ok"], checks["source_ok"], checks["facts_ok"], checks["completed"])
        ) else "FAIL"
        print(f"[{mark}] {case['id']} {case['question']}")
        print(f"      工具={checks['tools']} 来源={checks['source_ok']} "
              f"事实={checks['facts_ok']} 完成={checks['completed']}")
        print(f"      回答：{answer[:200].replace(chr(10), ' ')}")

    total = len(results)
    print()
    for key, label in (
        ("tool_ok", "工具选择"),
        ("source_ok", "来源引用"),
        ("facts_ok", "事实正确"),
        ("completed", "任务完成"),
    ):
        value = sum(1 for item in results if item[key]) / total
        print(f"{label}：{value:.3f}（{sum(1 for item in results if item[key])}/{total}）")

    all_passed = all(
        all((item["tool_ok"], item["source_ok"], item["facts_ok"], item["completed"]))
        for item in results
    )
    if not all_passed:
        print("\n存在未通过项：这些是真实失败案例，应记录到评测报告，而不是隐藏。")
        if args.strict:
            raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())

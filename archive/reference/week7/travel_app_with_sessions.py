import json
from collections.abc import Callable
from typing import Any
from miniagent.knowledge.search import search_travel_knowledge
from miniagent.memory import FileMemory, SessionStore
from miniagent.agents.orchestrator import Orchestrator,AgentTool
from miniagent.core.llm import LLMClient
from miniagent.core.message import Message
from miniagent.models.schemas import CompleteTravelPlan, validate_or_retry_async
from miniagent.tools.mcp import MCPTool
from miniagent.tools.registry import ToolRegistry
from miniagent.agents.react_agent import ReActAgent

def build_task(user_input: str, memory: FileMemory) -> str:
    """把本轮需求和已保存的旅行偏好交给主控。"""
    preferences = json.dumps(memory.data, ensure_ascii=False)
    return (
        "你是旅行规划主控。"
        "资料类事实（开放时间、预约规则、票价、参观须知）先调用 lookup_travel_docs；"
        "实时地点、天气或路线调用 map_research；"
        "需要编排行程时调用 plan_itinerary。"
        "回答资料类问题必须附来源链接；lookup_travel_docs 没有命中时，"
        "要说明资料未覆盖，不要引用任何来源。"
        "将已查到的事实写入交给 plan_itinerary 的 task，"
        "只有工具实际返回的信息才能标为已查询；未返回的开放时间、票价等必须标为未确认。"
        "若距离或时间等数据互相矛盾，说明冲突，不要自行调和。"
        "未提供出行日期时，不要把当前天气当成出行日天气；"
        "遇到闭馆日或营业时间冲突，不要照常安排游览，应说明条件或询问日期。\n"
        f"已保存的旅行偏好：{preferences}\n"
        f"用户当前需求：{user_input}"
    )

def clear_conversation_history(orchestrator: Orchestrator) -> None:
    """清空主控及专业 Agent 的会话历史，不删除文件记忆。"""
    orchestrator.supervisor.clear_history()
    for specialist in orchestrator.registry.tools():
        specialist.agent.clear_history()

async def export_plan(llm: LLMClient, task: str, answer: str) -> CompleteTravelPlan:
    """把已生成的行程转换并校验为结构化旅行计划。"""
    schema = json.dumps(CompleteTravelPlan.model_json_schema(), ensure_ascii=False)
    prompt = (
        "根据下面的旅行需求和现有回答，输出符合 JSON Schema 的旅行计划。"
        "只输出 JSON 对象，不要 Markdown。不得补造未确认的事实或价格；"
        "未知票价不要填写 ticket_price。"
        "天气未确认时使用空列表。行程至少包含一天。\n"
        f"JSON Schema：{schema}\n"
        f"旅行需求：{task}\n"
        f"已有回答：{answer}"
    )
    response = await llm.complete([Message.user(prompt)], temperature=0.0)
    return await validate_or_retry_async(
        CompleteTravelPlan,
        response.content,
        llm=llm,
        original_task=prompt,
        max_retries=2,
    )


async def chat(
    orchestrator: Orchestrator,
    memory: FileMemory,
    *,
    read_input: Callable[[str], str] | None = None,
    write_output: Callable[[str], None] | None = None,
    session_store: SessionStore | None = None,
    session_id: str = "",
) -> None:
    """处理旅行命令；输入输出由调用入口决定。

    传入 ``session_store`` 时启用会话持久化：启动时恢复指定（或最近）会话，
    每轮回答后把主控历史写回 SQLite；``/new``、``/switch`` 管理会话。
    """
    read = read_input or input
    write = write_output or print
    write("输入旅行需求；/remember 键=值 保存偏好，/memory 查看，/forget 键 删除。")
    write("/json 导出上一份行程；/clear 清空本次对话；/exit 退出。")

    current = session_id.strip()
    if session_store is not None:
        if current and not session_store.exists(current):
            write(f"会话 {current} 不存在，将新建会话。")
            current = ""
        if not current:
            current = session_store.get_or_create()
        history = session_store.messages(current)
        if hasattr(orchestrator.supervisor, "history"):
            orchestrator.supervisor.history = history
        write(
            f"当前会话：{current}（/sessions 查看全部，/new 新建，/switch ID 切换）"
        )
    else:
        write("未启用会话存储：对话只在本次进程内有效。")

    last_task = ""
    last_answer = ""

    def persist() -> None:
        if session_store is None:
            return
        history = getattr(orchestrator.supervisor, "history", None)
        if isinstance(history, list):
            session_store.replace_messages(current, history)

    while True:
        try:
            user_input = read("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            write("\n再见")
            return

        if not user_input:
            continue
        if user_input == "/exit":
            write("再见")
            return
        if user_input == "/session":
            if session_store is None:
                write("未启用会话存储。")
            else:
                write(f"当前会话：{current}")
            continue
        if user_input == "/sessions":
            if session_store is None:
                write("未启用会话存储。")
                continue
            rows = session_store.list_sessions()
            if not rows:
                write("还没有会话。")
            for row in rows:
                mark = "*" if row["id"] == current else " "
                write(
                    f"{mark} {row['id']}  {row['title']}  "
                    f"消息 {row['message_count']}  {row['updated_at']}"
                )
            continue
        if user_input == "/new" or user_input.startswith("/new "):
            if session_store is None:
                write("未启用会话存储。")
                continue
            title = user_input[len("/new"):].strip()
            current = session_store.create(title)
            clear_conversation_history(orchestrator)
            last_task = ""
            last_answer = ""
            write(f"已新建会话：{current}")
            continue
        if user_input == "/switch" or user_input.startswith("/switch "):
            if session_store is None:
                write("未启用会话存储。")
                continue
            target = user_input[len("/switch"):].strip()
            if not target:
                write("格式：/switch 会话ID（用 /sessions 查看）")
                continue
            if not session_store.exists(target):
                write(f"找不到会话：{target}")
                continue
            current = target
            clear_conversation_history(orchestrator)
            orchestrator.supervisor.history = session_store.messages(current)
            last_task = ""
            last_answer = ""
            write(f"已切换到会话：{current}")
            continue
        if user_input == "/memory":
            write(json.dumps(memory.data, ensure_ascii=False, indent=2))
            continue
        if user_input == "/json":
            if not last_answer:
                write("还没有可导出的行程，请先完成一次旅行规划。")
                continue
            try:
                plan = await export_plan(orchestrator.supervisor.llm, last_task, last_answer)
            except Exception as exc:
                write(f"结构化导出失败：{exc}")
                continue
            write(plan.model_dump_json(indent=2, exclude_unset=True))
            continue
        if user_input == "/clear":
            clear_conversation_history(orchestrator)
            if session_store is not None:
                session_store.clear(current)
            last_task = ""
            last_answer = ""
            write("本次对话历史已清空；文件记忆与会话记录仍保留。")
            continue
        if user_input.startswith("/remember "):
            key, separator, value = user_input[len("/remember "):].partition("=")
            if not separator or not key.strip() or not value.strip():
                write("格式：/remember 键=值")
                continue
            memory.set(key.strip(), value.strip())
            clear_conversation_history(orchestrator)
            if session_store is not None:
                session_store.clear(current)
            last_task = ""
            last_answer = ""
            write("偏好已保存；旧对话历史已清空。")
            continue
        if user_input.startswith("/forget "):
            key = user_input[len("/forget "):].strip()
            if not key:
                write("格式：/forget 键")
                continue
            if memory.delete(key):
                clear_conversation_history(orchestrator)
                if session_store is not None:
                    session_store.clear(current)
                last_task = ""
                last_answer = ""
                write("偏好已删除；旧对话历史已清空。")
            else:
                write("没有找到该偏好。")
            continue

        try:
            task = build_task(user_input, memory)
            answer = await orchestrator.run(task)
        except Exception as exc:
            write(f"本次规划失败：{exc}")
            continue
        last_task = task
        last_answer = answer
        persist()
        write(f"\n旅行助手> {answer}")

def build_travel_orchestrator(
    llm: LLMClient,
    mcp_tools: list[MCPTool],
    *,
    on_tool_event: Callable[[str, dict[str, Any]], None] | None = None,
) -> Orchestrator:
    """创建旅行规划主控。"""
    map_registry = ToolRegistry()
    for tool in mcp_tools:
        map_registry.register(tool)
#地图专业Agent,使用已注册的MCP工具
    map_agent = ReActAgent(
        llm=llm,
        registry=map_registry,
        max_steps=6,
        on_tool_event=on_tool_event,
    )
    planner_registry = ToolRegistry()
#计划专业Agent,使用已注册的MCP工具
    planner_agent = ReActAgent(
        llm=llm,
        registry=planner_registry,
        max_steps=3,
        on_tool_event=on_tool_event,
    )
#资料专业Agent,使用本地旅行资料检索工具
    knowledge_registry = ToolRegistry()
    knowledge_registry.register(search_travel_knowledge)
    knowledge_agent = ReActAgent(
        llm=llm,
        registry=knowledge_registry,
        max_steps=3,
        on_tool_event=on_tool_event,
    )
#封装地图Agent的工具
    map_tool = AgentTool(
        name="map_research",
        description="查询目的地天气、景点、距离和路线，返回查到的事实。",
        agent=map_agent,
    )
#封装资料Agent的工具
    knowledge_tool = AgentTool(
        name="lookup_travel_docs",
        description="查询已收录的官方旅行资料（开放时间、预约、票价、参观规则），返回原文片段和来源链接。",
        agent=knowledge_agent,
    )
#封装计划Agent的工具
    planner_tool = AgentTool(
        name="plan_itinerary",
        description="根据任务中提供的旅行需求和已查询的事实，编排每日行程。",
        agent=planner_agent,
    )
#返回主控Agent
    return Orchestrator(
        llm=llm,
        specialists=[map_tool, knowledge_tool, planner_tool],
        max_steps=8,
        on_tool_event=on_tool_event,
    )

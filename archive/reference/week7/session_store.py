"""SQLite 会话存储：按会话 ID 保存/加载主对话历史。

职责划分（Week 7 D1）：
- ``SessionStore``：会话（sessions）与消息（messages）。支持重启后恢复指定会话。
- ``FileMemory``：旅行偏好（全局，跨会话）。保持原样，不混进会话表。

说明：
- 只持久化主控的对话历史；专业 Agent 视为无状态工人，每次请求重新组装。
- 每条消息按 ``seq`` 排序；同一会话的消息整体替换（历史本身有长度上限）。
- 所有时间使用本地时间 ISO 字符串，便于阅读。
"""

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from miniagent.core.message import Message, ToolCall


def _now() -> str:
    # 微秒精度：同一秒内多次更新也能正确排序（会话列表按 updated_at 倒序）。
    return datetime.now().isoformat(timespec="microseconds")


class SessionStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    session_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    tool_calls TEXT NOT NULL DEFAULT '[]',
                    tool_call_id TEXT,
                    PRIMARY KEY (session_id, seq),
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                """
            )

    # ---------- 会话 ----------

    def create(self, title: str = "") -> str:
        """新建会话，返回会话 ID。"""
        session_id = uuid.uuid4().hex[:12]
        now = _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, title or f"会话 {session_id[:6]}", now, now),
            )
        return session_id

    def exists(self, session_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return row is not None

    def latest(self) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id FROM sessions ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return row["id"] if row else None

    def get_or_create(self) -> str:
        """返回最近的会话；没有任何会话时新建一个。"""
        return self.latest() or self.create()

    def list_sessions(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT s.id, s.title, s.created_at, s.updated_at,
                       COUNT(m.seq) AS message_count
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.id
                GROUP BY s.id
                ORDER BY s.updated_at DESC, s.rowid DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def touch(self, session_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id)
            )

    def delete(self, session_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            )
            connection.execute(
                "DELETE FROM messages WHERE session_id = ?", (session_id,)
            )
        return cursor.rowcount > 0

    # ---------- 消息 ----------

    def messages(self, session_id: str) -> list[Message]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY seq",
                (session_id,),
            ).fetchall()
        result = []
        for row in rows:
            tool_calls = [
                ToolCall.from_openai_dict(item)
                for item in json.loads(row["tool_calls"] or "[]")
            ]
            result.append(
                Message(
                    role=row["role"],
                    content=row["content"],
                    tool_calls=tool_calls,
                    tool_call_id=row["tool_call_id"],
                )
            )
        return result

    def replace_messages(self, session_id: str, messages: list[Message]) -> None:
        """整体替换某会话的消息（历史有上限，重写比追踪增量简单可靠）。"""
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM messages WHERE session_id = ?", (session_id,)
            )
            connection.executemany(
                """
                INSERT INTO messages
                    (session_id, seq, role, content, tool_calls, tool_call_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        session_id,
                        index,
                        message.role,
                        message.content,
                        json.dumps(
                            [call.to_openai_dict() for call in message.tool_calls],
                            ensure_ascii=False,
                        ),
                        message.tool_call_id,
                    )
                    for index, message in enumerate(messages)
                ],
            )
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id)
            )

    def clear(self, session_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM messages WHERE session_id = ?", (session_id,)
            )
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id)
            )

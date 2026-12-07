import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
import json
from miniagent.core.message import Message,ToolCall


SCHEMA = """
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
    PRIMARY KEY (session_id, seq)
);
"""


class SessionStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        conn.executescript(SCHEMA) #conn.execute
        conn.commit()
        conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def create(self, title: str = "") -> str:
        session_id = uuid.uuid4().hex[:12]
        now = datetime.now().isoformat(timespec="microseconds")
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (session_id, title or f"会话 {session_id[:6]}", now, now),
            )
            conn.commit()
        finally:
            conn.close()
        return session_id

    def exists(self, session_id: str) -> bool:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def get_or_create(self) -> str:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id FROM sessions ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()

        if row is None:
            return self.create()
        return row["id"]

    def list_sessions(self) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT s.id, s.title, s.created_at, s.updated_at,
                       COUNT(m.seq) AS message_count
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.id
                GROUP BY s.id
                ORDER BY s.updated_at DESC
                """
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows]

    def messages(self, session_id: str) -> list[Message]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY seq",
                (session_id,),
            ).fetchall()
        finally:
            conn.close()
        result = []
        for row in rows:
            tool_calls = [
                ToolCall.from_openai_dict(item)
                for item in json.loads(row["tool_calls"] or "[]")# ← 把 row["tool_calls"] 从 JSON 字符串变回列表
            ]
            result.append(
                Message(
                    role=row["role"],        # ← row 里的 role
                    content=row["content"],     # ← row 里的 content
                    tool_calls=tool_calls,
                    tool_call_id=row["tool_call_id"] # ← row 里的 tool_call_id
                )
            )
        return result


    def replace_messages(self, session_id: str, messages: list[Message]) -> None:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            for index, message in enumerate(messages):
                conn.execute(
                    "INSERT INTO messages "
                    "(session_id, seq, role, content, tool_calls, tool_call_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        session_id,
                        index,
                        message.role,
                        message.content,
                        json.dumps( [call.to_openai_dict() for call in message.tool_calls],
                                    ensure_ascii=False,
                                    ),# ← 把 message.tool_calls 转成 JSON 字符串
                        message.tool_call_id,
                    ),
                )
            conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(timespec="microseconds"), session_id),   # ← 填当前时间
        )
            conn.commit()
        finally:
            conn.close()


    def clear(self, session_id: str) -> None:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (datetime.now().isoformat(timespec="microseconds"), session_id),
            )
            conn.commit()
        finally:
            conn.close()

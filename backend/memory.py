import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional


DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "data", "conversations.db")


class SessionVideoMismatchError(Exception):
    """Raised when a session_id is used with a different video_id."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationStore:
    """Persistent SQLite store for video-scoped conversation sessions and messages."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        db_dir = os.path.dirname(os.path.abspath(self.db_path))
        os.makedirs(db_dir, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    session_id TEXT PRIMARY KEY,
                    video_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_conversations_video_id
                ON conversations (video_id)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    route TEXT,
                    sources_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES conversations (session_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_messages_session_order
                ON messages (session_id, message_id)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS summaries (
                    video_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    key_moments_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def ensure_session(self, session_id: Optional[str], video_id: str) -> str:
        clean_video_id = video_id.strip()
        clean_session_id = (session_id or "").strip() or str(uuid.uuid4())
        now = _utc_now_iso()

        with self._connect() as conn:
            row = conn.execute(
                "SELECT session_id, video_id FROM conversations WHERE session_id = ?",
                (clean_session_id,),
            ).fetchone()

            if row is not None:
                if row["video_id"] != clean_video_id:
                    raise SessionVideoMismatchError(
                        "Session does not belong to the requested video."
                    )
                return clean_session_id

            conn.execute(
                """
                INSERT INTO conversations (session_id, video_id, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (clean_session_id, clean_video_id, now, now),
            )
        return clean_session_id

    def validate_session_ownership(self, session_id: str, video_id: str) -> bool:
        """Returns True if session exists and belongs to video_id, False if new.
        Raises SessionVideoMismatchError if it belongs to another video_id.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT video_id FROM conversations WHERE session_id = ?",
                (session_id.strip(),),
            ).fetchone()

        if row is None:
            return False
        if row["video_id"] != video_id.strip():
            raise SessionVideoMismatchError(
                "Session does not belong to the requested video."
            )
        return True

    def get_recent_history(
        self,
        session_id: str,
        video_id: str,
        max_exchanges: int = 6,
        max_chars: int = 4000,
    ) -> List[Dict[str, Any]]:
        exists = self.validate_session_ownership(session_id, video_id)
        if not exists:
            return []

        limit = max(1, max_exchanges) * 2
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content, route, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY message_id DESC
                LIMIT ?
                """,
                (session_id.strip(), limit),
            ).fetchall()

        # Reverse to chronological order and enforce character budget
        chronological = [dict(r) for r in reversed(rows)]
        selected: List[Dict[str, Any]] = []
        total_chars = 0
        for msg in reversed(chronological):
            msg_len = len(msg["content"])
            if selected and (total_chars + msg_len > max_chars):
                break
            selected.append(msg)
            total_chars += msg_len

        return list(reversed(selected))

    def get_full_history(self, session_id: str, video_id: str) -> Dict[str, Any]:
        clean_session = session_id.strip()
        clean_video = video_id.strip()
        exists = self.validate_session_ownership(clean_session, clean_video)
        if not exists:
            return {
                "session_id": clean_session,
                "video_id": clean_video,
                "messages": [],
            }

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT message_id, role, content, route, sources_json, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY message_id ASC
                """,
                (clean_session,),
            ).fetchall()

        messages: List[Dict[str, Any]] = []
        for r in rows:
            sources = []
            if r["sources_json"]:
                try:
                    sources = json.loads(r["sources_json"])
                except Exception:
                    sources = []
            messages.append(
                {
                    "message_id": r["message_id"],
                    "role": r["role"],
                    "content": r["content"],
                    "route": r["route"],
                    "sources": sources,
                    "created_at": r["created_at"],
                }
            )

        return {
            "session_id": clean_session,
            "video_id": clean_video,
            "messages": messages,
        }

    def append_turn(
        self,
        session_id: str,
        video_id: str,
        user_content: str,
        assistant_content: str,
        route: str,
        sources: List[Dict[str, Any]],
    ) -> None:
        clean_session = self.ensure_session(session_id, video_id)
        now = _utc_now_iso()
        sources_json = json.dumps(sources or [])

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (session_id, role, content, route, sources_json, created_at)
                VALUES (?, 'user', ?, ?, NULL, ?)
                """,
                (clean_session, user_content, route, now),
            )
            conn.execute(
                """
                INSERT INTO messages (session_id, role, content, route, sources_json, created_at)
                VALUES (?, 'assistant', ?, ?, ?, ?)
                """,
                (clean_session, assistant_content, route, sources_json, now),
            )
            conn.execute(
                """
                UPDATE conversations
                SET updated_at = ?
                WHERE session_id = ?
                """,
                (now, clean_session),
            )

    def get_summary(self, video_id: str) -> Optional[Dict[str, Any]]:
        clean_video = video_id.strip()
        if not clean_video:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT video_id, summary, key_moments_json
                FROM summaries
                WHERE video_id = ?
                """,
                (clean_video,),
            ).fetchone()

        if row is None:
            return None
        try:
            key_moments = json.loads(row["key_moments_json"]) if row["key_moments_json"] else []
        except Exception:
            key_moments = []
        return {
            "video_id": row["video_id"],
            "summary": row["summary"],
            "key_moments": key_moments,
        }

    def save_summary(
        self,
        video_id: str,
        summary: str,
        key_moments: List[Dict[str, Any]],
    ) -> None:
        clean_video = video_id.strip()
        now = _utc_now_iso()
        moments_json = json.dumps(key_moments or [])
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO summaries (video_id, summary, key_moments_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (clean_video, summary, moments_json, now),
            )

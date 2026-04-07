"""Named query functions for every DB operation the pipeline needs."""

import json
import sqlite3
from datetime import datetime
from typing import Any


class Queries:
    """All database queries in one place. Accepts a sqlite3.Connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # ── Contacts ──────────────────────────────────────────────────────────────

    def upsert_contact(
        self,
        contact_id: str,
        name: str | None = None,
        mode: str = "approve",
        priority: str = "normal",
        notes: str | None = None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO contacts (id, name, mode, priority, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                name     = COALESCE(excluded.name, name),
                mode     = excluded.mode,
                priority = excluded.priority,
                notes    = COALESCE(excluded.notes, notes),
                updated_at = CURRENT_TIMESTAMP
            """,
            (contact_id, name, mode, priority, notes),
        )
        self._conn.commit()

    def get_contact(self, contact_id: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM contacts WHERE id = ?", (contact_id,)
        ).fetchone()

    def get_contact_by_name(self, name: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM contacts WHERE LOWER(name) = LOWER(?)", (name,)
        ).fetchone()

    # ── Messages ──────────────────────────────────────────────────────────────

    def message_exists(self, wa_message_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM messages WHERE wa_message_id = ?", (wa_message_id,)
        ).fetchone()
        return row is not None

    def store_message(
        self,
        contact_id: str,
        direction: str,
        body: str | None,
        wa_message_id: str | None = None,
        classification: str | None = None,
        priority: str | None = None,
    ) -> int:
        cur = self._conn.execute(
            """
            INSERT INTO messages (contact_id, direction, body, wa_message_id,
                                  classification, priority)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (contact_id, direction, body, wa_message_id, classification, priority),
        )
        self._conn.commit()
        return cur.lastrowid  # type: ignore[return-value]

    def update_message_classification(
        self, message_id: int, classification: str, priority: str
    ) -> None:
        self._conn.execute(
            "UPDATE messages SET classification = ?, priority = ? WHERE id = ?",
            (classification, priority, message_id),
        )
        self._conn.commit()

    def get_conversation_history(
        self, contact_id: str, limit: int = 20
    ) -> list[sqlite3.Row]:
        """Return the last *limit* messages for a contact, oldest first."""
        rows = self._conn.execute(
            """
            SELECT direction, body, created_at
            FROM messages
            WHERE contact_id = ? AND body IS NOT NULL
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (contact_id, limit),
        ).fetchall()
        return list(reversed(rows))

    def get_style_examples(self, contact_id: str, limit: int = 5) -> list[str]:
        """Return recent outbound messages to *contact_id* as style examples."""
        rows = self._conn.execute(
            """
            SELECT body FROM messages
            WHERE contact_id = ? AND direction = 'outbound' AND body IS NOT NULL
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (contact_id, limit),
        ).fetchall()
        return [r["body"] for r in rows]

    # ── Pipeline runs ─────────────────────────────────────────────────────────

    def create_pipeline_run(self, message_id: int) -> int:
        cur = self._conn.execute(
            """
            INSERT INTO pipeline_runs (message_id, status, started_at)
            VALUES (?, 'running', CURRENT_TIMESTAMP)
            """,
            (message_id,),
        )
        self._conn.commit()
        return cur.lastrowid  # type: ignore[return-value]

    def update_pipeline_run(self, run_id: int, **kwargs: Any) -> None:
        if not kwargs:
            return
        if "validation_errors" in kwargs and isinstance(
            kwargs["validation_errors"], list
        ):
            kwargs["validation_errors"] = json.dumps(kwargs["validation_errors"])
        set_clause = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [run_id]
        self._conn.execute(
            f"UPDATE pipeline_runs SET {set_clause} WHERE id = ?",  # noqa: S608
            values,
        )
        self._conn.commit()

    def finish_pipeline_run(
        self,
        run_id: int,
        status: str,
        final_action: str | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs.update(
            {
                "status": status,
                "final_action": final_action,
                "completed_at": datetime.utcnow().isoformat(),
            }
        )
        self.update_pipeline_run(run_id, **kwargs)

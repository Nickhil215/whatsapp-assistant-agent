"""SQLite connection and schema management."""

import sqlite3
from pathlib import Path


class Database:
    """Thin wrapper around a SQLite connection.

    Call `Database.connect(path)` at startup. The instance is passed around
    as a dependency — it is NOT a singleton.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @classmethod
    def connect(cls, path: str) -> "Database":
        """Open (or create) the database at *path* and apply all migrations."""
        db_path = Path(path)
        db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

        db = cls(conn)
        db._apply_migrations()
        return db

    def _apply_migrations(self) -> None:
        migrations_dir = Path(__file__).parent / "migrations"
        for sql_file in sorted(migrations_dir.glob("*.sql")):
            sql = sql_file.read_text()
            self._conn.executescript(sql)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

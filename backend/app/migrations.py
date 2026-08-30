"""Lightweight, idempotent schema migrations.

Base.metadata.create_all creates any missing TABLES, but never adds columns
to existing tables. Every additive change to an existing table must be
registered here as an ALTER TABLE, keyed by a version id, and is recorded in
schema_migrations so it runs exactly once. Works on SQLite and PostgreSQL.
"""
from sqlalchemy import text, inspect
from .database import engine

# version -> list of SQL statements (additive / backward compatible only)
MIGRATIONS: dict[str, list[str]] = {
    "2025_01_v2_slots": [
        "ALTER TABLE snick_instances ADD COLUMN slot_number INTEGER DEFAULT 0",
        "ALTER TABLE snick_instances ADD COLUMN timezone VARCHAR DEFAULT 'UTC'",
    ],
    "2025_01_v2_users": [
        "ALTER TABLE users ADD COLUMN leaderboard_anonymous BOOLEAN DEFAULT 0",
        "ALTER TABLE users ADD COLUMN suspended BOOLEAN DEFAULT 0",
    ],
    "2025_01_v2_chat_e2ee": [
        "ALTER TABLE chat_messages ADD COLUMN is_encrypted BOOLEAN DEFAULT 0",
        "ALTER TABLE chat_messages ADD COLUMN sender_public_key TEXT DEFAULT ''",
        "ALTER TABLE chat_messages ADD COLUMN media_id VARCHAR",
    ],
    "2025_01_v2_diamonds": [
        "ALTER TABLE diamonds ADD COLUMN title VARCHAR DEFAULT ''",
        "ALTER TABLE diamonds ADD COLUMN description TEXT DEFAULT ''",
        "ALTER TABLE diamonds ADD COLUMN rarity VARCHAR DEFAULT 'COMMON'",
        "ALTER TABLE diamonds ADD COLUMN visual_asset VARCHAR DEFAULT '💎'",
        "ALTER TABLE diamonds ADD COLUMN memory_id VARCHAR",
    ],
    "2025_01_v2_community": [
        "ALTER TABLE community_posts ADD COLUMN hidden BOOLEAN DEFAULT 0",
        "ALTER TABLE community_posts ADD COLUMN report_count INTEGER DEFAULT 0",
    ],
    # legacy states → new state machine names
    "2025_01_v2_state_rename": [
        "UPDATE snick_instances SET state='AVAILABLE' WHERE state='ACTIVE'",
        "UPDATE snick_instances SET state='STARTED' WHERE state='IN_PROGRESS'",
    ],
}


def _column_exists(conn, table: str, column: str) -> bool:
    try:
        cols = [c["name"] for c in inspect(conn).get_columns(table)]
        return column in cols
    except Exception:
        return False


def run_migrations():
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version VARCHAR PRIMARY KEY, applied_at TIMESTAMP)"))
        applied = {r[0] for r in
                   conn.execute(text("SELECT version FROM schema_migrations"))}
        for version, stmts in MIGRATIONS.items():
            if version in applied:
                continue
            for stmt in stmts:
                # ALTER TABLE ADD COLUMN: skip when column already exists
                # (fresh databases get all columns from create_all)
                if " ADD COLUMN " in stmt:
                    table = stmt.split()[2]
                    column = stmt.split(" ADD COLUMN ")[1].split()[0]
                    if _column_exists(conn, table, column):
                        continue
                try:
                    conn.execute(text(stmt))
                except Exception:
                    pass                      # additive-only; safe to skip dup
            conn.execute(text(
                "INSERT INTO schema_migrations (version, applied_at) "
                "VALUES (:v, CURRENT_TIMESTAMP)"), {"v": version})

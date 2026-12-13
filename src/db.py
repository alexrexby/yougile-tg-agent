"""
SQLite database layer for user management, RBAC, invites, and audit logging.
Uses Python standard library sqlite3 (zero external dependencies).
"""
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional


def get_connection(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str, admin_tg_id: int) -> None:
    """Initialize database tables and seed owner if empty."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE NOT NULL,
                username TEXT,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('owner', 'manager', 'intern')),
                is_active INTEGER NOT NULL DEFAULT 1,
                yougile_user_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT UNIQUE NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('manager', 'intern')),
                created_by INTEGER NOT NULL,
                used_by INTEGER,
                is_used INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                tool_name TEXT,
                payload TEXT,
                result TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS userbot_settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS userbot_sessions (
                telegram_id INTEGER PRIMARY KEY,
                phone TEXT,
                session_string TEXT NOT NULL,
                first_name TEXT,
                username TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS broadcast_campaigns (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                stage_id TEXT,
                stage_name TEXT,
                message_template TEXT NOT NULL,
                total_count INTEGER DEFAULT 0,
                sent_count INTEGER DEFAULT 0,
                failed_count INTEGER DEFAULT 0,
                skipped_count INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS broadcast_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id TEXT NOT NULL,
                recipient_target TEXT NOT NULL,
                recipient_name TEXT,
                status TEXT NOT NULL,
                error_text TEXT,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        # Seed owner if not exists
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE telegram_id = ?", (admin_tg_id,))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO users (telegram_id, username, full_name, role, is_active)
                VALUES (?, ?, ?, 'owner', 1)
                """,
                (admin_tg_id, "admin", "Владелец"),
            )
        conn.commit()


def get_user(db_path: str, telegram_id: int) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def list_users(db_path: str) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users ORDER BY created_at DESC")
        return [dict(row) for row in cur.fetchall()]


def add_or_update_user(
    db_path: str,
    telegram_id: int,
    full_name: str,
    username: Optional[str] = None,
    role: str = "intern",
    is_active: int = 1,
) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, role, is_active)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name,
                updated_at = CURRENT_TIMESTAMP
            """,
            (telegram_id, username, full_name, role, is_active),
        )
        conn.commit()
    return get_user(db_path, telegram_id) or {}


def update_user_role(db_path: str, telegram_id: int, role: str) -> bool:
    if role not in ("owner", "manager", "intern"):
        raise ValueError(f"Invalid role: {role}")
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET role = ?, updated_at = CURRENT_TIMESTAMP WHERE telegram_id = ?",
            (role, telegram_id),
        )
        conn.commit()
        return cur.rowcount > 0


def set_user_status(db_path: str, telegram_id: int, is_active: bool) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE telegram_id = ?",
            (1 if is_active else 0, telegram_id),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_user(db_path: str, telegram_id: int) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM users WHERE telegram_id = ?", (telegram_id,))
        conn.commit()
        return cur.rowcount > 0


def create_invite(
    db_path: str, role: str, created_by: int, duration_hours: int = 48
) -> str:
    if role not in ("manager", "intern"):
        raise ValueError(f"Cannot create invite for role: {role}")
    token = secrets.token_urlsafe(16)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=duration_hours)
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO invites (token, role, created_by, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (token, role, created_by, expires_at.isoformat()),
        )
        conn.commit()
    return token


def consume_invite(
    db_path: str,
    token: str,
    telegram_id: int,
    full_name: str,
    username: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM invites
            WHERE token = ? AND is_used = 0 AND expires_at > CURRENT_TIMESTAMP
            """,
            (token,),
        )
        invite = cur.fetchone()
        if not invite:
            return None

        role = invite["role"]
        # Mark invite as used
        cur.execute(
            "UPDATE invites SET is_used = 1, used_by = ? WHERE id = ?",
            (telegram_id, invite["id"]),
        )
        # Create or update user
        cur.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, role, is_active)
            VALUES (?, ?, ?, ?, 1)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name,
                role = excluded.role,
                is_active = 1,
                updated_at = CURRENT_TIMESTAMP
            """,
            (telegram_id, username, full_name, role),
        )
        conn.commit()
    return get_user(db_path, telegram_id)


def log_audit(
    db_path: str,
    telegram_id: int,
    action: str,
    tool_name: Optional[str] = None,
    payload: Optional[str] = None,
    result: Optional[str] = None,
) -> None:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO audit_log (telegram_id, action, tool_name, payload, result)
            VALUES (?, ?, ?, ?, ?)
            """,
            (telegram_id, action, tool_name, payload, result),
        )
        conn.commit()


def get_audit_logs(db_path: str, limit: int = 50) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT a.*, u.full_name, u.username, u.role
            FROM audit_log a
            LEFT JOIN users u ON a.telegram_id = u.telegram_id
            ORDER BY a.timestamp DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [dict(row) for row in cur.fetchall()]


# ---------------------------------------------------------------------------
# Userbot Settings & Sessions
# ---------------------------------------------------------------------------
def set_userbot_setting(db_path: str, key: str, value: Optional[str]) -> None:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        if value is None or value == "":
            cur.execute("DELETE FROM userbot_settings WHERE key = ?", (key,))
        else:
            cur.execute(
                """
                INSERT INTO userbot_settings (key, value, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, str(value)),
            )
        conn.commit()


def get_userbot_settings(db_path: str) -> Dict[str, Optional[str]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT key, value FROM userbot_settings")
        return {row["key"]: row["value"] for row in cur.fetchall()}


def save_userbot_session(
    db_path: str,
    telegram_id: int,
    phone: str,
    session_string: str,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO userbot_sessions (telegram_id, phone, session_string, first_name, username, is_active, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(telegram_id) DO UPDATE SET
                phone = excluded.phone,
                session_string = excluded.session_string,
                first_name = excluded.first_name,
                username = excluded.username,
                is_active = 1,
                updated_at = CURRENT_TIMESTAMP
            """,
            (telegram_id, phone, session_string, first_name, username),
        )
        conn.commit()
    return get_userbot_session(db_path, telegram_id) or {}


def get_userbot_session(db_path: str, telegram_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        if telegram_id is not None:
            cur.execute("SELECT * FROM userbot_sessions WHERE telegram_id = ? AND is_active = 1", (telegram_id,))
        else:
            cur.execute("SELECT * FROM userbot_sessions WHERE is_active = 1 ORDER BY updated_at DESC LIMIT 1")
        row = cur.fetchone()
        return dict(row) if row else None


def delete_userbot_session(db_path: str, telegram_id: Optional[int] = None) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        if telegram_id is not None:
            cur.execute("DELETE FROM userbot_sessions WHERE telegram_id = ?", (telegram_id,))
        else:
            cur.execute("DELETE FROM userbot_sessions")
        conn.commit()
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Broadcast Campaigns & Logs
# ---------------------------------------------------------------------------
def create_broadcast_campaign(
    db_path: str,
    campaign_id: str,
    title: str,
    stage_id: Optional[str],
    stage_name: Optional[str],
    message_template: str,
    total_count: int,
    created_by: int,
) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO broadcast_campaigns (
                id, title, stage_id, stage_name, message_template,
                total_count, sent_count, failed_count, skipped_count,
                status, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 'pending', ?, CURRENT_TIMESTAMP)
            """,
            (campaign_id, title, stage_id, stage_name, message_template, total_count, created_by),
        )
        conn.commit()
    return get_broadcast_campaign(db_path, campaign_id) or {}


def update_broadcast_campaign_progress(
    db_path: str,
    campaign_id: str,
    sent_count: int,
    failed_count: int,
    skipped_count: int,
    status: str,
    completed: bool = False,
) -> None:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        if completed:
            cur.execute(
                """
                UPDATE broadcast_campaigns
                SET sent_count = ?, failed_count = ?, skipped_count = ?, status = ?, completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (sent_count, failed_count, skipped_count, status, campaign_id),
            )
        else:
            cur.execute(
                """
                UPDATE broadcast_campaigns
                SET sent_count = ?, failed_count = ?, skipped_count = ?, status = ?
                WHERE id = ?
                """,
                (sent_count, failed_count, skipped_count, status, campaign_id),
            )
        conn.commit()


def log_broadcast_entry(
    db_path: str,
    campaign_id: str,
    recipient_target: str,
    recipient_name: Optional[str],
    status: str,
    error_text: Optional[str] = None,
) -> None:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO broadcast_logs (campaign_id, recipient_target, recipient_name, status, error_text, sent_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (campaign_id, recipient_target, recipient_name, status, error_text),
        )
        conn.commit()


def list_broadcast_campaigns(db_path: str, limit: int = 20) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT c.*, u.full_name as author_name
            FROM broadcast_campaigns c
            LEFT JOIN users u ON c.created_by = u.telegram_id
            ORDER BY c.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [dict(row) for row in cur.fetchall()]


def get_broadcast_campaign(db_path: str, campaign_id: str) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM broadcast_campaigns WHERE id = ?", (campaign_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def get_broadcast_campaign_logs(db_path: str, campaign_id: str, limit: int = 200) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM broadcast_logs
            WHERE campaign_id = ?
            ORDER BY sent_at ASC, id ASC
            LIMIT ?
            """,
            (campaign_id, limit),
        )
        return [dict(row) for row in cur.fetchall()]


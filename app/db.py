from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import settings


_lock = threading.Lock()


@dataclass
class User:
    tg_id: int
    username: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    created_at: int
    free_left: int
    credits: int
    sub_until: int
    referrer_id: Optional[int]


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    Path(settings.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                tg_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                created_at INTEGER NOT NULL,
                free_left INTEGER NOT NULL,
                credits INTEGER NOT NULL,
                sub_until INTEGER NOT NULL,
                referrer_id INTEGER
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER NOT NULL,
                payload TEXT NOT NULL,
                telegram_payment_charge_id TEXT NOT NULL,
                stars INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                prompt TEXT NOT NULL,
                file_path TEXT,
                created_at INTEGER NOT NULL
            );
            """
        )
        conn.commit()
        conn.close()


def _row_to_user(row: sqlite3.Row) -> User:
    return User(
        tg_id=int(row["tg_id"]),
        username=row["username"],
        first_name=row["first_name"],
        last_name=row["last_name"],
        created_at=int(row["created_at"]),
        free_left=int(row["free_left"]),
        credits=int(row["credits"]),
        sub_until=int(row["sub_until"]),
        referrer_id=row["referrer_id"],
    )


def upsert_user(tg_id: int, username: str | None, first_name: str | None, last_name: str | None) -> User:
    now = int(time.time())
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
        row = cur.fetchone()
        if row is None:
            cur.execute(
                """
                INSERT INTO users (tg_id, username, first_name, last_name, created_at, free_left, credits, sub_until, referrer_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    tg_id,
                    username,
                    first_name,
                    last_name,
                    now,
                    settings.FREE_GENERATIONS_PER_USER,
                    0,
                    0,
                ),
            )
            conn.commit()
            cur.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
            row = cur.fetchone()
        else:
            # keep counters, only update profile fields if changed
            cur.execute(
                """
                UPDATE users SET username=?, first_name=?, last_name=? WHERE tg_id=?
                """,
                (username, first_name, last_name, tg_id),
            )
            conn.commit()
            cur.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
            row = cur.fetchone()
        conn.close()
        return _row_to_user(row)


def get_user(tg_id: int) -> Optional[User]:
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
        row = cur.fetchone()
        conn.close()
        return _row_to_user(row) if row else None


def set_referrer(tg_id: int, referrer_id: int) -> None:
    """Set referrer only once."""
    if tg_id == referrer_id:
        return
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT referrer_id FROM users WHERE tg_id=?", (tg_id,))
        row = cur.fetchone()
        if row and row["referrer_id"] is None:
            cur.execute("UPDATE users SET referrer_id=? WHERE tg_id=?", (referrer_id, tg_id))
            conn.commit()
        conn.close()


def add_credits(tg_id: int, amount: int) -> None:
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("UPDATE users SET credits = credits + ? WHERE tg_id=?", (amount, tg_id))
        conn.commit()
        conn.close()


def consume_generation(tg_id: int) -> tuple[bool, str]:
    """Consume 1 generation from subscription/credits/free.

    Returns (allowed, reason).
    """
    now = int(time.time())
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT free_left, credits, sub_until FROM users WHERE tg_id=?", (tg_id,))
        row = cur.fetchone()
        if row is None:
            conn.close()
            return False, "no_user"

        free_left = int(row["free_left"])
        credits = int(row["credits"])
        sub_until = int(row["sub_until"])

        if sub_until > now:
            conn.close()
            return True, "sub"

        if credits > 0:
            cur.execute("UPDATE users SET credits = credits - 1 WHERE tg_id=?", (tg_id,))
            conn.commit()
            conn.close()
            return True, "credit"

        if free_left > 0:
            cur.execute("UPDATE users SET free_left = free_left - 1 WHERE tg_id=?", (tg_id,))
            conn.commit()
            conn.close()
            return True, "free"

        conn.close()
        return False, "limit"


def set_subscription(tg_id: int, period_seconds: int) -> int:
    """Extend subscription from max(now, current_sub_until). Returns new sub_until."""
    now = int(time.time())
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT sub_until FROM users WHERE tg_id=?", (tg_id,))
        row = cur.fetchone()
        current = int(row["sub_until"]) if row else 0
        base = current if current > now else now
        new_until = base + int(period_seconds)
        cur.execute("UPDATE users SET sub_until=? WHERE tg_id=?", (new_until, tg_id))
        conn.commit()
        conn.close()
        return new_until


def log_payment(tg_id: int, payload: str, telegram_payment_charge_id: str, stars: int) -> None:
    now = int(time.time())
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO payments (tg_id, payload, telegram_payment_charge_id, stars, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (tg_id, payload, telegram_payment_charge_id, stars, now),
        )
        conn.commit()
        conn.close()


def log_generation(tg_id: int, kind: str, prompt: str, file_path: str | None) -> None:
    now = int(time.time())
    with _lock:
        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO generations (tg_id, kind, prompt, file_path, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (tg_id, kind, prompt, file_path, now),
        )
        conn.commit()
        conn.close()

import asyncio
import html
import logging
import os
import random
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Optional
from urllib.parse import quote

try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    psycopg2 = None

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

# ==============================================================================
# ⚙️ SOZLAMALAR (BU YERGA O'Z MA'LUMOTLARINGIZNI KIRITING)
# ==============================================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "BOT_TOKEN_SHU_YERGA")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))  # <-- O'zingizning Telegram ID raqamingizni yozing
KANAL_1 = os.getenv("KANAL_1", "@kanal1")           # <-- 1-kanal username (masalan: @mychannel1) yoki ID (-100...)
KANAL_2 = os.getenv("KANAL_2", "@kanal2")           # <-- 2-kanal username (masalan: @mychannel2) yoki ID (-100...)

# Agar kanallar yopiq (private) bo'lsa, taklif havolalarini shu yerga yozishingiz mumkin.
# Ochiq (@username) kanallar uchun None qoldirsangiz, havola avtomatik yasaladi.
KANAL_1_LINK = os.getenv("KANAL_1_LINK", "")
KANAL_2_LINK = os.getenv("KANAL_2_LINK", "")

DB_PATH = os.getenv("DB_PATH", "giveaway.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
WHEEL_APP_URL = os.getenv("WHEEL_APP_URL", "https://gift-bot-proxy.abdullayevakobir-1234.workers.dev")
BOT_USERNAME = os.getenv("BOT_USERNAME", "")

# Tanlov shartlari va sovrinlar matni (xohishingizga ko'ra tahrirlang)
CONTEST_INFO_TEXT = (
    "🎁 <b>TANLOV SHARTLARI VA SOVRINLAR</b>\n\n"
    "🏆 <b>Sovrinlar jamg'armasi:</b>\n"
    "🥇 1-o'rin: Eksklyuziv Telegram NFT Gift 💎 — "
    "<a href='https://t.me/nft/LibertyFigure-82798'>LibertyFigure #82798</a>\n"
    "🥈 2-o'rin: 150 Telegram Stars ⭐️\n"
    "🥉 3-o'rin: 100 Telegram Stars ⭐️\n\n"
    "📌 <b>Ishtirok etish shartlari:</b>\n"
    "1. Ikkala homiy kanalimizga (@satcrack va @starsnft1market) obuna bo'ling.\n"
    "2. Shaxsiy referal havolangizni <b>2 ta do'stingizga yuboring</b> — ular ham kanallarga obuna bo'lgach, sizga ilk 🎟 bilet beriladi!\n"
    "3. Shundan keyin ham do'stlaringizni taklif qilsangiz, har bir yangi do'stingiz uchun <b>+1 ta qo'shimcha bilet</b> olasiz!\n\n"
    "⏰ <b>G'oliblar:</b> 31-dekabr kuni soat 10:00 da random orqali adolatli tarzda aniqlanadi.\n\n"
    "🍀 Barchaga omad tilaymiz!"
)
# ==============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)

router = Router()


# ==============================================================================
# 🗄 MA'LUMOTLAR BAZASI (PostgreSQL yoki SQLite)
# ==============================================================================
USE_PG = bool(DATABASE_URL and psycopg2 is not None)


def get_conn() -> Any:
    if USE_PG:
        return psycopg2.connect(
            DATABASE_URL,
            cursor_factory=psycopg2.extras.RealDictCursor,
        )
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _q(sql: str) -> str:
    return sql.replace("?", "%s") if USE_PG else sql


def _fetchone(conn: Any, sql: str, params: tuple = ()) -> Optional[dict]:
    cur = conn.cursor()
    cur.execute(_q(sql), params)
    row = cur.fetchone()
    return dict(row) if row is not None else None


def _fetchall(conn: Any, sql: str, params: tuple = ()) -> list[dict]:
    cur = conn.cursor()
    cur.execute(_q(sql), params)
    return [dict(r) for r in cur.fetchall()]


def _execute(conn: Any, sql: str, params: tuple = ()) -> None:
    cur = conn.cursor()
    cur.execute(_q(sql), params)


def init_db() -> None:
    with get_conn() as conn:
        if USE_PG:
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_users (
                    user_id BIGINT PRIMARY KEY,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    referred_by BIGINT,
                    joined_at TEXT NOT NULL,
                    last_reminded_at TEXT
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_tickets (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL REFERENCES gift_users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_pending_referrals (
                    user_id BIGINT PRIMARY KEY,
                    referrer_id BIGINT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_sprint (
                    id SERIAL PRIMARY KEY,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    started_at TEXT NOT NULL,
                    ends_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_sprint_refs (
                    id SERIAL PRIMARY KEY,
                    sprint_id INTEGER NOT NULL,
                    referrer_id BIGINT NOT NULL,
                    invited_user_id BIGINT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(sprint_id, invited_user_id)
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_sessions (
                    id SERIAL PRIMARY KEY,
                    status TEXT NOT NULL,
                    round_num INTEGER NOT NULL DEFAULT 0,
                    reg_ends_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    round_minutes INTEGER NOT NULL DEFAULT 120,
                    round_ends_at TEXT
                )
                """,
            )
            _execute(conn, "ALTER TABLE gift_battle_sessions ADD COLUMN IF NOT EXISTS round_minutes INTEGER NOT NULL DEFAULT 120")
            _execute(conn, "ALTER TABLE gift_battle_sessions ADD COLUMN IF NOT EXISTS round_ends_at TEXT")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_players (
                    id SERIAL PRIMARY KEY,
                    battle_id INTEGER NOT NULL,
                    user_id BIGINT NOT NULL,
                    full_name TEXT NOT NULL,
                    username TEXT,
                    eliminated INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(battle_id, user_id)
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_matches (
                    id SERIAL PRIMARY KEY,
                    battle_id INTEGER NOT NULL,
                    round_num INTEGER NOT NULL,
                    p1_id BIGINT NOT NULL,
                    p1_name TEXT NOT NULL,
                    p2_id BIGINT NOT NULL,
                    p2_name TEXT NOT NULL,
                    channel_message_id BIGINT,
                    winner_id BIGINT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    bonus_p1 INTEGER NOT NULL DEFAULT 0,
                    bonus_p2 INTEGER NOT NULL DEFAULT 0
                )
                """,
            )
            _execute(conn, "ALTER TABLE gift_battle_matches ADD COLUMN IF NOT EXISTS bonus_p1 INTEGER NOT NULL DEFAULT 0")
            _execute(conn, "ALTER TABLE gift_battle_matches ADD COLUMN IF NOT EXISTS bonus_p2 INTEGER NOT NULL DEFAULT 0")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_votes (
                    id SERIAL PRIMARY KEY,
                    match_id INTEGER NOT NULL,
                    voter_id BIGINT NOT NULL,
                    voted_for_id BIGINT NOT NULL,
                    UNIQUE(match_id, voter_id)
                )
                """,
            )
            if not _fetchone(conn, "SELECT 1 FROM gift_meta WHERE key = ?", ("restored_initial_6",)):
                seed_now = "2026-12-29T23:00:00"
                seed_users = [
                    (8581252363, "setdrgxhfgjvkbnk", "Akobir Abdullayev", None),
                    (7482955966, "turaboew", "Temur", None),
                    (9294550400, "Mr_turaboyew", "🌌", 7482955966),
                    (9201463789, "turaboeva_k", "🪽", 7482955966),
                    (5021541734, "abdullayevakobir1", "Akobir", None),
                    (6321494668, "Bukhoriddinov", "𝙈𝙪𝙝𝙖𝙢𝙢𝙖𝙙 𝘽𝙪𝙭𝙤𝙧𝙞𝙙𝙙𝙞𝙣𝙤𝙫", None),
                ]
                for uid, uname, fname, ref in seed_users:
                    _execute(
                        conn,
                        """
                        INSERT INTO gift_users (user_id, username, full_name, referred_by, joined_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT (user_id) DO NOTHING
                        """,
                        (uid, uname, fname, ref, seed_now),
                    )
                t_row = _fetchone(
                    conn, "SELECT COUNT(*) AS cnt FROM gift_tickets WHERE user_id = ?", (7482955966,)
                )
                if t_row and int(t_row["cnt"]) == 0:
                    _insert_ticket(conn, 7482955966, seed_now)
                _execute(
                    conn,
                    "INSERT INTO gift_meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                    ("restored_initial_6", "1"),
                )
            if not _fetchone(conn, "SELECT 1 FROM gift_meta WHERE key = ?", ("restored_log_139",)):
                _execute(
                    conn,
                    """
                    INSERT INTO gift_users (user_id, username, full_name, referred_by, joined_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (user_id) DO NOTHING
                    """,
                    (9051815243, "log_139", "log", None, "2026-12-29T23:34:00"),
                )
                _execute(
                    conn,
                    "INSERT INTO gift_meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                    ("restored_log_139", "1"),
                )
            if not _fetchone(conn, "SELECT 1 FROM gift_meta WHERE key = ?", ("granted_oybekvcc",)):
                oybek = _fetchone(
                    conn,
                    "SELECT user_id FROM gift_users WHERE LOWER(username) = ?",
                    ("oybekvcc",),
                )
                if oybek:
                    t_row = _fetchone(
                        conn,
                        "SELECT COUNT(*) AS cnt FROM gift_tickets WHERE user_id = ?",
                        (oybek["user_id"],),
                    )
                    if t_row and int(t_row["cnt"]) == 0:
                        _insert_ticket(conn, int(oybek["user_id"]), datetime.now().isoformat(timespec="seconds"))
                _execute(
                    conn,
                    "INSERT INTO gift_meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                    ("granted_oybekvcc", "1"),
                )
        else:
            _execute(conn, "PRAGMA journal_mode=WAL;")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    referred_by INTEGER,
                    joined_at TEXT NOT NULL,
                    last_reminded_at TEXT
                )
                """,
            )
            cols = [
                r["name"]
                for r in _fetchall(conn, "PRAGMA table_info(gift_users)")
            ]
            if "last_reminded_at" not in cols:
                _execute(conn, "ALTER TABLE gift_users ADD COLUMN last_reminded_at TEXT")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES gift_users(user_id) ON DELETE CASCADE
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_pending_referrals (
                    user_id INTEGER PRIMARY KEY,
                    referrer_id INTEGER NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_sprint (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    started_at TEXT NOT NULL,
                    ends_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_sprint_refs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sprint_id INTEGER NOT NULL,
                    referrer_id INTEGER NOT NULL,
                    invited_user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(sprint_id, invited_user_id)
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    status TEXT NOT NULL,
                    round_num INTEGER NOT NULL DEFAULT 0,
                    reg_ends_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    round_minutes INTEGER NOT NULL DEFAULT 120,
                    round_ends_at TEXT
                )
                """,
            )
            b_cols = [r["name"] for r in _fetchall(conn, "PRAGMA table_info(gift_battle_sessions)")]
            if "round_minutes" not in b_cols:
                _execute(conn, "ALTER TABLE gift_battle_sessions ADD COLUMN round_minutes INTEGER NOT NULL DEFAULT 120")
            if "round_ends_at" not in b_cols:
                _execute(conn, "ALTER TABLE gift_battle_sessions ADD COLUMN round_ends_at TEXT")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_players (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    battle_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    full_name TEXT NOT NULL,
                    username TEXT,
                    eliminated INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(battle_id, user_id)
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_matches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    battle_id INTEGER NOT NULL,
                    round_num INTEGER NOT NULL,
                    p1_id INTEGER NOT NULL,
                    p1_name TEXT NOT NULL,
                    p2_id INTEGER NOT NULL,
                    p2_name TEXT NOT NULL,
                    channel_message_id INTEGER,
                    winner_id INTEGER,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    bonus_p1 INTEGER NOT NULL DEFAULT 0,
                    bonus_p2 INTEGER NOT NULL DEFAULT 0
                )
                """,
            )
            m_cols = [r["name"] for r in _fetchall(conn, "PRAGMA table_info(gift_battle_matches)")]
            if "bonus_p1" not in m_cols:
                _execute(conn, "ALTER TABLE gift_battle_matches ADD COLUMN bonus_p1 INTEGER NOT NULL DEFAULT 0")
            if "bonus_p2" not in m_cols:
                _execute(conn, "ALTER TABLE gift_battle_matches ADD COLUMN bonus_p2 INTEGER NOT NULL DEFAULT 0")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_battle_votes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id INTEGER NOT NULL,
                    voter_id INTEGER NOT NULL,
                    voted_for_id INTEGER NOT NULL,
                    UNIQUE(match_id, voter_id)
                )
                """,
            )
        conn.commit()


def save_pending_referral(user_id: int, referrer_id: int) -> None:
    if user_id == referrer_id:
        return
    with get_conn() as conn:
        if _fetchone(conn, "SELECT 1 FROM gift_users WHERE user_id = ?", (user_id,)):
            return
        _execute(
            conn,
            """
            INSERT INTO gift_pending_referrals (user_id, referrer_id)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO NOTHING
            """,
            (user_id, referrer_id),
        )
        conn.commit()


def pop_pending_referral(user_id: int) -> Optional[int]:
    with get_conn() as conn:
        row = _fetchone(
            conn,
            "SELECT referrer_id FROM gift_pending_referrals WHERE user_id = ?",
            (user_id,),
        )
        if row:
            _execute(
                conn,
                "DELETE FROM gift_pending_referrals WHERE user_id = ?",
                (user_id,),
            )
            conn.commit()
            return int(row["referrer_id"])
    return None


def get_user(user_id: int) -> Optional[dict]:
    with get_conn() as conn:
        return _fetchone(conn, "SELECT * FROM gift_users WHERE user_id = ?", (user_id,))


def _insert_ticket(conn: Any, user_id: int, created_at: str) -> int:
    cur = conn.cursor()
    if USE_PG:
        cur.execute(
            "INSERT INTO gift_tickets (user_id, created_at) VALUES (%s, %s) RETURNING id",
            (user_id, created_at),
        )
        return int(cur.fetchone()["id"])
    cur.execute(
        "INSERT INTO gift_tickets (user_id, created_at) VALUES (?, ?)",
        (user_id, created_at),
    )
    return int(cur.lastrowid)


def register_user_and_process_referral(
    user_id: int,
    username: Optional[str],
    full_name: str,
    referrer_id: Optional[int] = None,
) -> tuple[bool, Optional[int], int, Optional[int]]:
    """
    Foydalanuvchini bazaga qo'shadi.
    Bilet faqat kamida 2 ta do'st taklif qilinganda beriladi (2-do'stda 1-bilet, 3+ do'stda +1 bilet).
    Qaytaradi: (yangi_foydalanuvchimi, haqiqiy_referrer_id, referrer_jami_reflari, referrerga_berilgan_bilet_id)
    """
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        existing = _fetchone(
            conn, "SELECT user_id FROM gift_users WHERE user_id = ?", (user_id,)
        )

        if existing:
            _execute(
                conn,
                "UPDATE gift_users SET username = ?, full_name = ? WHERE user_id = ?",
                (username, full_name, user_id),
            )
            conn.commit()
            return False, None, 0, None

        valid_referrer: Optional[int] = None
        if referrer_id and referrer_id != user_id:
            if _fetchone(conn, "SELECT 1 FROM gift_users WHERE user_id = ?", (referrer_id,)):
                valid_referrer = referrer_id

        _execute(
            conn,
            """
            INSERT INTO gift_users (user_id, username, full_name, referred_by, joined_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, username, full_name, valid_referrer, now),
        )

        ref_count = 0
        awarded_ticket_id: Optional[int] = None
        if valid_referrer:
            row = _fetchone(
                conn,
                "SELECT COUNT(*) AS cnt FROM gift_users WHERE referred_by = ?",
                (valid_referrer,),
            )
            ref_count = int(row["cnt"]) if row else 0
            if ref_count >= 2:
                awarded_ticket_id = _insert_ticket(conn, valid_referrer, now)

        conn.commit()
        return True, valid_referrer, ref_count, awarded_ticket_id


def get_user_tickets_and_refs(user_id: int) -> tuple[list[int], int]:
    with get_conn() as conn:
        rows = _fetchall(
            conn,
            "SELECT id FROM gift_tickets WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        ref_row = _fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM gift_users WHERE referred_by = ?",
            (user_id,),
        )
        return [int(r["id"]) for r in rows], int(ref_row["cnt"]) if ref_row else 0


def get_stats() -> tuple[int, int, int]:
    with get_conn() as conn:
        users_cnt = _fetchone(conn, "SELECT COUNT(*) AS cnt FROM gift_users")["cnt"]
        qualified_cnt = _fetchone(
            conn, "SELECT COUNT(DISTINCT user_id) AS cnt FROM gift_tickets"
        )["cnt"]
        tickets_cnt = _fetchone(conn, "SELECT COUNT(*) AS cnt FROM gift_tickets")["cnt"]
        return int(users_cnt), int(qualified_cnt), int(tickets_cnt)


def get_pending_reminder_status() -> list[dict]:
    """
    2 ta do'stini hali taklif qilmagan barcha foydalanuvchilarni va
    navbatdagi 5 soatlik eslatmagacha qolgan soniyalarni qaytaradi.
    """
    with get_conn() as conn:
        rows = _fetchall(
            conn,
            """
            SELECT u.user_id, u.username, u.full_name, u.joined_at, u.last_reminded_at,
                   (SELECT COUNT(*) FROM gift_users r WHERE r.referred_by = u.user_id) AS ref_count
            FROM gift_users u
            WHERE (SELECT COUNT(*) FROM gift_users r WHERE r.referred_by = u.user_id) < 2
            ORDER BY u.joined_at ASC
            """,
        )

    now = datetime.now()
    result: list[dict] = []
    for r in rows:
        ref_time_str = r["last_reminded_at"] or r["joined_at"]
        try:
            ref_time = datetime.fromisoformat(ref_time_str)
            elapsed = (now - ref_time).total_seconds()
            remaining = max(0, int(5 * 3600 - elapsed))
        except ValueError:
            remaining = 0
        r["remaining_seconds"] = remaining
        result.append(r)
    return result


def get_users_needing_reminder() -> list[dict]:
    """
    2 ta do'stini hali taklif qilmagan va oxirgi eslatmadan (yoki kirganidan) beri
    kamida 5 soat o'tgan foydalanuvchilarni qaytaradi.
    """
    with get_conn() as conn:
        rows = _fetchall(
            conn,
            """
            SELECT u.user_id, u.full_name, u.joined_at, u.last_reminded_at,
                   (SELECT COUNT(*) FROM gift_users r WHERE r.referred_by = u.user_id) AS ref_count
            FROM gift_users u
            WHERE (SELECT COUNT(*) FROM gift_users r WHERE r.referred_by = u.user_id) < 2
            """,
        )

    now = datetime.now()
    due: list[dict] = []
    for r in rows:
        ref_time_str = r["last_reminded_at"] or r["joined_at"]
        try:
            ref_time = datetime.fromisoformat(ref_time_str)
        except ValueError:
            continue
        if (now - ref_time).total_seconds() >= 5 * 3600:
            due.append(r)
    return due


def mark_user_reminded(user_id: int) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_users SET last_reminded_at = ? WHERE user_id = ?",
            (now, user_id),
        )
        conn.commit()


def get_all_participants() -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            """
            SELECT u.user_id, u.username, u.full_name, u.joined_at,
                   COUNT(t.id) AS ticket_count
            FROM gift_users u
            LEFT JOIN gift_tickets t ON t.user_id = u.user_id
            GROUP BY u.user_id, u.username, u.full_name, u.joined_at
            ORDER BY u.joined_at ASC
            """,
        )


def get_all_user_ids() -> list[int]:
    with get_conn() as conn:
        rows = _fetchall(conn, "SELECT user_id FROM gift_users")
        return [int(r["user_id"]) for r in rows]


def grant_ticket_to_user(identifier: str) -> tuple[bool, str, Optional[int], Optional[int]]:
    ident = identifier.strip()
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        if ident.isdigit():
            user = _fetchone(conn, "SELECT user_id, full_name, username FROM gift_users WHERE user_id = ?", (int(ident),))
        else:
            uname = ident.lstrip("@").lower()
            user = _fetchone(conn, "SELECT user_id, full_name, username FROM gift_users WHERE LOWER(username) = ?", (uname,))

        if not user:
            return False, "❌ Bu foydalanuvchi bazada topilmadi (avval botga /start bosgan bo'lishi kerak).", None, None

        uid = int(user["user_id"])
        ticket_id = _insert_ticket(conn, uid, now)
        conn.commit()
        uname_str = f"@{user['username']}" if user.get("username") else "username yo'q"
        return True, f"✅ <b>{html.escape(user['full_name'])}</b> ({uname_str}) ga <b>#{ticket_id}</b> bilet berildi!", uid, ticket_id


def draw_random_winners(count: int) -> list[dict]:
    """
    Bazadagi barcha biletlar orasidan tasodifiy N ta takrorlanmas g'olibni aniqlaydi.
    Biletlari ko'p foydalanuvchilarning yutish ehtimoli proporsional ravishda yuqori bo'ladi.
    """
    with get_conn() as conn:
        ticket_pool = _fetchall(
            conn,
            """
            SELECT t.id AS ticket_id, u.user_id, u.username, u.full_name
            FROM gift_tickets t
            JOIN gift_users u ON u.user_id = t.user_id
            """,
        )

    if not ticket_pool:
        return []

    random.shuffle(ticket_pool)

    winners: list[dict] = []
    seen_users: set[int] = set()
    for item in ticket_pool:
        uid = item["user_id"]
        if uid in seen_users:
            continue
        seen_users.add(uid)
        winners.append(item)
        if len(winners) >= count:
            break

    return winners


def reset_giveaway_db() -> None:
    with get_conn() as conn:
        _execute(conn, "DELETE FROM gift_tickets")
        _execute(conn, "DELETE FROM gift_pending_referrals")
        _execute(conn, "DELETE FROM gift_users")
        if USE_PG:
            _execute(conn, "ALTER SEQUENCE gift_tickets_id_seq RESTART WITH 1")
        else:
            _execute(
                conn,
                "DELETE FROM sqlite_sequence WHERE name IN ('gift_tickets', 'gift_users', 'gift_pending_referrals')",
            )
        conn.commit()


# ==============================================================================
# ⚡ 15 DAQIQALIK TEZKOR KONKURS FUNKSIYALARI
# ==============================================================================
def get_active_sprint() -> Optional[dict]:
    with get_conn() as conn:
        return _fetchone(
            conn,
            "SELECT * FROM gift_sprint WHERE is_active = 1 ORDER BY id DESC LIMIT 1",
        )


def start_new_sprint(duration_minutes: int = 15) -> dict:
    now = datetime.now()
    ends = now + timedelta(minutes=duration_minutes)
    now_str = now.isoformat(timespec="seconds")
    ends_str = ends.isoformat(timespec="seconds")
    with get_conn() as conn:
        _execute(conn, "UPDATE gift_sprint SET is_active = 0 WHERE is_active = 1")
        cur = conn.cursor()
        if USE_PG:
            cur.execute(
                "INSERT INTO gift_sprint (is_active, started_at, ends_at) VALUES (1, %s, %s) RETURNING id",
                (now_str, ends_str),
            )
            sprint_id = int(cur.fetchone()["id"])
        else:
            cur.execute(
                "INSERT INTO gift_sprint (is_active, started_at, ends_at) VALUES (1, ?, ?)",
                (now_str, ends_str),
            )
            sprint_id = int(cur.lastrowid)
        conn.commit()
    return {
        "id": sprint_id,
        "is_active": 1,
        "started_at": now_str,
        "ends_at": ends_str,
    }


def finish_sprint(sprint_id: int) -> None:
    with get_conn() as conn:
        _execute(conn, "UPDATE gift_sprint SET is_active = 0 WHERE id = ?", (sprint_id,))
        conn.commit()


def record_sprint_referral(referrer_id: int, invited_user_id: int) -> Optional[int]:
    sprint = get_active_sprint()
    if not sprint:
        return None
    if datetime.now() >= datetime.fromisoformat(sprint["ends_at"]):
        return None
    now_str = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        _execute(
            conn,
            """
            INSERT INTO gift_sprint_refs (sprint_id, referrer_id, invited_user_id, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (sprint_id, invited_user_id) DO NOTHING
            """,
            (sprint["id"], referrer_id, invited_user_id, now_str),
        )
        row = _fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM gift_sprint_refs WHERE sprint_id = ? AND referrer_id = ?",
            (sprint["id"], referrer_id),
        )
        conn.commit()
        return int(row["cnt"]) if row else 0


def get_sprint_leaderboard(sprint_id: int, limit: int = 10) -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            f"""
            SELECT r.referrer_id AS user_id, u.full_name, u.username, COUNT(*) AS cnt
            FROM gift_sprint_refs r
            JOIN gift_users u ON u.user_id = r.referrer_id
            WHERE r.sprint_id = ?
            GROUP BY r.referrer_id, u.full_name, u.username
            ORDER BY cnt DESC, MIN(r.id) ASC
            LIMIT {int(limit)}
            """,
            (sprint_id,),
        )


def get_user_sprint_score(sprint_id: int, user_id: int) -> int:
    with get_conn() as conn:
        row = _fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM gift_sprint_refs WHERE sprint_id = ? AND referrer_id = ?",
            (sprint_id, user_id),
        )
        return int(row["cnt"]) if row else 0


# ==============================================================================
# ⚔️ BATTLE (1v1 OVOZ BERISH) FUNKSIYALARI
# ==============================================================================
def get_active_battle() -> Optional[dict]:
    with get_conn() as conn:
        return _fetchone(
            conn,
            "SELECT * FROM gift_battle_sessions WHERE status != 'finished' ORDER BY id DESC LIMIT 1",
        )


def start_battle_session(reg_minutes: int = 60, round_minutes: int = 120) -> dict:
    now = datetime.now()
    reg_ends = now + timedelta(minutes=reg_minutes)
    now_str = now.isoformat(timespec="seconds")
    ends_str = reg_ends.isoformat(timespec="seconds")
    with get_conn() as conn:
        _execute(conn, "UPDATE gift_battle_sessions SET status = 'finished' WHERE status != 'finished'")
        cur = conn.cursor()
        if USE_PG:
            cur.execute(
                """
                INSERT INTO gift_battle_sessions (status, round_num, reg_ends_at, created_at, round_minutes)
                VALUES ('registration', 0, %s, %s, %s) RETURNING id
                """,
                (ends_str, now_str, round_minutes),
            )
            bid = int(cur.fetchone()["id"])
        else:
            cur.execute(
                """
                INSERT INTO gift_battle_sessions (status, round_num, reg_ends_at, created_at, round_minutes)
                VALUES ('registration', 0, ?, ?, ?)
                """,
                (ends_str, now_str, round_minutes),
            )
            bid = int(cur.lastrowid)
        conn.commit()
    return {
        "id": bid,
        "status": "registration",
        "round_num": 0,
        "reg_ends_at": ends_str,
        "created_at": now_str,
        "round_minutes": round_minutes,
        "round_ends_at": None,
    }


def add_battle_player(battle_id: int, user_id: int, full_name: str, username: Optional[str]) -> bool:
    with get_conn() as conn:
        exists = _fetchone(
            conn,
            "SELECT 1 FROM gift_battle_players WHERE battle_id = ? AND user_id = ?",
            (battle_id, user_id),
        )
        if exists:
            return False
        _execute(
            conn,
            "INSERT INTO gift_battle_players (battle_id, user_id, full_name, username, eliminated) VALUES (?, ?, ?, ?, 0)",
            (battle_id, user_id, full_name, username),
        )
        conn.commit()
        return True


def get_battle_players(battle_id: int, only_alive: bool = False) -> list[dict]:
    with get_conn() as conn:
        sql = "SELECT * FROM gift_battle_players WHERE battle_id = ?"
        if only_alive:
            sql += " AND eliminated = 0"
        sql += " ORDER BY id ASC"
        return _fetchall(conn, sql, (battle_id,))


def create_battle_match(
    battle_id: int,
    round_num: int,
    p1_id: int,
    p1_name: str,
    p2_id: int,
    p2_name: str,
) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        if USE_PG:
            cur.execute(
                """
                INSERT INTO gift_battle_matches (battle_id, round_num, p1_id, p1_name, p2_id, p2_name, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, 1) RETURNING id
                """,
                (battle_id, round_num, p1_id, p1_name, p2_id, p2_name),
            )
            mid = int(cur.fetchone()["id"])
        else:
            cur.execute(
                """
                INSERT INTO gift_battle_matches (battle_id, round_num, p1_id, p1_name, p2_id, p2_name, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                (battle_id, round_num, p1_id, p1_name, p2_id, p2_name),
            )
            mid = int(cur.lastrowid)
        conn.commit()
        return mid


def set_battle_match_message(match_id: int, message_id: int) -> None:
    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_battle_matches SET channel_message_id = ? WHERE id = ?",
            (message_id, match_id),
        )
        conn.commit()


def get_battle_match(match_id: int) -> Optional[dict]:
    with get_conn() as conn:
        return _fetchone(conn, "SELECT * FROM gift_battle_matches WHERE id = ?", (match_id,))


def get_battle_round_matches(battle_id: int, round_num: int) -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            "SELECT * FROM gift_battle_matches WHERE battle_id = ? AND round_num = ? ORDER BY id ASC",
            (battle_id, round_num),
        )


def get_match_vote_counts(match_id: int, p1_id: int, p2_id: int) -> tuple[int, int]:
    with get_conn() as conn:
        r1 = _fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM gift_battle_votes WHERE match_id = ? AND voted_for_id = ?",
            (match_id, p1_id),
        )
        r2 = _fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM gift_battle_votes WHERE match_id = ? AND voted_for_id = ?",
            (match_id, p2_id),
        )
        m = _fetchone(
            conn,
            "SELECT bonus_p1, bonus_p2 FROM gift_battle_matches WHERE id = ?",
            (match_id,),
        )
        b1 = int(m["bonus_p1"]) if m and m.get("bonus_p1") else 0
        b2 = int(m["bonus_p2"]) if m and m.get("bonus_p2") else 0
        return (int(r1["cnt"]) if r1 else 0) + b1, (int(r2["cnt"]) if r2 else 0) + b2


def add_paid_battle_vote(match_id: int, target_player_id: int, qty: int = 1) -> bool:
    if qty <= 0:
        return False
    with get_conn() as conn:
        m = _fetchone(conn, "SELECT p1_id, p2_id, is_active FROM gift_battle_matches WHERE id = ?", (match_id,))
        if not m or not m["is_active"]:
            return False
        if int(m["p1_id"]) == target_player_id:
            _execute(conn, "UPDATE gift_battle_matches SET bonus_p1 = bonus_p1 + ? WHERE id = ?", (qty, match_id))
        elif int(m["p2_id"]) == target_player_id:
            _execute(conn, "UPDATE gift_battle_matches SET bonus_p2 = bonus_p2 + ? WHERE id = ?", (qty, match_id))
        else:
            return False
        conn.commit()
        return True


def cast_battle_vote(match_id: int, voter_id: int, voted_for_id: int) -> bool:
    with get_conn() as conn:
        existing = _fetchone(
            conn,
            "SELECT 1 FROM gift_battle_votes WHERE match_id = ? AND voter_id = ?",
            (match_id, voter_id),
        )
        if existing:
            return False
        _execute(
            conn,
            "INSERT INTO gift_battle_votes (match_id, voter_id, voted_for_id) VALUES (?, ?, ?)",
            (match_id, voter_id, voted_for_id),
        )
        conn.commit()
        return True


def update_battle_state(
    battle_id: int, status: str, round_num: int, round_ends_at: Optional[str] = None
) -> None:
    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_battle_sessions SET status = ?, round_num = ?, round_ends_at = ? WHERE id = ?",
            (status, round_num, round_ends_at, battle_id),
        )
        conn.commit()


def eliminate_battle_player(battle_id: int, user_id: int) -> None:
    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_battle_players SET eliminated = 1 WHERE battle_id = ? AND user_id = ?",
            (battle_id, user_id),
        )
        conn.commit()


def close_battle_match(match_id: int, winner_id: int) -> None:
    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_battle_matches SET winner_id = ?, is_active = 0 WHERE id = ?",
            (winner_id, match_id),
        )
        conn.commit()


def remove_voter_from_active_matches(voter_id: int) -> list[dict]:
    with get_conn() as conn:
        affected = _fetchall(
            conn,
            """
            SELECT m.*
            FROM gift_battle_matches m
            JOIN gift_battle_votes v ON v.match_id = m.id
            WHERE m.is_active = 1 AND v.voter_id = ?
            """,
            (voter_id,),
        )
        if affected:
            _execute(
                conn,
                """
                DELETE FROM gift_battle_votes
                WHERE voter_id = ?
                  AND match_id IN (SELECT id FROM gift_battle_matches WHERE is_active = 1)
                """,
                (voter_id,),
            )
            conn.commit()
        return affected


def get_match_voters(match_id: int) -> list[int]:
    with get_conn() as conn:
        rows = _fetchall(
            conn,
            "SELECT voter_id FROM gift_battle_votes WHERE match_id = ?",
            (match_id,),
        )
        return [int(r["voter_id"]) for r in rows]


def delete_match_vote(match_id: int, voter_id: int) -> None:
    with get_conn() as conn:
        _execute(
            conn,
            "DELETE FROM gift_battle_votes WHERE match_id = ? AND voter_id = ?",
            (match_id, voter_id),
        )
        conn.commit()


# ==============================================================================
# 🔐 MAJBURIY OBUNA TEKSHIRUVI
# ==============================================================================
def build_channel_url(channel: str, custom_link: str) -> str:
    if custom_link:
        return custom_link
    if channel.startswith("@"):
        return f"https://t.me/{channel.lstrip('@')}"
    return "https://t.me/"


async def is_subscribed_to_channel(bot: Bot, user_id: int, channel: str) -> bool:
    allowed_statuses = {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
    }
    try:
        member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
        return member.status in allowed_statuses
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        logger.error("Kanalni tekshirishda xatolik (%s): %s", channel, e)
        return False


async def is_user_subscribed(bot: Bot, user_id: int) -> bool:
    for channel in (KANAL_1, KANAL_2):
        if not await is_subscribed_to_channel(bot, user_id, channel):
            return False
    return True


def subscribe_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📢 1-kanalga obuna bo'lish",
                    url=build_channel_url(KANAL_1, KANAL_1_LINK),
                )
            ],
            [
                InlineKeyboardButton(
                    text="📢 2-kanalga obuna bo'lish",
                    url=build_channel_url(KANAL_2, KANAL_2_LINK),
                )
            ],
            [
                InlineKeyboardButton(
                    text="✅ Obunani tekshirish",
                    callback_data="check_subscription",
                )
            ],
        ]
    )


# ==============================================================================
# ⌨️ KLAVIATURALAR VA FSM HOLATLARI
# ==============================================================================
def main_menu_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🎁 Tanlovda qatnashish")],
        [
            KeyboardButton(text="🎟 Mening biletlarim"),
            KeyboardButton(text="⚡ Tezkor Reyting"),
        ],
        [
            KeyboardButton(text="🎁 Tanlov shartlari va sovrinlar"),
            KeyboardButton(text="📊 Statistika"),
        ],
    ]
    if user_id == ADMIN_ID:
        keyboard.insert(0, [KeyboardButton(text="🎡 Omad Charxpalagi")])
        keyboard.append([KeyboardButton(text="⚙️ Admin panel")])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def start_participate_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎁 Tanlovda qatnashish",
                    callback_data="start_participate",
                )
            ],
        ]
    )


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👥 Qatnashchilar ro'yxati",
                    callback_data="admin_participants",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⏰ Eslatma kutayotganlar",
                    callback_data="admin_reminders",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⚡ 1 soatlik Odam Qo'shish Konkursi",
                    callback_data="admin_sprint_menu",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⚔️ Battle (1v1 Ovoz Berish)",
                    callback_data="admin_battle_menu",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🎟 Foydalanuvchiga bilet berish",
                    callback_data="admin_grant_ticket",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📢 Xabar yuborish (Rassilka)",
                    callback_data="admin_broadcast",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🏆 Tanlovni yakunlash (G'oliblar)",
                    callback_data="admin_pick_winners",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔄 Tanlovni qayta boshlash (Tozalash)",
                    callback_data="admin_reset_confirm",
                )
            ],
        ]
    )


def cancel_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_cancel")]
        ]
    )


class AdminStates(StatesGroup):
    waiting_broadcast = State()
    waiting_winner_count = State()
    waiting_ticket_target = State()
    waiting_battle_add_player = State()
    waiting_battle_vote_qty = State()


# ==============================================================================
# 🚀 YORDAMCHI FUNKSIYALAR
# ==============================================================================
def share_referral_keyboard(ref_link: str) -> InlineKeyboardMarkup:
    from urllib.parse import quote

    share_text = quote(
        "🔥 KATTA GIVEAWAY! Telegram NFT Gift va Stars o‘ynalmoqda!\n\n"
        "🥇 1-o‘rin: Eksklyuziv NFT Gift 💎 (LibertyFigure)\n"
        "🥈 2-o‘rin: 150 Telegram Stars ⭐️\n"
        "🥉 3-o‘rin: 100 Telegram Stars ⭐️\n\n"
        "⏰ G‘oliblar 31-dekabr soat 10:00 da aniqlanadi!\n"
        "👇 Hoziroq bepul ro‘yxatdan o‘tib, omadingizni sinab ko‘ring:"
    )
    share_url = f"https://t.me/share/url?url={quote(ref_link)}&text={share_text}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📤 Do'stlarga yuborish",
                    url=share_url,
                )
            ]
        ]
    )


def forward_invite_keyboard(ref_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎁 Tanlovda qatnashish",
                    url=ref_link,
                )
            ]
        ]
    )


async def send_forwardable_invite(bot: Bot, chat_id: int, ref_link: str) -> None:
    await bot.send_message(
        chat_id=chat_id,
        text=(
            "🔥 <b>KATTA GIVEAWAY! NFT GIFT VA STARS O‘YNALMOQDA!</b> 🎁💎\n\n"
            "🏆 <b>Sovrinlar:</b>\n"
            "🥇 1-o‘rin: Eksklyuziv NFT Gift 💎 "
            "(<a href='https://t.me/nft/LibertyFigure-82798'>LibertyFigure</a>)\n"
            "🥈 2-o‘rin: 150 Telegram Stars ⭐️\n"
            "🥉 3-o‘rin: 100 Telegram Stars ⭐️\n\n"
            "⏰ <b>31-dekabr soat 10:00</b> da g‘oliblar aniqlanadi!\n"
            "👇 Pastdagi tugmani bosib hoziroq qatnashing!"
        ),
        reply_markup=forward_invite_keyboard(ref_link),
    )


async def complete_registration(
    bot: Bot,
    user_id: int,
    username: Optional[str],
    full_name: str,
    chat_id: int,
) -> None:
    referrer_id = pop_pending_referral(user_id)
    is_new, valid_referrer, ref_count, awarded_ticket_id = register_user_and_process_referral(
        user_id=user_id,
        username=username,
        full_name=full_name,
        referrer_id=referrer_id,
    )

    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
    tickets, my_refs = get_user_tickets_and_refs(user_id)

    if is_new:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"✅ <b>Kanallarga obuna tasdiqlandi, {html.escape(full_name)}!</b>\n\n"
                f"🎟 Tanlovda ishtirok etish va bilet olish uchun quyidagi shaxsiy "
                f"havolangizni <b>2 ta do'stingizga yuboring</b>!\n"
                f"Ular ham kanallarga obuna bo'lib, o'z navbatida 2 ta do'stiga yuborishi kerak.\n\n"
                f"📊 Taklif qilingan do'stlar: <b>0 / 2</b>\n"
                f"🔗 <b>Shaxsiy havolangiz:</b>\n<code>{ref_link}</code>\n\n"
                f"💡 <i>«📤 Do'stlarga yuborish» tugmasini bosing yoki pastdagi tayyor taklif xabarini do'stlaringizga forward qiling!</i>"
            ),
            reply_markup=share_referral_keyboard(ref_link),
        )
        await send_forwardable_invite(bot, chat_id, ref_link)
        await bot.send_message(
            chat_id=chat_id,
            text="👇 Asosiy menyu:",
            reply_markup=main_menu_keyboard(user_id),
        )

        if valid_referrer:
            sprint_cnt = record_sprint_referral(valid_referrer, user_id)
            try:
                ref_tickets, _ = get_user_tickets_and_refs(valid_referrer)
                if sprint_cnt is not None:
                    await bot.send_message(
                        chat_id=valid_referrer,
                        text=(
                            f"⚡ <b>Tezkor konkurs: +1 yangi obunachi!</b>\n"
                            f"<b>{html.escape(full_name)}</b> kanallarga obuna bo'ldi.\n"
                            f"🏆 Tezkor konkursdagi balingiz: <b>{sprint_cnt} ta</b>"
                        ),
                    )
                if ref_count == 1:
                    await bot.send_message(
                        chat_id=valid_referrer,
                        text=(
                            "👏 <b>1-do'stingiz qo'shildi!</b>\n\n"
                            f"<b>{html.escape(full_name)}</b> kanallarga obuna bo'ldi.\n"
                            "📊 Holat: <b>1 / 2</b> — bilet olish uchun yana <b>1 ta do'stingizni</b> taklif qiling!"
                        ),
                    )
                elif ref_count == 2 and awarded_ticket_id:
                    await bot.send_message(
                        chat_id=valid_referrer,
                        text=(
                            "🎉 <b>TABRIKLAYMIZ! 2/2 shart bajarildi!</b>\n\n"
                            f"<b>{html.escape(full_name)}</b> ham kanallarga obuna bo'ldi.\n"
                            f"🎟 Sizga tanlovdagi ilk biletingiz berildi: <b>#{awarded_ticket_id}</b>\n\n"
                            "💡 Yana do'stlar taklif qilsangiz, har bir yangi do'st uchun <b>+1 ta qo'shimcha bilet</b> olasiz!"
                        ),
                    )
                elif ref_count > 2 and awarded_ticket_id:
                    await bot.send_message(
                        chat_id=valid_referrer,
                        text=(
                            "🥳 <b>Yangi referal!</b>\n\n"
                            f"Sizning havolangiz orqali <b>{html.escape(full_name)}</b> qo'shildi.\n"
                            f"🎟 Sizga <b>+1 ta yangi bilet (#{awarded_ticket_id})</b> berildi!\n"
                            f"📊 Jami biletlaringiz: <b>{len(ref_tickets)} ta</b>"
                        ),
                    )
            except Exception as e:
                logger.warning("Referrerga xabar yuborilmadi (%s): %s", valid_referrer, e)
    else:
        if len(tickets) > 0:
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    f"👋 <b>Xush kelibsiz, {html.escape(full_name)}!</b>\n\n"
                    f"Siz tanlov ishtirokchisisiz.\n"
                    f"🎟 Sizda hozir <b>{len(tickets)} ta</b> bilet mavjud.\n\n"
                    f"Quyidagi menyudan kerakli bo'limni tanlang 👇"
                ),
                reply_markup=main_menu_keyboard(user_id),
            )
        else:
            qoldi = max(0, 2 - my_refs)
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    f"👋 <b>Xush kelibsiz, {html.escape(full_name)}!</b>\n\n"
                    f"⏳ Bilet olish uchun yana <b>{qoldi} ta</b> do'stingizni taklif qilishingiz kerak "
                    f"(<b>{my_refs} / 2</b>).\n\n"
                    f"🔗 <b>Shaxsiy havolangiz:</b>\n<code>{ref_link}</code>"
                ),
                reply_markup=main_menu_keyboard(user_id),
            )


# ==============================================================================
# 👤 FOYDALANUVCHI HANDLERLARI
# ==============================================================================
async def send_add_contest_card(bot: Bot, chat_id: int, user_id: int) -> None:
    sprint = get_active_sprint()
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"

    if not sprint:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                "⏳ <b>Hozir 1 soatlik odam qo‘shish konkursi faol emas.</b>\n\n"
                "Yangi konkurs boshlanishi bilan kanalda va botda xabar beramiz!\n"
                f"🔗 Sizning shaxsiy havolangiz:\n<code>{ref_link}</code>"
            ),
            reply_markup=share_referral_keyboard(ref_link),
        )
        return

    ends = datetime.fromisoformat(sprint["ends_at"])
    rem_sec = max(0, int((ends - datetime.now()).total_seconds()))
    mins, secs = divmod(rem_sec, 60)
    my_score = get_user_sprint_score(sprint["id"], user_id)
    top = get_sprint_leaderboard(sprint["id"], limit=5)

    lines = [
        "🔥 <b>ODAM QO‘SHING VA YUTING! (1 SOATLIK KONKURS)</b>\n",
        f"⏳ Qolgan vaqt: <b>{mins:02d} daq {secs:02d} son</b>",
        f"👤 Siz qo‘shgan odamlar: <b>{my_score} ta</b>\n",
        "🏆 <b>Hozirgi Top-5:</b>",
    ]
    if not top:
        lines.append("— Hali hech kim qo‘shmagan. Birinchi bo‘ling!")
    else:
        for idx, row in enumerate(top, start=1):
            uname = f"@{row['username']}" if row["username"] else html.escape(row["full_name"])
            lines.append(f"{idx}. {uname} — <b>{row['cnt']} ta</b>")

    lines.append(
        "\n📌 <b>Qanday qatnashiladi?</b>\n"
        "Pastdagi shaxsiy havolangizni do‘stlaringizga va guruhlarga yuboring. "
        "Kim 1 soat ichida eng ko‘p odamni kanallarga obuna qildirsa — <b>G‘OLIB bo‘ladi!</b> 🏆\n\n"
        f"🔗 <b>Shaxsiy havolangiz:</b>\n<code>{ref_link}</code>"
    )
    await bot.send_message(
        chat_id=chat_id,
        text="\n".join(lines),
        reply_markup=share_referral_keyboard(ref_link),
    )


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, bot: Bot) -> None:
    global BOT_USERNAME
    if not BOT_USERNAME:
        try:
            BOT_USERNAME = (await bot.get_me()).username or ""
        except Exception:
            pass
    user = message.from_user
    if not user:
        return

    if command.args and command.args.startswith("bvote_"):
        parts = command.args.split("_")
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            match_id = int(parts[1])
            target_id = int(parts[2])
            if user.id != ADMIN_ID and target_id != user.id:
                await message.answer("❌ Siz faqat o'zingiz uchun ovoz sotib ola olasiz!")
                return
            match = get_battle_match(match_id)
            if not match or not match["is_active"]:
                await message.answer("⏳ Bu Battle jangi allaqachon yakunlangan.")
                return
            target_name = match["p1_name"] if int(match["p1_id"]) == target_id else match["p2_name"]
            await bot.send_invoice(
                chat_id=user.id,
                title=f"⚔️ {target_name[:20]} ga +1 Ovoz",
                description=f"Battle jangida {target_name} ga +1 qo'shimcha ovoz qo'shish (15 Telegram Stars)",
                payload=f"bvote_buy:{match_id}:{target_id}",
                currency="XTR",
                prices=[LabeledPrice(label="+1 Battle Ovoz", amount=15)],
            )
            return

    if command.args == "battle":
        await handle_battle_join(bot, user.id, user.username, user.full_name, message.chat.id)
        await message.answer("📱 Asosiy menyu:", reply_markup=main_menu_keyboard(user.id))
        return

    if command.args == "add_contest":
        subscribed = await is_user_subscribed(bot, user.id)
        if not subscribed:
            await message.answer(
                "🔥 <b>Odam qo‘shing va yuting!</b>\n\n"
                "Konkursda qatnashish uchun avval quyidagi <b>2 ta kanalga obuna bo‘ling</b>, "
                "so‘ngra <b>«✅ Obunani tekshirish»</b> tugmasini bosing:",
                reply_markup=subscribe_keyboard(),
            )
            return
        if not get_user(user.id):
            register_user_and_process_referral(user.id, user.username, user.full_name, None)
        await send_add_contest_card(bot, message.chat.id, user.id)
        await message.answer("📱 Asosiy menyu:", reply_markup=main_menu_keyboard(user.id))
        return

    if command.args and command.args.isdigit():
        ref_id = int(command.args)
        save_pending_referral(user.id, ref_id)
        try:
            from wheel_app.main import ensure_user as ensure_wheel_user

            ensure_wheel_user(user.id, user.full_name, user.username, referrer_id=ref_id)
        except Exception as e:
            logger.warning("Wheel referal saqlashda xatolik: %s", e)

    await message.answer(
        f"👋 <b>Assalomu alaykum, {html.escape(user.full_name)}!</b>\n\n"
        "🔥 <b>Telegram NFT Gift va Stars Giveaway</b> botiga xush kelibsiz!\n\n"
        "Tanlovda ishtirok etish uchun quyidagi <b>«🎁 Tanlovda qatnashish»</b> tugmasini bosing 👇",
        reply_markup=start_participate_keyboard(),
    )
    await message.answer(
        "📱 Asosiy menyu:",
        reply_markup=main_menu_keyboard(user.id),
    )


async def handle_participate(
    bot: Bot,
    user_id: int,
    username: Optional[str],
    full_name: str,
    chat_id: int,
) -> None:
    subscribed = await is_user_subscribed(bot, user_id)
    if not subscribed:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                "📌 <b>1-qadam: Kanallarga obuna bo'ling</b>\n\n"
                "Tanlovda qatnashish uchun quyidagi <b>2 ta kanalga obuna bo'ling</b>, "
                "so'ngra <b>«✅ Obunani tekshirish»</b> tugmasini bosing:"
            ),
            reply_markup=subscribe_keyboard(),
        )
        return

    await complete_registration(
        bot=bot,
        user_id=user_id,
        username=username,
        full_name=full_name,
        chat_id=chat_id,
    )


@router.callback_query(F.data == "start_participate")
async def cb_start_participate(callback: CallbackQuery, bot: Bot) -> None:
    user = callback.from_user
    await callback.answer()
    await handle_participate(
        bot=bot,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        chat_id=user.id,
    )


@router.message(F.text == "🎡 Omad Charxpalagi")
async def menu_open_wheel_app(message: Message) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return
    await message.answer(
        "🎡 <b>Omad Charxpalagi & Telegram Stars</b>\n\n"
        "O‘yinni ochish uchun pastdagi tugmani bosing 👇",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🎡 Omad Charxpalagini ochish",
                        web_app=WebAppInfo(url=WHEEL_APP_URL),
                    )
                ]
            ]
        ),
    )


@router.message(F.text == "🎁 Tanlovda qatnashish")
async def menu_participate(message: Message, bot: Bot) -> None:
    user = message.from_user
    if not user:
        return
    await handle_participate(
        bot=bot,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        chat_id=message.chat.id,
    )


@router.callback_query(F.data == "check_subscription")
async def cb_check_subscription(callback: CallbackQuery, bot: Bot) -> None:
    user = callback.from_user
    subscribed = await is_user_subscribed(bot, user.id)
    if not subscribed:
        await callback.answer(
            "❌ Siz hali barcha kanallarga obuna bo'lmagansiz!",
            show_alert=True,
        )
        return

    await callback.answer("✅ Obuna tasdiqlandi!")
    if callback.message:
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass

    await complete_registration(
        bot=bot,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        chat_id=user.id,
    )


@router.message(F.text == "🎟 Mening biletlarim")
async def menu_my_tickets(message: Message, bot: Bot) -> None:
    user = message.from_user
    if not user:
        return

    if not get_user(user.id):
        await message.answer("Avval /start buyrug'ini bosing va kanallarga obuna bo'ling.")
        return

    tickets, refs_count = get_user_tickets_and_refs(user.id)
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user.id}"

    tickets_preview = ", ".join(f"#{t}" for t in tickets[:30])
    if len(tickets) > 30:
        tickets_preview += f" ... (va yana {len(tickets) - 30} ta)"

    if len(tickets) == 0:
        qoldi = max(0, 2 - refs_count)
        await message.answer(
            f"🎟 <b>SIZNING BILETLARINGIZ</b>\n\n"
            f"🎫 Biletlar soni: <b>0 ta</b>\n"
            f"👥 Taklif qilgan do'stlaringiz: <b>{refs_count} / 2 nafar</b>\n\n"
            f"⏳ Ilk biletni olish uchun yana <b>{qoldi} ta do'stingizga</b> havolani yuboring "
            f"(ular kanallarga obuna bo'lishi kerak):\n\n"
            f"🔗 <b>Shaxsiy referal havolangiz:</b>\n"
            f"<code>{ref_link}</code>",
            reply_markup=share_referral_keyboard(ref_link),
        )
        return

    await message.answer(
        f"🎟 <b>SIZNING BILETLARINGIZ</b>\n\n"
        f"🎫 Jami biletlar soni: <b>{len(tickets)} ta</b>\n"
        f"👥 Taklif qilgan do'stlaringiz: <b>{refs_count} nafar</b>\n"
        f"🔢 Bilet raqamlaringiz: <code>{tickets_preview or '—'}</code>\n\n"
        f"🔗 <b>Shaxsiy referal havolangiz:</b>\n"
        f"<code>{ref_link}</code>\n\n"
        f"💡 Havolani do'stlaringizga yuboring — har bir yangi obuna bo'lgan do'stingiz uchun <b>+1 ta bilet</b> olasiz!",
        reply_markup=share_referral_keyboard(ref_link),
    )


@router.message(F.text == "🎁 Tanlov shartlari va sovrinlar")
async def menu_contest_info(message: Message) -> None:
    await message.answer(CONTEST_INFO_TEXT)


@router.message(F.text == "⚡ Tezkor Reyting")
async def menu_sprint_leaderboard(message: Message, bot: Bot) -> None:
    user = message.from_user
    if not user:
        return
    sprint = get_active_sprint()
    if not sprint:
        await message.answer(
            "⚡ <b>Tezkor 15 daqiqalik konkurs hozir faol emas.</b>\n\n"
            "Yangi tezkor konkurs boshlanishi bilan bot orqali xabar beramiz!"
        )
        return

    ends = datetime.fromisoformat(sprint["ends_at"])
    rem_sec = max(0, int((ends - datetime.now()).total_seconds()))
    mins, secs = divmod(rem_sec, 60)

    top = get_sprint_leaderboard(sprint["id"], limit=10)
    my_score = get_user_sprint_score(sprint["id"], user.id)
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user.id}"

    lines = [
        "⚡ <b>15 DAQIQALIK TEZKOR KONKURS REYTINGI</b>\n",
        "🎁 Sovrin: <b>15 Starsli Ayiqcha 🐻⭐️</b> (1-o‘ringa!)\n",
        f"⏳ Qolgan vaqt: <b>{mins:02d} daq {secs:02d} son</b>",
        f"👤 Sizning natijangiz: <b>{my_score} ta obunachi</b>\n",
        "🏆 <b>Top-10 yetakchilar:</b>",
    ]
    if not top:
        lines.append("— Hali hech kim obunachi qo'shmagan. Birinchi bo'ling!")
    else:
        for idx, row in enumerate(top, start=1):
            uname = f"@{row['username']}" if row["username"] else html.escape(row["full_name"])
            lines.append(f"{idx}. {uname} — <b>{row['cnt']} ta</b>")

    lines.append(f"\n🔗 <b>Shaxsiy havolangiz:</b>\n<code>{ref_link}</code>")
    await message.answer("\n".join(lines), reply_markup=share_referral_keyboard(ref_link))


@router.message(F.text == "📊 Statistika")
async def menu_stats(message: Message) -> None:
    users_cnt, qualified_cnt, tickets_cnt = get_stats()
    await message.answer(
        "📊 <b>TANLOV STATISTIKASI</b>\n\n"
        f"👤 Botga kirganlar: <b>{users_cnt} nafar</b>\n"
        f"✅ Tanlov ishtirokchilari (2+ do'st): <b>{qualified_cnt} nafar</b>\n"
        f"🎟 Jami biletlar: <b>{tickets_cnt} ta</b>\n\n"
        "🔥 Siz ham do'stlaringizni taklif qilib, imkoniyatingizni oshiring!"
    )


# ==============================================================================
# 👑 ADMIN PANEL HANDLERLARI
# ==============================================================================
@router.message(Command("admin"))
@router.message(F.text == "⚙️ Admin panel")
async def open_admin_panel(message: Message, state: FSMContext) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return
    await state.clear()
    users_cnt, qualified_cnt, tickets_cnt = get_stats()
    await message.answer(
        "👑 <b>ADMIN PANEL</b>\n\n"
        f"👤 Botga kirganlar: <b>{users_cnt}</b>\n"
        f"✅ Tanlov ishtirokchilari (2+ do'st): <b>{qualified_cnt}</b>\n"
        f"🎟 Biletlar: <b>{tickets_cnt}</b>\n\n"
        "Kerakli amalni tanlang:",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin_cancel")
async def cb_admin_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await state.clear()
    await callback.answer("Bekor qilindi")
    if callback.message:
        await callback.message.edit_text(
            "❌ Amal bekor qilindi.\n\n👑 <b>ADMIN PANEL</b>",
            reply_markup=admin_panel_keyboard(),
        )


# --- 0. Qatnashchilar ro'yxati ---
@router.callback_query(F.data == "admin_participants")
async def cb_admin_participants(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    participants = get_all_participants()
    if not participants:
        if callback.message:
            await callback.message.answer("📭 Hali ro'yxatdan o'tgan qatnashchilar yo'q.")
        return

    chunk_size = 30
    for start in range(0, len(participants), chunk_size):
        chunk = participants[start : start + chunk_size]
        lines = [f"👥 <b>QATNASHCHILAR RO'YXATI ({start + 1}–{start + len(chunk)} / {len(participants)}):</b>\n"]
        for idx, p in enumerate(chunk, start=start + 1):
            name = html.escape(p["full_name"])
            uname = f"@{p['username']}" if p["username"] else "username yo'q"
            lines.append(
                f"{idx}. <b>{name}</b> ({uname}) — 🆔 <code>{p['user_id']}</code> | 🎟 {p['ticket_count']} ta"
            )
        if callback.message:
            await callback.message.answer("\n".join(lines))


# --- 0.5. Eslatma kutayotganlar (teskari sanoq) ---
def _format_countdown(seconds: int) -> str:
    if seconds <= 0:
        return "🔔 Hozir yuboriladi (navbatda)"
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"⏳ {hours:02d} soat {minutes:02d} daq {secs:02d} son qoldi"


@router.callback_query(F.data == "admin_reminders")
async def cb_admin_reminders(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    pending = get_pending_reminder_status()
    if not pending:
        if callback.message:
            await callback.message.answer(
                "🎉 Barcha ro'yxatdan o'tganlar 2 ta do'stini taklif qilib bo'lgan!"
            )
        return

    refresh_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data="admin_reminders")]
        ]
    )

    chunk_size = 25
    for start in range(0, len(pending), chunk_size):
        chunk = pending[start : start + chunk_size]
        lines = [
            f"⏰ <b>2 TA DO'STINI CHAQIRMAGANLAR ({start + 1}–{start + len(chunk)} / {len(pending)} nafar):</b>\n"
        ]
        for idx, p in enumerate(chunk, start=start + 1):
            name = html.escape(p["full_name"])
            uname = f"@{p['username']}" if p["username"] else "username yo'q"
            countdown = _format_countdown(p["remaining_seconds"])
            lines.append(
                f"{idx}. <b>{name}</b> ({uname}) — {p['ref_count']}/2\n"
                f"   {countdown}"
            )
        is_last = start + chunk_size >= len(pending)
        if callback.message:
            await callback.message.answer(
                "\n".join(lines),
                reply_markup=refresh_kb if is_last else None,
            )


# --- 0.6. 1 soatlik Odam Qo'shish Konkursi ---
def _format_sprint_report(sprint: dict) -> str:
    ends = datetime.fromisoformat(sprint["ends_at"])
    rem_sec = max(0, int((ends - datetime.now()).total_seconds()))
    mins, secs = divmod(rem_sec, 60)
    top = get_sprint_leaderboard(sprint["id"], limit=10)

    lines = [
        "⚡ <b>1 SOATLIK ODAM QO‘SHISH KONKURSI</b>\n",
        f"⏳ Qolgan vaqt: <b>{mins:02d} daq {secs:02d} son</b>\n",
        "🏆 <b>Hozirgi Top-10:</b>",
    ]
    if not top:
        lines.append("— Hali natijalar yo'q.")
    else:
        for idx, row in enumerate(top, start=1):
            uname = f"@{row['username']}" if row["username"] else "username yo'q"
            lines.append(
                f"{idx}. <b>{html.escape(row['full_name'])}</b> ({uname}) — <b>{row['cnt']} ta</b>"
            )
    return "\n".join(lines)


@router.callback_query(F.data == "admin_sprint_menu")
async def cb_admin_sprint_menu(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    sprint = get_active_sprint()
    if sprint:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Reytingni yangilash", callback_data="admin_sprint_menu")],
                [InlineKeyboardButton(text=f"📢 {KANAL_2} ga post tashlash", callback_data="admin_sprint_post_2")],
                [InlineKeyboardButton(text=f"📢 {KANAL_1} ga post tashlash", callback_data="admin_sprint_post_1")],
                [InlineKeyboardButton(text="🛑 Hoziroq yakunlash", callback_data="admin_sprint_stop")],
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_cancel")],
            ]
        )
        if callback.message:
            await callback.message.edit_text(_format_sprint_report(sprint), reply_markup=kb)
    else:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="▶️ 1 soatlik konkursni boshlash", callback_data="admin_sprint_start")],
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_cancel")],
            ]
        )
        if callback.message:
            await callback.message.edit_text(
                "⚡ <b>1 SOATLIK ODAM QO‘SHISH KONKURSI</b>\n\n"
                "Boshlaganingizda 1 soatlik taymer yoqiladi, foydalanuvchilarga xabar boradi "
                "va kanalga <b>«👥 Odam qo‘shing va yuting!»</b> tugmali post tashlashingiz mumkin bo‘ladi.",
                reply_markup=kb,
            )


@router.callback_query(F.data.in_({"admin_sprint_post_1", "admin_sprint_post_2"}))
async def cb_admin_sprint_post_channel(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    channel = KANAL_1 if callback.data == "admin_sprint_post_1" else KANAL_2
    bot_info = await bot.get_me()
    deep_link = f"https://t.me/{bot_info.username}?start=add_contest"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👥 Odam qo‘shing va yuting!",
                    url=deep_link,
                )
            ]
        ]
    )
    try:
        await bot.send_message(
            chat_id=channel,
            text=(
                "🔥 <b>1 SOATLIK ODAM QO‘SHISH KONKURSI BOSHLANDI!</b> ⚡️\n\n"
                "🏆 <b>Shart juda oddiy:</b>\n"
                "Shu <b>1 soat ichida</b> kim kanalimizga eng ko‘p obunachi qo‘shsa — "
                "<b>G‘OLIB BO‘LADI!</b> 🎁\n\n"
                "👇 Qatnashish uchun pastdagi tugmani bosing va shaxsiy havolangizni oling!"
            ),
            reply_markup=kb,
        )
        await callback.answer(f"✅ {channel} ga post tashlandi!", show_alert=True)
    except Exception as e:
        await callback.answer(f"❌ Xatolik ({channel}): {e}", show_alert=True)


@router.callback_query(F.data == "admin_sprint_start")
async def cb_admin_sprint_start(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer("1 soatlik konkurs boshlandi!")
    sprint = start_new_sprint(60)
    bot_info = await bot.get_me()

    if callback.message:
        await callback.message.edit_text(
            "⚡ <b>1 soatlik konkurs boshlandi!</b>\nFoydalanuvchilarga xabar yuborilmoqda...",
        )

    user_ids = get_all_user_ids()
    sent = 0
    for uid in user_ids:
        ref_link = f"https://t.me/{bot_info.username}?start={uid}"
        try:
            await bot.send_message(
                chat_id=uid,
                text=(
                    "⚡ <b>1 SOATLIK ODAM QO‘SHISH KONKURSI BOSHLANDI!</b>\n\n"
                    "⏱ Shu <b>1 soat</b> ichida kim o‘z havolasi orqali kanalga eng ko‘p "
                    "obunachi qo‘shsa — <b>g‘olib bo‘ladi!</b> 🏆\n\n"
                    "🔗 <b>Shaxsiy havolangiz:</b>\n"
                    f"<code>{ref_link}</code>\n\n"
                    "👇 Tezda do‘stlaringizga yuboring va «⚡ Tezkor Reyting» tugmasi orqali natijani kuzating!"
                ),
                reply_markup=share_referral_keyboard(ref_link),
            )
            sent += 1
        except Exception:
            pass
        await asyncio.sleep(0.05)

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"✅ 1 soatlik konkurs e'loni <b>{sent} ta</b> foydalanuvchiga yuborildi.\n"
            "Endi pastdagi tugma orqali kanalga ham knopkali post tashlashingiz mumkin 👇"
        ),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"📢 {KANAL_2} ga post tashlash", callback_data="admin_sprint_post_2")],
                [InlineKeyboardButton(text=f"📢 {KANAL_1} ga post tashlash", callback_data="admin_sprint_post_1")],
                [InlineKeyboardButton(text="🔄 Reytingni ko'rish", callback_data="admin_sprint_menu")],
            ]
        ),
    )


@router.callback_query(F.data == "admin_sprint_stop")
async def cb_admin_sprint_stop(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    sprint = get_active_sprint()
    if not sprint:
        await callback.answer("Faol tezkor konkurs yo'q.", show_alert=True)
        return
    finish_sprint(sprint["id"])
    await callback.answer("Konkurs yakunlandi!")
    await send_sprint_results_to_admin(bot, sprint["id"])


async def send_sprint_results_to_admin(bot: Bot, sprint_id: int) -> None:
    top = get_sprint_leaderboard(sprint_id, limit=10)
    lines = ["🏁 <b>1 SOATLIK ODAM QO‘SHISH KONKURSI YAKUNLANDI!</b>\n"]
    if not top:
        lines.append("😔 Bu 1 soat ichida hech kim yangi obunachi qo'shmagan.")
    else:
        lines.append("🏆 <b>G'OLIBLAR VA REYTING:</b>\n")
        for idx, row in enumerate(top, start=1):
            uname = f"@{row['username']}" if row["username"] else "username yo'q"
            lines.append(
                f"{idx}. <b>{html.escape(row['full_name'])}</b> ({uname})\n"
                f"   🆔 <code>{row['user_id']}</code> | 👥 Qo'shgan obunachilari: <b>{row['cnt']} ta</b>"
            )
    await bot.send_message(chat_id=ADMIN_ID, text="\n".join(lines), reply_markup=admin_panel_keyboard())


async def sprint_watcher_loop(bot: Bot) -> None:
    while True:
        try:
            sprint = get_active_sprint()
            if sprint:
                ends = datetime.fromisoformat(sprint["ends_at"])
                if datetime.now() >= ends:
                    finish_sprint(sprint["id"])
                    await send_sprint_results_to_admin(bot, sprint["id"])
        except Exception as e:
            logger.error("Sprint watcher xatosi: %s", e)
        await asyncio.sleep(10)


# --- 0.7. Battle (1v1 Ovoz Berish) ---
def battle_match_keyboard(match_id: int, p1_id: int, p1_name: str, p2_id: int, p2_name: str, v1: int, v2: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🔵 {p1_name[:22]} — {v1} ovoz",
                    callback_data=f"bvote:{match_id}:{p1_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"🔴 {p2_name[:22]} — {v2} ovoz",
                    callback_data=f"bvote:{match_id}:{p2_id}",
                )
            ],
        ]
    )


async def handle_battle_join(
    bot: Bot,
    user_id: int,
    username: Optional[str],
    full_name: str,
    chat_id: int,
) -> None:
    battle = get_active_battle()
    if not battle or battle["status"] != "registration":
        await bot.send_message(
            chat_id=chat_id,
            text="⏳ Hozir Battle ro'yxatga olish ochiq emas.",
        )
        return

    if not await is_user_subscribed(bot, user_id):
        await bot.send_message(
            chat_id=chat_id,
            text=(
                "⚔️ <b>Battle'da qatnashish uchun avval 2 ta kanalga obuna bo'ling!</b>\n\n"
                "Obuna bo'lgach, <b>«✅ Obunani tekshirish»</b> tugmasini bosing va yana Battle tugmasini bosing:"
            ),
            reply_markup=subscribe_keyboard(),
        )
        return

    if not get_user(user_id):
        register_user_and_process_referral(user_id, username, full_name, None)

    added = add_battle_player(battle["id"], user_id, full_name, username)
    players = get_battle_players(battle["id"])
    if added:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"✅ <b>Tabriklaymiz, {html.escape(full_name)}!</b>\n\n"
                "Siz <b>⚔️ Battle</b> qatnashchilari ro'yxatiga qo'shildingiz!\n"
                f"👥 Jami qatnashchilar: <b>{len(players)} nafar</b>\n\n"
                "⏳ Ro'yxatga olish tugagach, 2 tadan juftliklarga bo'linib ovoz berish boshlanadi!"
            ),
        )
    else:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"ℹ️ Siz allaqachon <b>⚔️ Battle</b> ro'yxatidasiz!\n"
                f"👥 Jami qatnashchilar: <b>{len(players)} nafar</b>"
            ),
        )


@router.callback_query(F.data.startswith("bvote:"))
async def cb_battle_vote(callback: CallbackQuery, bot: Bot) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) != 3:
        return
    match_id = int(parts[1])
    voted_for_id = int(parts[2])
    voter_id = callback.from_user.id

    match = get_battle_match(match_id)
    if not match or not match["is_active"]:
        await callback.answer("⏳ Bu jang allaqachon yakunlangan!", show_alert=True)
        return

    # Faqat @starsnft1market (KANAL_2) ga obuna bo'lganlar ovoz bera oladi!
    if not await is_subscribed_to_channel(bot, voter_id, KANAL_2):
        await callback.answer(
            f"❌ Ovoz berish uchun avval {KANAL_2} kanaliga obuna bo'ling!",
            show_alert=True,
        )
        return

    ok = cast_battle_vote(match_id, voter_id, voted_for_id)
    if not ok:
        await callback.answer("ℹ️ Siz bu juftlikda allaqachon ovoz bergansiz!", show_alert=True)
        return

    v1, v2 = get_match_vote_counts(match_id, match["p1_id"], match["p2_id"])
    await callback.answer("✅ Ovozingiz qabul qilindi!")
    if callback.message:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=battle_match_keyboard(
                    match_id,
                    match["p1_id"],
                    match["p1_name"],
                    match["p2_id"],
                    match["p2_name"],
                    v1,
                    v2,
                )
            )
        except TelegramBadRequest:
            pass


@router.chat_member()
async def on_channel_member_update(event: ChatMemberUpdated, bot: Bot) -> None:
    chat_uname = f"@{event.chat.username}".lower() if event.chat.username else ""
    target_match = (
        chat_uname == KANAL_2.lower()
        or str(event.chat.id) == str(KANAL_2)
    )
    if not target_match:
        return

    new_status = event.new_chat_member.status
    if new_status in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED}:
        voter_id = event.new_chat_member.user.id
        affected = remove_voter_from_active_matches(voter_id)
        for m in affected:
            if m.get("channel_message_id"):
                v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
                try:
                    await bot.edit_message_reply_markup(
                        chat_id=KANAL_2,
                        message_id=int(m["channel_message_id"]),
                        reply_markup=battle_match_keyboard(
                            m["id"],
                            m["p1_id"],
                            m["p1_name"],
                            m["p2_id"],
                            m["p2_name"],
                            v1,
                            v2,
                        ),
                    )
                except Exception:
                    pass


@router.callback_query(F.data == "admin_battle_menu")
async def cb_admin_battle_menu(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    battle = get_active_battle()
    if not battle:
        buttons = [
            [InlineKeyboardButton(text="👥 Botdagi barcha a'zolar bilan boshlash (2 soat/raund)", callback_data="admin_battle_from_all:120")],
            [InlineKeyboardButton(text="▶️ Boshlash (har raund 1 soat)", callback_data="admin_battle_start_reg:60")],
            [InlineKeyboardButton(text="▶️ Boshlash (har raund 2 soat — tavsiya)", callback_data="admin_battle_start_reg:120")],
            [InlineKeyboardButton(text="▶️ Boshlash (har raund 4 soat)", callback_data="admin_battle_start_reg:240")],
            [InlineKeyboardButton(text="▶️ Boshlash (har raund 6 soat)", callback_data="admin_battle_start_reg:360")],
        ]
        with get_conn() as conn:
            latest = _fetchone(conn, "SELECT id, round_num FROM gift_battle_sessions ORDER BY id DESC LIMIT 1")
            avail_rounds = (
                _fetchall(
                    conn,
                    "SELECT DISTINCT round_num FROM gift_battle_matches WHERE battle_id = ? ORDER BY round_num ASC",
                    (latest["id"],),
                )
                if latest
                else []
            )
        for rr in avail_rounds:
            rnum = int(rr["round_num"])
            buttons.insert(
                0,
                [InlineKeyboardButton(text=f"🔄 {rnum}-raundni qaytadan boshlash", callback_data=f"admin_battle_restart_r:{rnum}")],
            )
        buttons.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_cancel")])
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        if callback.message:
            await callback.message.edit_text(
                "⚔️ <b>BATTLE (1v1 OVOZ BERISH — TO'LIQ AVTOMATIK)</b>\n\n"
                "1. 1 soat davomida qatnashchilar yig'iladi.\n"
                "2. Keyin bot avtomatik 2 tadan juftliklarga bo'lib, raundlarni boshlaydi.\n"
                f"3. Har bir raund tanlangan vaqt tugashi bilan avtomatik yakunlanadi (Chempiongacha)!\n"
                f"4. Faqat <b>{KANAL_2}</b> obunachilari ovoz bera oladi.\n\n"
                "Raund davomiyligini tanlab boshlang 👇",
                reply_markup=kb,
            )
        return

    if battle["status"] == "registration":
        players = get_battle_players(battle["id"])
        ends = datetime.fromisoformat(battle["reg_ends_at"])
        rem_sec = max(0, int((ends - datetime.now()).total_seconds()))
        mins, secs = divmod(rem_sec, 60)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"📢 {KANAL_2} ga qatnashish postini tashlash", callback_data="admin_battle_post_reg")],
                [InlineKeyboardButton(text="⚔️ Hoziroq janglarni boshlash (1-raund)", callback_data="admin_battle_launch_round")],
                [InlineKeyboardButton(text="🔄 Yangilash", callback_data="admin_battle_menu")],
                [InlineKeyboardButton(text="🛑 Bekor qilish / Tugatish", callback_data="admin_battle_finish")],
            ]
        )
        if callback.message:
            await callback.message.edit_text(
                "⚔️ <b>BATTLE: RO'YXATGA OLISH KETMOQDA</b>\n\n"
                f"⏳ Qolgan vaqt: <b>{mins:02d} daq {secs:02d} son</b>\n"
                f"👥 Yig'ilgan qatnashchilar: <b>{len(players)} nafar</b>",
                reply_markup=kb,
            )
        return

    # status == 'fighting'
    round_num = battle["round_num"]
    matches = get_battle_round_matches(battle["id"], round_num)
    rem_text = ""
    if battle.get("round_ends_at"):
        r_ends = datetime.fromisoformat(battle["round_ends_at"])
        r_sec = max(0, int((r_ends - datetime.now()).total_seconds()))
        rh, rrem = divmod(r_sec, 3600)
        rm, _ = divmod(rrem, 60)
        rem_text = f"⏳ Raund tugashiga: <b>{rh:02d} soat {rm:02d} daq</b>\n\n"
    lines = [f"⚔️ <b>BATTLE: {round_num}-RAUND NATIJALARI</b>\n{rem_text}"]
    for m in matches:
        v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
        lines.append(f"• {html.escape(m['p1_name'])} (<b>{v1}</b>) vs {html.escape(m['p2_name'])} (<b>{v2}</b>)")
    with get_conn() as conn:
        avail_rounds = _fetchall(
            conn,
            "SELECT DISTINCT round_num FROM gift_battle_matches WHERE battle_id = ? ORDER BY round_num DESC",
            (battle["id"],),
        )
    kb_rows = [
        [InlineKeyboardButton(text="🔄 Natijalarni yangilash", callback_data="admin_battle_menu")],
        [InlineKeyboardButton(text="⭐️ O'yinchiga +1 ovoz sotib olish (15 ⭐️)", callback_data="admin_battle_buy_list")],
        [InlineKeyboardButton(text="📋 Barcha raundlar / Chiqib ketganlar", callback_data="admin_battle_history")],
        [InlineKeyboardButton(text="➕ Keyingi raundga o'yinchi qo'shish (Bye)", callback_data="admin_battle_add_bye")],
        [InlineKeyboardButton(text="📢 Qolib ketgan janglarni kanalga tashlash", callback_data="admin_battle_repost_missing")],
        [InlineKeyboardButton(text="🏁 Raundni yakunlash → Keyingi raund", callback_data="admin_battle_next_round")],
    ]
    for rr in avail_rounds:
        rnum = int(rr["round_num"])
        kb_rows.append(
            [InlineKeyboardButton(text=f"🔄 {rnum}-raundni qaytadan boshlash", callback_data=f"admin_battle_restart_r:{rnum}")]
        )
    kb_rows.append([InlineKeyboardButton(text="🛑 Battle'ni tugatish", callback_data="admin_battle_finish")])
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    if callback.message:
        await callback.message.edit_text("\n".join(lines), reply_markup=kb)


@router.callback_query(F.data.startswith("admin_battle_from_all:"))
async def cb_admin_battle_from_all(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    round_minutes = int((callback.data or "admin_battle_from_all:120").split(":")[1])
    participants = get_all_participants()
    if len(participants) < 2:
        await callback.answer("Botda kamida 2 ta qatnashchi bo'lishi kerak!", show_alert=True)
        return

    await callback.answer("Barcha a'zolar Battle'ga qo'shilmoqda...")
    battle = start_battle_session(60, round_minutes)
    for p in participants:
        add_battle_player(battle["id"], int(p["user_id"]), p["full_name"], p.get("username"))

    _, info = await launch_battle_round(bot, battle["id"], 1, round_minutes)
    await bot.send_message(
        chat_id=ADMIN_ID,
        text=f"⚔️ <b>{len(participants)} nafar</b> bot a'zosi o'rtasida Battle boshlandi!\n\n{info}",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data.startswith("admin_battle_start_reg:"))
async def cb_admin_battle_start_reg(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    round_minutes = int((callback.data or "admin_battle_start_reg:120").split(":")[1])
    start_battle_session(60, round_minutes)
    await callback.answer("Battle ro'yxatga olish boshlandi!")
    await cb_admin_battle_menu(callback)


@router.callback_query(F.data == "admin_battle_post_reg")
async def cb_admin_battle_post_reg(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    bot_info = await bot.get_me()
    deep_link = f"https://t.me/{bot_info.username}?start=battle"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⚔️ Battle'da qatnashish", url=deep_link)]
        ]
    )
    try:
        await bot.send_message(
            chat_id=KANAL_2,
            text=(
                "⚔️ <b>KATTA BATTLE TURNIRI BOSHLANMOQDA!</b> 🔥\n\n"
                "🎁 <b>Sovrin:</b> Eksklyuziv NFT Gift (200,000 so'mlik) 💎🎁\n\n"
                "⏳ <b>1 soat</b> davomida qatnashchilar yig'iladi, so'ngra "
                "<b>2 tadan (1v1) Battle</b> boshlanadi! Eng ko'p ovoz yig'gan g'olib bo'ladi! 🏆\n\n"
                "👇 Qatnashish uchun pastdagi tugmani bosing:"
            ),
            reply_markup=kb,
        )
        await callback.answer(f"✅ {KANAL_2} ga tashlandi!", show_alert=True)
    except Exception as e:
        await callback.answer(f"❌ Xatolik: {e}", show_alert=True)


def get_battle_vote_price(battle_id: int, round_num: int) -> int:
    return 15


async def safe_send_message(bot: Bot, **kwargs) -> Optional[Message]:
    for attempt in range(3):
        try:
            return await bot.send_message(**kwargs)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except Exception as e:
            logger.error("Xabar yuborishda xatolik (%s): %s", kwargs.get("chat_id"), e)
            return None
    return None


def format_battle_match_text(
    round_num: int,
    match_idx: int,
    p1_label: str,
    p1_tag: str,
    p2_label: str,
    p2_tag: str,
    rem_seconds: Optional[int] = None,
    vote_price: int = 15,
) -> str:
    timer_line = ""
    if rem_seconds is not None:
        if rem_seconds <= 0:
            timer_line = "\n⏳ <b>Vaqt tugadi! Natijalar hisoblanmoqda...</b>"
        else:
            hrs, rem = divmod(rem_seconds, 3600)
            mins, _ = divmod(rem, 60)
            timer_line = f"\n⏳ <b>Tugashiga:</b> {hrs:02d} soat {mins:02d} daq qoldi"
    return (
        f"⚔️ <b>{round_num}-raund | Jang #{match_idx}</b>\n\n"
        f"🔵 <b>{html.escape(p1_label)}</b> ({p1_tag})\n"
        f"        🆚\n"
        f"🔴 <b>{html.escape(p2_label)}</b> ({p2_tag})\n\n"
        f"👇 O'zingiz yoqtirgan qatnashchiga ovoz bering!\n"
        f"💫 <i>Bot orqali qo'shimcha 1 ovoz = {vote_price} ⭐️</i>"
        f"{timer_line}"
    )


async def launch_battle_round(
    bot: Bot, battle_id: int, round_num: int, round_minutes: int = 120
) -> tuple[bool, str]:
    alive = get_battle_players(battle_id, only_alive=True)
    if len(alive) == 1:
        champ = alive[0]
        update_battle_state(battle_id, "finished", round_num, None)
        uname = f"@{champ['username']}" if champ["username"] else "username yo'q"
        msg = (
            f"🏆 <b>BATTLE CHEMPIONI ANIQLANDI!</b>\n\n"
            f"🥇 G'olib: <b>{html.escape(champ['full_name'])}</b> ({uname})\n"
            f"🎁 Sovrin: <b>Eksklyuziv NFT Gift (200,000 so'mlik) 💎🎁</b>\n"
            f"🆔 ID: <code>{champ['user_id']}</code>"
        )
        try:
            await bot.send_message(chat_id=KANAL_2, text=msg)
        except Exception:
            pass
        return False, msg

    if len(alive) < 2:
        update_battle_state(battle_id, "finished", round_num, None)
        return False, "😔 Battle uchun yetarli qatnashchi yo'q (kamida 2 kishi kerak)."

    random.shuffle(alive)
    round_ends = (datetime.now() + timedelta(minutes=round_minutes)).isoformat(timespec="seconds")
    update_battle_state(battle_id, "fighting", round_num, round_ends)

    hours = round_minutes // 60
    dur_label = f"{hours} soat" if hours >= 1 else f"{round_minutes} daqiqa"
    try:
        await bot.send_message(
            chat_id=KANAL_2,
            text=(
                f"⚔️ <b>BATTLE {round_num}-RAUND BOSHLANDI!</b>\n\n"
                f"⏱ Davomiyligi: <b>{dur_label}</b> (keyin avtomatik keyingi raundga o'tiladi!)\n"
                f"📊 Juftliklarga ovoz bering! (Faqat <b>{KANAL_2}</b> obunachilari ovoz bera oladi)"
            ),
        )
    except Exception:
        pass

    vote_price = 15

    for i in range(0, len(alive) - 1, 2):
        p1 = alive[i]
        p2 = alive[i + 1]
        p1_label = p1["full_name"]
        p2_label = p2["full_name"]
        mid = create_battle_match(
            battle_id, round_num, p1["user_id"], p1_label, p2["user_id"], p2_label
        )
        p1_tag = f"@{p1['username']}" if p1["username"] else html.escape(p1_label)
        p2_tag = f"@{p2['username']}" if p2["username"] else html.escape(p2_label)
        try:
            sent_msg = await safe_send_message(
                bot,
                chat_id=KANAL_2,
                text=format_battle_match_text(
                    round_num, (i // 2) + 1, p1_label, p1_tag, p2_label, p2_tag, round_minutes * 60, vote_price
                ),
                reply_markup=battle_match_keyboard(mid, p1["user_id"], p1_label, p2["user_id"], p2_label, 0, 0),
            )
            if sent_msg:
                set_battle_match_message(mid, sent_msg.message_id)
                channel_slug = KANAL_2.lstrip("@")
                post_url = f"https://t.me/{channel_slug}/{sent_msg.message_id}" if KANAL_2.startswith("@") else build_channel_url(KANAL_2, KANAL_2_LINK)
            else:
                post_url = build_channel_url(KANAL_2, KANAL_2_LINK)
            for me_p, opp_p in ((p1, p2), (p2, p1)):
                share_msg = quote(
                    f"⚔️ Battle'da qatnashyapman! Menga ovoz berib yuboring (avval {KANAL_2} kanaliga obuna bo'ling) 👇"
                )
                share_url = f"https://t.me/share/url?url={quote(post_url)}&text={share_msg}"
                post_kb = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="⚔️ Ovoz berish postiga o'tish", url=post_url)],
                        [InlineKeyboardButton(text="📤 Tanishlarga yuborish (Ovoz yig'ish)", url=share_url)],
                        [InlineKeyboardButton(text=f"⭐️ +1 Ovoz sotib olish ({vote_price} ⭐️)", callback_data=f"buy_bvote:{mid}:{me_p['user_id']}")],
                    ]
                )
                try:
                    header = (
                        f"🎉 <b>TABRIKLAYMIZ! {round_num}-RAUNDGA O'TDINGIZ!</b>\n"
                        f"😴 <i>Keyingi raund {dur_label} davom etadi — uxlab qolmasligingizni so'rab qolamiz!</i>\n\n"
                        if round_num > 1
                        else f"⚔️ <b>BATTLE {round_num}-RAUND BOSHLANDI!</b>\n\n"
                    )
                    await bot.send_message(
                        chat_id=me_p["user_id"],
                        text=(
                            f"{header}"
                            f"🎯 Sizning raqibingiz: <b>{html.escape(opp_p['full_name'])}</b>\n"
                            f"⏱ Davomiyligi: <b>{dur_label}</b>\n"
                            f"🎁 Sovrin: <b>Eksklyuziv NFT Gift (200,000 so'mlik) 💎</b>\n\n"
                            f"📢 Pastdagi tugma orqali tanishlaringizga yuboring — ular <b>{KANAL_2}</b> ga obuna bo'lib sizga ovoz berishsin!"
                        ),
                        reply_markup=post_kb,
                    )
                except Exception:
                    pass
                await asyncio.sleep(0.05)
        except Exception as e:
            logger.error("Battle post yuborishda xatolik: %s", e)
        await asyncio.sleep(3.1)

    if len(alive) % 2 == 1:
        lucky = alive[-1]
        try:
            await bot.send_message(
                chat_id=KANAL_2,
                text=f"🍀 <b>{html.escape(lucky['full_name'])}</b> juftsiz qolgani uchun keyingi raundga avtomatik o'tdi!",
            )
        except Exception:
            pass
        try:
            await bot.send_message(
                chat_id=lucky["user_id"],
                text=(
                    f"🍀 <b>Omadingiz keldi!</b>\n\n"
                    f"Battle {round_num}-raundida juftsiz qolganingiz uchun "
                    f"keyingi raundga avtomatik o'tdingiz!"
                ),
            )
        except Exception:
            pass

    return True, f"✅ {round_num}-raund {KANAL_2} kanalida boshlandi!"


async def advance_battle_round(bot: Bot, battle: dict) -> str:
    matches = get_battle_round_matches(battle["id"], battle["round_num"])
    round_summary = [f"📊 <b>{battle['round_num']}-RAUND YAKUNLANDI:</b>\n"]
    for m in matches:
        # Raund yakunida ham kanaldan chiqib ketganlar ovozini bekor qilish
        for vid in get_match_voters(m["id"]):
            if not await is_subscribed_to_channel(bot, vid, KANAL_2):
                delete_match_vote(m["id"], vid)

        v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
        if m.get("channel_message_id"):
            try:
                await bot.edit_message_reply_markup(
                    chat_id=KANAL_2,
                    message_id=int(m["channel_message_id"]),
                    reply_markup=battle_match_keyboard(
                        m["id"],
                        m["p1_id"],
                        m["p1_name"],
                        m["p2_id"],
                        m["p2_name"],
                        v1,
                        v2,
                    ),
                )
            except Exception:
                pass

        p1_n = html.escape(m["p1_name"])
        p2_n = html.escape(m["p2_name"])
        if v1 > v2:
            close_battle_match(m["id"], m["p1_id"])
            eliminate_battle_player(battle["id"], m["p2_id"])
            round_summary.append(f"• {p1_n} (<b>{v1}</b>) vs {p2_n} (<b>{v2}</b>) → ❌ {p2_n} chiqib ketdi")
        elif v2 > v1:
            close_battle_match(m["id"], m["p2_id"])
            eliminate_battle_player(battle["id"], m["p1_id"])
            round_summary.append(f"• {p1_n} (<b>{v1}</b>) vs {p2_n} (<b>{v2}</b>) → ❌ {p1_n} chiqib ketdi")
        elif len(matches) > 1:
            # Oddiy raundlarda teng bo'lganlarning IKKALASI HAM keyingi raundga o'tadi!
            close_battle_match(m["id"], 0)
            round_summary.append(f"• {p1_n} (<b>{v1}</b>) vs {p2_n} (<b>{v2}</b>) → 🤝 ikkalasi ham o'tdi")
        else:
            # Finalda (faqat 1 ta juftlik qolganda) teng bo'lsa qur'a bilan hal qilinadi
            winner_id, loser_id = random.choice([(m["p1_id"], m["p2_id"]), (m["p2_id"], m["p1_id"])])
            loser_name = p2_n if winner_id == m["p1_id"] else p1_n
            close_battle_match(m["id"], winner_id)
            eliminate_battle_player(battle["id"], loser_id)
            round_summary.append(f"• {p1_n} (<b>{v1}</b>) vs {p2_n} (<b>{v2}</b>) → ❌ {loser_name} chiqib ketdi")

    try:
        await safe_send_message(bot, chat_id=ADMIN_ID, text="\n".join(round_summary))
    except Exception:
        pass

    round_mins = int(battle.get("round_minutes") or 120)
    _, info = await launch_battle_round(bot, battle["id"], battle["round_num"] + 1, round_mins)
    return info


@router.callback_query(F.data == "admin_battle_launch_round")
async def cb_admin_battle_launch_round(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    battle = get_active_battle()
    if not battle:
        await callback.answer("Faol Battle yo'q.", show_alert=True)
        return
    await callback.answer("Raund boshlanmoqda...")
    round_mins = int(battle.get("round_minutes") or 120)
    _, info = await launch_battle_round(bot, battle["id"], 1, round_mins)
    await bot.send_message(chat_id=ADMIN_ID, text=info, reply_markup=admin_panel_keyboard())


@router.callback_query(F.data == "admin_battle_next_round")
async def cb_admin_battle_next_round(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    battle = get_active_battle()
    if not battle or battle["status"] != "fighting":
        await callback.answer("Faol raund yo'q.", show_alert=True)
        return
    await callback.answer("Natijalar hisoblanmoqda...")
    info = await advance_battle_round(bot, battle)
    await bot.send_message(chat_id=ADMIN_ID, text=info, reply_markup=admin_panel_keyboard())


def get_all_battle_matches(battle_id: int) -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            "SELECT * FROM gift_battle_matches WHERE battle_id = ? ORDER BY round_num ASC, id ASC",
            (battle_id,),
        )


def build_battle_results_report(battle_id: int) -> list[str]:
    matches = get_all_battle_matches(battle_id)
    if not matches:
        return ["📭 Hali Battle janglari natijalari yo'q."]

    chunks: list[str] = []
    lines = ["📋 <b>BATTLE NATIJALARI VA CHIQIB KETGANLAR:</b>\n"]
    current_round = None
    for m in matches:
        if m["round_num"] != current_round:
            current_round = m["round_num"]
            lines.append(f"\n🔹 <b>{current_round}-raund:</b>")
        v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
        p1 = html.escape(m["p1_name"])
        p2 = html.escape(m["p2_name"])
        wid = m.get("winner_id")
        if m.get("is_active"):
            status = "⏳ Davom etmoqda"
        elif wid == 0 or wid is None:
            status = "🤝 Teng (ikkalasi ham o'tdi)"
        elif int(wid) == int(m["p1_id"]):
            status = f"✅ {p1} o'tdi | ❌ {p2} chiqib ketdi"
        else:
            status = f"✅ {p2} o'tdi | ❌ {p1} chiqib ketdi"
        lines.append(f"• {p1} (<b>{v1}</b>) vs {p2} (<b>{v2}</b>) — {status}")
        if len("\n".join(lines)) > 3400:
            chunks.append("\n".join(lines))
            lines = []
    if lines:
        chunks.append("\n".join(lines))
    return chunks


@router.callback_query(F.data.startswith("admin_battle_restart_r:"))
async def cb_admin_battle_restart_round(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return

    target_round = int((callback.data or "admin_battle_restart_r:3").split(":")[1])
    with get_conn() as conn:
        latest = _fetchone(conn, "SELECT * FROM gift_battle_sessions ORDER BY id DESC LIMIT 1")
        if not latest:
            await callback.answer("Battle topilmadi!", show_alert=True)
            return
        bid = int(latest["id"])
        matches = _fetchall(
            conn,
            "SELECT * FROM gift_battle_matches WHERE battle_id = ? AND round_num = ? ORDER BY id ASC",
            (bid, target_round),
        )
        if not matches:
            await callback.answer(f"{target_round}-raund janglari topilmadi!", show_alert=True)
            return

        round_mins = int(latest.get("round_minutes") or 120)
        round_ends = (datetime.now() + timedelta(minutes=round_mins)).isoformat(timespec="seconds")

        # Keyingi raundlar (masalan 4, 5, 6, 7) va ularning ovozlarini tozalash
        later_matches = _fetchall(
            conn,
            "SELECT id FROM gift_battle_matches WHERE battle_id = ? AND round_num > ?",
            (bid, target_round),
        )
        for lm in later_matches:
            _execute(conn, "DELETE FROM gift_battle_votes WHERE match_id = ?", (lm["id"],))
        _execute(conn, "DELETE FROM gift_battle_matches WHERE battle_id = ? AND round_num > ?", (bid, target_round))

        # Oldingi raundlarda (< target_round) mag'lub bo'lganlarni aniqlaymiz
        prior_matches = _fetchall(
            conn,
            "SELECT p1_id, p2_id, winner_id FROM gift_battle_matches WHERE battle_id = ? AND round_num < ?",
            (bid, target_round),
        )
        eliminated_before: set[int] = set()
        for pm in prior_matches:
            wid = pm.get("winner_id")
            if wid and int(wid) > 0:
                loser_id = int(pm["p2_id"]) if int(wid) == int(pm["p1_id"]) else int(pm["p1_id"])
                eliminated_before.add(loser_id)

        all_players = _fetchall(conn, "SELECT * FROM gift_battle_players WHERE battle_id = ?", (bid,))
        for pl in all_players:
            uid = int(pl["user_id"])
            elim_val = 1 if uid in eliminated_before else 0
            _execute(
                conn,
                "UPDATE gift_battle_players SET eliminated = ? WHERE battle_id = ? AND user_id = ?",
                (elim_val, bid, uid),
            )

        paired_ids: set[int] = set()
        for m in matches:
            paired_ids.add(int(m["p1_id"]))
            paired_ids.add(int(m["p2_id"]))
            _execute(conn, "DELETE FROM gift_battle_votes WHERE match_id = ?", (m["id"],))
            _execute(
                conn,
                "UPDATE gift_battle_matches SET bonus_p1 = 0, bonus_p2 = 0, winner_id = NULL, is_active = 1, channel_message_id = NULL WHERE id = ?",
                (m["id"],),
            )
            _execute(
                conn,
                "UPDATE gift_battle_players SET eliminated = 0 WHERE battle_id = ? AND user_id IN (?, ?)",
                (bid, m["p1_id"], m["p2_id"]),
            )
        _execute(
            conn,
            "UPDATE gift_battle_sessions SET status = 'fighting', round_num = ?, round_ends_at = ? WHERE id = ?",
            (target_round, round_ends, bid),
        )
        conn.commit()
        bye_players = [
            pl for pl in all_players
            if int(pl["user_id"]) not in eliminated_before and int(pl["user_id"]) not in paired_ids
        ]

    await callback.answer(f"{target_round}-raund qaytadan boshlanmoqda...")
    hours = round_mins // 60
    dur_label = f"{hours} soat" if hours >= 1 else f"{round_mins} daqiqa"
    vote_price = get_battle_vote_price(bid, target_round)
    players_map = {int(p["user_id"]): p for p in get_battle_players(bid)}

    await safe_send_message(
        bot,
        chat_id=KANAL_2,
        text=(
            f"⚔️ <b>BATTLE {target_round}-RAUND QAYTADAN BOSHLANDI!</b>\n\n"
            f"⏱ Davomiyligi: <b>{dur_label}</b>\n"
            f"📊 Juftliklarga ovoz bering! (Faqat <b>{KANAL_2}</b> obunachilari ovoz bera oladi)"
        ),
    )

    for idx, m in enumerate(matches, start=1):
        p1_info = players_map.get(int(m["p1_id"]), {})
        p2_info = players_map.get(int(m["p2_id"]), {})
        p1_tag = f"@{p1_info['username']}" if p1_info.get("username") else html.escape(m["p1_name"])
        p2_tag = f"@{p2_info['username']}" if p2_info.get("username") else html.escape(m["p2_name"])
        sent_msg = await safe_send_message(
            bot,
            chat_id=KANAL_2,
            text=format_battle_match_text(
                target_round, idx, m["p1_name"], p1_tag, m["p2_name"], p2_tag, round_mins * 60, vote_price
            ),
            reply_markup=battle_match_keyboard(
                m["id"], m["p1_id"], m["p1_name"], m["p2_id"], m["p2_name"], 0, 0
            ),
        )
        if sent_msg:
            set_battle_match_message(m["id"], sent_msg.message_id)
            channel_slug = KANAL_2.lstrip("@")
            post_url = f"https://t.me/{channel_slug}/{sent_msg.message_id}" if KANAL_2.startswith("@") else build_channel_url(KANAL_2, KANAL_2_LINK)
        else:
            post_url = build_channel_url(KANAL_2, KANAL_2_LINK)

        for my_id, opp_name in ((m["p1_id"], m["p2_name"]), (m["p2_id"], m["p1_name"])):
            share_msg = quote(
                f"⚔️ Battle'da qatnashyapman! Menga ovoz berib yuboring (avval {KANAL_2} kanaliga obuna bo'ling) 👇"
            )
            share_url = f"https://t.me/share/url?url={quote(post_url)}&text={share_msg}"
            post_kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="⚔️ Ovoz berish postiga o'tish", url=post_url)],
                    [InlineKeyboardButton(text="📤 Tanishlarga yuborish (Ovoz yig'ish)", url=share_url)],
                    [InlineKeyboardButton(text=f"⭐️ +1 Ovoz sotib olish ({vote_price} ⭐️)", callback_data=f"buy_bvote:{m['id']}:{my_id}")],
                ]
            )
            await safe_send_message(
                bot,
                chat_id=int(my_id),
                text=(
                    f"⚔️ <b>BATTLE {target_round}-RAUND QAYTADAN BOSHLANDI!</b>\n\n"
                    f"🎯 Sizning raqibingiz: <b>{html.escape(opp_name)}</b>\n"
                    f"⏱ Davomiyligi: <b>{dur_label}</b>\n"
                    f"🎁 Sovrin: <b>Eksklyuziv NFT Gift (200,000 so'mlik) 💎</b>\n\n"
                    f"📢 Pastdagi tugma orqali tanishlaringizga yuboring!"
                ),
                reply_markup=post_kb,
            )
            await asyncio.sleep(0.05)
        await asyncio.sleep(3.1)

    for bp in bye_players:
        await safe_send_message(
            bot,
            chat_id=KANAL_2,
            text=f"🍀 <b>{html.escape(bp['full_name'])}</b> juftsiz qolgani uchun keyingi raundga avtomatik o'tadi!",
        )
        await safe_send_message(
            bot,
            chat_id=int(bp["user_id"]),
            text=(
                f"🍀 <b>Omadingiz keldi!</b>\n\n"
                f"Battle {target_round}-raundida juftsiz qolganingiz uchun "
                f"keyingi raundga avtomatik o'tdingiz!"
            ),
        )

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=f"✅ {target_round}-raund ({len(matches)} ta jang) o'sha juftliklar bilan qaytadan boshlandi!",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin_battle_add_bye")
async def cb_admin_battle_add_bye(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_battle_add_player)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "➕ <b>KEYINGI RAUNDGA O'YINCHI QO'SHISH</b>\n\n"
            "Juftsiz qolib avtomatik o'tgan o'yinchining <b>ismi</b>, <code>@username</code> i yoki <code>ID</code> raqamini yuboring (masalan: <code>Asl</code>):",
            reply_markup=cancel_inline_keyboard(),
        )


@router.message(AdminStates.waiting_battle_add_player)
async def process_admin_battle_add_bye(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return
    query = (message.text or "").strip()
    if not query:
        await message.answer("Iltimos, ism, @username yoki ID yuboring.", reply_markup=cancel_inline_keyboard())
        return

    battle = get_active_battle()
    if not battle:
        await state.clear()
        await message.answer("Faol Battle topilmadi.", reply_markup=admin_panel_keyboard())
        return

    bid = int(battle["id"])
    with get_conn() as conn:
        if query.isdigit():
            pl = _fetchone(
                conn,
                "SELECT * FROM gift_battle_players WHERE battle_id = ? AND user_id = ?",
                (bid, int(query)),
            )
        else:
            q_clean = query.lstrip("@").lower()
            pl = _fetchone(
                conn,
                "SELECT * FROM gift_battle_players WHERE battle_id = ? AND (LOWER(username) = ? OR LOWER(full_name) LIKE ?)",
                (bid, q_clean, f"%{q_clean}%"),
            )
        if not pl:
            await message.answer(
                f"❌ «{html.escape(query)}» Battle qatnashchilari orasida topilmadi. Boshqa ism/@username/ID kiriting:",
                reply_markup=cancel_inline_keyboard(),
            )
            return
        _execute(
            conn,
            "UPDATE gift_battle_players SET eliminated = 0 WHERE battle_id = ? AND user_id = ?",
            (bid, pl["user_id"]),
        )
        conn.commit()

    await state.clear()
    await safe_send_message(
        bot,
        chat_id=KANAL_2,
        text=f"🍀 <b>{html.escape(pl['full_name'])}</b> juftsiz qolgani uchun keyingi raundga avtomatik o'tadi!",
    )
    await safe_send_message(
        bot,
        chat_id=int(pl["user_id"]),
        text=(
            f"🍀 <b>Omadingiz keldi!</b>\n\n"
            f"Battle {battle['round_num']}-raundida juftsiz qolganingiz uchun "
            f"keyingi raundga avtomatik o'tdingiz!"
        ),
    )
    await message.answer(
        f"✅ <b>{html.escape(pl['full_name'])}</b> keyingi raundga qo'shildi va {KANAL_2} kanaliga e'lon yuborildi!",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin_battle_history")
async def cb_admin_battle_history(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    with get_conn() as conn:
        latest = _fetchone(conn, "SELECT id FROM gift_battle_sessions ORDER BY id DESC LIMIT 1")
    if not latest:
        await bot.send_message(chat_id=ADMIN_ID, text="📭 Hali Battle bo'lmagan.")
        return
    for chunk in build_battle_results_report(int(latest["id"])):
        await bot.send_message(chat_id=ADMIN_ID, text=chunk)


@router.callback_query(F.data == "admin_battle_repost_missing")
async def cb_admin_battle_repost_missing(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    battle = get_active_battle()
    if not battle or battle["status"] != "fighting":
        await callback.answer("Faol raund yo'q.", show_alert=True)
        return
    await callback.answer("Tekshirilmoqda...")
    matches = get_battle_round_matches(battle["id"], battle["round_num"])
    players_map = {int(p["user_id"]): p for p in get_battle_players(battle["id"])}
    vote_price = get_battle_vote_price(battle["id"], battle["round_num"])
    rem_sec = 3600
    if battle.get("round_ends_at"):
        rem_sec = max(0, int((datetime.fromisoformat(battle["round_ends_at"]) - datetime.now()).total_seconds()))

    posted = 0
    for idx, m in enumerate(matches, start=1):
        if m.get("channel_message_id"):
            continue
        p1_info = players_map.get(int(m["p1_id"]), {})
        p2_info = players_map.get(int(m["p2_id"]), {})
        p1_tag = f"@{p1_info['username']}" if p1_info.get("username") else html.escape(m["p1_name"])
        p2_tag = f"@{p2_info['username']}" if p2_info.get("username") else html.escape(m["p2_name"])
        v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
        sent_msg = await safe_send_message(
            bot,
            chat_id=KANAL_2,
            text=format_battle_match_text(
                battle["round_num"], idx, m["p1_name"], p1_tag, m["p2_name"], p2_tag, rem_sec, vote_price
            ),
            reply_markup=battle_match_keyboard(
                m["id"], m["p1_id"], m["p1_name"], m["p2_id"], m["p2_name"], v1, v2
            ),
        )
        if sent_msg:
            set_battle_match_message(m["id"], sent_msg.message_id)
            posted += 1
        await asyncio.sleep(3.1)

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=f"✅ Tekshirildi: qolib ketgan <b>{posted} ta</b> jang {KANAL_2} ga tashlandi!",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin_battle_finish")
async def cb_admin_battle_finish(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    battle = get_active_battle()
    if battle:
        update_battle_state(battle["id"], "finished", battle["round_num"], None)
    await callback.answer("Battle yakunlandi!", show_alert=True)
    if callback.message:
        await callback.message.edit_text("🛑 Battle yakunlandi.", reply_markup=admin_panel_keyboard())


async def battle_watcher_loop(bot: Bot) -> None:
    # Bir martalik: joriy Battle chiqib ketganlar hisobotini Adminga yuborish
    try:
        with get_conn() as conn:
            sent_flag = _fetchone(conn, "SELECT 1 FROM gift_meta WHERE key = ?", ("sent_battle_elim_report_1",))
            latest = _fetchone(conn, "SELECT id FROM gift_battle_sessions ORDER BY id DESC LIMIT 1")
            if not sent_flag and latest:
                for chunk in build_battle_results_report(int(latest["id"])):
                    await safe_send_message(bot, chat_id=ADMIN_ID, text=chunk)
                _execute(
                    conn,
                    "INSERT INTO gift_meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                    ("sent_battle_elim_report_1", "1"),
                )
                conn.commit()
    except Exception as e:
        logger.warning("Battle report yuborishda xatolik: %s", e)

    tick_counter = 0
    while True:
        try:
            battle = get_active_battle()
            if battle:
                if battle["status"] == "registration":
                    ends = datetime.fromisoformat(battle["reg_ends_at"])
                    if datetime.now() >= ends:
                        round_mins = int(battle.get("round_minutes") or 120)
                        _, info = await launch_battle_round(bot, battle["id"], 1, round_mins)
                        await bot.send_message(chat_id=ADMIN_ID, text=info, reply_markup=admin_panel_keyboard())
                elif battle["status"] == "fighting" and battle.get("round_ends_at"):
                    r_ends = datetime.fromisoformat(battle["round_ends_at"])
                    rem_sec = int((r_ends - datetime.now()).total_seconds())
                    if rem_sec <= 0:
                        info = await advance_battle_round(bot, battle)
                        await bot.send_message(chat_id=ADMIN_ID, text=info, reply_markup=admin_panel_keyboard())
                    elif tick_counter > 0 and tick_counter % 60 == 0:
                        # Har 10 daqiqada har bir o'yinchiga joriy hisob va eslatma yuborish
                        from urllib.parse import quote

                        hrs, rem = divmod(rem_sec, 3600)
                        mins, _ = divmod(rem, 60)
                        channel_slug = KANAL_2.lstrip("@")
                        matches = get_battle_round_matches(battle["id"], battle["round_num"])
                        vote_price = get_battle_vote_price(battle["id"], battle["round_num"])
                        for m in matches:
                            if not m.get("is_active") or not m.get("channel_message_id"):
                                continue
                            v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
                            post_url = (
                                f"https://t.me/{channel_slug}/{m['channel_message_id']}"
                                if KANAL_2.startswith("@")
                                else build_channel_url(KANAL_2, KANAL_2_LINK)
                            )
                            pairs = [
                                (m["p1_id"], m["p2_name"], v1, v2),
                                (m["p2_id"], m["p1_name"], v2, v1),
                            ]
                            for uid, opp_name, my_v, opp_v in pairs:
                                if my_v < opp_v:
                                    status_line = "⚠️ <b>Siz hozir yutqazyapsiz!</b> Tezda tanishlaringizdan ovoz yig'ing!"
                                elif my_v > opp_v:
                                    status_line = "🔥 <b>Siz hozir oldindasiz!</b> Lekin bo'shashmang, raqibingiz yetib olishi mumkin!"
                                else:
                                    status_line = "⚖️ <b>Hisob teng!</b> Hozir hal qiluvchi daqiqalar — ovoz yig'ing!"
                                share_msg = quote(
                                    f"⚔️ Battle'da qatnashyapman! Menga ovoz berib yuboring (avval {KANAL_2} kanaliga obuna bo'ling) 👇"
                                )
                                share_url = f"https://t.me/share/url?url={quote(post_url)}&text={share_msg}"
                                kb = InlineKeyboardMarkup(
                                    inline_keyboard=[
                                        [InlineKeyboardButton(text="⚔️ Ovoz berish postiga o'tish", url=post_url)],
                                        [InlineKeyboardButton(text="📤 Tanishlarga yuborish", url=share_url)],
                                        [InlineKeyboardButton(text=f"⭐️ +1 Ovoz sotib olish ({vote_price} ⭐️)", callback_data=f"buy_bvote:{m['id']}:{uid}")],
                                    ]
                                )
                                try:
                                    await bot.send_message(
                                        chat_id=uid,
                                        text=(
                                            f"📊 <b>BATTLE HISOB ESLATMASI ({battle['round_num']}-raund)</b>\n\n"
                                            f"🎯 Raqibingiz: <b>{html.escape(opp_name)}</b>\n"
                                            f"🗳 Hisob: Siz <b>{my_v}</b> — <b>{opp_v}</b> Raqib\n"
                                            f"⏳ Qolgan vaqt: <b>{hrs:02d} soat {mins:02d} daq</b>\n\n"
                                            f"{status_line}"
                                        ),
                                        reply_markup=kb,
                                    )
                                except Exception:
                                    pass
                                await asyncio.sleep(0.05)

                    if rem_sec > 0 and tick_counter % 12 == 0:
                        # Har 2 daqiqada kanaldagi jang postlari tagidagi teskari sanoqni yangilash
                        players_map = {
                            int(p["user_id"]): p for p in get_battle_players(battle["id"])
                        }
                        matches = get_battle_round_matches(battle["id"], battle["round_num"])
                        vote_price = get_battle_vote_price(battle["id"], battle["round_num"])
                        for idx, m in enumerate(matches, start=1):
                            if not m.get("channel_message_id") or not m.get("is_active"):
                                continue
                            p1_info = players_map.get(int(m["p1_id"]), {})
                            p2_info = players_map.get(int(m["p2_id"]), {})
                            p1_tag = f"@{p1_info['username']}" if p1_info.get("username") else html.escape(m["p1_name"])
                            p2_tag = f"@{p2_info['username']}" if p2_info.get("username") else html.escape(m["p2_name"])
                            v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
                            try:
                                await bot.edit_message_text(
                                    chat_id=KANAL_2,
                                    message_id=int(m["channel_message_id"]),
                                    text=format_battle_match_text(
                                        battle["round_num"],
                                        idx,
                                        m["p1_name"],
                                        p1_tag,
                                        m["p2_name"],
                                        p2_tag,
                                        rem_sec,
                                        vote_price,
                                    ),
                                    reply_markup=battle_match_keyboard(
                                        m["id"],
                                        m["p1_id"],
                                        m["p1_name"],
                                        m["p2_id"],
                                        m["p2_name"],
                                        v1,
                                        v2,
                                    ),
                                )
                            except TelegramRetryAfter as e:
                                await asyncio.sleep(e.retry_after + 1)
                            except Exception:
                                pass
                            await asyncio.sleep(1.5)
        except Exception as e:
            logger.error("Battle watcher xatosi: %s", e)
        tick_counter += 1
        await asyncio.sleep(10)


@router.callback_query(F.data == "admin_grant_ticket")
async def cb_admin_grant_ticket(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_ticket_target)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "🎟 <b>FOYDALANUVCHIGA BILET BERISH</b>\n\n"
            "Bilet bermoqchi bo'lgan foydalanuvchining <code>@username</code> ini yoki <code>ID</code> raqamini yuboring (masalan: <code>@oybekvcc</code>):",
            reply_markup=cancel_inline_keyboard(),
        )


@router.message(AdminStates.waiting_ticket_target)
async def process_admin_grant_ticket(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Iltimos, @username yoki ID raqam yuboring.", reply_markup=cancel_inline_keyboard())
        return
    await state.clear()
    ok, info, uid, ticket_id = grant_ticket_to_user(text)
    await message.answer(info, reply_markup=admin_panel_keyboard())
    if ok and uid and ticket_id:
        try:
            await bot.send_message(
                chat_id=uid,
                text=f"🎉 <b>Sizga admin tomonidan bonus bilet (#{ticket_id}) berildi!</b>",
            )
        except Exception:
            pass


# --- 1. Rassilka (Broadcast) ---
@router.callback_query(F.data == "admin_broadcast")
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_broadcast)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "📢 <b>BARCHA FOYDALANUVCHILARGA XABAR YUBORISH</b>\n\n"
            "Yubormoqchi bo'lgan <b>matn</b> yoki <b>rasmli xabaringizni</b> shu yerga yuboring:",
            reply_markup=cancel_inline_keyboard(),
        )


@router.message(AdminStates.waiting_broadcast)
async def process_broadcast(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return

    await state.clear()
    user_ids = get_all_user_ids()
    if not user_ids:
        await message.answer("📭 Bazada hali foydalanuvchilar yo'q.")
        return

    status_msg = await message.answer(
        f"⏳ Xabar yuborilmoqda... (Jami: {len(user_ids)} ta foydalanuvchi)"
    )

    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.copy_message(
                chat_id=uid,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status_msg.edit_text(
        "✅ <b>Rassilka yakunlandi!</b>\n\n"
        f"📤 Yuborildi: <b>{sent} ta</b>\n"
        f"❌ Yuborilmadi (botni bloklagan): <b>{failed} ta</b>"
    )


# --- 2. G'oliblarni aniqlash ---
@router.callback_query(F.data == "admin_pick_winners")
async def cb_admin_pick_winners(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return

    _, qualified_cnt, _ = get_stats()
    if qualified_cnt == 0:
        await callback.answer("Hali shartni bajargan (2+ do'st) qatnashchilar yo'q!", show_alert=True)
        return

    await state.set_state(AdminStates.waiting_winner_count)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "🏆 <b>G'OLIBLARNI ANIQLASH</b>\n\n"
            f"Bazada shartni bajargan <b>{qualified_cnt} nafar</b> ishtirokchi bor.\n"
            "Nechta tasodifiy (Random) g'olib aniqlaylik? Raqam kiriting (masalan: <code>3</code>):",
            reply_markup=cancel_inline_keyboard(),
        )


@router.message(AdminStates.waiting_winner_count)
async def process_winner_count(message: Message, state: FSMContext) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return

    text = (message.text or "").strip()
    if not text.isdigit() or int(text) <= 0:
        await message.answer(
            "❗️ Iltimos, 0 dan katta butun son kiriting (masalan: <code>3</code>):",
            reply_markup=cancel_inline_keyboard(),
        )
        return

    count = int(text)
    await state.clear()
    winners = draw_random_winners(count)

    if not winners:
        await message.answer("📭 G'olib tanlash uchun biletlar topilmadi.")
        return

    lines = ["🏆 <b>TANLOV G'OLIBLARI ANIQLANDI!</b>\n"]
    for idx, w in enumerate(winners, start=1):
        uname = f"@{w['username']}" if w["username"] else "username yo'q"
        name = html.escape(w["full_name"])
        lines.append(
            f"{idx}. <b>{name}</b> ({uname})\n"
            f"   🆔 ID: <code>{w['user_id']}</code> | 🎟 Bilet: <b>#{w['ticket_id']}</b>"
        )

    if len(winners) < count:
        lines.append(
            f"\nℹ️ Bazada jami {len(winners)} nafar noyob qatnashchi bo'lgani uchun barchasi tanlandi."
        )

    await message.answer("\n".join(lines), reply_markup=admin_panel_keyboard())


# --- 3. Tanlovni qayta boshlash (Bazani tozalash) ---
@router.callback_query(F.data == "admin_reset_confirm")
async def cb_admin_reset_confirm(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "⚠️ <b>DIQQAT!</b>\n\n"
            "Haqiqatan ham barcha ishtirokchilar, biletlar va referal ma'lumotlarini "
            "tozalab, tanlovni noldan boshlamoqchimisiz?\n"
            "<i>Bu amalni ortga qaytarib bo'lmaydi!</i>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✅ Ha, hammasini tozalash",
                            callback_data="admin_reset_execute",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text="❌ Yo'q, bekor qilish",
                            callback_data="admin_cancel",
                        )
                    ],
                ]
            ),
        )


@router.callback_query(F.data == "admin_reset_execute")
async def cb_admin_reset_execute(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    reset_giveaway_db()
    await callback.answer("Baza tozalandi!", show_alert=True)
    if callback.message:
        await callback.message.edit_text(
            "🔄 <b>Tanlov bazasi to'liq tozalandi!</b>\n"
            "Endi yangi tanlovni noldan boshlashingiz mumkin.",
            reply_markup=admin_panel_keyboard(),
        )


@router.callback_query(F.data == "admin_battle_buy_list")
async def cb_admin_battle_buy_list(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    battle = get_active_battle()
    if not battle or battle["status"] != "fighting":
        await callback.answer("Faol raund yo'q.", show_alert=True)
        return
    matches = get_battle_round_matches(battle["id"], battle["round_num"])
    rows = []
    for m in matches:
        if not m.get("is_active"):
            continue
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"⭐️ {m['p1_name'][:15]} (15⭐️)",
                    callback_data=f"admin_bvote_pick:{m['id']}:{m['p1_id']}",
                ),
                InlineKeyboardButton(
                    text=f"⭐️ {m['p2_name'][:15]} (15⭐️)",
                    callback_data=f"admin_bvote_pick:{m['id']}:{m['p2_id']}",
                ),
            ]
        )
    rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_battle_menu")])
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            "⭐️ <b>ADMIN: O'YINCHIGA OVOZ SOTIB OLISH (15 ⭐️ / ovoz)</b>\n\n"
            "Qaysi o'yinchiga ovoz qo'shmoqchisiz? Tanlang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )


@router.callback_query(F.data.startswith("admin_bvote_pick:"))
async def cb_admin_bvote_pick(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    parts = (callback.data or "").split(":")
    if len(parts) != 3:
        return
    match_id = int(parts[1])
    target_id = int(parts[2])
    match = get_battle_match(match_id)
    if not match or not match["is_active"]:
        await callback.answer("⏳ Bu raund allaqachon yakunlangan!", show_alert=True)
        return
    target_name = match["p1_name"] if int(match["p1_id"]) == target_id else match["p2_name"]
    await state.set_state(AdminStates.waiting_battle_vote_qty)
    await state.update_data(match_id=match_id, target_id=target_id, target_name=target_name)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            f"⭐️ <b>{html.escape(target_name)}</b> uchun nechta ovoz sotib olmoqchisiz?\n\n"
            f"💰 Narxi: <b>1 ta ovoz = 15 ⭐️ Stars</b>\n"
            f"Raqam kiriting (masalan: <code>5</code> → 75 ⭐️):",
            reply_markup=cancel_inline_keyboard(),
        )


@router.message(AdminStates.waiting_battle_vote_qty)
async def process_admin_battle_vote_qty(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.from_user or message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").strip()
    if not text.isdigit() or int(text) <= 0:
        await message.answer("❗️ Iltimos, 0 dan katta butun son kiriting (masalan: <code>5</code>):", reply_markup=cancel_inline_keyboard())
        return
    qty = int(text)
    data = await state.get_data()
    await state.clear()
    match_id = int(data["match_id"])
    target_id = int(data["target_id"])
    target_name = str(data["target_name"])
    vote_price = get_battle_vote_price(0, 0)
    total_stars = qty * vote_price
    await bot.send_invoice(
        chat_id=ADMIN_ID,
        title=f"⚔️ {target_name[:18]} ga +{qty} Ovoz",
        description=f"{target_name} ga +{qty} ta ovoz qo'shish ({qty} × {vote_price} = {total_stars} Telegram Stars)",
        payload=f"bvote_buy:{match_id}:{target_id}:{qty}",
        currency="XTR",
        prices=[LabeledPrice(label=f"+{qty} Battle Ovoz", amount=total_stars)],
    )


@router.callback_query(F.data.startswith("buy_bvote:"))
async def cb_buy_battle_vote(callback: CallbackQuery, bot: Bot) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) != 3:
        return
    match_id = int(parts[1])
    target_id = int(parts[2])
    if callback.from_user.id != ADMIN_ID and target_id != callback.from_user.id:
        await callback.answer("❌ Siz faqat o'zingizga ovoz sotib ola olasiz!", show_alert=True)
        return
    match = get_battle_match(match_id)
    if not match or not match["is_active"]:
        await callback.answer("⏳ Bu raund allaqachon yakunlangan!", show_alert=True)
        return

    await callback.answer()
    vote_price = get_battle_vote_price(match["battle_id"], match["round_num"])
    target_name = match["p1_name"] if int(match["p1_id"]) == target_id else match["p2_name"]
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"⚔️ {target_name[:20]} ga +1 Ovoz",
        description=f"Battle jangida {target_name} ga +1 qo'shimcha ovoz qo'shish ({vote_price} Telegram Stars)",
        payload=f"bvote_buy:{match_id}:{target_id}",
        currency="XTR",
        prices=[LabeledPrice(label="+1 Battle Ovoz", amount=vote_price)],
    )


@router.pre_checkout_query()
async def on_wheel_pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_wheel_successful_payment(message: Message, bot: Bot) -> None:
    sp = message.successful_payment
    if not sp:
        return
    payload = sp.invoice_payload
    if payload.startswith("bvote_buy:"):
        parts = payload.split(":")
        if len(parts) in (3, 4):
            match_id = int(parts[1])
            target_id = int(parts[2])
            qty = int(parts[3]) if len(parts) == 4 else 1
            if add_paid_battle_vote(match_id, target_id, qty):
                m = get_battle_match(match_id)
                if m and m.get("channel_message_id"):
                    v1, v2 = get_match_vote_counts(m["id"], m["p1_id"], m["p2_id"])
                    try:
                        await bot.edit_message_reply_markup(
                            chat_id=KANAL_2,
                            message_id=int(m["channel_message_id"]),
                            reply_markup=battle_match_keyboard(
                                m["id"],
                                m["p1_id"],
                                m["p1_name"],
                                m["p2_id"],
                                m["p2_name"],
                                v1,
                                v2,
                            ),
                        )
                    except Exception:
                        pass
                await message.answer(f"✅ <b>To'lov qabul qilindi!</b> Battle hisobiga <b>+{qty} ta ovoz</b> qo'shildi! ⭐️")
        return

    with get_conn() as conn:
        _execute(
            conn,
            "UPDATE gift_wheel_payments SET paid = 1 WHERE payment_id = ?",
            (payload,),
        )
        conn.commit()


# ==============================================================================
# ⏰ HAR 5 SOATDA ESLATMA YUBORISH
# ==============================================================================
async def reminder_loop(bot: Bot) -> None:
    bot_info = await bot.get_me()
    while True:
        try:
            due_users = get_users_needing_reminder()
            for u in due_users:
                uid = u["user_id"]
                refs = u["ref_count"]
                qoldi = max(0, 2 - refs)
                ref_link = f"https://t.me/{bot_info.username}?start={uid}"
                try:
                    await bot.send_message(
                        chat_id=uid,
                        text=(
                            f"⏰ <b>Eslatma, {html.escape(u['full_name'])}!</b>\n\n"
                            f"Siz hali tanlov shartini to'liq bajarmadingiz "
                            f"(<b>{refs} / 2</b> do'st taklif qilingan).\n"
                            f"❗️ <b>2 ta do'st taklif qilmaguningizcha tanlovga kiritilmaysiz.</b>\n\n"
                            f"🎟 Bilet olish va tanlovda qatnashish uchun yana <b>{qoldi} ta do'stingizga</b> "
                            f"shaxsiy havolangizni yuboring:\n\n"
                            f"🔗 <code>{ref_link}</code>"
                        ),
                        reply_markup=share_referral_keyboard(ref_link),
                    )
                except Exception as e:
                    logger.warning("Eslatma yuborilmadi (%s): %s", uid, e)
                finally:
                    mark_user_reminded(uid)
                await asyncio.sleep(0.05)
        except Exception as e:
            logger.error("Reminder loop xatosi: %s", e)

        await asyncio.sleep(300)


# ==============================================================================
# 🏁 BOTNI ISHGA TUSHIRISH
# ==============================================================================
async def main() -> None:
    init_db()
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    logger.info("Bot ishga tushmoqda...")
    await bot.delete_webhook(drop_pending_updates=True)
    reminder_task = asyncio.create_task(reminder_loop(bot))
    sprint_task = asyncio.create_task(sprint_watcher_loop(bot))
    battle_task = asyncio.create_task(battle_watcher_loop(bot))
    try:
        await dp.start_polling(bot)
    finally:
        reminder_task.cancel()
        sprint_task.cancel()
        battle_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())

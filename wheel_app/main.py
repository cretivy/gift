import asyncio
import hashlib
import hmac
import json
import logging
import os
import random
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl

try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    psycopg2 = None

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ==============================================================================
# ⚙️ SOZLAMALAR
# ==============================================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "BOT_TOKEN_SHU_YERGA")
ADMIN_ID = int(os.getenv("ADMIN_ID", "5021541734"))
KANAL_1 = os.getenv("KANAL_1", "@satcrack")
KANAL_2 = os.getenv("KANAL_2", "@starsnft1market")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://gift-bot-proxy.abdullayevakobir-1234.workers.dev")
DB_PATH = os.getenv("WHEEL_DB_PATH", "wheel_game.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
DISABLE_POLLING = os.getenv("DISABLE_POLLING", "0") == "1"
WHEEL_ADMIN_ONLY = os.getenv("WHEEL_ADMIN_ONLY", "1") == "1"

LOSE_SECTORS = [1]
# ==============================================================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
tg_router = Router()
dp.include_router(tg_router)

BOT_USERNAME_CACHE: Optional[str] = None


# ==============================================================================
# 🗄 BAZA (PostgreSQL yoki SQLite)
# ==============================================================================
USE_PG = bool(DATABASE_URL and psycopg2 is not None)


def get_conn() -> Any:
    if USE_PG:
        return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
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
                CREATE TABLE IF NOT EXISTS gift_wheel_users (
                    user_id BIGINT PRIMARY KEY,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    coins INTEGER NOT NULL DEFAULT 0,
                    stars INTEGER NOT NULL DEFAULT 0,
                    referred_by BIGINT,
                    ref_rewarded INTEGER NOT NULL DEFAULT 0,
                    joined_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_wheel_history (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    title TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_wheel_payments (
                    payment_id TEXT PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    paid INTEGER NOT NULL DEFAULT 0,
                    used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """,
            )
        else:
            _execute(conn, "PRAGMA journal_mode=WAL;")
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_wheel_users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    coins INTEGER NOT NULL DEFAULT 0,
                    stars INTEGER NOT NULL DEFAULT 0,
                    referred_by INTEGER,
                    ref_rewarded INTEGER NOT NULL DEFAULT 0,
                    joined_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_wheel_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS gift_wheel_payments (
                    payment_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    paid INTEGER NOT NULL DEFAULT 0,
                    used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """,
            )
        conn.commit()


def ensure_user(
    user_id: int,
    full_name: str,
    username: Optional[str] = None,
    referrer_id: Optional[int] = None,
) -> dict:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        row = _fetchone(conn, "SELECT * FROM gift_wheel_users WHERE user_id = ?", (user_id,))
        if row:
            _execute(
                conn,
                "UPDATE gift_wheel_users SET full_name = ?, username = COALESCE(?, username) WHERE user_id = ?",
                (full_name, username, user_id),
            )
            conn.commit()
            return _fetchone(conn, "SELECT * FROM gift_wheel_users WHERE user_id = ?", (user_id,))

        valid_ref = None
        if referrer_id and referrer_id != user_id:
            if _fetchone(conn, "SELECT 1 FROM gift_wheel_users WHERE user_id = ?", (referrer_id,)):
                valid_ref = referrer_id

        _execute(
            conn,
            """
            INSERT INTO gift_wheel_users (user_id, username, full_name, coins, stars, referred_by, ref_rewarded, joined_at)
            VALUES (?, ?, ?, 1, 0, ?, 0, ?)
            """,
            (user_id, username, full_name, valid_ref, now),
        )
        add_history(conn, user_id, "🎁 Start bonusi", "+1 ✨ LMS")
        conn.commit()
        return _fetchone(conn, "SELECT * FROM gift_wheel_users WHERE user_id = ?", (user_id,))


def add_history(conn: Any, user_id: int, title: str, amount: str) -> None:
    _execute(
        conn,
        "INSERT INTO gift_wheel_history (user_id, title, amount, created_at) VALUES (?, ?, ?, ?)",
        (user_id, title, amount, datetime.now().isoformat(timespec="seconds")),
    )


def get_history(user_id: int, limit: int = 15) -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            "SELECT title, amount, created_at FROM gift_wheel_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )


def get_friends(user_id: int) -> list[dict]:
    with get_conn() as conn:
        return _fetchall(
            conn,
            "SELECT user_id, full_name, username FROM gift_wheel_users WHERE referred_by = ? AND ref_rewarded = 1 ORDER BY joined_at DESC",
            (user_id,),
        )


def reward_referrer_if_needed(user_id: int) -> Optional[int]:
    with get_conn() as conn:
        u = _fetchone(
            conn,
            "SELECT referred_by, ref_rewarded, full_name FROM gift_wheel_users WHERE user_id = ?",
            (user_id,),
        )
        if not u or not u["referred_by"] or u["ref_rewarded"]:
            return None
        ref_id = int(u["referred_by"])
        _execute(conn, "UPDATE gift_wheel_users SET ref_rewarded = 1 WHERE user_id = ?", (user_id,))
        _execute(conn, "UPDATE gift_wheel_users SET coins = coins + 2 WHERE user_id = ?", (ref_id,))
        add_history(conn, ref_id, f"👥 Do'st ({u['full_name']})", "+2 ✨ LMS")
        conn.commit()
        return ref_id


# ==============================================================================
# 🔐 TELEGRAM INITDATA VA OBUNA TEKSHIRUVI
# ==============================================================================
def verify_telegram_init_data(init_data: str) -> dict:
    if not init_data:
        raise HTTPException(status_code=401, detail="Telegram WebApp orqali kiring")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="InitData hash topilmadi")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(status_code=401, detail="Noto'g'ri Telegram imzosi")

    user_json = parsed.get("user")
    if not user_json:
        raise HTTPException(status_code=401, detail="Foydalanuvchi topilmadi")
    tg_user = json.loads(user_json)
    if WHEEL_ADMIN_ONLY and int(tg_user["id"]) != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Mini App hozircha faqat admin uchun ochiq!")
    return tg_user


async def is_user_subscribed(user_id: int) -> bool:
    allowed = {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
    for channel in (KANAL_1, KANAL_2):
        try:
            member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
            if member.status not in allowed:
                return False
        except (TelegramBadRequest, TelegramForbiddenError):
            return False
    return True


def channel_url(ch: str) -> str:
    return f"https://t.me/{ch.lstrip('@')}" if ch.startswith("@") else "https://t.me/"


async def get_bot_username() -> str:
    global BOT_USERNAME_CACHE
    if not BOT_USERNAME_CACHE:
        me = await bot.get_me()
        BOT_USERNAME_CACHE = me.username or ""
    return BOT_USERNAME_CACHE


# ==============================================================================
# 🤖 AIOGRAM HANDLERLARI
# ==============================================================================
@tg_router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject) -> None:
    user = message.from_user
    if not user:
        return
    ref_id = int(command.args) if command.args and command.args.isdigit() else None
    ensure_user(user.id, user.full_name, user.username, referrer_id=ref_id)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎡 Omad Charxpalagini ochish",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ]
        ]
    )
    await message.answer(
        f"👋 <b>Assalomu alaykum, {user.full_name}!</b>\n\n"
        "🎡 <b>Omad Charxpalagi</b> o'yiniga xush kelibsiz!\n"
        "Do'stlaringizni taklif qilib <b>🪙 Coin</b> yig'ing yoki <b>⭐️ Stars</b> bilan aylantirib sovrin yuting!\n\n"
        "👇 O'yinni boshlash uchun tugmani bosing:",
        reply_markup=kb,
    )


@tg_router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


@tg_router.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    sp = message.successful_payment
    if not sp:
        return
    payload = sp.invoice_payload
    with get_conn() as conn:
        _execute(conn, "UPDATE gift_wheel_payments SET paid = 1 WHERE payment_id = ?", (payload,))
        conn.commit()


# ==============================================================================
# 🌐 FASTAPI ENDPOINTLAR
# ==============================================================================
@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    polling_task = None if DISABLE_POLLING else asyncio.create_task(dp.start_polling(bot, handle_signals=False))
    try:
        yield
    finally:
        if polling_task:
            polling_task.cancel()
        await bot.session.close()


app = FastAPI(title="Omad Charxpalagi Mini App", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/me")
async def api_me(
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])
    full_name = " ".join(filter(None, [tg_user.get("first_name"), tg_user.get("last_name")])) or "Foydalanuvchi"
    user = ensure_user(uid, full_name, tg_user.get("username"))

    subscribed = await is_user_subscribed(uid)
    if subscribed:
        ref_id = reward_referrer_if_needed(uid)
        if ref_id:
            try:
                await bot.send_message(
                    chat_id=ref_id,
                    text=f"🥳 <b>{full_name}</b> kanallarga obuna bo'ldi! Sizga <b>+2 ✨ Lumis (LMS)</b> berildi.",
                )
            except Exception:
                pass
        user = ensure_user(uid, full_name, tg_user.get("username"))

    bot_uname = await get_bot_username()
    is_admin = uid == ADMIN_ID
    return {
        "user_id": uid,
        "is_admin": is_admin,
        "coins": 999999 if is_admin else user["coins"],
        "stars": user["stars"],
        "subscribed": subscribed,
        "ref_link": f"https://t.me/{bot_uname}?start={uid}",
        "friends": get_friends(uid),
        "history": get_history(uid),
        "channels": [
            {"title": KANAL_1, "url": channel_url(KANAL_1)},
            {"title": KANAL_2, "url": channel_url(KANAL_2)},
        ],
    }


def _run_fair_spin(user_id: int, cost_label: str, is_paid: bool = False) -> tuple[int, int, int]:
    """Natija faqat serverda hisoblanadi."""
    r = random.random()
    won_stars = 0
    won_coins = 0

    if is_paid:
        # 3 Stars pullik aylantirish
        if r < 0.005:
            won_stars, sector_index = 50, 0
        elif r < 0.020:
            won_stars, sector_index = 25, 4
        elif r < 0.060:
            won_stars, sector_index = 15, 2
        elif r < 0.180:
            won_stars, sector_index = 5, 3
        elif r < 0.330:
            won_stars, sector_index = 2, 7
        elif r < 0.450:
            won_coins, sector_index = 2, 5
        elif r < 0.700:
            won_coins, sector_index = 1, 6
        else:
            sector_index = 1
    else:
        # 1 LMS bepul aylantirish: ~25 ta do'st chaqirganda o'rtacha 10+ Stars yig'iladi
        if r < 0.0005:
            won_stars, sector_index = 50, 0
        elif r < 0.0020:
            won_stars, sector_index = 25, 4
        elif r < 0.0060:
            won_stars, sector_index = 15, 2
        elif r < 0.0180:
            won_stars, sector_index = 5, 3
        elif r < 0.0750:
            won_stars, sector_index = 2, 7
        elif r < 0.1450:
            won_coins, sector_index = 2, 5
        elif r < 0.4200:
            won_coins, sector_index = 1, 6
        else:
            sector_index = 1

    with get_conn() as conn:
        if won_stars > 0:
            _execute(conn, "UPDATE gift_wheel_users SET stars = stars + ? WHERE user_id = ?", (won_stars, user_id))
            add_history(conn, user_id, f"🎡 Yutuq ({cost_label})", f"+{won_stars} ⭐️")
        elif won_coins > 0:
            _execute(conn, "UPDATE gift_wheel_users SET coins = coins + ? WHERE user_id = ?", (won_coins, user_id))
            add_history(conn, user_id, f"🎡 Bonus ({cost_label})", f"+{won_coins} ✨ LMS")
        else:
            add_history(conn, user_id, f"🎡 Aylantirish ({cost_label})", "Bo'sh")
        conn.commit()
    return sector_index, won_stars, won_coins


@app.post("/api/spin/coin")
async def api_spin_coin(
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])

    is_admin = uid == ADMIN_ID
    if not is_admin:
        if not await is_user_subscribed(uid):
            raise HTTPException(status_code=403, detail="Avval kanallarga obuna bo'ling!")

        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                _q("UPDATE gift_wheel_users SET coins = coins - 1 WHERE user_id = ? AND coins >= 1"),
                (uid,),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise HTTPException(status_code=400, detail="Lumis (LMS) yetarli emas! Kamida 1 ✨ kerak.")

    sector_index, won_stars, won_coins = _run_fair_spin(uid, "1 LMS", is_paid=False)
    with get_conn() as conn:
        u = _fetchone(conn, "SELECT coins, stars FROM gift_wheel_users WHERE user_id = ?", (uid,))
    return {
        "sector_index": sector_index,
        "won_stars": won_stars,
        "won_coins": won_coins,
        "coins": 999999 if is_admin else u["coins"],
        "stars": u["stars"],
        "history": get_history(uid),
    }


@app.post("/api/spin/stars-invoice")
async def api_create_stars_invoice(
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])
    payment_id = f"spin_{uid}_{uuid.uuid4().hex[:12]}"

    with get_conn() as conn:
        _execute(
            conn,
            "INSERT INTO gift_wheel_payments (payment_id, user_id, paid, used, created_at) VALUES (?, ?, 0, 0, ?)",
            (payment_id, uid, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()

    invoice_url = await bot.create_invoice_link(
        title="🎡 Omad Charxpalagi",
        description="Charxpalakni 1 marta aylantirish (3 Telegram Stars)",
        payload=payment_id,
        currency="XTR",
        prices=[LabeledPrice(label="Aylantirish", amount=3)],
    )
    return {"invoice_url": invoice_url, "payment_id": payment_id}


class PaidSpinRequest(BaseModel):
    payment_id: str


@app.post("/api/spin/stars-execute")
async def api_spin_stars_execute(
    body: PaidSpinRequest,
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])

    # Successful payment update webhook/polling orqali kelishini qisqa kutish
    for _ in range(10):
        with get_conn() as conn:
            row = _fetchone(
                conn,
                "SELECT paid, used FROM gift_wheel_payments WHERE payment_id = ? AND user_id = ?",
                (body.payment_id, uid),
            )
            if row and row["paid"] and not row["used"]:
                _execute(
                    conn,
                    "UPDATE gift_wheel_payments SET used = 1 WHERE payment_id = ?",
                    (body.payment_id,),
                )
                conn.commit()
                break
        await asyncio.sleep(0.4)
    else:
        raise HTTPException(status_code=400, detail="To'lov hali tasdiqlanmadi.")

    sector_index, won_stars, won_coins = _run_fair_spin(uid, "3 Stars", is_paid=True)
    with get_conn() as conn:
        u = _fetchone(conn, "SELECT coins, stars FROM gift_wheel_users WHERE user_id = ?", (uid,))
    return {
        "sector_index": sector_index,
        "won_stars": won_stars,
        "won_coins": won_coins,
        "coins": u["coins"],
        "stars": u["stars"],
        "history": get_history(uid),
    }


class MarketBuyRequest(BaseModel):
    item_id: str


MARKET_CATALOG = {
    "bear_15": {"name": "🧸 Ayiqcha Gift", "stars": 10, "lms": 15, "coins_reward": 0},
    "heart_15": {"name": "💝 Yurakcha Gift", "stars": 10, "lms": 15, "coins_reward": 0},
    "rose_25": {"name": "🌹 Atirgul Gift", "stars": 18, "lms": 20, "coins_reward": 0},
    "cake_50": {"name": "🎂 Tort Gift", "stars": 38, "lms": 30, "coins_reward": 0},
    "bouquet_50": {"name": "💐 Guldasta Gift", "stars": 38, "lms": 30, "coins_reward": 0},
    "diamond_100": {"name": "💎 Olmos Gift", "stars": 80, "lms": 50, "coins_reward": 0},
    "coins_pack": {"name": "✨ +3 Lumis (LMS)", "stars": 5, "lms": 0, "coins_reward": 3},
}


@app.post("/api/market/buy")
async def api_market_buy(
    body: MarketBuyRequest,
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])
    item = MARKET_CATALOG.get(body.item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Mahsulot topilmadi")

    price_stars = item["stars"]
    price_lms = item["lms"]
    coins_reward = item["coins_reward"]

    is_admin = uid == ADMIN_ID
    effective_lms = 0 if is_admin else price_lms

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            _q(
                "UPDATE gift_wheel_users SET stars = stars - ?, coins = coins - ? "
                "WHERE user_id = ? AND stars >= ? AND coins >= ?"
            ),
            (price_stars, effective_lms, uid, price_stars, effective_lms),
        )
        if cur.rowcount == 0:
            raise HTTPException(
                status_code=400,
                detail=f"Balans yetarli emas! ({price_stars} ⭐️ + {price_lms} ✨ LMS kerak)",
            )
        if coins_reward > 0:
            _execute(conn, "UPDATE gift_wheel_users SET coins = coins + ? WHERE user_id = ?", (coins_reward, uid))
        cost_str = f"-{price_stars} ⭐️" + (f" -{price_lms} LMS" if price_lms else "")
        add_history(conn, uid, f"🛍 Market: {item['name']}", cost_str)
        u = _fetchone(conn, "SELECT full_name, username, coins, stars FROM gift_wheel_users WHERE user_id = ?", (uid,))
        conn.commit()

    if coins_reward > 0:
        msg = f"✅ {item['name']} xarid qilindi!"
    else:
        msg = f"✅ {item['name']} buyurtmasi qabul qilindi! Admin tez orada yuboradi."
        uname = f"@{u['username']}" if u.get("username") else "username yo'q"
        try:
            await bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    "🛍 <b>MARKETDAN YANGI BUYURTMA!</b>\n\n"
                    f"🎁 Mahsulot: <b>{item['name']}</b> ({price_stars} ⭐️ + {price_lms} ✨ LMS)\n"
                    f"👤 Foydalanuvchi: <b>{u['full_name']}</b> ({uname})\n"
                    f"🆔 ID: <code>{uid}</code>"
                ),
            )
        except Exception as e:
            logger.error("Market buyurtma xabari yuborilmadi: %s", e)

    return {
        "coins": 999999 if is_admin else u["coins"],
        "stars": u["stars"],
        "history": get_history(uid),
        "message": msg,
    }


@app.post("/api/withdraw")
async def api_withdraw(
    x_telegram_init_data: str = Header(default=""),
    init_data: str = Query(default=""),
):
    tg_user = verify_telegram_init_data(x_telegram_init_data or init_data)
    uid = int(tg_user["id"])

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            _q("UPDATE gift_wheel_users SET stars = stars - 10 WHERE user_id = ? AND stars >= 10"),
            (uid,),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=400, detail="Minimal yechib olish 10 ⭐️ Stars!")
        add_history(conn, uid, "💸 Yechib olish arizasi", "-10 ⭐️")
        u = _fetchone(conn, "SELECT full_name, username, stars FROM gift_wheel_users WHERE user_id = ?", (uid,))
        conn.commit()

    uname = f"@{u['username']}" if u["username"] else "username yo'q"
    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "💸 <b>YANGI STARS YECHIB OLISH ARIZASI!</b>\n\n"
                f"👤 Foydalanuvchi: <b>{u['full_name']}</b> ({uname})\n"
                f"🆔 ID: <code>{uid}</code>\n"
                f"⭐️ Miqdor: <b>10 Telegram Stars</b>"
            ),
        )
    except Exception as e:
        logger.error("Adminga ariza yuborilmadi: %s", e)

    return {"stars": u["stars"], "history": get_history(uid)}

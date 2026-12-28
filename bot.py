"""
🇦🇿 TİKTOK SANDIQ AZ — Bot
===========================
KEY sistemi (TSAZ-XXXXXX), FREE + VIP, iki mənbə, çoxformat dəstəyi
"""

import asyncio
import html
import json
import logging
import os
import random
import re
import sqlite3
import string
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telegram import Bot, InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ChatMemberHandler,
    ContextTypes, MessageHandler, filters,
)

# ---------------------------------------------------------------- Log
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("sandiq")


# ---------------------------------------------------------------- Ayarlar
def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        log.error("Environment dəyişəni yoxdur: %s", name)
        sys.exit(1)
    return value


def parse_chat(value: str):
    value = value.strip()
    try:
        return int(value)
    except ValueError:
        return value


API_ID = int(require_env("API_ID"))
API_HASH = require_env("API_HASH")
SESSION_STRING = require_env("SESSION_STRING")
BOT_TOKEN = require_env("BOT_TOKEN")

SOURCE = parse_chat(require_env("SOURCE_CHAT_ID"))
EXTRA_SOURCE = parse_chat(os.getenv("EXTRA_SOURCE_ID", "0") or "0")
VIP_SOURCE = parse_chat(os.getenv("VIP_SOURCE_CHAT_ID", "0") or "0")
VIP_TARGET = parse_chat(os.getenv("VIP_TARGET_CHAT_ID", "0") or "0")
FREE_TARGET = parse_chat(os.getenv("FREE_TARGET_CHAT_ID", "0") or "0")

ADMIN_ID = int(require_env("ADMIN_ID"))
BOT_USERNAME = os.getenv("BOT_USERNAME", "TikTokSandiqAzBot").strip().lstrip("@")
SUPPORT_BOT = os.getenv("SUPPORT_BOT", "TikTokSandiqAzSupportBot").strip().lstrip("@")
OFFICIAL_CHANNEL_URL = os.getenv("OFFICIAL_CHANNEL_URL", "https://t.me/TikTokSandiqAz").strip()
OFFICIAL_CHANNEL_CHAT = "@" + OFFICIAL_CHANNEL_URL.rstrip("/").split("/")[-1]
FREE_GROUP_URL = os.getenv("FREE_GROUP_URL", "https://t.me/TikTokSandiqAzFree").strip()
REQUIRE_SUB = os.getenv("REQUIRE_SUB", "1").strip() not in ("0", "false", "no")
WARN_MINUTES = int(os.getenv("WARN_MINUTES", "10"))

REF_HOURS = float(os.getenv("REF_HOURS", "2"))
VIP_REF_HOURS = float(os.getenv("VIP_REF_HOURS", "0.25"))

ADMIN_IDS = {ADMIN_ID} | {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()
}

SOURCES = [SOURCE]
if EXTRA_SOURCE:
    SOURCES.append(EXTRA_SOURCE)

userbot = TelegramClient(
    StringSession(SESSION_STRING), API_ID, API_HASH,
    connection_retries=None, retry_delay=5, auto_reconnect=True
)
bot = Bot(token=BOT_TOKEN)

BRAND = "🇦🇿 TİKTOK SANDIQ AZ"
BRAND_VIP = "🇦🇿 TİKTOK SANDIQ AZ • VIP"


# ---------------------------------------------------------------- Müddət köməkçiləri
def fmt_duration(hours: float) -> str:
    total = int(round(float(hours) * 60))
    if total < 60:
        return f"{total} dəqiqə"
    h, m = divmod(total, 60)
    if m == 0:
        return f"{h} saat"
    return f"{h} saat {m} dəqiqə"


_DUR_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([a-zəıöüçşğ]*)\s*$", re.IGNORECASE)
_MIN_UNITS = {"m", "min", "dq", "dəq", "deq", "dəqiqə", "deqiqe"}
_HOUR_UNITS = {"", "h", "s", "sa", "saat", "hour"}


def parse_duration(text: str):
    m = _DUR_RE.match(text or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    unit = m.group(2).lower()
    if unit in _MIN_UNITS:
        hours = value / 60
    elif unit in _HOUR_UNITS:
        hours = value
    else:
        return None
    if hours <= 0 or hours > 24 * 30:
        return None
    return hours


# ---------------------------------------------------------------- SQLite
DB_PATH = os.getenv("DB_PATH", "sandiq.db")
_db_lock = threading.RLock()
_db = sqlite3.connect(DB_PATH, check_same_thread=False)
_db.row_factory = sqlite3.Row


def init_db():
    with _db_lock:
        _db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                ref_count INTEGER DEFAULT 0,
                vip INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS promocodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                owner_id INTEGER NOT NULL,
                hours REAL NOT NULL,
                uses_left INTEGER DEFAULT 1,
                used INTEGER DEFAULT 0,
                used_in_chat TEXT,
                vip INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS promo_uses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                chat_id TEXT,
                used_at TEXT DEFAULT (datetime('now')),
                UNIQUE(code, user_id)
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT UNIQUE NOT NULL,
                title TEXT,
                owner_id INTEGER,
                activated INTEGER DEFAULT 0,
                vip INTEGER DEFAULT 0,
                box_enabled INTEGER DEFAULT 1,
                mor_enabled INTEGER DEFAULT 1,
                expires_at TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref_code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(ref_code, user_id)
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS admin_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER,
                action TEXT,
                details TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS posted (
                src_chat TEXT NOT NULL,
                msg_id INTEGER NOT NULL,
                target TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (src_chat, msg_id, target)
            )
        """)
        for ddl in (
            "ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN vip INTEGER DEFAULT 0",
            "ALTER TABLE groups ADD COLUMN warned INTEGER DEFAULT 0",
            "ALTER TABLE groups ADD COLUMN vip INTEGER DEFAULT 0",
            "ALTER TABLE promocodes ADD COLUMN vip INTEGER DEFAULT 0",
        ):
            try:
                _db.execute(ddl)
            except sqlite3.OperationalError:
                pass
        _db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('ref_hours', ?)", (str(REF_HOURS),))
        _db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('vip_ref_hours', ?)", (str(VIP_REF_HOURS),))
        _db.commit()


def get_setting(key: str, default: str = "") -> str:
    with _db_lock:
        row = _db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str):
    with _db_lock:
        _db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        _db.commit()


# ---------------------------------------------------------------- İstifadəçilər
def get_user(user_id: int):
    with _db_lock:
        return _db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def ensure_user(user_id: int, username: str = ""):
    with _db_lock:
        _db.execute(
            "INSERT OR IGNORE INTO users(user_id, username) VALUES(?, ?)",
            (user_id, username),
        )
        _db.commit()
    return get_user(user_id)


def inc_ref_count(user_id: int):
    with _db_lock:
        _db.execute("UPDATE users SET ref_count = ref_count + 1 WHERE user_id=?", (user_id,))
        _db.commit()


def is_banned(user_id: int) -> bool:
    row = get_user(user_id)
    return bool(row and row["banned"])


def set_ban(user_id: int, value: int):
    with _db_lock:
        _db.execute("UPDATE users SET banned=? WHERE user_id=?", (value, user_id))
        _db.commit()


def is_vip(user_id: int) -> bool:
    row = get_user(user_id)
    return bool(row and row["vip"])


def set_vip(user_id: int, value: int):
    with _db_lock:
        _db.execute("UPDATE users SET vip=? WHERE user_id=?", (value, user_id))
        _db.commit()


def log_admin(admin_id: int, action: str, details: str = ""):
    with _db_lock:
        _db.execute(
            "INSERT INTO admin_log(admin_id, action, details) VALUES(?, ?, ?)",
            (admin_id, action, details),
        )
        _db.commit()


def find_user(query_text: str):
    q = query_text.strip().lstrip("@")
    with _db_lock:
        if q.isdigit():
            return _db.execute("SELECT * FROM users WHERE user_id=?", (int(q),)).fetchone()
        return _db.execute("SELECT * FROM users WHERE lower(username)=lower(?)", (q,)).fetchone()


def top_referrers(limit: int = 10):
    with _db_lock:
        return _db.execute(
            "SELECT * FROM users WHERE ref_count > 0 ORDER BY ref_count DESC, user_id ASC LIMIT ?",
            (limit,),
        ).fetchall()


def mask_name(row) -> str:
    uname = row["username"] or ""
    if uname:
        return "@" + uname[:3] + "***"
    return "ID…" + str(row["user_id"])[-3:]


# ---------------------------------------------------------------- KEY (promokod)
def generate_code(prefix: str = "TSAZ-") -> str:
    chars = string.ascii_uppercase + string.digits
    return prefix + "".join(random.choices(chars, k=6))


def create_promo(owner_id: int, hours: float, uses: int = 1, vip: int = 0) -> str:
    with _db_lock:
        while True:
            code = generate_code("TSAZ-")
            if not _db.execute("SELECT 1 FROM promocodes WHERE code=?", (code,)).fetchone():
                break
        _db.execute(
            "INSERT INTO promocodes(code, owner_id, hours, uses_left, vip) VALUES(?, ?, ?, ?, ?)",
            (code, owner_id, hours, uses, vip),
        )
        _db.commit()
    return code


def get_user_promos(owner_id: int, only_active: bool = False):
    with _db_lock:
        if only_active:
            return _db.execute(
                "SELECT * FROM promocodes WHERE owner_id=? AND used=0 ORDER BY id DESC",
                (owner_id,),
            ).fetchall()
        return _db.execute(
            "SELECT * FROM promocodes WHERE owner_id=? ORDER BY id DESC",
            (owner_id,),
        ).fetchall()


def get_promo(code: str):
    with _db_lock:
        return _db.execute("SELECT * FROM promocodes WHERE code=?", (code,)).fetchone()


def use_promo(code: str, user_id: int, chat_id: str) -> tuple:
    with _db_lock:
        p = get_promo(code)
        if not p:
            return False, "KEY tapılmadı."
        if p["owner_id"] not in (0, user_id):
            return False, "Bu KEY sizə aid deyil."
        if p["used"] or p["uses_left"] <= 0:
            return False, "KEY artıq istifadə olunub."
        if p["owner_id"] == 0:
            already = _db.execute(
                "SELECT 1 FROM promo_uses WHERE code=? AND user_id=?", (code, user_id)
            ).fetchone()
            if already:
                return False, "Bu KEY-i artıq istifadə etmisiniz."
        left = p["uses_left"] - 1
        _db.execute(
            "UPDATE promocodes SET uses_left=?, used=?, used_in_chat=? WHERE code=?",
            (left, 1 if left <= 0 else 0, str(chat_id), code),
        )
        _db.execute(
            "INSERT OR IGNORE INTO promo_uses(code, user_id, chat_id) VALUES(?, ?, ?)",
            (code, user_id, str(chat_id)),
        )
        _db.commit()
    return True, "KEY qəbul edildi."


# ---------------------------------------------------------------- Qruplar
def get_group(chat_id) -> sqlite3.Row:
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE chat_id=?", (str(chat_id),)).fetchone()


def create_group(chat_id, title: str, owner_id: int, vip: int = 0):
    with _db_lock:
        _db.execute(
            "INSERT OR IGNORE INTO groups(chat_id, title, owner_id, vip) VALUES(?, ?, ?, ?)",
            (str(chat_id), title, owner_id, vip),
        )
        _db.commit()
    return get_group(chat_id)


def activate_group(chat_id, hours: float):
    now = datetime.now()
    expires = now + timedelta(hours=hours)
    with _db_lock:
        g = get_group(chat_id)
        if g and g["expires_at"] and g["activated"]:
            try:
                old_exp = datetime.fromisoformat(g["expires_at"])
                if old_exp > now:
                    expires = old_exp + timedelta(hours=hours)
            except Exception:
                pass
        _db.execute(
            "UPDATE groups SET activated=1, warned=0, expires_at=? WHERE chat_id=?",
            (expires.isoformat(timespec="seconds"), str(chat_id)),
        )
        _db.commit()


def deactivate_group(chat_id):
    with _db_lock:
        _db.execute("UPDATE groups SET activated=0 WHERE chat_id=?", (str(chat_id),))
        _db.commit()


def deactivate_expired():
    now = datetime.now().isoformat(timespec="seconds")
    with _db_lock:
        rows = _db.execute(
            "SELECT * FROM groups WHERE activated=1 AND expires_at IS NOT NULL AND expires_at < ?",
            (now,),
        ).fetchall()
        if rows:
            _db.execute(
                "UPDATE groups SET activated=0 WHERE activated=1 AND expires_at IS NOT NULL AND expires_at < ?",
                (now,),
            )
            _db.commit()
    return rows


def groups_to_warn(minutes: int):
    now = datetime.now()
    limit = (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    now_s = now.isoformat(timespec="seconds")
    with _db_lock:
        return _db.execute(
            "SELECT * FROM groups WHERE activated=1 AND warned=0 AND expires_at IS NOT NULL "
            "AND expires_at > ? AND expires_at <= ?",
            (now_s, limit),
        ).fetchall()


def mark_warned(chat_id):
    with _db_lock:
        _db.execute("UPDATE groups SET warned=1 WHERE chat_id=?", (str(chat_id),))
        _db.commit()


def get_active_groups():
    deactivate_expired()
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE activated=1").fetchall()


def get_active_free_groups():
    deactivate_expired()
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE activated=1 AND vip=0").fetchall()


def already_posted(src_chat, msg_id, target) -> bool:
    with _db_lock:
        return _db.execute(
            "SELECT 1 FROM posted WHERE src_chat=? AND msg_id=? AND target=?",
            (str(src_chat), msg_id, str(target)),
        ).fetchone() is not None


def mark_posted(src_chat, msg_id, target):
    with _db_lock:
        _db.execute(
            "INSERT OR IGNORE INTO posted(src_chat, msg_id, target) VALUES(?, ?, ?)",
            (str(src_chat), msg_id, str(target)),
        )
        _db.execute("DELETE FROM posted WHERE created_at < datetime('now', '-3 day')")
        _db.commit()


def get_active_vip_groups():
    deactivate_expired()
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE activated=1 AND vip=1").fetchall()


def get_all_groups():
    with _db_lock:
        return _db.execute("SELECT * FROM groups ORDER BY id DESC").fetchall()


def toggle_kind(chat_id, kind: str):
    col = "box_enabled" if kind == "box" else "mor_enabled"
    with _db_lock:
        _db.execute(f"UPDATE groups SET {col} = 1 - {col} WHERE chat_id=?", (str(chat_id),))
        _db.commit()
    return get_group(chat_id)


# ---------------------------------------------------------------- Referallar
def add_referral(ref_code: str, user_id: int) -> bool:
    with _db_lock:
        cur = _db.execute(
            "INSERT OR IGNORE INTO referrals(ref_code, user_id) VALUES(?, ?)",
            (ref_code, user_id),
        )
        _db.commit()
        return cur.rowcount > 0


def count_referrals(ref_code: str) -> int:
    with _db_lock:
        row = _db.execute(
            "SELECT COUNT(*) as cnt FROM referrals WHERE ref_code=?",
            (ref_code,),
        ).fetchone()
        return row["cnt"] if row else 0


# ---------------------------------------------------------------- Mesaj təhlili
# Köhnə format: TT-ID: @user, BOX: 20/16, RATIO: 1.25x, İZLEYİCİ: 16, ŞANS: %100
# Yeni format: TT-ID > user, BOX: 50/1 👀 20, Ratio: 50.0 xu
# Türk formatı: gönderen: @user, kutu: 111/20, izleyici: Bilinmiyor, oran: 5.55, şans: N/A
RE_USER = re.compile(
    r"(?:TT[\s\-]*ID|gönderen|gonderen|istifadəçi|kullanıcı)\s*[:>]\s*@?([\w.\-]+)",
    re.IGNORECASE,
)
RE_BOX = re.compile(
    r"(?:BOX|kutu|qutu|sandıq|sandik)\s*:\s*(\d+\s*/\s*\d+)",
    re.IGNORECASE,
)
RE_MOR = re.compile(
    r"(?:MOR\s*~?\s*[ÇC]ANTA|mor\s*çanta)\s*:\s*(\d+\s*/\s*\d+)",
    re.IGNORECASE,
)
RE_RATIO = re.compile(
    r"(?:RATIO|oran|əmsal)\s*:\s*([\d.,]+)\s*([xX]?)",
    re.IGNORECASE,
)
RE_VIEWERS = re.compile(
    r"(?:ZLEY\S*|izleyici|izləyici|👀)\s*:?\s*(\d+|Bilinmiyor|bilinmir|N/A)?",
    re.IGNORECASE,
)
RE_CHANCE = re.compile(
    r"(?:[ŞS]ANS|ehtimal|🎯)\s*:\s*%?\s*(\d+|N/A)?",
    re.IGNORECASE,
)


def parse_message(text: str):
    if not text:
        return None
    user = RE_USER.search(text)
    box = RE_BOX.search(text)
    mor = RE_MOR.search(text)
    if not user or not (box or mor):
        return None
    kind, value = ("mor", mor.group(1)) if mor else ("box", box.group(1))
    ratio = RE_RATIO.search(text)
    viewers = RE_VIEWERS.search(text)
    chance = RE_CHANCE.search(text)

    ratio_v = "-"
    if ratio:
        ratio_v = ratio.group(1).replace(" ", "") + "x"

    viewers_v = "0"
    if viewers:
        v = (viewers.group(1) or "").strip()
        if v and v.lower() not in ("bilinmiyor", "bilinmir", "naməlum", "n/a"):
            viewers_v = v

    chance_v = "-"
    if chance:
        c = (chance.group(1) or "").strip()
        if c and c.upper() != "N/A":
            chance_v = c

    return {
        "kind": kind,
        "username": user.group(1),
        "value": value.replace(" ", ""),
        "ratio": ratio_v,
        "viewers": viewers_v,
        "chance": chance_v,
    }


def extract_url(message):
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                return url
    return None


def build_post_text(data: dict, kind: str, vip: bool = False) -> str:
    e = lambda v: html.escape(str(v))
    value_line = (
        f"📦 Sandıq: <b>{e(data['value'])}</b>"
        if kind == "box"
        else f"🟣 Mor çanta: <b>{e(data['value'])}</b>"
    )
    chance_line = (
        f"🎯 Qazanma ehtimalı: %{e(data['chance'])}\n"
        if data["chance"] != "-"
        else ""
    )
    footer = (
        f"🤖 Bot: @{BOT_USERNAME}\n"
        f"{BRAND_VIP if vip else BRAND}"
    )
    return (
        ("" + "👑 <b>VIP SANDIQ BİLDİRİŞİ</b>\n\n" if vip else "")
        + "🎁 <b>TİKTOK CANLI YAYIM MÜKAFATI</b>\n\n"
        f"👤 İstifadəçi: @{e(data['username'])}\n"
        f"{value_line}\n"
        f"📊 Qazanma əmsalı: {e(data['ratio'])}\n"
        f"👁 İzləyici sayı: {e(data['viewers'])}\n"
        f"{chance_line}"
        "\n━━━━━━━━━━━━━━━━━━\n\n"
        "📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"{footer}"
    )


def build_markup(url: str) -> dict:
    return {"inline_keyboard": [[{"text": "🔗 CANLI YAYIMA KEÇ", "url": url}]]}


# ---------------------------------------------------------------- Bot API
def _bot_api_sync(method: str, payload: dict):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"Bot API {method} xətası {e.code}: {body}")


async def bot_api(method: str, payload: dict):
    result = await asyncio.to_thread(_bot_api_sync, method, payload)
    if not result.get("ok"):
        raise RuntimeError(f"Bot API {method}: {result}")
    return result["result"]


async def send_post(chat_id, text: str, url: str):
    return await bot_api("sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": build_markup(url),
    })


# ---------------------------------------------------------------- Userbot
in_progress = set()
FREE_SOURCE_IDS: set = set()
VIP_SOURCE_ID = None
send_lock = asyncio.Lock()


async def send_safe(chat_id, text: str, url: str) -> bool:
    for _ in range(3):
        try:
            async with send_lock:
                await send_post(chat_id, text, url)
                await asyncio.sleep(0.05)
            return True
        except Exception as e:
            m = re.search(r'"retry_after":\s*(\d+)', str(e))
            if m:
                await asyncio.sleep(int(m.group(1)) + 1)
                continue
            log.error("Göndərmə xətası (%s): %s", chat_id, e)
            return False
    return False


async def process_source_message(msg_id: int, chat_id: int):
    key = (chat_id, msg_id)
    if key in in_progress:
        return
    in_progress.add(key)
    try:
        is_vip_feed = VIP_SOURCE_ID is not None and chat_id == VIP_SOURCE_ID
        is_free_feed = chat_id in FREE_SOURCE_IDS
        if not (is_vip_feed or is_free_feed):
            return
        message = await userbot.get_messages(chat_id, ids=msg_id)
        if message is None:
            return
        data = parse_message(message.raw_text or "")
        if not data:
            return
        url = extract_url(message) or f"https://www.tiktok.com/@{data['username']}/live"

        targets = []
        if is_vip_feed:
            if VIP_TARGET:
                targets.append({"chat_id": VIP_TARGET, "box_enabled": 1, "mor_enabled": 1})
            targets += [dict(g) for g in get_active_vip_groups()]
        else:
            if FREE_TARGET:
                targets.append({"chat_id": FREE_TARGET, "box_enabled": 1, "mor_enabled": 1})
            targets += [dict(g) for g in get_active_free_groups()]

        if not targets:
            log.info("Hədəf yoxdur (%s)", "VIP" if is_vip_feed else "FREE")
            return
        text = build_post_text(data, data["kind"], vip=is_vip_feed)
        sent = 0
        for g in targets:
            if data["kind"] == "box" and not g["box_enabled"]:
                continue
            if data["kind"] == "mor" and not g["mor_enabled"]:
                continue
            if already_posted(chat_id, msg_id, g["chat_id"]):
                continue
            if await send_safe(g["chat_id"], text, url):
                mark_posted(chat_id, msg_id, g["chat_id"])
                sent += 1
        log.info("[%s] @%s -> %s hədəf", "VIP" if is_vip_feed else "FREE", data["username"], sent)
    except Exception:
        log.exception("Xəta (id=%s)", msg_id)
    finally:
        in_progress.discard(key)


_ALL_SOURCES = list(SOURCES) + ([VIP_SOURCE] if VIP_SOURCE else [])


@userbot.on(events.NewMessage(chats=_ALL_SOURCES))
async def on_source_new(event):
    asyncio.create_task(process_source_message(event.message.id, event.chat_id))


@userbot.on(events.MessageEdited(chats=_ALL_SOURCES))
async def on_source_edit(event):
    asyncio.create_task(process_source_message(event.message.id, event.chat_id))


# ---------------------------------------------------------------- Ümumi köməkçilər
def ref_code_for(user_id: int) -> str:
    return f"ref_{user_id}"


def ref_link_for(user_id: int) -> str:
    return f"https://t.me/{BOT_USERNAME}?start={ref_code_for(user_id)}"


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


async def is_member(user_id: int) -> bool:
    if not REQUIRE_SUB or is_admin(user_id):
        return True
    try:
        m = await bot.get_chat_member(chat_id=OFFICIAL_CHANNEL_CHAT, user_id=user_id)
        return m.status not in ("left", "kicked")
    except Exception as e:
        log.warning("Abunəlik yoxlanışı alınmadı: %s", e)
        return True


def gate_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Kanala qoşul", url=OFFICIAL_CHANNEL_URL)],
        [InlineKeyboardButton("✅ Yoxla", callback_data="check_sub")],
    ])


GATE_TEXT = (
    "🔒 <b>Botdan istifadə üçün rəsmi kanala qoşulun</b>\n\n"
    f"📢 {OFFICIAL_CHANNEL_URL}\n\n"
    "Qoşulduqdan sonra «✅ Yoxla» düyməsinə basın."
)


async def process_referral(ref_code: str, user_id: int, is_new: bool):
    try:
        ref_owner_id = int(ref_code.split("_")[1])
    except (ValueError, IndexError):
        return
    if is_new and ref_owner_id and ref_owner_id != user_id and get_user(ref_owner_id):
        if add_referral(ref_code, user_id):
            await give_promo_for_referral(ref_owner_id, user_id)


def can_manage(group, user_id: int) -> bool:
    return bool(group) and (is_admin(user_id) or group["owner_id"] == user_id)


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
        [InlineKeyboardButton("👥 Referal gətir", callback_data="referral"),
         InlineKeyboardButton("🎁 KEY-lərim", callback_data="my_promos")],
        [InlineKeyboardButton("🔑 KEY aktivləşdir", callback_data="promo_help:0")],
        [InlineKeyboardButton("🤖 Qruplarım", callback_data="my_groups"),
         InlineKeyboardButton("📊 Statistikam", callback_data="my_stats")],
        [InlineKeyboardButton("📢 Rəsmi kanal", url=OFFICIAL_CHANNEL_URL),
         InlineKeyboardButton("💬 Dəstək", url=f"https://t.me/{SUPPORT_BOT}")],
        [InlineKeyboardButton("🏆 Liderlər", callback_data="leaders"),
         InlineKeyboardButton("📜 Qaydalar", callback_data="rules")],
    ])


async def safe_edit(query, text: str, **kwargs):
    try:
        await query.edit_message_text(text, **kwargs)
    except Exception as e:
        if "not modified" not in str(e).lower():
            log.warning("edit_message_text xətası: %s", e)


async def give_promo_for_referral(user_id: int, ref_user_id: int):
    user = get_user(user_id)
    vip = bool(user and user["vip"])
    if vip:
        hours = float(get_setting("vip_ref_hours", str(VIP_REF_HOURS)))
        label = "VIP"
    else:
        hours = float(get_setting("ref_hours", str(REF_HOURS)))
        label = "FREE"
    code = create_promo(user_id, hours, 1, 1 if vip else 0)
    inc_ref_count(user_id)
    try:
        await bot.send_message(
            chat_id=user_id,
            text=(
                f"🎉 <b>Təbriklər! Yeni referal qazandınız ({label}).</b>\n\n"
                "Sizin üçün avtomatik KEY yaradıldı!\n\n"
                f"🔑 KEY: <code>{code}</code>\n"
                f"⏳ Aktivlik müddəti: {fmt_duration(hours)}\n"
                "🎟 İstifadə sayı: 1 dəfə\n"
                "📌 Status: İstifadə olunmayıb\n\n"
                "KEY-i öz Telegram qrupunuzda aktivləşdirə bilərsiniz."
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🚀 KEY aktivləşdir", callback_data=f"promo_use:{code}")],
                [InlineKeyboardButton("🎁 KEY-lərim", callback_data="my_promos")],
            ]),
        )
    except Exception:
        log.exception("KEY bildirişi göndərilmədi (user=%s)", user_id)


# ---------------------------------------------------------------- Qrup əlavə edilməsi
async def handle_new_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    member = update.my_chat_member
    chat = update.effective_chat
    if not chat or not member:
        return
    if chat.type not in ("group", "supergroup"):
        return
    if member.new_chat_member.status not in ("member", "administrator"):
        return
    owner_id = member.from_user.id if member.from_user else 0
    g = get_group(chat.id)
    if not g:
        g = create_group(chat.id, chat.title or "", owner_id)
        log.info("Yeni qrup: %s (%s)", chat.title, chat.id)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔑 KEY aktivləşdir", callback_data=f"promo_help:{chat.id}")],
        [InlineKeyboardButton("👥 Referal gətir", callback_data="referral")],
        [InlineKeyboardButton("📊 Qrupun vəziyyəti", callback_data=f"group_status:{chat.id}")],
    ])
    text = (
        f"🤖 <b>{BRAND}</b>\n\n"
        "Bot qrupunuza uğurla əlavə edildi!\n\n"
        "📌 Status: Aktiv deyil\n\n"
        "TikTok normal və mor sandıq bildirişlərini aktivləşdirmək üçün KEY istifadə edin.\n\n"
        "🎁 KEY qazanmağın iki yolu:\n"
        "👥 Referal gətir — hər referala KEY qazan.\n"
        f"📢 Rəsmi kanalı izlə — gündəlik KEY-lər: {OFFICIAL_CHANNEL_URL}\n\n"
        "📦 Normal sandıq\n🟣 Mor sandıq\n⚡ Avtomatik paylaşım"
    )
    try:
        await bot.send_message(chat_id=chat.id, text=text, reply_markup=kb,
                               parse_mode="HTML", disable_web_page_preview=True)
    except Exception:
        log.exception("Salam mesajı göndərilmədi (chat=%s)", chat.id)


# ---------------------------------------------------------------- /start
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_new = get_user(user.id) is None
    ensure_user(user.id, user.username or "")
    if is_banned(user.id):
        await update.message.reply_text("⛔ Hesabınız bloklanıb.")
        return
    args = context.args
    ref_code = args[0] if args and args[0].startswith("ref_") else None

    if not await is_member(user.id):
        if ref_code:
            context.user_data["pending_ref"] = (ref_code, is_new)
        await update.message.reply_text(GATE_TEXT, parse_mode="HTML", reply_markup=gate_kb(),
                                        disable_web_page_preview=True)
        return

    if ref_code:
        await process_referral(ref_code, user.id, is_new)

    await update.message.reply_text(
        f"🤖 <b>{BRAND}</b>\n\n"
        "TikTok canlı yayım sandıq bildirişlərini qrupunuzda avtomatik paylaşan bot.\n\n"
        "Aşağıdakı menyudan istifadə edin:",
        reply_markup=main_menu_kb(),
        parse_mode="HTML",
    )


# ---------------------------------------------------------------- Referal
async def cb_referral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    u = ensure_user(user.id, user.username or "")
    vip = bool(u["vip"])
    hours = float(get_setting("vip_ref_hours" if vip else "ref_hours",
                              str(VIP_REF_HOURS if vip else REF_HOURS)))
    label = "VIP" if vip else "FREE"
    ref_link = ref_link_for(user.id)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Referal linkimi paylaş",
                              url=f"https://t.me/share/url?url={ref_link}")],
        [InlineKeyboardButton("🎁 KEY-lərim", callback_data="my_promos")],
        [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
    ])
    await safe_edit(
        query,
        f"👥 <b>REFERAL SİSTEMİ ({label})</b>\n\n"
        "Dostlarınızı dəvət edin və avtomatik KEY qazanın!\n\n"
        f"🎁 1 referal = {fmt_duration(hours)} KEY\n\n"
        f"👥 Referal sayı: {u['ref_count']}\n"
        f"🎟 Qazanılan KEY: {len(get_user_promos(user.id))}\n"
        f"⏳ Ümumi qazanılan müddət: {fmt_duration(u['ref_count'] * hours)}\n\n"
        f"🔗 Sizin referal linkiniz:\n<code>{ref_link}</code>",
        parse_mode="HTML",
        reply_markup=kb,
        disable_web_page_preview=True,
    )


# ---------------------------------------------------------------- KEY-lərim
async def cb_my_promos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    promos = get_user_promos(user.id)
    if not promos:
        await safe_edit(
            query,
            "🎁 Sizin hələ KEY-iniz yoxdur.\n\nReferal gətirərək KEY qazanın.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("👥 Referal gətir", callback_data="referral")],
                [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
            ]),
        )
        return
    lines = []
    active = 0
    total_hours = 0
    for p in promos[:20]:
        kind = "👑" if p["vip"] else "🆓"
        if p["used"]:
            lines.append(f"⚪ {kind} <code>{p['code']}</code> — {fmt_duration(p['hours'])} — İstifadə edilib")
        else:
            lines.append(f"🟢 {kind} <code>{p['code']}</code> — {fmt_duration(p['hours'])} — İstifadə olunmayıb")
            active += 1
            total_hours += p["hours"]
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 KEY-ləri birləşdir", callback_data="merge_promos")],
        [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
    ])
    await safe_edit(
        query,
        "🎁 <b>MƏNİM KEY-LƏRİM</b>\n\n" + "\n".join(lines) +
        f"\n\n🎟 Aktiv KEY: {active}\n⏳ Mövcud aktivlik müddəti: {fmt_duration(total_hours)}",
        parse_mode="HTML",
        reply_markup=kb,
    )


async def cb_merge_promos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    promos = get_user_promos(user.id, only_active=True)
    if len(promos) < 2:
        await safe_edit(
            query,
            "❌ Birləşdirmək üçün ən azı 2 aktiv KEY lazımdır.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Geri", callback_data="my_promos")]]),
        )
        return
    total_hours = sum(p["hours"] for p in promos)
    vip_flag = 1 if any(p["vip"] for p in promos) else 0
    with _db_lock:
        for p in promos:
            _db.execute("UPDATE promocodes SET used=1, uses_left=0 WHERE id=?", (p["id"],))
        _db.commit()
    new_code = create_promo(user.id, total_hours, 1, vip_flag)
    await safe_edit(
        query,
        "✅ KEY-lər birləşdirildi!\n\n"
        f"🔑 Yeni KEY: <code>{new_code}</code>\n"
        f"⏳ Müddət: {fmt_duration(total_hours)}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Geri", callback_data="my_promos")]]),
    )


# ---------------------------------------------------------------- KEY aktivləşdirmə
async def cb_promo_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await safe_edit(
        query,
        "🔑 KEY-i aktivləşdirmək üçün qrupda belə yazın:\n\n"
        "<code>/key KOD</code>\n\n"
        "Məsələn: <code>/key TSAZ-A7K9P2</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


async def cb_promo_use(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    code = query.data.split(":", 1)[1]
    await safe_edit(
        query,
        "🔑 KEY-i aktivləşdirmək üçün qrupda yazın:\n\n"
        f"<code>/key {code}</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


# ---------------------------------------------------------------- Qruplarım
async def cb_my_groups(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    with _db_lock:
        groups = _db.execute(
            "SELECT * FROM groups WHERE owner_id=? ORDER BY id DESC", (user.id,)
        ).fetchall()
    if not groups:
        await safe_edit(
            query,
            "🤖 Sizin hələ qrupunuz yoxdur.\n\nBotu qrupunuza əlavə edin.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
                [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
            ]),
        )
        return
    lines = []
    for g in groups[:20]:
        status = "✅ Aktiv" if g["activated"] else "⏳ Gözlənilir"
        kind = "👑 VIP" if g["vip"] else "🆓 FREE"
        exp = ""
        if g["activated"] and g["expires_at"]:
            exp = f"\n   ⏳ Bitmə: {g['expires_at']}"
        lines.append(f"📌 <b>{html.escape(g['title'] or '-')}</b> ({kind})\n   {status}{exp}")
    await safe_edit(
        query,
        "🤖 <b>Qruplarım</b>\n\n" + "\n\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


# ---------------------------------------------------------------- Statistikam
async def cb_my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    u = ensure_user(user.id, user.username or "")
    promos = get_user_promos(user.id)
    active_promos = [p for p in promos if not p["used"]]
    total_hours = sum(p["hours"] for p in active_promos)
    label = "VIP" if u["vip"] else "FREE"
    await safe_edit(
        query,
        f"📊 <b>Statistikam ({label})</b>\n\n"
        f"👥 Referal: {u['ref_count']}\n"
        f"🎟 Ümumi KEY: {len(promos)}\n"
        f"🟢 Aktiv KEY: {len(active_promos)}\n"
        f"⏳ Mövcud müddət: {fmt_duration(total_hours)}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


# ---------------------------------------------------------------- Qrup statusu
async def cb_group_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.data.split(":", 1)[1]
    g = get_group(chat_id)
    if not g:
        await safe_edit(query, "Qrup tapılmadı.")
        return
    status = "✅ Aktiv" if g["activated"] else "⏳ Gözlənilir"
    kind = "👑 VIP" if g["vip"] else "🆓 FREE"
    exp = f"\n⏳ Bitmə: {g['expires_at']}" if g["activated"] and g["expires_at"] else ""
    rows = []
    if can_manage(g, query.from_user.id):
        rows.append([InlineKeyboardButton("⚙️ Sandıq seçimi", callback_data=f"settings:{chat_id}")])
    await safe_edit(
        query,
        "📊 <b>Qrupun vəziyyəti</b>\n\n"
        f"📌 Status: {status} ({kind}){exp}\n"
        f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}\n"
        f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(rows) if rows else None,
    )


# ---------------------------------------------------------------- Sandıq seçimi
async def cb_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.data.split(":", 1)[1]
    g = get_group(chat_id)
    if not g or not can_manage(g, query.from_user.id):
        await query.answer("⛔ İcazə yoxdur.", show_alert=True)
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}", callback_data=f"tog_box:{chat_id}")],
        [InlineKeyboardButton(f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}", callback_data=f"tog_mor:{chat_id}")],
    ])
    await safe_edit(
        query,
        "⚙️ <b>Sandıq seçimi</b>\n\n"
        f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}\n"
        f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}",
        parse_mode="HTML",
        reply_markup=kb,
    )


async def cb_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    action, chat_id = query.data.split(":", 1)
    g = get_group(chat_id)
    if not g or not can_manage(g, query.from_user.id):
        await query.answer("⛔ İcazə yoxdur.", show_alert=True)
        return
    kind = "box" if action == "tog_box" else "mor"
    toggle_kind(chat_id, kind)
    await cb_settings(update, context)


# ---------------------------------------------------------------- /key və /promo
async def _handle_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text("KEY-i qrupun içində yazın: /key KOD")
        return
    if not context.args:
        await update.message.reply_text("İstifadə: /key KOD")
        return
    ensure_user(user.id, user.username or "")
    if is_banned(user.id):
        await update.message.reply_text("⛔ Hesabınız bloklanıb.")
        return
    if not await is_member(user.id):
        await update.message.reply_text(
            f"🔒 Əvvəl rəsmi kanala qoşulun: {OFFICIAL_CHANNEL_URL}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Kanala qoşul", url=OFFICIAL_CHANNEL_URL)]]),
        )
        return
    if not get_group(chat.id):
        create_group(chat.id, chat.title or "", user.id)
    code = context.args[0].strip().upper()
    p = get_promo(code)
    if not p:
        await update.message.reply_text("❌ KEY tapılmadı.")
        return
    g0 = get_group(chat.id)
    if g0 and g0["vip"] and not p["vip"]:
        await update.message.reply_text(
            "❌ Bu qrup VIP qrupdur. Yenidən aktivləşdirmək üçün VIP KEY lazımdır."
        )
        return
    if g0 and g0["activated"] and not g0["vip"] and p["vip"]:
        await update.message.reply_text(
            "❌ Bu qrup hazırda FREE aktivdir. Müddət bitdikdən sonra VIP KEY istifadə edin."
        )
        return
    ok, msg = use_promo(code, user.id, chat.id)
    if not ok:
        await update.message.reply_text(f"❌ {msg}")
        return
    activate_group(chat.id, p["hours"])
    if p["vip"]:
        with _db_lock:
            _db.execute("UPDATE groups SET vip=1 WHERE chat_id=?", (str(chat.id),))
            _db.commit()
    g = get_group(chat.id)
    kind = "👑 VIP" if g["vip"] else "🆓 FREE"
    await update.message.reply_text(
        f"✅ <b>KEY aktivləşdirildi! ({kind})</b>\n\n"
        f"🔑 KEY: <code>{code}</code>\n"
        f"⏳ Aktivlik: {fmt_duration(p['hours'])}\n"
        f"📌 Bitmə: {g['expires_at']}",
        parse_mode="HTML",
    )


async def cmd_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _handle_key(update, context)


async def cmd_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _handle_key(update, context)


# ================================================================ ADMİN PANELİ
def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistika", callback_data="adm:stats"),
         InlineKeyboardButton("🏆 Liderlər", callback_data="adm:leaders")],
        [InlineKeyboardButton("➕ KEY yarat", callback_data="adm:create_promo"),
         InlineKeyboardButton("📋 Son KEY-lər", callback_data="adm:all_promos")],
        [InlineKeyboardButton("🗑 KEY sil", callback_data="adm:del_promo"),
         InlineKeyboardButton("👥 Qruplar", callback_data="adm:groups")],
        [InlineKeyboardButton("🔎 İstifadəçi axtar", callback_data="adm:find"),
         InlineKeyboardButton("📣 Yayım", callback_data="adm:broadcast")],
        [InlineKeyboardButton("⏳ FREE müddət", callback_data="adm:ref_hours"),
         InlineKeyboardButton("👑 VIP müddət", callback_data="adm:vip_hours")],
        [InlineKeyboardButton("🧾 Admin jurnalı", callback_data="adm:log")],
    ])


def admin_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")]])


ADMIN_TITLE = f"🛠 <b>{BRAND} — ADMİN PANELİ</b>\n\nƏməliyyat seçin:"

DURATION_PRESETS = [
    ("15 dəq", "15m"), ("30 dəq", "30m"), ("1 saat", "1h"),
    ("2 saat", "2h"), ("12 saat", "12h"), ("24 saat", "24h"),
]
USES_PRESETS = [1, 5, 10, 50, 100]


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text("Admin panelini bota şəxsi mesajda açın.")
        return
    context.user_data.pop("adm_state", None)
    await update.message.reply_text(ADMIN_TITLE, reply_markup=admin_menu_kb(), parse_mode="HTML")


def promo_card(code: str, hours: float, uses: int, vip: int = 0) -> str:
    kind = "👑 VIP" if vip else "🆓 FREE"
    return (
        f"✅ <b>KEY yaradıldı ({kind})</b>\n\n"
        f"🔑 Kod: <code>{code}</code>\n"
        f"⏳ Müddət: {fmt_duration(hours)}\n"
        f"🎟 İstifadə sayı: {uses}\n"
        "👤 Növ: ümumi (hər istifadəçi bir dəfə istifadə edə bilər)\n\n"
        f"Aktivləşdirmək üçün qrupda: <code>/key {code}</code>"
    )


async def admin_finish_create(update_obj, context, hours: float, uses: int, via_query: bool, vip: int = 0):
    code = create_promo(0, hours, uses, vip)
    log_admin(update_obj.from_user.id, 'promo_create', f'{code} {fmt_duration(hours)} x{uses} vip={vip}')
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Rəsmi kanala göndər", callback_data=f"adm:post:{code}")],
        [InlineKeyboardButton("➕ Yenisini yarat", callback_data="adm:create_promo")],
        [InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")],
    ])
    context.user_data.pop("adm_state", None)
    context.user_data.pop("new_hours", None)
    context.user_data.pop("new_vip", None)
    text = promo_card(code, hours, uses, vip)
    if via_query:
        await safe_edit(update_obj, text, parse_mode="HTML", reply_markup=kb)
    else:
        await update_obj.reply_text(text, parse_mode="HTML", reply_markup=kb)


def leaders_text() -> str:
    rows = top_referrers(10)
    if not rows:
        return "🏆 <b>Referal liderləri</b>\n\nHələ referal yoxdur."
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else f"{i + 1}."
        kind = "👑" if r["vip"] else "🆓"
        lines.append(f"{mark} {kind} {html.escape(mask_name(r))} — {r['ref_count']} referal")
    return "🏆 <b>Referal liderləri (TOP 10)</b>\n\n" + "\n".join(lines)


def user_card(u) -> str:
    with _db_lock:
        promos = _db.execute("SELECT COUNT(*) c FROM promocodes WHERE owner_id=?", (u["user_id"],)).fetchone()["c"]
        groups = _db.execute("SELECT COUNT(*) c FROM groups WHERE owner_id=?", (u["user_id"],)).fetchone()["c"]
    uname = f"@{html.escape(u['username'])}" if u["username"] else "-"
    kind = "👑 VIP" if u["vip"] else "🆓 FREE"
    return (
        "🔎 <b>İstifadəçi</b>\n\n"
        f"🆔 ID: <code>{u['user_id']}</code>\n"
        f"👤 Username: {uname}\n"
        f"👥 Referal: {u['ref_count']}\n"
        f"🎟 KEY: {promos}\n"
        f"🤖 Qrup: {groups}\n"
        f"🏅 Səviyyə: {kind}\n"
        f"📅 Qeydiyyat: {u['created_at']}\n"
        f"📌 Status: {'⛔ Bloklanıb' if u['banned'] else '✅ Aktiv'}"
    )


def user_card_kb(u) -> InlineKeyboardMarkup:
    uid = u["user_id"]
    ban_btn = (
        InlineKeyboardButton("✅ Blokdan çıxar", callback_data=f"adm:unban:{uid}")
        if u["banned"] else InlineKeyboardButton("⛔ Blokla", callback_data=f"adm:ban:{uid}")
    )
    vip_btn = (
        InlineKeyboardButton("🆓 FREE et", callback_data=f"adm:unvip:{uid}")
        if u["vip"] else InlineKeyboardButton("👑 VIP et", callback_data=f"adm:vip:{uid}")
    )
    return InlineKeyboardMarkup([
        [ban_btn, InlineKeyboardButton("🎁 KEY ver", callback_data=f"adm:give:{uid}")],
        [vip_btn],
        [InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")],
    ])


def group_card(g) -> str:
    status = "✅ Aktiv" if g["activated"] else "⏳ Aktiv deyil"
    kind = "👑 VIP" if g["vip"] else "🆓 FREE"
    exp = f"\n⏳ Bitmə: {g['expires_at']}" if g["activated"] and g["expires_at"] else ""
    return (
        f"👥 <b>{html.escape(g['title'] or '-')}</b> ({kind})\n\n"
        f"🆔 <code>{g['chat_id']}</code>\n"
        f"📌 Status: {status}{exp}\n"
        f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}\n"
        f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}"
    )


async def cb_admin_extra(query, context, data: str) -> bool:
    admin_id = query.from_user.id

    if data == "adm:leaders":
        await safe_edit(query, leaders_text(), parse_mode="HTML", reply_markup=admin_back_kb())
        return True

    if data == "adm:log":
        with _db_lock:
            rows = _db.execute("SELECT * FROM admin_log ORDER BY id DESC LIMIT 15").fetchall()
        if not rows:
            text = "🧾 Jurnal boşdur."
        else:
            text = "🧾 <b>Admin jurnalı</b>\n\n" + "\n".join(
                f"• {r['created_at']} | {r['admin_id']} | {html.escape(r['action'])} {html.escape(r['details'] or '')}"
                for r in rows
            )
        await safe_edit(query, text, parse_mode="HTML", reply_markup=admin_back_kb())
        return True

    if data == "adm:groups":
        groups = get_all_groups()[:20]
        if not groups:
            await safe_edit(query, "👥 Qrup yoxdur.", reply_markup=admin_back_kb())
            return True
        rows = []
        for g in groups:
            icon = "✅" if g["activated"] else "⏳"
            kind = "👑" if g["vip"] else "🆓"
            rows.append([InlineKeyboardButton(f"{icon}{kind} {(g['title'] or str(g['chat_id']))[:25]}",
                                              callback_data=f"adm:grp:{g['chat_id']}")])
        rows.append([InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")])
        await safe_edit(query, "👥 <b>Qruplar</b>\n\nQrupu seçin:", parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup(rows))
        return True

    if data.startswith("adm:grp:"):
        chat_id = data.split(":", 2)[2]
        g = get_group(chat_id)
        if not g:
            await safe_edit(query, "Qrup tapılmadı.", reply_markup=admin_back_kb())
            return True
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("+30 dəq", callback_data=f"adm:add:{chat_id}:30m"),
             InlineKeyboardButton("+1 saat", callback_data=f"adm:add:{chat_id}:1h"),
             InlineKeyboardButton("+24 saat", callback_data=f"adm:add:{chat_id}:24h")],
            [InlineKeyboardButton("👑 VIP et" if not g["vip"] else "🆓 FREE et",
                                  callback_data=f"adm:grpvip:{chat_id}")],
            [InlineKeyboardButton("⛔ Dayandır", callback_data=f"adm:deact:{chat_id}")],
            [InlineKeyboardButton("⬅️ Qruplar", callback_data="adm:groups")],
        ])
        await safe_edit(query, group_card(g), parse_mode="HTML", reply_markup=kb)
        return True

    if data.startswith("adm:grpvip:"):
        chat_id = data.split(":", 2)[2]
        g = get_group(chat_id)
        if not g:
            return True
        new_vip = 0 if g["vip"] else 1
        with _db_lock:
            _db.execute("UPDATE groups SET vip=? WHERE chat_id=?", (new_vip, str(chat_id)))
            _db.commit()
        g = get_group(chat_id)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("+30 dəq", callback_data=f"adm:add:{chat_id}:30m"),
             InlineKeyboardButton("+1 saat", callback_data=f"adm:add:{chat_id}:1h"),
             InlineKeyboardButton("+24 saat", callback_data=f"adm:add:{chat_id}:24h")],
            [InlineKeyboardButton("👑 VIP et" if not g["vip"] else "🆓 FREE et",
                                  callback_data=f"adm:grpvip:{chat_id}")],
            [InlineKeyboardButton("⛔ Dayandır", callback_data=f"adm:deact:{chat_id}")],
            [InlineKeyboardButton("⬅️ Qruplar", callback_data="adm:groups")],
        ])
        await safe_edit(query, group_card(g), parse_mode="HTML", reply_markup=kb)
        return True

    if data.startswith("adm:add:"):
        _, _, chat_id, val = data.split(":", 3)
        hours = parse_duration(val)
        g = get_group(chat_id)
        if not g or hours is None:
            await safe_edit(query, "Qrup tapılmadı.", reply_markup=admin_back_kb())
            return True
        activate_group(chat_id, hours)
        log_admin(admin_id, "group_add_time", f"{chat_id} +{fmt_duration(hours)}")
        g = get_group(chat_id)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=f"✅ Qrupunuzun aktivliyi admin tərəfindən <b>{fmt_duration(hours)}</b> uzadıldı.\n"
                     f"📌 Bitmə: {g['expires_at']}",
                parse_mode="HTML",
            )
        except Exception:
            pass
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Qruplar", callback_data="adm:groups")]])
        await safe_edit(query, group_card(g), parse_mode="HTML", reply_markup=kb)
        return True

    if data == "adm:find":
        context.user_data["adm_state"] = "find_user"
        await safe_edit(query, "🔎 İstifadəçinin ID və ya @username-ni yazın:", reply_markup=admin_back_kb())
        return True

    if data.startswith(("adm:ban:", "adm:unban:")):
        action, uid = data.split(":")[1], int(data.split(":")[2])
        if uid in ADMIN_IDS:
            await query.answer("Adminləri bloklamaq olmaz.", show_alert=True)
            return True
        set_ban(uid, 1 if action == "ban" else 0)
        log_admin(admin_id, action, str(uid))
        u = get_user(uid)
        await safe_edit(query, user_card(u), parse_mode="HTML", reply_markup=user_card_kb(u))
        return True

    if data.startswith(("adm:vip:", "adm:unvip:")):
        action, uid = data.split(":")[1], int(data.split(":")[2])
        set_vip(uid, 1 if action == "vip" else 0)
        log_admin(admin_id, action, str(uid))
        u = get_user(uid)
        await safe_edit(query, user_card(u), parse_mode="HTML", reply_markup=user_card_kb(u))
        return True

    if data.startswith("adm:give:"):
        uid = int(data.split(":")[2])
        u = get_user(uid)
        vip = bool(u and u["vip"])
        hours = float(get_setting("vip_ref_hours" if vip else "ref_hours",
                                  str(VIP_REF_HOURS if vip else REF_HOURS)))
        code = create_promo(uid, hours, 1, 1 if vip else 0)
        log_admin(admin_id, "give_promo", f"{uid} {code} {fmt_duration(hours)} vip={vip}")
        try:
            await bot.send_message(
                chat_id=uid,
                text=f"🎁 Sizə KEY verildi!\n\n🔑 <code>{code}</code>\n⏳ {fmt_duration(hours)}\n\n"
                     "Qrupda yazın: <code>/key KOD</code>",
                parse_mode="HTML",
            )
            note = "İstifadəçiyə bildiriş göndərildi."
        except Exception:
            note = "Bildiriş göndərilmədi (istifadəçi botu başlatmayıb)."
        await safe_edit(query, f"✅ KEY: <code>{code}</code>\n{note}\n\n" + user_card(u),
                        parse_mode="HTML", reply_markup=user_card_kb(u))
        return True

    if data == "adm:del_promo":
        context.user_data["adm_state"] = "del_promo"
        await safe_edit(query, "🗑 Silinəcək KEY-i yazın (məsələn: TSAZ-A7K9P2):", reply_markup=admin_back_kb())
        return True

    if data == "adm:broadcast":
        context.user_data["adm_state"] = "broadcast"
        await safe_edit(
            query,
            "📣 <b>Yayım</b>\n\nBütün istifadəçilərə göndəriləcək mesajı yazın (HTML dəstəklənir):",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )
        return True

    if data == "adm:bc_send":
        text = context.user_data.pop("bc_text", None)
        if not text:
            await safe_edit(query, "Mesaj tapılmadı.", reply_markup=admin_back_kb())
            return True
        with _db_lock:
            ids = [r["user_id"] for r in _db.execute("SELECT user_id FROM users WHERE banned=0").fetchall()]
        await safe_edit(query, f"📣 Göndərilir… ({len(ids)} istifadəçi)")
        ok = fail = 0
        for uid in ids:
            try:
                await bot.send_message(chat_id=uid, text=text, parse_mode="HTML", disable_web_page_preview=True)
                ok += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.05)
        log_admin(admin_id, "broadcast", f"ok={ok} fail={fail}")
        await safe_edit(query, f"✅ Yayım tamamlandı.\nUğurlu: {ok}\nUğursuz: {fail}", reply_markup=admin_back_kb())
        return True

    return False


async def admin_text_extra(update, context, state: str, text: str) -> bool:
    admin_id = update.effective_user.id

    if state == "find_user":
        u = find_user(text)
        context.user_data.pop("adm_state", None)
        if not u:
            await update.message.reply_text("❌ İstifadəçi tapılmadı.", reply_markup=admin_back_kb())
            return True
        await update.message.reply_text(user_card(u), parse_mode="HTML", reply_markup=user_card_kb(u))
        return True

    if state == "del_promo":
        code = text.upper()
        context.user_data.pop("adm_state", None)
        if not get_promo(code):
            await update.message.reply_text("❌ KEY tapılmadı.", reply_markup=admin_back_kb())
            return True
        with _db_lock:
            _db.execute("DELETE FROM promocodes WHERE code=?", (code,))
            _db.execute("DELETE FROM promo_uses WHERE code=?", (code,))
            _db.commit()
        log_admin(admin_id, "promo_delete", code)
        await update.message.reply_text(f"✅ {code} silindi.", reply_markup=admin_back_kb())
        return True

    if state == "broadcast":
        context.user_data.pop("adm_state", None)
        context.user_data["bc_text"] = text
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Göndər", callback_data="adm:bc_send"),
             InlineKeyboardButton("❌ Ləğv et", callback_data="adm:menu")],
        ])
        try:
            await update.message.reply_text("📣 <b>Önbaxış:</b>\n\n" + text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            context.user_data.pop("bc_text", None)
            await update.message.reply_text("❌ HTML formatı səhvdir.", reply_markup=admin_back_kb())
        return True

    return False


async def cb_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("⛔ İcazə yoxdur.", show_alert=True)
        return
    await query.answer()
    data = query.data
    if await cb_admin_extra(query, context, data):
        return

    if data == "adm:menu":
        context.user_data.pop("adm_state", None)
        await safe_edit(query, ADMIN_TITLE, parse_mode="HTML", reply_markup=admin_menu_kb())

    elif data == "adm:stats":
        with _db_lock:
            users = _db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
            vips = _db.execute("SELECT COUNT(*) c FROM users WHERE vip=1").fetchone()["c"]
            groups = _db.execute("SELECT COUNT(*) c FROM groups").fetchone()["c"]
            active = _db.execute("SELECT COUNT(*) c FROM groups WHERE activated=1").fetchone()["c"]
            promos = _db.execute("SELECT COUNT(*) c FROM promocodes").fetchone()["c"]
            used = _db.execute("SELECT COUNT(*) c FROM promo_uses").fetchone()["c"]
            refs = _db.execute("SELECT COUNT(*) c FROM referrals").fetchone()["c"]
        free_h = float(get_setting("ref_hours", str(REF_HOURS)))
        vip_h = float(get_setting("vip_ref_hours", str(VIP_REF_HOURS)))
        await safe_edit(
            query,
            "📊 <b>Statistika</b>\n\n"
            f"👤 İstifadəçi: {users}\n"
            f"👑 VIP: {vips}\n"
            f"👥 Qrup: {groups}\n"
            f"✅ Aktiv qrup: {active}\n"
            f"🎟 KEY: {promos}\n"
            f"🔓 KEY istifadəsi: {used}\n"
            f"🤝 Referal: {refs}\n"
            f"🆓 FREE müddət: {fmt_duration(free_h)}\n"
            f"👑 VIP müddət: {fmt_duration(vip_h)}",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )

    elif data == "adm:create_promo":
        context.user_data.pop("adm_state", None)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🆓 FREE KEY", callback_data="adm:vipflag:0"),
             InlineKeyboardButton("👑 VIP KEY", callback_data="adm:vipflag:1")],
            [InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")],
        ])
        await safe_edit(query, "➕ <b>KEY yarat</b>\n\nNövü seçin:", parse_mode="HTML", reply_markup=kb)

    elif data.startswith("adm:vipflag:"):
        vip = int(data.split(":")[2])
        context.user_data["new_vip"] = vip
        rows = []
        for i in range(0, len(DURATION_PRESETS), 3):
            rows.append([
                InlineKeyboardButton(label, callback_data=f"adm:dur:{val}")
                for label, val in DURATION_PRESETS[i:i + 3]
            ])
        rows.append([InlineKeyboardButton("✍️ Özüm yazım", callback_data="adm:dur_custom")])
        rows.append([InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")])
        kind = "👑 VIP" if vip else "🆓 FREE"
        await safe_edit(
            query, f"➕ <b>KEY yarat ({kind})</b>\n\n1️⃣ Aktivlik müddətini seçin:",
            parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows),
        )

    elif data.startswith("adm:dur:"):
        hours = parse_duration(data.split(":", 2)[2])
        if hours is None:
            return
        context.user_data["new_hours"] = hours
        await admin_ask_uses(query, hours)

    elif data == "adm:dur_custom":
        context.user_data["adm_state"] = "create_dur"
        await safe_edit(
            query,
            "✍️ Müddəti yazın.\n\nNümunələr:\n"
            "<code>30dq</code> — 30 dəqiqə\n"
            "<code>90dq</code> — 90 dəqiqə\n"
            "<code>2s</code> — 2 saat\n"
            "<code>1.5s</code> — 1 saat 30 dəqiqə",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )

    elif data.startswith("adm:uses:"):
        hours = context.user_data.get("new_hours")
        if hours is None:
            await safe_edit(query, "Sessiya bitdi.", reply_markup=admin_back_kb())
            return
        uses = int(data.split(":", 2)[2])
        vip = context.user_data.get("new_vip", 0)
        await admin_finish_create(query, context, hours, uses, via_query=True, vip=vip)

    elif data == "adm:uses_custom":
        context.user_data["adm_state"] = "create_uses"
        await safe_edit(query, "✍️ İstifadə sayını yazın (məsələn: 25):", reply_markup=admin_back_kb())

    elif data == "adm:all_promos":
        with _db_lock:
            rows = _db.execute("SELECT * FROM promocodes ORDER BY id DESC LIMIT 15").fetchall()
        if not rows:
            text = "📋 KEY yoxdur."
        else:
            lines = []
            for p in rows:
                kind = ("🌐" if p["owner_id"] == 0 else "👤") + ("👑" if p["vip"] else "🆓")
                state = "⚪" if p["used"] or p["uses_left"] <= 0 else "🟢"
                lines.append(
                    f"{state}{kind} <code>{p['code']}</code> — {fmt_duration(p['hours'])} — qalıb: {p['uses_left']}"
                )
            text = "📋 <b>Son KEY-lər</b>\n\n" + "\n".join(lines)
        await safe_edit(query, text, parse_mode="HTML", reply_markup=admin_back_kb())

    elif data == "adm:ref_hours":
        context.user_data["adm_state"] = "ref_dur"
        current = float(get_setting("ref_hours", str(REF_HOURS)))
        await safe_edit(
            query,
            f"🆓 Hazırkı FREE müddəti: <b>{fmt_duration(current)}</b>\n\n"
            "Yeni müddəti yazın:\n<code>30dq</code>, <code>2s</code>",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )

    elif data == "adm:vip_hours":
        context.user_data["adm_state"] = "vip_dur"
        current = float(get_setting("vip_ref_hours", str(VIP_REF_HOURS)))
        await safe_edit(
            query,
            f"👑 Hazırkı VIP müddəti: <b>{fmt_duration(current)}</b>\n\n"
            "Yeni müddəti yazın:\n<code>15dq</code>, <code>30dq</code>",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )

    elif data.startswith("adm:deact:"):
        chat_id = data.split(":", 2)[2]
        deactivate_group(chat_id)
        log_admin(query.from_user.id, 'group_deactivate', chat_id)
        try:
            await bot.send_message(chat_id=chat_id, text="⛔ Bu qrupun aktivliyi admin tərəfindən dayandırıldı.")
        except Exception:
            pass
        await safe_edit(query, "✅ Qrup deaktiv edildi.", reply_markup=admin_back_kb())

    elif data.startswith("adm:post:"):
        code = data.split(":", 2)[2]
        p = get_promo(code)
        if not p:
            await safe_edit(query, "KEY tapılmadı.", reply_markup=admin_back_kb())
            return
        try:
            await bot.send_message(
                chat_id=OFFICIAL_CHANNEL_CHAT,
                text=(
                    "🎁 <b>YENİ KEY</b>\n\n"
                    f"🔑 Kod: <code>{p['code']}</code>\n"
                    f"⏳ Müddət: {fmt_duration(p['hours'])}\n"
                    f"🎟 İstifadə sayı: {p['uses_left']}\n\n"
                    "Qrupunuzda yazın:\n"
                    f"<code>/key {p['code']}</code>\n\n"
                    f"🤖 Bot: @{BOT_USERNAME}\n"
                    f"{BRAND}"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🤖 Botu aç", url=f"https://t.me/{BOT_USERNAME}")]
                ]),
            )
            await safe_edit(query, f"✅ KEY kanala göndərildi: {OFFICIAL_CHANNEL_URL}",
                            reply_markup=admin_back_kb())
        except Exception as e:
            log.error("Kanala göndərmə xətası: %s", e)
            await safe_edit(
                query,
                "❌ Kanala göndərilmədi. Botun kanalda admin olduğundan əmin olun.",
                reply_markup=admin_back_kb(),
            )


async def admin_ask_uses(query, hours: float):
    rows = [[InlineKeyboardButton(str(n), callback_data=f"adm:uses:{n}") for n in USES_PRESETS]]
    rows.append([InlineKeyboardButton("✍️ Özüm yazım", callback_data="adm:uses_custom")])
    rows.append([InlineKeyboardButton("⬅️ Admin panel", callback_data="adm:menu")])
    await safe_edit(
        query,
        f"⏳ Müddət: <b>{fmt_duration(hours)}</b>\n\n2️⃣ KEY neçə nəfər istifadə edə bilər?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(rows),
    )


async def admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    state = context.user_data.get("adm_state")
    if not state:
        return
    text = (update.message.text or "").strip()
    if await admin_text_extra(update, context, state, text):
        return

    if state == "create_dur":
        hours = parse_duration(text)
        if hours is None:
            await update.message.reply_text("❌ Düzgün yazın. Nümunə: 30dq, 2s, 1.5s")
            return
        context.user_data["new_hours"] = hours
        context.user_data.pop("adm_state", None)
        rows = [[InlineKeyboardButton(str(n), callback_data=f"adm:uses:{n}") for n in USES_PRESETS]]
        rows.append([InlineKeyboardButton("✍️ Özüm yazım", callback_data="adm:uses_custom")])
        await update.message.reply_text(
            f"⏳ Müddət: <b>{fmt_duration(hours)}</b>\n\n2️⃣ KEY neçə nəfər istifadə edə bilər?",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(rows),
        )

    elif state == "create_uses":
        hours = context.user_data.get("new_hours")
        if hours is None:
            context.user_data.pop("adm_state", None)
            await update.message.reply_text("Sessiya bitdi, /admin ilə yenidən başlayın.")
            return
        if not text.isdigit() or not (1 <= int(text) <= 100000):
            await update.message.reply_text("❌ 1 ilə 100000 arasında rəqəm yazın.")
            return
        vip = context.user_data.get("new_vip", 0)
        await admin_finish_create(update.message, context, hours, int(text), via_query=False, vip=vip)

    elif state == "ref_dur":
        hours = parse_duration(text)
        if hours is None:
            await update.message.reply_text("❌ Düzgün yazın. Nümunə: 30dq, 1s, 2.5s")
            return
        set_setting("ref_hours", str(hours))
        log_admin(update.effective_user.id, 'ref_hours', fmt_duration(hours))
        context.user_data.pop("adm_state", None)
        await update.message.reply_text(
            f"✅ FREE müddəti <b>{fmt_duration(hours)}</b> olaraq təyin edildi.",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )

    elif state == "vip_dur":
        hours = parse_duration(text)
        if hours is None:
            await update.message.reply_text("❌ Düzgün yazın. Nümunə: 15dq, 30dq")
            return
        set_setting("vip_ref_hours", str(hours))
        log_admin(update.effective_user.id, 'vip_ref_hours', fmt_duration(hours))
        context.user_data.pop("adm_state", None)
        await update.message.reply_text(
            f"✅ VIP müddəti <b>{fmt_duration(hours)}</b> olaraq təyin edildi.",
            parse_mode="HTML",
            reply_markup=admin_back_kb(),
        )


# ---------------------------------------------------------------- Callback router
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    if data == "check_sub":
        if await is_member(query.from_user.id):
            await query.answer("✅ Təsdiqləndi!")
            pending = context.user_data.pop("pending_ref", None)
            if pending:
                await process_referral(pending[0], query.from_user.id, pending[1])
            await safe_edit(
                query,
                f"🤖 <b>{BRAND}</b>\n\n"
                "TikTok canlı yayım sandıq bildirişlərini qrupunuzda avtomatik paylaşan bot.",
                reply_markup=main_menu_kb(),
                parse_mode="HTML",
            )
        else:
            await query.answer("❌ Hələ kanala qoşulmamısınız.", show_alert=True)
        return
    if not data.startswith("adm:") and not await is_member(query.from_user.id):
        await query.answer()
        await safe_edit(query, GATE_TEXT, parse_mode="HTML", reply_markup=gate_kb(),
                        disable_web_page_preview=True)
        return
    if data == "main_menu":
        await query.answer()
        await safe_edit(
            query,
            f"🤖 <b>{BRAND}</b>\n\n"
            "TikTok canlı yayım sandıq bildirişlərini qrupunuzda avtomatik paylaşan bot.",
            reply_markup=main_menu_kb(),
            parse_mode="HTML",
        )
        return
    if data.startswith("adm:"):
        await cb_admin(update, context)
        return
    if data == "referral":
        await cb_referral(update, context)
        return
    if data == "my_promos":
        await cb_my_promos(update, context)
        return
    if data == "merge_promos":
        await cb_merge_promos(update, context)
        return
    if data == "my_groups":
        await cb_my_groups(update, context)
        return
    if data == "my_stats":
        await cb_my_stats(update, context)
        return
    if data == "rules":
        await query.answer()
        await safe_edit(
            query,
            "📜 <b>Qaydalar</b>\n\n"
            "1. Şəxsi KEY yalnız sahibinə aiddir.\n"
            "2. Ümumi KEY hər istifadəçi tərəfindən bir dəfə istifadə olunur.\n"
            "3. Referal yalnız bir dəfə sayılır.\n"
            "4. Aktivlik müddəti bitəndə qrup deaktiv olur.\n"
            "5. Admin qaydaları dəyişə bilər.\n\n"
            f"📢 Rəsmi kanal: {OFFICIAL_CHANNEL_URL}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
            disable_web_page_preview=True,
        )
        return
    if data.startswith("promo_help:"):
        await cb_promo_help(update, context)
        return
    if data.startswith("promo_use:"):
        await cb_promo_use(update, context)
        return
    if data.startswith("group_status:"):
        await cb_group_status(update, context)
        return
    if data.startswith("settings:"):
        await cb_settings(update, context)
        return
    if data.startswith(("tog_box:", "tog_mor:")):
        await cb_toggle(update, context)
        return
    if data == "leaders":
        await query.answer()
        await safe_edit(
            query, leaders_text(), parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
        )
        return
    await query.answer()


# ---------------------------------------------------------------- Deaktivasiya watcher
async def expiry_watcher():
    while True:
        await asyncio.sleep(60)
        try:
            for g in groups_to_warn(WARN_MINUTES):
                mark_warned(g["chat_id"])
                try:
                    await bot.send_message(
                        chat_id=g["chat_id"],
                        text=(
                            f"⚠️ <b>Aktivlik {WARN_MINUTES} dəqiqədən az müddətdə bitəcək.</b>\n\n"
                            f"📌 Bitmə: {g['expires_at']}\n"
                            "Davam etmək üçün KEY yazın: <code>/key KOD</code>\n"
                            f"📢 Yeni KEY-lər: {OFFICIAL_CHANNEL_URL}"
                        ),
                        parse_mode="HTML",
                        disable_web_page_preview=True,
                    )
                except Exception:
                    log.warning("Xəbərdarlıq göndərilmədi (%s)", g["chat_id"])
            for g in deactivate_expired():
                try:
                    await bot.send_message(
                        chat_id=g["chat_id"],
                        text=(
                            "⏳ <b>Aktivlik müddəti bitdi.</b>\n\n"
                            "Yeni KEY ilə yenidən aktivləşdirin: <code>/key KOD</code>\n"
                            f"📢 Rəsmi kanal: {OFFICIAL_CHANNEL_URL}"
                        ),
                        parse_mode="HTML",
                        disable_web_page_preview=True,
                    )
                except Exception:
                    log.warning("Bitmə bildirişi göndərilmədi (%s)", g["chat_id"])
        except Exception:
            log.exception("Expiry watcher xətası")


# ---------------------------------------------------------------- Ehtiyat nüsxə
def make_backup_file() -> str:
    path = DB_PATH + ".backup"
    with _db_lock:
        dst = sqlite3.connect(path)
        try:
            _db.backup(dst)
        finally:
            dst.close()
    return path


async def send_backup(chat_id):
    path = await asyncio.to_thread(make_backup_file)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    with open(path, "rb") as f:
        await bot.send_document(
            chat_id=chat_id, document=f, filename=f"sandiq_{stamp}.db",
            caption=f"🗄 Baza ehtiyat nüsxəsi — {stamp}",
        )


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id) or update.effective_chat.type != "private":
        return
    try:
        await send_backup(update.effective_chat.id)
        log_admin(update.effective_user.id, "backup", "manual")
    except Exception as e:
        log.exception("Backup xətası")
        await update.message.reply_text(f"❌ Backup alınmadı: {e}")


async def backup_watcher():
    while True:
        now = datetime.now()
        nxt = now.replace(hour=3, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        await asyncio.sleep((nxt - now).total_seconds())
        try:
            await send_backup(ADMIN_ID)
            log.info("Gecə backup göndərildi")
        except Exception:
            log.exception("Gecə backup xətası")


# ---------------------------------------------------------------- Health server
async def handle_http(reader, writer):
    try:
        await reader.read(1024)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def start_health_server():
    port = int(os.getenv("PORT", "10000"))
    await asyncio.start_server(handle_http, "0.0.0.0", port)
    log.info("Health server port=%s", port)


# ---------------------------------------------------------------- Main
async def main():
    global BOT_USERNAME, VIP_SOURCE_ID
    init_db()
    await start_health_server()

    tg_app = Application.builder().token(BOT_TOKEN).build()
    tg_app.add_handler(CommandHandler("start", cmd_start))
    tg_app.add_handler(CommandHandler("key", cmd_key))
    tg_app.add_handler(CommandHandler("promo", cmd_promo))
    tg_app.add_handler(CommandHandler("admin", cmd_admin))
    tg_app.add_handler(CommandHandler("backup", cmd_backup))
    tg_app.add_handler(CallbackQueryHandler(on_callback))
    tg_app.add_handler(
        ChatMemberHandler(handle_new_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
    )
    tg_app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, admin_text)
    )
    await tg_app.initialize()

    me = await tg_app.bot.get_me()
    if not BOT_USERNAME:
        BOT_USERNAME = me.username
    log.info("Bot: @%s", me.username)

    await tg_app.bot.delete_webhook(drop_pending_updates=False)
    await tg_app.start()
    await tg_app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    log.info("Bot polling başladı")

    await userbot.start()
    await userbot.get_dialogs()
    for src in SOURCES:
        try:
            FREE_SOURCE_IDS.add(await userbot.get_peer_id(src))
        except Exception:
            log.error("FREE mənbə tapılmadı: %s", src)
    if VIP_SOURCE:
        try:
            VIP_SOURCE_ID = await userbot.get_peer_id(VIP_SOURCE)
        except Exception:
            log.error("VIP mənbə tapılmadı: %s", VIP_SOURCE)
    log.info("Userbot işləyir. FREE mənbələr: %s | VIP mənbə: %s | FREE hədəf: %s | VIP hədəf: %s",
             FREE_SOURCE_IDS, VIP_SOURCE_ID, FREE_TARGET or "-", VIP_TARGET or "-")

    asyncio.create_task(expiry_watcher())
    asyncio.create_task(backup_watcher())

    await userbot.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram dayandı")
        sys.exit(1)

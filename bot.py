"""
OLD X SANDIQ BOT — Referal + Promokod + Müddətli Aktivləşdirmə
=============================================================
1 referal = 1 saatlıq promokod
Promokod yalnız sahibinə aiddir
Promokodlar birləşdirilə bilər
Müddət bitəndə qrup deaktiv olur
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
import time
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
ADMIN_ID = int(require_env("ADMIN_ID"))
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
FOUNDER_TAG = os.getenv("FOUNDER_TAG", "@Oldx555")
REF_HOURS = float(os.getenv("REF_HOURS", "1"))        # 1 referal = neçə saat
TEST_MINUTES = int(os.getenv("TEST_MINUTES", "0"))    # 0 = test rejimi yoxdur

ADMIN_IDS = {ADMIN_ID} | {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()
}

userbot = TelegramClient(
    StringSession(SESSION_STRING), API_ID, API_HASH,
    connection_retries=None, retry_delay=5, auto_reconnect=True
)
bot = Bot(token=BOT_TOKEN)

# ---------------------------------------------------------------- SQLite
DB_PATH = os.getenv("DB_PATH", "sandiq.db")
_db_lock = threading.Lock()
_db = sqlite3.connect(DB_PATH, check_same_thread=False)
_db.row_factory = sqlite3.Row


def init_db():
    with _db_lock:
        _db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                ref_count INTEGER DEFAULT 0,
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
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT UNIQUE NOT NULL,
                title TEXT,
                owner_id INTEGER,
                activated INTEGER DEFAULT 0,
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
        _db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('ref_hours', ?)", (str(REF_HOURS),))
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


# ---------------------------------------------------------------- Promokodlar
def generate_code() -> str:
    chars = string.ascii_uppercase + string.digits
    return "OLDX-" + "".join(random.choices(chars, k=6))


def create_promo(owner_id: int, hours: float, uses: int = 1) -> str:
    code = generate_code()
    with _db_lock:
        _db.execute(
            "INSERT INTO promocodes(code, owner_id, hours, uses_left) VALUES(?, ?, ?, ?)",
            (code, owner_id, hours, uses),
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
    p = get_promo(code)
    if not p:
        return False, "Promokod tapılmadı."
    if p["owner_id"] != user_id:
        return False, "Bu promokod sizə aid deyil."
    if p["used"] or p["uses_left"] <= 0:
        return False, "Promokod artıq istifadə olunub."
    with _db_lock:
        _db.execute(
            "UPDATE promocodes SET uses_left = uses_left - 1, used = 1, used_in_chat = ? WHERE code=?",
            (str(chat_id), code),
        )
        _db.commit()
    return True, "Promokod qəbul edildi."


# ---------------------------------------------------------------- Qruplar
def get_group(chat_id) -> sqlite3.Row:
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE chat_id=?", (str(chat_id),)).fetchone()


def create_group(chat_id, title: str, owner_id: int):
    with _db_lock:
        _db.execute(
            "INSERT OR IGNORE INTO groups(chat_id, title, owner_id) VALUES(?, ?, ?)",
            (str(chat_id), title, owner_id),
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
            "UPDATE groups SET activated=1, expires_at=? WHERE chat_id=?",
            (expires.isoformat(timespec="seconds"), str(chat_id)),
        )
        _db.commit()


def deactivate_expired():
    now = datetime.now().isoformat(timespec="seconds")
    with _db_lock:
        _db.execute(
            "UPDATE groups SET activated=0 WHERE activated=1 AND expires_at IS NOT NULL AND expires_at < ?",
            (now,),
        )
        _db.commit()


def get_active_groups():
    deactivate_expired()
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE activated=1").fetchall()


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
RE_USER = re.compile(r"TT[\s\-]*ID\s*:\s*@?([\w.\-]+)", re.IGNORECASE)
RE_BOX = re.compile(r"BOX\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_MOR = re.compile(r"MOR\s*~?\s*[ÇC]ANTA\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_RATIO = re.compile(r"RATIO\s*:\s*([\d.,]+\s*x?)", re.IGNORECASE)
RE_VIEWERS = re.compile(r"ZLEY\S*\s*:\s*(\d*)", re.IGNORECASE)
RE_CHANCE = re.compile(r"[ŞS]ANS\s*:\s*%?\s*(\d+)", re.IGNORECASE)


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
    ratio_v = ratio.group(1).replace(" ", "") if ratio else "-"
    if ratio_v != "-" and not ratio_v.lower().endswith("x"):
        ratio_v += "x"
    return {
        "kind": kind,
        "username": user.group(1),
        "value": value.replace(" ", ""),
        "ratio": ratio_v,
        "viewers": (viewers.group(1) if viewers and viewers.group(1) else "0"),
        "chance": (chance.group(1) if chance else "-"),
    }


def extract_url(message):
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                return url
    return None


def build_post_text(data: dict, kind: str) -> str:
    e = lambda v: html.escape(str(v))
    value_line = (
        f"📦 Sandıq: <b>{e(data['value'])}</b>"
        if kind == "box"
        else f"🟣 Mor çanta: <b>{e(data['value'])}</b>"
    )
    return (
        "🎁 <b>TİKTOK CANLI YAYIM MÜKAFATI</b>\n\n"
        f"👤 İstifadəçi: @{e(data['username'])}\n"
        f"{value_line}\n"
        f"📊 Qazanma əmsalı: {e(data['ratio'])}\n"
        f"👁 İzləyici sayı: {e(data['viewers'])}\n"
        f"🎯 Qazanma ehtimalı: %{e(data['chance'])}\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {FOUNDER_TAG}"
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


async def process_source_message(msg_id: int):
    if msg_id in in_progress:
        return
    in_progress.add(msg_id)
    try:
        message = await userbot.get_messages(SOURCE, ids=msg_id)
        if message is None:
            return
        data = parse_message(message.raw_text or "")
        if not data:
            return
        url = extract_url(message) or f"https://www.tiktok.com/@{data['username']}/live"
        groups = get_active_groups()
        if not groups:
            log.info("Aktiv qrup yoxdur")
            return
        text = build_post_text(data, data["kind"])
        sent = 0
        for g in groups:
            if data["kind"] == "box" and not g["box_enabled"]:
                continue
            if data["kind"] == "mor" and not g["mor_enabled"]:
                continue
            try:
                await send_post(g["chat_id"], text, url)
                sent += 1
            except Exception as e:
                log.error("Xəta (%s): %s", g["chat_id"], e)
        log.info("Göndərildi: @%s → %s qrup", data["username"], sent)
    except Exception:
        log.exception("Xəta (id=%s)", msg_id)
    finally:
        in_progress.discard(msg_id)


@userbot.on(events.NewMessage(chats=SOURCE))
async def on_source_new(event):
    asyncio.create_task(process_source_message(event.message.id))


@userbot.on(events.MessageEdited(chats=SOURCE))
async def on_source_edit(event):
    asyncio.create_task(process_source_message(event.message.id))


# ---------------------------------------------------------------- Referal mesajı
def ref_code_for(user_id: int) -> str:
    return f"ref_{user_id}"


def ref_link_for(user_id: int) -> str:
    return f"https://t.me/{BOT_USERNAME}?start={ref_code_for(user_id)}"


async def give_promo_for_referral(user_id: int, ref_user_id: int):
    hours = float(get_setting("ref_hours", str(REF_HOURS)))
    code = create_promo(user_id, hours, 1)
    inc_ref_count(user_id)
    try:
        await bot.send_message(
            chat_id=user_id,
            text=(
                "🎉 <b>Təbriklər! Yeni referal qazandınız.</b>\n\n"
                "Sizin üçün avtomatik promokod yaradıldı!\n\n"
                f"🔑 Promokod: <code>{code}</code>\n"
                f"⏳ Aktivlik müddəti: {hours:g} saat\n"
                "🎟 İstifadə sayı: 1 dəfə\n"
                "📌 Status: İstifadə olunmayıb\n\n"
                "Promokodu öz Telegram qrupunuzda aktivləşdirə bilərsiniz."
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🚀 Promokodu aktivləşdir", callback_data=f"promo_use:{code}")],
                [InlineKeyboardButton("🎁 Promokodlarım", callback_data="my_promos")],
            ]),
        )
    except Exception:
        log.exception("Promokod bildirişi göndərilmədi (user=%s)", user_id)


# ---------------------------------------------------------------- Bot: qrup əlavə edilməsi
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
        [InlineKeyboardButton("🔑 Promokod aktivləşdir", callback_data=f"promo_help:{chat.id}")],
        [InlineKeyboardButton("👥 Referal gətir", callback_data="referral")],
        [InlineKeyboardButton("📊 Qrupun vəziyyəti", callback_data=f"group_status:{chat.id}")],
    ])
    text = (
        "🤖 <b>OLD X SANDIQ BOT</b>\n\n"
        "Bot qrupunuza uğurla əlavə edildi!\n\n"
        "📌 Status: Aktiv deyil\n\n"
        "TikTok normal və mor sandıq bildirişlərini aktivləşdirmək üçün promokod istifadə edin.\n\n"
        "🎁 Promokod qazanmağın iki yolu:\n"
        "👥 Referal gətir — hər referala 1 saatlıq promokod qazan.\n"
        "📢 Rəsmi kanalı izlə — gündəlik promokodlardan istifadə et.\n\n"
        "📦 Normal sandıq\n🟣 Mor sandıq\n⚡ Avtomatik paylaşım"
    )
    try:
        await bot.send_message(chat_id=chat.id, text=text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        log.exception("Salam mesajı göndərilmədi (chat=%s)", chat.id)


# ---------------------------------------------------------------- /start
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ensure_user(user.id, user.username or "")
    args = context.args

    if args and args[0].startswith("ref_"):
        ref_code = args[0]
        ref_owner_id = int(ref_code.split("_")[1]) if "_" in ref_code else 0
        if ref_owner_id and ref_owner_id != user.id:
            if add_referral(ref_code, user.id):
                await give_promo_for_referral(ref_owner_id, user.id)

    # Ana menyu
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
        [InlineKeyboardButton("👥 Referal gətir", callback_data="referral"),
         InlineKeyboardButton("🎁 Promokodlarım", callback_data="my_promos")],
        [InlineKeyboardButton("🔑 Promokod aktivləşdir", callback_data="promo_help:0")],
        [InlineKeyboardButton("🤖 Qruplarım", callback_data="my_groups"),
         InlineKeyboardButton("📊 Statistikam", callback_data="my_stats")],
        [InlineKeyboardButton("📢 Rəsmi kanallar", url="https://t.me/Oldx555"),
         InlineKeyboardButton("💬 Dəstək", url=f"https://t.me/{FOUNDER_TAG.lstrip('@')}")],
        [InlineKeyboardButton("📜 Qaydalar", callback_data="rules")],
    ])
    await update.message.reply_text(
        "🤖 <b>OLD X SANDIQ BOT</b>\n\n"
        "TikTok canlı yayım sandıq bildirişlərini qrupunuzda avtomatik paylaşan bot.\n\n"
        "Aşağıdakı menyudan istifadə edin:",
        reply_markup=kb,
        parse_mode="HTML",
    )


# ---------------------------------------------------------------- Referal mesajı
async def cb_referral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    u = ensure_user(user.id, user.username or "")
    hours = float(get_setting("ref_hours", str(REF_HOURS)))
    ref_link = ref_link_for(user.id)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Referal linkimi paylaş", url=ref_link)],
        [InlineKeyboardButton("🎁 Promokodlarım", callback_data="my_promos")],
        [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
    ])
    await query.edit_message_text(
        "👥 <b>REFERAL SİSTEMİ</b>\n\n"
        "Dostlarınızı dəvət edin və avtomatik promokod qazanın!\n\n"
        f"🎁 1 referal = {hours:g} saatlıq promokod\n\n"
        f"👥 Referal sayı: {u['ref_count']}\n"
        f"🎟 Qazanılan promokod: {len(get_user_promos(user.id))}\n"
        f"⏳ Ümumi qazanılan müddət: {u['ref_count'] * hours:g} saat\n\n"
        f"🔗 Sizin referal linkiniz:\n<code>{ref_link}</code>",
        parse_mode="HTML",
        reply_markup=kb,
        disable_web_page_preview=True,
    )


# ---------------------------------------------------------------- Promokodlarım
async def cb_my_promos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    promos = get_user_promos(user.id)
    if not promos:
        await query.edit_message_text(
            "🎁 Sizin hələ promokodunuz yoxdur.\n\n"
            "Referal gətirərək promokod qazanın.",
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
        if p["used"]:
            lines.append(f"⚪ <code>{p['code']}</code> — {p['hours']:g} saat — İstifadə edilib")
        else:
            lines.append(f"🟢 <code>{p['code']}</code> — {p['hours']:g} saat — İstifadə olunmayıb")
            active += 1
            total_hours += p["hours"]
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Promokodları birləşdir", callback_data="merge_promos")],
        [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
    ])
    await query.edit_message_text(
        f"🎁 <b>MƏNİM PROMOKODLARIM</b>\n\n" + "\n".join(lines) +
        f"\n\n🎟 Aktiv promokod: {active}\n⏳ Mövcud aktivlik müddəti: {total_hours:g} saat",
        parse_mode="HTML",
        reply_markup=kb,
    )


async def cb_merge_promos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    promos = get_user_promos(user.id, only_active=True)
    if len(promos) < 2:
        await query.edit_message_text(
            "❌ Birləşdirmək üçün ən azı 2 aktiv promokod lazımdır.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Geri", callback_data="my_promos")]]),
        )
        return
    total_hours = sum(p["hours"] for p in promos)
    with _db_lock:
        for p in promos:
            _db.execute("UPDATE promocodes SET used=1, uses_left=0 WHERE id=?", (p["id"],))
        _db.commit()
    new_code = create_promo(user.id, total_hours, 1)
    await query.edit_message_text(
        f"✅ Promokodlar birləşdirildi!\n\n"
        f"🔑 Yeni promokod: <code>{new_code}</code>\n"
        f"⏳ Müddət: {total_hours:g} saat",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Geri", callback_data="my_promos")]]),
    )


# ---------------------------------------------------------------- Promokod aktivləşdirmə
async def cb_promo_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "🔑 Promokodu aktivləşdirmək üçün qrupda belə yazın:\n\n"
        "<code>/promo KOD</code>\n\n"
        "Məsələn: <code>/promo OLDX-A7K9P2</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


async def cb_promo_use(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    code = query.data.split(":", 1)[1]
    await query.edit_message_text(
        f"🔑 Promokodu aktivləşdirmək üçün qrupda yazın:\n\n"
        f"<code>/promo {code}</code>",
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
        await query.edit_message_text(
            "🤖 Sizin hələ qrupunuz yoxdur.\n\n"
            "Botu qrupunuza əlavə edin.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
                [InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")],
            ]),
        )
        return
    lines = []
    for g in groups[:20]:
        status = "✅ Aktiv" if g["activated"] else "⏳ Gözlənilir"
        exp = ""
        if g["activated"] and g["expires_at"]:
            exp = f"\n   ⏳ Bitmə: {g['expires_at']}"
        lines.append(f"📌 <b>{html.escape(g['title'] or '-')}</b>\n   {status}{exp}")
    await query.edit_message_text(
        "🤖 <b>Qruplarım</b>\n\n" + "\n\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Ana menyu", callback_data="main_menu")]]),
    )


# ---------------------------------------------------------------- Statistika
async def cb_my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    u = ensure_user(user.id, user.username or "")
    promos = get_user_promos(user.id)
    active_promos = [p for p in promos if not p["used"]]
    total_hours = sum(p["hours"] for p in active_promos)
    await query.edit_message_text(
        "📊 <b>Statistikam</b>\n\n"
        f"👥 Referal: {u['ref_count']}\n"
        f"🎟 Ümumi promokod: {len(promos)}\n"
        f"🟢 Aktiv promokod: {len(active_promos)}\n"
        f"⏳ Mövcud müddət: {total_hours:g} saat",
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
        await query.edit_message_text("Qrup tapılmadı.")
        return
    status = "✅ Aktiv" if g["activated"] else "⏳ Gözlənilir"
    exp = f"\n⏳ Bitmə: {g['expires_at']}" if g["activated"] and g["expires_at"] else ""
    await query.edit_message_text(
        f"📊 <b>Qrupun vəziyyəti</b>\n\n"
        f"📌 Status: {status}{exp}\n"
        f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}\n"
        f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⚙️ Sandıq seçimi", callback_data=f"settings:{chat_id}")],
        ]),
    )


# ---------------------------------------------------------------- Sandıq seçimi
async def cb_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.data.split(":", 1)[1]
    g = get_group(chat_id)
    if not g:
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}", callback_data=f"tog_box:{chat_id}")],
        [InlineKeyboardButton(f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}", callback_data=f"tog_mor:{chat_id}")],
    ])
    await query.edit_message_text(
        "⚙️ <b>Sandıq seçimi</b>\n\n"
        f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}\n"
        f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}",
        parse_mode="HTML",
        reply_markup=kb,
    )


async def cb_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action, chat_id = query.data.split(":", 1)
    kind = "box" if action == "tog_box" else "mor"
    toggle_kind(chat_id, kind)
    await cb_settings(update, context)


# ---------------------------------------------------------------- /promo
async def cmd_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text("Promokodu qrupun içində yazın: /promo KOD")
        return
    if not context.args:
        await update.message.reply_text("İstifadə: /promo KOD")
        return
    code = context.args[0].strip().upper()
    p = get_promo(code)
    if not p:
        await update.message.reply_text("❌ Promokod tapılmadı.")
        return
    if p["owner_id"] != user.id:
        await update.message.reply_text("❌ Bu promokod sizə aid deyil.")
        return
    if p["used"]:
        await update.message.reply_text("❌ Promokod artıq istifadə olunub.")
        return
    ok, msg = use_promo(code, user.id, chat.id)
    if not ok:
        await update.message.reply_text(f"❌ {msg}")
        return
    activate_group(chat.id, p["hours"])
    g = get_group(chat.id)
    await update.message.reply_text(
        f"✅ <b>Promokod aktivləşdirildi!</b>\n\n"
        f"🔑 Promokod: <code>{code}</code>\n"
        f"⏳ Aktivlik: {p['hours']:g} saat\n"
        f"📌 Bitmə: {g['expires_at']}",
        parse_mode="HTML",
    )


# ---------------------------------------------------------------- Admin panel
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistika", callback_data="adm:stats")],
        [InlineKeyboardButton("➕ Promokod yarat", callback_data="adm:create_promo")],
        [InlineKeyboardButton("📋 Bütün promokodlar", callback_data="adm:all_promos")],
        [InlineKeyboardButton("⏳ Referal saatı", callback_data="adm:ref_hours")],
        [InlineKeyboardButton("📢 Kanal promokodu", callback_data="adm:channel_promo")],
    ])
    await update.message.reply_text(
        "🛠 <b>Admin paneli</b>", reply_markup=kb, parse_mode="HTML"
    )


async def cb_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("⛔ İcazə yoxdur.", show_alert=True)
        return
    await query.answer()
    data = query.data
    if data == "adm:stats":
        with _db_lock:
            users = _db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
            groups = _db.execute("SELECT COUNT(*) c FROM groups").fetchone()["c"]
            active = _db.execute("SELECT COUNT(*) c FROM groups WHERE activated=1").fetchone()["c"]
            promos = _db.execute("SELECT COUNT(*) c FROM promocodes").fetchone()["c"]
            refs = _db.execute("SELECT COUNT(*) c FROM referrals").fetchone()["c"]
        await query.edit_message_text(
            "📊 <b>Statistika</b>\n\n"
            f"👤 İstifadəçi: {users}\n"
            f"👥 Qrup: {groups}\n"
            f"✅ Aktiv qrup: {active}\n"
            f"🎟 Promokod: {promos}\n"
            f"🤝 Referal: {refs}",
            parse_mode="HTML",
        )
    elif data == "adm:ref_hours":
        await query.edit_message_text(
            f"⏳ Hazırkı referal saatı: <b>{get_setting('ref_hours', str(REF_HOURS))}</b>\n\n"
            "Yeni dəyəri yazın (məsələn `1` və ya `0.5`):",
            parse_mode="HTML",
        )
        context.user_data["adm_state"] = "ref_hours"
    elif data == "adm:create_promo":
        await query.edit_message_text(
            "➕ Promokod yaratmaq üçün format:\n\n"
            "<code>saat|istifadə_sayı</code>\n\n"
            "Məsələn: <code>1|5</code> — 1 saatlıq, 5 dəfə istifadə olunan promokod",
            parse_mode="HTML",
        )
        context.user_data["adm_state"] = "create_promo"


async def admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    state = context.user_data.get("adm_state")
    if not state:
        return
    text = update.message.text.strip()
    if state == "ref_hours":
        try:
            val = float(text.replace(",", "."))
            if val <= 0:
                raise ValueError
            set_setting("ref_hours", str(val))
            await update.message.reply_text(f"✅ Referal saatı {val:g} olaraq təyin edildi.")
        except Exception:
            await update.message.reply_text("❌ Düzgün rəqəm yazın.")
    elif state == "create_promo":
        try:
            parts = text.split("|")
            hours = float(parts[0].replace(",", "."))
            uses = int(parts[1]) if len(parts) > 1 else 1
            code = create_promo(update.effective_user.id, hours, uses)
            await update.message.reply_text(
                f"✅ Promokod yaradıldı:\n<code>{code}</code>\n"
                f"⏳ {hours:g} saat, {uses} istifadə",
                parse_mode="HTML",
            )
        except Exception:
            await update.message.reply_text("❌ Format: saat|istifadə_sayı")
    context.user_data.pop("adm_state", None)


# ---------------------------------------------------------------- Callback router
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    if data == "main_menu":
        await query.answer()
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
            [InlineKeyboardButton("👥 Referal gətir", callback_data="referral"),
             InlineKeyboardButton("🎁 Promokodlarım", callback_data="my_promos")],
            [InlineKeyboardButton("🔑 Promokod aktivləşdir", callback_data="promo_help:0")],
            [InlineKeyboardButton("🤖 Qruplarım", callback_data="my_groups"),
             InlineKeyboardButton("📊 Statistikam", callback_data="my_stats")],
            [InlineKeyboardButton("📢 Rəsmi kanallar", url="https://t.me/Oldx555"),
             InlineKeyboardButton("💬 Dəstək", url=f"https://t.me/{FOUNDER_TAG.lstrip('@')}")],
            [InlineKeyboardButton("📜 Qaydalar", callback_data="rules")],
        ])
        await query.edit_message_text(
            "🤖 <b>OLD X SANDIQ BOT</b>\n\n"
            "TikTok canlı yayım sandıq bildirişlərini qrupunuzda avtomatik paylaşan bot.",
            reply_markup=kb,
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
        await query.edit_message_text(
            "📜 <b>Qaydalar</b>\n\n"
            "1. Promokod yalnız sahibinə aiddir.\n"
            "2. Bir promokod bir dəfə istifadə olunur.\n"
            "3. Referal yalnız bir dəfə sayılır.\n"
            "4. Aktivlik müddəti bitəndə qrup deaktiv olur.\n"
            "5. Admin qaydaları dəyişə bilər.",
            parse_mode="HTML",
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


# ---------------------------------------------------------------- Deaktivasiya watcher
async def expiry_watcher():
    while True:
        await asyncio.sleep(60)
        try:
            deactivate_expired()
        except Exception:
            log.exception("Expiry watcher xətası")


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
    global BOT_USERNAME
    init_db()
    await start_health_server()

    tg_app = Application.builder().token(BOT_TOKEN).build()
    tg_app.add_handler(CommandHandler("start", cmd_start))
    tg_app.add_handler(CommandHandler("promo", cmd_promo))
    tg_app.add_handler(CommandHandler("admin", cmd_admin))
    tg_app.add_handler(CallbackQueryHandler(on_callback))
    tg_app.add_handler(
        ChatMemberHandler(handle_new_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
    )
    tg_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, admin_text))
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
    log.info("Userbot işləyir")

    asyncio.create_task(expiry_watcher())

    await userbot.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram dayandı")
        sys.exit(1)


Bu kodu resmi ele admin panel olsun admin pay saatig deqalig promokd yaratsın kanda https://t.me/oldxresmi 

Başqa ne lazım olsa de burdagam

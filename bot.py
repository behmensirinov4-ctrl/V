"""
OLD X SANDIQ BOT — Referal Sistemi + Test Rejimi + Userbot
(düzəldilmiş versiya)
==========================================================
"""

import asyncio
import html
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request

from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telegram import Bot, InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ChatMemberHandler, ContextTypes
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
DEFAULT_REF_LIMIT = int(os.getenv("DEFAULT_REF_LIMIT", "5"))
TEST_MINUTES = int(os.getenv("TEST_MINUTES", "5"))
START_TIME = time.time()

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
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT UNIQUE NOT NULL,
                title TEXT,
                owner_id INTEGER,
                activated INTEGER DEFAULT 0,
                box_enabled INTEGER DEFAULT 1,
                mor_enabled INTEGER DEFAULT 1,
                ref_code TEXT UNIQUE,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        _db.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref_code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                confirmed INTEGER DEFAULT 0,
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
        _db.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES('ref_limit', ?)",
            (str(DEFAULT_REF_LIMIT),)
        )
        _db.commit()


def get_setting(key: str) -> str:
    with _db_lock:
        row = _db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else ""


def get_group(chat_id) -> sqlite3.Row:
    with _db_lock:
        return _db.execute(
            "SELECT * FROM groups WHERE chat_id=?", (str(chat_id),)
        ).fetchone()


def get_group_by_code(code: str) -> sqlite3.Row:
    with _db_lock:
        return _db.execute(
            "SELECT * FROM groups WHERE ref_code=?", (code,)
        ).fetchone()


def create_group(chat_id, title: str, owner_id: int) -> sqlite3.Row:
    code = f"ref_{chat_id}_{owner_id}"
    with _db_lock:
        _db.execute(
            "INSERT OR IGNORE INTO groups(chat_id, title, owner_id, ref_code) VALUES(?, ?, ?, ?)",
            (str(chat_id), title, owner_id, code),
        )
        _db.commit()
    return get_group(chat_id)


def activate_group(chat_id):
    with _db_lock:
        _db.execute("UPDATE groups SET activated=1 WHERE chat_id=?", (str(chat_id),))
        _db.commit()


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


def get_all_groups():
    with _db_lock:
        return _db.execute("SELECT * FROM groups ORDER BY id DESC").fetchall()


def get_active_groups():
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE activated=1").fetchall()


def is_referral_required() -> bool:
    return (time.time() - START_TIME) > TEST_MINUTES * 60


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
        "👑 Layihənin qurucusu: @Oldx555"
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

        if is_referral_required():
            groups = get_active_groups()
            log.info("Referal rejimi: %s aktiv qrup", len(groups))
        else:
            groups = get_all_groups()
            log.info("TEST rejimi: %s qrup (referal tələb olunmur)", len(groups))

        if not groups:
            log.info("Qrup yoxdur, göndərilmədi")
            return

        text = build_post_text(data, data["kind"])
        sent_count = 0
        for g in groups:
            if data["kind"] == "box" and not g["box_enabled"]:
                continue
            if data["kind"] == "mor" and not g["mor_enabled"]:
                continue
            try:
                await send_post(g["chat_id"], text, url)
                sent_count += 1
            except Exception as e:
                log.error("Xəta (%s): %s", g["chat_id"], e)

        log.info("Göndərildi: @%s → %s qrup", data["username"], sent_count)
    except Exception:
        log.exception("Mesaj işlənərkən xəta (id=%s)", msg_id)
    finally:
        in_progress.discard(msg_id)


@userbot.on(events.NewMessage(chats=SOURCE))
async def on_source_new(event):
    log.info("Mənbədə yeni mesaj: id=%s", event.message.id)
    asyncio.create_task(process_source_message(event.message.id))


@userbot.on(events.MessageEdited(chats=SOURCE))
async def on_source_edit(event):
    asyncio.create_task(process_source_message(event.message.id))


# ---------------------------------------------------------------- Qrup əlavə edilməsi
async def handle_new_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    member = update.my_chat_member
    chat = update.effective_chat
    log.info(
        "my_chat_member gəldi: chat=%s (%s) tip=%s köhnə=%s yeni=%s",
        chat.title if chat else None, chat.id if chat else None,
        chat.type if chat else None,
        member.old_chat_member.status if member else None,
        member.new_chat_member.status if member else None,
    )
    if not chat or not member:
        return
    if chat.type not in ("group", "supergroup"):
        log.info("Qrup deyil (tip=%s), keçildi", chat.type)
        return
    if member.new_chat_member.status not in ("member", "administrator"):
        return

    owner_id = member.from_user.id if member.from_user else 0
    g = get_group(chat.id)
    if g:
        log.info("Qrup artıq bazadadır: %s (%s)", chat.title, chat.id)
        if g["activated"]:
            return   # aktiv qrupa təkrar salam yazılmır
    else:
        g = create_group(chat.id, chat.title or "", owner_id)
        log.info("Yeni qrup qeydiyyat: %s (%s)", chat.title, chat.id)
    await send_welcome(chat.id, g)


async def send_welcome(chat_id, g):
    limit = int(get_setting("ref_limit") or "5")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Referal linkimi əldə et", callback_data=f"ref_link:{chat_id}")],
        [InlineKeyboardButton("📊 Referal vəziyyətim", callback_data=f"ref_status:{chat_id}")],
    ])
    text = (
        "🤖 <b>OLD X SANDIQ BOT</b>\n\n"
        "Xoş gəlmisiniz!\n\n"
        "TikTok canlı yayım sandıqlarını artıq öz Telegram qrupunuzda avtomatik paylaşa bilərsiniz.\n\n"
        "🔒 Qrupunuz hazırda aktiv deyil.\n\n"
        f"Botu aktivləşdirmək üçün cəmi {limit} nəfər dəvət etməyiniz kifayətdir.\n\n"
        f"👥 Referal: 0/{limit}\n"
        "📌 Status: Aktivləşmə gözləyir\n\n"
        f"🎁 {limit} referal gətir — öz sandıq botun olsun!"
    )
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=kb, parse_mode="HTML")
        log.info("Salam mesajı göndərildi: %s", chat_id)
    except Exception:
        log.exception(
            "Salam mesajı göndərilmədi (chat=%s). Botun qrupda mesaj yazmaq icazəsi var?", chat_id
        )


# ---------------------------------------------------------------- /start
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    args = context.args

    if args and args[0].startswith("ref_"):
        ref_code = args[0]
        g = get_group_by_code(ref_code)
        if g and g["owner_id"] != user_id:
            if add_referral(ref_code, user_id):
                count = count_referrals(ref_code)
                limit = int(get_setting("ref_limit") or "5")
                log.info("Referal: %s → %s (%s/%s)", user_id, ref_code, count, limit)
                try:
                    await bot.send_message(
                        chat_id=g["owner_id"],
                        text=f"🎉 Yeni referal!\n\n👥 Referal: {count}/{limit}"
                    )
                except Exception:
                    pass
                if count >= limit and not g["activated"]:
                    activate_group(g["chat_id"])
                    try:
                        await bot.send_message(
                            chat_id=g["owner_id"],
                            text="🎊 Təbriklər! Qrupunuz aktivləşdirildi."
                        )
                    except Exception:
                        pass

    await update.message.reply_text(
        "🤖 OLD X SANDIQ BOT\n\n"
        "Botu qrupunuza əlavə edin və 5 referal gətirin — qrupunuz aktivləşsin!"
    )


# ---------------------------------------------------------------- Callbacks
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data.startswith("ref_link:"):
        chat_id = data.split(":", 1)[1]
        g = get_group(chat_id)
        if not g:
            await query.edit_message_text("Qrup tapılmadı.")
            return
        link = f"https://t.me/{BOT_USERNAME}?start={g['ref_code']}"
        await query.edit_message_text(
            f"🔗 Sizin xüsusi referal linkiniz:\n\n{link}\n\n"
            "Bu linki dostlarınızla paylaşın."
        )

    elif data.startswith("ref_status:"):
        chat_id = data.split(":", 1)[1]
        g = get_group(chat_id)
        if not g:
            await query.edit_message_text("Qrup tapılmadı.")
            return
        count = count_referrals(g["ref_code"])
        limit = int(get_setting("ref_limit") or "5")
        await query.edit_message_text(
            f"📊 Referal vəziyyəti\n\n"
            f"👥 Referal: {count}/{limit}\n"
            f"📌 Status: {'✅ Aktiv' if g['activated'] else '⏳ Gözlənilir'}"
        )


async def on_error(update, context: ContextTypes.DEFAULT_TYPE):
    log.error("Telegram bot xətası", exc_info=context.error)


# ---------------------------------------------------------------- Test rejimi watcher
async def test_mode_watcher():
    await asyncio.sleep(TEST_MINUTES * 60)
    log.info("⏰ Test rejimi bitdi. Referal sistemi aktivləşdi.")
    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=f"⏰ Test rejimi bitdi ({TEST_MINUTES} dəqiqə).\nArtıq yalnız aktiv qruplara mesaj göndərilir."
        )
    except Exception:
        pass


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
    tg_app.add_handler(CallbackQueryHandler(on_callback))
    tg_app.add_handler(
        ChatMemberHandler(handle_new_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
    )
    tg_app.add_error_handler(on_error)
    await tg_app.initialize()

    me = await tg_app.bot.get_me()
    if not BOT_USERNAME:
        BOT_USERNAME = me.username
    log.info("Bot: @%s", me.username)

    # Köhnə webhook və ya başqa yerdə işləyən nüsxə varsa polling işləməz
    await tg_app.bot.delete_webhook(drop_pending_updates=False)

    await tg_app.start()
    # allowed_updates MƏCBURİ: Telegram əvvəlki ayarı yadda saxlayır və
    # my_chat_member yeniliklərini göndərməyə bilər
    await tg_app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    log.info("Bot polling başladı")

    await userbot.start()
    await userbot.get_dialogs()   # kanalın ID ilə tapılması üçün vacibdir
    log.info("Userbot işləyir")

    asyncio.create_task(test_mode_watcher())

    log.info("TEST rejimi: %s dəqiqə referalsız işləyəcək", TEST_MINUTES)
    await userbot.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram dayandı")
        sys.exit(1)

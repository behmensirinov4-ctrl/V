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
DEFAULT_REF_LIMIT = int(os.getenv("DEFAULT_REF_LIMIT", "5"))
PROMO_CODE = os.getenv("PROMO_CODE", "12399").strip()   # admin promokodu
FOUNDER_TAG = os.getenv("FOUNDER_TAG", "@Oldx555")
# Əlavə adminlər üçün: ADMIN_IDS=111,222 (ADMIN_ID həmişə adminidir)
ADMIN_IDS = {ADMIN_ID} | {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()
}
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


def set_setting(key: str, value: str):
    with _db_lock:
        _db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value),
        )
        _db.commit()


def get_group_by_id(row_id: int):
    with _db_lock:
        return _db.execute("SELECT * FROM groups WHERE id=?", (row_id,)).fetchone()


def set_activated(row_id: int, value: int):
    with _db_lock:
        _db.execute("UPDATE groups SET activated=? WHERE id=?", (value, row_id))
        _db.commit()


def delete_group_row(row_id: int):
    with _db_lock:
        _db.execute("DELETE FROM groups WHERE id=?", (row_id,))
        _db.commit()


def get_stats() -> dict:
    with _db_lock:
        total = _db.execute("SELECT COUNT(*) c FROM groups").fetchone()["c"]
        active = _db.execute("SELECT COUNT(*) c FROM groups WHERE activated=1").fetchone()["c"]
        refs = _db.execute("SELECT COUNT(*) c FROM referrals").fetchone()["c"]
    return {"total": total, "active": active, "refs": refs}


def toggle_kind(chat_id, kind: str):
    """kind: 'box' və ya 'mor'. Yeni dəyəri qaytarır."""
    col = "box_enabled" if kind == "box" else "mor_enabled"
    with _db_lock:
        _db.execute(f"UPDATE groups SET {col} = 1 - {col} WHERE chat_id=?", (str(chat_id),))
        _db.commit()
    return get_group(chat_id)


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
        [InlineKeyboardButton("⚙️ Sandıq seçimi", callback_data=f"settings:{chat_id}")],
        [InlineKeyboardButton("🎟 Promokod", callback_data=f"promo_help:{chat_id}")],
    ])
    text = (
        "🤖 <b>OLD X SANDIQ BOT</b>\n"
        "<i>Rəsmi TikTok sandıq bildiriş botu</i>\n\n"
        "Xoş gəlmisiniz! Bot bu qrupa uğurla əlavə edildi.\n\n"
        "🔒 <b>Status:</b> Aktivləşmə gözləyir\n"
        f"👥 <b>Referal:</b> 0/{limit}\n\n"
        f"Qrupu aktivləşdirmək üçün {limit} nəfəri referal linkinizlə dəvət edin "
        "və ya promokod daxil edin.\n\n"
        "ℹ️ Köməkçi məlumat: /help"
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
                            text="🎊 Təbriklər! Qrupunuz aktivləşdirildi.\n\nSandıq növünü seçmək üçün qrupda /settings yazın."
                        )
                    except Exception:
                        pass

    limit = int(get_setting("ref_limit") or "5")
    await update.message.reply_text(
        "🤖 OLD X SANDIQ BOT\n\n"
        "TikTok canlı yayım sandıq bildirişlərini Telegram qrupunuzda avtomatik paylaşan rəsmi bot.\n\n"
        "📌 Necə başlamaq olar:\n"
        "1. Botu qrupunuza əlavə edin.\n"
        "2. Botu qrupda admin təyin edin.\n"
        f"3. {limit} nəfəri referal linkinizlə dəvət edin və ya promokod daxil edin.\n\n"
        "Əlavə məlumat üçün /help yazın."
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "ℹ️ <b>OLD X SANDIQ BOT — Kömək</b>\n\n"
        "/start — Bot haqqında məlumat\n"
        "/status — Qrupun aktivlik vəziyyəti\n"
        "/promo KOD — Promokod ilə aktivləşdirmə\n"
        "/settings — Normal və mor sandıq seçimi (adminlər)\n"
        "/help — Bu mesaj\n\n"
        "Bot qrupda admin olmalıdır. Sual olarsa: " + FOUNDER_TAG,
        parse_mode="HTML",
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text("Bu əmri qrupun içində yazın.")
        return
    g = get_group(chat.id)
    if not g:
        await update.effective_message.reply_text(
            "Qrup hələ qeydiyyatda deyil. Botu qrupdan çıxarıb yenidən əlavə edin."
        )
        return
    count = count_referrals(g["ref_code"])
    limit = int(get_setting("ref_limit") or "5")
    await update.effective_message.reply_text(
        "📊 <b>Qrup vəziyyəti</b>\n\n"
        f"📌 Status: {'✅ Aktiv' if g['activated'] else '⏳ Gözlənilir'}\n"
        f"👥 Referal: {count}/{limit}",
        parse_mode="HTML",
    )


# ---------------------------------------------------------------- Admin panel (ayrıca, yalnız adminlər)
def is_bot_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistika", callback_data="adm:stats"),
         InlineKeyboardButton("👥 Qruplar", callback_data="adm:groups")],
        [InlineKeyboardButton("🔢 Referal limiti", callback_data="adm:limit"),
         InlineKeyboardButton("📢 Elan göndər", callback_data="adm:bc")],
        [InlineKeyboardButton("🎟 Promokod", callback_data="adm:promo")],
    ])


def admin_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin menyusu", callback_data="adm:menu")]])


ADMIN_TITLE = "🛠 <b>Admin paneli</b>\n" + "Sahib: " + FOUNDER_TAG


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return
    if not is_bot_admin(update.effective_user.id):
        await update.effective_message.reply_text("⛔ Bu bölmə yalnız adminlər üçündür.")
        return
    context.user_data.pop("adm_state", None)
    await update.effective_message.reply_text(
        ADMIN_TITLE, reply_markup=admin_menu_kb(), parse_mode="HTML"
    )


def groups_list_kb() -> InlineKeyboardMarkup:
    rows = get_all_groups()[:20]
    buttons = []
    for r in rows:
        mark = "✅" if r["activated"] else "⏳"
        title = (r["title"] or str(r["chat_id"]))[:30]
        buttons.append([InlineKeyboardButton(f"{mark} {title}", callback_data=f"adm:g:{r['id']}")])
    buttons.append([InlineKeyboardButton("⬅️ Admin menyusu", callback_data="adm:menu")])
    return InlineKeyboardMarkup(buttons)


def group_detail(g):
    on, off = "✅ Açıq", "❌ Bağlı"
    text = (
        f"👥 <b>{html.escape(g['title'] or '-')}</b>\n\n"
        f"🆔 {g['chat_id']}\n"
        f"📌 Status: {'✅ Aktiv' if g['activated'] else '⏳ Gözlənilir'}\n"
        f"👥 Referal: {count_referrals(g['ref_code'])}/{get_setting('ref_limit')}\n"
        f"📦 Normal sandıq: {on if g['box_enabled'] else off}\n"
        f"🟣 Mor sandıq: {on if g['mor_enabled'] else off}\n"
        f"📅 Qeydiyyat: {g['created_at']}"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "⏸ Deaktiv et" if g["activated"] else "▶️ Aktiv et",
            callback_data=f"adm:ga:{g['id']}")],
        [InlineKeyboardButton("🗑 Qrupu sil", callback_data=f"adm:gd:{g['id']}")],
        [InlineKeyboardButton("⬅️ Qruplar", callback_data="adm:groups")],
    ])
    return text, kb


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_bot_admin(query.from_user.id):
        await query.answer("⛔ İcazə yoxdur.", show_alert=True)
        return
    await query.answer()
    data = query.data
    try:
        if data == "adm:menu":
            context.user_data.pop("adm_state", None)
            await query.edit_message_text(ADMIN_TITLE, reply_markup=admin_menu_kb(), parse_mode="HTML")

        elif data == "adm:stats":
            st = get_stats()
            await query.edit_message_text(
                "📊 <b>Statistika</b>\n\n"
                f"👥 Ümumi qrup: {st['total']}\n"
                f"✅ Aktiv qrup: {st['active']}\n"
                f"⏳ Gözləyən qrup: {st['total'] - st['active']}\n"
                f"🤝 Ümumi referal: {st['refs']}\n"
                f"🔢 Referal limiti: {get_setting('ref_limit')}\n"
                f"🧪 Rejim: {'Referal tələb olunur' if is_referral_required() else 'TEST (referalsız)'}",
                reply_markup=admin_back_kb(), parse_mode="HTML",
            )

        elif data == "adm:groups":
            if not get_all_groups():
                await query.edit_message_text("Qrup yoxdur.", reply_markup=admin_back_kb())
            else:
                await query.edit_message_text(
                    "👥 <b>Qruplar</b> (son 20)\nBirini seçin:",
                    reply_markup=groups_list_kb(), parse_mode="HTML",
                )

        elif data.startswith("adm:g:"):
            g = get_group_by_id(int(data.split(":")[2]))
            if not g:
                await query.edit_message_text("Qrup tapılmadı.", reply_markup=admin_back_kb())
                return
            text, kb = group_detail(g)
            await query.edit_message_text(text, reply_markup=kb, parse_mode="HTML")

        elif data.startswith("adm:ga:"):
            g = get_group_by_id(int(data.split(":")[2]))
            if g:
                set_activated(g["id"], 0 if g["activated"] else 1)
                g = get_group_by_id(g["id"])
                text, kb = group_detail(g)
                await query.edit_message_text(text, reply_markup=kb, parse_mode="HTML")

        elif data.startswith("adm:gd:"):
            delete_group_row(int(data.split(":")[2]))
            await query.edit_message_text("🗑 Qrup silindi.", reply_markup=groups_list_kb())

        elif data == "adm:limit":
            context.user_data["adm_state"] = "limit"
            await query.edit_message_text(
                f"🔢 Hazırkı referal limiti: <b>{get_setting('ref_limit')}</b>\n\n"
                "Yeni limiti rəqəmlə yazın (1-1000):",
                reply_markup=admin_back_kb(), parse_mode="HTML",
            )

        elif data == "adm:bc":
            context.user_data["adm_state"] = "bc"
            await query.edit_message_text(
                "📢 Aktiv qruplara göndəriləcək elan mətnini yazın:",
                reply_markup=admin_back_kb(),
            )

        elif data == "adm:bcgo":
            text = context.user_data.pop("bc_text", None)
            if not text:
                await query.edit_message_text("Elan tapılmadı.", reply_markup=admin_back_kb())
                return
            sent = failed = 0
            for g in get_active_groups():
                try:
                    await bot.send_message(chat_id=g["chat_id"], text=text)
                    sent += 1
                except Exception:
                    failed += 1
                    log.exception("Elan göndərilmədi (chat=%s)", g["chat_id"])
                await asyncio.sleep(0.05)
            await query.edit_message_text(
                f"📢 Elan göndərildi.\n✅ Uğurlu: {sent}\n❌ Uğursuz: {failed}",
                reply_markup=admin_back_kb(),
            )

        elif data == "adm:promo":
            await query.edit_message_text(
                f"🎟 Hazırkı promokod: <code>{html.escape(PROMO_CODE)}</code>\n\n"
                "Qrupda /promo KOD yazılanda həmin qrup referalsız aktivləşir.\n"
                "Kodu dəyişmək üçün hosting-də PROMO_CODE dəyişənini yeniləyin.",
                reply_markup=admin_back_kb(), parse_mode="HTML",
            )
    except Exception:
        log.exception("Admin panel xətası: %s", data)


async def admin_private_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin panelində mətn gözlənilən addımlar (limit, elan)."""
    user = update.effective_user
    state = context.user_data.get("adm_state")
    if not state or not is_bot_admin(user.id):
        return
    text = (update.effective_message.text or "").strip()

    if state == "limit":
        if not text.isdigit() or not (1 <= int(text) <= 1000):
            await update.effective_message.reply_text("❌ 1 ilə 1000 arasında rəqəm yazın.")
            return
        set_setting("ref_limit", text)
        context.user_data.pop("adm_state", None)
        await update.effective_message.reply_text(
            f"✅ Referal limiti {text} olaraq təyin edildi.", reply_markup=admin_back_kb()
        )

    elif state == "bc":
        context.user_data["bc_text"] = text
        context.user_data.pop("adm_state", None)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Göndər", callback_data="adm:bcgo")],
            [InlineKeyboardButton("❌ Ləğv et", callback_data="adm:menu")],
        ])
        await update.effective_message.reply_text(
            f"📢 <b>Elan önbaxışı:</b>\n\n{html.escape(text)}\n\n"
            f"Göndəriləcək aktiv qrup sayı: {len(get_active_groups())}",
            reply_markup=kb, parse_mode="HTML",
        )


# ---------------------------------------------------------------- Sandıq seçimi
def settings_text(g) -> str:
    on, off = "✅ Açıq", "❌ Bağlı"
    return (
        "⚙️ <b>Sandıq seçimi</b>\n\n"
        f"📦 Normal sandıq: {on if g['box_enabled'] else off}\n"
        f"🟣 Mor sandıq: {on if g['mor_enabled'] else off}\n\n"
        "Qrupunuza hansı bildirişlərin gələcəyini seçin."
    )


def settings_kb(chat_id, g) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"📦 Normal sandıq: {'✅' if g['box_enabled'] else '❌'}",
            callback_data=f"tog_box:{chat_id}")],
        [InlineKeyboardButton(
            f"🟣 Mor sandıq: {'✅' if g['mor_enabled'] else '❌'}",
            callback_data=f"tog_mor:{chat_id}")],
    ])


async def is_group_admin(chat_id, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        log.exception("Admin yoxlanışı xətası (chat=%s)", chat_id)
        return False


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text("Bu əmri qrupun içində yazın: /settings")
        return
    if not await is_group_admin(chat.id, user.id):
        await update.effective_message.reply_text("⛔ Bu əmr yalnız qrup adminləri üçündür.")
        return
    g = get_group(chat.id)
    if not g:
        await update.effective_message.reply_text(
            "Qrup hələ qeydiyyatda deyil. Botu qrupdan çıxarıb yenidən əlavə edin."
        )
        return
    await update.effective_message.reply_text(
        settings_text(g), reply_markup=settings_kb(chat.id, g), parse_mode="HTML"
    )


# ---------------------------------------------------------------- Promokod
async def try_promo(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str):
    chat = update.effective_chat
    user = update.effective_user
    message = update.effective_message
    if chat.type not in ("group", "supergroup"):
        await message.reply_text("Promokodu qrupun içində yazın: /promo KOD")
        return False
    if code.strip() != PROMO_CODE:
        await message.reply_text("❌ Promokod yanlışdır.")
        return False

    g = get_group(chat.id)
    if not g:
        g = create_group(chat.id, chat.title or "", user.id if user else 0)
    activate_group(chat.id)
    log.info("Promokod ilə aktivləşdi: %s (%s)", chat.title, chat.id)

    # Kodun qrupda görünməməsi üçün mesajı silməyə çalışır (admin icazəsi varsa)
    try:
        await message.delete()
    except Exception:
        pass
    try:
        await bot.send_message(
            chat_id=chat.id,
            text=(
                "✅ Promokod qəbul olundu. Qrup referalsız aktivləşdirildi.\n\n"
                "⚙️ Normal və mor sandıq seçimi üçün /settings yazın."
            ),
        )
    except Exception:
        log.exception("Promokod təsdiq mesajı göndərilmədi (chat=%s)", chat.id)
    return True


async def cmd_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.effective_message.reply_text("İstifadə: /promo KOD")
        return
    await try_promo(update, context, context.args[0])


async def on_group_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Qrupda yalnız promokodun özü yazılıbsa işləyir (bot qrupda admin olmalıdır)."""
    text = (update.effective_message.text or "").strip()
    if text == PROMO_CODE:
        await try_promo(update, context, text)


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

    elif data.startswith(("tog_box:", "tog_mor:", "settings:")):
        action, chat_id = data.split(":", 1)
        if not await is_group_admin(chat_id, query.from_user.id):
            await query.answer("⛔ Yalnız qrup adminləri dəyişə bilər.", show_alert=True)
            return
        g = get_group(chat_id)
        if not g:
            await query.edit_message_text("Qrup tapılmadı.")
            return
        if action == "tog_box":
            g = toggle_kind(chat_id, "box")
        elif action == "tog_mor":
            g = toggle_kind(chat_id, "mor")
        await query.edit_message_text(
            settings_text(g), reply_markup=settings_kb(chat_id, g), parse_mode="HTML"
        )

    elif data.startswith("promo_help:"):
        await query.answer(
            "Promokodunuz varsa, qrupda belə yazın: /promo KOD",
            show_alert=True,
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
    tg_app.add_handler(CommandHandler("promo", cmd_promo))
    tg_app.add_handler(CommandHandler("help", cmd_help))
    tg_app.add_handler(CommandHandler("status", cmd_status))
    tg_app.add_handler(CommandHandler("settings", cmd_settings))
    tg_app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.GROUPS, on_group_text)
    )
    tg_app.add_handler(CommandHandler("admin", cmd_admin))
    tg_app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^adm:"))
    tg_app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, admin_private_text)
    )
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

    # Botun rəsmi görünüşü: əmrlər menyusu və təsvir
    try:
        await tg_app.bot.set_my_commands([
            ("start", "Bot haqqında məlumat"),
            ("status", "Qrupun aktivlik vəziyyəti"),
            ("promo", "Promokod ilə aktivləşdirmə"),
            ("settings", "Normal və mor sandıq seçimi"),
            ("help", "Kömək"),
        ])
        await tg_app.bot.set_my_short_description("TikTok sandıq bildirişlərini qrupunuzda avtomatik paylaşan rəsmi bot.")
        await tg_app.bot.set_my_description(
            "OLD X SANDIQ BOT — TikTok canlı yayım sandıq bildirişlərini "
            "Telegram qrupunuzda avtomatik paylaşan rəsmi bot. "
            "Botu qrupa əlavə edin, admin təyin edin və aktivləşdirin."
        )
    except Exception:
        log.exception("Bot təsviri və əmrlər menyusu yenilənmədi")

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

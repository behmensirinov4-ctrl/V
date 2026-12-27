"""
OLD X SANDIQ BOT — Referal + Promokod + Müddətli Aktivləşdirmə + Admin panel
"""
import asyncio
import html
import json
import logging
import os
import re
import secrets
import sqlite3
import string
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telegram import InlineKeyboardMarkup as Kb, InlineKeyboardButton as Btn, Update
from telegram.error import BadRequest
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ChatMemberHandler,
    ContextTypes, MessageHandler, filters,
)

logging.basicConfig(stream=sys.stdout, level=logging.INFO,
                    format="%(asctime)s | %(levelname)s | %(message)s")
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
REF_HOURS = float(os.getenv("REF_HOURS", "1"))
CHANNEL = os.getenv("CHANNEL_ID", "@oldxresmi")
CHANNEL_URL = "https://t.me/oldxresmi"
ADMIN_IDS = {ADMIN_ID} | {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",")
    if x.lstrip("-").isdigit()
}

userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH,
                         connection_retries=None, retry_delay=5, auto_reconnect=True)

# ---------------------------------------------------------------- Baza
_db_lock = threading.RLock()
_db = sqlite3.connect(os.getenv("DB_PATH", "sandiq.db"), check_same_thread=False)
_db.row_factory = sqlite3.Row


def run(sql: str, args=()):
    with _db_lock:
        cur = _db.execute(sql, args)
        rows = cur.fetchall()
        _db.commit()
        return rows


def one(sql: str, args=()):
    rows = run(sql, args)
    return rows[0] if rows else None


def init_db():
    for sql in (
        "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT,"
        " ref_count INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')))",
        "CREATE TABLE IF NOT EXISTS promocodes (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " code TEXT UNIQUE NOT NULL, owner_id INTEGER NOT NULL, hours REAL NOT NULL,"
        " uses_left INTEGER DEFAULT 1, used INTEGER DEFAULT 0, used_in_chat TEXT,"
        " created_at TEXT DEFAULT (datetime('now')))",
        "CREATE TABLE IF NOT EXISTS groups (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " chat_id TEXT UNIQUE NOT NULL, title TEXT, owner_id INTEGER,"
        " activated INTEGER DEFAULT 0, box_enabled INTEGER DEFAULT 1,"
        " mor_enabled INTEGER DEFAULT 1, expires_at TEXT,"
        " created_at TEXT DEFAULT (datetime('now')))",
        "CREATE TABLE IF NOT EXISTS referrals (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " ref_code TEXT NOT NULL, user_id INTEGER NOT NULL,"
        " created_at TEXT DEFAULT (datetime('now')), UNIQUE(ref_code, user_id))",
        "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)",
        "CREATE TABLE IF NOT EXISTS promo_uses (code TEXT, user_id INTEGER, chat_id TEXT,"
        " UNIQUE(code, user_id))",
        "CREATE TABLE IF NOT EXISTS posted (msg_id INTEGER PRIMARY KEY)",
    ):
        run(sql)


def ref_hours() -> float:
    row = one("SELECT value FROM settings WHERE key='ref_hours'")
    return float(row["value"]) if row else REF_HOURS


def fmt(hours: float) -> str:
    h, m = divmod(round(hours * 60), 60)
    return " ".join(x for x in (f"{h} saat" if h else "", f"{m} dəqiqə" if m else "") if x) or "0 dəqiqə"


def ensure_user(user) -> sqlite3.Row:
    run("INSERT OR IGNORE INTO users(user_id, username) VALUES(?, ?)", (user.id, user.username or ""))
    return one("SELECT * FROM users WHERE user_id=?", (user.id,))


def create_promo(owner_id: int, hours: float, uses: int = 1) -> str:
    chars = string.ascii_uppercase + string.digits
    while True:
        code = "OLDX-" + "".join(secrets.choice(chars) for _ in range(6))
        if not one("SELECT 1 FROM promocodes WHERE code=?", (code,)):
            run("INSERT INTO promocodes(code, owner_id, hours, uses_left) VALUES(?, ?, ?, ?)",
                (code, owner_id, hours, uses))
            return code


def my_promos(user_id: int):
    return run("SELECT * FROM promocodes WHERE owner_id=? ORDER BY used, id DESC", (user_id,))


def get_group(chat_id):
    return one("SELECT * FROM groups WHERE chat_id=?", (str(chat_id),))


def create_group(chat_id, title: str, owner_id: int):
    run("INSERT OR IGNORE INTO groups(chat_id, title, owner_id) VALUES(?, ?, ?)",
        (str(chat_id), title, owner_id))
    run("UPDATE groups SET title=? WHERE chat_id=?", (title, str(chat_id)))


def deactivate_expired():
    run("UPDATE groups SET activated=0 WHERE activated=1 AND expires_at < ?",
        (datetime.now().isoformat(timespec="seconds"),))


def redeem(code: str, user_id: int, chat_id):
    """Kodu yoxlayır, istifadə edir və qrupu aktivləşdirir. (ok, mesaj) qaytarır."""
    with _db_lock:
        deactivate_expired()
        p = one("SELECT * FROM promocodes WHERE code=?", (code,))
        g = get_group(chat_id)
        if not p:
            return False, "Promokod tapılmadı."
        if not g:
            return False, "Qrup tapılmadı."
        if p["owner_id"] not in (0, user_id):
            return False, "Bu promokod sizə aid deyil."
        if p["used"] or p["uses_left"] <= 0:
            return False, "Promokod artıq istifadə olunub."
        if one("SELECT 1 FROM promo_uses WHERE code=? AND (user_id=? OR chat_id=?)",
               (code, user_id, str(chat_id))):
            return False, "Siz və ya bu qrup bu kodu artıq istifadə edib."
        start = datetime.now()
        if g["activated"] and g["expires_at"]:
            start = max(start, datetime.fromisoformat(g["expires_at"]))
        expires = (start + timedelta(hours=p["hours"])).isoformat(timespec="seconds")
        run("INSERT INTO promo_uses VALUES(?, ?, ?)", (code, user_id, str(chat_id)))
        run("UPDATE promocodes SET used = CASE WHEN uses_left<=1 THEN 1 ELSE 0 END,"
            " uses_left = uses_left-1, used_in_chat=? WHERE code=?", (str(chat_id), code))
        run("UPDATE groups SET activated=1, expires_at=? WHERE chat_id=?", (expires, str(chat_id)))
    return True, f"Aktivləşdirildi: {fmt(p['hours'])}\nBitmə: {expires.replace('T', ' ')}"


# ---------------------------------------------------------------- Sandıq mesajları
RE_USER = re.compile(r"TT[\s\-]*ID\s*:\s*@?([\w.\-]+)", re.IGNORECASE)
RE_BOX = re.compile(r"BOX\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_MOR = re.compile(r"MOR\s*~?\s*[ÇC]ANTA\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_RATIO = re.compile(r"RATIO\s*:\s*([\d.,]+\s*x?)", re.IGNORECASE)
RE_VIEWERS = re.compile(r"ZLEY\S*\s*:\s*(\d*)", re.IGNORECASE)
RE_CHANCE = re.compile(r"[ŞS]ANS\s*:\s*%?\s*(\d+)", re.IGNORECASE)


def parse_message(text: str):
    user, box, mor = RE_USER.search(text), RE_BOX.search(text), RE_MOR.search(text)
    if not user or not (box or mor):
        return None
    ratio, viewers, chance = RE_RATIO.search(text), RE_VIEWERS.search(text), RE_CHANCE.search(text)
    ratio_v = ratio.group(1).replace(" ", "") if ratio else "-"
    if ratio_v != "-" and not ratio_v.lower().endswith("x"):
        ratio_v += "x"
    return {
        "kind": "mor" if mor else "box",
        "username": user.group(1),
        "value": (mor or box).group(1).replace(" ", ""),
        "ratio": ratio_v,
        "viewers": (viewers.group(1) if viewers else "") or "0",
        "chance": chance.group(1) if chance else "-",
    }


def build_post_text(d: dict) -> str:
    e = {k: html.escape(str(v)) for k, v in d.items()}
    line = "📦 Sandıq" if d["kind"] == "box" else "🟣 Mor çanta"
    return (
        "🎁 <b>TİKTOK CANLI YAYIM MÜKAFATI</b>\n\n"
        f"👤 İstifadəçi: @{e['username']}\n{line}: <b>{e['value']}</b>\n"
        f"📊 Qazanma əmsalı: {e['ratio']}\n👁 İzləyici sayı: {e['viewers']}\n"
        f"🎯 Qazanma ehtimalı: %{e['chance']}\n\n━━━━━━━━━━━━━━━━━━\n\n"
        "📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {FOUNDER_TAG}"
    )


def _send_post_sync(chat_id, text: str, url: str):
    payload = {
        "chat_id": chat_id, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": {"inline_keyboard": [[{"text": "🔗 CANLI YAYIMA KEÇ", "url": url}]]},
    }
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Bot API {e.code}: {e.read().decode(errors='replace')}")


in_progress = set()


async def process_source_message(message):
    if message.id in in_progress or one("SELECT 1 FROM posted WHERE msg_id=?", (message.id,)):
        return
    data = parse_message(message.raw_text or "")
    if not data:
        return
    in_progress.add(message.id)
    try:
        url = next((b.url for row in message.buttons or [] for b in row if getattr(b, "url", None)),
                   f"https://www.tiktok.com/@{data['username']}/live")
        deactivate_expired()
        column = "box_enabled" if data["kind"] == "box" else "mor_enabled"
        sent = 0
        for g in run(f"SELECT * FROM groups WHERE activated=1 AND {column}=1"):
            try:
                await asyncio.to_thread(_send_post_sync, g["chat_id"], build_post_text(data), url)
                sent += 1
            except Exception as e:
                log.error("Xəta (%s): %s", g["chat_id"], e)
        if sent:  # redaktə olunanda təkrar göndərilməsin
            run("INSERT OR IGNORE INTO posted VALUES(?)", (message.id,))
        log.info("Göndərildi: @%s → %s qrup", data["username"], sent)
    finally:
        in_progress.discard(message.id)


@userbot.on(events.NewMessage(chats=SOURCE))
@userbot.on(events.MessageEdited(chats=SOURCE))
async def on_source(event):
    await process_source_message(event.message)


# ---------------------------------------------------------------- Menyular
def back(data: str = "main_menu"):
    return [Btn("⬅️ Geri", callback_data=data)]


def main_menu():
    return Kb([
        [Btn("➕ Botu qrupa əlavə et", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
        [Btn("👥 Referal gətir", callback_data="referral"), Btn("🎁 Promokodlarım", callback_data="my_promos")],
        [Btn("🔑 Promokod aktivləşdir", callback_data="promo_help")],
        [Btn("🤖 Qruplarım", callback_data="my_groups"), Btn("📊 Statistikam", callback_data="my_stats")],
        [Btn("📢 Rəsmi kanal", url=CHANNEL_URL),
         Btn("💬 Dəstək", url=f"https://t.me/{FOUNDER_TAG.lstrip('@')}")],
        [Btn("📜 Qaydalar", callback_data="rules")],
    ])


def group_menu(chat_id):
    return Kb([
        [Btn("🔑 Promokod aktivləşdir", callback_data=f"ghelp:{chat_id}")],
        [Btn("👥 Referal gətir", callback_data="gref")],
        [Btn("📊 Qrupun vəziyyəti", callback_data=f"group_status:{chat_id}")],
    ])


def admin_menu():
    return Kb([
        [Btn("📊 Statistika", callback_data="adm:stats"), Btn("👥 Qruplar", callback_data="adm:groups")],
        [Btn("⏳ Saatlıq kod", callback_data="adm:new:h"), Btn("⏱ Dəqiqəlik kod", callback_data="adm:new:m")],
        [Btn("📢 Kanala saatlıq", callback_data="adm:chan:h"),
         Btn("📢 Kanala dəqiqəlik", callback_data="adm:chan:m")],
        [Btn("📋 Kodlar", callback_data="adm:list"), Btn("🗑 Kod sil", callback_data="adm:del")],
        [Btn("🎁 Referal saatı", callback_data="adm:ref")],
    ])


MAIN_TEXT = ("🤖 <b>OLD X SANDIQ BOT</b>\n\nTikTok canlı yayım sandıq bildirişlərini "
             "qrupunuzda avtomatik paylaşan bot.\n\nAşağıdakı menyudan istifadə edin:")
GROUP_TEXT = ("🤖 <b>OLD X SANDIQ BOT</b>\n\nSandıq bildirişlərini aktivləşdirmək üçün "
              "promokod istifadə edin:\n<code>/promo KOD</code>")


async def show(q, text: str, rows):
    try:
        await q.edit_message_text(text, parse_mode="HTML", disable_web_page_preview=True,
                                  reply_markup=rows if isinstance(rows, Kb) else Kb(rows))
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


# ---------------------------------------------------------------- Komandalar
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user, message = update.effective_chat, update.effective_user, update.effective_message
    if chat.type != "private":
        create_group(chat.id, chat.title or "", user.id)
        await message.reply_text(GROUP_TEXT, parse_mode="HTML", reply_markup=group_menu(chat.id))
        return
    is_new = not one("SELECT 1 FROM users WHERE user_id=?", (user.id,))
    ensure_user(user)
    arg = context.args[0] if context.args else ""
    match = re.fullmatch(r"ref_(\d+)", arg)
    if is_new and match:  # yalnız yeni istifadəçi referal sayılır
        owner = int(match.group(1))
        if owner != user.id and one("SELECT 1 FROM users WHERE user_id=?", (owner,)):
            run("INSERT OR IGNORE INTO referrals(ref_code, user_id) VALUES(?, ?)", (arg, user.id))
            run("UPDATE users SET ref_count = ref_count + 1 WHERE user_id=?", (owner,))
            hours = ref_hours()
            code = create_promo(owner, hours)
            try:
                await context.bot.send_message(
                    owner, f"🎉 Yeni referal!\n\n🔑 <code>{code}</code>\n⏳ {fmt(hours)}",
                    parse_mode="HTML",
                    reply_markup=Kb([[Btn("🚀 Aktivləşdir", callback_data=f"promo_use:{code}")]]))
            except Exception:
                log.exception("Referal bildirişi göndərilmədi")
    await message.reply_text(MAIN_TEXT, parse_mode="HTML", reply_markup=main_menu())


async def cmd_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user, message = update.effective_chat, update.effective_user, update.effective_message
    if chat.type not in ("group", "supergroup"):
        await message.reply_text("Promokodu qrupun içində yazın: /promo KOD")
        return
    if not context.args:
        await message.reply_text("İstifadə: /promo KOD")
        return
    create_group(chat.id, chat.title or "", user.id)
    ok, msg = redeem(context.args[0].strip().upper(), user.id, chat.id)
    await message.reply_text(("✅ " if ok else "❌ ") + msg)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS or update.effective_chat.type != "private":
        return
    context.user_data.pop("adm", None)
    await update.effective_message.reply_text("🛠 Admin paneli", reply_markup=admin_menu())


async def on_added(update: Update, context: ContextTypes.DEFAULT_TYPE):
    m, chat = update.my_chat_member, update.effective_chat
    if chat.type not in ("group", "supergroup"):
        return
    if m.new_chat_member.status in ("left", "kicked"):
        run("UPDATE groups SET activated=0, expires_at=expires_at WHERE chat_id=?", (str(chat.id),))
        return
    old = get_group(chat.id)
    create_group(chat.id, chat.title or "", old["owner_id"] if old else m.from_user.id)
    if old and old["expires_at"] and old["expires_at"] > datetime.now().isoformat(timespec="seconds"):
        run("UPDATE groups SET activated=1 WHERE chat_id=?", (str(chat.id),))
    if m.old_chat_member.status in ("left", "kicked"):
        await context.bot.send_message(chat.id, GROUP_TEXT, parse_mode="HTML",
                                       reply_markup=group_menu(chat.id))


# ---------------------------------------------------------------- Admin
async def admin_button(q, context, parts):
    action = parts[1]
    context.user_data.pop("adm", None)
    deactivate_expired()
    if action == "stats":
        c = lambda sql: one(sql)[0]
        text = (f"👤 İstifadəçi: {c('SELECT COUNT(*) FROM users')}\n"
                f"👥 Qrup: {c('SELECT COUNT(*) FROM groups')}\n"
                f"✅ Aktiv qrup: {c('SELECT COUNT(*) FROM groups WHERE activated=1')}\n"
                f"🎟 Promokod: {c('SELECT COUNT(*) FROM promocodes')}\n"
                f"🤝 Referal: {c('SELECT COUNT(*) FROM referrals')}")
    elif action == "groups":
        rows = run("SELECT * FROM groups ORDER BY activated DESC, id DESC LIMIT 20")
        text = "\n".join(f"{'✅' if g['activated'] else '❌'} {html.escape(g['title'] or '-')}"
                         for g in rows) or "Qrup yoxdur."
    elif action == "list":
        rows = run("SELECT * FROM promocodes WHERE used=0 ORDER BY id DESC LIMIT 25")
        text = "\n".join(f"<code>{p['code']}</code> — {fmt(p['hours'])} — qalıq: {p['uses_left']}"
                         for p in rows) or "Aktiv kod yoxdur."
    elif action in ("new", "chan"):
        context.user_data["adm"] = (action, parts[2])
        unit = "saat" if parts[2] == "h" else "dəqiqə"
        text = f"İki rəqəm yazın: {unit} və istifadə sayı.\nMəsələn: <code>2 10</code>"
    elif action == "del":
        context.user_data["adm"] = ("del", "")
        text = "Silmək istədiyiniz kodu yazın:"
    else:
        context.user_data["adm"] = ("ref", "")
        text = f"1 referal = {fmt(ref_hours())}\nYeni dəyəri saatla yazın (məs: 0.5):"
    await show(q, text, admin_menu())


async def admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state, message = context.user_data.get("adm"), update.effective_message
    if not state:
        return
    action, unit = state
    text = message.text.strip()
    try:
        if action == "del":
            code = text.upper()
            found = one("SELECT 1 FROM promocodes WHERE code=? AND used=0", (code,))
            run("UPDATE promocodes SET used=1, uses_left=0 WHERE code=?", (code,))
            reply = "✅ Kod ləğv edildi." if found else "❌ Aktiv kod tapılmadı."
        elif action == "ref":
            value = float(text.replace(",", "."))
            if not 0 < value <= 720:
                raise ValueError
            run("INSERT OR REPLACE INTO settings VALUES('ref_hours', ?)", (str(value),))
            reply = f"✅ 1 referal = {fmt(value)}"
        else:
            amount, uses = (int(x) for x in text.split())
            hours = amount if unit == "h" else amount / 60
            if not (0 < hours <= 720 and 0 < uses <= 10000):
                raise ValueError
            code = create_promo(0, hours, uses)  # 0 = hamı üçün kod
            reply = f"✅ Kod: <code>{code}</code>\n⏳ {fmt(hours)}\n🎟 {uses} istifadə"
            if action == "chan":
                try:
                    await context.bot.send_message(
                        CHANNEL,
                        f"🎁 <b>YENİ PROMOKOD</b>\n\n<code>/promo {code}</code>\n\n"
                        f"⏳ {fmt(hours)}\n🎟 İstifadə sayı: {uses}", parse_mode="HTML")
                    reply += "\n\n📢 Kanalda paylaşıldı."
                except Exception as e:
                    reply += f"\n\n❌ Kanala göndərilmədi: {html.escape(str(e))}"
    except ValueError:
        await message.reply_text("❌ Format səhvdir. Yenidən yazın.", reply_markup=admin_menu())
     

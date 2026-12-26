"""
OLD X SANDIQ BOT
================
1) Userbot (Telethon, SESSION_STRING) mənbə kanalı izləyir.
2) BOX və ya MOR~ÇANTA olan mesaj gələndə məlumatları regex ilə çıxarır,
   "Yayına Git" düyməsinin linkini 20 saniyəyə qədər gözləyir, SQLite-a yazır.
3) Bot (BOT_TOKEN) hədəf kanallara 🔗 CANLI YAYIMA KEÇ düyməsi ilə göndərir:
   BOX -> BOX_CHAT_ID (SANDIQ AZ), MOR -> MOR_CHAT_ID (MOR SANDIQ AZ).
4) Eyni istifadəçi + eyni dəyər təkrar gələndə göndərilmir.
5) Admin menyusu (/start): bazadan son 20 paylaşım, yenidən paylaş / sil.
6) Test: "123" yazanda hər iki kanala test mesajı gedir (yalnız admin).

Environment dəyişənləri (məcburi):
  API_ID, API_HASH, SESSION_STRING, BOT_TOKEN,
  SOURCE_CHAT_ID, BOX_CHAT_ID, MOR_CHAT_ID, ADMIN_ID
İstəyə bağlı:
  DB_PATH (standart sandiq.db), BUTTON_WAIT_SECONDS (20),
  BUTTON_LABEL ("🔗 CANLI YAYIMA KEÇ"), FOUNDER_TAG ("@Oldx555"),
  TEST_ANYONE (1 olsa "123" hər kəs üçün işləyir), PORT (Render üçün)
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
import urllib.error
import urllib.request

from telethon import Button, TelegramClient, events
from telethon.sessions import StringSession

# ------------------------------------------------------------------ Log
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("sandiq")


# ------------------------------------------------------------------ Ayarlar
def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        log.error("Environment dəyişəni boşdur və ya yoxdur: %s", name)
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
BOX_CHAT = parse_chat(require_env("BOX_CHAT_ID"))
MOR_CHAT = parse_chat(require_env("MOR_CHAT_ID"))
ADMIN_ID = int(require_env("ADMIN_ID"))

DB_PATH = os.getenv("DB_PATH", "sandiq.db")
BUTTON_WAIT_SECONDS = float(os.getenv("BUTTON_WAIT_SECONDS", "20"))
BUTTON_LABEL = os.getenv("BUTTON_LABEL", "🔗 CANLI YAYIMA KEÇ")
FOUNDER_TAG = os.getenv("FOUNDER_TAG", "@Oldx555")
TEST_ANYONE = os.getenv("TEST_ANYONE", "0") == "1"
POLL_INTERVAL = 1.5

try:
    _session = StringSession(SESSION_STRING)
except Exception:
    log.error("SESSION_STRING yanlışdır. Yeni sessiya sətri yaradıb yeniləyin.")
    sys.exit(1)

userbot = TelegramClient(_session, API_ID, API_HASH, connection_retries=None, retry_delay=5, auto_reconnect=True)
bot = TelegramClient(StringSession(), API_ID, API_HASH, connection_retries=None, retry_delay=5, auto_reconnect=True)


# ------------------------------------------------------------------ Baza (SQLite)
_db_lock = threading.Lock()
_db = sqlite3.connect(DB_PATH, check_same_thread=False)
_db.row_factory = sqlite3.Row
with _db_lock:
    _db.execute(
        """
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,              -- 'box' və ya 'mor'
            username TEXT NOT NULL,
            value TEXT NOT NULL,             -- məsələn 20/16
            ratio TEXT,
            viewers TEXT,
            chance TEXT,
            url TEXT,
            source_msg_id INTEGER,
            chat_id TEXT,
            sent_msg_id INTEGER,
            deleted INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(kind, username, value)
        )
        """
    )
    _db.commit()


def db_reserve(data: dict):
    """Yeni qeyd yaradır. Dublikatdırsa None qaytarır."""
    with _db_lock:
        cur = _db.execute(
            """INSERT OR IGNORE INTO posts
               (kind, username, value, ratio, viewers, chance, url, source_msg_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (data["kind"], data["username"], data["value"], data["ratio"],
             data["viewers"], data["chance"], data["url"], data["source_msg_id"]),
        )
        _db.commit()
        return cur.lastrowid if cur.rowcount else None


def db_release(post_id: int):
    with _db_lock:
        _db.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        _db.commit()


def db_set_sent(post_id: int, chat_id, msg_id):
    with _db_lock:
        _db.execute("UPDATE posts SET chat_id = ?, sent_msg_id = ? WHERE id = ?", (str(chat_id), msg_id, post_id))
        _db.commit()


def db_get(post_id: int):
    with _db_lock:
        return _db.execute("SELECT * FROM posts WHERE id = ? AND deleted = 0", (post_id,)).fetchone()


def db_last(limit: int = 20):
    with _db_lock:
        return _db.execute("SELECT * FROM posts WHERE deleted = 0 ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def db_soft_delete(post_id: int):
    with _db_lock:
        _db.execute("UPDATE posts SET deleted = 1 WHERE id = ?", (post_id,))
        _db.commit()


# ------------------------------------------------------------------ Mesajın təhlili
RE_USER = re.compile(r"TT[\s\-]*ID\s*:\s*@?([\w.\-]+)", re.IGNORECASE)
RE_BOX = re.compile(r"BOX\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_MOR = re.compile(r"MOR\s*~?\s*[ÇC]ANTA\s*:\s*(\d+\s*/\s*\d+)", re.IGNORECASE)
RE_RATIO = re.compile(r"RATIO\s*:\s*([\d.,]+\s*x?)", re.IGNORECASE)
RE_VIEWERS = re.compile(r"ZLEY\S*\s*:\s*(\d*)", re.IGNORECASE)
RE_CHANCE = re.compile(r"[ŞS]ANS\s*:\s*%?\s*(\d+)", re.IGNORECASE)


def parse_message(text: str):
    """BOX və ya MOR~ÇANTA varsa məlumatları qaytarır, yoxdursa None."""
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


async def wait_for_url(msg_id: int):
    """Düymə linkini 20 saniyəyə qədər gözləyir."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BUTTON_WAIT_SECONDS
    message = None
    while True:
        message = await userbot.get_messages(SOURCE, ids=msg_id)
        if message is None:
            return None, None
        url = extract_url(message)
        if url:
            return message, url
        if loop.time() >= deadline:
            return message, None
        await asyncio.sleep(POLL_INTERVAL)


# ------------------------------------------------------------------ Mesajın görünüşü
def build_post_text(p) -> str:
    e = lambda v: html.escape(str(v))
    value_line = (
        f"📦 Sandıq: <b>{e(p['value'])}</b>" if p["kind"] == "box"
        else f"🟣 Mor çanta: <b>{e(p['value'])}</b>"
    )
    return (
        "🎁 <b>TİKTOK CANLI YAYIM MÜKAFATI</b>\n\n"
        f"👤 İstifadəçi: @{e(p['username'])}\n"
        f"{value_line}\n"
        f"📊 Qazanma əmsalı: {e(p['ratio'])}\n"
        f"👁 İzləyici sayı: {e(p['viewers'])}\n"
        f"🎯 Qazanma ehtimalı: %{e(p['chance'])}\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {e(FOUNDER_TAG)}"
    )


def target_chat(kind: str):
    return BOX_CHAT if kind == "box" else MOR_CHAT


def live_url(p) -> str:
    return p["url"] or f"https://www.tiktok.com/@{p['username']}/live"


# ------------------------------------------------------------------ Bot API (HTTP)
# Kanala göndərmə və silmə birbaşa Bot API ilə edilir (kanal ID ilə ən etibarlı yol).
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
    for attempt in range(1, 4):
        try:
            return await bot_api("sendMessage", {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": {"inline_keyboard": [[{"text": BUTTON_LABEL, "url": url}]]},
            })
        except Exception:
            log.exception("Kanala göndərmə xətası (cəhd %s/3), chat=%s", attempt, chat_id)
            if attempt == 3:
                raise
            await asyncio.sleep(3 * attempt)


# ------------------------------------------------------------------ Userbot: mənbədən oxu və göndər
in_progress = set()


async def process_source_message(msg_id: int):
    if msg_id in in_progress:
        return
    in_progress.add(msg_id)
    try:
        message = await userbot.get_messages(SOURCE, ids=msg_id)
        if message is None:
            return
        # Mesaj BOX/MOR deyilsə, boş yerə gözləməyək
        if not parse_message(message.raw_text or ""):
            return
        message, url = await wait_for_url(msg_id)
        if message is None:
            return
        data = parse_message(message.raw_text or "")
        if not data:
            return
        data["url"] = url
        data["source_msg_id"] = msg_id
        if not url:
            log.warning("Düymə linki tapılmadı, TikTok profil linki istifadə olunur (id=%s)", msg_id)

        post_id = db_reserve(data)
        if post_id is None:
            log.info("Dublikat, göndərilmədi: %s %s %s", data["kind"], data["username"], data["value"])
            return
        try:
            chat = target_chat(data["kind"])
            row = db_get(post_id)
            sent = await send_post(chat, build_post_text(row), live_url(row))
            db_set_sent(post_id, chat, sent["message_id"])
            log.info("Göndərildi: %s @%s %s -> %s", data["kind"], data["username"], data["value"], chat)
        except Exception:
            db_release(post_id)   # göndərilməyibsə, sonra yenidən cəhd olunsun
            raise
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


# ------------------------------------------------------------------ Bot: admin menyusu və test
def is_admin(user_id) -> bool:
    return user_id == ADMIN_ID


def menu_buttons():
    return [[Button.inline("📚 Bazadan paylaş", b"list")]]


@bot.on(events.NewMessage(pattern=r"^/start"))
async def bot_start(event):
    if not event.is_private:
        return
    if not is_admin(event.sender_id):
        await event.respond("Bu bot yalnız admin üçündür.")
        return
    await event.respond("🛠 <b>Admin menyusu</b>", buttons=menu_buttons(), parse_mode="html")


@bot.on(events.CallbackQuery())
async def bot_callbacks(event):
    if not is_admin(event.sender_id):
        await event.answer("İcazə yoxdur.", alert=True)
        return
    data = event.data.decode()
    try:
        if data == "menu":
            await event.edit("🛠 <b>Admin menyusu</b>", buttons=menu_buttons(), parse_mode="html")

        elif data == "list":
            rows = db_last(20)
            if not rows:
                await event.edit("Baza boşdur.", buttons=[[Button.inline("⬅️ Geri", b"menu")]])
                return
            buttons = []
            for r in rows:
                icon = "📦" if r["kind"] == "box" else "🟣"
                buttons.append([Button.inline(f"{icon} @{r['username']} {r['value']}", f"p:{r['id']}".encode())])
            buttons.append([Button.inline("⬅️ Geri", b"menu")])
            await event.edit("📚 <b>Son 20 paylaşım</b>\nBirini seçin:", buttons=buttons, parse_mode="html")

        elif data.startswith("p:"):
            row = db_get(int(data[2:]))
            if not row:
                await event.answer("Tapılmadı.", alert=True)
                return
            buttons = [
                [Button.inline("♻️ Yenidən paylaş", f"re:{row['id']}".encode()),
                 Button.inline("🗑 Sil", f"del:{row['id']}".encode())],
                [Button.inline("⬅️ Siyahı", b"list")],
            ]
            await event.edit(build_post_text(row), buttons=buttons, parse_mode="html", link_preview=False)

        elif data.startswith("re:"):
            row = db_get(int(data[3:]))
            if not row:
                await event.answer("Tapılmadı.", alert=True)
                return
            sent = await send_post(target_chat(row["kind"]), build_post_text(row), live_url(row))
            db_set_sent(row["id"], target_chat(row["kind"]), sent["message_id"])
            await event.answer("✅ Yenidən paylaşıldı.", alert=True)

        elif data.startswith("del:"):
            row = db_get(int(data[4:]))
            if not row:
                await event.answer("Tapılmadı.", alert=True)
                return
            if row["chat_id"] and row["sent_msg_id"]:
                try:
                    await bot_api("deleteMessage", {"chat_id": row["chat_id"], "message_id": row["sent_msg_id"]})
                except Exception:
                    log.warning("Kanaldakı mesaj silinə bilmədi (id=%s)", row["id"])
            db_soft_delete(row["id"])
            await event.answer("🗑 Silindi.", alert=True)
            rows = db_last(20)
            buttons = [[Button.inline(f"{'📦' if r['kind']=='box' else '🟣'} @{r['username']} {r['value']}",
                                      f"p:{r['id']}".encode())] for r in rows]
            buttons.append([Button.inline("⬅️ Geri", b"menu")])
            await event.edit("📚 <b>Son 20 paylaşım</b>\nBirini seçin:", buttons=buttons, parse_mode="html")
    except Exception:
        log.exception("Admin menyusunda xəta: %s", data)
        try:
            await event.answer("Xəta baş verdi, loglara baxın.", alert=True)
        except Exception:
            pass


@bot.on(events.NewMessage(pattern=r"^\s*123\s*$"))
async def bot_test(event):
    if not (TEST_ANYONE or is_admin(event.sender_id)):
        return
    sample = {
        "username": "test_user", "ratio": "1.00x", "viewers": "123", "chance": "100",
    }
    results = []
    for kind, chat, value in (("box", BOX_CHAT, "20/16"), ("mor", MOR_CHAT, "100/100")):
        p = dict(sample, kind=kind, value=value, url="https://www.tiktok.com/")
        try:
            await send_post(chat, "🧪 <b>TEST</b>\n\n" + build_post_text(p), p["url"])
            results.append(f"✅ {kind.upper()} kanalı")
        except Exception as e:
            results.append(f"❌ {kind.upper()} kanalı: {e}")
    await event.respond("\n".join(results))


# ------------------------------------------------------------------ Render sağlamlıq serveri
async def handle_http(reader, writer):
    try:
        await reader.read(1024)
        body = b"OK"
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\nConnection: close\r\n\r\n" + body)
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def start_health_server():
    port = int(os.getenv("PORT", "10000"))
    await asyncio.start_server(handle_http, "0.0.0.0", port)
    log.info("Sağlamlıq serveri işə düşdü, port=%s", port)


# ------------------------------------------------------------------ Başlatma
async def main():
    await start_health_server()

    await userbot.start()
    me = await userbot.get_me()
    log.info("Userbot daxil oldu: %s (id=%s)", me.first_name, me.id)
    await userbot.get_dialogs()
    try:
        src = await userbot.get_entity(SOURCE)
        log.info("Mənbə kanal: %s", getattr(src, "title", SOURCE))
    except Exception:
        log.exception("Mənbə kanal tapılmadı. Hesabın kanalda üzv olduğunu və SOURCE_CHAT_ID-ni yoxlayın.")
        sys.exit(1)

    await bot.start(bot_token=BOT_TOKEN)
    bme = await bot.get_me()
    log.info("Bot daxil oldu: @%s", bme.username)

    log.info("Sistem işləyir. Mənbə izlənilir...")
    await asyncio.gather(userbot.run_until_disconnected(), bot.run_until_disconnected())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram xəta ilə dayandı")
        sys.exit(1)

"""
OLD X SANDIQ BOT — Userbot + SQLite baza + Admin menyu

- Mənbədən BOX / MOR~ÇANTA mesajlarını oxuyur
- Hər ikisini hədəf kanallara göndərir
- Eyni zamanda SQLite bazasına yazır
- Admin menyusundan bazadakı məlumatları yenidən paylaşa bilir
- İstənilən yerdə "123" yazanda hər iki kanala test mesajı gedir
"""

import asyncio
import io
import logging
import os
import re
import sqlite3
import sys
import time
from collections import OrderedDict
from datetime import datetime

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession
from telethon.tl.types import MessageMediaWebPage
from telegram import Bot, Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.error import RetryAfter
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("userbot")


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
ADMIN_ID = int(require_env("ADMIN_ID"))
SOURCE = parse_chat(require_env("SOURCE_CHAT_ID"))
TARGET_BOX = parse_chat(require_env("TARGET_BOX_ID"))
TARGET_MOR = parse_chat(require_env("TARGET_MOR_ID"))
BUTTON_WAIT_SECONDS = float(os.getenv("BUTTON_WAIT_SECONDS", "20"))
POLL_INTERVAL = 1.5

OWNER_TAG = "@Oldx555"
BUTTON_TEXT = "🔗 CANLI YAYIMA KEÇ"
DB_PATH = "sandiq.db"

userbot = TelegramClient(
    StringSession(SESSION_STRING),
    API_ID,
    API_HASH,
    connection_retries=None,
    retry_delay=5,
    auto_reconnect=True,
)
bot = Bot(token=BOT_TOKEN)

MAX_SEEN = 5000
seen: "OrderedDict[int, bool]" = OrderedDict()
in_progress: set = set()
START_TIME = time.time()


def mark_seen(msg_id: int) -> None:
    seen[msg_id] = True
    while len(seen) > MAX_SEEN:
        seen.popitem(last=False)


# ---------------------------------------------------------------- SQLite baza
def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                username TEXT NOT NULL,
                box TEXT NOT NULL,
                ratio TEXT NOT NULL,
                watchers TEXT NOT NULL,
                chance TEXT NOT NULL,
                live_url TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


def save_post(kind, username, box, ratio, watchers, chance, live_url):
    with db() as conn:
        conn.execute(
            """INSERT INTO posts(kind, username, box, ratio, watchers, chance, live_url, created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                kind, username, box, ratio, watchers, chance,
                live_url or "", datetime.now().isoformat(timespec="seconds")
            ),
        )
        conn.commit()


def get_posts(limit=20):
    with db() as conn:
        return conn.execute(
            "SELECT * FROM posts ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()


def get_post(post_id):
    with db() as conn:
        return conn.execute(
            "SELECT * FROM posts WHERE id=?", (post_id,)
        ).fetchone()


def delete_post(post_id):
    with db() as conn:
        conn.execute("DELETE FROM posts WHERE id=?", (post_id,))
        conn.commit()


def post_exists(username, box):
    with db() as conn:
        return conn.execute(
            "SELECT 1 FROM posts WHERE username=? AND box=?",
            (username, box),
        ).fetchone() is not None


# ---------------------------------------------------------------- Köməkçilər
def extract_url_buttons(message):
    result = []
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                result.append(url)
    return result


def parse_data(raw_text: str, mode: str):
    user_match = re.search(r"TT-ID:\s*(@\w+)", raw_text, re.IGNORECASE)
    user = user_match.group(1) if user_match else "Naməlum"

    ratio_match = re.search(r"RATIO:\s*([0-9.]+x)", raw_text, re.IGNORECASE)
    ratio = ratio_match.group(1) if ratio_match else "0.00x"

    watcher_match = re.search(r"İZLEYİCİ:\s*([0-9]+)", raw_text, re.IGNORECASE)
    watchers = watcher_match.group(1) if watcher_match else "0"

    chance_match = re.search(r"ŞANS:\s*(%[0-9]+)", raw_text, re.IGNORECASE)
    chance = chance_match.group(1) if chance_match else "%0"

    if mode == "BOX":
        box_match = re.search(r"BOX\s*[:\-]?\s*([0-9]+\s*/\s*[0-9]+)", raw_text, re.IGNORECASE)
        box = box_match.group(1).replace(" ", "") if box_match else "0/0"
    else:
        box_match = re.search(
            r"(?:MOR\s*[~\-]?\s*ÇANTA|ÇANTA|SANDIQ|SANDIK)\s*[:\-]?\s*([0-9]+\s*/\s*[0-9]+)",
            raw_text, re.IGNORECASE
        )
        box = box_match.group(1).replace(" ", "") if box_match else "0/0"

    return {
        "username": user,
        "box": box,
        "ratio": ratio,
        "watchers": watchers,
        "chance": chance,
    }


def format_caption(data: dict, mode: str):
    if mode == "BOX":
        title = "🎁 TİKTOK CANLI YAYIM MÜKAFATI"
        box_line = f"📦 Sandıq: {data['box']}"
    else:
        title = "🟣 TİKTOK CANLI YAYIM MÜKAFATI"
        box_line = f"🟣 MOR~ÇANTA: {data['box']}"

    return (
        f"{title}\n\n"
        f"👤 İstifadəçi: {data['username']}\n"
        f"{box_line}\n"
        f"📊 Qazanma əmsalı: {data['ratio']}\n"
        f"👁 İzləyici sayı: {data['watchers']}\n"
        f"🎯 Qazanma ehtimalı: {data['chance']}\n\n"
        f"━━━━━━━━━━━━━━━━\n\n"
        f"📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {OWNER_TAG}"
    )


async def wait_for_buttons(msg_id: int):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BUTTON_WAIT_SECONDS
    message = None
    while True:
        message = await userbot.get_messages(SOURCE, ids=msg_id)
        if message is None:
            return None, None
        urls = extract_url_buttons(message)
        if urls:
            return message, urls[0]
        if loop.time() >= deadline:
            return message, None
        await asyncio.sleep(POLL_INTERVAL)


async def send_with_retry(coro_factory, what: str, attempts: int = 3):
    for attempt in range(1, attempts + 1):
        try:
            return await coro_factory()
        except FloodWaitError as e:
            log.warning("%s: FloodWait (Telethon), %s saniyə", what, e.seconds)
            await asyncio.sleep(e.seconds + 1)
        except RetryAfter as e:
            log.warning("%s: RetryAfter (Bot), %s saniyə", what, e.retry_after)
            await asyncio.sleep(int(e.retry_after) + 1)
        except Exception:
            log.exception("%s: xəta (cəhd %s/%s)", what, attempt, attempts)
            if attempt == attempts:
                raise
            await asyncio.sleep(3 * attempt)


async def send_to_target(message, caption, url, target):
    has_media = bool(message.media) and not isinstance(message.media, MessageMediaWebPage)
    reply_markup = None
    if url:
        reply_markup = {"inline_keyboard": [[{"text": BUTTON_TEXT, "url": url}]]}

    if not has_media:
        if not caption.strip():
            return
        await send_with_retry(
            lambda: bot.send_message(
                chat_id=target,
                text=caption,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            ),
            "bot.send_message",
        )
        return

    data = await userbot.download_media(message, file=bytes)
    if not data:
        return
    buf = io.BytesIO(data)
    buf.name = getattr(message.file, "name", None) or "file"
    mime = getattr(message.file, "mime_type", "") or ""

    if message.photo or mime.startswith("image/"):
        await send_with_retry(
            lambda: bot.send_photo(
                chat_id=target,
                photo=buf,
                caption=caption,
                reply_markup=reply_markup,
            ),
            "bot.send_photo",
        )
    else:
        await send_with_retry(
            lambda: bot.send_document(
                chat_id=target,
                document=buf,
                caption=caption,
                reply_markup=reply_markup,
            ),
            "bot.send_document",
        )


async def process(msg_id: int):
    if msg_id in seen or msg_id in in_progress:
        return
    in_progress.add(msg_id)
    try:
        message = await userbot.get_messages(SOURCE, ids=msg_id)
        if message is None:
            log.warning("Mesaj tapılmadı: id=%s", msg_id)
            return

        if message.date.timestamp() < START_TIME - 5:
            log.info("Köhnə mesaj, keçildi (id=%s)", msg_id)
            mark_seen(msg_id)
            return

        message, url = await wait_for_buttons(msg_id)
        if message is None:
            return

        raw_text = message.raw_text or ""
        upper_text = raw_text.upper()

        if "BOX" in upper_text:
            mode = "BOX"
            target = TARGET_BOX
        elif "MOR" in upper_text and "ÇANTA" in upper_text:
            mode = "MOR"
            target = TARGET_MOR
        else:
            log.info("Tanınmayan mesaj, keçildi (id=%s)", msg_id)
            mark_seen(msg_id)
            return

        data = parse_data(raw_text, mode)
        caption = format_caption(data, mode)

        if post_exists(data["username"], data["box"]):
            log.info("Təkrar post, bazada var: %s %s", data["username"], data["box"])
            mark_seen(msg_id)
            return

        await send_to_target(message, caption, url, target)
        save_post(mode, data["username"], data["box"], data["ratio"],
                  data["watchers"], data["chance"], url)
        mark_seen(msg_id)
        log.info("Göndərildi və bazaya yazıldı [%s]: id=%s, %s",
                 mode, msg_id, data["username"])
    except Exception:
        log.exception("Xəta: id=%s", msg_id)
    finally:
        in_progress.discard(msg_id)


@userbot.on(events.NewMessage(chats=SOURCE))
async def on_new_message(event):
    log.info("Yeni mesaj: id=%s", event.message.id)
    asyncio.create_task(process(event.message.id))


@userbot.on(events.MessageEdited(chats=SOURCE))
async def on_edited(event):
    if event.message.id in seen or event.message.id in in_progress:
        return
    log.info("Redaktə: id=%s", event.message.id)
    asyncio.create_task(process(event.message.id))


# ---------------------------------------------------------------- Test 123
@userbot.on(events.NewMessage())
async def on_test_message(event):
    if event.chat_id == SOURCE:
        return
    text = (event.message.text or "").strip()
    if text != "123":
        return
    log.info("Test mesajı: 123 → hər iki kanala göndərilir")
    for mode, target in (("BOX", TARGET_BOX), ("MOR", TARGET_MOR)):
        data = {
            "username": "@test",
            "box": "10/10",
            "ratio": "1.00x",
            "watchers": "5",
            "chance": "%100",
        }
        caption = format_caption(data, mode)
        await send_with_retry(
            lambda t=target, c=caption: bot.send_message(
                chat_id=t,
                text=c,
                reply_markup={"inline_keyboard": [[{"text": BUTTON_TEXT, "url": "https://t.me/" + OWNER_TAG.lstrip('@')}]]},
                disable_web_page_preview=True,
            ),
            "test.send_message",
        )
    try:
        await event.reply("✅ Test mesajı hər iki kanala göndərildi")
    except Exception:
        pass


# ---------------------------------------------------------------- Admin Bot
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Bu bot yalnız administrator üçündür.")
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 Bazadan paylaş", callback_data="db_list_0")],
    ])
    await update.message.reply_text("OLD X SANDIQ BOT — Admin panel", reply_markup=kb)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != ADMIN_ID:
        return

    data = query.data
    if data.startswith("db_list_"):
        posts = get_posts(20)
        if not posts:
            await query.edit_message_text("Baza boşdur.")
            return
        kb = []
        for p in posts:
            kb.append([InlineKeyboardButton(
                f"#{p['id']} [{p['kind']}] {p['username']} {p['box']}",
                callback_data=f"db_view_{p['id']}"
            )])
        await query.edit_message_text("Bazadakı paylaşımlar:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("db_view_"):
        post_id = int(data.split("_")[-1])
        p = get_post(post_id)
        if not p:
            await query.edit_message_text("Post tapılmadı.")
            return
        caption = format_caption(dict(p), p["kind"])
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📤 Yenidən paylaş", callback_data=f"db_republish_{post_id}")],
            [InlineKeyboardButton("🗑️ Sil", callback_data=f"db_delete_{post_id}")],
            [InlineKeyboardButton("⬅️ Geri", callback_data="db_list_0")],
        ])
        await query.edit_message_text(caption, reply_markup=kb, disable_web_page_preview=True)

    elif data.startswith("db_republish_"):
        post_id = int(data.split("_")[-1])
        p = get_post(post_id)
        if not p:
            return
        caption = format_caption(dict(p), p["kind"])
        target = TARGET_BOX if p["kind"] == "BOX" else TARGET_MOR
        url = p["live_url"] or ""
        markup = {"inline_keyboard": [[{"text": BUTTON_TEXT, "url": url}]]} if url else None
        await bot.send_message(
            chat_id=target,
            text=caption,
            reply_markup=markup,
            disable_web_page_preview=True,
        )
        await query.edit_message_text(f"✅ Yenidən paylaşıldı: #{post_id}")

    elif data.startswith("db_delete_"):
        post_id = int(data.split("_")[-1])
        delete_post(post_id)
        await query.edit_message_text(f"🗑️ Silindi: #{post_id}")


# ---------------------------------------------------------------- Health server
async def handle_http(reader, writer):
    try:
        await reader.read(1024)
        body = b"OK"
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body
        )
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
    global START_TIME
    init_db()

    await start_health_server()

    # Admin bot
    tg_app = Application.builder().token(BOT_TOKEN).build()
    tg_app.add_handler(CommandHandler("start", cmd_start))
    tg_app.add_handler(CallbackQueryHandler(on_callback))
    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling()
    log.info("Admin bot polling başladı")

    # Userbot
    await userbot.start()
    START_TIME = time.time()
    me = await userbot.get_me()
    log.info("Userbot: %s", me.first_name)
    await userbot.get_dialogs()
    log.info("BOX → %s | MOR → %s", TARGET_BOX, TARGET_MOR)
    log.info("Userbot işləyir...")
    await userbot.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram dayandı")
        sys.exit(1)

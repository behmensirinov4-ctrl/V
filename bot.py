"""
Userbot (Telethon) mənbədən oxuyur:
- BOX olan mesajlar → TARGET_BOX_ID kanalına
- MOR~ÇANTA olan mesajlar → TARGET_MOR_ID kanalına
- Userbot-un şəxsi hesabına "123" yazanda → hər iki kanala test mesajı
Hər ikisi Bot vasitəsilə düyməli göndərilir.
"""

import asyncio
import io
import logging
import os
import re
import sys
import time
from collections import OrderedDict

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession
from telethon.tl.types import MessageMediaWebPage
from telegram import Bot
from telegram.error import RetryAfter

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
SOURCE = parse_chat(require_env("SOURCE_CHAT_ID"))
TARGET_BOX = parse_chat(require_env("TARGET_BOX_ID"))
TARGET_MOR = parse_chat(require_env("TARGET_MOR_ID"))
BUTTON_WAIT_SECONDS = float(os.getenv("BUTTON_WAIT_SECONDS", "20"))
POLL_INTERVAL = 1.5

OWNER_TAG = "@Oldx555"
BUTTON_TEXT = "🔗 CANLI YAYIMA KEÇ"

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


def extract_url_buttons(message):
    result = []
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                result.append(url)
    return result


def format_caption(raw_text: str, mode: str):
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
        title = "🎁 TİKTOK CANLI YAYIM MÜKAFATI"
        box_line = f"📦 Sandıq: {box}"
    else:
        box_match = re.search(r"(?:MOR\s*[~\-]?\s*ÇANTA|ÇANTA|SANDIQ|SANDIK)\s*[:\-]?\s*([0-9]+\s*/\s*[0-9]+)", raw_text, re.IGNORECASE)
        box = box_match.group(1).replace(" ", "") if box_match else "0/0"
        title = "🟣 TİKTOK CANLI YAYIM MÜKAFATI"
        box_line = f"🟣 MOR~ÇANTA: {box}"

    caption = (
        f"{title}\n\n"
        f"👤 İstifadəçi: {user}\n"
        f"{box_line}\n"
        f"📊 Qazanma əmsalı: {ratio}\n"
        f"👁 İzləyici sayı: {watchers}\n"
        f"🎯 Qazanma ehtimalı: {chance}\n\n"
        f"━━━━━━━━━━━━━━━━\n\n"
        f"📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {OWNER_TAG}"
    )
    return caption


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

        # Köhnə mesajları filtrlə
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

        caption = format_caption(raw_text, mode)
        await send_to_target(message, caption, url, target)
        mark_seen(msg_id)
        log.info("Göndərildi [%s]: id=%s → %s, link=%s", mode, msg_id, target, bool(url))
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


# Userbot-un özünə "123" yazanda hər iki kanala test mesajı
@userbot.on(events.NewMessage(func=lambda e: e.is_private))
async def on_private_message(event):
    text = (event.message.text or "").strip()
    if text == "123":
        log.info("Test mesajı: 123 → hər iki kanala göndərilir")
        for mode, target in (("BOX", TARGET_BOX), ("MOR", TARGET_MOR)):
            caption = format_caption(
                f"TT-ID: @test\nBOX: 10/10\nRATIO: 1.00x\nİZLEYİCİ: 5\nŞANS: %100",
                mode
            )
            await send_with_retry(
                lambda t=target, c=caption: bot.send_message(
                    chat_id=t,
                    text=c,
                    reply_markup={"inline_keyboard": [[{"text": BUTTON_TEXT, "url": "https://t.me/" + OWNER_TAG.lstrip('@')}]]},
                    disable_web_page_preview=True,
                ),
                "test.send_message",
            )
        await event.reply("✅ Test mesajı hər iki kanala göndərildi")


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


async def main():
    global START_TIME
    await start_health_server()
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

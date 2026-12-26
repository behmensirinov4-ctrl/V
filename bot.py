"""
Telegram userbot: kanaldan kanala mesaj kopyalayıcı (Telethon).

- Yalnız tərkibində "BOX" sözü olan mesajları ötürür.
- Mətni gözəl formatda yenidən qurur.
- Başqa botun reklamını silir, öz adını yazır.
- Düymə linkini toxunula bilən link kimi əlavə edir.
"""

import asyncio
import io
import logging
import os
import re
import sys
from collections import OrderedDict

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.helpers import add_surrogate
from telethon.sessions import StringSession
from telethon.tl.types import MessageEntityTextUrl, MessageMediaWebPage

# ---------------------------------------------------------------- Log
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("userbot")


# ---------------------------------------------------------------- Ayarlar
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
SOURCE = parse_chat(require_env("SOURCE_CHAT_ID"))
TARGET = parse_chat(require_env("TARGET_CHAT_ID"))
BUTTON_WAIT_SECONDS = float(os.getenv("BUTTON_WAIT_SECONDS", "20"))
POLL_INTERVAL = 1.5

OWNER_TAG = "@Oldx555"
BUTTON_TEXT = "🔗 CANLI YAYIMA KEÇ"

try:
    _session = StringSession(SESSION_STRING)
except Exception:
    log.error("SESSION_STRING yanlışdır.")
    sys.exit(1)

client = TelegramClient(
    _session,
    API_ID,
    API_HASH,
    connection_retries=None,
    retry_delay=5,
    auto_reconnect=True,
)

# ---------------------------------------------------------------- Dublikat qorunması
MAX_SEEN = 5000
seen: "OrderedDict[int, bool]" = OrderedDict()
in_progress: set = set()


def mark_seen(msg_id: int) -> None:
    seen[msg_id] = True
    while len(seen) > MAX_SEEN:
        seen.popitem(last=False)


# ---------------------------------------------------------------- Köməkçi funksiyalar
def extract_url_buttons(message):
    result = []
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                result.append(url)
    return result


def format_caption(raw_text: str, url: str = None):
    user_match = re.search(r"TT-ID:\s*(@\w+)", raw_text, re.IGNORECASE)
    user = user_match.group(1) if user_match else "Naməlum"

    box_match = re.search(r"BOX\s*[:\-]?\s*([0-9]+\s*/\s*[0-9]+)", raw_text, re.IGNORECASE)
    box = box_match.group(1).replace(" ", "") if box_match else "0/0"

    ratio_match = re.search(r"RATIO:\s*([0-9.]+x)", raw_text, re.IGNORECASE)
    ratio = ratio_match.group(1) if ratio_match else "0.00x"

    watcher_match = re.search(r"İZLEYİCİ:\s*([0-9]+)", raw_text, re.IGNORECASE)
    watchers = watcher_match.group(1) if watcher_match else "0"

    chance_match = re.search(r"ŞANS:\s*(%[0-9]+)", raw_text, re.IGNORECASE)
    chance = chance_match.group(1) if chance_match else "%0"

    caption = (
        f"🎁 TİKTOK CANLI YAYIM MÜKAFATI\n\n"
        f"👤 İstifadəçi: {user}\n"
        f"📦 Sandıq: {box}\n"
        f"📊 Qazanma əmsalı: {ratio}\n"
        f"👁 İzləyici sayı: {watchers}\n"
        f"🎯 Qazanma ehtimalı: {chance}\n\n"
        f"━━━━━━━━━━━━━━━━\n\n"
        f"📢 Mükafatdan yararlanmaq üçün canlı yayıma keçid edin.\n\n"
        f"👑 Layihənin qurucusu: {OWNER_TAG}"
    )

    entities = []
    if url:
        prefix = caption + "\n\n"
        offset = len(add_surrogate(prefix))
        length = len(add_surrogate(BUTTON_TEXT))
        caption = prefix + BUTTON_TEXT
        entities.append(MessageEntityTextUrl(offset=offset, length=length, url=url))

    return caption, entities


async def wait_for_buttons(msg_id: int):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BUTTON_WAIT_SECONDS
    message = None
    while True:
        message = await client.get_messages(SOURCE, ids=msg_id)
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
            log.warning("%s: FloodWait, %s saniyə gözlənilir", what, e.seconds)
            await asyncio.sleep(e.seconds + 1)
        except Exception:
            log.exception("%s: xəta (cəhd %s/%s)", what, attempt, attempts)
            if attempt == attempts:
                raise
            await asyncio.sleep(3 * attempt)


async def copy_message(message, text, entities):
    has_media = bool(message.media) and not isinstance(message.media, MessageMediaWebPage)

    if not has_media:
        if not text.strip():
            log.info("Boş mesaj, keçildi (id=%s)", message.id)
            return
        await send_with_retry(
            lambda: client.send_message(
                TARGET,
                text,
                formatting_entities=entities,
                link_preview=False,
            ),
            "send_message",
        )
        return

    caption_limit = 4096 if getattr(client, "_premium", False) else 1024
    fits = len(add_surrogate(text)) <= caption_limit

    async def send_media():
        try:
            return await client.send_file(
                TARGET,
                message.media,
                caption=text if fits else "",
                formatting_entities=entities if fits else None,
            )
        except Exception:
            log.warning("Birbaşa media göndərilmədi, yükləyib yenidən göndərilir (id=%s)", message.id)
            data = await client.download_media(message, file=bytes)
            buf = io.BytesIO(data)
            buf.name = getattr(message.file, "name", None) or "file"
            return await client.send_file(
                TARGET,
                buf,
                caption=text if fits else "",
                formatting_entities=entities if fits else None,
            )

    await send_with_retry(send_media, "send_file")

    if not fits and text.strip():
        await send_with_retry(
            lambda: client.send_message(
                TARGET, text, formatting_entities=entities, link_preview=False
            ),
            "send_message (uzun başlıq)",
        )


async def process(msg_id: int):
    if msg_id in seen or msg_id in in_progress:
        return
    in_progress.add(msg_id)
    try:
        message, url = await wait_for_buttons(msg_id)
        if message is None:
            log.warning("Mesaj tapılmadı (silinib?): id=%s", msg_id)
            return

        raw_text = message.raw_text or ""

        # YALNIZ "BOX" sözü olan mesajlar ötürülür
        if "BOX" not in raw_text.upper():
            log.info("BOX yoxdur, keçildi (id=%s)", msg_id)
            mark_seen(msg_id)
            return

        caption, entities = format_caption(raw_text, url)
        await copy_message(message, caption, entities)
        mark_seen(msg_id)
        log.info("Göndərildi: source_msg_id=%s, link=%s", msg_id, bool(url))
    except Exception:
        log.exception("Mesaj işlənərkən xəta (id=%s)", msg_id)
    finally:
        in_progress.discard(msg_id)


# ---------------------------------------------------------------- Hadisələr
@client.on(events.NewMessage(chats=SOURCE))
async def on_new_message(event):
    msg_id = event.message.id
    log.info("Yeni mesaj gəldi: id=%s", msg_id)
    asyncio.create_task(process(msg_id))


@client.on(events.MessageEdited(chats=SOURCE))
async def on_edited(event):
    msg_id = event.message.id
    if msg_id in seen or msg_id in in_progress:
        return
    log.info("Redaktə olunmuş mesaj, işlənir: id=%s", msg_id)
    asyncio.create_task(process(msg_id))


# ---------------------------------------------------------------- Render üçün sağlamlıq serveri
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
    server = await asyncio.start_server(handle_http, "0.0.0.0", port)
    log.info("Sağlamlıq serveri işə düşdü, port=%s", port)
    return server


# ---------------------------------------------------------------- Başlatma
async def main():
    await start_health_server()
    await client.start()
    me = await client.get_me()
    log.info("Hesaba daxil olundu: %s (id=%s)", me.first_name, me.id)
    client._premium = bool(getattr(me, "premium", False))
    await client.get_dialogs()
    try:
        src = await client.get_entity(SOURCE)
        dst = await client.get_entity(TARGET)
        log.info("Mənbə: %s | Hədəf: %s", getattr(src, "title", SOURCE), getattr(dst, "title", TARGET))
    except Exception:
        log.exception("Kanal tapılmadı.")
        sys.exit(1)
    log.info("Userbot işləyir, mesajlar gözlənilir...")
    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Proqram xəta ilə dayandı")
        sys.exit(1)

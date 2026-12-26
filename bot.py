"""
Telegram userbot: kanaldan kanala mesaj kopyalayıcı (Telethon).

- SOURCE_CHAT_ID kanalına gələn mesajları götürür.
- Yönləndirmir ("Forwarded from" yazılmır), SESSION_STRING ilə bağlı
  şəxsi hesabdan YENİ mesaj kimi TARGET_CHAT_ID kanalına göndərir.
- Mətn, emoji və formatlama saxlanılır.
- Mesajın altındakı URL düymələrinin linki götürülür. Şəxsi hesab inline
  düymə yarada bilmir, ona görə link mesajın altında toxunula bilən
  yazı kimi (məsələn "🔗 Yayına Git") əlavə olunur.
- Düymə sonradan əlavə olunarsa, 20 saniyəyə qədər gözləyir.
- Eyni mesaj iki dəfə göndərilmir.

Environment dəyişənləri:
  API_ID, API_HASH, SESSION_STRING, SOURCE_CHAT_ID, TARGET_CHAT_ID
İstəyə bağlı:
  BUTTON_WAIT_SECONDS (standart 20), PORT (Render üçün avtomatik)
"""

import asyncio
import io
import logging
import os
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
    """-1001234567890 kimi ID-ni rəqəmə, @ad kimi dəyəri olduğu kimi qaytarır."""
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
DEFAULT_BUTTON_LABEL = "🔗 Yayına Git"

try:
    _session = StringSession(SESSION_STRING)
except Exception:
    log.error("SESSION_STRING yanlışdır. Yeni sessiya sətri yaradıb Render-də yeniləyin.")
    sys.exit(1)

client = TelegramClient(
    _session,
    API_ID,
    API_HASH,
    connection_retries=None,   # bağlantı qopsa sonsuz təkrar cəhd
    retry_delay=5,
    auto_reconnect=True,
)

# ---------------------------------------------------------------- Dublikat qorunması
MAX_SEEN = 5000
seen: "OrderedDict[int, bool]" = OrderedDict()   # göndərilmiş mesaj ID-ləri
in_progress: set = set()                         # hazırda işlənən mesaj ID-ləri


def mark_seen(msg_id: int) -> None:
    seen[msg_id] = True
    while len(seen) > MAX_SEEN:
        seen.popitem(last=False)


# ---------------------------------------------------------------- Köməkçi funksiyalar
def extract_url_buttons(message):
    """Mesajın altındakı URL düymələrini [(yazı, url), ...] kimi qaytarır."""
    result = []
    for row in message.buttons or []:
        for button in row:
            url = getattr(button, "url", None)
            if url:
                result.append((button.text or DEFAULT_BUTTON_LABEL, url))
    return result


def build_text_and_entities(message, buttons):
    """Orijinal mətn + formatlama saxlanılır, düymə linkləri sonda əlavə olunur."""
    text = message.raw_text or ""
    entities = list(message.entities or [])

    for label, url in buttons:
        prefix = (text + "\n\n") if text else ""
        offset = len(add_surrogate(prefix))      # Telegram UTF-16 vahidi ilə sayır
        length = len(add_surrogate(label))
        text = prefix + label
        entities.append(MessageEntityTextUrl(offset=offset, length=length, url=url))

    return text, entities


async def wait_for_buttons(msg_id: int):
    """Düymə yoxdursa, 20 saniyəyə qədər (redaktə ilə əlavə olunmasını) gözləyir."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BUTTON_WAIT_SECONDS
    message = None
    while True:
        message = await client.get_messages(SOURCE, ids=msg_id)
        if message is None:
            return None, []
        buttons = extract_url_buttons(message)
        if buttons:
            return message, buttons
        if loop.time() >= deadline:
            return message, []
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
        message, buttons = await wait_for_buttons(msg_id)
        if message is None:
            log.warning("Mesaj tapılmadı (silinib?): id=%s", msg_id)
            return
        if not buttons:
            log.info("Düymə tapılmadı, mesaj düyməsiz göndərilir (id=%s)", msg_id)
        text, entities = build_text_and_entities(message, buttons)
        await copy_message(message, text, entities)
        mark_seen(msg_id)
        log.info("Göndərildi: source_msg_id=%s, düymə sayı=%s", msg_id, len(buttons))
    except Exception:
        log.exception("Mesaj işlənərkən xəta (id=%s)", msg_id)
    finally:
        in_progress.discard(msg_id)


# ---------------------------------------------------------------- Hadisələr
@client.on(events.NewMessage(chats=SOURCE))
async def on_new_message(event):
    msg_id = event.message.id
    log.info("Yeni mesaj gəldi: id=%s", msg_id)
    asyncio.create_task(process(msg_id))   # gözləmə digər mesajları dayandırmasın


@client.on(events.MessageEdited(chats=SOURCE))
async def on_edited(event):
    msg_id = event.message.id
    if msg_id in seen or msg_id in in_progress:
        return
    # Redaktə gözlənilməyən mesaj üçün gəlsə (məsələn bot başlayarkən), işlə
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

    # Kanalları sessiyanın keşinə yükləyir (ID ilə tapılması üçün vacibdir)
    await client.get_dialogs()
    try:
        src = await client.get_entity(SOURCE)
        dst = await client.get_entity(TARGET)
        log.info("Mənbə: %s | Hədəf: %s", getattr(src, "title", SOURCE), getattr(dst, "title", TARGET))
    except Exception:
        log.exception(
            "Kanal tapılmadı. Hesabın hər iki kanalda üzv olduğunu və "
            "SOURCE_CHAT_ID / TARGET_CHAT_ID düzgün olduğunu yoxlayın."
        )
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

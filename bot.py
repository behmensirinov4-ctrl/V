import os
import asyncio
import logging

from telethon import TelegramClient, events
from telethon.sessions import StringSession

# AYARLAR
API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]

SOURCE = int(os.environ["SOURCE_CHAT_ID"])
TARGET = int(os.environ["TARGET_CHAT_ID"])

# LOG SİSTEMİ
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s"
)

logger = logging.getLogger("USERBOT")

client = TelegramClient(
    StringSession(SESSION_STRING),
    API_ID,
    API_HASH
)

processed = set()


# YAYIM LİNKİNİ TAP
def get_live_url(message):

    if not message.reply_markup:
        return None

    for row in message.reply_markup.rows:
        for button in row.buttons:

            text = getattr(button, "text", "")
            url = getattr(button, "url", None)

            if url and (
                "Yayına" in text
                or "Yayina" in text
                or "Git" in text
            ):
                return url

    return None


# YENİ MESAJLARI İZLƏ
@client.on(events.NewMessage(chats=SOURCE))
async def handler(event):

    message_id = event.message.id

    if message_id in processed:
        return

    try:
        logger.info("Yeni mesaj tapıldı")

        message = None
        live_url = None

        # Düymənin əlavə edilməsini gözlə
        for attempt in range(10):

            await asyncio.sleep(2)

            message = await client.get_messages(
                SOURCE,
                ids=message_id
            )

            if not message:
                return

            live_url = get_live_url(message)

            if live_url:
                break

            logger.info(
                f"Yayım linki gözlənilir: {attempt + 1}/10"
            )

        if not message or not message.raw_text:
            return

        if not live_url:
            logger.warning(
                "Yayım linki tapılmadı"
            )
            return

        # Yeni mesaj hazırla
        new_text = (
            f"{message.raw_text}\n\n"
            f"🔗 Yayına Git: {live_url}"
        )

        # Şəxsi hesab ilə göndər
        # Mənbə kanalın adı görünməyəcək
        await client.send_message(
            TARGET,
            new_text,
            formatting_entities=message.entities,
            link_preview=False
        )

        processed.add(message_id)

        logger.info("Mesaj uğurla göndərildi")

    except Exception as error:
        logger.error(f"Xəta: {error}")


# PROQRAMI BAŞLAT
async def main():

    await client.start()

    me = await client.get_me()

    logger.info("========================")
    logger.info("USERBOT AKTİVDİR")
    logger.info(f"Hesab: {me.first_name}")
    logger.info(f"İstifadəçi: @{me.username}")
    logger.info(f"Mənbə: {SOURCE}")
    logger.info(f"Hədəf: {TARGET}")
    logger.info("========================")

    await client.run_until_disconnected()


if __name__ == "__main__":
    client.loop.run_until_complete(main())

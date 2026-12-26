
import os
import asyncio
import logging

from telethon import TelegramClient, events
from telethon.sessions import StringSession

# ==========================
# AYARLAR
# ==========================

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]

SOURCE_CHAT_ID = int(os.environ["SOURCE_CHAT_ID"])
TARGET_CHAT_ID = int(os.environ["TARGET_CHAT_ID"])

# ==========================
# LOG SİSTEMİ
# ==========================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger("USERBOT")

# ==========================
# TELEGRAM CLIENT
# ==========================

client = TelegramClient(
    StringSession(SESSION_STRING),
    API_ID,
    API_HASH
)

# ==========================
# YENİ MESAJLAR
# ==========================

@client.on(events.NewMessage(chats=SOURCE_CHAT_ID))
async def new_message(event):
    try:
        # Mənbə botun düyməni əlavə etməsi üçün
        # 3 saniyə gözləyirik
        await asyncio.sleep(3)

        # Mesajın son vəziyyətini götür
        message = await client.get_messages(
            SOURCE_CHAT_ID,
            ids=event.message.id
        )

        if not message:
            return

        # Düymələri yoxla
        if message.reply_markup:
            logger.info("Düymə tapıldı 🔗")
        else:
            logger.info("Bu mesajda düymə yoxdur")

        # Orijinal mesajı yönləndir
        await client.forward_messages(
            entity=TARGET_CHAT_ID,
            messages=message
        )

        logger.info("Mesaj göndərildi ✅")

    except Exception as error:
        logger.error(f"Göndərmə xətası: {error}")

# ==========================
# BOTU İŞƏ SAL
# ==========================

async def main():
    await client.start()

    me = await client.get_me()

    logger.info("Userbot aktivdir 🟢")
    logger.info(f"Hesab: {me.first_name}")
    logger.info(f"Mənbə kanal: {SOURCE_CHAT_ID}")
    logger.info(f"Hədəf kanal: {TARGET_CHAT_ID}")

    await client.run_until_disconnected()

if __name__ == "__main__":
    client.loop.run_until_complete(main())

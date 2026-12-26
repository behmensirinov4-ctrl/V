
import os
import asyncio
import logging

from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]

SOURCE_CHAT_ID = int(os.environ["SOURCE_CHAT_ID"])
TARGET_CHAT_ID = int(os.environ["TARGET_CHAT_ID"])

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("USERBOT")

client = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)

@client.on(events.NewMessage(chats=SOURCE_CHAT_ID))
async def new_message(event):
    try:
        msg_id = event.message.id
        logger.info("Yeni mesaj tapıldı")

        # Düymənin gəlməsini 15 saniyəyə qədər gözlə
        message = None
        for attempt in range(1, 16):
            await asyncio.sleep(1)
            message = await client.get_messages(SOURCE_CHAT_ID, ids=msg_id)
            if message and message.reply_markup:
                # Düymələrin içində URL olub-olmadığını yoxla
                has_url = False
                if hasattr(message.reply_markup, "rows"):
                    for row in message.reply_markup.rows:
                        for btn in row.buttons:
                            if getattr(btn, "url", None):
                                has_url = True
                                break
                        if has_url:
                            break
                if has_url:
                    logger.info(f"Düymə tapıldı ({attempt} saniyə sonra) 🔗")
                    break
            logger.info(f"Yayım linki gözlənilir: {attempt}/15")

        if not message:
            return

        text = message.text or ""
        if not text:
            return

        # Düymələri Telethon formatına çevir
        buttons = []
        if message.reply_markup and hasattr(message.reply_markup, "rows"):
            for row in message.reply_markup.rows:
                btn_row = []
                for btn in row.buttons:
                    if getattr(btn, "url", None):
                        btn_row.append(Button.url(btn.text, btn.url))
                if btn_row:
                    buttons.append(btn_row)

        # Göndər (adsız + düymə ilə)
        await client.send_message(
            TARGET_CHAT_ID,
            text,
            buttons=buttons or None
        )
        logger.info("Mesaj göndərildi (adsız + düymə ilə) ✅")

    except Exception as error:
        logger.error(f"Göndərmə xətası: {error}")

async def main():
    await client.start()
    me = await client.get_me()
    logger.info("USERBOT AKTİVDİR 🟢")
    logger.info(f"Hesab: {me.first_name}")
    logger.info(f"Mənbə: {SOURCE_CHAT_ID}")
    logger.info(f"Hədəf: {TARGET_CHAT_ID}")
    await client.run_until_disconnected()

if __name__ == "__main__":
    client.loop.run_until_complete(main())

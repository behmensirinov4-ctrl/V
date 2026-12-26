
import os
import asyncio
import logging

from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

# =========================
# ENVIRONMENT AYARLARI
# =========================

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]
BOT_TOKEN = os.environ["BOT_TOKEN"]

SOURCE = int(os.environ["SOURCE_CHAT_ID"])
TARGET = int(os.environ["TARGET_CHAT_ID"])

# =========================
# LOG SİSTEMİ
# =========================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("TikTokRelay")

# =========================
# TELEGRAM BAĞLANTILARI
# =========================

userbot = TelegramClient(
    StringSession(SESSION_STRING),
    API_ID,
    API_HASH
)

bot = TelegramClient(
    StringSession(),
    API_ID,
    API_HASH
)

# =========================
# GÖNDƏRİLMİŞ MESAJLAR
# =========================

processed = set()

# =========================
# DÜYMƏNİ TAP
# =========================

def get_buttons(message):
    buttons = []

    if not message.reply_markup:
        return None

    for row in message.reply_markup.rows:
        new_row = []

        for button in row.buttons:

            text = getattr(button, "text", "")
            url = getattr(button, "url", None)

            if url:
                new_row.append(
                    Button.url(text, url)
                )

                logger.info(
                    f"Düymə tapıldı: {text}"
                )

        if new_row:
            buttons.append(new_row)

    return buttons if buttons else None


# =========================
# YENİ MESAJ
# =========================

@userbot.on(events.NewMessage(chats=SOURCE))
async def handler(event):

    message_id = event.message.id

    if message_id in processed:
        return

    try:
        logger.info(
            f"Yeni mesaj tapıldı: {message_id}"
        )

        message = None
        buttons = None

        # Düymənin əlavə olunmasını gözlə
        for attempt in range(10):

            await asyncio.sleep(2)

            message = await userbot.get_messages(
                SOURCE,
                ids=message_id
            )

            if not message:
                return

            buttons = get_buttons(message)

            if buttons:
                break

            logger.info(
                f"Düymə gözlənilir: {attempt + 1}/10"
            )

        if not message or not message.raw_text:
            return

        if not buttons:
            logger.warning(
                "URL düyməsi tapılmadı, mesaj göndərilmədi."
            )
            return

        # Orijinal mətni və düyməni yeni mesajda göndər
        # Yönləndirmə məlumatı görünmür
        await bot.send_message(
            entity=TARGET,
            message=message.raw_text,
            formatting_entities=message.entities,
            buttons=buttons,
            link_preview=False
        )

        processed.add(message_id)

        logger.info(
            f"Mesaj göndərildi: {message_id} | "
            "Yayına Git düyməsi aktivdir"
        )

    except Exception as error:
        logger.error(
            f"Xəta: {error}"
        )


# =========================
# PROQRAMI BAŞLAT
# =========================

async def main():

    await userbot.start()

    await bot.start(
        bot_token=BOT_TOKEN
    )

    user = await userbot.get_me()
    bot_info = await bot.get_me()

    logger.info("========================")
    logger.info("SİSTEM AKTİVDİR")
    logger.info(f"Userbot: {user.first_name}")
    logger.info(f"Bot: @{bot_info.username}")
    logger.info(f"Mənbə ID: {SOURCE}")
    logger.info(f"Hədəf ID: {TARGET}")
    logger.info("========================")

    await userbot.run_until_disconnected()


if __name__ == "__main__":

    userbot.loop.run_until_complete(
        main()
    )

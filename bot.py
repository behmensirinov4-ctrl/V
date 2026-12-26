import os
import asyncio
import threading
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telegram.ext import Application

API_ID = int(os.environ.get("API_ID"))
API_HASH = os.environ.get("API_HASH")
SESSION_STRING = os.environ.get("SESSION_STRING")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
app = Application.builder().token(BOT_TOKEN).build()

def run_telethon():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def start_and_listen():
        await userbot.start()
        print("Userbot started, listening...")
        await userbot.run_until_disconnected()

    @userbot.on(events.NewMessage(chats=SOURCE_CHAT_ID))
    async def handle_source(event):
        original = event.message.text or ""
        if not original:
            return

        new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"

        # Mesajın altındakı düymələri (Yayına Git) götür
        buttons = None
        if event.message.reply_markup and event.message.reply_markup.rows:
            inline_keyboard = []
            for row in event.message.reply_markup.rows:
                button_row = []
                for btn in row.buttons:
                    if hasattr(btn, "url") and btn.url:
                        button_row.append({"text": btn.text, "url": btn.url})
                if button_row:
                    inline_keyboard.append(button_row)

            if inline_keyboard:
                buttons = {"inline_keyboard": inline_keyboard}

        # Hədəf qrupa göndər (düymələr varsa əlavə et)
        if buttons:
            await app.bot.send_message(
                chat_id=TARGET_CHAT_ID,
                text=new_text,
                reply_markup=buttons
            )
        else:
            await app.bot.send_message(chat_id=TARGET_CHAT_ID, text=new_text)

    loop.run_until_complete(start_and_listen())

def main():
    thread = threading.Thread(target=run_telethon, daemon=True)
    thread.start()

    port = int(os.environ.get("PORT", 10000))
    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path="",
        webhook_url=WEBHOOK_URL,
    )

if __name__ == "__main__":
    main()

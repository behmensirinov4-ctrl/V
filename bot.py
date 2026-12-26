import os
import asyncio
from telethon import TelegramClient, events
from telegram.ext import Application, MessageHandler, filters, ContextTypes
from telegram import Update

API_ID = int(os.environ.get("API_ID"))
API_HASH = os.environ.get("API_HASH")
SESSION_STRING = os.environ.get("SESSION_STRING")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

# Telethon userbot (şəxsi hesabla işləyir, başqa botların mesajlarını görür)
userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)

# Relay bot (hədəf qrupa göndərir)
app = Application.builder().token(BOT_TOKEN).build()

async def relay_to_target(text: str):
    """Mesajı hədəf qrupa göndər"""
    await app.bot.send_message(chat_id=TARGET_CHAT_ID, text=text)

@userbot.on(events.NewMessage(chats=SOURCE_CHAT_ID))
async def handle_source(event):
    """Mənbə qrupdakı bütün mesajları oxu (bot mesajları daxil)"""
    original = event.message.text or ""
    if not original:
        return
    # Formatı dəyişdirin — öz istədiyiniz kimi
    new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"
    await relay_to_target(new_text)

async def start_userbot():
    await userbot.start()
    print("Userbot started, listening...")

def main():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    # Userbot-u işə sal
    loop.run_until_complete(start_userbot())
    
    # Relay botu webhook ilə işə sal
    port = int(os.environ.get("PORT", 10000))
    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path="",
        webhook_url=WEBHOOK_URL,
    )

if __name__ == "__main__":
    main()

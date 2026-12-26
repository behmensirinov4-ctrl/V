import os
import asyncio
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Yalnız mənbə qrupdan gələn mesajları emal et
    if update.effective_chat.id != SOURCE_CHAT_ID:
        return

    original = update.message.text or update.message.caption or ""

    # Mətni dəyişdirin — öz formatınızı bura yazın
    new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"

    # Hədəf qrupa göndərin (forward deyil, send)
    await context.bot.send_message(chat_id=TARGET_CHAT_ID, text=new_text)

def main():
    # Python 3.14 üçün event loop problemi həlli
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))

    port = int(os.environ.get("PORT", 10000))
    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path="",
        webhook_url=WEBHOOK_URL,
    )

if __name__ == "__main__":
    main()

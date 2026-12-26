import os
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != SOURCE_CHAT_ID:
        return

    original = update.message.text or update.message.caption or ""

    # Mətni dəyişdirin — öz formatınızı bura yazın
    new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"

    await context.bot.send_message(chat_id=TARGET_CHAT_ID, text=new_text)

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))
    app.run_polling(allowed_updates=["message", "channel_post"])

if __name__ == "__main__":
    main()

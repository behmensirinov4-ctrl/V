import os
import asyncio
from telethon import TelegramClient, events
from telethon.sessions import StringSession

API_ID = int(os.environ.get("API_ID"))
API_HASH = os.environ.get("API_HASH")
SESSION_STRING = os.environ.get("SESSION_STRING")
BOT_TOKEN = os.environ.get("BOT_TOKEN")  # artıq lazım deyil, amma saxlayırıq
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))

userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)

@userbot.on(events.NewMessage(chats=SOURCE_CHAT_ID))
async def handle_source(event):
    original = event.message.text or ""
    if not original:
        return

    new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"

    # Mənbə mesajındakı inline düymələri (Yayına Git) götür
    buttons = None
    if event.message.reply_markup and event.message.reply_markup.rows:
        rows = []
        for row in event.message.reply_markup.rows:
            btn_row = []
            for btn in row.buttons:
                if hasattr(btn, "url") and btn.url:
                    btn_row.append([btn.text, btn.url])
            if btn_row:
                rows.append(btn_row)
        if rows:
            buttons = rows

    # Hədəf qrupa birbaşa userbot ilə göndər
    await userbot.send_message(
        TARGET_CHAT_ID,
        new_text,
        buttons=buttons
    )
    print("Göndərildi:", new_text[:50])

async def main():
    await userbot.start()
    me = await userbot.get_me()
    print("Userbot started:", me.username)
    print("Listening:", SOURCE_CHAT_ID, "→", TARGET_CHAT_ID)
    await userbot.run_until_disconnected()

if __name__ == "__main__":
    with userbot:
        userbot.loop.run_until_complete(main())

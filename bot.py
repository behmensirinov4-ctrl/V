import os
from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

API_ID = int(os.environ.get("API_ID"))
API_HASH = os.environ.get("API_HASH")
SESSION_STRING = os.environ.get("SESSION_STRING")
SOURCE_CHAT_ID = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET_CHAT_ID = int(os.environ.get("TARGET_CHAT_ID"))

userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)

@userbot.on(events.NewMessage(chats=SOURCE_CHAT_ID))
async def handle_source(event):
    original = event.message.text or ""
    if not original:
        return

    # Mətni dəyişdir
    new_text = f"🔥 Yeni mesaj:\n{original}\n📌 @sizin_kanal"

    # Mənbədəki düymələri (Yayına Git) Telethon formatına çevir
    buttons = None
    if event.message.reply_markup and event.message.reply_markup.rows:
        buttons = []
        for row in event.message.reply_markup.rows:
            btn_row = []
            for btn in row.buttons:
                # Düymənin URL-i varsa, onu URL düyməsi kimi əlavə et
                if hasattr(btn, "url") and btn.url:
                    btn_row.append(Button.url(btn.text, btn.url))
            if btn_row:
                buttons.append(btn_row)

    # Hədəf qrupa göndər (düymələr varsa əlavə et)
    if buttons:
        await userbot.send_message(
            TARGET_CHAT_ID,
            new_text,
            buttons=buttons
        )
    else:
        await userbot.send_message(TARGET_CHAT_ID, new_text)
    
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

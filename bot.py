import os
from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

API_ID = int(os.environ.get("API_ID"))
API_HASH = os.environ.get("API_HASH")
SESSION = os.environ.get("SESSION_STRING")
SOURCE = int(os.environ.get("SOURCE_CHAT_ID"))
TARGET = int(os.environ.get("TARGET_CHAT_ID"))

client = TelegramClient(StringSession(SESSION), API_ID, API_HASH)

@client.on(events.NewMessage(chats=SOURCE))
async def handler(event):
    text = event.message.text or ""
    if not text:
        return

    # Mətni dəyişdir (istəsəniz buraya toxunmayın)
    new_text = f"🔥 Yeni mesaj:\n{text}\n📌 @sizin_kanal"

    # Düymələri götür
    buttons = []
    if event.message.reply_markup:
        for row in event.message.reply_markup.rows:
            btn_row = [Button.url(b.text, b.url) for b in row.buttons if getattr(b, "url", None)]
            if btn_row:
                buttons.append(btn_row)

    # Göndər (userbot özü göndərir, şəxsi hesab adı ilə görünür)
    await client.send_message(TARGET, new_text, buttons=buttons or None)
    print("Göndərildi:", new_text[:50])

async def main():
    await client.start()
    print("Userbot işləyir...")
    await client.run_until_disconnected()

with client:
    client.loop.run_until_complete(main())

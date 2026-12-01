"""Одноразовий вхід у Telegram, щоб бот міг читати групи від вашого акаунта.

1. На https://my.telegram.org → API development tools створіть застосунок, візьміть api_id і api_hash.
2. На своєму комп'ютері:  pip install telethon  і  python tools/telegram_login.py
3. Введіть номер телефону, код з Telegram (і пароль 2FA, якщо є).
4. Скрипт надрукує рядок сесії. Додайте в GitHub → Settings → Secrets → Actions:
      TG_API_ID, TG_API_HASH, TG_SESSION
   НІКОМУ не показуйте TG_SESSION — це повний доступ до акаунта.
"""
from telethon.sessions import StringSession
from telethon.sync import TelegramClient

api_id = int(input("api_id: ").strip())
api_hash = input("api_hash: ").strip()
with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\nTG_SESSION (скопіюйте весь рядок):\n")
    print(client.session.save())

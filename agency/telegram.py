"""Reports to the owner's Telegram. The bot token is used only in the POST body path, never logged."""
from __future__ import annotations

import logging

import httpx

from . import vault

# Telegram's API puts the bot token in the URL path; keep httpx's request log (which prints URLs) quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)


def send(text: str) -> bool:
    token, chat = vault.get("TELEGRAM_BOT_TOKEN"), vault.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    ok = True
    for i in range(0, len(text), 3900):
        try:
            r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                           data={"chat_id": chat, "text": text[i:i + 3900], "disable_web_page_preview": "true"}, timeout=30)
            ok = ok and r.status_code == 200
        except httpx.HTTPError:
            ok = False
    return ok


def send_photo(path, caption: str) -> bool:
    """Falls back to a text message when the picture is missing or Telegram refuses it."""
    token, chat = vault.get("TELEGRAM_BOT_TOKEN"), vault.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    try:
        with open(path, "rb") as fh:
            r = httpx.post(f"https://api.telegram.org/bot{token}/sendPhoto", data={"chat_id": chat, "caption": caption[:1000]},
                           files={"photo": ("frames.jpg", fh, "image/jpeg")}, timeout=60)
        if r.status_code == 200:
            return True
    except (OSError, httpx.HTTPError):
        pass
    return send(caption)

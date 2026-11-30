import os
import asyncio
from dotenv import load_dotenv
from telegram import Bot

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("ALERT_CHAT_ID")
KEYWORDS = [k.strip().lower() for k in os.getenv("WATCH_KEYWORDS", "").split(",") if k.strip()]

def matches_watch_list(text: str) -> list[str]:
    lowered = text.lower()
    return [kw for kw in KEYWORDS if kw in lowered]

async def send_alert(source: str, matched: list[str], snippet: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or ALERT_CHAT_ID in environment.")
    bot = Bot(token=BOT_TOKEN)
    message = (
        f"🚨 *DarkWeb-TeleBot Match*\n"
        f"*Source:* `{source}`\n"
        f"*Keywords:* {', '.join(matched)}\n"
        f"*Snippet:* {snippet[:300]}"
    )
    await bot.send_message(chat_id=CHAT_ID, text=message, parse_mode="Markdown")

if __name__ == "__main__":
    sample_text = "New paste mentioning yourdomain.com detected on public feed."
    hits = matches_watch_list(sample_text)
    if hits:
        asyncio.run(send_alert("Public-OSINT-Feed", hits, sample_text))

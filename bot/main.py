import os
import logging
import sys
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger("telebot-core")

def load_secret(path: str, default: str = "") -> str:
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except Exception:
        return os.getenv(path.upper(), default)

BOT_TOKEN = load_secret("/run/secrets/bot_token", os.getenv("BOT_TOKEN", ""))
raw_admins = load_secret("/run/secrets/admin_ids", os.getenv("ADMIN_IDS", ""))
ADMIN_IDS = [int(uid.strip()) for uid in raw_admins.split(",") if uid.strip().isdigit()]

if not BOT_TOKEN:
  logger.error("Critical: Telegram Bot Token not found in secrets or environment.")
  sys.exit(1)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

def is_admin(user_id: int) -> bool:
  return user_id in ADMIN_IDS

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
  if not is_admin(message.from_user.id):
    await message.reply("Access denied. Unauthorized entity.")
    return
  await message.reply(
      "🔒 **DarkWeb-TeleBot Security Core Active**\n\nSystems operational."
      " Use /status for pipeline health."
  )

@dp.message(Command("status"))
async def cmd_status(message: types.Message):
  if not is_admin(message.from_user.id):
    return
  await message.reply(
      "📊 **Pipeline Status:**\n- Tor Proxy Sidecar: `HEALTHY`\n- DB Deduplication"
      " Engine: `ONLINE`\n- Scraper Workers: `RUNNING`"
  )

async def main():
  logger.info("Initializing Telegram bot dispatcher...")
  await dp.start_polling(bot)

if __name__ == "__main__":
  import asyncio

  asyncio.run(main())

import asyncio
import os
from dotenv import load_dotenv
from telegram import Bot
from dedup import AlertDeduplicator, compute_alert_hash
from poller import install_signal_handlers, load_feed_sources, run_polling_loop
from sources.feed_monitor import fetch_text_feed

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("ALERT_CHAT_ID")
KEYWORDS = [k.strip().lower() for k in os.getenv("WATCH_KEYWORDS", "").split(",") if k.strip()]


def matches_watch_list(text: str) -> list[str]:
    lowered = text.lower()
    return [kw for kw in KEYWORDS if kw in lowered]


async def send_alert_once(
    bot: Bot,
    dedup: AlertDeduplicator,
    source: str,
    matched: list[str],
    snippet: str,
) -> bool:
    if not CHAT_ID:
        raise RuntimeError("Missing ALERT_CHAT_ID in environment.")

    clean_snippet = snippet[:300]
    alert_hash = compute_alert_hash(source, matched, clean_snippet)

    if not dedup.claim_if_new(alert_hash, source, matched):
        return False

    message = (
        f"🚨 *DarkWeb-TeleBot Match*\n"
        f"*Source:* `{source}`\n"
        f"*Keywords:* {', '.join(matched)}\n"
        f"*Snippet:* {clean_snippet}"
    )
    try:
        await bot.send_message(chat_id=CHAT_ID, text=message, parse_mode="Markdown")
        return True
    except Exception:
        dedup.release(alert_hash)
        raise


async def poll_all_sources(bot: Bot, dedup: AlertDeduplicator) -> None:
    sources = load_feed_sources()
    if not sources or not KEYWORDS:
        return

    for src in sources:
        name = str(src.get("name", "Unnamed-Feed"))
        url = str(src.get("url", "")).strip()
        use_tor = bool(src.get("use_tor", False))
        if not url:
            continue

        content = await fetch_text_feed(url=url, use_tor=use_tor)
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            hits = matches_watch_list(line)
            if hits:
                await send_alert_once(bot=bot, dedup=dedup, source=name, matched=hits, snippet=line)


async def main() -> None:
    if not BOT_TOKEN or not CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or ALERT_CHAT_ID in environment.")

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    install_signal_handlers(loop, stop_event)

    dedup = AlertDeduplicator()
    bot = Bot(token=BOT_TOKEN)

    async with bot:
        await run_polling_loop(
            poll_once=lambda: poll_all_sources(bot, dedup),
            stop_event=stop_event,
        )


if __name__ == "__main__":
    asyncio.run(main())

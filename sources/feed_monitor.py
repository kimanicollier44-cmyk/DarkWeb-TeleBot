import os
import aiohttp
from aiohttp_socks import ProxyConnector

TOR_PROXY = os.getenv("TOR_SOCKS_PROXY", "").strip()

async def fetch_text_feed(url: str, use_tor: bool = False, timeout_sec: int = 20) -> str:
    """
    Fetches plain-text/XML/JSON feed content safely without downloading binary attachments.
    Routes through a local Tor SOCKS5 proxy when use_tor=True and TOR_SOCKS_PROXY is set.
    """
    connector = ProxyConnector.from_url(TOR_PROXY) if (use_tor and TOR_PROXY) else None
    timeout = aiohttp.ClientTimeout(total=timeout_sec)

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        async with session.get(url, allow_redirects=True) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "").lower()
            if not any(t in content_type for t in ("text", "json", "xml", "rss", "atom")):
                raise ValueError(f"Blocked non-text content type: {content_type}")
            return await resp.text(errors="replace")

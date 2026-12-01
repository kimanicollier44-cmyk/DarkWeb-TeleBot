import asyncio
import os
import hashlib
import logging
import aiohttp
from datetime import datetime
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy import Column, String, DateTime, Text

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("telebot-crawler")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://telebot_user:password@db:5432/telebot_db")
SOCKS_PROXY = os.getenv("SOCKS_PROXY", "socks5h://tor-proxy:9050")
TOR_HOST = os.getenv("TOR_CONTROL_HOST", "tor-proxy")
TOR_PORT = int(os.getenv("TOR_CONTROL_PORT", 9051))

Base = declarative_base()

class LeakRecord(Base):
    __tablename__ = "leak_records"
    id = Column(String, primary_key=True)  # SHA-256 hash
    source_url = Column(Text, nullable=False)
    content_snippet = Column(Text, nullable=False)
    detected_at = Column(DateTime, default=datetime.utcnow)

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def rotate_tor_circuit():
    """Sends a NEWNYM signal to the Tor control port to get a fresh exit IP."""
    try:
        reader, writer = await asyncio.open_connection(TOR_HOST, TOR_PORT)
        writer.write(b"AUTHENTICATE \"\"\r\n")
        await writer.drain()
        response = await reader.readline()
        if b"250" in response:
            writer.write(b"SIGNAL NEWNYM\r\n")
            await writer.drain()
            await reader.readline()
            logger.info("Successfully rotated Tor circuit.")
        writer.close()
        await writer.wait_closed()
    except Exception as e:
        logger.error(f"Failed to rotate Tor circuit: {e}")

async def fetch_onion_target(url: str):
    """Fetches an onion service via SOCKS5 proxy with Tor DNS resolution."""
    connector = aiohttp.TCPConnector()
    # Note: aiohttp requires aiodns/pysocks setup for socks5h; alternatively use proxy connector
    try:
        from aiohttp_socks import ProxyConnector
        connector = ProxyConnector.from_url(SOCKS_PROXY)
    except ImportError:
        logger.warning("aiohttp_socks not installed; proxy routing may fall back or require configuration.")

    async with aiohttp.ClientSession(connector=connector) as session:
        try:
            async with session.get(url, timeout=30) as response:
                if response.status == 200:
                    return await response.text()
                logger.warning(f"Target {url} returned status code {response.status}")
        except Exception as e:
            logger.error(f"Error scraping {url}: {e}")
        return None

async def process_and_deduplicate(url: str, content: str):
    content_hash = hashlib.sha256(content.encode('utf-8')).hexdigest()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            existing = await session.get(LeakRecord, content_hash)
            if existing:
                logger.info(f"Duplicate content found for hash {content_hash[:8]}. Suppressing alert.")
                return False
            
            record = LeakRecord(id=content_hash, source_url=url, content_snippet=content[:500])
            session.add(record)
            logger.info(f"New unique leak indexed: {content_hash[:8]}")
            return True

async def scraper_loop():
    # Ensure tables exist
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    targets = [
        # Example placeholder onion or monitoring endpoint
        "http://expyuz4wqqfd2nv3.onion" 
    ]

    while True:
        for target in targets:
            logger.info(f"Scraping target: {target}")
            html_content = await fetch_onion_target(target)
            if html_content:
                is_new = await process_and_deduplicate(target, html_content)
                if is_new:
                    # Queue alert dispatch to Redis/Bot core here
                    pass
            await rotate_tor_circuit()
            await asyncio.sleep(60)
        await asyncio.sleep(300)

if __name__ == "__main__":
    asyncio.run(scraper_loop())

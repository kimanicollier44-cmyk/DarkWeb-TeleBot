import hashlib
import os
import re
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.getenv("DEDUP_DB_PATH", "alerts_dedup.db")


def compute_alert_hash(source: str, keywords: list[str], snippet: str) -> str:
    """Builds a deterministic SHA-256 fingerprint from normalized alert fields."""
    normalized_source = source.strip().lower()
    normalized_kw = ",".join(sorted({k.strip().lower() for k in keywords if k.strip()}))
    normalized_snippet = re.sub(r"\s+", " ", snippet.strip().lower())
    payload = f"{normalized_source}|{normalized_kw}|{normalized_snippet}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class AlertDeduplicator:
    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS seen_alerts (
                    alert_hash TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    first_seen_utc TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def claim_if_new(self, alert_hash: str, source: str, keywords: list[str]) -> bool:
        """
        Returns True if alert_hash was not previously recorded and inserts it.
        Returns False if the alert is a duplicate.
        """
        now_utc = datetime.now(timezone.utc).isoformat()
        kw_str = ",".join(sorted({k.strip().lower() for k in keywords if k.strip()}))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO seen_alerts (alert_hash, source, keywords, first_seen_utc)
                VALUES (?, ?, ?, ?)
                """,
                (alert_hash, source, kw_str, now_utc),
            )
            conn.commit()
            return cur.rowcount == 1

    def release(self, alert_hash: str) -> None:
        """Removes a claimed hash if Telegram delivery fails so it can retry later."""
        with self._connect() as conn:
            conn.execute("DELETE FROM seen_alerts WHERE alert_hash = ?", (alert_hash,))
            conn.commit()

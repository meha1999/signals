from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import feedparser
import requests
from dateutil import parser as dtparser
from sqlalchemy.orm import Session

from ..models import RawSignal

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0 Safari/537.36"
)

DEFAULT_TIMEOUT_SECONDS = 20


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_date(value: Optional[str]) -> datetime:
    """
    Parse RSS date fields robustly and return timezone-aware UTC datetime.
    """
    if not value:
        return _utc_now()
    try:
        dt = dtparser.parse(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return _utc_now()


def fetch_feed_content(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> bytes:
    """
    Fetch RSS/Atom feed bytes with a browser-like User-Agent.
    Many Persian news sites require UA / Accept headers to avoid 403/HTML redirects.
    """
    headers = {
        "User-Agent": UA,
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
        "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.7,en;q=0.6",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }

    last_err: Optional[Exception] = None
    for _ in range(3):
        try:
            resp = requests.get(url, headers=headers,
                                timeout=timeout, allow_redirects=True)
            resp.raise_for_status()
            return resp.content
        except Exception as e:
            last_err = e

    raise RuntimeError(f"Failed to fetch feed: {url} ({last_err})")


def parse_feed(url: str) -> feedparser.FeedParserDict:
    """
    Fetch + parse RSS/Atom.
    """
    content = fetch_feed_content(url)
    return feedparser.parse(content)


def ingest_rss(db: Session, feed_url: str, limit: int = 50) -> int:
    """
    Ingest RSS/Atom entries into raw_signals.

    Returns:
        int: number of inserted rows.
    """
    feed = parse_feed(feed_url)
    source_name = (feed.feed.get("title") or feed_url)[:128]

    inserted = 0

    entries = getattr(feed, "entries", []) or []
    for entry in entries[:limit]:
        title = entry.get("title")
        if not title:
            continue

        link = entry.get("link")
        published = entry.get("published") or entry.get(
            "updated") or entry.get("pubDate")
        ts = parse_date(published)

        exists = (
            db.query(RawSignal)
            .filter(
                RawSignal.source == "rss",
                RawSignal.source_name == source_name,
                RawSignal.signal_text == title,
                RawSignal.ts == ts,
            )
            .first()
        )

        if exists:
            continue

        db.add(
            RawSignal(
                source="rss",
                source_name=source_name,
                signal_text=title,
                url=link,
                ts=ts,
                value=None,
            )
        )
        inserted += 1

    db.commit()
    return inserted

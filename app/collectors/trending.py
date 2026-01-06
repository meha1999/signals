from pytrends.request import TrendReq
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from ..models import RawSignal


def ingest_daily_trends(db: Session, geo: str = "IR", tz: int = 210, hl: str = "fa-IR") -> int:
    pytrends = TrendReq(
        hl=hl,
        tz=tz,
        timeout=(10, 25),
        retries=2,
        backoff_factor=0.3,
    )

    df = pytrends.daily_trends(geo=geo)

    if df is None or df.empty:
        return 0

    now = datetime.now(timezone.utc)
    inserted = 0

    cols = {c.lower(): c for c in df.columns}
    query_col = cols.get("query", df.columns[0])
    value_col = cols.get("value", None)

    for _, row in df.iterrows():
        term = str(row[query_col]).strip()
        if not term:
            continue

        traffic = None
        if value_col:
            try:
                traffic = float(row[value_col])
            except Exception:
                traffic = None

        exists = db.query(RawSignal).filter(
            RawSignal.source == "trending",
            RawSignal.source_name == "google_daily_trends",
            RawSignal.signal_text == term,
            RawSignal.ts >= now.replace(
                hour=0, minute=0, second=0, microsecond=0),
        ).first()
        if exists:
            continue

        db.add(RawSignal(
            source="trending",
            source_name="google_daily_trends",
            signal_text=term,
            url=None,
            ts=now,
            value=traffic,
            raw_payload=None,
        ))
        inserted += 1

    db.commit()
    return inserted

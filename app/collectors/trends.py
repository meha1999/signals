from pytrends.request import TrendReq
from datetime import timezone
from sqlalchemy.orm import Session
from ..models import RawSignal


def ingest_trends(
    db: Session,
    keywords: list[str],
    geo: str,
    tz: int,
    timeframe: str,
):
    if not keywords:
        return

    pytrends = TrendReq(hl="fa-IR", tz=tz)

    chunk_size = 5
    for i in range(0, len(keywords), chunk_size):
        chunk = keywords[i:i+chunk_size]
        pytrends.build_payload(chunk, geo=geo, timeframe=timeframe)
        df = pytrends.interest_over_time()

        if df.empty:
            continue

        for ts, row in df.iterrows():
            ts = ts.replace(tzinfo=timezone.utc)
            for kw in chunk:
                db.add(
                    RawSignal(
                        source="trends",
                        source_name="google_trends",
                        signal_text=kw,
                        url=None,
                        ts=ts,
                        value=float(row[kw])
                    )
                )

        db.commit()

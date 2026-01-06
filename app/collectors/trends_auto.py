from datetime import timezone
from sqlalchemy.orm import Session
from pytrends.request import TrendReq

from ..models import RawSignal
from .auto_keywords import pick_top_keywords


def ingest_trends_auto(
    db: Session,
    geo: str = "IR",
    tz: int = 210,
    timeframe: str = "now 7-d",
    top_n_keywords: int = 15,
) -> dict:
    """
    1) از RSS top keywords می‌گیرد
    2) interest_over_time می‌گیرد
    3) در DB ذخیره می‌کند با source=trends_auto
    """
    keywords = pick_top_keywords(db, hours=24, top_n=top_n_keywords)
    if not keywords:
        return {"inserted": 0, "keywords": []}

    pytrends = TrendReq(hl="fa-IR", tz=tz, timeout=(10, 25),
                        retries=2, backoff_factor=0.3)

    inserted = 0
    chunk_size = 5
    errors: list = []

    for i in range(0, len(keywords), chunk_size):
        chunk = keywords[i:i+chunk_size]
        try:
            pytrends.build_payload(chunk, geo=geo, timeframe=timeframe)
            df = pytrends.interest_over_time()
        except Exception as e:
            errors.append({"chunk": chunk, "error": str(e)})
            continue

        if df is None or df.empty:
            continue

        for ts, row in df.iterrows():
            try:
                ts = ts.replace(tzinfo=timezone.utc)
            except Exception:
                pass
            for kw in chunk:
                if kw not in row:
                    continue
                try:
                    val = float(row[kw])
                except Exception:
                    continue
                db.add(RawSignal(
                    source="trends_auto",
                    source_name="google_trends_interest_over_time",
                    signal_text=kw,
                    url=None,
                    ts=ts,
                    value=val,
                    raw_payload=None,
                ))
                inserted += 1

        db.commit()

    out = {"inserted": inserted, "keywords": keywords}
    if errors:
        out["errors"] = errors
    return out

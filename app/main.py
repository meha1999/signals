from fastapi import FastAPI, Depends, Query
from sqlalchemy.orm import Session
from datetime import datetime

from .db import Base, engine, SessionLocal
from .models import RawSignal
from .schemas import RawSignalOut
from .workers.scheduler import start_scheduler
from .config import settings

from .collectors.rss import ingest_rss
from .collectors.trends import ingest_trends
from .collectors.trending import ingest_daily_trends
from .collectors.trends_auto import ingest_trends_auto


from .collectors.auto_keywords import pick_top_keywords, pick_top_keywords_debug

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Signals Collector")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.on_event("startup")
def startup():
    start_scheduler()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/signals", response_model=list[RawSignalOut])
def list_signals(
    db: Session = Depends(get_db),
    source: str | None = Query(None),
    q: str | None = Query(None),
    since: datetime | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
):
    query = db.query(RawSignal).order_by(RawSignal.ts.desc())

    if source:
        query = query.filter(RawSignal.source == source)
    if q:
        query = query.filter(RawSignal.signal_text.ilike(f"%{q}%"))
    if since:
        query = query.filter(RawSignal.ts >= since)

    return query.limit(limit).all()


@app.post("/run/rss")
def run_rss_now(db: Session = Depends(get_db)):
    results = []
    total = 0

    for feed in settings.rss_feed_list:
        try:
            ins = int(ingest_rss(db, feed))
            results.append({"feed": feed, "inserted": ins})
            total += ins
        except Exception as e:
            results.append({"feed": feed, "error": str(e)})

    return {"ok": True, "total_inserted": total, "results": results}


@app.post("/run/trends")
def run_trends_now(db: Session = Depends(get_db)):
    ingest_trends(
        db,
        keywords=settings.trends_keyword_list,
        geo=settings.trends_geo,
        tz=settings.trends_tz,
        timeframe=settings.trends_timeframe,
    )
    return {"ok": True, "keywords": len(settings.trends_keyword_list)}


@app.post("/run/trending")
def run_trending_now(db: Session = Depends(get_db)):
    inserted = ingest_daily_trends(
        db,
        geo=settings.trends_geo,
        tz=settings.trends_tz,
        hl="fa-IR",
    )
    return {"ok": True, "inserted": inserted, "geo": settings.trends_geo}


@app.post("/run/trends/auto")
def run_trends_auto_now(db: Session = Depends(get_db)):
    result = ingest_trends_auto(
        db,
        geo=settings.trends_geo,
        tz=settings.trends_tz,
        timeframe=settings.trends_timeframe,
        top_n_keywords=15,
    )
    return {"ok": True, **result}


@app.get("/keywords/auto/debug")
def keywords_auto_debug(
    hours: int = 48,
    top_n: int = 30,
    recent_hours: int = 3,
    semantic: int = 1,
    db: Session = Depends(get_db),
):
    model_name = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" if semantic != 0 else "__DISABLE__"
    items = pick_top_keywords_debug(
        db,
        hours=hours,
        top_n=top_n,
        recent_hours=recent_hours,
        model_name=model_name,
    )
    return {"ok": True, "hours": hours, "top_n": top_n, "recent_hours": recent_hours, "semantic": semantic, "items": items}


@app.get("/keywords/auto")
def keywords_auto(
    hours: int = 48,
    top_n: int = 30,
    semantic: int = 1,
    db: Session = Depends(get_db),
):
    if semantic == 0:
        out = pick_top_keywords_debug(
            db,
            hours=hours,
            top_n=top_n,
            recent_hours=3,
            model_name="__DISABLE__",
        )
        return {
            "ok": True,
            "hours": hours,
            "top_n": top_n,
            "semantic": semantic,
            "keywords": [x["keyword"] for x in out],
        }

    kws = pick_top_keywords(db, hours=hours, top_n=top_n)
    return {"ok": True, "hours": hours, "top_n": top_n, "semantic": semantic, "keywords": kws}

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session
from ..db import SessionLocal
from ..config import settings
from ..collectors.rss import ingest_rss
from ..collectors.trends import ingest_trends
from ..collectors.trends_auto import ingest_trends_auto

scheduler = BackgroundScheduler(timezone=settings.timezone)


def run_rss():
    db: Session = SessionLocal()
    try:
        for feed in settings.rss_feed_list:
            ingest_rss(db, feed)
    finally:
        db.close()


def run_trends():
    db: Session = SessionLocal()
    try:
        ingest_trends(
            db,
            keywords=settings.trends_keyword_list,
            geo=settings.trends_geo,
            tz=settings.trends_tz,
            timeframe=settings.trends_timeframe,
        )
    finally:
        db.close()


def run_trends_auto():
    db: Session = SessionLocal()
    try:
        ingest_trends_auto(
            db,
            geo=settings.trends_geo,
            tz=settings.trends_tz,
            timeframe=settings.trends_timeframe,
            top_n_keywords=15,
        )
    finally:
        db.close()


def start_scheduler():
    scheduler.add_job(run_rss, IntervalTrigger(minutes=60))
    scheduler.add_job(run_trends, IntervalTrigger(hours=12))
    scheduler.add_job(run_trends_auto, IntervalTrigger(hours=6))
    scheduler.start()

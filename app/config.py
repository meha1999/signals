from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List

class Settings(BaseSettings):
    database_url: str = Field(alias="DATABASE_URL")
    timezone: str = Field(default="Europe/Berlin", alias="TIMEZONE")

    rss_feeds: str = Field(default="", alias="RSS_FEEDS")

    trends_geo: str = Field(default="IR", alias="TRENDS_GEO")
    trends_keywords: str = Field(default="", alias="TRENDS_KEYWORDS")
    trends_tz: int = Field(default=210, alias="TRENDS_TZ")
    trends_timeframe: str = Field(default="now 7-d", alias="TRENDS_TIMEFRAME")

    @property
    def rss_feed_list(self) -> List[str]:
        return [x.strip() for x in self.rss_feeds.split(",") if x.strip()]

    @property
    def trends_keyword_list(self) -> List[str]:
        return [x.strip() for x in self.trends_keywords.split(",") if x.strip()]

settings = Settings()

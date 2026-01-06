from pydantic import BaseModel
from datetime import datetime

class RawSignalOut(BaseModel):
    id: int
    source: str
    source_name: str
    signal_text: str
    url: str | None
    ts: datetime
    value: float | None

    class Config:
        from_attributes = True


class KeywordScoreOut(BaseModel):
    keyword: str
    final_score: float
    semantic_score: float | None
    burst_score: float
    source_weight: float
    recent_hits: int
    baseline_hits: int
    recent_hours: int
    baseline_hours: int
import logging
import re
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import List, Dict, Any, Tuple, Optional

from sqlalchemy.orm import Session
from rapidfuzz import fuzz

from ..models import RawSignal

logger = logging.getLogger("app.keywords")
logger.setLevel(logging.INFO)


try:
    import yake
except Exception:
    yake = None


try:
    from keybert import KeyBERT
    from sentence_transformers import SentenceTransformer
except Exception:
    KeyBERT = None
    SentenceTransformer = None


FA_STOP = set([
    "و", "در", "به", "از", "با", "برای", "تا", "که", "یا", "این", "آن", "یک", "بر", "روی",
    "را", "های", "ها", "هر", "هم", "همه", "نیز", "اما", "ولی", "اگر", "چون", "زیرا", "پس",

    "است", "هست", "هستند", "بود", "بوده", "باشد",
    "شد", "شده", "شوند", "شود",
    "کرد", "کرده", "کردند", "کند",
    "می", "میشود", "می‌شود", "می‌کند", "می‌کنند", "می‌کنیم", "می‌کنید",

    "اعلام", "گفت", "خبر", "گزارش", "جدید", "افزایش", "کاهش", "رونمایی", "معرفی",
    "برگزاری", "برگزار", "ویژه", "ملی", "عمومی", "عنوان", "بررسی",

    "امروز", "دیروز", "فردا", "اکنون", "الان", "همینک",
    "روز", "شب", "صبح", "عصر",
    "دی", "ماه", "سال", "هفته", "ساعت", "دقیقه", "ثانیه",

    "هزار", "میلیون", "میلیارد", "ریال", "تومان", "درصد",
])


BAD_START = set(["آغاز", "شروع", "نمایش", "نسخه",
                "خبرخوش", "گزارش", "اعلام", "بررسی"])
BAD_END = set(["انواع", "جدید", "بزرگ", "مردم", "دارندگان", "مختلف", "ویژه"])


GEO_BLACKLIST = set([
    "ایران", "تهران", "اصفهان", "فارس", "قزوین", "گیلان", "مازندران", "خوزستان", "کرمان",
    "آذربایجان", "آذربایجان غربی", "آذربایجان شرقی", "کردستان", "کرمانشاه",
])


_ARABIC_DIACRITICS = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_KASHIDA = "\u0640"
_ZWNJ = "\u200c"
_FA_NUM = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_AR_NUM = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

_SUFFIX_RE = re.compile(
    r"(های|ها|ترین|تر|سازی|شدن|کردن|کننده|کنندگان|گر|گری|مند|انه|وار)$")


def normalize_title(s: str) -> str:
    s = (s or "")
    s = s.replace("ي", "ی").replace("ك", "ک")
    s = s.translate(_FA_NUM).translate(_AR_NUM)
    s = s.replace(_KASHIDA, "")
    s = _ARABIC_DIACRITICS.sub("", s)
    s = s.replace(_ZWNJ, " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"[^\w\sآ-یA-Za-z0-9\-]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _has_fa_letter(s: str) -> bool:
    return re.search(r"[آ-ی]", s or "") is not None


def tokenize_fa(text: str) -> List[str]:
    s = normalize_title(text)
    toks: List[str] = []
    for t in s.split():
        if len(t) < 2:
            continue
        if t.isdigit():
            continue

        t = _SUFFIX_RE.sub("", t).strip()
        if len(t) < 2:
            continue

        if t in FA_STOP:
            continue
        if not _has_fa_letter(t):
            continue

        toks.append(t)
    return toks


def _is_bad_phrase(p: str) -> bool:
    p = normalize_title(p)
    if len(p) < 3:
        return True
    if not _has_fa_letter(p):
        return True

    toks = p.split()
    if len(toks) < 2:
        return True

    if any(t in FA_STOP for t in toks):
        return True

    if toks[0] in BAD_START:
        return True
    if toks[-1] in BAD_END:
        return True

    if p in {"ثبت نام", "رئیس جمهور", "بهره برداری"}:
        return True

    if p in GEO_BLACKLIST:
        return True

    return False


def dedup_phrases(items: List[str], threshold: int = 92) -> List[str]:
    out: List[str] = []
    out_norm: List[str] = []
    for it in items:
        it = normalize_title(it)
        if _is_bad_phrase(it):
            continue
        nn = normalize_title(it)
        if any(fuzz.token_set_ratio(nn, prev) >= threshold for prev in out_norm):
            continue
        out.append(it)
        out_norm.append(nn)
    return out


def generate_ngram_candidates(titles: List[str], ngram_min: int = 2, ngram_max: int = 3) -> Tuple[List[str], Dict[str, int]]:
    freq: Dict[str, int] = {}
    for t in titles:
        toks = tokenize_fa(t)
        if len(toks) < ngram_min:
            continue

        for n in range(ngram_min, ngram_max + 1):
            if len(toks) < n:
                continue
            for i in range(0, len(toks) - n + 1):
                p = " ".join(toks[i:i+n])
                if _is_bad_phrase(p):
                    continue
                freq[p] = freq.get(p, 0) + 1

    cand = [c for c, f in freq.items() if f >= 2]
    cand.sort(key=lambda x: freq.get(x, 0), reverse=True)
    return cand[:500], freq


def burst_score(recent: int, baseline: int) -> float:
    b = math.log((recent + 1.5) / (baseline + 2.5))
    fb = math.log(1 + recent)
    return b * 1.2 + fb * 0.8


def tfidf_like(df: int, N: int) -> float:
    return (math.log((N + 1) / (df + 1)) + 1.0)


def source_weight(source_name: str) -> float:
    s = (source_name or "").lower()
    if "mostvisited" in s:
        return 1.25
    if "mostcommented" in s:
        return 1.35
    if "bbc" in s:
        return 1.10
    return 1.0


def yake_keywords_from_text(text: str, max_ngram: int = 3, top_k: int = 80) -> Dict[str, float]:
    """
    Returns dict kw -> score (lower is better in YAKE)
    We'll invert later to make higher=better.
    """
    if yake is None:
        return {}

    try:
        kw_extractor = yake.KeywordExtractor(
            lan="fa", n=max_ngram, top=top_k, dedupLim=0.9)
    except Exception:
        kw_extractor = yake.KeywordExtractor(
            lan="en", n=max_ngram, top=top_k, dedupLim=0.9)

    out = {}
    for kw, sc in kw_extractor.extract_keywords(text):
        kw = normalize_title(kw)
        if _is_bad_phrase(kw):
            continue
        out[kw] = float(sc)
    return out


@dataclass
class TitleRow:
    text: str
    source_name: str
    ts: datetime


def _fetch_titles(db: Session, hours: int, limit: int = 1500) -> List[TitleRow]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (
        db.query(RawSignal.signal_text, RawSignal.source_name, RawSignal.ts)
        .filter(RawSignal.source == "rss", RawSignal.ts >= since)
        .order_by(RawSignal.ts.desc())
        .limit(limit)
        .all()
    )
    return [TitleRow(text=str(t), source_name=str(s or ""), ts=ts) for (t, s, ts) in rows if t]


def pick_top_keywords_debug(
    db: Session,
    hours: int = 48,
    top_n: int = 30,
    recent_hours: int = 3,
    model_name: str = "__DISABLE__",
) -> List[Dict[str, Any]]:
    t_all = time.time()
    logger.info("KW: start | hours=%s top_n=%s recent_hours=%s",
                hours, top_n, recent_hours)

    rows = _fetch_titles(db, hours=hours, limit=1500)
    if len(rows) < 30:
        logger.info("KW: not enough rows (%d) -> []", len(rows))
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=recent_hours)
    recent_rows = [r for r in rows if r.ts >= cutoff]

    baseline_titles = [r.text for r in rows]
    recent_titles = [r.text for r in recent_rows]

    t0 = time.time()
    candidates, freq_map = generate_ngram_candidates(baseline_titles, 2, 3)
    logger.info("KW: ngram candidates=%d in %.2fs",
                len(candidates), time.time() - t0)
    if not candidates:
        return []

    base_docs = [normalize_title(t) for t in baseline_titles]
    rec_docs = [normalize_title(t) for t in recent_titles]
    N = max(1, len(base_docs))

    df_map: Dict[str, int] = {}
    rec_map: Dict[str, int] = {}

    t0 = time.time()
    for c in candidates:
        nc = normalize_title(c)
        df_map[c] = sum(1 for d in base_docs if nc in d)
        rec_map[c] = sum(1 for d in rec_docs if nc in d)
    logger.info("KW: df/recent computed in %.2fs", time.time() - t0)

    t0 = time.time()
    recent_text = " . ".join(normalize_title(t) for t in recent_titles[:300])
    yake_map = yake_keywords_from_text(recent_text, max_ngram=3, top_k=120)
    logger.info("KW: YAKE=%s in %.2fs",
                "on" if yake_map else "off/empty", time.time() - t0)

    scored: List[Dict[str, Any]] = []
    for c in candidates:
        df = int(df_map.get(c, 0))
        r = int(rec_map.get(c, 0))
        b = max(0, df - r)

        if df < 2:
            continue

        if df > int(0.35 * N):
            continue

        burst = burst_score(r, b)
        tfidf = tfidf_like(df, N)
        f = int(freq_map.get(c, 0))

        sw = 1.0
        hits = 0
        wsum = 0.0
        nc = normalize_title(c)
        for rr in recent_rows:
            if nc in normalize_title(rr.text):
                hits += 1
                wsum += source_weight(rr.source_name)
        if hits > 0:
            sw = min(1.6, 0.9 + (wsum / hits))

        yake_sc = None
        yake_bonus = 0.0
        if yake_map:

            if c in yake_map:
                yake_sc = float(yake_map[c])
            else:

                best = None
                for k, sc in yake_map.items():
                    if nc in normalize_title(k):
                        best = sc if best is None else min(best, sc)
                if best is not None:
                    yake_sc = float(best)

            if yake_sc is not None:

                yake_bonus = min(2.0, 1.0 / max(1e-6, yake_sc))

        final = (burst * 1.4 + tfidf * 0.9 + yake_bonus *
                 1.2 + math.log(1 + f) * 0.1) * sw

        scored.append({
            "keyword": c,
            "final_score": float(final),
            "burst_score": float(burst),
            "tfidf": float(tfidf),
            "recent_hits": r,
            "df": df,
            "freq": f,
            "source_weight": float(sw),
            "yake_score": yake_sc,
            "yake_bonus": float(yake_bonus),
        })

    scored.sort(key=lambda x: x["final_score"], reverse=True)

    out: List[Dict[str, Any]] = []
    out_norm: List[str] = []
    for item in scored:
        kw = item["keyword"]
        nkw = normalize_title(kw)

        if _is_bad_phrase(kw):
            continue
        if any(fuzz.token_set_ratio(nkw, prev) >= 92 for prev in out_norm):
            continue

        out.append(item)
        out_norm.append(nkw)
        if len(out) >= top_n:
            break

    logger.info("KW: done in %.2fs | returned=%d",
                time.time() - t_all, len(out))
    return out


def pick_top_keywords(db: Session, hours: int = 48, top_n: int = 30) -> List[str]:
    out = pick_top_keywords_debug(
        db, hours=hours, top_n=top_n, recent_hours=3, model_name="__DISABLE__")
    return [x["keyword"] for x in out]

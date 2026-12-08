"""Berita dari RSS Google News (gratis): katalis positif top 10, sentimen pemberat bottom 5, berita sektor.

Setiap butir memuat sumber, tanggal, dan link. Bila jaringan/RSS gagal, bagian berita dilewati (narasi tetap jalan).
"""
import email.utils
import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

from core import config as cfg

log = logging.getLogger(__name__)
C = cfg.SETTINGS["catalysts"]
RSS = "https://news.google.com/rss/search?q={q}&hl=id&gl=ID&ceid=ID:id"
SECTOR_QUERY = {
    "Energy": "saham sektor energi batu bara migas", "Basic Materials": "saham sektor barang baku nikel",
    "Industrials": "saham sektor industri otomotif alat berat", "Consumer Non-Cyclicals": "saham sektor konsumen primer",
    "Consumer Cyclicals": "saham sektor konsumen non-primer ritel", "Healthcare": "saham sektor kesehatan farmasi rumah sakit",
    "Financials": "saham sektor perbankan keuangan", "Infrastructures": "saham sektor infrastruktur telekomunikasi",
    "Properties & Real Estate": "saham sektor properti", "Technology": "saham sektor teknologi",
    "Transportation & Logistic": "saham sektor transportasi logistik",
}


def _fetch(query: str) -> list[dict]:
    if cfg.NO_NETWORK or not C.get("enabled", True):
        return []
    url = RSS.format(q=urllib.parse.quote(f"{query} when:{C.get('days', 30)}d"))
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as e:      # jaringan / format RSS berubah: lewati
        log.warning("RSS gagal (%s): %s", query, e)
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=C.get("days", 30))
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(f" - {src}"):
            title = title[: -len(src) - 3].strip()
        try:
            dt = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if dt < cutoff:
            continue
        out.append({"title": title, "source": src or "Google News", "date": dt, "link": it.findtext("link") or ""})
    return sorted(out, key=lambda x: x["date"], reverse=True)


INFORMAL = ("melonjak", "lonjakan", "anjlok", "meroket", "terjun bebas", "ambruk", "terbang", "nyungsep",
            "boncos", "gila", "heboh", "wow")


def _clean(title: str) -> bool:
    """Judul berita dengan bahasa informal dilewati agar nada laporan tetap profesional."""
    low = title.lower()
    return not any(re.search(rf"\b{re.escape(w)}\b", low) for w in INFORMAL)


def _match(title: str, words: list[str]) -> bool:
    low = title.lower()
    return any(re.search(rf"\b{re.escape(w)}", low) for w in words)


def _fmt(prefix: str, it: dict) -> str:
    return f"{prefix}{it['title']} ([{it['source']}]({it['link']}), {it['date']:%d/%m/%Y})"


def company_news(ticker: str, name: str, positive: bool) -> list[str]:
    short = re.sub(r"\b(Tbk|PT|\(Persero\))\b", "", name, flags=re.I).strip()
    items = _fetch(f'"{ticker}" saham')
    words = C["positive_keywords"] if positive else C["negative_keywords"]
    other = C["negative_keywords"] if positive else C["positive_keywords"]
    hits = []
    for it in items:
        t = it["title"]
        if ticker not in t.upper() and short.split()[0].lower() not in t.lower():
            continue                                    # judul harus menyebut emiten
        if not _clean(t):
            continue
        if _match(t, words) and not (positive and _match(t, other)):
            hits.append(_fmt(f"{ticker}: ", it))
        if len(hits) >= C.get("max_per_company", 1):
            break
    return hits


def sector_news(sector: str) -> list[str]:
    items = _fetch(SECTOR_QUERY.get(sector, f"saham sektor {sector}"))
    return [_fmt("", it) for it in items if _clean(it["title"])][: C.get("max_sector_items", 2)]

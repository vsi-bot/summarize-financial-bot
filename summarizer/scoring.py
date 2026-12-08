"""Skor: metrik -> persentil 0-100 -> skor pilar (rata-rata) -> skor total (bobot AHP).

- Metrik bank dipersentilkan sesama bank, non-bank sesama non-bank.
- Ketahanan dipersentilkan di dalam sektor (opsional) karena leverage dipengaruhi model bisnis;
  skor ketahanan lintas-universe tetap dihitung untuk peta antarsektor.
- Pertumbuhan yang tidak bisa dihitung persentasenya: turnaround = nilai tengah, rugi = nilai terendah.
"""
import statistics
from dataclasses import dataclass, field

from core import config as cfg
from summarizer.metrics import GROWTH_KEYS, PILLARS, Metrics

SC = cfg.SCORING
W = SC["weights"]
PILLAR_ORDER = ["growth", "profitability", "resilience", "quality"]


@dataclass
class Scored:
    m: Metrics
    pct: dict = field(default_factory=dict)        # persentil per metrik
    pillar: dict = field(default_factory=dict)     # skor pilar (resilience = versi dalam-sektor bila aktif)
    res_universe: float = 50.0                     # ketahanan lintas-universe (untuk peta sektor)
    score: float = 0.0
    rank: int = 0
    pillar_rank: dict = field(default_factory=dict)
    sector_rank: int = 0
    sector_pillar_rank: dict = field(default_factory=dict)
    is_new: bool = False


def percentiles(values: dict[str, float | None], direction: int) -> dict[str, float]:
    """Persentil berbasis peringkat (0 = terburuk, 100 = terbaik); nilai sama mendapat rata-rata."""
    items = [(k, v * direction) for k, v in values.items() if v is not None]
    n = len(items)
    if n == 0:
        return {}
    if n == 1:
        return {items[0][0]: 50.0}
    items.sort(key=lambda x: x[1])
    out, i = {}, 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        p = ((i + j) / 2) / (n - 1) * 100
        for k in range(i, j + 1):
            out[items[k][0]] = p
        i = j + 1
    return out


def _metric_pct(group: list[Scored], key: str, direction: int) -> dict[str, float]:
    vals = {s.m.ticker: s.m.v.get(key) for s in group}
    out = percentiles(vals, direction)
    if key in GROWTH_KEYS:                       # status pertumbuhan non-numerik
        for s in group:
            stt = s.m.status.get(key)
            if stt == "turnaround":
                out[s.m.ticker] = SC["turnaround_percentile"]
            elif stt in ("to_loss", "loss"):
                out[s.m.ticker] = SC["loss_percentile"]
    return out


def _pillar(group: list[Scored], pillar: str, kind: str) -> dict[str, float]:
    per_metric = [_metric_pct(group, k, d) for k, d in PILLARS[kind][pillar]]
    for (k, _), pm in zip(PILLARS[kind][pillar], per_metric):   # simpan persentil per metrik (dipakai narasi)
        for s in group:
            if s.m.ticker in pm:
                s.pct[k] = pm[s.m.ticker]
    out = {}
    for s in group:
        vals = [pm[s.m.ticker] for pm in per_metric if s.m.ticker in pm]
        out[s.m.ticker] = statistics.mean(vals) if vals else 50.0
    return out


def score_universe(metrics: list[Metrics]) -> list[Scored]:
    scored = [Scored(m) for m in metrics]
    by_kind = {"bank": [s for s in scored if s.m.bank], "nonbank": [s for s in scored if not s.m.bank]}
    for kind, grp in by_kind.items():
        if not grp:
            continue
        for p in PILLAR_ORDER:
            res = _pillar(grp, p, kind)
            for s in grp:
                s.pillar[p] = res[s.m.ticker]
        for s in grp:
            s.res_universe = s.pillar["resilience"]
        if SC.get("resilience_within_sector", True):
            sectors = {s.m.sector for s in grp}
            for sec in sectors:
                sub = [s for s in grp if s.m.sector == sec]
                if len(sub) < SC.get("min_group_size", 3):
                    continue                   # kelompok terlalu kecil: tetap memakai persentil universe
                res = _pillar(sub, "resilience", kind)
                for s in sub:
                    s.pillar["resilience"] = res[s.m.ticker]
    for s in scored:
        s.score = sum(W[p] * s.pillar[p] for p in PILLAR_ORDER)
    _rank(scored, lambda s: s.score, "rank")
    for p in PILLAR_ORDER:
        order = sorted(scored, key=lambda s: (-s.pillar[p], -s.score))
        for i, s in enumerate(order, 1):
            s.pillar_rank[p] = i
    for sec in {s.m.sector for s in scored}:
        sub = [s for s in scored if s.m.sector == sec]
        for i, s in enumerate(sorted(sub, key=lambda s: -s.score), 1):
            s.sector_rank = i
        for p in PILLAR_ORDER:
            for i, s in enumerate(sorted(sub, key=lambda s: (-s.pillar[p], -s.score)), 1):
                s.sector_pillar_rank[p] = i
    return sorted(scored, key=lambda s: s.rank)


def _rank(scored, keyf, attr):
    for i, s in enumerate(sorted(scored, key=lambda s: (-keyf(s), s.m.ticker)), 1):
        setattr(s, attr, i)


# ======================================================================= peta antarsektor
@dataclass
class SectorRow:
    sector: str
    members: list
    med: dict = field(default_factory=dict)
    growers: int = 0
    decliners: int = 0
    pillar: dict = field(default_factory=dict)
    score: float = 0.0
    rank: int = 0
    pillar_rank: dict = field(default_factory=dict)


def _median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def score_sectors(scored: list[Scored]) -> list[SectorRow]:
    rows = []
    for sec in sorted({s.m.sector for s in scored}):
        mem = [s for s in scored if s.m.sector == sec]
        r = SectorRow(sec, mem)
        nb = [s for s in mem if not s.m.bank]
        r.med = {
            "rev_yoy": _median([s.m.v.get("rev_yoy") for s in mem]),
            "np_yoy": _median([s.m.v.get("np_yoy") for s in mem]),
            "roe": _median([s.m.v.get("roe") for s in mem]),
            "nde": _median([s.m.v.get("nde") for s in nb]) if nb else None,
            "cfo_np": _median([s.m.v.get("cfo_np") for s in nb]) if nb else None,
        }
        for s in mem:
            a, b = s.m.v.get("np"), s.m.v.get("np_py")
            if a is None or b is None:
                continue
            if a > b:
                r.growers += 1
            elif a < b:
                r.decliners += 1
        r.pillar = {
            "growth": statistics.median([s.pillar["growth"] for s in mem]),
            "profitability": statistics.median([s.pillar["profitability"] for s in mem]),
            "resilience": statistics.median([s.res_universe for s in mem]),
            "quality": statistics.median([s.pillar["quality"] for s in mem]),
        }
        r.score = sum(W[p] * r.pillar[p] for p in PILLAR_ORDER)
        rows.append(r)
    for i, r in enumerate(sorted(rows, key=lambda r: -r.score), 1):
        r.rank = i
    for p in PILLAR_ORDER:
        for i, r in enumerate(sorted(rows, key=lambda r: (-r.pillar[p], -r.score)), 1):
            r.pillar_rank[p] = i
    return sorted(rows, key=lambda r: r.rank)

"""Gambar tabel (PNG) untuk Discord: ranking IHSG, ranking per sektor, peta antarsektor."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from core import config as cfg  # noqa: E402
from core.fmt import idn  # noqa: E402

TH = cfg.SETTINGS["theme"]
RED, DARK, PALE = TH["header"], TH["header_growth"], TH["growth_fill"]
GREEN, NEG, GREY, TXT = "#2E7D32", "#C62828", "#7F7F7F", "#1A1A1A"
ROW_H = 0.42
W_ = cfg.SCORING["weights"]

SCORE_NOTE = (f"Score (0-100) = {W_['growth']:.0%} Growth + {W_['profitability']:.0%} Profitability + "
              f"{W_['resilience']:.0%} Resilience + {W_['quality']:.0%} Earnings Quality; pillar weights set via AHP "
              f"(Analytic Hierarchy Process), consistency ratio {str(cfg.SCORING['ahp_cr']).replace('.', ',')} (<0,10).")
RANK_NOTES = [
    "Each metric is converted to a 0-100 percentile vs. peers; a pillar score is the average percentile of its metrics. Rank 1 = best.",
    "Growth: net profit, operating profit & revenue YoY (banks: net profit, PPOP, NII, loans). "
    "Profitability: ROE, operating & net margin (banks: ROE, NIM, CIR).",
    "Resilience: net debt/equity & interest coverage, compared within sector (banks: cost of credit, equity/assets). "
    "Earnings Quality: CFO/net profit (banks: loan growth vs provision growth).",
]
BANK_NOTE = ("* Banks: revenue = total operating income; net margin = net profit / total operating income; "
             "net debt/equity and CFO/net profit not applicable.")
NEW_NOTE = "NEW = new reporting period released since the previous weekly update."
STATUS_LABEL = {"turnaround": ("Turnaround", GREEN), "to_loss": ("Turned to loss", NEG), "loss": ("Loss", NEG)}


# ------------------------------------------------------------------ sel
def cell_growth(x, status=None):
    if status in STATUS_LABEL:
        return STATUS_LABEL[status]
    if x is None:
        return ("-", GREY)
    return (("▲ +" if x >= 0 else "▼ -") + idn(abs(x) * 100, 1) + "%", GREEN if x >= 0 else NEG)


def cell_pct(x, d=1):
    return ("-", GREY) if x is None else (("-" if x < 0 else "") + idn(abs(x) * 100, d) + "%", TXT)


def cell_x(x):
    return ("-", GREY) if x is None else (("-" if x < 0 else "") + idn(abs(x), 2) + "x", TXT)


def cell_rank(r):
    return (f"#{r}", TXT)


# ------------------------------------------------------------------ penggambar
def render(path: Path, title: str, subtitle: str, cols, rows, footnotes, growth_cols=(), sep_after=None,
           sep_label=None) -> Path:
    """cols: [(header, width, align)]; rows: [{cells:[(text,color)], new:bool, bold:bool}]."""
    W = sum(c[1] for c in cols)
    n = len(rows) + (1 if sep_after is not None else 0)
    H = 1.5 + 0.62 + n * ROW_H + 0.22 * len(footnotes) + 0.45
    fig = plt.figure(figsize=(W, H), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    ax.text(0.2, 0.55, title, fontsize=15, fontweight="bold", color=RED, va="center")
    ax.text(0.2, 1.05, subtitle, fontsize=9.5, color=GREY, va="center")
    y, x = 1.4, 0
    for i, (h, w, al) in enumerate(cols):
        ax.add_patch(Rectangle((x, y), w, 0.62, color=DARK if i in growth_cols else RED))
        ax.text(x + 0.12 if al == "left" else x + w / 2, y + 0.31, h, color="white", fontsize=8.6,
                fontweight="bold", va="center", ha="left" if al == "left" else "center", linespacing=1.1)
        x += w
    y += 0.62
    fig.canvas.draw()
    for ri, r in enumerate(rows):
        if sep_after is not None and ri == sep_after:
            ax.add_patch(Rectangle((0, y), W, ROW_H, color="#F2F2F2"))
            ax.text(0.12, y + ROW_H / 2, sep_label, fontsize=8.5, fontweight="bold", color=GREY, va="center")
            y += ROW_H
        x = 0
        for ci, ((h, w, al), (txt, col)) in enumerate(zip(cols, r["cells"])):
            if ci in growth_cols:
                ax.add_patch(Rectangle((x, y), w, ROW_H, color=PALE))
            t = ax.text(x + 0.12 if al == "left" else x + w / 2, y + ROW_H / 2, txt, fontsize=8.6, color=col,
                        va="center", ha="left" if al == "left" else "center",
                        fontweight="bold" if (r.get("bold") and ci <= 1) else "normal")
            if ci == 1 and r.get("new"):        # badge NEW hijau (superscript) di samping kode emiten
                bb = t.get_window_extent(renderer=fig.canvas.get_renderer()).transformed(ax.transData.inverted())
                ax.text(bb.x1 + 0.04, y + 0.12, "NEW", fontsize=5.8, fontweight="bold", color="white",
                        va="center", ha="left", bbox=dict(boxstyle="round,pad=0.18", fc=GREEN, ec="none"))
            x += w
        ax.plot([0, W], [y + ROW_H, y + ROW_H], color="#E0E0E0", lw=0.6)
        y += ROW_H
    y += 0.25
    for f in footnotes:
        ax.text(0.12, y + 0.1, f, fontsize=7.4, color=GREY, va="center")
        y += 0.22
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return Path(path)


def _company_row(s, rank, pillar_rank, with_sector=True):
    v, st = s.m.v, s.m.status
    cells = [(str(rank), TXT), (s.m.ticker, TXT)]
    if with_sector:
        cells.append((s.m.sector, TXT))
    cells += [cell_growth(v.get("rev_yoy"), st.get("rev_yoy")), cell_growth(v.get("np_yoy"), st.get("np_yoy")),
              cell_pct(v.get("roe")), cell_pct(v.get("npm")),
              ("bank", GREY) if s.m.bank else cell_pct(v.get("nde"), 0),
              ("bank", GREY) if s.m.bank else cell_x(v.get("cfo_np")),
              cell_rank(pillar_rank["growth"]), cell_rank(pillar_rank["profitability"]),
              cell_rank(pillar_rank["resilience"]), cell_rank(pillar_rank["quality"]),
              (f"{s.score:.0f}", RED)]
    return {"cells": cells, "new": s.is_new, "bold": rank <= 3}


def company_cols(with_sector=True):
    cols = [("#", 0.45, "c"), ("Ticker", 1.25, "left")]
    if with_sector:
        cols.append(("Sector", 1.9, "left"))
    cols += [("Revenue\nYoY*", 1.15, "c"), ("Net Profit\nYoY", 1.15, "c"), ("ROE", 0.75, "c"),
             ("Net\nMargin*", 0.8, "c"), ("Net Debt/\nEquity", 0.85, "c"), ("CFO/\nNet Profit", 0.85, "c"),
             ("Growth\nRank", 0.75, "c"), ("Profitability\nRank", 1.0, "c"), ("Resilience\nRank", 0.9, "c"),
             ("Earnings\nQuality Rank", 1.05, "c"), ("Score", 0.65, "c")]
    return cols


def ihsg_table(path, scored, label, date_txt, top_n, bottom_n, source_note):
    top = scored[:top_n]
    bottom = scored[-bottom_n:] if len(scored) > top_n + bottom_n else scored[top_n:]
    rows = [_company_row(s, s.rank, s.pillar_rank) for s in top + bottom]
    any_bank = any(s.m.bank for s in top + bottom)
    notes = [SCORE_NOTE] + RANK_NOTES + ([BANK_NOTE] if any_bank else []) + \
        [NEW_NOTE + " The full ranking is available in the linked spreadsheet.", source_note]
    return render(path, f"Financial Strength Ranking - {label}", f"Top {top_n} & Bottom {bottom_n} | Updated {date_txt}",
                  company_cols(), rows, notes, growth_cols=(3, 4), sep_after=len(top) if bottom else None,
                  sep_label=f"BOTTOM {bottom_n}")


def sector_table(path, sector, members, label, date_txt, source_note):
    mem = sorted(members, key=lambda s: s.sector_rank)
    rows = [_company_row(s, s.sector_rank, s.sector_pillar_rank, with_sector=False) for s in mem]
    for r in rows:
        r["bold"] = r["cells"][0][0] == "1"
    any_bank = any(s.m.bank for s in mem)
    notes = [SCORE_NOTE] + RANK_NOTES + ([BANK_NOTE] if any_bank else [])
    if any(s.m.unit.startswith("USD") for s in mem):
        usd = ", ".join(s.m.ticker for s in mem if s.m.unit.startswith("USD"))
        notes.append(f"Growth is measured in each company's reporting currency (USD: {usd}).")
    notes += [NEW_NOTE, source_note]
    return render(path, f"{sector} Sector - Company Ranking {label}", f"IDX-IC sector: {sector} | Updated {date_txt}",
                  company_cols(False), rows, notes, growth_cols=(2, 3))


def sector_map_table(path, rows_s, label, date_txt, source_note):
    cols = [("#", 0.45, "c"), ("Sector", 2.2, "left"), ("Companies", 0.95, "c"), ("Median\nRevenue YoY*", 1.25, "c"),
            ("Median Net\nProfit YoY", 1.25, "c"), ("Profit\nGrowers", 0.9, "c"), ("Median\nROE", 0.85, "c"),
            ("Median Net\nDebt/Equity", 1.1, "c"), ("Median CFO/\nNet Profit", 1.1, "c"), ("Growth\nRank", 0.75, "c"),
            ("Profitability\nRank", 1.0, "c"), ("Resilience\nRank", 0.9, "c"), ("Earnings\nQuality Rank", 1.05, "c"),
            ("Score", 0.65, "c")]
    rows = []
    for r in rows_s:
        rows.append({"bold": r.rank == 1, "cells": [
            (str(r.rank), TXT), (r.sector, TXT), (str(len(r.members)), TXT), cell_growth(r.med["rev_yoy"]),
            cell_growth(r.med["np_yoy"]), (f"{r.growers}/{len(r.members)}", TXT), cell_pct(r.med["roe"]),
            cell_pct(r.med["nde"], 0) if r.med["nde"] is not None else ("bank", GREY),
            cell_x(r.med["cfo_np"]) if r.med["cfo_np"] is not None else ("bank", GREY),
            cell_rank(r.pillar_rank["growth"]), cell_rank(r.pillar_rank["profitability"]),
            cell_rank(r.pillar_rank["resilience"]), cell_rank(r.pillar_rank["quality"]), (f"{r.score:.0f}", RED)]})
    notes = ["Sector pillar = median of member companies' pillar scores (resilience compared across the whole universe); "
             "sectors are then scored with the same weights.",
             SCORE_NOTE,
             "Profit Growers = companies with higher YoY net profit / companies in the sector. "
             "Sector medians are used so that IDR and USD reporters are comparable.",
             "* Banks: revenue = total operating income.", source_note]
    return render(path, f"IDX-IC Sector Strength Map - {label}", f"{len(rows_s)} sectors | Updated {date_txt}",
                  cols, rows, notes, growth_cols=(3, 4))

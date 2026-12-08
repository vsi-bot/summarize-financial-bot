"""Spreadsheet ranking lengkap (diunggah sebagai Google Sheets; link-nya ditaruh di narasi)."""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core import config as cfg
from summarizer.scoring import PILLAR_ORDER

RED = cfg.SETTINGS["theme"]["header"].lstrip("#")
HDR = PatternFill("solid", fgColor=RED)
NEWF = PatternFill("solid", fgColor="E2F0D9")
W = cfg.SCORING["weights"]
STATUS = {"turnaround": "Turnaround", "to_loss": "Turned to loss", "loss": "Loss"}


def _header(ws, cols):
    for i, (h, w) in enumerate(cols, 1):
        c = ws.cell(1, i, h)
        c.fill, c.font = HDR, Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "C2"


def _g(s, key):
    stt = s.m.status.get(key)
    return STATUS.get(stt) if stt in STATUS else s.m.v.get(key)


def build(path: Path, scored, sectors, label: str, date_txt: str) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ranking"
    cols = [("Rank", 6), ("Ticker", 8), ("Company", 34), ("Sector", 22), ("Type", 9), ("New", 6), ("Score", 7),
            ("Growth Score", 9), ("Profitability Score", 11), ("Resilience Score", 10), ("Earnings Quality Score", 11),
            ("Growth Rank", 8), ("Profitability Rank", 11), ("Resilience Rank", 10), ("Earnings Quality Rank", 11),
            ("Sector Rank", 8), ("Revenue YoY*", 10), ("Net Profit YoY", 11), ("Operating Profit / PPOP YoY", 12),
            ("ROE", 8), ("Operating Margin / NIM", 11), ("Net Margin*", 9), ("Net Debt/Equity", 10),
            ("Interest Coverage (x)", 10), ("CFO/Net Profit (x)", 10), ("CIR", 8), ("Cost of Credit", 9),
            ("Equity/Assets", 9), ("Loan Growth", 9), ("Currency", 9)]
    _header(ws, cols)
    pct_cols = {17, 18, 19, 20, 21, 22, 23, 26, 27, 28, 29}
    for r, s in enumerate(scored, 2):
        v, b = s.m.v, s.m.bank
        row = [s.rank, s.m.ticker, s.m.name, s.m.sector, "Bank" if b else "Non-bank", "NEW" if s.is_new else "",
               round(s.score, 1)] + [round(s.pillar[p], 1) for p in PILLAR_ORDER] + \
              [s.pillar_rank[p] for p in PILLAR_ORDER] + [s.sector_rank,
               _g(s, "rev_yoy"), _g(s, "np_yoy"), _g(s, "ppop_yoy" if b else "op_yoy"), v.get("roe"),
               v.get("nim") if b else v.get("opm"), v.get("npm"), None if b else v.get("nde"),
               None if b else v.get("icr"), None if b else v.get("cfo_np"), v.get("cir"), v.get("coc"),
               v.get("eq_assets"), v.get("loan_yoy"), s.m.unit.split()[0]]
        for c, val in enumerate(row, 1):
            cell = ws.cell(r, c, val)
            if c in pct_cols and isinstance(val, float):
                cell.number_format = "0.0%"
            elif c in (24, 25) and isinstance(val, float):
                cell.number_format = "0.00"
        if s.is_new:
            ws.cell(r, 6).fill = NEWF

    ws2 = wb.create_sheet("Sectors")
    cols2 = [("Rank", 6), ("Sector", 24), ("Companies", 10), ("Score", 7), ("Growth Score", 9),
             ("Profitability Score", 11), ("Resilience Score", 10), ("Earnings Quality Score", 11),
             ("Median Revenue YoY", 11), ("Median Net Profit YoY", 11), ("Profit Growers", 9), ("Profit Decliners", 9),
             ("Median ROE", 9), ("Median Net Debt/Equity", 11), ("Median CFO/Net Profit (x)", 11), ("Members", 60)]
    _header(ws2, cols2)
    for r, x in enumerate(sectors, 2):
        row = [x.rank, x.sector, len(x.members), round(x.score, 1)] + [round(x.pillar[p], 1) for p in PILLAR_ORDER] + \
              [x.med["rev_yoy"], x.med["np_yoy"], x.growers, x.decliners, x.med["roe"], x.med["nde"], x.med["cfo_np"],
               ", ".join(s.m.ticker for s in sorted(x.members, key=lambda s: s.sector_rank))]
        for c, val in enumerate(row, 1):
            cell = ws2.cell(r, c, val)
            if c in (9, 10, 13, 14) and isinstance(val, float):
                cell.number_format = "0.0%"
            elif c == 15 and isinstance(val, float):
                cell.number_format = "0.00"

    ws3 = wb.create_sheet("Methodology")
    ws3.column_dimensions["A"].width = 130
    lines = [
        f"Financial Strength Ranking - {label} (updated {date_txt})",
        "",
        f"Score (0-100) = {W['growth']:.0%} Growth + {W['profitability']:.0%} Profitability + {W['resilience']:.0%} Resilience + {W['quality']:.0%} Earnings Quality.",
        f"Pillar weights were set with the Analytic Hierarchy Process (AHP); consistency ratio {cfg.SCORING['ahp_cr']} (< 0.10).",
        "Each metric is converted to a 0-100 percentile versus peers (banks vs banks, non-banks vs non-banks); a pillar score is the average percentile of its metrics.",
        "Resilience is compared within each IDX-IC sector because leverage depends on the business model (sectors with fewer than 3 companies use the whole universe).",
        "",
        "Growth: net profit YoY, operating profit YoY, revenue YoY. Banks: net profit, PPOP, NII and loan growth YoY.",
        "Profitability: ROE (annualised, average parent equity), operating margin, net margin. Banks: ROE, NIM (estimated), cost-to-income ratio.",
        "Resilience: net debt/equity, interest coverage. Banks: cost of credit (annualised provisions / average loans), equity/assets.",
        "Earnings Quality: operating cash flow / net profit. Banks: loan growth minus provision growth.",
        "",
        "Growth is cumulative year-to-date versus the same period last year (restated comparatives), in each company's reporting currency.",
        "Turnaround (loss to profit) receives the middle percentile (50) for that growth metric; turned to loss / continued loss receives the lowest (0).",
        "* Banks: revenue = total operating income; net margin = net profit / total operating income.",
        "Only companies that have released the reference period are ranked. NEW = new reporting period since the previous weekly update.",
        "Source: company financial statements (IDX), processed by idx-financial-bot.",
    ]
    for i, t in enumerate(lines, 1):
        ws3.cell(i, 1, t).font = Font(bold=(i == 1), size=12 if i == 1 else 10)
    wb.save(path)
    return Path(path)

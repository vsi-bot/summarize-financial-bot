"""Metrik per emiten untuk periode acuan (definisi mengikuti idx-financial-bot).

Semua nilai dalam satuan sheet Data (IDR Bn / USD Mn). Pertumbuhan = kumulatif periode berjalan vs
kolom pembanding laporan yang sama (basis restated). Pos neraca: kolom pembanding = posisi akhir tahun lalu.
"""
from dataclasses import dataclass, field

from core.fmt import growth, growth_status, safe_div
from summarizer.loader import Company, same_period_last_year


@dataclass
class Metrics:
    ticker: str
    name: str
    sector: str
    unit: str
    bank: bool
    period: str
    v: dict = field(default_factory=dict)        # nilai metrik (None = tidak tersedia)
    status: dict = field(default_factory=dict)   # status pertumbuhan: turnaround / to_loss / loss


def _avg(a, b):
    if a is None or b is None:
        return a if b is None else b
    return (a + b) / 2


def compute(c: Company, key: str, icr_cap: float = 100.0) -> Metrics:
    e = c.periods[key]
    cur, pr = e["cur"], e["prior"]
    q = int(key.split("-")[1][2]) if key.endswith(("tw1", "tw2", "tw3")) else 4
    ann = 4 / q
    m = Metrics(c.ticker, c.name, c.sector, c.unit, c.is_bank, key)
    v, st = m.v, m.status

    def g(k_cur, k_prior=None, name=None):
        a, b = cur.get(k_cur), pr.get(k_prior or k_cur)
        v[name or f"{k_cur}_yoy"] = growth(a, b)
        s = growth_status(a, b)
        if s:
            st[name or f"{k_cur}_yoy"] = s

    np_key = "net_profit_core" if "net_profit_core" in cur else "net_profit"
    np_, np_py = cur.get(np_key), pr.get(np_key)
    v["np"], v["np_py"] = np_, np_py
    g(np_key, name="np_yoy")
    eq, eq_ye = cur.get("bs_equity_parent"), pr.get("bs_equity_parent")
    avg_eq = _avg(eq, eq_ye)
    v["roe"] = None if np_ is None or not avg_eq or avg_eq <= 0 else np_ * ann / avg_eq

    if m.bank:
        toi, toi_py = cur.get("total_op_income"), pr.get("total_op_income")
        v["rev"], v["rev_py"] = toi, toi_py
        g("total_op_income", name="rev_yoy")
        g("nii")
        g("ppop")
        loans = cur.get("bs_loans")
        ly = c.periods.get(same_period_last_year(key), {}).get("cur", {})
        loans_ly = ly.get("bs_loans")
        v["loan_yoy"] = growth(loans, loans_ly) if loans_ly else growth(loans, pr.get("bs_loans"))
        v["loan_basis"] = "yoy" if loans_ly else "ytd"
        avg_ea = _avg(cur.get("bs_earning_assets"), pr.get("bs_earning_assets"))
        v["nim"] = safe_div((cur.get("nii") or 0) * ann, avg_ea) if cur.get("nii") is not None else None
        v["cir"] = safe_div(cur.get("opex"), toi)
        avg_loans = _avg(loans, pr.get("bs_loans"))
        prov = cur.get("provision") or None          # 0 = pos belum terpetakan, bukan nol sungguhan
        prov_py = pr.get("provision") or None
        v["coc"] = None if prov is None or not avg_loans else abs(prov) * ann / avg_loans
        v["eq_assets"] = safe_div(cur.get("bs_equity"), cur.get("bs_total_assets"))
        v["npm"] = safe_div(np_, toi)
        prov_g = growth(abs(prov) if prov is not None else None, abs(prov_py) if prov_py is not None else None)
        v["prov_yoy"] = prov_g
        v["prov_vs_loan"] = None if prov_g is None or v["loan_yoy"] is None else v["loan_yoy"] - prov_g
    else:
        rev_ok = not c.revenue_unreliable(key)
        rev, rev_py = (cur.get("revenue"), pr.get("revenue")) if rev_ok else (None, None)
        v["rev"], v["rev_py"] = rev, rev_py
        v["rev_yoy"] = growth(rev, rev_py)
        op, op_py = cur.get("operating_profit"), pr.get("operating_profit")
        v["op"], v["op_py"] = op, op_py
        g("operating_profit", name="op_yoy")
        v["opm"] = safe_div(op, rev) if rev and rev > 0 else None
        v["npm"] = safe_div(np_, rev) if rev and rev > 0 else None
        v["opm_py"] = safe_div(op_py, rev_py) if rev_py and rev_py > 0 else None
        debt, cash = cur.get("bs_debt"), cur.get("bs_cash")
        v["net_debt"] = None if debt is None or cash is None else debt - cash
        v["nde"] = None if v["net_debt"] is None or not eq or eq <= 0 else v["net_debt"] / eq
        fc = cur.get("fin_cost")
        if op is None:
            v["icr"] = None
        elif not fc or abs(fc) < 1e-9:
            v["icr"] = icr_cap if (debt or 0) <= 0 or op > 0 else None
        else:
            v["icr"] = max(min(op / abs(fc), icr_cap), -icr_cap)
        cfo = cur.get("cf_cfo")
        v["cfo_np"] = safe_div(cfo, np_) if np_ and np_ > 0 and cfo is not None else None
    return m


# Definisi pilar: (kunci metrik, arah) ; arah +1 = makin besar makin baik
PILLARS = {
    "nonbank": {
        "growth": [("np_yoy", 1), ("op_yoy", 1), ("rev_yoy", 1)],
        "profitability": [("roe", 1), ("opm", 1), ("npm", 1)],
        "resilience": [("nde", -1), ("icr", 1)],
        "quality": [("cfo_np", 1)],
    },
    "bank": {
        "growth": [("np_yoy", 1), ("ppop_yoy", 1), ("nii_yoy", 1), ("loan_yoy", 1)],
        "profitability": [("roe", 1), ("nim", 1), ("cir", -1)],
        "resilience": [("coc", -1), ("eq_assets", 1)],
        "quality": [("prov_vs_loan", 1)],
    },
}
GROWTH_KEYS = {"np_yoy", "op_yoy", "rev_yoy", "ppop_yoy", "nii_yoy"}

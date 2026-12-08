"""Membaca universe emiten dari Drive: Emiten/KODE/KODE - Financial Data.xlsx (sheet Data & Validasi)."""
import csv
import io
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from core import config as cfg
from core.storage import get_storage

log = logging.getLogger(__name__)
S = cfg.SETTINGS
CODES = ["tw1", "tw2", "tw3", "audit"]
CUM = {"tw1": "3M", "tw2": "6M", "tw3": "9M", "audit": "FY"}
QLBL = {"tw1": "1Q", "tw2": "2Q", "tw3": "3Q", "audit": "FY"}


def period_sort(key: str) -> tuple[int, int]:
    y, c = key.split("-")
    return int(y), CODES.index(c)


def cum_label(key: str) -> str:          # 2026-tw3 -> 9M26
    y, c = key.split("-")
    return f"{CUM[c]}{y[-2:]}"


def report_label(key: str) -> str:       # 2026-tw3 -> 3Q26 (label sheet Validasi)
    y, c = key.split("-")
    return f"{QLBL[c]}{y[-2:]}"


def same_period_last_year(key: str) -> str:
    y, c = key.split("-")
    return f"{int(y) - 1}-{c}"


@dataclass
class Company:
    ticker: str
    name: str = ""
    sector: str = ""
    unit: str = "IDR Bn"
    periods: dict = field(default_factory=dict)        # key -> {"cur": {...}, "prior": {...}}
    validation: dict = field(default_factory=dict)     # "3Q26" -> [(status, check, note)]
    fingerprint: str = ""                              # md5 file (deteksi pembaruan)

    @property
    def latest(self) -> str | None:
        return max(self.periods, key=period_sort) if self.periods else None

    @property
    def is_bank(self) -> bool:
        e = self.periods.get(self.latest or "", {}).get("cur", {})
        return "bs_loans" in e and "ppop" in e

    def failed(self, key: str) -> bool:
        return any(s == "FAIL" for s, _, _ in self.validation.get(report_label(key), []))

    def revenue_unreliable(self, key: str) -> bool:
        e = self.periods.get(key, {})
        if "_revenue_proxy" in e.get("cur", {}):
            return True
        return any(s in ("WARN", "FAIL") and "pendapatan" in str(chk).lower()
                   for s, chk, _ in self.validation.get(report_label(key), []))


def parse_workbook(path: Path, ticker: str) -> Company:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    c = Company(ticker=ticker)
    for sn in wb.sheetnames:                     # "Kalbe Farma Tbk - KLBF.IJ" di sel A1 sheet periode
        if sn in ("Data", "Validasi"):
            continue
        m = re.match(r"(.+?) - \w+\.IJ", str(wb[sn].cell(1, 1).value or ""))
        if m:
            c.name = m.group(1).strip()
            break
    for i, r in enumerate(wb["Data"].iter_rows(values_only=True)):
        if i == 0 or not r or not r[0]:
            continue
        period, item, _name, cur, prior, unit = (list(r) + [None] * 6)[:6]
        e = c.periods.setdefault(str(period), {"cur": {}, "prior": {}})
        if cur is not None:
            e["cur"][item] = float(cur)
        if prior is not None:
            e["prior"][item] = float(prior)
        if unit:
            c.unit = unit
    if "Validasi" in wb.sheetnames:
        for i, r in enumerate(wb["Validasi"].iter_rows(values_only=True)):
            if i == 0 or not r or not r[0]:
                continue
            c.validation.setdefault(str(r[0]), []).append((r[1], r[2], r[3] if len(r) > 3 else None))
    return c


def load_sectors() -> dict[str, tuple[str, str]]:
    """ticker -> (nama, sektor IDX-IC). Watchlist di Drive diutamakan, config/sectors.csv melengkapi."""
    alias = S.get("sector_alias", {})
    out: dict[str, tuple[str, str]] = {}

    def ingest(text: str):
        for row in csv.DictReader(io.StringIO(text)):
            t = (row.get("ticker") or "").strip().upper()
            sec = (row.get("sektor") or "").strip()
            if t and sec:
                out[t] = ((row.get("nama") or "").strip(), alias.get(sec, sec))

    local = cfg.CONFIG_DIR / "sectors.csv"
    folder, _, name = S["source"]["watchlist"].rpartition("/")
    try:
        txt = get_storage().read_text(folder, name)
    except Exception as e:  # watchlist tidak terbaca: tetap jalan dengan file lokal
        log.warning("Watchlist Drive tidak terbaca (%s)", e)
        txt = None
    if txt:
        ingest(txt)
    for t, v in _read_local(local).items():
        out.setdefault(t, v)
    return out


def _read_local(path: Path) -> dict:
    alias = S.get("sector_alias", {})
    out = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["ticker"].strip().upper()] = (row["nama"].strip(), alias.get(row["sektor"].strip(), row["sektor"].strip()))
    return out


def load_universe() -> list[Company]:
    st = get_storage()
    root = st.folder(S["source"]["emiten_folder"], create=False)
    if not root:
        raise SystemExit(f"Folder '{S['source']['emiten_folder']}' tidak ditemukan di Drive induk.")
    sectors = load_sectors()
    cache = cfg.WORK_DIR / "excel_cache"
    cache.mkdir(exist_ok=True)
    out = []
    for sub in st.list(root):
        if not sub["is_folder"]:
            continue
        t = sub["name"].strip().upper()
        f = st.find(sub["id"], S["source"]["file_pattern"].format(ticker=t))
        if not f:
            continue
        local = cache / f"{t}_{(f.get('md5') or 'x')[:12].replace(':', '')}.xlsx"
        if not local.exists():
            st.download(f["id"], local)
        try:
            c = parse_workbook(local, t)
        except Exception as e:      # satu file rusak tidak menghentikan ringkasan
            log.error("Gagal membaca %s: %s", t, e)
            continue
        c.fingerprint = f.get("md5") or ""
        nm, sec = sectors.get(t, ("", ""))
        c.name = c.name or nm or t
        c.sector = sec
        if not sec:
            log.warning("Sektor %s belum dipetakan; tambahkan di watchlist atau config/sectors.csv", t)
            continue
        out.append(c)
    log.info("Universe: %d emiten", len(out))
    return out

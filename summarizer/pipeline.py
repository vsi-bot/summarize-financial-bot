"""Alur mingguan: baca universe -> periode acuan -> skor -> tabel + spreadsheet + narasi -> Discord -> arsip."""
import logging
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from core import config as cfg
from core import discord
from core.storage import XLSX_MIME, file_link, get_storage
from summarizer import catalysts, narrative, spreadsheet, tables
from summarizer.loader import cum_label, load_universe, period_sort, same_period_last_year
from summarizer.metrics import compute
from summarizer.scoring import score_sectors, score_universe

log = logging.getLogger(__name__)
TZ = ZoneInfo(cfg.SETTINGS["schedule"]["timezone"])


def reference_period(universe) -> str:
    """Periode terbaru yang sudah dirilis (dan lolos validasi) oleh minimal N emiten."""
    need = cfg.SETTINGS["period"]["min_reporters"]
    cnt = Counter(k for c in universe for k in c.periods if not c.failed(k))
    ok = [k for k, n in cnt.items() if n >= need]
    if not ok:
        raise SystemExit(f"Belum ada periode yang dirilis minimal {need} emiten.")
    return max(ok, key=period_sort)


def latest_valid(c) -> str | None:
    keys = [k for k in c.periods if not c.failed(k)]
    return max(keys, key=period_sort) if keys else None


def load_state(st) -> dict:
    """State terbaru = file _state_YYYYMMDD-HHMM.json dengan nama terbesar (aman untuk jembatan Apps Script
    yang selalu membuat file baru dan tidak menimpa file lama)."""
    files = [f for f in st.list(st.archive_id) if f["name"].startswith("_state") and f["name"].endswith(".json")]
    if not files:
        return {}
    latest = max(files, key=lambda f: f["name"])
    return st.read_json_in(st.archive_id, latest["name"], {}) or {}


def save_state(st, data: dict, now) -> None:
    st.write_json_in(st.archive_id, f"_state_{now:%Y%m%d-%H%M}.json", data)


def wait_until(hhmm: str):
    now = datetime.now(TZ)
    h, m = map(int, hhmm.split(":"))
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if target > now:
        secs = (target - now).total_seconds()
        log.info("Menunggu jam kirim %s WIB (%.0f menit)…", hhmm, secs / 60)
        time.sleep(secs)


def run(force: bool = False, send: bool = True, send_at: str | None = None, out_dir: Path | None = None) -> dict:
    st = get_storage()
    S = cfg.SETTINGS
    universe = load_universe()
    ref = reference_period(universe)
    label, label_py = cum_label(ref), cum_label(same_period_last_year(ref))
    now = datetime.now(TZ)
    date_txt = now.strftime("%A, %d %b %Y")
    stamp = now.strftime("%Y-%m-%d")

    state = load_state(st)
    prev = state.get("periods", {})
    latest = {c.ticker: latest_valid(c) for c in universe}
    changed = sorted(t for t, k in latest.items() if k and prev.get(t) != k)
    first_run = not prev
    if not changed and not force:
        log.info("Tidak ada emiten baru / periode baru sejak kiriman terakhir. Tidak ada yang dikirim.")
        return {"sent": False, "reason": "no_update"}

    included = [c for c in universe if ref in c.periods and not c.failed(ref)]
    metrics = [compute(c, ref, cfg.SCORING.get("icr_cap", 100)) for c in included]
    scored = score_universe(metrics)
    for s in scored:                       # NEW: periode acuan baru tercatat sejak kiriman minggu lalu
        s.is_new = (not first_run) and s.m.ticker in changed and latest[s.m.ticker] == ref
    sectors = score_sectors(scored)
    log.info("Periode acuan %s: %d emiten diranking, %d sektor, %d emiten NEW", label, len(scored), len(sectors),
             sum(s.is_new for s in scored))

    out = Path(out_dir or cfg.WORK_DIR / "out")
    out.mkdir(parents=True, exist_ok=True)
    src = (f"Source: company financial statements (IDX), processed. Growth = {label} vs {label_py} (cumulative). "
           "Negative net debt/equity = net cash.")
    top_n, bottom_n = cfg.OUTPUT["top_n"], cfg.OUTPUT["bottom_n"]

    # --- spreadsheet ranking lengkap (diunggah dulu agar link-nya masuk narasi)
    xlsx = spreadsheet.build(out / f"Ranking Kinerja Keuangan {label} - {stamp}.xlsx", scored, sectors, label, date_txt)
    sheet_link = ""
    try:
        if not send:
            raise RuntimeError("mode preview: spreadsheet tidak diunggah")
        info = st.upload(xlsx, st.archive_id, xlsx.stem if S["archive"]["convert_to_google_sheets"] else xlsx.name,
                         XLSX_MIME, convert=S["archive"]["convert_to_google_sheets"])
        sheet_link = file_link(info)
    except Exception as e:
        log.error("Spreadsheet gagal diunggah: %s", e)

    # --- berita
    top, bottom = scored[:top_n], scored[-bottom_n:]
    pos = [x for s in top for x in catalysts.company_news(s.m.ticker, s.m.name, True)]
    neg = [x for s in bottom for x in catalysts.company_news(s.m.ticker, s.m.name, False)]

    # --- A. IHSG
    reports = []
    img = tables.ihsg_table(out / "A_ranking_ihsg.png", scored, label, date_txt, top_n, bottom_n, src)
    reports.append(("A", narrative.ihsg(scored, label, top_n, bottom_n, sheet_link, pos, neg), img))
    # --- B. per sektor (urut peringkat sektor)
    for r in sectors:
        news = catalysts.sector_news(r.sector)
        safe = r.sector.replace("&", "and").replace(" ", "_")
        img = tables.sector_table(out / f"B_{r.rank:02d}_{safe}.png", r.sector, r.members, label, date_txt, src)
        reports.append((f"B-{r.sector}", narrative.sector(r.sector, r.members, label, news), img))
    # --- C. antarsektor
    img = tables.sector_map_table(out / "C_peta_sektor.png", sectors, label, date_txt, src)
    reports.append(("C", narrative.sector_map(sectors, scored, label, sheet_link), img))

    md = out / f"Narasi {label} - {stamp}.md"
    md.write_text("\n\n---\n\n".join(n.markdown() for _, n, _ in reports), encoding="utf-8")

    sent = False
    if send:
        if send_at:
            wait_until(send_at)
        ok = all(discord.report(n.title, n.text(), img) for _, n, img in reports)
        if not ok:
            raise SystemExit(f"Pengiriman Discord gagal: {discord.LAST_ERROR}")
        sent = True

    # --- arsip + state (hanya setelah terkirim; mode preview tidak menulis ke Drive)
    for f in ([md] + [img for _, _, img in reports]) if sent else []:
        try:
            st.upload(f, st.archive_id, f"{stamp} {label} - {f.name}")
        except Exception as e:
            log.error("Arsip %s gagal: %s", f.name, e)
    if sent:
        save_state(st, {"periods": latest, "reference": ref, "last_sent": now.isoformat(),
                        "new": [s.m.ticker for s in scored if s.is_new]}, now)
    return {"sent": sent, "reference": label, "ranked": len(scored), "sectors": len(sectors),
            "new": [s.m.ticker for s in scored if s.is_new], "out": str(out), "sheet": sheet_link,
            "reports": [(k, n.title) for k, n, _ in reports]}

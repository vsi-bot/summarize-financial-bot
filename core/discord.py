"""Pengiriman ke Discord lewat webhook (diadaptasi dari idx-financial-bot)."""
import json
import logging
import shutil
import time
from pathlib import Path

import requests

from core import config as cfg

log = logging.getLogger(__name__)
COLOR = 0xC00000
OUTBOX = cfg.WORK_DIR / "discord_outbox"
LAST_ERROR = ""


def _post(payload: dict, files: list[Path] | None = None) -> bool:
    global LAST_ERROR
    files = files or []
    if cfg.DISCORD_DRY_RUN or not cfg.DISCORD_WEBHOOK_URL:
        OUTBOX.mkdir(parents=True, exist_ok=True)
        n = len(list(OUTBOX.glob("*.json"))) + 1
        (OUTBOX / f"{n:03d}.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        for f in files:
            shutil.copyfile(f, OUTBOX / f"{n:03d}_{f.name}")
        if not cfg.DISCORD_DRY_RUN:
            LAST_ERROR = "DISCORD_WEBHOOK_URL kosong / tidak terbaca dari GitHub Secrets"
            log.error(LAST_ERROR)
            return False
        return True

    for attempt in range(6):
        handles = [open(f, "rb") for f in files]
        try:
            if files:
                multipart = {f"files[{i}]": (f.name, h) for i, (f, h) in enumerate(zip(files, handles))}
                r = requests.post(cfg.DISCORD_WEBHOOK_URL, data={"payload_json": json.dumps(payload)},
                                  files=multipart, timeout=60)
            else:
                r = requests.post(cfg.DISCORD_WEBHOOK_URL, json=payload, timeout=30)
        except requests.RequestException as e:
            LAST_ERROR = f"tidak bisa terhubung ke Discord ({type(e).__name__})"
            log.warning(LAST_ERROR)
            time.sleep(5 * (attempt + 1))
            continue
        finally:
            for h in handles:
                h.close()
        if r.status_code == 429:                 # batas kecepatan Discord
            time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
            continue
        if r.status_code >= 400:
            LAST_ERROR = f"Discord menolak pesan (HTTP {r.status_code}): {r.text[:200]}"
            log.error(LAST_ERROR)
            return False
        time.sleep(1.2)
        return True
    LAST_ERROR = LAST_ERROR or "Discord terus membatasi kecepatan (HTTP 429)"
    log.error(LAST_ERROR)
    return False


def report(title: str, body: str, image: Path) -> bool:
    """Satu laporan: gambar tabel + narasi (dipecah bila melebihi batas embed Discord)."""
    chunks, cur = [], ""
    for para in body.split("\n\n"):
        if len(cur) + len(para) + 2 > 3800:
            chunks.append(cur)
            cur = ""
        cur += ("\n\n" if cur else "") + para
    if cur:
        chunks.append(cur)
    first = {"title": title[:250], "description": chunks[0] if chunks else "", "color": COLOR,
             "image": {"url": f"attachment://{image.name}"}}
    if not _post({"embeds": [first]}, [image]):
        return False
    for ch in chunks[1:]:
        if not _post({"embeds": [{"description": ch, "color": COLOR}]}):
            return False
    return True

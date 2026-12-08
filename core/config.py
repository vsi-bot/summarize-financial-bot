"""Membaca pengaturan dari config/settings.yaml dan variabel lingkungan (GitHub Secrets)."""
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
WORK_DIR = Path(os.getenv("WORK_DIR", ROOT / ".work"))
WORK_DIR.mkdir(parents=True, exist_ok=True)

with open(CONFIG_DIR / "settings.yaml", encoding="utf-8") as f:
    SETTINGS = yaml.safe_load(f)

# --- Rahasia & lingkungan (sama dengan idx-financial-bot) -----------------
BRIDGE_URL = os.getenv("BRIDGE_URL", "").strip()          # Web App Apps Script (opsi tanpa Cloud Console)
BRIDGE_KEY = os.getenv("BRIDGE_KEY", "").strip()
STORAGE = os.getenv("STORAGE", "").strip() or ("bridge" if BRIDGE_URL else "drive")   # drive | bridge | local
LOCAL_ROOT = Path(os.getenv("LOCAL_ROOT", ROOT / "local_drive"))
LOCAL_ARCHIVE = Path(os.getenv("LOCAL_ARCHIVE", ROOT / "local_archive"))
DRIVE_ROOT_FOLDER_ID = os.getenv("DRIVE_ROOT_FOLDER_ID", "").strip()
GOOGLE_TOKEN = os.getenv("GOOGLE_TOKEN", "").strip()
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
DISCORD_DRY_RUN = os.getenv("DISCORD_DRY_RUN", "false").lower() == "true"
ARCHIVE_FOLDER_ID = os.getenv("ARCHIVE_FOLDER_ID", "").strip() or SETTINGS["archive"]["folder_id"]
NO_NETWORK = os.getenv("NO_NETWORK", "false").lower() == "true"     # uji lokal: lewati pencarian berita

SCORING = SETTINGS["scoring"]
OUTPUT = SETTINGS["output"]

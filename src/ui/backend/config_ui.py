"""Costanti, percorsi e variabili globali dell'interfaccia UI."""
from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.resolve()
BASE = BACKEND_DIR.parent                      # src/ui
FRONTEND_DIR = BASE / "frontend"
PROJECT_ROOT = BASE.parents[1]

PDF_DIR = BASE / "pdf"
LESSONS_DIR = PROJECT_ROOT / "data" / "lezioni"
CONFIG_FILE = PROJECT_ROOT / "config" / "default.toml"
HOST = "127.0.0.1"
PORT = 8000

INDEX_FILE = FRONTEND_DIR / "index.html"

# File statici serviti in automatico: basta mettere un file con una di queste estensioni
# nella cartella frontend/ e il browser lo trova.
TIPI_STATICI = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",  # i caratteri in fonts/, caricati da style.css senza passare da internet
}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
NOTE_EXT = {".md", ".txt"}
GENERATION_ID = re.compile(r"^[0-9a-f]{16}$")
MODULE_PATH = re.compile(r"""(['"])(\.\.?/[^'"]+\.(?:js|mjs))\1""")
ASSET_VERSION = secrets.token_hex(8)

JOBS: dict[str, dict] = {}
ACTIVE_JOBS: dict[tuple[str, str], str] = {}
JOBS_LOCK = threading.Lock()

ORDINE_FILE = PDF_DIR / ".ordine.json"  # ordine scelto con il trascinamento

CARATTERI_NON_VALIDI = set('<>:"/\\|?*') | {chr(i) for i in range(32)}

"""Schickt eine oder mehrere Dateien per Telegram an CHAT_ID.

    python3 scripts/send_file.py datei.pdf [datei2.pdf ...] [--caption "Text"] [--bot notifications]

Nutzt den notifications-Bot, sofern kein anderer angegeben ist.
"""
import argparse, os, sys
from pathlib import Path

PROJECT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_DIR))

env_file = PROJECT_DIR / ".env"
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

from core.telegram import send_document

ap = argparse.ArgumentParser()
ap.add_argument("files", nargs="+")
ap.add_argument("--caption")
ap.add_argument("--bot", default="notifications")
args = ap.parse_args()

token = os.environ.get(f"TOKEN_{args.bot.upper()}")
if not token:
    sys.exit(f"TOKEN_{args.bot.upper()} fehlt in .env")
chat_id = os.environ.get("CHAT_ID")
if not chat_id:
    sys.exit("CHAT_ID fehlt in .env")

for i, f in enumerate(args.files):
    p = Path(f).expanduser().resolve()
    if not p.is_file():
        sys.exit(f"Datei nicht gefunden: {p}")
    send_document(token, int(chat_id), str(p), caption=args.caption if i == 0 else None)
    print(f"gesendet: {p.name}")

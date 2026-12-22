#!/usr/bin/env python3
"""Autopilot auto-advance: tippt `/clear` und `k` in ein tmux-Pane mit Claude Code.

  auto_advance.py <pane> <session_id>

Tippt nie blind: wartet auf ein leeres, stabiles Eingabefeld, bricht ab wenn der
User selbst tippt, und meldet per Telegram, wenn es haengt.
"""
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
WORK_DIR = Path(os.environ.get("WORK_DIR") or PROJECT_DIR)
POLL = 0.5
LOCK_MAX_AGE = 120


DIM_RE = re.compile(r"\x1b\[2m.*?(?=\x1b\[(?:0|22)?m|$)")
ANSI_RE = re.compile(r"\x1b\[[0-9;:]*[A-Za-z]")


def classify(pane_text: str) -> str:
    """Pane (mit -e: ANSI) -> busy | empty | typed | unknown.

    Dim-Text (SGR 2) ist Placeholder und zaehlt als leer."""
    lines = pane_text.splitlines()
    seps = [i for i, l in enumerate(lines)
            if (c := ANSI_RE.sub("", l).strip()) and set(c) == {"─"}]
    if len(seps) < 2:
        return "unknown"
    footer = "\n".join(ANSI_RE.sub("", l) for l in lines[seps[-1] + 1:])
    if "esc to interrupt" in footer:
        return "busy"
    prompt = lines[seps[-2] + 1:seps[-1]]
    if len(prompt) != 1:
        return "unknown"
    line = ANSI_RE.sub("", DIM_RE.sub("", prompt[0]))
    if not line.startswith("❯"):
        return "unknown"
    return "empty" if not line[1:].strip() else "typed"


def wait_for(pane, want, timeout, settle, capture, sleep, clock):
    start = clock()
    last, last_change = None, start
    while True:
        text = capture(pane)
        kind = classify(text)
        if kind == "typed":
            return "typed"
        now = clock()
        if text != last:
            last, last_change = text, now
        if kind == want and now - last_change >= settle:
            return "ok"
        if now - start >= timeout:
            return "timeout"
        sleep(POLL)


def _capture(pane):
    return subprocess.run(["tmux", "capture-pane", "-p", "-e", "-t", pane],
                          capture_output=True, text=True, timeout=10).stdout


def _send(pane, text):
    subprocess.run(["tmux", "send-keys", "-t", pane, "-l", text], timeout=10, check=True)
    subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"], timeout=10, check=True)


def _notify(msg):
    subprocess.run([sys.executable, str(PROJECT_DIR / "scripts" / "dev_notify.py"),
                    "--bot", "brain", msg], timeout=15)


def _acquire(lock: Path) -> bool:
    for _ in range(2):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime < LOCK_MAX_AGE:
                    return False
                lock.unlink()
            except FileNotFoundError:
                pass
    return False


def _demote(sid):
    sys.path.insert(0, str(PROJECT_DIR / "scripts"))
    import pending_dev
    return pending_dev.demote_auto(sid)


def run(pane, sid, *, capture=_capture, send=_send, notify=_notify,
        sleep=time.sleep, clock=time.monotonic, lock_dir: Path = WORK_DIR,
        demote=_demote):
    lock = Path(lock_dir) / f"auto_advance_{pane.lstrip('%')}.lock"
    if not _acquire(lock):
        return "locked"
    try:
        hang = f"⚠️ Auto-Weiter hängt (Pane {pane}) — bitte /clear + k manuell"
        r = wait_for(pane, "empty", 30, 2, capture, sleep, clock)
        # Abbruch/Timeout: Auto-Eintrag entschaerfen, sonst feuert jeder spaetere
        # Stop in der vom User uebernommenen Session erneut.
        if r == "typed":
            demote(sid)
            return "aborted"
        if r == "timeout":
            notify(hang)
            demote(sid)
            return "timeout"
        send(pane, "/clear")
        sleep(1)
        r = wait_for(pane, "empty", 60, 2, capture, sleep, clock)
        if r == "typed":
            notify(f"⚠️ Auto-Weiter abgebrochen nach /clear (Pane {pane}) — Eingabe erkannt, bitte k manuell")
            demote(sid)
            return "aborted"
        if r == "timeout":
            notify(hang)
            demote(sid)
            return "timeout"
        send(pane, "k")
        return "done"
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def main(argv):
    if len(argv) != 3:
        print("usage: auto_advance.py <pane> <session_id>", file=sys.stderr)
        return 2
    pane, sid = argv[1], argv[2]
    try:
        result = run(pane, sid)
    except Exception as e:  # nie den Hook crashen
        result = f"error:{type(e).__name__}"
    with open(WORK_DIR / "auto-advance.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {pane} {sid} {result}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

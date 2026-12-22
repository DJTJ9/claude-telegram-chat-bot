#!/usr/bin/env python3
"""Autopilot auto-advance: tippt `/clear` und `k` in ein tmux-Pane mit Claude Code.

  auto_advance.py <pane> <session_id>

Tippt nie blind: wartet auf ein leeres, stabiles Eingabefeld, bricht ab wenn der
User selbst tippt, und meldet per Telegram, wenn es haengt.
"""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
WORK_DIR = Path(os.environ.get("WORK_DIR") or PROJECT_DIR)
POLL = 0.5
LOCK_MAX_AGE = 120


def classify(pane_text: str) -> str:
    if "esc to interrupt" in pane_text:
        return "busy"
    lines = pane_text.splitlines()
    seps = [i for i, l in enumerate(lines)
            if l.strip() and set(l.strip()) == {"─"}]
    if len(seps) < 2:
        return "unknown"
    prompt = lines[seps[-2] + 1:seps[-1]]
    if len(prompt) != 1 or not prompt[0].startswith("❯"):
        return "unknown"
    return "empty" if not prompt[0][1:].strip() else "typed"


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
    return subprocess.run(["tmux", "capture-pane", "-p", "-t", pane],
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


def run(pane, sid, *, capture=_capture, send=_send, notify=_notify,
        sleep=time.sleep, clock=time.monotonic, lock_dir: Path = WORK_DIR):
    lock = Path(lock_dir) / f"auto_advance_{pane.lstrip('%')}.lock"
    if not _acquire(lock):
        return "locked"
    try:
        hang = f"⚠️ Auto-Weiter hängt (Pane {pane}) — bitte /clear + k manuell"
        r = wait_for(pane, "empty", 30, 2, capture, sleep, clock)
        if r == "typed":
            return "aborted"
        if r == "timeout":
            notify(hang)
            return "timeout"
        send(pane, "/clear")
        sleep(1)
        r = wait_for(pane, "empty", 60, 2, capture, sleep, clock)
        if r == "typed":
            return "aborted"
        if r == "timeout":
            notify(hang)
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

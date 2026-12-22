import json, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import wait_state

AUTO_ADVANCE = Path(__file__).parent / "auto_advance.py"


def _spawn(pane, sid):
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, str(AUTO_ADVANCE), pane, sid], **kw)


def maybe_auto_advance(sid, env, spawn=_spawn):
    """Startet den Typer, wenn fuer diese Session ein Autopilot-Handoff ansteht."""
    try:
        pane = env.get("TMUX_PANE")
        if not sid or not pane:
            return False
        import pending_dev
        try:
            enabled = json.loads(pending_dev.SETTINGS.read_text(encoding="utf-8")).get("auto_advance_enabled") is not False
        except Exception:
            enabled = True
        if not enabled or pending_dev.find_auto(sid) is None:
            return False
        spawn(pane, sid)
        return True
    except Exception:
        return False


def main():
    try:
        sid = json.loads(sys.stdin.read()).get("session_id", "")
    except Exception:
        sid = ""
    if sid:
        wait_state.delete(f"pending_wait_{sid}.json")
        wait_state.delete(f"pending_wait_{sid}.notified")
        # Turn beendet: markiert, dass ein danach feuerndes Idle-Notification kein
        # echtes Warten auf eine Antwort ist (on_notification.py skippt dann).
        wait_state.write(f"turn_ended_{sid}.flag", "")
    maybe_auto_advance(sid, os.environ)


if __name__ == "__main__":
    main()

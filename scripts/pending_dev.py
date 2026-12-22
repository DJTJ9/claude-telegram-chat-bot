#!/usr/bin/env python3
"""pending_dev-Handoffs: einzige Lese-/Schreibstelle fuer $WORK_DIR/pending_dev.json.

Format: {<slug>: {<feature-kebab>: {command, feature, phase, spec, plan, teach_decision}}}

Eigene Datei statt Key in settings.json: dort schreiben Bots den ganzen Stand
ohne Read-Merge zurueck (core/settings.py save_settings) und loeschen damit
frisch gequeuete Handoffs.

  pending_dev.py set --slug S --key K --command "/dev implement" [--feature ..]
                     [--phase ..] [--spec ..] [--plan ..] [--teach-decision ..] [--auto]
  pending_dev.py get --slug S --key K        -> Eintrag als JSON oder null
  pending_dev.py find-auto --session SID     -> {slug,key,entry} des Auto-Eintrags
                                                dieser Session oder null
  pending_dev.py remove --slug S --key K     -> entfernter Eintrag oder null
  pending_dev.py list                        -> ganze Map
  pending_dev.py migrate                     -> Alt-Eintraege aus settings.json holen
  pending_dev.py hook                        -> SessionStart (stdin = Hook-JSON)
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
WORK_DIR = Path(os.environ.get("WORK_DIR") or PROJECT_DIR)
STORE = WORK_DIR / "pending_dev.json"
SETTINGS = WORK_DIR / "settings.json"
FIELDS = ("feature", "phase", "spec", "plan", "teach_decision")

sys.path.insert(0, str(PROJECT_DIR))
from core.atomic_json import atomic_update  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def _entries(data):
    """[(slug, key, entry)] aller gueltigen Eintraege einer Map."""
    if not isinstance(data, dict):
        return []
    return [(s, k, e) for s, m in data.items() if isinstance(m, dict)
            for k, e in m.items() if isinstance(e, dict) and e.get("command")]


def load():
    if not STORE.exists():
        return {}
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except ValueError:
        print(f"pending_dev: {STORE} ist kein gueltiges JSON", file=sys.stderr)
        return {}


def set_entry(slug, key, entry):
    def _mut(data):
        data.setdefault(slug, {})[key] = entry
    atomic_update(STORE, _mut)


def find_auto(sid):
    """(slug, key, entry) des ersten Auto-Eintrags dieser Session, sonst None."""
    for s, k, e in _entries(load()):
        if e.get("auto") is True and e.get("auto_session") == sid:
            return s, k, e
    return None


def demote_auto(sid):
    """Macht Auto-Eintraege dieser Session zu normalen Handoffs; liefert die Anzahl.

    Nach Abbruch/Timeout des Typers darf die naechste Stop-Runde nicht erneut
    feuern — ein manuelles /clear soll den Eintrag aber weiter aufnehmen."""
    box = {"n": 0}

    def _mut(data):
        for _, _, e in _entries(data):
            if e.get("auto") is True and e.get("auto_session") == sid:
                for f in ("auto", "auto_session", "auto_pane"):
                    e.pop(f, None)
                box["n"] += 1
    atomic_update(STORE, _mut)
    return box["n"]


def remove_entry(slug, key):
    """Entfernt genau (slug, key) unter Lock; liefert den Eintrag oder None."""
    box = {}

    def _mut(data):
        m = data.get(slug)
        if isinstance(m, dict) and key in m:
            box["entry"] = m.pop(key)
            if not m:
                data.pop(slug)
    atomic_update(STORE, _mut)
    return box.get("entry")


def migrate_settings():
    """Nested pending_dev aus settings.json uebernehmen; Anzahl uebernommener Eintraege.

    Vorhandene Eintraege in pending_dev.json gewinnen. Die frueheren Alt-Formate
    (Objekt mit top-level `command`, String `pending_dev_command`, flacher
    Slug-Payload) werden nicht mehr gelesen — ein solcher Rest wird gemeldet.
    """
    if not SETTINGS.exists():
        return 0
    try:
        if "pending_dev" not in json.loads(SETTINGS.read_text(encoding="utf-8")):
            return 0
    except ValueError:
        return 0
    box = {}

    def _take(data):
        box["old"] = data.pop("pending_dev", None)
    atomic_update(SETTINGS, _take)
    found = _entries(box.get("old"))
    if box.get("old") and not found:
        print(f"pending_dev: Alt-Format in settings.json verworfen: "
              f"{json.dumps(box['old'], ensure_ascii=False)}", file=sys.stderr)

    def _merge(data):
        for s, k, e in found:
            data.setdefault(s, {}).setdefault(k, e)
    if found:
        atomic_update(STORE, _merge)
    return len(found)


def _norm(path):
    # cwd kommt mit den Trennern des Hosts, die Registry hat POSIX in "path"
    # und Backslashes in "path_windows".
    return (path or "").replace("\\", "/").rstrip("/").lower()


def match_slug(cwd, slugs):
    """Slug, dessen Registry-Pfad das laengste Praefix von cwd ist; sonst None."""
    hub = os.environ.get("HUB_DIR")
    if not hub:
        return None
    try:
        reg = json.loads((Path(hub) / "projects-registry.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"pending_dev: Registry nicht lesbar: {exc}", file=sys.stderr)
        return None
    ncwd, best, matched = _norm(cwd), "", None
    for e in reg:
        if e.get("slug") not in slugs:
            continue
        for raw in (e.get("path"), e.get("path_windows")):
            p = _norm(raw)
            if not p or len(p) <= len(best):
                continue
            # Pfadgrenze verlangen: "/root/proj" matcht nicht "/root/projects-hub".
            if ncwd == p or ncwd.startswith(p + "/"):
                best, matched = p, e["slug"]
    return matched


def _bind_session(slug, sid):
    script = PROJECT_DIR / "scripts" / "set_session.py"
    if not (slug and sid and script.exists()):
        return
    r = subprocess.run([sys.executable, str(script), "dev", slug],
                       env={**os.environ, "CLAUDE_CODE_SESSION_ID": sid},
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"pending_dev: Session-Bindung fehlgeschlagen: {r.stderr.strip()}",
              file=sys.stderr)


def hook():
    try:
        stdin = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        stdin = {}
    # Finish-Garantie (DECISIONS 2026-12-10): compact/resume sind keine frische
    # Session — hier zu konsumieren fraesse den Eintrag der laufenden Session.
    if stdin.get("source") in ("compact", "resume"):
        return
    migrate_settings()
    found = _entries(load())
    if not found:
        return
    sid = stdin.get("session_id") or ""
    pane = os.environ.get("TMUX_PANE", "")
    # Auto-Eintraege gehoeren ihrem Pane: fremde bleiben unangetastet, der eigene
    # gewinnt vor jedem cwd-Match.
    found = [x for x in found if not (x[2].get("auto") is True and x[2].get("auto_pane")
                                      and x[2].get("auto_pane") != pane)]
    own = [x for x in found if pane and x[2].get("auto") is True
           and x[2].get("auto_pane") == pane]
    if not found:
        return
    matched = match_slug(stdin.get("cwd") or os.getcwd(), {s for s, _, _ in found})
    pool = [x for x in found if x[0] == matched] if matched else found
    autos = [x for x in pool if x[2].get("auto") is True]
    if len(pool) > 1 and len(autos) == 1:
        pool = autos
    if own:
        pool = own[:1]
    if len(pool) != 1:
        print("DEV_PENDING_COMMAND ACTIVE")
        print()
        print("Multiple dev handoffs are queued:")
        for s, k, e in pool:
            print(f"  {s} → {k} → {e['command']} ({e.get('feature') or ''})")
        print()
        print("INSTRUCTION: Ask the user (AskUserQuestion) which slug→feature to continue. Then run")
        print("that entry's command as your FIRST action (Handoff-Fast-Path, skip pickers) and remove")
        print("ONLY the chosen entry:")
        print('  python3 "$WORK_DIR/scripts/pending_dev.py" remove --slug <slug> --key <feature-kebab>')
        return
    slug, key, _ = pool[0]
    # Unter Lock entfernen: startet parallel eine zweite Session, findet sie den
    # Key nicht mehr und emittiert nichts — der Handoff laeuft genau einmal.
    entry = remove_entry(slug, key)
    if entry is None:
        return
    _bind_session(slug, sid)
    print("DEV_PENDING_COMMAND ACTIVE")
    print()
    parts = [f"slug={slug}", f"feature_key={key}"]
    parts += [f"{f}={entry[f]}" for f in FIELDS if entry.get(f)]
    print(f"Command: {entry['command']}")
    print("Handoff: " + " ".join(parts))
    print()
    print("INSTRUCTION: Invoke this command immediately as your FIRST action. Pass the")
    print("Handoff params into the phase (Handoff-Fast-Path): skip ALL project/feature")
    print("pickers, read spec/plan paths directly. The dev session is already bound.")
    print("The hook already consumed this entry — do NOT edit or remove anything.")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("set", "get", "remove"):
        sp = sub.add_parser(name)
        sp.add_argument("--slug", required=True)
        sp.add_argument("--key", required=True)
        if name == "set":
            sp.add_argument("--command", required=True)
            for f in FIELDS:
                sp.add_argument("--" + f.replace("_", "-"), default=None)
            sp.add_argument("--auto", action="store_true")
    fa = sub.add_parser("find-auto")
    fa.add_argument("--session", required=True)
    for name in ("list", "migrate", "hook"):
        sub.add_parser(name)
    a = p.parse_args()
    if a.cmd == "set":
        entry = {"command": a.command, **{f: getattr(a, f) or None for f in FIELDS}}
        if a.auto:
            entry["auto"] = True
            entry["auto_session"] = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
            entry["auto_pane"] = os.environ.get("TMUX_PANE", "")
        set_entry(a.slug, a.key, entry)
        print(json.dumps(entry, ensure_ascii=False))
    elif a.cmd == "get":
        print(json.dumps((load().get(a.slug) or {}).get(a.key), ensure_ascii=False))
    elif a.cmd == "find-auto":
        hit = find_auto(a.session)
        print(json.dumps({"slug": hit[0], "key": hit[1], "entry": hit[2]}
                         if hit else None, ensure_ascii=False))
    elif a.cmd == "remove":
        print(json.dumps(remove_entry(a.slug, a.key), ensure_ascii=False))
    elif a.cmd == "list":
        print(json.dumps(load(), ensure_ascii=False, indent=2))
    elif a.cmd == "migrate":
        print(json.dumps({"migrated": migrate_settings()}))
    else:
        hook()


if __name__ == "__main__":
    main()

"""Recap-Aufräumen: dev_context roadmap-remove / roadmap-merge."""
import json
import os
import subprocess
import sys

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/dev_context.py"

STATUS_MD = """# Project Status — testproj
Updated: 2026-01-01

## Roadmap
- [idea]      Neuer /dev-sync Befehl (bzw. dev-sync <slug>)
- [planned]   Welle 1
- [planned]   Welle 1: Preflight, Baseline  #key:welle-1
- [idea]      Loop  #key:loop  # nach Welle 1, Priorität: Hoch
- [done]      Neuer /dev-sync Befehl (bzw. `dev-sync <slug>`)
- [done]      Bug: Refine legt Eintrag an
- [done]      Bug: Refine legt Eintrag an (nicht erst am Flow-Ende)

## Notizen
- [idea]      Welle 1
"""

VISION_MD = """# Vision

## Roadmap
- [vision]    Welle 1: Preflight, Baseline  #key:welle-1
- ✅ Neuer /dev-sync Befehl (bzw. `dev-sync <slug>`)   ← implementiert 2026-07-22
- ✅ Bug: Refine legt Eintrag an  #key:refine   ← implementiert 2026-07-01
- [idea]      Neuer /dev-sync Befehl (bzw. dev-sync <slug>)

## Ziele
Text
"""


def _make_hub(tmp_path):
    hub = tmp_path / "hub"
    topic = hub / "topics" / "testproj"
    topic.mkdir(parents=True)
    (topic / "STATUS.md").write_text(STATUS_MD, encoding="utf-8")
    (topic / "VISION.md").write_text(VISION_MD, encoding="utf-8")
    (hub / "projects-registry.json").write_text("[]", encoding="utf-8")
    return hub


def _run(hub, *args):
    env = {**os.environ, "HUB_DIR": str(hub)}
    return subprocess.run([sys.executable, SCRIPT, *args],
                          capture_output=True, text=True, env=env, timeout=5)


def _read(hub, name):
    return (hub / "topics" / "testproj" / name).read_text(encoding="utf-8")


def test_remove_drops_exact_name_in_status_and_vision(tmp_path):
    hub = _make_hub(tmp_path)
    name = "Neuer /dev-sync Befehl (bzw. dev-sync <slug>)"
    r = _run(hub, "--command", "roadmap-remove", "--slug", "testproj", "--feature", name)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"feature": name, "status_removed": 1,
                                    "vision_removed": 1}
    status, vision = _read(hub, "STATUS.md"), _read(hub, "VISION.md")
    assert "- [idea]      Neuer /dev-sync" not in status
    assert "- [done]      Neuer /dev-sync Befehl (bzw. `dev-sync <slug>`)" in status
    assert "- [idea]      Neuer /dev-sync" not in vision
    assert "- ✅ Neuer /dev-sync Befehl (bzw. `dev-sync <slug>`)   ← implementiert" in vision


def test_remove_keeps_longer_name_and_lines_outside_roadmap(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-remove", "--slug", "testproj", "--feature", "Welle 1")
    assert r.returncode == 0, r.stderr
    status = _read(hub, "STATUS.md")
    assert "- [planned]   Welle 1\n" not in status
    assert "- [planned]   Welle 1: Preflight, Baseline  #key:welle-1" in status
    assert "## Notizen\n- [idea]      Welle 1\n" in status
    assert json.loads(r.stdout)["vision_removed"] == 0


def test_remove_matches_done_vision_line_with_key_and_stamp(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-remove", "--slug", "testproj",
             "--feature", "Bug: Refine legt Eintrag an")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["vision_removed"] == 1
    assert "Bug: Refine legt Eintrag an  #key:refine" not in _read(hub, "VISION.md")
    assert "- [done]      Bug: Refine legt Eintrag an (nicht erst am Flow-Ende)" in _read(hub, "STATUS.md")


def test_remove_vision_only_leaves_status(tmp_path):
    hub = _make_hub(tmp_path)
    name = "Welle 1: Preflight, Baseline"
    r = _run(hub, "--command", "roadmap-remove", "--slug", "testproj",
             "--feature", name, "--vision-only")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["status_removed"] == 0
    assert name in _read(hub, "STATUS.md")
    assert name not in _read(hub, "VISION.md")


def test_remove_unknown_name_fails(tmp_path):
    hub = _make_hub(tmp_path)
    before = _read(hub, "STATUS.md")
    r = _run(hub, "--command", "roadmap-remove", "--slug", "testproj", "--feature", "Welle")
    assert r.returncode == 1
    assert "not found in roadmap" in r.stderr
    assert _read(hub, "STATUS.md") == before


def test_merge_renames_first_keeps_comment_and_removes_rest(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-merge", "--slug", "testproj",
             "--item", "Welle 1: Preflight, Baseline", "--item", "Welle 1",
             "--to", "Welle 1 komplett")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"to": "Welle 1 komplett", "status_changed": 2,
                                    "vision_changed": 1}
    status, vision = _read(hub, "STATUS.md"), _read(hub, "VISION.md")
    assert "- [planned]   Welle 1 komplett  #key:welle-1\n" in status
    assert "- [planned]   Welle 1\n" not in status
    assert status.index("Welle 1 komplett") < status.index("- [idea]      Loop")
    assert "- [vision]    Welle 1 komplett  #key:welle-1\n" in vision


def test_merge_renames_done_vision_line_keeps_stamp(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-merge", "--slug", "testproj",
             "--item", "Bug: Refine legt Eintrag an",
             "--item", "Bug: Refine legt Eintrag an (nicht erst am Flow-Ende)",
             "--to", "Bug: Refine legt NocoDB-Eintrag zu früh an")
    assert r.returncode == 0, r.stderr
    vision = _read(hub, "VISION.md")
    assert ("- ✅ Bug: Refine legt NocoDB-Eintrag zu früh an  #key:refine"
            "   ← implementiert 2026-07-01") in vision
    status = _read(hub, "STATUS.md")
    assert "- [done]      Bug: Refine legt NocoDB-Eintrag zu früh an\n" in status
    assert "(nicht erst am Flow-Ende)" not in status


def test_merge_requires_two_items_and_to(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-merge", "--slug", "testproj",
             "--item", "Welle 1", "--to", "X")
    assert r.returncode == 1
    assert "requires --slug, >=2 --item and --to" in r.stderr


def test_merge_to_equal_later_item_fails(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-merge", "--slug", "testproj",
             "--item", "Welle 1", "--item", "Welle 1: Preflight, Baseline",
             "--to", "Welle 1: Preflight, Baseline")
    assert r.returncode == 1
    assert "must not name a later --item" in r.stderr


def test_merge_unknown_first_item_fails_without_writing(tmp_path):
    hub = _make_hub(tmp_path)
    before = _read(hub, "STATUS.md")
    r = _run(hub, "--command", "roadmap-merge", "--slug", "testproj",
             "--item", "Gibt es nicht", "--item", "Welle 1", "--to", "X")
    assert r.returncode == 1
    assert "not found in STATUS.md" in r.stderr
    assert _read(hub, "STATUS.md") == before

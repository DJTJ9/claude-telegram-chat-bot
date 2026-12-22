import sys
import importlib.util
import json
import os
import subprocess

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/dev_context.py"

STATUS_MD = """# Project Status — testproj
Active: Feature X
Phase: plan
Spec: topics/testproj/specs/x-design.md
Plan:
Mode: subagent
Schedule: jetzt
Teach: no
Updated: 2026-01-01

## Roadmap
- [idea]      Feature Y
- [discussed] Feature X
- [done]      Feature Z
"""


def _make_hub(tmp_path, status=STATUS_MD):
    hub = tmp_path / "hub"
    (hub / "topics" / "testproj").mkdir(parents=True)
    (hub / "topics" / "testproj" / "STATUS.md").write_text(status, encoding="utf-8")
    (hub / "projects-registry.json").write_text("[]", encoding="utf-8")
    return hub


def _run(hub, *args):
    env = {**os.environ, "HUB_DIR": str(hub)}
    return subprocess.run([sys.executable, SCRIPT, *args],
                          capture_output=True, text=True, env=env, timeout=5)


def _status(hub):
    return (hub / "topics" / "testproj" / "STATUS.md").read_text(encoding="utf-8")


def test_status_set_sets_field_and_stamps_updated(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "status-set", "--slug", "testproj",
             "--set", "Phase=implement")
    assert r.returncode == 0
    text = _status(hub)
    assert "Phase: implement" in text
    assert "Updated: 2026-01-01" not in text
    assert "Active: Feature X" in text


def test_status_set_clears_field(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "status-set", "--slug", "testproj",
             "--set", "Mode=", "--set", "Schedule=", "--set", "Teach=")
    assert r.returncode == 0
    text = _status(hub)
    assert "Mode:\n" in text
    assert "Schedule:\n" in text
    assert "Teach:\n" in text
    assert "subagent" not in text


def test_status_set_inserts_missing_field_before_updated(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "status-set", "--slug", "testproj",
             "--set", "Type=bug")
    assert r.returncode == 0
    lines = _status(hub).splitlines()
    assert "Type: bug" in lines
    assert lines.index("Type: bug") < next(
        i for i, line in enumerate(lines) if line.startswith("Updated:"))


def test_status_set_explicit_updated_wins(tmp_path):
    hub = _make_hub(tmp_path)
    _run(hub, "--command", "status-set", "--slug", "testproj",
         "--set", "Phase=finish", "--set", "Updated=2026-02-02")
    assert "Updated: 2026-02-02" in _status(hub)


def test_status_set_unknown_field_exits_1(tmp_path):
    hub = _make_hub(tmp_path)
    before = _status(hub)
    r = _run(hub, "--command", "status-set", "--slug", "testproj",
             "--set", "Bogus=x")
    assert r.returncode == 1
    assert "Bogus" in r.stderr
    assert _status(hub) == before


def test_status_set_missing_status_file_exits_1(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "status-set", "--slug", "nope",
             "--set", "Phase=plan")
    assert r.returncode == 1


def test_parse_status_md_knows_new_fields(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "status", "--slug", "testproj")
    assert r.returncode == 0
    import sys
    sys.path.insert(0, f"{HUB_DIR}/scripts")
    from dev_context import parse_status_md
    from pathlib import Path
    parsed = parse_status_md(Path(hub) / "topics" / "testproj" / "STATUS.md")
    assert parsed["mode"] == "subagent"
    assert parsed["schedule"] == "jetzt"
    assert parsed["teach"] == "no"
    assert parsed["type"] == ""
    assert parsed["lesson"] == ""


VISION_MD = """# Vision — testproj

## Roadmap
- [idea]      Feature Y
- [discussed] Feature X
- ✅ Feature Z   ← implementiert 2026-01-01
"""


def _make_vision(hub, text=VISION_MD):
    (hub / "topics" / "testproj" / "VISION.md").write_text(text, encoding="utf-8")


def test_roadmap_set_changes_status_keeping_alignment(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Feature X", "--status", "planned")
    assert r.returncode == 0
    lines = [l for l in _status(hub).splitlines() if l.startswith("- [")]
    assert lines == [
        "- [idea]      Feature Y",
        "- [planned]   Feature X",
        "- [done]      Feature Z",
    ]


def test_roadmap_set_move_to_end(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Feature Y", "--status", "done", "--move-to-end")
    assert r.returncode == 0
    lines = [l for l in _status(hub).splitlines() if l.startswith("- [")]
    assert lines == [
        "- [discussed] Feature X",
        "- [done]      Feature Z",
        "- [done]      Feature Y",
    ]


def test_roadmap_set_not_found_creates_line(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Nicht da", "--status", "discussed")
    assert r.returncode == 0
    assert json.loads(r.stdout)["action"] == "created"
    assert _status(hub).endswith("- [done]      Feature Z\n- [discussed] Nicht da\n")


def test_roadmap_set_not_found_creates_line_with_key(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Nicht da", "--feature-key", "nicht-da", "--status", "planned")
    assert r.returncode == 0
    assert "- [planned]   Nicht da  #key:nicht-da\n" in _status(hub)
    # zweiter Aufruf mit gedriftetem Namen trifft per Key — keine zweite Zeile
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Ganz anderer Name", "--feature-key", "nicht-da", "--status", "active")
    assert json.loads(r.stdout)["action"] == "updated"
    assert "- [active]    Nicht da  #key:nicht-da\n" in _status(hub)
    assert "Ganz anderer Name" not in _status(hub)


def test_roadmap_set_name_hit_adds_missing_key(tmp_path):
    hub = _make_hub(tmp_path, status=STATUS_MD.replace(
        "- [discussed] Feature X", "- [discussed] Feature X  # Priorität: Hoch"))
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Feature X", "--feature-key", "feature-x", "--status", "planned")
    assert r.returncode == 0
    assert "- [planned]   Feature X  #key:feature-x  # Priorität: Hoch\n" in _status(hub)


def test_roadmap_set_missing_roadmap_section_still_exits_1(tmp_path):
    hub = _make_hub(tmp_path, status="# Project Status — testproj\nUpdated: 2026-01-01\n")
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Nicht da", "--status", "done")
    assert r.returncode == 1


def test_roadmap_set_ambiguous_exits_1(tmp_path):
    hub = _make_hub(tmp_path, status=STATUS_MD + "- [idea]      Feature X\n")
    before = _status(hub)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Feature X", "--status", "done")
    assert r.returncode == 1
    assert "ambiguous" in r.stderr.lower()
    assert _status(hub) == before


def test_finish_vision_marks_line(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj",
             "--feature", "Feature X")
    assert r.returncode == 0
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- [discussed] Feature X" not in text
    assert "- ✅ Feature X   ← implementiert " in text
    assert "- [idea]      Feature Y" in text


def test_finish_vision_not_found_creates_done_line(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj",
             "--feature", "Nicht da", "--feature-key", "nicht-da")
    assert r.returncode == 0
    assert json.loads(r.stdout) == {"feature": "Nicht da", "marked": True, "action": "created"}
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- ✅ Nicht da  #key:nicht-da   ← implementiert " in text
    assert text.index("Feature Z") < text.index("Nicht da")
    assert "- [discussed] Feature X" in text


def test_finish_vision_missing_vision_file_still_exits_1(tmp_path):
    hub = _make_hub(tmp_path)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj", "--feature", "Feature X")
    assert r.returncode == 1


STATUS_HASH_MD = """# Project Status — testproj
Updated: 2026-01-01

## Roadmap
- [idea]      Feature Y
- [discussed] Task 7: 7 C#-Vorlagen (Harness/Debug)  #key:unity-vorlagen
- [done]      Feature Z
"""

VISION_HASH_MD = """# Vision — testproj

## Roadmap
- [idea]      Feature Y
- [discussed] Task 7: 7 C#-Vorlagen (Harness/Debug)  # Priorität: Hoch #key:unity-vorlagen
"""


def test_roadmap_set_keeps_full_hash_name_and_comment(tmp_path):
    hub = _make_hub(tmp_path, status=STATUS_HASH_MD)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Task 7: 7 C#-Vorlagen (Harness/Debug)", "--status", "planned")
    assert r.returncode == 0
    assert ("- [planned]   Task 7: 7 C#-Vorlagen (Harness/Debug)  #key:unity-vorlagen"
            in _status(hub))


def test_roadmap_set_matches_by_key(tmp_path):
    hub = _make_hub(tmp_path, status=STATUS_HASH_MD)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Voellig anderer Name", "--feature-key", "unity-vorlagen",
             "--status", "done")
    assert r.returncode == 0
    assert ("- [done]      Task 7: 7 C#-Vorlagen (Harness/Debug)  #key:unity-vorlagen"
            in _status(hub))


def test_roadmap_set_unknown_key_falls_back_to_name(tmp_path):
    hub = _make_hub(tmp_path, status=STATUS_HASH_MD)
    r = _run(hub, "--command", "roadmap-set", "--slug", "testproj",
             "--feature", "Feature Y", "--feature-key", "gibt-es-nicht",
             "--status", "planned")
    assert r.returncode == 0
    assert "- [planned]   Feature Y" in _status(hub)


def test_finish_vision_keeps_hash_name_and_comment(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub, text=VISION_HASH_MD)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj",
             "--feature", "Task 7: 7 C#-Vorlagen (Harness/Debug)")
    assert r.returncode == 0
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert ("- ✅ Task 7: 7 C#-Vorlagen (Harness/Debug)  # Priorität: Hoch "
            "#key:unity-vorlagen   ← implementiert " in text)


def test_finish_vision_matches_by_key(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub, text=VISION_HASH_MD)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj",
             "--feature", "Umformulierter Name", "--feature-key", "unity-vorlagen")
    assert r.returncode == 0
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- ✅ Task 7: 7 C#-Vorlagen (Harness/Debug)" in text
    assert "Umformulierter Name" not in text
    assert json.loads(r.stdout)["feature"] == "Task 7: 7 C#-Vorlagen (Harness/Debug)"


def test_finish_vision_unknown_key_and_name_creates_line(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub, text=VISION_HASH_MD)
    r = _run(hub, "--command", "finish-vision", "--slug", "testproj",
             "--feature", "Nicht da", "--feature-key", "auch-nicht-da")
    assert r.returncode == 0
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- ✅ Nicht da  #key:auch-nicht-da   ← implementiert " in text
    assert "#key:unity-vorlagen" in text


def test_vision_key_anchors_existing_line(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    r = _run(hub, "--command", "vision-key", "--slug", "testproj",
             "--feature-key", "feature-x", "--feature", "Feature X")
    assert r.returncode == 0
    assert json.loads(r.stdout)["action"] == "anchored"
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- [discussed] Feature X  #key:feature-x" in text


def test_vision_key_is_idempotent(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    _run(hub, "--command", "vision-key", "--slug", "testproj",
         "--feature-key", "feature-x", "--feature", "Feature X")
    first = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    r = _run(hub, "--command", "vision-key", "--slug", "testproj",
             "--feature-key", "feature-x", "--feature", "Ganz anderer Name")
    assert r.returncode == 0
    assert json.loads(r.stdout)["action"] == "unchanged"
    assert (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8") == first


def test_vision_key_creates_missing_line(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    r = _run(hub, "--command", "vision-key", "--slug", "testproj",
             "--feature-key", "neues-feature", "--feature", "Neues Feature",
             "--status", "discussed")
    assert r.returncode == 0
    assert json.loads(r.stdout)["action"] == "created"
    lines = [l for l in (hub / "topics" / "testproj" / "VISION.md")
             .read_text(encoding="utf-8").splitlines() if l.startswith("- ")]
    assert lines[-1] == "- [discussed] Neues Feature  #key:neues-feature"


def test_vision_key_keeps_existing_comment(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub, text=("# Vision — testproj\n\n## Roadmap\n"
                            "- [idea]      Feature X  # Priorität: Hoch\n"))
    r = _run(hub, "--command", "vision-key", "--slug", "testproj",
             "--feature-key", "feature-x", "--feature", "Feature X")
    assert r.returncode == 0
    text = (hub / "topics" / "testproj" / "VISION.md").read_text(encoding="utf-8")
    assert "- [idea]      Feature X  # Priorität: Hoch  #key:feature-x" in text


def test_vision_key_missing_args_exits_1(tmp_path):
    hub = _make_hub(tmp_path)
    _make_vision(hub)
    r = _run(hub, "--command", "vision-key", "--slug", "testproj",
             "--feature-key", "feature-x")
    assert r.returncode == 1

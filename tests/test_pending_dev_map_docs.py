"""Nagelt fest, dass die Skill-Docs Handoffs nur noch über scripts/pending_dev.py
queuen (eigene Datei pending_dev.json, 2026-12-22) — kein JSON-Edit in settings.json.
Reine String-Assertions auf den Dateiinhalt."""
from pathlib import Path

import pytest

CLAUDE = Path.home() / ".claude"
DEV = CLAUDE / "skills/dev/phases"
GAME = CLAUDE / "skills/game/phases"
SET_CALL = 'pending_dev.py" set --slug <SLUG> --key <'
WRITERS = [DEV / "_continuation.md", DEV / "plan.md", DEV / "implement.md", DEV / "finish.md",
           GAME / "_continuation.md", GAME / "_state.md", GAME / "plan.md", GAME / "finish.md"]


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


@pytest.mark.parametrize("doc", WRITERS, ids=lambda p: f"{p.parent.parent.name}/{p.name}")
def test_writer_docs_queue_via_script(doc):
    txt = _read(doc)
    assert SET_CALL in txt
    assert '"pending_dev": {' not in txt
    for line in txt.splitlines():
        assert not ("settings.json" in line and "pending_dev" in line), line


@pytest.mark.parametrize("doc,command", [
    (DEV / "plan.md", '--command "/dev implement"'),
    (DEV / "implement.md", '--command "/dev finish"'),
    (DEV / "finish.md", '--command "/dev active <SLUG>"'),
    (GAME / "plan.md", '--command "/game implement"'),
])
def test_phase_queues_its_next_command(doc, command):
    assert command in _read(doc)


def test_finish_resolves_guarantee_via_remove():
    txt = _read(DEV / "finish.md")
    assert 'pending_dev.py" remove --slug <SLUG> --key <feature-kebab>' in txt


def test_claude_md_describes_file_and_list_mode_remove():
    txt = _read(CLAUDE / "CLAUDE.md")
    assert "pending_dev.json" in txt
    assert 'pending_dev.py" remove --slug' in txt
    assert "pending_dev_command" not in txt


# --- Autopilot ab discuss (2026-12-22) ---

def test_continuation_has_autopilot_handoff():
    txt = _read(DEV / "_continuation.md")
    assert "## Autopilot-Handoff" in txt
    assert "--auto" in txt


def test_discuss_sets_autopilot_defaults():
    assert "--set Mode=subagent --set Schedule=jetzt --set Teach=no" in _read(DEV / "discuss.md")


def test_plan_sets_implementation_mode_in_autopilot():
    txt = _read(DEV / "plan.md")
    assert "## Autopilot-Erkennung" in txt
    assert "implementation_mode" in txt


def _logical_lines(txt: str):
    """Fügt Shell-Fortsetzungszeilen (`\\` am Zeilenende) zu einer logischen Zeile zusammen."""
    buf = ""
    for line in txt.splitlines():
        if line.rstrip().endswith("\\"):
            buf += line.rstrip()[:-1] + " "
            continue
        yield buf + line
        buf = ""
    if buf:
        yield buf


def test_logical_lines_joins_continuations():
    txt = 'set --command "/dev finish" \\\n  --auto\nother'
    assert list(_logical_lines(txt)) == ['set --command "/dev finish"    --auto', "other"]


def test_finish_guarantee_never_auto():
    for line in _logical_lines(_read(DEV / "implement.md")):
        assert not ('"/dev finish"' in line and "--auto" in line), line


def test_discuss_refine_gets_autopilot():
    txt = _read(DEV / "discuss.md")
    setup = txt[txt.index("## Autopilot-Setup"):txt.index("## Commit + NocoDB Sync")]
    assert "überspringen" not in setup
    assert "auch bei `refine=true`" in setup
    nxt = txt[txt.index("## Nächster Schritt"):]
    assert "**`Mode:` gesetzt (Autopilot" in nxt and "`refine=true` oder" not in nxt
    assert "refine (discuss mit `refine=true`" not in _read(DEV / "_continuation.md")


def test_plan_only_clears_autopilot_fields():
    txt = _read(DEV / "plan.md")
    nxt = txt[txt.index("## Nächster Schritt"):]
    assert "nur bis plan" in nxt
    assert "--set Mode= --set Schedule= --set Teach=" in nxt


# --- game-Skill spiegelt Autopilot ab discuss (2026-12-22) ---

def test_game_continuation_delegates_autopilot_handoff():
    txt = _read(GAME / "_continuation.md")
    assert "Autopilot-Handoff" in txt
    assert '--command "/game [NEXT]"' in txt


def test_game_discuss_sets_autopilot_defaults():
    txt = _read(GAME / "discuss.md")
    assert "--set Mode=subagent --set Schedule=jetzt --set Teach=no" in txt
    setup = txt[txt.index("## Autopilot-Setup"):txt.index("## Commit + NocoDB Sync")]
    assert "überspringen" not in setup
    assert "auch bei `refine=true`" in setup
    nxt = txt[txt.index("## Nächster Schritt"):]
    assert "**`Mode:` gesetzt (Autopilot" in nxt and "`refine=true` oder" not in nxt


def test_game_plan_sets_implementation_mode_in_autopilot():
    txt = _read(GAME / "plan.md")
    erk = txt[txt.index("## Autopilot-Erkennung"):txt.index("## Scope Check")]
    assert "implementation_mode" in erk
    nxt = txt[txt.index("## Nächster Schritt"):]
    assert "nur bis plan" in nxt
    assert "--set Mode= --set Schedule= --set Teach=" in nxt


def test_game_playtest_notifies_on_autopilot_block():
    assert "Autopilot gestoppt" in _read(GAME / "playtest.md")
    assert "Autopilot gestoppt" in _read(GAME / "implement.md")


def test_game_finish_uses_teach_from_feature_get():
    txt = _read(GAME / "finish.md")
    teach = txt[txt.index("## Teach Integration"):]
    assert "`teach` aus dem Setup-`feature-get`" in teach

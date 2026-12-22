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

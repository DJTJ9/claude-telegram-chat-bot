"""Nagelt Token-Diät und Stale-Reste der Skill-Docs fest (Learnings-Fixes 1c, 2026-12-23).
Reine String-Assertions auf den Dateiinhalt."""
from pathlib import Path

import pytest

SKILLS = Path.home() / ".claude" / "skills"
EK = SKILLS / "dev/extract-knowledge.md"
KINDS = ["dev", "game"]


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _block(txt: str, head: str) -> str:
    """Der erste Codeblock nach der Überschrift `head`."""
    return txt.split(head, 1)[1].split("```", 2)[1]


def test_learning_format_has_limits_rule_and_scope():
    block = _block(_read(EK), "### LEARNINGS.md entry")
    assert "- **Erkenntnis:** <Was wurde gelernt — ≤ 60 Wörter>" in block
    assert "- **Regel:** " in block and "≤ 30 Wörter" in block
    assert "≤ 25 Wörter" in block
    assert "- **Scope:** projekt | workflow" in block


def test_decision_format_has_limits_and_verworfen():
    block = _block(_read(EK), "### DECISIONS.md entry")
    assert "- **Grund:** <Warum wurde so entschieden — ≤ 60 Wörter>" in block
    assert "- **Verworfen:** " in block and "≤ 30 Wörter" in block
    assert "Scope" not in block


def test_hashes_and_env_facts_have_another_home():
    txt = _read(EK)
    assert "die gehören in die TIMELINE" in txt
    assert "`$HUB_DIR/topics/<slug>/ENV.md` ergänzen" in txt
    assert "Höchstens 8 Tags" in txt


def test_rotation_names_byte_budget_and_check():
    txt = _read(EK)
    assert "höchstens 12 KB je Datei" in txt
    assert 'check_knowledge.py" --file topics/<slug>/LEARNINGS.md' in txt
    assert (txt.index('rotate_knowledge.py" --file') < txt.index('check_knowledge.py" --file')
            < txt.index("## Commit"))


@pytest.mark.parametrize("kind", KINDS)
def test_implement_reads_env_before_worktree(kind):
    txt = _read(SKILLS / kind / "phases/implement.md")
    section = txt.split("## Worktree Setup", 1)[1].split("\n## ", 1)[0]
    assert "`$HUB_DIR/topics/<SLUG>/ENV.md` lesen, falls vorhanden" in section
    assert section.index("ENV.md") < section.index("dev_worktree.py")


@pytest.mark.parametrize("kind", KINDS)
def test_no_stale_schedule_time(kind):
    txt = _read(SKILLS / kind / "phases/implement.md")
    assert "Rest-`HH:MM`" not in txt
    assert 'jeder andere Wert → Verzweigung "jetzt"' in txt


@pytest.mark.parametrize("kind", KINDS)
def test_plan_header_does_not_prescribe_subagents(kind):
    txt = _read(SKILLS / kind / "phases/plan.md")
    assert "REQUIRED SUB-SKILL" not in txt
    assert "> **Ausführung:** über die implement-Phase" in txt

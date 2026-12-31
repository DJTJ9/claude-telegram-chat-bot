"""Nagelt die Discuss-Nachfragen- und Ketten-Regeln der Skill-Docs fest (2026-12-31):
Autopilot-Kette (chain-next, Blocked), Frage-Logik nach Komplexität, Ideen-Frage,
Block-Schnitt bei Mehrfachauswahl. Reine String-Assertions auf den Dateiinhalt."""
from pathlib import Path

import pytest

SKILLS = Path.home() / ".claude" / "skills"
DEV = SKILLS / "dev/phases"
GAME = SKILLS / "game/phases"
BOTH = [(DEV, "/dev"), (GAME, "/game")]
IDS = ["dev", "game"]
CLEAR_BLOCKED = "--feature-key <feature-kebab> --set Blocked="


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _section(txt: str, start: str, end: str = "") -> str:
    i = txt.index(start)
    j = txt.index(end, i + len(start)) if end else len(txt)
    return txt[i:j]


def _logical_lines(txt: str):
    buf = ""
    for line in txt.splitlines():
        if line.rstrip().endswith("\\"):
            buf += line.rstrip()[:-1] + " "
            continue
        yield buf + line
        buf = ""
    if buf:
        yield buf


# --- Autopilot-Kette ---

def test_blocker_rule_sets_blocked_and_continues_chain():
    sec = _section(_read(DEV / "_continuation.md"), "**Echter Blocker", "## Standard-Block")
    assert "Autopilot gestoppt" in sec
    assert '--set "Blocked=<grund>"' in sec
    assert "--command chain-next --slug <SLUG> --feature-key <feature-kebab>" in sec
    assert any('--command "/dev plan"' in line and "--key <next.key>" in line and "--auto" in line
               for line in _logical_lines(sec))
    assert sec.index("Autopilot gestoppt") < sec.index("Blocked=<grund>") < sec.index("chain-next")
    assert "`next` leer oder keine `Chain`" in sec
    assert "KEIN `AskUserQuestion`" in sec
    assert "normaler Stopp per `AskUserQuestion`" in sec
    assert 'pending_dev.py" remove --slug <SLUG> --key <feature-kebab>' in sec
    assert "Ausnahme Claim-Konflikt: nur der Notify" in sec
    assert "KEIN Merge-/Push-Konflikt" in sec


@pytest.mark.parametrize("doc", [DEV / "implement.md", GAME / "implement.md", GAME / "playtest.md"],
                         ids=["dev-implement", "game-implement", "game-playtest"])
def test_blocker_references_point_to_whole_rule(doc):
    txt = _read(doc)
    assert "ganze Blocker-Regel dort ausführen (`Blocked` setzen; bei `Chain` entscheidet `chain-next`" in txt
    assert "Kein Handoff mit `--auto`.\n" not in txt


def test_game_continuation_mirrors_chain():
    line = next(l for l in _read(GAME / "_continuation.md").split("\n- ") if l.startswith("**Kette**"))
    assert "chain-next" in line
    assert '--command "/game plan"' in line


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_finish_continues_chain_in_autopilot(phases, cmd):
    txt = _read(phases / "finish.md")
    assert "`chain`" in _section(txt, "## Roadmap Sync", "## Feature-Archivierung")
    nxt = _section(txt, "## Nächster Schritt")
    assert "--command chain-next --slug <SLUG> --chain <chain>" in nxt
    assert any(f'--command "{cmd} plan"' in line and "--key <next.key>" in line
               and "--auto" in line for line in _logical_lines(nxt))
    assert "Kette fertig: <done> erledigt, <blocked> blockiert, <waiting> wartend" in nxt
    assert nxt.index("chain-next") < nxt.index("abgeschlossen und dokumentiert (Autopilot)")


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
@pytest.mark.parametrize("doc,head,end", [
    ("plan.md", "## Setup", "## Autopilot-Erkennung"),
    ("implement.md", "## Setup", "## Execution Mode"),
    ("finish.md", "## Setup", "## Teil-Abschluss"),
])
def test_phase_setup_clears_blocked(phases, cmd, doc, head, end):
    assert CLEAR_BLOCKED in _section(_read(phases / doc), head, end)

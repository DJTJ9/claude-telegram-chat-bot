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


# --- Frage-Logik nach Komplexität ---

@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_asks_only_open_points(phases, cmd):
    txt = _read(phases / "discuss.md")
    sec = _section(txt, "## Clarifying Questions", "## Eigene Ideen")
    for marker in ("**Erst lesen, dann fragen.**", "**Einstufung ansagen.**",
                   "**Nur Offenes fragen.**", "**Runden bis leer.**",
                   "simpel / mittel / komplex", "Fragetext"):
        assert marker in sec, marker
    assert "Mandatory:" not in txt
    assert "Für wen genau? Welcher Nutzertyp?" not in txt
    assert "EIN `AskUserQuestion`-Call" in sec


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_section_order(phases, cmd):
    heads = [line for line in _read(phases / "discuss.md").splitlines() if line.startswith("## ")]
    order = ["## Clarifying Questions", "## Eigene Ideen", "## Abschluss-Check", "## UI-Check",
             "## Approaches", "## Design Presentation", "## Spec Writing"]
    assert [h for h in heads if h in order] == order


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_ideas_and_final_check(phases, cmd):
    txt = _read(phases / "discuss.md")
    ideas = _section(txt, "## Eigene Ideen", "## Abschluss-Check")
    assert "multiSelect: true" in ideas
    assert "Weitere Ideen zeigen" in ideas
    assert "höchstens 4 Optionen" in ideas
    assert "keine Füllideen" in ideas
    check = _section(txt, "## Abschluss-Check", "## UI-Check")
    assert "Diese Annahmen treffe ich selbst" in check
    assert "Schritt 4" in check
    spec = _section(txt, "## Spec Writing", "## Knowledge Extraction")
    assert "- **Übernommene / verworfene Ideen**" in spec
    assert "- **Annahmen**" in spec


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_design_approval_by_tier(phases, cmd):
    txt = _read(phases / "discuss.md")
    assert "EINER Freigabe" in _section(txt, "## Approaches", "## Design Presentation")
    design = _section(txt, "## Design Presentation", "## Spec Writing")
    assert "gebündelt" in design
    assert "one per message" not in design


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_refine_uses_checklist_not_fixed_questions(phases, cmd):
    txt = _read(phases / "discuss.md")
    bug = _section(txt, "Bug Clarifying Questions (replace", "If `refine=false`")
    for item in ("Ist/Soll", "Scope-Grenze", "Fix-Erkennung", "**Eigene Ideen**",
                 "**Abschluss-Check**"):
        assert item in bug, item
    assert "Wie erkennst du, dass der Bug gefixt ist?" not in txt


def test_game_wip_order_knows_new_sections():
    txt = _read(GAME / "discuss.md")
    assert txt.count("Clarifying Questions → Eigene Ideen → Abschluss-Check →") == 2
    assert "Clarifying Questions → UI-Check" not in txt


def test_vision_asks_only_open_points():
    sec = _section(_read(DEV / "vision.md"), "## Clarifying Questions", "## Timing Decision")
    assert "0–3 Fragen" in sec
    assert "nur Offenes" in sec
    assert "Keine Ideen-Frage" in sec
    assert "Ask 2–3 focused questions" not in sec


# --- Multi-Feature: Blöcke ---

@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_cuts_blocks_instead_of_merging(phases, cmd):
    txt = _read(phases / "discuss.md")
    assert "combine as active feature name" not in txt
    heads = [line for line in txt.splitlines() if line.startswith("## ")]
    assert heads.index("## Multi-Feature: Blöcke") < heads.index("## Clarifying Questions")
    sec = _section(txt, "## Multi-Feature: Blöcke", "## Clarifying Questions")
    for marker in ("**Block-Schnitt.**", "**Strikt nacheinander.**", "**Ketten-Felder.**",
                   "**Hintergrund-Spec.**", "**Abschluss-Übersicht.**",
                   'subagent_type: "fork"', "im Vordergrund", "pfadgenau", "ohne Lock",
                   "topics/<SLUG>/specs/<spec-datei>.md topics/<SLUG>/features/<kebab>.md",
                   "So startet die Kette, passt?", "auch unter `features/done/`"):
        assert marker in sec, marker
    setup = _section(txt, "## Setup", "## Multi-Feature: Blöcke")
    assert "Bei Mehrfachauswahl zuerst der Block-Schnitt" in setup
    assert any('--set "Chain=<ketten-id>"' in line and '--set "Order=<n>"' in line
               and '--set "DependsOn=' in line for line in _logical_lines(sec))


@pytest.mark.parametrize("phases,cmd", BOTH, ids=IDS)
def test_discuss_chain_handoff_only_for_first_block(phases, cmd):
    txt = _read(phases / "discuss.md")
    nxt = _section(txt, "## Nächster Schritt")
    assert "**Mehrere Blöcke (Kette):**" in nxt
    assert "nur für Block 1" in nxt
    assert "läuft die Kette nicht automatisch weiter" in nxt
    assert nxt.index("**Mehrere Blöcke (Kette):**") < nxt.index("**`Mode:` gesetzt (Autopilot")
    know = _section(txt, "## Knowledge Extraction", "## Autopilot-Setup")
    assert "EINMAL" in know

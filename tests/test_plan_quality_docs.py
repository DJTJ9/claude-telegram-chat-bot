"""Nagelt die Plan-Qualitäts-Regeln der Skill-Docs fest (Learnings-Fixes 1b, 2026-12-22):
gemeinsame Referenz-Checklisten, Pflicht-Preflight im Plan, Worktree/Baseline per Script.
Reine String-Assertions auf den Dateiinhalt."""
from pathlib import Path

import pytest

SKILLS = Path.home() / ".claude" / "skills"
DEV = SKILLS / "dev/phases"
GAME = SKILLS / "game/phases"
REFS = SKILLS / "dev/references"
REF_FILES = ["plan-checklist.md", "review-checklist.md", "subagent-brief.md"]
SETUP = 'dev_worktree.py" setup --slug <SLUG> --feature-key <feature-kebab>'
CLEANUP = 'dev_worktree.py" cleanup --slug <SLUG> --feature-key <feature-kebab>'
CAPTURE = 'test_baseline.py" capture --slug <SLUG>'
PHASES = [DEV, GAME]
IDS = ["dev", "game"]


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _section(txt: str, head: str) -> str:
    """Abschnitt ab der Zeile `head` bis vor die nächste `## `-Überschrift."""
    lines = txt.splitlines()
    start = lines.index(head)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start:end])


@pytest.mark.parametrize("name", REF_FILES)
def test_reference_exists_with_rules(name):
    txt = _read(REFS / name)
    assert txt.startswith("# ")
    assert sum(1 for line in txt.splitlines() if line.startswith("- ")) >= 8


def test_unity_batchmode_reference_exists():
    assert "Wait-Process" in _read(SKILLS / "game/references/unity-batchmode.md")


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_plan_has_preflight_before_self_review(phases):
    heads = [line for line in _read(phases / "plan.md").splitlines() if line.startswith("## ")]
    pre = [h for h in heads if h.startswith("## Preflight")]
    assert len(pre) == 1
    assert heads.index(pre[0]) < heads.index("## Self-Review")


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_preflight_names_checklist_env_and_result(phases):
    txt = _read(phases / "plan.md")
    pre = _section(txt, next(line for line in txt.splitlines() if line.startswith("## Preflight")))
    for needle in ("references/plan-checklist.md", "ENV.md", "Probe-Worktree", "einmal rot", "## Preflight-Ergebnis"):
        assert needle in pre, needle


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_implement_sets_up_worktree_via_script(phases):
    wt = _section(_read(phases / "implement.md"), "## Worktree Setup")
    assert SETUP in wt
    assert "höchstens ein Versuch" in wt
    assert "git worktree add" not in wt and "worktree add" not in wt
    assert "dev_sessions" not in wt


def test_dev_worktree_setup_has_no_slug_special_case():
    wt = _section(_read(DEV / "implement.md"), "## Worktree Setup")
    assert "Live-Deploy-Ausnahme" not in wt
    assert "<SLUG>` == `telegram-bot-army`" not in _read(DEV / "implement.md").split("## Execute")[0]


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_implement_captures_baseline(phases):
    assert CAPTURE in _section(_read(phases / "implement.md"), "## Test-Baseline")


def test_dev_implement_diffs_baseline_before_merge():
    txt = _read(DEV / "implement.md")
    assert 'test_baseline.py" diff --slug <SLUG> --baseline' in txt


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_implement_uses_brief_review_and_execution_rule(phases):
    txt = _read(phases / "implement.md")
    assert "references/subagent-brief.md" in txt
    assert "references/review-checklist.md" in txt
    ex = _section(txt, "## Execute")
    assert "Ausführungsregel" in ex and "höchstens 4" in ex and "EIN Agent" in ex


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_finish_cleans_up_via_script(phases):
    merge = _section(_read(phases / "finish.md"), "## Worktree Merge + Cleanup")
    assert CLEANUP in merge
    assert "git worktree remove" not in merge and "git branch -d" not in merge
    assert "--set Session=" in merge


def test_game_docs_point_to_dev_references_without_copy():
    for doc, ref in ((GAME / "plan.md", "plan-checklist.md"), (GAME / "implement.md", "subagent-brief.md"),
                     (GAME / "implement.md", "review-checklist.md")):
        assert f"../../dev/references/{ref}" in _read(doc)
    assert not (SKILLS / "game/references/plan-checklist.md").exists()


@pytest.mark.parametrize("phases", PHASES, ids=IDS)
def test_relative_reference_links_resolve(phases):
    import re
    for name in ("plan.md", "implement.md"):
        for target in re.findall(r"\]\((\.\./[^)]*references/[^)]+\.md)\)", _read(phases / name)):
            assert (phases / target).resolve().exists(), target

"""ecc_usage.py: ecc-Nutzung aus Transkripten + Listing-Kosten (Learnings-Fixes 1c)."""
import json
import os
import subprocess
import sys

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/ecc_usage.py"


def _tool(name, **inp):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "ok"}, {"type": "tool_use", "name": name, "input": inp}]}})


def _user(text):
    return json.dumps({"type": "user", "message": {"content": text}})


def _fixture(tmp_path):
    proj = tmp_path / "projects"
    (proj / "a" / "sub").mkdir(parents=True)
    (proj / "a" / "s1.jsonl").write_text("\n".join([
        _tool("Skill", skill="ecc:flutter-review"),
        _tool("Skill", skill="ecc:flutter-review"),
        _tool("Skill", skill="dev"),
        _tool("Agent", subagent_type="ecc:python-reviewer"),
        _tool("Task", subagent_type="ecc:python-reviewer"),
        _tool("Agent", subagent_type="Explore", prompt="nutze ecc:planner nicht"),
        _user("<command-name>/ecc:plan</command-name>"),
        "kaputt {\"ecc:",
        json.dumps({"type": "summary", "totalCostUSD": 1}),
    ]) + "\n", encoding="utf-8")
    (proj / "a" / "sub" / "s2.jsonl").write_text(_tool("Skill", skill="superpowers:tdd") + "\n",
                                                 encoding="utf-8")
    plug = tmp_path / "plugin"
    (plug / "skills" / "flutter-review").mkdir(parents=True)
    (plug / "skills" / "flutter-review" / "SKILL.md").write_text(
        "---\nname: flutter-review\ndescription: Review Flutter\n---\nBody\n", encoding="utf-8")
    (plug / "skills" / "unused").mkdir()
    (plug / "skills" / "unused" / "SKILL.md").write_text(
        "---\ndescription: \"Nie genutzt\"\n---\n", encoding="utf-8")
    (plug / "commands").mkdir()
    (plug / "commands" / "plan.md").write_text("---\ndescription: Plan\n---\n", encoding="utf-8")
    (plug / "agents").mkdir()
    (plug / "agents" / "python-reviewer.md").write_text(
        "---\nname: python-reviewer\ndescription: Py\n---\n", encoding="utf-8")
    return proj, plug


def _run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                          timeout=20)


def test_counts_usage_and_listing(tmp_path):
    proj, plug = _fixture(tmp_path)
    r = _run("--projects-dir", str(proj), "--plugin-dir", str(plug))
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "Transkript-Dateien: 2 · mit ecc-Nutzung: 1" in out
    assert "- ecc:flutter-review: 2" in out
    assert "- ecc:plan: 1" in out
    assert "- ecc:python-reviewer: 2" in out
    assert "ecc:planner" not in out
    assert "Genutzt: 3 von 4 Einträgen" in out
    size = sum(len(s.encode()) for s in [
        "- ecc:flutter-review: Review Flutter", "- ecc:unused: Nie genutzt",
        "- ecc:plan: Plan", "- ecc:python-reviewer: Py"])
    assert f"4 Einträge, {size} Bytes ≈ {size // 4} Token" in out
    assert "| skill | 2 |" in out and "| command | 1 |" in out and "| agent | 1 |" in out


def test_no_usage_lists_none_and_writes_out(tmp_path):
    proj, plug = _fixture(tmp_path)
    (proj / "a" / "s1.jsonl").unlink()
    target = tmp_path / "bericht.md"
    r = _run("--projects-dir", str(proj), "--plugin-dir", str(plug), "--out", str(target))
    assert r.returncode == 0
    assert json.loads(r.stdout) == {"out": str(target)}
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# ecc-Nutzung\n")
    assert text.count("- (keine)") == 2
    assert "Genutzt: 0 von 4 Einträgen" in text


def test_missing_dirs_exit_1(tmp_path):
    proj, plug = _fixture(tmp_path)
    r = _run("--projects-dir", str(tmp_path / "nope"), "--plugin-dir", str(plug))
    assert r.returncode == 1 and "not found" in r.stderr
    r = _run("--projects-dir", str(proj), "--plugin-dir", str(tmp_path / "nope"))
    assert r.returncode == 1 and "plugin dir not found" in r.stderr

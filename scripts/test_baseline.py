#!/usr/bin/env python3
"""Test-Baseline nach Failure-NAMEN statt nach Zahlen aus einer Notiz.

  test_baseline.py capture --slug S --out FILE [--base REF]
      Führt `test_cmd` der Registry am Basis-Commit (Default: lokaler Haupt-Branch)
      in einem Wegwerf-Worktree aus und schreibt die Namen der roten Tests nach FILE.
  test_baseline.py diff --slug S --baseline FILE [--path DIR]
      Führt `test_cmd` in DIR (Default: Haupt-Checkout) aus; Exit 1, wenn Tests rot
      sind, die in der Baseline nicht rot waren.

`test_cmd`: String oder Liste von Strings, jeweils relativ zur Repo-Wurzel
(z. B. "python3 -m pytest tests" oder "cd app && flutter test"). Unterstützt:
pytest und flutter. Leer/andere Art → {"skipped": ...}, Exit 0. Ein Lauf, der
nichts beurteilt hat (Runner kaputt), ist ein Fehler, kein "0 Failures".

Ergebnisse werden je Tree-Hash + `test_cmd` unter `$WORK_DIR/.local/suite-cache/<slug>.json`
gemerkt: derselbe Baum läuft nur einmal (Merge-Stand = Baseline des nächsten Teils,
wortgleich angewendete Patches = Probe-Stand des Plans). Ein Stand mit uncommitteten
Änderungen läuft immer und wird nicht gemerkt. Neu erzwingen: die Cache-Datei löschen.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dev_worktree import die, git, link_env, main_branch, registry_entry, resolve  # noqa: E402

_PYTEST_LINE = re.compile(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$")


def kind_of(cmd):
    if "pytest" in cmd:
        return "pytest"
    if "flutter test" in cmd:
        return "flutter"
    return ""


def parse_pytest(output, returncode):
    names = {m.group(1) for m in map(_PYTEST_LINE.match, output.splitlines()) if m}
    if returncode not in (0, 1) or (returncode == 1 and not names):
        return None
    return names


def parse_flutter(output, _returncode=0):
    suites, tests, names, judged = {}, {}, set(), 0
    for line in output.splitlines():
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "suite":
            suites[ev["suite"]["id"]] = ev["suite"].get("path") or ""
        elif ev.get("type") == "testStart":
            t = ev["test"]
            tests[t["id"]] = f"{suites.get(t.get('suiteID'), '')}::{t['name']}"
        elif ev.get("type") == "testDone":
            judged += 1
            if ev.get("result") != "success":
                names.add(tests.get(ev["testID"], str(ev["testID"])))
    return names if judged else None


def run_tests(cmds, cwd):
    """Menge der roten Testnamen über alle Kommandos; bricht ab, wenn ein Lauf nichts beurteilt."""
    cwd = Path(cwd).resolve()
    failures = set()
    for cmd in cmds:
        kind = kind_of(cmd)
        flags = " -q -rfE --color=no -p no:cacheprovider" if kind == "pytest" else " --reporter json"
        r = subprocess.run(cmd + flags, shell=True, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        names = (parse_pytest if kind == "pytest" else parse_flutter)(out, r.returncode)
        if names is None:
            die(f"Testlauf hat nichts beurteilt (exit {r.returncode}): {cmd}\n" + out[-1500:])
        # absolute Pfade (flutter "loading /abs/...") würden je Worktree anders heißen
        failures |= {n.replace(str(cwd) + "/", "") for n in names}
    return failures


def commands(slug):
    """(cmds, skip_reason)"""
    raw = registry_entry(slug).get("test_cmd") or []
    cmds = [raw] if isinstance(raw, str) else list(raw)
    if not cmds:
        return [], f"kein test_cmd für {slug} in der Registry"
    if not all(kind_of(c) for c in cmds):
        return [], f"test_cmd-Art nicht unterstützt (nur pytest/flutter): {cmds}"
    return cmds, ""


def tree_of(path, ref="HEAD"):
    return git(path, "rev-parse", ref + "^{tree}").stdout.strip()


def clean_tree(path):
    """Tree-Hash von HEAD, oder "" wenn uncommittete Änderungen den Stand verfälschen."""
    return "" if git(path, "status", "--porcelain").stdout.strip() else tree_of(path)


def cached_run(slug, cmds, cwd, tree):
    """(rote Testnamen, cached) — `tree` leer: immer laufen, nichts merken."""
    if not tree:
        return run_tests(cmds, cwd), False
    root = Path(os.environ.get("WORK_DIR") or Path(__file__).resolve().parent.parent)
    path = root / ".local" / "suite-cache" / f"{slug}.json"
    key = hashlib.sha256(json.dumps([tree, cmds]).encode()).hexdigest()
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if key in cache:
        return set(cache[key]), True
    failures = run_tests(cmds, cwd)
    cache[key] = sorted(failures)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return failures, False


def _in_worktree(slug, cmds, repo, sha):
    tmp = Path(tempfile.mkdtemp(prefix="baseline-"))
    wt = tmp / "wt"
    git(repo, "worktree", "add", "-q", "--detach", str(wt), sha)
    try:
        link_env(repo, wt)
        return cached_run(slug, cmds, wt, tree_of(repo, sha))
    finally:
        git(repo, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(tmp, ignore_errors=True)


def capture(slug, out_path, base):
    cmds, skip = commands(slug)
    if skip:
        print(json.dumps({"skipped": skip}, ensure_ascii=False))
        return
    repo, _isolation = resolve(slug)
    if not repo:
        die(f"kein Repo-Pfad für {slug}")
    sha = git(repo, "rev-parse", base or main_branch(repo)).stdout.strip()
    failures, cached = _in_worktree(slug, cmds, repo, sha)
    failures = sorted(failures)
    Path(out_path).write_text(json.dumps(
        {"slug": slug, "base": sha, "cmds": cmds, "failures": failures},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"base": sha, "failures": len(failures), "out": str(out_path),
                      "cached": cached}))


def diff(slug, baseline_path, path):
    cmds, skip = commands(slug)
    if skip:
        print(json.dumps({"skipped": skip}, ensure_ascii=False))
        return
    if not Path(baseline_path).exists():
        die(f"Baseline {baseline_path} fehlt — erst `capture` laufen lassen")
    base = set(json.loads(Path(baseline_path).read_text(encoding="utf-8"))["failures"])
    path = path or resolve(slug)[0]
    current, cached = cached_run(slug, cmds, path, clean_tree(path))
    new = sorted(current - base)
    print(json.dumps({"new": new, "fixed": sorted(base - current),
                      "baseline": len(base), "current": len(current), "cached": cached},
                     ensure_ascii=False, indent=2))
    sys.exit(1 if new else 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["capture", "diff"])
    p.add_argument("--slug", required=True)
    p.add_argument("--out")
    p.add_argument("--base")
    p.add_argument("--baseline")
    p.add_argument("--path")
    a = p.parse_args()
    if a.action == "capture":
        if not a.out:
            die("capture requires --out")
        capture(a.slug, a.out, a.base)
    else:
        if not a.baseline:
            die("diff requires --baseline")
        diff(a.slug, a.baseline, a.path)

"""test_baseline.py: Failure-Namen am Basis-Commit vs. Arbeitsstand."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"
SCRIPT = SCRIPTS / "test_baseline.py"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
PYTEST_CMD = f"{sys.executable} -m pytest tests"


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       env={**os.environ, **GIT_ENV})
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "tests" / "test_x.py").write_text(
        "def test_ok():\n    assert True\n\n\ndef test_alt_rot():\n    assert False\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    hub = tmp_path / "hub"
    hub.mkdir()

    def registry(test_cmd):
        (hub / "projects-registry.json").write_text(json.dumps(
            [{"slug": "p", "path": str(repo), "test_cmd": test_cmd}]), encoding="utf-8")

    def run(*args):
        env = {**os.environ, **GIT_ENV, "HUB_DIR": str(hub), "WORK_DIR": str(tmp_path)}
        return subprocess.run([sys.executable, str(SCRIPT), *args, "--slug", "p"],
                              capture_output=True, text=True, timeout=120, env=env)
    registry(PYTEST_CMD)
    return repo, tmp_path / "base.json", registry, run


def test_capture_records_failure_names_at_base_and_leaves_no_worktree(world):
    repo, base, _registry, run = world
    # uncommitteter Bruch im Arbeitsstand darf die Baseline nicht färben
    (repo / "tests" / "test_y.py").write_text("def test_neu_rot():\n    assert False\n",
                                              encoding="utf-8")
    r = run("capture", "--out", str(base))
    assert r.returncode == 0, r.stderr
    data = json.loads(base.read_text(encoding="utf-8"))
    assert data["failures"] == ["tests/test_x.py::test_alt_rot"]
    assert data["base"] == _git(repo, "rev-parse", "main")
    assert json.loads(r.stdout)["failures"] == 1
    assert len(_git(repo, "worktree", "list").splitlines()) == 1


def test_diff_reports_only_new_failures_and_exits_1(world):
    repo, base, _registry, run = world
    assert run("capture", "--out", str(base)).returncode == 0
    r = run("diff", "--baseline", str(base))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout) == {"new": [], "fixed": [], "baseline": 1, "current": 1,
                                    "cached": True}
    (repo / "tests" / "test_y.py").write_text("def test_neu_rot():\n    assert False\n",
                                              encoding="utf-8")
    (repo / "tests" / "test_x.py").write_text("def test_ok():\n    assert True\n",
                                              encoding="utf-8")
    r = run("diff", "--baseline", str(base), "--path", str(repo))
    assert r.returncode == 1
    assert json.loads(r.stdout) == {"new": ["tests/test_y.py::test_neu_rot"],
                                    "fixed": ["tests/test_x.py::test_alt_rot"],
                                    "baseline": 1, "current": 1, "cached": False}


def _counting(world, tmp_path):
    """test_cmd, das jeden echten Lauf in eine Datei zählt."""
    repo, base, registry, run = world
    counter = tmp_path / "runs"
    registry(f"echo x >> {counter} && {PYTEST_CMD}")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "ignore")
    return repo, base, registry, run, lambda: len(counter.read_text().split())


def test_same_tree_runs_the_suite_once(world, tmp_path):
    repo, base, _registry, run, runs = _counting(world, tmp_path)
    r = run("capture", "--out", str(base))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["cached"] is False
    # anderer Commit, gleicher Baum (Merge-Commit eines schon getesteten Stands)
    _git(repo, "commit", "-q", "--allow-empty", "-m", "merge")
    r = run("capture", "--out", str(base))
    assert json.loads(r.stdout)["cached"] is True
    assert json.loads(base.read_text(encoding="utf-8"))["failures"] == [
        "tests/test_x.py::test_alt_rot"]
    r = run("diff", "--baseline", str(base), "--path", str(repo))
    assert r.returncode == 0 and json.loads(r.stdout)["cached"] is True
    assert runs() == 1


def test_new_tree_and_dirty_tree_run_again(world, tmp_path):
    repo, base, _registry, run, runs = _counting(world, tmp_path)
    assert run("capture", "--out", str(base)).returncode == 0
    new = repo / "tests" / "test_y.py"
    new.write_text("def test_neu_rot():\n    assert False\n", encoding="utf-8")
    # schmutziger Stand: läuft, wird aber nicht gemerkt
    for _ in range(2):
        r = run("diff", "--baseline", str(base), "--path", str(repo))
        assert r.returncode == 1 and json.loads(r.stdout)["cached"] is False
    assert runs() == 3
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "neu")
    assert json.loads(run("diff", "--baseline", str(base), "--path", str(repo)).stdout)[
        "cached"] is False
    r = run("diff", "--baseline", str(base), "--path", str(repo))
    assert r.returncode == 1
    assert json.loads(r.stdout)["new"] == ["tests/test_y.py::test_neu_rot"]
    assert json.loads(r.stdout)["cached"] is True
    assert runs() == 4


def test_other_test_cmd_misses_the_cache(world, tmp_path):
    _repo, base, registry, run, runs = _counting(world, tmp_path)
    assert run("capture", "--out", str(base)).returncode == 0
    registry(f"echo x >> {tmp_path / 'runs'} && {PYTEST_CMD} -x")
    assert json.loads(run("capture", "--out", str(base)).stdout)["cached"] is False
    assert runs() == 2


def test_collection_error_counts_as_failure_name(world):
    repo, base, registry, run = world
    registry(PYTEST_CMD + " --continue-on-collection-errors")
    assert run("capture", "--out", str(base)).returncode == 0
    (repo / "tests" / "test_kaputt.py").write_text("import gibtsnicht\n", encoding="utf-8")
    r = run("diff", "--baseline", str(base))
    assert r.returncode == 1
    assert json.loads(r.stdout)["new"] == ["tests/test_kaputt.py"]


def test_runner_that_judged_nothing_is_an_error_not_zero_failures(world):
    _repo, base, registry, run = world
    registry(f"{sys.executable} -m pytest gibtsnicht")
    r = run("capture", "--out", str(base))
    assert r.returncode == 1 and "nichts beurteilt" in r.stderr
    assert not base.exists()


def test_empty_or_unsupported_test_cmd_skips_cleanly(world):
    _repo, base, registry, run = world
    for cmd in ("", "powershell -File scripts\\unity-tests.ps1"):
        registry(cmd)
        for args in (("capture", "--out", str(base)), ("diff", "--baseline", str(base))):
            r = run(*args)
            assert r.returncode == 0 and "skipped" in json.loads(r.stdout)
    assert not base.exists()


def test_diff_without_baseline_file_exits_1(world):
    _repo, base, _registry, run = world
    r = run("diff", "--baseline", str(base))
    assert r.returncode == 1 and "capture" in r.stderr


def test_parse_flutter_json_reporter():
    sys.path.insert(0, str(SCRIPTS))
    import test_baseline as tb
    lines = [
        {"type": "suite", "suite": {"id": 0, "path": "test/a_test.dart"}},
        {"type": "testStart", "test": {"id": 1, "name": "loading test/a_test.dart", "suiteID": 0}},
        {"type": "testDone", "testID": 1, "result": "success", "hidden": True},
        {"type": "testStart", "test": {"id": 2, "name": "zählt richtig", "suiteID": 0}},
        {"type": "testDone", "testID": 2, "result": "failure", "hidden": False},
        {"type": "testStart", "test": {"id": 3, "name": "ok", "suiteID": 0}},
        {"type": "testDone", "testID": 3, "result": "success", "hidden": False},
    ]
    out = "Resolving dependencies...\n" + "\n".join(json.dumps(x) for x in lines)
    assert tb.parse_flutter(out) == {"test/a_test.dart::zählt richtig"}
    assert tb.parse_flutter("flutter: command not found") is None
    assert tb.kind_of("cd app && flutter test") == "flutter"
    assert tb.kind_of("python3 -m pytest tests") == "pytest"

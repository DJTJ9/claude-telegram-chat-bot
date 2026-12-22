"""dev_worktree.py setup/cleanup gegen echte Wegwerf-Repos."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "dev_worktree.py"
HUB_SCRIPTS = Path(os.environ.get("HUB_DIR", "")) / "scripts"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       env={**os.environ, **GIT_ENV})
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(".env\n.claude/\n", encoding="utf-8")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    hub = tmp_path / "hub"
    (hub / "scripts").mkdir(parents=True)
    (hub / "scripts" / "dev_context.py").write_text(
        (HUB_SCRIPTS / "dev_context.py").read_text(encoding="utf-8"), encoding="utf-8")
    for slug in ("wt", "br", "plain", "norepo"):
        fdir = hub / "topics" / slug / "features"
        fdir.mkdir(parents=True)
        (fdir / "feat.md").write_text("# Feat\nPhase: implement\nWorktree:\nBranch:\nUpdated:\n",
                                      encoding="utf-8")
    (hub / "projects-registry.json").write_text(json.dumps([
        {"slug": "wt", "path": str(repo)},
        {"slug": "br", "path": str(repo), "isolation": "branch"},
        {"slug": "plain", "path": str(repo), "isolation": "none"},
        {"slug": "norepo", "path": ""}]), encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()

    def run(action, slug, sid="sid-1"):
        env = {**os.environ, **GIT_ENV, "HUB_DIR": str(hub), "WORK_DIR": str(work),
               "CLAUDE_CODE_SESSION_ID": sid}
        return subprocess.run([sys.executable, str(SCRIPT), action, "--slug", slug,
                               "--feature-key", "feat"], capture_output=True, text=True,
                              timeout=30, env=env)

    def feature(slug):
        return (hub / "topics" / slug / "features" / "feat.md").read_text(encoding="utf-8")
    return repo, work, run, feature


def test_setup_creates_worktree_from_local_main(world):
    repo, work, run, feature = world
    (repo / "local.txt").write_text("nur lokal\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "lokaler commit, nie gepusht")
    r = run("setup", "wt")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    wt = repo / ".claude" / "worktrees" / "wt-feat"
    assert out["path"] == str(wt) and out["branch"] == "dev/wt-feat" and out["base"] == "main"
    assert (wt / "local.txt").exists()
    assert out["env_linked"] is True and (wt / ".env").read_text(encoding="utf-8") == "SECRET=1\n"
    assert str(wt) in out["brief"] and "Kein EnterWorktree" in out["brief"]
    assert f"Worktree: {wt}" in feature("wt") and "Branch: dev/wt-feat" in feature("wt")
    session = json.loads((work / "dev_sessions" / "sid-1.json").read_text(encoding="utf-8"))
    assert session == {"worktree_path": str(wt), "branch": "dev/wt-feat",
                       "worktree_base_dir": str(repo)}
    assert _git(repo, "status", "--porcelain") == ""


def test_setup_is_idempotent_and_reuses_branch(world):
    repo, _work, run, _feature = world
    first = json.loads(run("setup", "wt").stdout)
    assert json.loads(run("setup", "wt").stdout) == first
    wt = Path(first["path"])
    (wt / ".env").unlink()
    _git(repo, "worktree", "remove", str(wt))
    r = run("setup", "wt")  # Branch existiert noch (abgebrochener Lauf)
    assert r.returncode == 0, r.stderr
    assert (wt / "a.txt").exists()


def test_cleanup_refuses_unmerged_branch(world):
    repo, _work, run, feature = world
    wt = Path(json.loads(run("setup", "wt").stdout)["path"])
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "feature")
    r = run("cleanup", "wt")
    assert r.returncode == 1 and "nicht in main gemergt" in r.stderr
    assert wt.exists() and "Branch: dev/wt-feat" in feature("wt")


def test_cleanup_removes_merged_worktree_branch_and_bookkeeping(world):
    repo, work, run, feature = world
    wt = Path(json.loads(run("setup", "wt").stdout)["path"])
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "feature")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "dev/wt-feat")
    r = run("cleanup", "wt")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"cleaned": True, "branch": "dev/wt-feat", "base": "main"}
    assert not wt.exists()
    assert _git(repo, "branch", "--list", "dev/wt-feat") == ""
    assert "Worktree:\n" in feature("wt") and "Branch:\n" in feature("wt")
    session = json.loads((work / "dev_sessions" / "sid-1.json").read_text(encoding="utf-8"))
    assert session == {"worktree_path": None, "branch": None, "worktree_base_dir": None}
    assert run("cleanup", "wt").returncode == 0  # zweiter Lauf: nichts mehr da, kein Fehler


def test_branch_isolation_switches_checkout_without_worktree(world):
    repo, _work, run, feature = world
    out = json.loads(run("setup", "br").stdout)
    assert out["path"] == str(repo) and out["branch"] == "dev/br-feat"
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "dev/br-feat"
    assert not (repo / ".claude").exists()
    assert "Worktree:\n" in feature("br") and "Branch: dev/br-feat" in feature("br")
    assert run("cleanup", "br").returncode == 0
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "main"
    assert _git(repo, "branch", "--list", "dev/br-feat") == ""


def test_isolation_none_and_missing_repo_touch_nothing(world):
    repo, work, run, feature = world
    out = json.loads(run("setup", "plain").stdout)
    assert out["isolation"] == "none" and out["path"] == str(repo) and out["branch"] == ""
    assert json.loads(run("setup", "norepo").stdout)["isolation"] == "none"
    assert json.loads(run("cleanup", "plain").stdout) == {"cleaned": False, "reason": "isolation none"}
    assert _git(repo, "branch", "--list") == "* main"
    assert not (work / "dev_sessions").exists()
    assert "Worktree:\n" in feature("plain")


def test_unknown_slug_exits_1(world):
    _repo, _work, run, _feature = world
    r = run("setup", "gibtsnicht")
    assert r.returncode == 1 and "not in registry" in r.stderr

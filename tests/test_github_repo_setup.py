# tests/test_github_repo_setup.py
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts import github_repo_setup as gs


def test_secret_files_flags_env_and_keys_but_not_examples():
    paths = [".env", "app/.env.local", ".env.example", "android/key.properties",
             "android/app/upload.jks", "lib/main.dart", "README.md", "certs/server.pem"]
    assert gs.secret_files(paths) == [".env", "app/.env.local", "android/key.properties",
                                      "android/app/upload.jks", "certs/server.pem"]


def test_write_repo_to_registry(tmp_path):
    reg = tmp_path / "r.json"
    reg.write_text(json.dumps([{"slug": "a", "repo": ""}, {"slug": "b", "repo": ""}]))
    gs.write_repo_to_registry("b", "https://github.com/x/b", reg)
    assert json.loads(reg.read_text()) == [{"slug": "a", "repo": ""}, {"slug": "b", "repo": "https://github.com/x/b"}]


def test_write_repo_to_registry_unknown_slug(tmp_path):
    reg = tmp_path / "r.json"
    reg.write_text("[]")
    with pytest.raises(RuntimeError):
        gs.write_repo_to_registry("x", "u", reg)


class FakeGh:
    """Echtes git, gefaktes gh."""

    def __init__(self, exists=False):
        self.exists = exists
        self.calls = []

    def __call__(self, cmd, cwd=None, check=True):
        if cmd[0] == "gh":
            self.calls.append(cmd)
            rc = 0 if cmd[1:3] != ["repo", "view"] or self.exists else 1
            return subprocess.CompletedProcess(cmd, rc, "", "")
        return gs.run(cmd, cwd=cwd, check=check)


@pytest.fixture
def git_identity(monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(k, v)


def test_setup_inits_commits_and_creates_with_push(tmp_path, git_identity):
    (tmp_path / "main.py").write_text("print(1)\n")
    gh = FakeGh()
    url = gs.setup("proj", str(tmp_path), owner="me", run=gh)
    assert url == "https://github.com/me/proj"
    assert gs.run(["git", "log", "--oneline"], cwd=tmp_path).stdout.count("\n") == 1
    create = gh.calls[-1]
    assert create[:5] == ["gh", "repo", "create", "me/proj", "--private"] and "--push" in create


def test_setup_aborts_on_tracked_env(tmp_path, git_identity):
    (tmp_path / ".env").write_text("SECRET=1\n")
    with pytest.raises(RuntimeError, match=r"\.env"):
        gs.setup("proj", str(tmp_path), owner="me", run=FakeGh())


def test_setup_keeps_existing_origin(tmp_path, git_identity):
    gs.run(["git", "init", "-b", "main"], cwd=tmp_path)
    gs.run(["git", "remote", "add", "origin", "https://github.com/me/old.git"], cwd=tmp_path)
    gh = FakeGh()
    assert gs.setup("proj", str(tmp_path), owner="me", run=gh) == "https://github.com/me/old.git"
    assert gh.calls == []


def test_setup_without_path_creates_empty_repo_once():
    gh = FakeGh(exists=True)
    assert gs.setup("proj", owner="me", run=gh) == "https://github.com/me/proj"
    assert gh.calls == [["gh", "repo", "view", "me/proj"]]

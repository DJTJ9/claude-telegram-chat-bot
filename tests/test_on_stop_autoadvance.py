import importlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = str(Path(__file__).resolve().parent.parent / "scripts")


@pytest.fixture
def mods(tmp_path, monkeypatch):
    monkeypatch.setenv("WORK_DIR", str(tmp_path))
    monkeypatch.syspath_prepend(SCRIPTS)
    for m in ("pending_dev", "on_stop"):
        sys.modules.pop(m, None)
    pd = importlib.import_module("pending_dev")
    monkeypatch.setattr(pd, "STORE", tmp_path / "pending_dev.json")
    monkeypatch.setattr(pd, "WORK_DIR", tmp_path)
    os_ = importlib.import_module("on_stop")
    return pd, os_, tmp_path


class Spy:
    def __init__(self):
        self.calls = []

    def __call__(self, pane, sid):
        self.calls.append((pane, sid))


def test_spawns_for_own_auto_entry(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": "s1"})
    spy = Spy()
    assert os_.maybe_auto_advance("s1", {"TMUX_PANE": "%5"}, spawn=spy) is True
    assert spy.calls == [("%5", "s1")]


def test_no_tmux_no_spawn(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": "s1"})
    assert os_.maybe_auto_advance("s1", {}, spawn=Spy()) is False


def test_on_stop_ignores_foreign_auto(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": "s2"})
    assert os_.maybe_auto_advance("s1", {"TMUX_PANE": "%5"}, spawn=Spy()) is False


def test_disabled_by_setting(mods):
    pd, os_, tmp = mods
    (tmp / "settings.json").write_text(json.dumps({"auto_advance_enabled": False}))
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": "s1"})
    assert os_.maybe_auto_advance("s1", {"TMUX_PANE": "%5"}, spawn=Spy()) is False


def test_non_auto_entry_no_spawn(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-finish"})
    assert os_.maybe_auto_advance("s1", {"TMUX_PANE": "%5"}, spawn=Spy()) is False


def test_empty_sid_no_spawn(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": ""})
    assert os_.maybe_auto_advance("", {"TMUX_PANE": "%5"}, spawn=Spy()) is False


def test_spawn_failure_swallowed(mods):
    pd, os_, _ = mods
    pd.set_entry("p", "f", {"command": "/dev-plan", "auto": True, "auto_session": "s1"})

    def boom(pane, sid):
        raise OSError("x")

    assert os_.maybe_auto_advance("s1", {"TMUX_PANE": "%5"}, spawn=boom) is False

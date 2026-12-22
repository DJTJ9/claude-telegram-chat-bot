"""pending_dev.py: eigene Datei pending_dev.json, CLI + SessionStart-Hook-Logik."""
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "scripts" / "pending_dev.py"


def _run(work, *args, stdin="", hub=None, **env):
    e = {**os.environ, "WORK_DIR": str(work)}
    e.pop("HUB_DIR", None)
    e.pop("TMUX_PANE", None)
    e.update(env)
    if hub:
        e["HUB_DIR"] = str(hub)
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin,
                          capture_output=True, text=True, timeout=10, env=e)


def _store(work):
    return json.loads((work / "pending_dev.json").read_text(encoding="utf-8"))


def _set(work, slug, key, command="/dev implement", *extra):
    r = _run(work, "set", "--slug", slug, "--key", key, "--command", command, *extra)
    assert r.returncode == 0, r.stderr


def _hub(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    (tmp_path / "demo-proj" / "sub").mkdir(parents=True)
    (hub / "projects-registry.json").write_text(json.dumps([
        {"slug": "demo", "path": str(tmp_path / "demo-proj")},
        {"slug": "other", "path": str(tmp_path / "other-proj")},
        {"slug": "empty", "path": ""}]), encoding="utf-8")
    return hub


def _hook(work, payload, hub=None, **env):
    return _run(work, "hook", stdin=json.dumps(payload), hub=hub, **env)


def test_set_writes_entry_and_keeps_others(tmp_path):
    _set(tmp_path, "demo", "a", "/dev plan", "--feature", "Feature A",
         "--spec", "topics/demo/specs/a.md")
    _set(tmp_path, "demo", "b")
    _set(tmp_path, "other", "c")
    data = _store(tmp_path)
    assert data["demo"]["a"] == {"command": "/dev plan", "feature": "Feature A",
                                 "phase": None, "spec": "topics/demo/specs/a.md",
                                 "plan": None, "teach_decision": None}
    assert set(data["demo"]) == {"a", "b"} and set(data) == {"demo", "other"}


def test_set_does_not_touch_settings_json(tmp_path):
    (tmp_path / "settings.json").write_text('{"x": 1}', encoding="utf-8")
    _set(tmp_path, "demo", "a")
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"x": 1}


def test_get_returns_entry_or_null(tmp_path):
    _set(tmp_path, "demo", "a", "/dev finish")
    assert json.loads(_run(tmp_path, "get", "--slug", "demo", "--key", "a").stdout)["command"] == "/dev finish"
    assert _run(tmp_path, "get", "--slug", "demo", "--key", "zzz").stdout.strip() == "null"
    assert _run(tmp_path, "get", "--slug", "nope", "--key", "a").stdout.strip() == "null"


def test_remove_drops_only_own_key_and_empty_slug(tmp_path):
    _set(tmp_path, "demo", "a")
    _set(tmp_path, "demo", "b")
    _set(tmp_path, "other", "c")
    r = _run(tmp_path, "remove", "--slug", "demo", "--key", "a")
    assert json.loads(r.stdout)["command"] == "/dev implement"
    assert _store(tmp_path) == {"demo": {"b": _store(tmp_path)["demo"]["b"]},
                                "other": _store(tmp_path)["other"]}
    _run(tmp_path, "remove", "--slug", "demo", "--key", "b")
    assert set(_store(tmp_path)) == {"other"}
    assert _run(tmp_path, "remove", "--slug", "demo", "--key", "b").stdout.strip() == "null"


def test_migrate_moves_nested_entries_out_of_settings(tmp_path):
    entry = {"command": "/dev finish", "feature": "Solo", "phase": "finish",
             "spec": None, "plan": "topics/demo/plans/solo.md", "teach_decision": "no"}
    (tmp_path / "settings.json").write_text(json.dumps(
        {"keep": True, "pending_dev": {"demo": {"solo": entry}}}), encoding="utf-8")
    r = _run(tmp_path, "migrate")
    assert json.loads(r.stdout) == {"migrated": 1}
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"keep": True}
    assert _store(tmp_path) == {"demo": {"solo": entry}}


def test_migrate_keeps_existing_file_entry(tmp_path):
    _set(tmp_path, "demo", "solo", "/dev finish")
    (tmp_path / "settings.json").write_text(json.dumps(
        {"pending_dev": {"demo": {"solo": {"command": "/dev plan"}}}}), encoding="utf-8")
    _run(tmp_path, "migrate")
    assert _store(tmp_path)["demo"]["solo"]["command"] == "/dev finish"


def test_migrate_drops_legacy_formats_loudly(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"pending_dev": {"command": "/dev plan", "slug": "demo"},
         "pending_dev_command": "/dev finish"}), encoding="utf-8")
    r = _run(tmp_path, "migrate")
    assert json.loads(r.stdout) == {"migrated": 0}
    assert "Alt-Format" in r.stderr
    assert not (tmp_path / "pending_dev.json").exists()
    assert "pending_dev" not in json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def test_hook_nothing_pending_is_silent(tmp_path):
    r = _hook(tmp_path, {"session_id": "s"})
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_hook_cwd_match_consumes_binds_and_emits(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "email-auth", "/dev implement", "--feature", "E-Mail Auth",
         "--plan", "topics/demo/plans/x.md")
    _set(tmp_path, "other", "feat-b", "/dev plan")
    r = _hook(tmp_path, {"session_id": "sid9", "cwd": str(tmp_path / "demo-proj" / "sub")}, hub=hub)
    assert "DEV_PENDING_COMMAND ACTIVE" in r.stdout
    assert "Command: /dev implement" in r.stdout
    assert "Handoff: slug=demo feature_key=email-auth feature=E-Mail Auth plan=topics/demo/plans/x.md" in r.stdout
    assert "already consumed" in r.stdout
    assert set(_store(tmp_path)) == {"other"}
    bound = json.loads((tmp_path / "dev_sessions" / "sid9.json").read_text(encoding="utf-8"))
    assert bound["active_dev_slug"] == "demo"


def test_hook_single_entry_without_cwd_match_is_consumed(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "solo", "/dev finish")
    r = _hook(tmp_path, {"session_id": "s7", "cwd": "/nowhere"}, hub=hub)
    assert "Command: /dev finish" in r.stdout
    assert _store(tmp_path) == {}


def test_hook_two_features_same_slug_lists_without_consuming(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "email-auth")
    _set(tmp_path, "demo", "dark-mode", "/dev plan")
    _set(tmp_path, "other", "x")
    r = _hook(tmp_path, {"session_id": "s10", "cwd": str(tmp_path / "demo-proj")}, hub=hub)
    assert "Multiple dev handoffs" in r.stdout
    assert "demo → email-auth → /dev implement" in r.stdout
    assert "demo → dark-mode → /dev plan" in r.stdout
    assert "other →" not in r.stdout
    assert "pending_dev.py\" remove --slug" in r.stdout
    assert set(_store(tmp_path)["demo"]) == {"email-auth", "dark-mode"}
    assert not (tmp_path / "dev_sessions").exists()


def test_hook_no_match_across_slugs_lists_all(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "a")
    _set(tmp_path, "other", "b")
    r = _hook(tmp_path, {"session_id": "s12", "cwd": "/nowhere"}, hub=hub)
    assert "demo → a" in r.stdout and "other → b" in r.stdout


def test_hook_compact_and_resume_are_noops(tmp_path):
    _set(tmp_path, "demo", "solo", "/dev finish")
    for src in ("compact", "resume"):
        r = _hook(tmp_path, {"session_id": "s-" + src, "cwd": "/nowhere", "source": src})
        assert (r.returncode, r.stdout) == (0, "")
    assert set(_store(tmp_path)["demo"]) == {"solo"}
    assert not (tmp_path / "dev_sessions").exists()


def test_hook_takes_over_legacy_settings_entry_once(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"keep": 1, "pending_dev": {"demo": {"solo": {"command": "/dev finish", "feature": "Solo"}}}}),
        encoding="utf-8")
    r = _hook(tmp_path, {"session_id": "s1", "cwd": "/nowhere", "source": "clear"})
    assert "Command: /dev finish" in r.stdout
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"keep": 1}
    assert _hook(tmp_path, {"session_id": "s2", "cwd": "/nowhere"}).stdout == ""


def test_hook_without_session_id_still_emits(tmp_path):
    _set(tmp_path, "demo", "x", "/dev implement", "--plan", "topics/demo/plans/x.md")
    r = _hook(tmp_path, {})
    assert "Command: /dev implement" in r.stdout
    assert not (tmp_path / "dev_sessions").exists()


def test_set_auto_stores_session(tmp_path):
    r = _run(tmp_path, "set", "--slug", "demo", "--key", "feat", "--command", "/dev plan",
             "--auto", CLAUDE_CODE_SESSION_ID="s1")
    assert r.returncode == 0, r.stderr
    e = _store(tmp_path)["demo"]["feat"]
    assert e["auto"] is True and e["auto_session"] == "s1"


def test_set_without_auto_has_no_auto_keys(tmp_path):
    _set(tmp_path, "demo", "feat", "/dev plan")
    e = _store(tmp_path)["demo"]["feat"]
    assert "auto" not in e and "auto_session" not in e


def _set_auto(work, slug, key, sid, command="/dev plan", pane=None):
    env = {"TMUX_PANE": pane} if pane else {}
    r = _run(work, "set", "--slug", slug, "--key", key, "--command", command,
             "--auto", CLAUDE_CODE_SESSION_ID=sid, **env)
    assert r.returncode == 0, r.stderr


def test_find_auto_own_session(tmp_path):
    _set_auto(tmp_path, "demo", "feat", "s1")
    out = json.loads(_run(tmp_path, "find-auto", "--session", "s1").stdout)
    assert out["slug"] == "demo" and out["key"] == "feat"
    assert out["entry"]["command"] == "/dev plan"


def test_find_auto_other_session_none(tmp_path):
    _set_auto(tmp_path, "demo", "feat", "s1")
    assert _run(tmp_path, "find-auto", "--session", "s2").stdout.strip() == "null"


def test_find_auto_ignores_non_auto(tmp_path):
    _set(tmp_path, "demo", "feat", "/dev plan")
    assert _run(tmp_path, "find-auto", "--session", "s1").stdout.strip() == "null"


def test_hook_prefers_single_auto_entry(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "manual", "/dev implement")
    _set_auto(tmp_path, "demo", "autokey", "s1")
    r = _hook(tmp_path, {"session_id": "s5", "cwd": str(tmp_path / "demo-proj")}, hub=hub)
    assert "Multiple dev handoffs" not in r.stdout
    assert "Command: /dev plan" in r.stdout
    assert "feature_key=autokey" in r.stdout
    assert "auto_session" not in r.stdout
    assert set(_store(tmp_path)["demo"]) == {"manual"}


def test_hook_two_auto_entries_lists(tmp_path):
    hub = _hub(tmp_path)
    _set_auto(tmp_path, "demo", "a", "s1")
    _set_auto(tmp_path, "demo", "b", "s2")
    r = _hook(tmp_path, {"session_id": "s5", "cwd": str(tmp_path / "demo-proj")}, hub=hub)
    assert "Multiple dev handoffs" in r.stdout


def test_set_auto_stores_pane_from_env(tmp_path):
    _set_auto(tmp_path, "demo", "feat", "s1", pane="%7")
    assert _store(tmp_path)["demo"]["feat"]["auto_pane"] == "%7"
    _set_auto(tmp_path, "demo", "nopane", "s1")
    assert _store(tmp_path)["demo"]["nopane"]["auto_pane"] == ""


def test_hook_own_pane_auto_wins_over_cwd_match(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "manual", "/dev implement")
    _set_auto(tmp_path, "other", "autokey", "s1", pane="%7")
    r = _hook(tmp_path, {"session_id": "s5", "cwd": str(tmp_path / "demo-proj")},
              hub=hub, TMUX_PANE="%7")
    assert "Multiple dev handoffs" not in r.stdout
    assert "slug=other" in r.stdout and "feature_key=autokey" in r.stdout
    assert "auto_pane" not in r.stdout and "auto_session" not in r.stdout
    assert _store(tmp_path) == {"demo": {"manual": _store(tmp_path)["demo"]["manual"]}}


def test_hook_other_pane_auto_not_consumed_nor_listed(tmp_path):
    hub = _hub(tmp_path)
    _set(tmp_path, "demo", "manual", "/dev implement")
    _set_auto(tmp_path, "demo", "autokey", "s1", pane="%7")
    r = _hook(tmp_path, {"session_id": "s5", "cwd": "/nowhere"}, hub=hub, TMUX_PANE="%9")
    assert "Multiple dev handoffs" not in r.stdout
    assert "autokey" not in r.stdout
    assert "feature_key=manual" in r.stdout
    assert set(_store(tmp_path)["demo"]) == {"autokey"}


def test_hook_other_pane_auto_alone_is_silent(tmp_path):
    _set_auto(tmp_path, "demo", "autokey", "s1", pane="%7")
    r = _hook(tmp_path, {"session_id": "s5", "cwd": "/nowhere"})
    assert r.stdout == ""
    assert set(_store(tmp_path)["demo"]) == {"autokey"}


def test_demote_auto_strips_auto_fields_of_session(tmp_path, monkeypatch):
    import importlib
    monkeypatch.setenv("WORK_DIR", str(tmp_path))
    sys.path.insert(0, str(SCRIPT.parent))
    import pending_dev
    pd = importlib.reload(pending_dev)
    _set_auto(tmp_path, "demo", "a", "s1", pane="%7")
    _set_auto(tmp_path, "demo", "b", "s2", pane="%8")
    _set(tmp_path, "other", "c")
    assert pd.demote_auto("s1") == 1
    data = _store(tmp_path)
    assert data["demo"]["a"] == {"command": "/dev plan", "feature": None, "phase": None,
                                 "spec": None, "plan": None, "teach_decision": None}
    assert data["demo"]["b"]["auto"] is True and data["demo"]["b"]["auto_pane"] == "%8"
    assert pd.find_auto("s1") is None
    assert pd.demote_auto("s1") == 0

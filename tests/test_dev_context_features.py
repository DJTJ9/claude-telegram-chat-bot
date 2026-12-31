import sys
import json
import os
import subprocess
from pathlib import Path

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/dev_context.py"


def _run(hub, *args, env_extra=None):
    env = {**os.environ, "HUB_DIR": str(hub), **(env_extra or {})}
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True, text=True, env=env, timeout=5,
    )


def _make_hub(tmp_path):
    (tmp_path / "topics" / "proj").mkdir(parents=True)
    (tmp_path / "projects-registry.json").write_text("[]", encoding="utf-8")
    return tmp_path


class TestFeatureSet:
    def test_create_writes_skeleton_with_name_and_fields(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "email-auth", "--name", "E-Mail Auth",
                 "--set", "Phase=discuss", "--set", "Type=feature")
        assert r.returncode == 0, r.stderr
        text = (hub / "topics" / "proj" / "features" / "email-auth.md").read_text(encoding="utf-8")
        assert text.splitlines()[0] == "# E-Mail Auth"
        assert "Phase: discuss" in text
        assert "Type: feature" in text
        for field in ("Spec", "Plan", "Mode", "Schedule", "Teach",
                      "Lesson", "Worktree", "Branch", "Session"):
            assert f"{field}:" in text
        assert "Updated: " in text  # auto-heute

    def test_update_existing_preserves_other_fields(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "email-auth", "--name", "E-Mail Auth",
             "--set", "Phase=discuss", "--set", "Spec=topics/proj/specs/x.md")
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "email-auth", "--set", "Phase=plan")
        assert r.returncode == 0, r.stderr
        text = (hub / "topics" / "proj" / "features" / "email-auth.md").read_text(encoding="utf-8")
        assert "Phase: plan" in text
        assert "Spec: topics/proj/specs/x.md" in text
        assert text.splitlines()[0] == "# E-Mail Auth"

    def test_create_without_name_fails(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "neu", "--set", "Phase=discuss")
        assert r.returncode == 1
        assert "--name" in r.stderr

    def test_unknown_field_fails(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "x", "--name", "X", "--set", "Bogus=1")
        assert r.returncode == 1
        assert "Bogus" in r.stderr


class TestFeatureGet:
    def test_get_returns_parsed_json(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "email-auth", "--name", "E-Mail Auth",
             "--set", "Phase=implement", "--set", "Session=sid-1")
        r = _run(hub, "--command", "feature-get", "--slug", "proj",
                 "--feature-key", "email-auth")
        data = json.loads(r.stdout)
        assert data["key"] == "email-auth"
        assert data["name"] == "E-Mail Auth"
        assert data["phase"] == "implement"
        assert data["session"] == "sid-1"

    def test_get_missing_fails_hard(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-get", "--slug", "proj",
                 "--feature-key", "nope")
        assert r.returncode == 1


class TestFeatureList:
    def test_list_returns_open_features_newest_first(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "alt", "--name", "Alt", "--set", "Phase=plan")
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "neu", "--name", "Neu", "--set", "Phase=discuss")
        os.utime(hub / "topics" / "proj" / "features" / "alt.md", (1, 1))
        r = _run(hub, "--command", "feature-list", "--slug", "proj")
        data = json.loads(r.stdout)
        assert [f["key"] for f in data] == ["neu", "alt"]

    def test_list_empty_dir_returns_empty_array(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-list", "--slug", "proj")
        assert json.loads(r.stdout) == []

    def test_list_ignores_done_subdir(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "offen", "--name", "Offen", "--set", "Phase=plan")
        done = hub / "topics" / "proj" / "features" / "done"
        done.mkdir()
        (done / "fertig.md").write_text("# Fertig\nPhase: finish\n", encoding="utf-8")
        r = _run(hub, "--command", "feature-list", "--slug", "proj")
        assert [f["key"] for f in json.loads(r.stdout)] == ["offen"]


class TestSessionFeatureBinding:
    def _bound_session(self, tmp_path, feature_key):
        hub = _make_hub(tmp_path)
        (hub / "topics" / "proj" / "STATUS.md").write_text(
            "# Project Status — proj\nUpdated: 2026-08-05\n\n## Roadmap\n- [planned]   E-Mail Auth\n", encoding="utf-8")
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "email-auth", "--name", "E-Mail Auth",
             "--set", "Phase=implement", "--set", "Plan=topics/proj/plans/p.md")
        work = tmp_path / "work"
        (work / "dev_sessions").mkdir(parents=True)
        (work / "dev_sessions" / "sid-1.json").write_text(json.dumps(
            {"active_dev_slug": "proj", "active_dev_feature": feature_key}), encoding="utf-8")
        r = _run(hub, "--command", "session",
                 env_extra={"WORK_DIR": str(work), "CLAUDE_CODE_SESSION_ID": "sid-1"})
        return json.loads(r.stdout)

    def test_session_overrides_from_feature_file(self, tmp_path):
        data = self._bound_session(tmp_path, "email-auth")
        assert data["feature_key"] == "email-auth"
        assert data["active"] == "E-Mail Auth"
        assert data["phase"] == "implement"
        assert data["plan"] == "topics/proj/plans/p.md"
        assert data["features"] == [{"name": "E-Mail Auth", "status": "planned"}]

    def test_session_without_feature_binding_keeps_old_shape(self, tmp_path):
        data = self._bound_session(tmp_path, None)
        assert data["slug"] == "proj"
        assert "feature_key" not in data or not data["feature_key"]


class TestGoFeatureEnrichment:
    def test_go_reads_spec_plan_phase_from_feature_file(self, tmp_path):
        hub = _make_hub(tmp_path)
        (hub / "projects-registry.json").write_text(
            json.dumps([{"slug": "proj", "name": "Proj", "path": ""}]), encoding="utf-8")
        (hub / "topics" / "proj" / "STATUS.md").write_text(
            "# Project Status — proj\nUpdated: 2026-08-05\n\n## Roadmap\n- [discussed]  E-Mail Auth\n", encoding="utf-8")
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "email-auth", "--name", "E-Mail Auth",
             "--set", "Phase=plan", "--set", "Spec=topics/proj/specs/s.md")
        r = _run(hub, "--command", "go", "--query", "proj e-mail auth")
        data = json.loads(r.stdout)
        assert data["feature_key"] == "email-auth"
        assert data["spec"] == "topics/proj/specs/s.md"
        assert data["phase"] == "plan"


class TestProjekteFeatureFallback:
    def test_projekte_active_from_feature_file_when_no_singleton(self, tmp_path):
        hub = _make_hub(tmp_path)
        (hub / "projects-registry.json").write_text(
            json.dumps([{"slug": "proj", "name": "Proj", "path": ""}]), encoding="utf-8")
        (hub / "topics" / "proj" / "STATUS.md").write_text(
            "# Project Status — proj\nUpdated: 2026-08-05\n\n## Roadmap\n- [planned]   E-Mail Auth\n", encoding="utf-8")
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "email-auth", "--name", "E-Mail Auth",
             "--set", "Phase=implement")
        r = _run(hub, "--command", "projekte")
        data = json.loads(r.stdout)
        assert data[0]["active"] == "E-Mail Auth"
        assert data[0]["phase"] == "implement"

class TestParts:
    def test_parts_and_part_roundtrip(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "gross", "--name", "Großes Feature",
                 "--set", "Parts=1a,1b,1c", "--set", "Part=1a")
        assert r.returncode == 0, r.stderr
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "gross").stdout)
        assert got["parts"] == "1a,1b,1c"
        assert got["part"] == "1a"

    def test_part_added_to_file_without_part_fields(self, tmp_path):
        hub = _make_hub(tmp_path)
        fdir = hub / "topics" / "proj" / "features"
        fdir.mkdir(parents=True)
        (fdir / "alt.md").write_text(
            "# Alt\nPhase: finish\nPlan: p.md\nUpdated: 2026-12-01\n", encoding="utf-8")
        r = _run(hub, "--command", "feature-set", "--slug", "proj", "--feature-key", "alt",
                 "--set", "Part=1b", "--set", "Plan=", "--set", "Phase=plan")
        assert r.returncode == 0, r.stderr
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "alt").stdout)
        assert got["part"] == "1b"
        assert got["parts"] == ""
        assert got["plan"] == ""
        assert got["phase"] == "plan"

    def test_feature_without_parts_reads_empty(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "klein", "--name", "Klein", "--set", "Phase=plan")
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "klein").stdout)
        assert got["parts"] == ""
        assert got["part"] == ""


def _block(hub, key, order, phase="plan", depends="", blocked="",
           chain="2026-12-31-a", done=False, mode="subagent"):
    r = _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", key, "--name", f"Block {key}",
             "--set", f"Phase={phase}", "--set", f"Chain={chain}",
             "--set", f"Order={order}", "--set", f"DependsOn={depends}",
             "--set", f"Blocked={blocked}", "--set", f"Mode={mode}",
             "--set", f"Spec=topics/proj/specs/{key}-design.md")
    assert r.returncode == 0, r.stderr
    if done:
        fdir = hub / "topics" / "proj" / "features"
        (fdir / "done").mkdir(exist_ok=True)
        (fdir / f"{key}.md").rename(fdir / "done" / f"{key}.md")


def _chain_next(hub, *args):
    r = _run(hub, "--command", "chain-next", "--slug", "proj", *args)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class TestChainFields:
    def test_chain_fields_roundtrip(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "b", 2, depends="a", blocked="Tests rot")
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "b").stdout)
        assert got["chain"] == "2026-12-31-a"
        assert got["order"] == "2"
        assert got["dependson"] == "a"
        assert got["blocked"] == "Tests rot"

    def test_blocked_can_be_cleared(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, blocked="Tests rot")
        r = _run(hub, "--command", "feature-set", "--slug", "proj",
                 "--feature-key", "a", "--set", "Blocked=")
        assert r.returncode == 0, r.stderr
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "a").stdout)
        assert got["blocked"] == ""
        assert got["chain"] == "2026-12-31-a"

    def test_feature_without_chain_reads_empty(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "solo", "--name", "Solo", "--set", "Phase=plan")
        got = json.loads(_run(hub, "--command", "feature-get", "--slug", "proj",
                              "--feature-key", "solo").stdout)
        assert (got["chain"], got["order"], got["dependson"], got["blocked"]) == ("", "", "", "")


class TestChainNext:
    def test_picks_smallest_order(self, tmp_path):
        hub = _make_hub(tmp_path)
        # Gewinner zuerst anlegen: _load_features liefert mtime-absteigend,
        # ohne Sortierung nach Order käme "c" heraus.
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2)
        _block(hub, "c", 3)
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"] == {"key": "b", "name": "Block b", "order": "2",
                               "spec": "topics/proj/specs/b-design.md"}
        assert (got["done"], got["blocked"], got["waiting"]) == (1, 0, 1)

    def test_order_is_numeric_not_lexical(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "zwei", 2)
        _block(hub, "zehn", 10)
        assert _chain_next(hub, "--chain", "2026-12-31-a")["next"]["key"] == "zwei"

    def test_open_dependency_is_skipped(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, phase="implement")
        _block(hub, "b", 2, depends="a")
        _block(hub, "c", 3)
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"]["key"] == "c"
        assert got["waiting"] == 2

    def test_archived_dependency_unlocks(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2, depends="a")
        assert _chain_next(hub, "--chain", "2026-12-31-a")["next"]["key"] == "b"

    def test_all_dependencies_must_be_archived(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2, phase="implement")
        _block(hub, "c", 3, depends="a,b")
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"] == {}
        assert (got["done"], got["blocked"], got["waiting"]) == (1, 0, 2)

    def test_blocked_block_and_its_dependents_do_not_run(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, blocked="Tests rot nach Fix-Loop")
        _block(hub, "b", 2, depends="a")
        _block(hub, "c", 3)
        got = _chain_next(hub, "--feature-key", "a")
        assert got["next"]["key"] == "c"
        assert (got["done"], got["blocked"], got["waiting"]) == (0, 1, 1)

    def test_no_runnable_block_returns_empty_next(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, blocked="Spec fehlt")
        _block(hub, "b", 2, depends="a")
        got = _chain_next(hub, "--feature-key", "a")
        assert got["next"] == {}
        assert (got["done"], got["blocked"], got["waiting"]) == (0, 1, 1)

    def test_dependson_tolerates_spaces(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2, done=True)
        _block(hub, "c", 3, depends="a, b")
        assert _chain_next(hub, "--chain", "2026-12-31-a")["next"]["key"] == "c"

    def test_block_without_mode_is_not_picked(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, mode="")
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"] == {}
        assert got["waiting"] == 1

    def test_phase_other_than_plan_is_not_picked(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, phase="discuss")
        assert _chain_next(hub, "--chain", "2026-12-31-a")["next"] == {}

    def test_caller_already_archived_resolves_chain_by_key(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2)
        got = _chain_next(hub, "--feature-key", "a")
        assert got["chain"] == "2026-12-31-a"
        assert got["next"]["key"] == "b"
        assert got["done"] == 1

    def test_finished_chain_reports_counters(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "a", 1, done=True)
        _block(hub, "b", 2, done=True)
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"] == {}
        assert (got["done"], got["blocked"], got["waiting"]) == (2, 0, 0)

    def test_other_chain_is_ignored(self, tmp_path):
        hub = _make_hub(tmp_path)
        _block(hub, "x", 1, chain="2026-12-30-a")
        _block(hub, "b", 2)
        got = _chain_next(hub, "--chain", "2026-12-31-a")
        assert got["next"]["key"] == "b"
        assert got["waiting"] == 0

    def test_feature_without_chain_returns_empty(self, tmp_path):
        hub = _make_hub(tmp_path)
        _run(hub, "--command", "feature-set", "--slug", "proj",
             "--feature-key", "solo", "--name", "Solo", "--set", "Phase=plan")
        got = _chain_next(hub, "--feature-key", "solo")
        assert got == {"chain": "", "next": {}, "done": 0, "blocked": 0, "waiting": 0}

    def test_requires_chain_or_feature_key(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = _run(hub, "--command", "chain-next", "--slug", "proj")
        assert r.returncode == 1
        assert "--chain" in r.stderr

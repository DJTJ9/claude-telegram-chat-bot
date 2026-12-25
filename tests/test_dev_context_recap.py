import json
import os
import subprocess
import sys

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/dev_context.py"

STATUS = """# Project Status — proj
Updated: 2026-12-20

## Roadmap
- [planned]   Recap-Phase  #key:recap
- [idea]      Learnings-Loop  #key:loop  # nach X, Priorität: Hoch
- [bug]       Bug: Notify fehlt
- [idea]      Neuer `/dev-sync` Befehl
- [idea]      Neuer /dev-sync  Befehl
- [done]      Alte Sache
- [done]      Fertig, Datei offen  #key:fertig
- [discussed] Zweites Feature
- [vision]    Fünftes
- [idea]      Sechstes
- [idea]      Siebtes
"""

TIMELINE = """# Timeline — Proj

## 2026-12-18 — Recap geplant
Plan geschrieben. Zweiter Satz.

## 2026-12-10 — Alte Sache fertig
Erledigt.
"""

DECISIONS = """# Decisions — Proj

## [2026-12-18] Script plus Urteil
- **Kategorie:** architecture
- **Outcome:** offen — spec geschrieben
"""

ENV = """# ENV — Proj

## Pfade & Dienste
- Repo `/srv/proj`
- Dienst `proj.service` auf :8000

## Tests
- `pytest -q` (12 grün)
"""


def _feature(hub, key, name, phase, updated="2026-12-19", part=""):
    fdir = hub / "topics" / "proj" / "features"
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / f"{key}.md").write_text(
        f"# {name}\nPhase: {phase}\nType: feature\nSpec:\nPlan:\nParts:\nPart: {part}\n"
        f"Updated: {updated}\n", encoding="utf-8")


def _make_hub(tmp_path, entry_extra=None):
    topic = tmp_path / "topics" / "proj"
    topic.mkdir(parents=True)
    (topic / "STATUS.md").write_text(STATUS, encoding="utf-8")
    (topic / "TIMELINE.md").write_text(TIMELINE, encoding="utf-8")
    (topic / "DECISIONS.md").write_text(DECISIONS, encoding="utf-8")
    (topic / "ENV.md").write_text(ENV, encoding="utf-8")
    (topic / "VISION.md").write_text(
        "# VISION\n\n## Was ist das Projekt?\nEin Testprojekt. Mehr Text.\n\n## Roadmap\n",
        encoding="utf-8")
    (topic / "patches").mkdir()
    (topic / "patches" / "unreleased.md").write_text(
        "# Unreleased — proj\n- [feature] A (2026-12-01)\n- [fix] B (2026-12-02)\n",
        encoding="utf-8")
    _feature(tmp_path, "recap", "Recap-Phase", "plan", part="1a")
    _feature(tmp_path, "fertig", "Fertig, Datei offen", "finish", updated="2026-12-01")
    _feature(tmp_path, "leiche", "Karteileiche", "(none)", updated="2026-12-01")
    _feature(tmp_path, "waise", "Nicht in Roadmap", "discuss", updated="2026-12-01")
    entry = {"slug": "proj", "name": "Proj", "release_mode": "live", "version": "0.2.0",
             "test_cmd": "pytest -q", "staging_url": ""}
    entry.update(entry_extra or {})
    (tmp_path / "projects-registry.json").write_text(
        json.dumps([entry], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return tmp_path


def _recap(hub, *extra):
    r = subprocess.run(
        [sys.executable, SCRIPT, "--command", "recap", "--slug", "proj",
         "--today", "2026-12-25", *extra],
        capture_output=True, text=True, env={**os.environ, "HUB_DIR": str(hub)},
        timeout=10)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class TestRecapCollect:
    def test_project_and_activity(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        assert d["project"] == {"name": "Proj", "one_liner": "Ein Testprojekt.",
                                "release_mode": "live", "version": "0.2.0"}
        # max(TIMELINE 12-18, Feature Updated 12-19); fixture hub ist kein git-Repo
        assert d["activity"] == {"last_active": "2026-12-19", "pause_days": 6}

    def test_active_features_with_roadmap_status(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        by_key = {a["key"]: a for a in d["active"]}
        assert by_key["recap"]["phase"] == "plan"
        assert by_key["recap"]["part"] == "1a"
        assert by_key["recap"]["status"] == "planned"
        assert by_key["waise"]["status"] == ""

    def test_next_skips_done_bug_and_active_keeps_order(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        assert [n["name"] for n in d["next"]] == [
            "Learnings-Loop", "Neuer `/dev-sync` Befehl", "Neuer /dev-sync  Befehl",
            "Zweites Feature", "Fünftes"]
        assert d["next"][0]["prio"] == "Hoch"
        assert d["next"][0]["key"] == "loop"

    def test_timeline_sorted_by_date_with_appended_entries(self, tmp_path):
        hub = _make_hub(tmp_path)
        tl = hub / "topics" / "proj" / "TIMELINE.md"
        tl.write_text(tl.read_text(encoding="utf-8")
                      + "\n## 2026-12-21 — Nachtrag unten\nSpäter angehängt.\n",
                      encoding="utf-8")
        d = _recap(hub)
        assert [t["date"] for t in d["timeline"]] == ["2026-12-21", "2026-12-18", "2026-12-10"]
        assert d["activity"]["last_active"] == "2026-12-21"

    def test_git_date_only_from_project_scoped_commits(self, tmp_path):
        hub = _make_hub(tmp_path)
        tl = hub / "topics" / "proj" / "TIMELINE.md"

        def commit(msg, date):
            tl.write_text(tl.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            env = {**os.environ, "GIT_AUTHOR_DATE": f"{date}T12:00:00",
                   "GIT_COMMITTER_DATE": f"{date}T12:00:00"}
            for cmd in (["add", "-A"], ["commit", "-q", "-m", msg]):
                subprocess.run(["git", "-C", str(hub), "-c", "user.name=t",
                                "-c", "user.email=t@t", *cmd], check=True, env=env)

        subprocess.run(["git", "init", "-q", str(hub)], check=True)
        commit("feat(proj): echte Arbeit", "2026-12-20")
        commit("chore(other): Sammel-Commit über alle Projekte", "2026-12-24")
        assert _recap(hub)["activity"]["last_active"] == "2026-12-20"

    def test_bugs_counts_timeline_decisions(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        assert [b["name"] for b in d["bugs"]] == ["Bug: Notify fehlt"]
        assert d["counts"] == {"planned": 1, "idea": 5, "bug": 1, "done": 2,
                               "discussed": 1, "vision": 1}
        assert d["timeline"][0] == {"date": "2026-12-18", "title": "Recap geplant",
                                    "summary": "Plan geschrieben."}
        assert d["decisions"][0]["outcome"] == "offen — spec geschrieben"

    def test_ops(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        assert d["ops"]["unreleased"] == 2
        assert d["ops"]["test_cmd"] == "pytest -q"
        assert d["ops"]["tests"] == ["`pytest -q` (12 grün)"]
        assert d["ops"]["services"] == ["Repo `/srv/proj`", "Dienst `proj.service` auf :8000"]

    def test_checks(self, tmp_path):
        d = _recap(_make_hub(tmp_path))
        details = sorted(c["detail"] for c in d["checks"])
        assert details == sorted([
            "2× gleicher Roadmap-Text",
            "Roadmap [planned] passt nicht zu Phase plan",
            "Roadmap [done], Feature-Datei fertig.md liegt noch offen",
            "Feature-Datei leiche.md ohne Phase (Karteileiche)",
            "Feature-Datei waise.md offen, aber nicht in der Roadmap",
        ])
        dup = next(c for c in d["checks"] if c["type"] == "duplikat")
        assert len(dup["items"]) == 2

    def test_game_block_only_for_engine_projects(self, tmp_path):
        assert _recap(_make_hub(tmp_path))["game"] is None

    def test_game_block(self, tmp_path):
        hub = _make_hub(tmp_path, {"engine": "unity", "build-target": "StandaloneWindows64"})
        (hub / "topics" / "proj" / "playtests").mkdir()
        (hub / "topics" / "proj" / "playtests" / "playtest-menue.md").write_text("x")
        g = _recap(hub)["game"]
        assert g["engine"] == "unity"
        assert g["build_target"] == "StandaloneWindows64"
        assert g["last_playtest"]["name"] == "playtest-menue"
        assert g["last_build"] is None

    def test_unknown_slug_fails(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = subprocess.run(
            [sys.executable, SCRIPT, "--command", "recap", "--slug", "nope"],
            capture_output=True, text=True, env={**os.environ, "HUB_DIR": str(hub)},
            timeout=10)
        assert r.returncode == 1
        assert "unknown slug" in r.stderr


class TestRecapArtifact:
    def test_writes_registry_field_and_keeps_format(self, tmp_path):
        hub = _make_hub(tmp_path)
        r = subprocess.run(
            [sys.executable, SCRIPT, "--command", "recap-artifact", "--slug", "proj",
             "--artifact", "abc-123"],
            capture_output=True, text=True, env={**os.environ, "HUB_DIR": str(hub)},
            timeout=10)
        assert r.returncode == 0, r.stderr
        text = (hub / "projects-registry.json").read_text(encoding="utf-8")
        data = json.loads(text)
        assert data[0]["recap_artifact"] == "abc-123"
        assert text == json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        assert _recap(hub)["recap_artifact"] == "abc-123"

import importlib.util
import json
import os
import subprocess
import sys

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/recap_render.py"

_spec = importlib.util.spec_from_file_location("recap_render", SCRIPT)
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)


def _recap(n_active=2, n_next=5, n_bugs=3, game=False):
    return {
        "slug": "proj", "today": "2026-12-25",
        "project": {"name": "Proj <b>", "one_liner": "Ein Testprojekt.",
                    "release_mode": "live", "version": "0.2.0"},
        "activity": {"last_active": "2026-12-23", "pause_days": 2},
        "active": [{"name": f"Feature {i} " + "x" * 40, "key": f"f{i}",
                    "phase": "implement", "part": "1a" if i == 0 else "",
                    "parts": "1a,1b" if i == 0 else "", "updated": "2026-12-23",
                    "status": "planned"} for i in range(n_active)],
        "next": [{"name": f"Next {i} " + "y" * 80, "status": "idea", "key": "",
                  "prio": "Hoch" if i == 0 else ""} for i in range(n_next)],
        "bugs": [{"name": f"Bug {i}", "status": "bug", "key": "", "prio": ""}
                 for i in range(n_bugs)],
        "counts": {"done": 46, "planned": 3, "idea": 22, "bug": 7},
        "timeline": [{"date": f"2026-12-{20 + i}", "title": f"Eintrag {i} <script>",
                      "summary": "Satz."} for i in range(5)],
        "decisions": [{"date": "2026-12-20", "title": "Entscheidung",
                       "outcome": "gut & fertig"}],
        "ops": {"release_mode": "live", "version": "0.2.0", "unreleased": 4,
                "test_cmd": "pytest -q", "staging_url": "", "tests": ["pytest"],
                "services": ["Dienst a"]},
        "checks": [{"type": "duplikat", "items": ["A", "A"],
                    "detail": "2× gleicher Roadmap-Text"}],
        "recap_artifact": "",
        "game": ({"engine": "unity", "build_target": "Win64",
                  "last_playtest": {"name": "playtest-menue", "date": "2026-12-20"},
                  "last_build": None} if game else None),
    }


JUDGEMENT = {
    "lagebild": "Satz eins über die Lage. " * 12,
    "open_points": {"f0": "Geräte-Abnahme offen"},
    "findings": [
        {"type": "duplikat", "items": ["A", "A"], "vorschlag": "Eins löschen"},
        {"type": "zusammenfassen", "items": ["B", "C"], "vorschlag": "Mergen",
         "neuer_name": "B+C"},
        {"type": "veraltet", "items": ["D"], "vorschlag": "Als done markieren"},
    ],
}


class TestTerminal:
    def test_max_lines_with_full_input(self):
        out = rr.render_terminal(_recap(n_active=9, n_next=9, n_bugs=20, game=True),
                                 JUDGEMENT, url="https://claude.ai/artifact/x")
        assert len(out.splitlines()) <= 40

    def test_sections_and_values(self):
        out = rr.render_terminal(_recap(), JUDGEMENT, url="https://claude.ai/artifact/x")
        lines = out.splitlines()
        assert lines[0].startswith("━━ Recap · Proj <b> ")
        assert "Zuletzt aktiv 2026-12-23 · Pause 2 Tage · live · v0.2.0" in out
        assert "▶ In Arbeit (2)" in out
        assert "offen: Geräte-Abnahme offen" in out
        assert "🐞 Bugs offen (3): Bug 0, Bug 1, Bug 2" in out
        assert "46 done · 3 planned · 22 idea · 7 bug" in out
        assert "🧹 Aufräumen: 1 Duplikate · 1 Zusammenfassen · 1 veraltet" in out
        assert lines[-1] == "🔗 https://claude.ai/artifact/x"
        assert "Hoch" in next(l for l in lines if l.startswith("  1 Next 0"))

    def test_width_of_list_rows(self):
        out = rr.render_terminal(_recap(), JUDGEMENT)
        for line in out.splitlines():
            if line.startswith(("  ", "🐞")):
                assert len(line) <= rr.WIDTH, line

    def test_without_judgement_uses_checks(self):
        out = rr.render_terminal(_recap(), {})
        assert "(kein Lagebild)" in out
        assert "🧹 Aufräumen: 1 Duplikate" in out
        assert "🔗" not in out

    def test_game_line(self):
        out = rr.render_terminal(_recap(game=True), JUDGEMENT)
        assert "🎮 Playtest playtest-menue (2026-12-20) · Build Win64" in out


class TestHtml:
    def test_sections_present(self):
        page = rr.render_html(_recap(), JUDGEMENT)
        assert page.startswith("<!DOCTYPE html>")
        for part in ("<title>Recap Proj &lt;b&gt;</title>", 'name="claude:search"',
                     'aria-label="Phasen-Schiene"', "<h2>Als Nächstes</h2>",
                     "Bugs offen (3)", "<h2>Bestand</h2>", "<h2>Verlauf</h2>",
                     "<summary>Entscheidungen</summary>", "<summary>Betrieb</summary>",
                     "<summary>Aufräumen (3)</summary>", "Zuletzt hier vor 2 Tagen",
                     "Geräte-Abnahme offen", "Teil 1a von 1a,1b"):
            assert part in page, part
        assert "{{" not in page

    def test_escaping(self):
        page = rr.render_html(_recap(), JUDGEMENT)
        assert "<script>" not in page.split("</style>", 1)[1]
        assert "Eintrag 0 &lt;script&gt;" in page
        assert "gut &amp; fertig" in page

    def test_game_rail_has_playtest_station(self):
        assert ">Playtest<" in rr.render_html(_recap(game=True), JUDGEMENT)
        assert ">Playtest<" not in rr.render_html(_recap(), JUDGEMENT)


class TestCli:
    def test_cli_writes_html_and_prints_terminal(self, tmp_path):
        (tmp_path / "r.json").write_text(json.dumps(_recap()), encoding="utf-8")
        (tmp_path / "j.json").write_text(json.dumps(JUDGEMENT), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, SCRIPT, "--recap", str(tmp_path / "r.json"),
             "--judgement", str(tmp_path / "j.json"), "--terminal",
             "--html", str(tmp_path / "out.html"), "--url", "https://x"],
            capture_output=True, text=True, timeout=10)
        assert r.returncode == 0, r.stderr
        assert r.stdout.startswith("━━ Recap · Proj")
        assert (tmp_path / "out.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")

    def test_cli_requires_output(self, tmp_path):
        (tmp_path / "r.json").write_text(json.dumps(_recap()), encoding="utf-8")
        r = subprocess.run([sys.executable, SCRIPT, "--recap", str(tmp_path / "r.json")],
                           capture_output=True, text=True, timeout=10)
        assert r.returncode == 1

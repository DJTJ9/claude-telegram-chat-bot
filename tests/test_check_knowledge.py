"""check_knowledge.py: Eintragsformat der Wissensdateien (Learnings-Fixes 1c)."""
import json
import os
import subprocess
import sys

HUB_DIR = os.environ.get("HUB_DIR", "")
SCRIPT = f"{HUB_DIR}/scripts/check_knowledge.py"


def _learning(title="Titel", erkenntnis="kurz", regel="Immer prüfen.", kontext="Lauf X",
              scope="projekt", tags="a, b"):
    lines = [f"## [2026-12-01] {title}", "- **Kategorie:** process",
             f"- **Erkenntnis:** {erkenntnis}"]
    if regel is not None:
        lines.append(f"- **Regel:** {regel}")
    lines += [f"- **Kontext:** {kontext}", f"- **Scope:** {scope}", f"- **Tags:** {tags}"]
    return "\n".join(lines) + "\n"


def _decision(title="Titel", grund="kurz", verworfen=None, outcome="offen"):
    lines = [f"## [2026-12-01] {title}", "- **Kategorie:** architecture", f"- **Grund:** {grund}"]
    if verworfen is not None:
        lines.append(f"- **Verworfen:** {verworfen}")
    lines += [f"- **Outcome:** {outcome}", "- **Tags:** a"]
    return "\n".join(lines) + "\n"


def _topic(tmp_path, slug="demo"):
    d = tmp_path / "topics" / slug
    d.mkdir(parents=True)
    return d


def _run(*args):
    r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=10)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None), r.stderr


def _words(n):
    return " ".join(["wort"] * n)


def test_clean_files_pass_and_report_bytes(tmp_path):
    d = _topic(tmp_path)
    (d / "LEARNINGS.md").write_text("# Learnings — Demo\n\n" + _learning(), encoding="utf-8")
    (d / "DECISIONS.md").write_text("# Decisions — Demo\n\n" + _decision(verworfen="B"),
                                    encoding="utf-8")
    rc, out, _ = _run("--all", "--hub-dir", str(tmp_path))
    assert rc == 0
    assert out["files"] == 2 and out["violations"] == []
    assert out["per_file"]["demo/LEARNINGS.md"] == (d / "LEARNINGS.md").stat().st_size
    assert out["bytes"] == sum(out["per_file"].values())


def test_word_limits_learnings(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    p.write_text("# Learnings — Demo\n\n" + _learning(erkenntnis=_words(60), regel=_words(30),
                                                    kontext=_words(25)), encoding="utf-8")
    assert _run("--file", str(p))[0] == 0
    p.write_text("# Learnings — Demo\n\n" + _learning(erkenntnis=_words(61), regel=_words(31),
                                                    kontext=_words(26)), encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    assert rc == 1
    joined = "\n".join(out["violations"])
    assert "Erkenntnis 61 Wörter (max 60)" in joined
    assert "Regel 31 Wörter (max 30)" in joined
    assert "Kontext 26 Wörter (max 25)" in joined
    assert all(v.startswith("demo/LEARNINGS.md: ## [2026-12-01] Titel") for v in out["violations"])


def test_continuation_lines_count_towards_field(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    entry = _learning(erkenntnis=_words(40)).replace("- **Regel:**", _words(30) + "\n- **Regel:**")
    p.write_text("# Learnings — Demo\n\n" + entry, encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    assert rc == 1 and "Erkenntnis 70 Wörter" in out["violations"][0]


def test_missing_rule_and_bad_scope(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    p.write_text("# Learnings — Demo\n\n" + _learning(regel=None, scope="global"), encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    joined = "\n".join(out["violations"])
    assert rc == 1
    assert "Feld Regel fehlt" in joined
    assert "Scope muss projekt oder workflow sein" in joined


def test_word_limits_decisions_and_optional_verworfen(tmp_path):
    d = _topic(tmp_path)
    p = d / "DECISIONS.md"
    p.write_text("# Decisions — Demo\n\n" + _decision(), encoding="utf-8")
    assert _run("--file", str(p))[0] == 0
    p.write_text("# Decisions — Demo\n\n" + _decision(grund=_words(61), verworfen=_words(31),
                                                    outcome=_words(31)), encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    joined = "\n".join(out["violations"])
    assert rc == 1
    assert "Grund 61 Wörter (max 60)" in joined
    assert "Verworfen 31 Wörter (max 30)" in joined
    assert "Outcome 31 Wörter (max 30)" in joined
    assert "Scope" not in joined


def test_tag_limit(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    p.write_text("# Learnings — Demo\n\n" + _learning(tags=", ".join(f"t{i}" for i in range(9))),
                 encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    assert rc == 1 and "9 Tags (max 8)" in out["violations"][0]


def test_file_byte_budget(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    p.write_text("# Learnings — Demo\n\n"
                 + "\n".join(_learning(title=f"T{i} " + "x" * 1300) for i in range(10)),
                 encoding="utf-8")
    rc, out, _ = _run("--file", str(p))
    assert rc == 1
    assert any("Bytes (max 12288)" in v for v in out["violations"])


def test_titles_in_archive(tmp_path):
    d = _topic(tmp_path)
    p = d / "LEARNINGS.md"
    p.write_text("# Learnings — Demo\n\n" + _learning(title="Alt") + "\n" + _learning(title="Neu"),
                 encoding="utf-8")
    (d / "LEARNINGS_ARCHIVE.md").write_text(
        "# Learnings Archive — Demo\n\n## [2026-12-01] Alt\n- **Erkenntnis:** lang\n",
        encoding="utf-8")
    assert _run("--file", str(p))[0] == 0
    rc, out, _ = _run("--file", str(p), "--titles-in-archive")
    assert rc == 1
    assert out["violations"] == ["demo/LEARNINGS.md: ## [2026-12-01] Neu — Titel fehlt im Archiv"]


def test_all_ignores_archives_and_other_files(tmp_path):
    d = _topic(tmp_path)
    (d / "LEARNINGS.md").write_text("# Learnings — Demo\n\n" + _learning(), encoding="utf-8")
    (d / "LEARNINGS_ARCHIVE.md").write_text("# Learnings Archive — Demo\n\n## [2026-01-01] Alt\n"
                                            + _words(500) + "\n", encoding="utf-8")
    (d / "TIMELINE.md").write_text("# Timeline\n", encoding="utf-8")
    rc, out, _ = _run("--all", "--hub-dir", str(tmp_path))
    assert rc == 0 and list(out["per_file"]) == ["demo/LEARNINGS.md"]


def test_missing_file_and_no_args_exit_1(tmp_path):
    rc, _, err = _run("--file", str(tmp_path / "LEARNINGS.md"))
    assert rc == 1 and "not found" in err
    rc, _, err = _run()
    assert rc == 1 and "--file oder --all" in err

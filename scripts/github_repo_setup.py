#!/usr/bin/env python3
"""Privates GitHub-Repo für ein Projekt anlegen (dev-/game-init).

--path gegeben: lokales Repo (git init falls nötig, Initial-Commit falls leer),
gh repo create --private --source --push. Hat das Repo schon origin → nichts anlegen,
nur Registry-Feld setzen. Ohne --path: leeres privates Repo anlegen.
Bricht ab, wenn Secret-Dateien (.env, Keystores, Keys) getrackt würden.
Schreibt die URL nach projects-registry.json (`repo`). Exit ≠ 0 = Warnung im Skill."""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from core.console import enable_safe_console

enable_safe_console()

SECRET_RE = re.compile(
    r"(^|/)(\.env(\.[^/]*)?|[^/]*\.(jks|keystore|pem|p12|key)|key\.properties|id_(rsa|ed25519)[^/]*)$"
)
SECRET_OK = {".env.example", ".env.sample", ".env.template"}


def secret_files(paths):
    return [p for p in paths if SECRET_RE.search(p) and Path(p).name not in SECRET_OK]


def run(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()}")
    return r


def write_repo_to_registry(slug, url, registry_path=None):
    if registry_path is None:
        registry_path = Path(os.environ.get("HUB_DIR", "")) / "projects-registry.json"
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    for e in data:
        if e.get("slug") == slug:
            e["repo"] = url
            break
    else:
        raise RuntimeError(f"slug {slug} nicht in {registry_path}")
    registry_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def setup(slug, path=None, owner=None, run=run):
    owner = owner or run(["gh", "api", "user", "-q", ".login"]).stdout.strip()
    full = f"{owner}/{slug}"
    if path is None:
        if run(["gh", "repo", "view", full], check=False).returncode != 0:
            run(["gh", "repo", "create", full, "--private"])
        return f"https://github.com/{full}"

    repo = Path(path)
    if not (repo / ".git").exists():
        run(["git", "init", "-b", "main"], cwd=repo)
    origin = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False)
    if origin.returncode == 0:
        return origin.stdout.strip()

    run(["git", "add", "-A"], cwd=repo)
    staged = run(["git", "ls-files", "--cached"], cwd=repo).stdout.split()
    bad = secret_files(staged)
    if bad:
        raise RuntimeError(f"Secret-Dateien getrackt, erst in .gitignore: {', '.join(bad)}")
    has_head = run(["git", "rev-parse", "--verify", "HEAD"], cwd=repo, check=False).returncode == 0
    if not has_head and staged:
        run(["git", "commit", "-m", f"chore({slug}): initial commit"], cwd=repo)
        has_head = True

    if run(["gh", "repo", "view", full], check=False).returncode == 0:
        run(["git", "remote", "add", "origin", f"https://github.com/{full}.git"], cwd=repo)
    else:
        cmd = ["gh", "repo", "create", full, "--private", "--source", str(repo), "--remote", "origin"]
        run(cmd + (["--push"] if has_head else []))
    return f"https://github.com/{full}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--path", help="lokales Projekt-Repo (optional)")
    ap.add_argument("--owner", help="GitHub-Owner (Default: eingeloggter gh-User)")
    a = ap.parse_args()
    try:
        url = setup(a.slug, a.path, a.owner)
        write_repo_to_registry(a.slug, url)
    except Exception as e:  # noqa: BLE001 — Skill behandelt Exit ≠ 0 als Warnung
        print(f"FEHLER: {e}", file=sys.stderr)
        sys.exit(1)
    print(url)


if __name__ == "__main__":
    main()

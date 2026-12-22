#!/usr/bin/env python3
"""Arbeitskopie eines Features anlegen/abräumen — ersetzt die Prosa-Schritte in implement/finish.

  dev_worktree.py setup   --slug S --feature-key K
  dev_worktree.py cleanup --slug S --feature-key K

Registry-Feld `isolation` (projects-registry.json):
  worktree  Worktree <repo>/.claude/worktrees/<S>-<K> auf Branch dev/<S>-<K>
            (Default, sobald der Registry-Pfad ein Git-Repo ist)
  branch    Branch dev/<S>-<K> im Haupt-Checkout, kein Worktree
  none      direkt im Haupt-Checkout (Default ohne Repo-Pfad)

Basis ist immer der LOKALE Stand des Haupt-Branches (main/master), nie origin.
setup ist idempotent, schreibt Worktree/Branch in die Feature-Datei und — mit
CLAUDE_CODE_SESSION_ID — in die Session-Datei. Ausgabe: JSON mit absolutem Pfad
und Brief-Vorspann für Subagenten. cleanup verlangt einen gemergten Branch.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
WORK_DIR = Path(os.environ.get("WORK_DIR") or PROJECT_DIR)

sys.path.insert(0, str(PROJECT_DIR))
from core.atomic_json import atomic_update  # noqa: E402


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        die(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def registry_entry(slug):
    hub = os.environ.get("HUB_DIR")
    if not hub:
        die("HUB_DIR not set")
    reg = json.loads((Path(hub) / "projects-registry.json").read_text(encoding="utf-8"))
    entry = next((e for e in reg if e.get("slug") == slug), None)
    if entry is None:
        die(f"slug '{slug}' not in registry")
    return entry


def resolve(slug):
    """(repo, isolation) — repo ist "" ohne Pfad auf dieser Maschine."""
    entry = registry_entry(slug)
    repo = entry.get("path_windows" if os.name == "nt" else "path") or ""
    is_repo = bool(repo) and git(repo, "rev-parse", "--git-dir", check=False).returncode == 0
    isolation = entry.get("isolation") or ("worktree" if is_repo else "none")
    if isolation not in ("worktree", "branch", "none"):
        die(f"unknown isolation '{isolation}' for {slug}")
    if isolation != "none" and not is_repo:
        die(f"isolation '{isolation}' needs a git repo, got '{repo}'")
    return repo, isolation


def main_branch(repo):
    """Lokaler Haupt-Branch: main, sonst master, sonst der ausgecheckte Branch."""
    for name in ("main", "master"):
        if git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{name}", check=False).returncode == 0:
            return name
    return git(repo, "symbolic-ref", "--short", "HEAD").stdout.strip()


def link_env(repo, target):
    """Gitignorte .env des Haupt-Checkouts im Worktree verfügbar machen."""
    src, dst = Path(repo) / ".env", Path(target) / ".env"
    if not src.exists() or dst.exists() or dst.is_symlink():
        return dst.is_symlink()
    if git(repo, "check-ignore", "-q", ".env", check=False).returncode != 0:
        return False
    try:
        os.symlink(src, dst)
    except OSError:  # Windows ohne Symlink-Recht
        shutil.copy2(src, dst)
    return True


def record(slug, key, path, branch, repo):
    """Feature-Datei + Session-Datei nachziehen; "" wenn ok, sonst Fehlertext."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if sid:
        def _mut(data):
            data.update({"worktree_path": path or None, "branch": branch or None,
                         "worktree_base_dir": repo if path else None})
        atomic_update(WORK_DIR / "dev_sessions" / f"{sid}.json", _mut)
    r = subprocess.run(
        [sys.executable, str(Path(os.environ["HUB_DIR"]) / "scripts" / "dev_context.py"),
         "--command", "feature-set", "--slug", slug, "--feature-key", key,
         "--set", f"Worktree={path}", "--set", f"Branch={branch}"],
        capture_output=True, text=True)
    return "" if r.returncode == 0 else r.stderr.strip()


def setup(slug, key):
    repo, isolation = resolve(slug)
    out = {"isolation": isolation, "repo": repo, "path": repo, "branch": "", "base": "",
           "env_linked": False}
    if isolation != "none":
        base, branch = main_branch(repo), f"dev/{slug}-{key}"
        exists = git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}",
                     check=False).returncode == 0
        out.update(branch=branch, base=base)
        if isolation == "branch":
            git(repo, "checkout", "-q", branch) if exists else \
                git(repo, "checkout", "-q", "-b", branch, base)
        else:
            wt = Path(repo) / ".claude" / "worktrees" / f"{slug}-{key}"
            if not (wt / ".git").exists():
                if exists:
                    git(repo, "worktree", "add", "-q", str(wt), branch)
                else:
                    git(repo, "worktree", "add", "-q", str(wt), "-b", branch, base)
            out.update(path=str(wt), env_linked=link_env(repo, wt))
        err = record(slug, key, out["path"] if isolation == "worktree" else "", branch, repo)
        if err:
            die(f"feature-set failed: {err}")
    if isolation == "worktree":
        out["brief"] = (
            f"Arbeite ausschließlich im Worktree {out['path']} (Branch {out['branch']}). "
            f"Alle Datei- und git-Pfade absolut darunter; nie im Haupt-Checkout {repo} "
            f"editieren oder committen. Kein EnterWorktree. Fehlt dort etwas, erst gegen den "
            f"lokalen Branch {out['base']} prüfen (git -C {repo} log -S), nicht gegen origin.")
    else:
        out["brief"] = f"Arbeite direkt im Checkout {repo or '(kein Repo auf dieser Maschine)'}" + \
            (f" auf Branch {out['branch']}." if out["branch"] else ".")
    print(json.dumps(out, ensure_ascii=False))


def cleanup(slug, key):
    repo, isolation = resolve(slug)
    if isolation == "none":
        print(json.dumps({"cleaned": False, "reason": "isolation none"}))
        return
    base, branch = main_branch(repo), f"dev/{slug}-{key}"
    wt = Path(repo) / ".claude" / "worktrees" / f"{slug}-{key}"
    if git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode == 0:
        if git(repo, "merge-base", "--is-ancestor", branch, base, check=False).returncode != 0:
            die(f"{branch} ist nicht in {base} gemergt — nichts entfernt")
        if isolation == "branch":
            git(repo, "checkout", "-q", base)
        if (wt / ".git").exists():
            env = wt / ".env"
            if env.is_symlink() or env.exists():
                env.unlink()
            git(repo, "worktree", "remove", str(wt))
        git(repo, "branch", "-d", branch)
    warn = record(slug, key, "", "", repo)
    if warn:
        print(f"WARN: feature-set: {warn}", file=sys.stderr)
    print(json.dumps({"cleaned": True, "branch": branch, "base": base}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["setup", "cleanup"])
    p.add_argument("--slug", required=True)
    p.add_argument("--feature-key", required=True)
    a = p.parse_args()
    (setup if a.action == "setup" else cleanup)(a.slug, a.feature_key)

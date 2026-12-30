"""Git integration for trusted projects. No implicit staging or publishing."""

import re
import subprocess
from pathlib import Path
from urllib.parse import quote

from .workspace import Problem, diff

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")


def github_slug(url):
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)(.+?)(?:\.git)?/?", url.strip())
    if match and SLUG.fullmatch(match[1]) and match[1].split("/")[1] not in {".", ".."}:
        return match[1]
    return None


def clone(slug, destination):
    if not github_slug("https://github.com/" + slug) or not SLUG.fullmatch(slug):
        raise Problem("Expected a GitHub owner/repository.")
    target = Path(destination)
    if target.exists():
        raise Problem("Choose a new directory for the clone.")
    subprocess.run(
        ["git", "clone", "--", "https://github.com/" + slug + ".git", str(target.resolve())],
        check=True,
    )
    return target


def git(root, *args):
    return (
        subprocess.run(
            [
                "git",
                "--no-optional-locks",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.quotePath=false",
                "-C",
                str(root),
                *args,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=8,
        )
        .stdout.decode(errors="replace")
        .rstrip("\n")
    )


def info(root, files):
    empty: dict[str, object] = {"branch": None, "url": None, "changes": [], "revision": None}
    try:
        if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
            return empty
        branch = (
            git(root, "rev-parse", "--abbrev-ref", "HEAD")
            if git_head(root)
            else git(root, "symbolic-ref", "--short", "HEAD")
        )
        try:
            slug = github_slug(git(root, "remote", "get-url", "origin"))
        except subprocess.CalledProcessError:
            slug = None
        raw = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "-uall")
        changes = [
            {"path": item[3:], "state": item[:2].strip()}
            for item in raw.split("\0")
            if item[3:] in files
        ]
        return {
            "branch": branch,
            "revision": git_head(root),
            "changes": changes,
            "url": "https://github.com/" + quote(slug, safe="/") if slug else None,
        }
    except (OSError, subprocess.SubprocessError):
        return empty


def git_head(root):
    try:
        return git(root, "rev-parse", "--verify", "HEAD")
    except subprocess.CalledProcessError:
        return None


def base_diff(root, name, current):
    try:
        spec = "HEAD:" + name
        size = int(git(root, "cat-file", "-s", spec))
        if size > 262144:
            raise Problem("Base file is too large to compare.")
        old = subprocess.run(
            ["git", "-C", str(root), "cat-file", "blob", spec],
            timeout=5,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ).stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        old = None
    return diff(name, old, current)

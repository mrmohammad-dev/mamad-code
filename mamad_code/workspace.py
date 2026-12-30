"""Text-only repository snapshots, change proposals and reversible writes."""

import ast
import difflib
import hashlib
import os
import re
import secrets
import stat
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pathspec import GitIgnoreSpec

MAX_FILE = 256 * 1024
MAX_FILES = 2400
MAX_TOTAL = 24 * 1024 * 1024
SKIP = {
    "node_modules",
    "vendor",
    "__pycache__",
    "dist",
    "target",
    "build",
    "venv",
    "env",
    "coverage",
    "__pypackages__",
}
SENSITIVE = re.compile(
    r"(^|[_.-])(secrets?|credentials?|passwords?|tokens?|private[-_]?key|id_rsa|id_ed25519)([_.-]|$)",
    re.I,
)
TEXT = {
    ".py",
    ".pyi",
    ".toml",
    ".cfg",
    ".ini",
    ".md",
    ".rst",
    ".txt",
    ".json",
    ".ipynb",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".vue",
    ".svelte",
    ".html",
    ".css",
    ".scss",
    ".xml",
    ".svg",
    ".yaml",
    ".yml",
    ".java",
    ".kt",
    ".swift",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".sql",
    ".sh",
    ".ps1",
    ".bat",
    ".dart",
    ".lua",
    ".r",
    ".ex",
    ".exs",
    ".graphql",
    ".proto",
    ".gradle",
    ".properties",
    ".dockerfile",
    ".csv",
}


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def validate(name: str):
    parts = name.split("/")
    if (
        not name
        or len(name) > 240
        or "\\" in name
        or any(ord(c) < 32 or c in ':*?"<>|' for c in name)
    ):
        raise Problem("Use a relative workspace path with forward slashes.")
    for part in parts:
        if (
            not part
            or part.startswith((".", "-"))
            or part.endswith((" ", "."))
            or part.lower() in SKIP
            or re.fullmatch(
                r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
                part.split(".")[0].rstrip(),
                re.I,
            )
            or SENSITIVE.search(part)
        ):
            raise Problem("Hidden, reserved or sensitive paths cannot be opened.")
    p = Path(name)
    if p.suffix.lower() not in TEXT and p.name.lower() not in {
        "makefile",
        "dockerfile",
        "license",
        "procfile",
        "gemfile",
    }:
        raise Problem("Unsupported file type.")
    return name


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest() if text is not None else None


def analyze(name, content):
    symbols = []
    errors = []
    if name.endswith((".py", ".pyi")):
        try:
            root = ast.parse(content)
            for node in ast.walk(root):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(
                        {
                            "line": node.lineno,
                            "kind": "class" if isinstance(node, ast.ClassDef) else "def",
                            "name": node.name,
                        }
                    )
        except (SyntaxError, ValueError, RecursionError) as e:
            errors = [
                {
                    "line": getattr(e, "lineno", 1) or 1,
                    "message": getattr(e, "msg", "Invalid Python source"),
                }
            ]
    return {"symbols": sorted(symbols, key=lambda s: s["line"])[:200], "errors": errors}


def diff(name, old, new):
    a = old.splitlines(keepends=True) if old is not None else []
    b = new.splitlines(keepends=True) if new is not None else []
    lines = difflib.unified_diff(
        a,
        b,
        fromfile="a/" + name if old is not None else "/dev/null",
        tofile="b/" + name if new is not None else "/dev/null",
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
    )


@dataclass
class Proposal:
    id: str
    summary: str
    before: dict[str, str | None]
    after: dict[str, str]
    context: dict[str, str]
    created: float

    def public(self):
        return {
            "id": self.id,
            "summary": self.summary,
            "changes": [
                {
                    "path": p,
                    "diff": diff(p, self.before[p], new),
                    "new": self.before[p] is None,
                    "errors": analyze(p, new)["errors"],
                }
                for p, new in self.after.items()
            ],
        }


class Workspace:
    """Only indexed regular files and reviewed new text files may be changed."""

    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        if (
            not self.root.is_dir()
            or self.root == self.root.parent
            or self.root == Path.home().resolve()
        ):
            raise Problem("Open a single project directory.")
        self.lock = threading.RLock()
        self.pending = {}
        self.last = None
        self.rules = {}
        self.index = {}
        self.truncated = False
        self.scan()

    def _checked(self, name):
        current = self.root
        for part in validate(name).split("/"):
            current = current / part
            if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
                raise Problem("Symbolic links cannot be opened.")
        if current.resolve() != current or not current.is_relative_to(self.root):
            raise Problem("Invalid file path.")
        return current

    def _read(self, name):
        path = self._checked(name)
        try:
            info = path.stat()
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
            raise Problem("Only small, regular text files are supported.")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE or b"\0" in raw:
            raise Problem("File is too large or binary.")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise Problem("Only UTF-8 files are supported.") from e

    def _ignored(self, name):
        parts = name.split("/")
        ignored = False
        for n in range(len(parts)):
            rule = self.rules.get("/".join(parts[:n]))
            if rule:
                decision = rule.check_file("/".join(parts[n:])).include
                if decision is not None:
                    ignored = decision
        return ignored

    def scan(self):
        with self.lock:
            self.rules = {}
            self.truncated = False
            result: dict[str, str] = {}
            total = 0
            visited = 0
            for directory, folders, files in os.walk(self.root, followlinks=False):
                base = Path(directory)
                rel = base.relative_to(self.root).as_posix()
                ignore = base / ".gitignore"
                if (
                    ignore.is_file()
                    and not ignore.is_symlink()
                    and ignore.stat().st_size <= MAX_FILE
                ):
                    try:
                        self.rules[rel if rel != "." else ""] = GitIgnoreSpec.from_lines(
                            ignore.read_text(errors="replace", encoding="utf-8").splitlines()
                        )
                    except (ValueError, re.error) as exc:
                        raise Problem("Invalid ignore rules in the project.") from exc
                allowed = []
                for folder in sorted(folders):
                    name = (base / folder).relative_to(self.root).as_posix()
                    try:
                        self._checked(name + "/index.py")
                        if not self._ignored(name + "/"):
                            allowed.append(folder)
                    except (Problem, OSError):
                        continue
                folders[:] = allowed
                visited += len(files) + len(folders)
                if visited > 40000:
                    self.truncated = True
                    break
                for file in sorted(files):
                    name = (base / file).relative_to(self.root).as_posix()
                    if self._ignored(name):
                        continue
                    try:
                        src = self._read(name)
                    except (Problem, OSError):
                        continue
                    if src is None:
                        continue
                    total += len(src.encode())
                    if len(result) >= MAX_FILES or total > MAX_TOTAL:
                        self.truncated = True
                        break
                    result[name] = src
                if self.truncated:
                    break
            self.index = result
            return result.copy()

    def read(self, name):
        with self.lock:
            if name not in self.index:
                raise Problem("File not in workspace. Refresh the explorer.", 404)
            text = self._read(name)
            if text is None:
                raise Problem("File no longer exists.", 404)
            return {"path": name, "text": text, "hash": fingerprint(text), **analyze(name, text)}

    def stage(self, summary, changes, base, context=None):
        with self.lock:
            if not 1 <= len(changes) <= 12:
                raise Problem("A proposal must include 1–12 files.")
            self.scan()
            old = {}
            new = {}
            checked = set()
            for name, text in changes.items():
                self._checked(name)
                if name.casefold() in checked or name not in base or self._ignored(name):
                    raise Problem("Duplicate or excluded path.")
                checked.add(name.casefold())
                current = self._read(name)
                if fingerprint(current) != base[name] or (
                    current is not None and name not in self.index
                ):
                    raise Problem(f"{name} changed. Refresh and review the current version.", 409)
                if not isinstance(text, str) or "\0" in text:
                    raise Problem("Proposed file must be text without null characters.")
                if (
                    current is not None
                    and "\r\n" in current
                    and "\n" not in current.replace("\r\n", "")
                ):
                    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
                if len(text.encode()) > MAX_FILE:
                    raise Problem(f"{name} exceeds 256 KiB with its on-disk line endings.")
                if current != text:
                    old[name] = current
                    new[name] = text
            if not old:
                raise Problem("No changes to review.")
            proposal = Proposal(
                secrets.token_hex(16), summary, old, new, context or {}, time.monotonic()
            )
            self._verify(proposal)
            if len(self.pending) >= 10:
                self.pending.pop(next(iter(self.pending)))
            self.pending[proposal.id] = proposal
            return proposal.public()

    def _verify(self, proposal):
        for name, value in proposal.context.items():
            if fingerprint(self.index.get(name)) != value:
                raise Problem(f"Context changed in {name}. Generate a fresh proposal.", 409)
        for name, expected in proposal.before.items():
            if self._ignored(name) or self._read(name) != expected:
                raise Problem(f"Conflict in {name}. No changes applied.", 409)

    def get(self, pid):
        item = self.pending.get(pid)
        if not item or time.monotonic() - item.created > 1800:
            raise Problem("Review expired. Generate a new proposal.", 404)
        return item

    def snapshot(self, pid=None):
        with self.lock:
            files = self.scan()
            if pid:
                proposal = self.get(pid)
                self._verify(proposal)
                files.update(proposal.after)
            if self.truncated:
                raise Problem("Workspace exceeds snapshot limits. Open a smaller project.")
            return files

    def _write(self, name, text, mode=None):
        path = self._checked(name)
        if text is None:
            path.unlink()
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(text.encode())
                f.flush()
                os.fsync(f.fileno())
            if mode is not None:
                tmp.chmod(mode)
            os.replace(tmp, self._checked(name))
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    def _commit(self, before: Mapping[str, str | None], after: Mapping[str, str | None]) -> None:
        done = []
        modes = {}
        created = []
        try:
            for name, text in after.items():
                path = self._checked(name)
                if self._read(name) != before[name]:
                    raise Problem(f"{name} changed during apply.", 409)
                modes[name] = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
                parent = path.parent
                while not parent.exists():
                    created.append(parent)
                    parent = parent.parent
                self._write(name, text, modes[name])
                done.append(name)
        except (OSError, Problem) as e:
            unresolved: list[str] = []
            for name in reversed(done):
                try:
                    # A different editor may have saved after our first write.
                    if self._read(name) != after[name]:
                        unresolved.append(name)
                        continue
                    self._write(name, before[name], modes[name])
                except (OSError, Problem):
                    unresolved.append(name)
            for folder in created:
                try:
                    folder.rmdir()
                except OSError:
                    pass
            if unresolved:
                raise Problem(
                    "Rollback incomplete. Review these files before retrying: "
                    + ", ".join(unresolved),
                    409,
                ) from e
            raise Problem("Write failed. Completed edits were rolled back.", 409) from e

    def apply(self, pid):
        with self.lock:
            proposal = self.get(pid)
            self.scan()
            self._verify(proposal)
            self._commit(proposal.before, proposal.after)
            self.pending.pop(pid)
            self.last = proposal
            self.scan()
            return list(proposal.after)

    def undo(self, pid):
        with self.lock:
            if not self.last or self.last.id != pid:
                raise Problem("Only the most recent change can be undone.", 409)
            item = self.last
            for name, expected in item.after.items():
                if self._read(name) != expected:
                    raise Problem(f"{name} has since changed. Undo cancelled.", 409)
            self._commit(item.after, item.before)
            self.last = None
            self.scan()
            return list(item.before)

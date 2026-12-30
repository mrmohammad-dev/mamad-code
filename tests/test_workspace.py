import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mamad_code.workspace import MAX_FILE, Problem, Workspace, analyze, fingerprint, validate


class WorkspaceTests(unittest.TestCase):
    def test_proposal_size_limit_counts_converted_crlf(self):
        original = "before\r\n"
        self.source.write_bytes(original.encode())
        with self.assertRaises(Problem):
            self.ws.stage(
                "large", {"app.py": "x\n" * (MAX_FILE // 2)}, {"app.py": fingerprint(original)}
            )
        self.assertEqual(self.source.read_bytes(), original.encode())

    def test_incomplete_rollback_preserves_external_edits(self):
        plan = self.plan()
        write = self.ws._write

        def interrupted(name, text, mode):
            if name == "pkg/api.py":
                self.source.write_text("external edit\n")
                raise OSError("second write failed")
            return write(name, text, mode)

        with (
            patch.object(self.ws, "_write", side_effect=interrupted),
            self.assertRaisesRegex(Problem, "app.py"),
        ):
            self.ws.apply(plan["id"])
        self.assertEqual(self.source.read_text(), "external edit\n")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "app.py"
        self.src = "VALUE = 1\n"
        self.source.write_bytes(self.src.encode())
        self.ws = Workspace(self.root)

    def plan(self):
        return self.ws.stage(
            "two files",
            {"app.py": "VALUE = 2\n", "pkg/api.py": "from app import VALUE\n"},
            {"app.py": fingerprint(self.src), "pkg/api.py": None},
        )

    def test_preview_apply_and_undo(self):
        self.source.chmod(0o754)
        p = self.plan()
        self.assertIn("+VALUE = 2", p["changes"][0]["diff"])
        self.assertEqual(self.ws.snapshot(p["id"])["pkg/api.py"], "from app import VALUE\n")
        self.assertEqual(self.source.read_text(), self.src)
        self.assertFalse((self.root / "pkg/api.py").exists())
        self.ws.apply(p["id"])
        self.assertEqual(self.source.read_text(), "VALUE = 2\n")
        if os.name != "nt":
            self.assertEqual(self.source.stat().st_mode & 0o777, 0o754)
        self.assertTrue((self.root / "pkg/api.py").is_file())
        with self.assertRaises(Problem):
            self.ws.apply(p["id"])
        self.ws.undo(p["id"])
        self.assertEqual(self.source.read_text(), self.src)
        self.assertFalse((self.root / "pkg/api.py").exists())

    def test_concurrent_change_blocks_apply(self):
        p = self.plan()
        self.source.write_text("# saved elsewhere")
        for method in (self.ws.apply, self.ws.snapshot):
            with self.assertRaises(Problem) as e:
                method(p["id"])
            self.assertEqual(e.exception.status, 409)
        self.assertEqual(self.source.read_text(), "# saved elsewhere")
        self.assertFalse((self.root / "pkg/api.py").exists())

    def test_new_path_cannot_replace_existing_file(self):
        with self.assertRaises(Problem):
            self.ws.stage("overwrite", {"app.py": "!"}, {"app.py": None})
        p = self.plan()
        (self.root / "pkg").mkdir()
        (self.root / "pkg/api.py").write_text("mine")
        with self.assertRaises(Problem):
            self.ws.apply(p["id"])
        self.assertEqual(self.source.read_text(), self.src)

    def test_undo_refuses_to_overwrite_later_edits(self):
        p = self.plan()
        self.ws.apply(p["id"])
        self.source.write_text("changed")
        with self.assertRaises(Problem):
            self.ws.undo(p["id"])
        self.assertTrue((self.root / "pkg/api.py").exists())

    def test_rollback_after_second_write_fails(self):
        p = self.plan()
        original = os.replace

        def fail(src, dst):
            if Path(dst).name == "api.py":
                raise OSError("test I/O failure")
            original(src, dst)

        with patch("mamad_code.workspace.os.replace", side_effect=fail), self.assertRaises(Problem):
            self.ws.apply(p["id"])
        self.assertEqual(self.source.read_text(), self.src)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_crlf_survives_apply_undo(self):
        raw = "سلام\r\nchange me\r\n".encode()
        self.source.write_bytes(raw)
        p = self.ws.stage(
            "edit", {"app.py": "سلام\nchanged\n"}, {"app.py": fingerprint(raw.decode())}
        )
        self.ws.apply(p["id"])
        self.assertEqual(self.source.read_bytes(), raw.replace(b"change me", b"changed"))
        self.ws.undo(p["id"])
        self.assertEqual(self.source.read_bytes(), raw)

    def test_ignored_files_and_nested_rules(self):
        (self.root / ".gitignore").write_text("*.log.py\nignored/\n")
        (self.root / "test.log.py").touch()
        (self.root / "sub").mkdir()
        (self.root / "sub/.gitignore").write_text("one.py\n")
        (self.root / "sub/one.py").touch()
        (self.root / "sub/two.py").touch()
        (self.root / "binary.py").write_bytes(b"x\x00y")
        (self.root / "long.py").write_bytes(b"a" * (MAX_FILE + 1))
        (self.root / "config.secret.json").touch()
        self.assertEqual(set(self.ws.scan()), {"app.py", "sub/two.py"})
        for path in ["ignored/new.py", "sub/one.py", "another.log.py"]:
            with self.assertRaises(Problem):
                self.ws.stage("invalid", {path: "x"}, {path: None})

    def test_ineligible_names(self):
        for name in [
            "../x.py",
            "/tmp/x.py",
            "x/../../a.py",
            "a//b.py",
            ".git/config",
            "x/.env",
            "node_modules/x.js",
            "private.key",
            "cert.pem",
            "credentials.json",
            "id_rsa.txt",
            "bad\nname.js",
            "a\\b.py",
            "C:/file.py",
            ".config/test.py",
            "data.sqlite",
            "CON.py",
        ]:
            with self.subTest(name=name), self.assertRaises(Problem):
                validate(name)

    @unittest.skipIf(os.name == "nt", "Needs local symlink permission")
    def test_link_substitution(self):
        p = self.plan()
        with tempfile.TemporaryDirectory() as external:
            (self.root / "pkg").symlink_to(external, target_is_directory=True)
            with self.assertRaises(Problem):
                self.ws.apply(p["id"])
            self.assertEqual(list(Path(external).iterdir()), [])
            (self.root / "else.py").symlink_to(self.source)
            self.assertNotIn("else.py", self.ws.scan())
            os.link(self.source, self.root / "hard.py")
            self.assertNotIn("hard.py", self.ws.scan())

    def test_noop_and_expiry(self):
        with self.assertRaises(Problem):
            self.ws.stage("same", {"app.py": self.src}, {"app.py": fingerprint(self.src)})
        p = self.plan()
        self.ws.get(p["id"]).created -= 1900
        with self.assertRaises(Problem):
            self.ws.apply(p["id"])

    def test_outline(self):
        self.assertEqual(
            analyze("a.py", "class C:\n def hello(self): pass")["symbols"][1]["name"], "hello"
        )
        self.assertEqual(analyze("a.py", "if :")["errors"][0]["line"], 1)

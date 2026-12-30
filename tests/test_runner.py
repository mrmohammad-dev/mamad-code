import asyncio
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from mamad_code.__main__ import copy_demo
from mamad_code.repository import base_diff, github_slug, info
from mamad_code.runner import IMAGE, archive, command, run_tests
from mamad_code.workspace import Problem, Workspace


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = copy_demo(Path(tmp.name) / "demo")

    def test_example_does_not_replace_project(self):
        with self.assertRaises(Problem):
            copy_demo(self.root)

    def test_github_origin(self):
        self.assertEqual(github_slug("git@github.com:someone/example.git"), "someone/example")
        self.assertEqual(github_slug("https://github.com/owner/example"), "owner/example")
        self.assertIsNone(github_slug("https://other.invalid/example"))
        self.assertIsNone(github_slug("https://github.com/user/repo/extra"))

    def test_git_state_and_diff(self):
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=True)

        git("init", "-b", "main")
        git("remote", "add", "origin", "https://github.com/owner/example.git")
        git("add", "README.md")
        git(
            "-c",
            "user.name=Local Test",
            "-c",
            "user.email=test@localhost",
            "commit",
            "-m",
            "fixture",
        )
        (self.root / "README.md").write_text("updated")
        repo = info(self.root, Workspace(self.root).index)
        self.assertEqual(repo["branch"], "main")
        self.assertEqual(repo["url"], "https://github.com/owner/example")
        self.assertIn({"path": "README.md", "state": "M"}, repo["changes"])
        self.assertIn("+updated", base_diff(self.root, "README.md", "updated"))

    def test_snapshot_and_container_flags(self):
        (self.root / ".env").write_text("hidden")
        data = archive(Workspace(self.root).snapshot())
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            self.assertNotIn(".env", tar.getnames())
            self.assertIn("tests/test_shipping.py", tar.getnames())
        cmd = command("example")
        for expected in [
            IMAGE,
            "--read-only",
            "--network=none",
            "--cap-drop=ALL",
            "--user=65534:65534",
            "--pull=never",
        ]:
            self.assertIn(expected, cmd)
        self.assertNotIn("--volume", cmd)

    @unittest.skipUnless(os.getenv("MAMAD_TEST_DOCKER") == "1", "requires a local Docker image")
    def test_actual_docker_run(self):
        snap = Workspace(self.root).snapshot()
        self.assertFalse(asyncio.run(run_tests(snap))["ok"])
        name = "parcel/shipping.py"
        snap[name] = snap[name].replace("> FREE_SHIPPING", ">= FREE_SHIPPING")
        result = asyncio.run(run_tests(snap))
        self.assertTrue(result["ok"], result["output"])
        self.assertIn("Ran 5 tests", result["output"])

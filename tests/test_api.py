import json
import re
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from mamad_code.models import Engine, Task, parse_changes, prepare
from mamad_code.server import create_app
from mamad_code.workspace import Problem

MODEL = "test-coder"
TASK = {"mode": "edit", "prompt": "Return two instead of one", "files": ["a.py"], "model": MODEL}
OLD = "def f():\n    return 1\n"
EDIT = {"path": "a.py", "find": "return 1", "replace": "return 2"}


def answer(*items):
    return json.dumps({"summary": "change", "edits": items})


class MockEngine:
    def __init__(self):
        self.payload = None
        self.mode = "ok"

    def __call__(self, r):
        if self.mode == "offline":
            raise httpx.ConnectError("unavailable")
        if r.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": MODEL},
                        {"name": "x:cloud"},
                        {"name": "r", "remote_host": "remote"},
                    ]
                },
            )
        if r.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": MODEL}]})
        self.payload = json.loads(r.content)
        assert r.url.path == "/v1/chat/completions"
        if self.mode == "bad":
            return httpx.Response(400)
        text = answer(EDIT, {"path": "b.py", "find": "", "replace": "from a import f\n"})
        if "response_format" not in self.payload:
            text = "سلام"
        data = "".join(
            "data: " + json.dumps({"choices": [{"delta": {"content": s}}]}) + "\n\n"
            for s in [text[:2], text[2:]]
        )
        if self.mode != "broken":
            data += "data: [DONE]\n\n"
        return httpx.Response(200, text=data)


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "a.py").write_text(OLD)
        (self.root / "ignore.py").write_text("private_message")
        self.mock = MockEngine()
        self.engine = Engine("ollama", transport=httpx.MockTransport(self.mock))
        self.app = create_app(self.root, self.engine)
        self.client = self.enterContext(TestClient(self.app, base_url="http://127.0.0.1:8765"))
        self.token = re.search(r'name="session" content="([\w-]+)"', self.client.get("/").text)[1]
        self.client.headers["X-Mamad-Session"] = self.token

    def stream(self, **params):
        response = self.client.post("/api/assistant", json=TASK | params)
        self.assertEqual(response.status_code, 200, response.text)
        return [json.loads(s) for s in response.text.splitlines()]

    def test_request_boundaries(self):
        c = self.client
        self.assertEqual(
            c.get("/api/workspace", headers={"X-Mamad-Session": "other"}).status_code, 403
        )
        self.assertEqual(
            c.get("/api/workspace", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403
        )
        self.assertEqual(c.get("/", headers={"Host": "other.invalid"}).status_code, 400)
        self.assertIn("frame-ancestors 'none'", c.get("/").headers["content-security-policy"])
        self.assertEqual(c.get("/static/app.js").status_code, 200)
        self.assertEqual(c.get("/api/file", params={"path": "../x.py"}).status_code, 404)

    def test_workspace_and_search(self):
        c = self.client
        self.assertEqual(len(c.get("/api/workspace").json()["files"]), 2)
        self.assertEqual(c.get("/api/search?q=return").json()[0]["line"], 2)
        self.assertEqual(c.get("/api/file?path=a.py").json()["symbols"][0]["name"], "f")
        bad = c.post("/api/analyze", json={"path": "a.py", "text": "def !"})
        self.assertTrue(bad.json()["errors"])

    def test_models(self):
        self.assertEqual(self.client.get("/api/models").json()["models"], [MODEL])

    def test_limit_applies_to_filename_only_matches(self):
        for i in range(110):
            (self.root / f"empty_{i}.py").touch()
        self.client.get("/api/workspace")
        hits = self.client.get("/api/search?q=empty_").json()
        self.assertEqual(len(hits), 100)
        self.mock.mode = "offline"
        self.assertIsNotNone(self.client.get("/api/models").json()["error"])
        self.assertEqual(self.client.post("/api/assistant", json=TASK).status_code, 503)

    def test_chat_selective_context(self):
        parts = self.stream(mode="ask")
        self.assertEqual("".join(p.get("text", "") for p in parts), "سلام")
        self.assertIn(OLD, self.mock.payload["messages"][-1]["content"])
        self.assertNotIn("private_message", json.dumps(self.mock.payload))
        self.assertFalse(self.app.state.workspace.pending)

    def test_two_files_and_undo(self):
        c = self.client
        parts = self.stream()
        self.assertEqual(parts[-1], {"done": True})
        proposal = parts[-2]["proposal"]
        self.assertEqual(len(proposal["changes"]), 2)
        self.assertIn("response_format", self.mock.payload)
        self.assertEqual((self.root / "a.py").read_text(), OLD)
        self.assertFalse((self.root / "b.py").exists())
        pid = proposal["id"]
        self.assertEqual(c.post(f"/api/proposals/{pid}/apply").status_code, 200)
        self.assertIn("return 2", (self.root / "a.py").read_text())
        self.assertTrue((self.root / "b.py").exists())
        self.assertEqual(c.post("/api/undo/" + pid).status_code, 200)
        self.assertFalse((self.root / "b.py").exists())

    def test_proposal_discard(self):
        c = self.client
        base = c.get("/api/file?path=a.py").json()["hash"]
        p = c.post("/api/proposals", json={"path": "a.py", "text": "other", "base": base}).json()
        url = "/api/proposals/" + p["id"]
        self.assertEqual(c.delete(url).status_code, 200)
        self.assertEqual(c.post(url + "/apply").status_code, 404)
        self.assertEqual((self.root / "a.py").read_text(), OLD)

    def test_stale_context(self):
        c = self.client
        self.assertEqual(
            c.post("/api/assistant", json=TASK | {"versions": {"a.py": "old"}}).status_code, 409
        )
        parts = self.stream(files=["a.py", "ignore.py"])
        pid = parts[-2]["proposal"]["id"]
        (self.root / "ignore.py").write_text("changed")
        self.assertEqual(c.post(f"/api/proposals/{pid}/apply").status_code, 409)
        self.assertEqual((self.root / "a.py").read_text(), OLD)

    def test_interrupted_stream(self):
        for mode in ("broken", "bad"):
            self.mock.mode = mode
            self.assertIn("error", self.stream()[-1])
            self.assertFalse(self.engine.busy)
            self.assertFalse(self.app.state.workspace.pending)

    def test_validate_prompt_and_model(self):
        c = self.client
        for changes, code in [
            ({"files": ["missing.py"]}, 409),
            ({"prompt": " "}, 422),
            ({"model": "tag:cloud"}, 404),
            ({"mode": "shell"}, 422),
        ]:
            self.assertEqual(c.post("/api/assistant", json=TASK | changes).status_code, code)

    def test_fix_uses_output(self):
        self.stream(mode="fix", output="test_1 failed")
        self.assertIn("test_1 failed", self.mock.payload["messages"][-1]["content"])
        self.stream(mode="ask", output="test_1 failed")
        self.assertNotIn("test_1 failed", self.mock.payload["messages"][-1]["content"])


class ProtocolTests(unittest.TestCase):
    def test_invalid_edits(self):
        for txt in [
            "not-json",
            answer(),
            answer(EDIT, EDIT),
            answer(EDIT | {"find": " "}),
            answer(EDIT | {"find": "x"}),
            answer(EDIT | {"find": ""}),
            answer(EDIT | {"path": "other.py"}),
            answer(EDIT | {"path": "../other.py"}),
            answer(EDIT | {"cmd": "echo hi"}),
        ]:
            with self.assertRaises(Problem):
                parse_changes(txt, {"a.py": OLD}, "edit")

    def test_distinct_edits_use_original_offsets(self):
        data = answer(EDIT, EDIT | {"find": "def f()", "replace": "def longer_name()"})
        self.assertEqual(
            parse_changes(data, {"a.py": OLD}, "edit")[1]["a.py"],
            "def longer_name():\n    return 2\n",
        )

    def test_fix_cannot_edit_tests(self):
        for p in ["tests/app.py", "test_calc.py", "src/calc_test.py", "src/unit.test.ts"]:
            with self.assertRaises(Problem):
                parse_changes(answer(EDIT | {"path": p}), {p: OLD}, "fix")

    def test_local_engines_only(self):
        for url in [
            "https://example.com",
            "http://127.0.0.1@invalid.test",
            "http://localhost:9000/v1",
        ]:
            with self.assertRaises(Problem):
                Engine("ollama", url=url)

    def test_context_limit(self):
        with self.assertRaises(Problem):
            prepare(Task(**TASK), {"a.py": "x" * 16001})

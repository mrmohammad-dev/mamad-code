"""Loopback-only UI API. Model output never grants write or command access."""

import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__, repository
from .models import Engine, Task, prepare, related, stage_output
from .runner import run_tests
from .workspace import MAX_FILE, Problem, Workspace, analyze

STATIC = Path(__file__).with_name("static")


class EventStream(StreamingResponse):
    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            close = getattr(self.body_iterator, "aclose", None)
            if close is not None:
                await close()


class Manual(BaseModel):
    path: str = Field(max_length=240)
    text: str = Field(max_length=MAX_FILE)
    base: str | None = Field(default=None, max_length=64)


class TestRun(BaseModel):
    proposal_id: str | None = None


def event(**obj):
    return json.dumps(obj, ensure_ascii=False) + "\n"


def create_app(root, engine=None):
    ws = Workspace(root)
    ai = engine or Engine()
    token = secrets.token_urlsafe(32)
    test_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        yield
        await ai.client.aclose()

    app = FastAPI(
        title="Mamad Code",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.workspace = ws
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"], www_redirect=False
    )

    def verify(request: Request):
        if request.headers.get("sec-fetch-site", "same-origin") not in {
            "same-origin",
            "none",
        } or not secrets.compare_digest(
            request.headers.get("x-mamad-session", "").encode(), token.encode()
        ):
            raise Problem("Invalid session. Reload the workbench.", 403)

    router = APIRouter(prefix="/api", dependencies=[Depends(verify)])

    @app.exception_handler(Problem)
    async def problem(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.exception_handler(OSError)
    async def io_error(request, exc):
        return JSONResponse(
            {"detail": "Could not access a project file or local tool. Check permissions."},
            status_code=409,
        )

    @app.get("/")
    def index():
        content = (STATIC / "index.html").read_text(encoding="utf-8").replace("__SESSION__", token)
        return HTMLResponse(
            content,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
            },
        )

    @router.get("/workspace")
    def tree():
        files = ws.scan()
        return {
            "name": ws.root.name,
            "files": [{"path": p, "size": len(text)} for p, text in files.items()],
            "truncated": ws.truncated,
            "undo": ws.last.id if ws.last else None,
            "git": repository.info(ws.root, files),
            "version": __version__,
        }

    @router.get("/file")
    def read(path: str):
        with ws.lock:
            return {**ws.read(path), "related": related(ws.index, path)}

    @router.get("/diff")
    def working_diff(path: str):
        return {"diff": repository.base_diff(ws.root, path, ws.read(path)["text"])}

    @router.post("/analyze")
    def lint(body: Manual):
        return analyze(body.path, body.text)

    @router.get("/search")
    def search(q: str):
        hits: list[dict[str, str | int]] = []
        if not q.strip() or len(q) > 180:
            return hits
        key = q.lower()
        with ws.lock:
            for path, text in ws.index.items():
                if key in path.lower():
                    hits.append({"path": path, "line": 1, "text": ""})
                    if len(hits) >= 100:
                        return hits
                for n, line in enumerate(text.splitlines(), 1):
                    pos = line.lower().find(key)
                    if pos >= 0:
                        hits.append(
                            {
                                "path": path,
                                "line": n,
                                "text": line[max(0, pos - 45) : pos + 120].strip(),
                            }
                        )
                    if len(hits) >= 100:
                        return hits[:100]
        return hits

    @router.post("/proposals")
    def manual(body: Manual):
        return ws.stage("Editor changes", {body.path: body.text}, {body.path: body.base})

    @router.post("/proposals/{pid}/apply")
    def apply(pid: str):
        return {"paths": ws.apply(pid)}

    @router.delete("/proposals/{pid}")
    def discard(pid: str):
        with ws.lock:
            ws.pending.pop(pid, None)
        return {"ok": True}

    @router.post("/undo/{pid}")
    def undo(pid: str):
        return {"paths": ws.undo(pid)}

    @router.post("/tests")
    async def tests(body: TestRun):
        if test_lock.locked():
            raise Problem("Tests are already running.", 409)
        async with test_lock:
            files = await asyncio.to_thread(ws.snapshot, body.proposal_id)
            return await run_tests(files)

    @router.get("/models")
    async def models():
        try:
            available = await ai.inventory()
            error = None
        except Problem as exc:
            available = []
            error = str(exc)
        return {"provider": ai.provider, "models": available, "error": error}

    @router.post("/assistant")
    async def assistant(body: Task):
        if body.model not in await ai.inventory():
            raise Problem("Select an installed model.", 404)
        index = await asyncio.to_thread(ws.scan)
        messages, source = prepare(body, index)
        if ai.busy:
            raise Problem("A model request is running.", 409)

        async def generate():
            if ai.busy:
                yield event(error="A model request is running.")
                return
            ai.busy = True
            try:
                text = ""
                async for piece in ai.run(body, messages):
                    text += piece
                    if len(text) > 80000:
                        raise Problem("Output too large.")
                    if body.mode == "ask":
                        yield event(text=piece)
                    elif len(text) // 64 != (len(text) - len(piece)) // 64:
                        yield event(progress=len(text))
                if not text.strip():
                    raise Problem("The model returned an empty answer.")
                if body.mode != "ask":
                    proposal = await asyncio.to_thread(stage_output, ws, text, source, body.mode)
                    yield event(proposal=proposal)
                yield event(done=True)
            except Problem as exc:
                yield event(error=str(exc))
            except OSError:
                yield event(error="Could not read the proposal targets.")
            finally:
                ai.busy = False

        return EventStream(
            generate(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
        )

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC))
    return app

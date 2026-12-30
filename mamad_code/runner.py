"""Run a bounded snapshot in a disposable, offline Python container."""

import asyncio
import io
import secrets
import shutil
import tarfile
import time

from .workspace import Problem

IMAGE = "python:3.12-slim"
MAX_OUTPUT = 64000
BOOTSTRAP = """
import sys,tarfile,os
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as snapshot:
    snapshot.extractall('/work',filter='data')
root='tests' if os.path.isdir('tests') else '.'
os.execv(sys.executable,[sys.executable,'-B','-m','unittest','discover','-v','-s',root])
"""


def archive(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, content in files.items():
            raw = content.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(raw)
            entry.mode = 0o600
            tar.addfile(entry, io.BytesIO(raw))
    return stream.getvalue()


def command(name):
    return [
        "docker",
        "run",
        "--rm",
        "-i",
        "--name",
        name,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--memory=256m",
        "--memory-swap=256m",
        "--cpus=1",
        "--ulimit",
        "nofile=256:256",
        "--ulimit",
        "fsize=8388608:8388608",
        "--tmpfs",
        "/work:rw,nosuid,nodev,noexec,size=64m,mode=1777",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777",
        "--user=65534:65534",
        "--workdir=/work",
        IMAGE,
        "python",
        "-I",
        "-c",
        BOOTSTRAP,
    ]


async def run_tests(files, timeout=35):
    if not shutil.which("docker"):
        raise Problem("Docker is required. Install Docker and pull " + IMAGE + ".", 503)
    if not any(path.split("/")[-1].startswith("test") and path.endswith(".py") for path in files):
        raise Problem("No test*.py files found. This runner uses Python unittest.")
    payload = await asyncio.to_thread(archive, files)
    name = "mamad-test-" + secrets.token_hex(8)
    start = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *command(name),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    result = bytearray()
    truncated = False
    timed_out = False

    async def send() -> None:
        assert proc.stdin is not None  # Created with PIPE above.
        try:
            proc.stdin.write(payload)
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()

    async def receive() -> None:
        nonlocal truncated
        assert proc.stdout is not None
        while chunk := await proc.stdout.read(8192):
            space = MAX_OUTPUT - len(result)
            if len(chunk) > space:
                truncated = True
            result.extend(chunk[:space])
        await proc.wait()

    try:
        async with asyncio.timeout(timeout):
            await asyncio.gather(send(), receive())
    except TimeoutError:
        timed_out = True
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.communicate()
            cleanup = await asyncio.create_subprocess_exec(
                "docker",
                "rm",
                "-f",
                name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(cleanup.wait(), timeout=8)
            except TimeoutError:
                cleanup.kill()
                await cleanup.wait()
    if timed_out:
        raise Problem(f"Test container timed out after {timeout} seconds.", 408)
    if proc.returncode in (125, 126, 127) or b"Cannot connect to the Docker daemon" in result:
        raise Problem(
            "Docker could not start the test container. Start Docker and run docker pull "
            + IMAGE
            + ".",
            503,
        )
    output = result.decode(errors="replace")
    if truncated:
        output += "\n[output truncated]"
    ran = "Ran 0 tests" not in output and "Ran " in output
    return {
        "ok": proc.returncode == 0 and ran,
        "code": proc.returncode,
        "output": output,
        "elapsed": round(time.monotonic() - start, 2),
        "image": IMAGE,
    }

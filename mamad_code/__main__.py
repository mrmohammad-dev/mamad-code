"""The CLI binds only to IPv4 loopback; a project path is mandatory."""

import argparse
import shutil
import subprocess
from pathlib import Path

import uvicorn

from . import __version__
from .models import ENDPOINTS, Engine
from .repository import clone
from .server import create_app
from .workspace import Problem


def copy_demo(target):
    if target.exists():
        raise Problem(
            "The demo target already exists. Open that folder without --demo, or use a new path."
        )
    shutil.copytree(
        Path(__file__).with_name("example"),
        target,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return target


def main():
    parser = argparse.ArgumentParser(description="Review local AI code edits in a browser.")
    parser.add_argument(
        "project", nargs="?", type=Path, help="Existing project, or a new demo or clone destination"
    )
    parser.add_argument("--version", action="version", version=__version__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help="Copy the bundled shipping project")
    group.add_argument("--clone", metavar="OWNER/REPO", help="Clone a trusted GitHub project")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--provider", choices=list(ENDPOINTS))
    parser.add_argument("--url", help="Local engine HTTP origin, without /v1")
    args = parser.parse_args()
    root = args.project
    try:
        if args.demo:
            root = copy_demo(root or Path("parcel-demo"))
        if args.clone:
            root = clone(args.clone, root or Path(args.clone.split("/")[-1]))
        if root is None or not root.is_dir():
            parser.error("Pass a project folder or use --demo.")
        app = create_app(root, Engine(args.provider, args.url))
    except (Problem, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(
        f"\n  Mamad Code {__version__}   |   http://127.0.0.1:{args.port}   |   {root.name}\n",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()

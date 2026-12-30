"""Bootstrap a private virtual environment and open a project or a reusable demo."""

import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    if sys.version_info < (3, 11):  # noqa: UP036
        raise SystemExit("Install Python 3.11 or newer.")
    if not PYTHON.is_file():
        print("Creating .venv for Mamad Code...", flush=True)
        venv.create(ENV, with_pip=True)
    manifest = (ROOT / "pyproject.toml").read_bytes()
    marker = ENV / ".mamad-code-installed"
    if not marker.is_file() or marker.read_bytes() != manifest:
        subprocess.run([str(PYTHON), "-m", "pip", "install", str(ROOT)], check=True)
        marker.write_bytes(manifest)
    args = sys.argv[1:]
    if not args:
        demo = ROOT / "parcel-demo"
        args = [str(demo)] if demo.exists() else ["--demo", str(demo)]
    return subprocess.call([str(PYTHON), "-m", "mamad_code", *args])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass

# Mamad Code

Local coding workbench for Python and web projects.

[![Test](https://github.com/mrmohammad-dev/mamad-code/actions/workflows/test.yml/badge.svg)](https://github.com/mrmohammad-dev/mamad-code/actions/workflows/test.yml)
[راهنمای فارسی](docs/FA.md) · [Try the demo](#quick-start) · [Connect a model](#local-models)

Open a project, select the files a local model can see, and review its changes in a browser. Run the proposed version in a temporary Python container before deciding whether to write the files. No paid inference API is required.

![Mamad Code workspace with Python source, symbols and a local Qwen Coder model](docs/studio.png)

## Quick start

Install Python 3.11 or newer. From a terminal, run the following commands. Windows users can also unpack the repository and double-click **Mamad Code.bat**.

```sh
git clone https://github.com/mrmohammad-dev/mamad-code.git
cd mamad-code
python start.py
```

Open **[127.0.0.1:8765](http://127.0.0.1:8765)**. The launcher installs dependencies in `.venv` and creates a reusable `parcel-demo` folder. Choose **فا** for Persian. To open another trusted repository, run `python start.py /path/to/project`. Stop the server with Ctrl+C.

The editor works without a model. Install a [local model](#local-models) for the assistant and Docker for **Run tests**. The first download of dependencies, weights and container images requires network access. The editor bundle and fonts are included.

### Try a real fix

1. Start Docker and run `docker pull python:3.12-slim` once.
2. Open `parcel/shipping.py` in the demo. Click **Run tests**. One of five tests intentionally fails. A $50 order should ship for free.
3. Choose **Ask for a fix** and send the prompt. The selected file and test output go to the local model. Alternatively, change `> FREE_SHIPPING` to `>= FREE_SHIPPING` yourself and press Ctrl+S or Cmd+S.
4. Open **Review changes** and inspect the actual diff. **Test preview** runs a copy with the proposed changes. Nothing in the working tree is modified by this test.
5. Choose **Apply changes**, download a patch, or discard the proposal. **Undo last apply** can restore the most recent batch if those files are still unchanged.

![A real Qwen Coder proposal and passing Docker preview](docs/review.png)

## Local models

| Provider | Launch option | Default address |
| --- | --- | --- |
| [Ollama](https://ollama.com/download) | `--provider ollama` | `http://127.0.0.1:11434` |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | `--provider llama.cpp` | `http://127.0.0.1:8090` |
| [Mamad AI](https://github.com/mrmohammad-dev/mamad-ai) | `--provider mamad-ai` | `http://127.0.0.1:3000` |

For Ollama, start the app and run `ollama pull qwen2.5-coder:1.5b`. Use the model picker to refresh the list. Choose a recent server and a chat model with structured output support. For local-only Ollama, set `OLLAMA_NO_CLOUD=1` on the daemon.

For a GGUF, run a local server first. One example using [Qwen2.5 Coder 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) is shown below. In another terminal, launch the editor with `python start.py parcel-demo --provider llama.cpp`.

```sh
llama-server -m path/to/coder.gguf --host 127.0.0.1 --port 8090 -c 8192
```

For Mamad AI, generate a key in its dashboard, set the `MAMAD_KEY` environment variable in the terminal running Mamad Code and use `--provider mamad-ai`. Mamad AI uses prompt-based JSON generation. Smaller models may produce invalid edits. Rejected proposals leave files unchanged.

Provider and address can also be set via `MAMAD_CODE_PROVIDER` and `MAMAD_CODE_URL`. The optional `--url` override takes an HTTP loopback origin without `/v1`. Inference quality and speed depend on the chosen model and hardware. No weights or runtime binaries ship with this repository.

## Working with a project

- **CodeMirror 6** provides tabs, syntax highlighting for Python, JavaScript, TypeScript, Markdown, HTML, CSS and JSON, search, folding and key bindings. Python outlines and parse errors come from the standard library AST.
- **Ask** streams an explanation. **Edit** requests one or more exact replacements or new files. **Fix** includes the latest test output and blocks edits to common test paths. No model command is executed by the editor.
- **Context** starts with the active file. Pin related files with the paperclip. Up to eight files and 16,000 source characters fit in a request. The last two conversation turns may be included. Start a new conversation to clear history. Large contexts may exceed a model's token budget.
- **Review** checks exact unique matches and overlapping spans. A proposal expires after 30 minutes. Before applying, the server verifies source and target content, then replaces each file using a temporary file. It attempts to roll back earlier replacements on a write failure. This does not guarantee crash-atomic changes across files. Use version control.
- **Git** displays the current branch, indexed changed paths and working-tree diffs against HEAD. The GitHub link is derived from the origin remote. You control commits and pushes in Git. For a fresh clone use `python start.py --clone OWNER/REPO`. Git must already be configured for private repositories.
- **Shortcuts** include Ctrl/Cmd+K for project search, Ctrl/Cmd+F for editor search and Ctrl/Cmd+S for a review. Enter sends a prompt. Shift+Enter adds a line.

### Boundaries

This workbench is intended for a single user on a trusted machine. Keep the loopback server private. Each page uses a session token. Code, chat and drafts stay in memory until you refresh or close the tab, except for applied edits on disk and any logging done by your model provider. A server restart clears proposals and undo history.

The index reads supported UTF-8 files up to 256 KiB each with a 2,400-file and 24 MiB workspace budget. Dot paths, common secret filenames, linked files, dependency directories and paths excluded by project `.gitignore` rules are filtered. **Check selected code and test output for sensitive data** before sending. File-name filtering cannot detect all secrets.

The runner sends an in-memory archive of the indexed project to Docker. It uses no host project mount, disables container networking, drops capabilities, sets a non-root user and a read-only root filesystem, and limits memory, processes, CPU, time and output. The Docker daemon must be trusted. The bundled runner supports standard-library Python `unittest` discovery in `tests/` or the project root. It does not install project dependencies. Test results are evidence about the tested snapshot only. Review generated code before running or applying it.

## Development

```sh
python -m pip install . ruff
ruff check .
python -m unittest -v
docker pull python:3.12-slim
MAMAD_TEST_DOCKER=1 python -m unittest -v tests.test_runner
```

The install also provides the `mamad-code` command. To rebuild the bundled UI, use Node 22+, run `npm ci` and `npm run build` in `web/`, then include the regenerated assets in your change. The demo has its own intentionally failing test. The repository test suite verifies that failure and the corrected snapshot.

See [third-party notices](mamad_code/static/THIRD_PARTY.txt) for bundled libraries and fonts and [Vazirmatn's OFL](mamad_code/static/OFL.txt) for the Persian font.

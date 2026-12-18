# Dependency Doctor

## Python development setup

Use Python 3.14 with pip and venv, and install Git on your PATH. Run these
commands from the repository root. The local backend and GitHub service
share one virtual environment.

### Linux and macOS

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
test -f .env || cp .env.example .env
```

### Windows PowerShell

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

In a new terminal, repeat the activation command. VS Code defaults to
the root `.venv`. If another interpreter is already selected, use
**Python: Select Interpreter** to switch to it.

## Local configuration

Edit the ignored root `.env` to override the defaults in
`backend/config.py`. Shell environment variables take precedence.

| Setting | Purpose |
| --- | --- |
| `APP_NAME`, `APP_ENV` | Application name and environment |
| `DEBUG` | The example enables debugging for local development |
| `BACKEND_HOST`, `BACKEND_PORT` | Local backend address, defaulting to `127.0.0.1:8000` |
| `AI_ENABLED` | Defaults to false. Local setup and tests require no AWS credentials. |

Keep secrets out of `.env.example`. For live GitHub access, see
[GitHub setup](docs/GITHUB_SETUP.md).

## Verify the installation

```sh
python -m pip check
python -m pytest tests/unit/test_environment.py -q
python -m pytest -q
python -m ruff check backend tests/unit/test_environment.py
python -m ruff format --check backend/config.py tests/unit/test_environment.py
```

The smoke tests initialize a temporary Git repository, parse TypeScript,
check NetworkX and FastAPI, and validate local configuration. The full
test suite also uses the cloud dependencies listed in `requirements-dev.txt`.

## Local repository snapshots

Activate the root virtual environment and run the following commands from
the project root. The demo script prints the path of an independent temporary
Git repository. It leaves the project working tree and index untouched.

```sh
demo=$(python scripts/create_demo.py)
git -C "$demo" status --short
python -m backend.integrations "$demo"
```

For your own repository, pass its Git root instead of the demo path.
The JSON contains source code, so keep it private and save it outside
the scanned repository. To use the same loader in Python:

```python
from backend.integrations.repository_loader import load_local_snapshot

snapshot = load_local_snapshot(".")
for change in snapshot.changed_files:
    print(change.status, change.path, change.patch)
```

The [snapshot schema](shared/schemas/repository-snapshot.json) supports
both GitHub and local sources. Local paths are relative to the Git root.

| Field | Contents |
| --- | --- |
| `base_files` | HEAD, or an empty map before the first commit |
| `index_files` | Staged source code |
| `head_files` | Working tree including nonignored untracked files |
| `staged`, `unstaged`, `untracked` | Separate changes and unified patches for each group |
| `changed_files` | Net changes from HEAD to the working tree, including Git-detected staged renames |
| `metadata` | Counts, completeness, skipped paths and warnings |

The loader compares source content in TypeScript, JavaScript and JSON files.
It excludes dependencies, common build outputs, environment files and npm
lockfiles. It skips symlinks, binary or invalid UTF-8 content and files larger
than 1 MiB by default. Pass `max_file_bytes` to change the limit. Resolve
merge conflicts before scanning. Permission-only edits are outside the source
comparison. An unstaged move appears as a deletion and an untracked addition.

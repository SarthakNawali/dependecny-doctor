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

## Parse TypeScript and JavaScript

Install the updated dependencies in the active virtual environment. To
inspect the demo's working tree, run these commands from the project root.

```sh
python -m pip install -r requirements-dev.txt
demo=$(python scripts/create_demo.py)
python -m backend.core.parser "$demo" --revision head
```

Use `--revision base` for HEAD, `--revision index` for the staged version,
or `--revision head` (the default) for the working tree. The names match
the snapshot fields. The CLI prints JSON with snapshot metadata and a
`files` map. Check both `metadata.warnings` and each file's `diagnostics`
before relying on the result.

The Python API accepts a file map from either a local or a GitHub snapshot.

```python
from backend.core.parser import parse_ast, parse_files

files = {
    "src/id.ts": "export function id(x: number) { return x }",
    "src/main.ts": "import {id as getId} from './id'; getId(1);",
}
tree = parse_ast("src/main.ts", files["src/main.ts"])
print(tree.root_node)
parsed = parse_files(files)
assert parsed["src/main.ts"].dependencies == ["src/id.ts"]
print(parsed["src/main.ts"].model_dump_json(indent=2))
```

- Tree-sitter parses TS, TSX, MTS, CTS, JS, JSX, MJS and CJS. JSON files
  can be dependencies but have no syntax report.
- Imports include static declarations, re-exports, direct `require()` and
  `import()` calls. The resolver checks only snapshot paths, including
  extensionless files, directory indexes and TypeScript equivalents of JS
  extensions. The dependency list includes type-only imports.
- Exports identify public and local names, including function and class
  declarations, aliases, defaults and common top-level CommonJS assignments.
  Re-exports retain their source. Wildcards are not expanded.
- References record calls, constructors and property expressions. A method
  call produces both a call and a property reference. Locations use one-based
  lines and UTF-8 byte columns, plus zero-based, end-exclusive byte offsets.
- Syntax errors, missing relative imports and computed module specifiers
  produce diagnostics while other files continue to parse. Bare packages
  and path aliases are classified as external. This syntax pass does not
  run the TypeScript type checker, evaluate code or resolve runtime bindings.

## Build a file dependency graph

Run the graph CLI from the project root with the virtual environment active.

```sh
demo=$(python scripts/create_demo.py)
python -m backend.core.graph "$demo" --revision head --focus src/dashboard.ts
```

The CLI prints a [versioned JSON graph](shared/schemas/dependency-graph.json).
See the [example response](shared/examples/dependency-graph.json) for the
shape consumed by the extension. Pass `base`, `index` or `head` to select
the same revisions as the parser. Omit `--focus` for a graph without a
selected file. Save redirected JSON outside the scanned repository.

Each file has a repository-relative path as its node ID. An edge points
from the **importer** to the **imported file**. Repeated imports share one
edge with separate entries in `imports` for their source locations, kinds
and bindings. A file without imports or consumers remains in the graph.
JSON files can be targets. Type-only imports, re-exports, static-string
dynamic imports and direct require calls count as dependencies.

For a selected file, `focus.dependencies` follows outgoing edges and
`focus.dependents` follows incoming edges. In the demo, dashboard imports
orders and profile directly and reaches auth indirectly through profile.
A direct edge takes precedence over longer paths. Neither list includes
the selected file. The graph retains self-import edges.

`circular_groups` lists sets of mutually reachable files, including
single-file self-imports. Each group is sorted by path, so its order
does not describe a traversal. Check `warnings` for skipped snapshot files
and each node's `diagnostics` and `other_imports` for analysis gaps.
Unresolved, computed and external imports do not create local edges.

### Python integration

Use the same functions for local and GitHub snapshot file maps. Build
each revision separately so a deleted module remains visible in the base.

```python
from backend.core.graph import build_graph, dependents, serialize_graph

def graph_for_snapshot(snapshot):
    graph = build_graph(snapshot.head_files)
    return serialize_graph(graph, warnings=snapshot.metadata.warnings).model_dump_json()

graph = build_graph({"auth.ts": "", "profile.ts": "import './auth';"})
assert dependents(graph, "auth.ts").direct == ["profile.ts"]
```

If Phase 2 results are already available, call
`build_parsed_graph(parsed, paths=files)` to reuse them and include
unparsed files. The graph is a NetworkX `DiGraph`. Querying an unknown
path raises `networkx.NodeNotFound`.

## Analyze the impact of changes

Run from the project root with the virtual environment active. The CLI compares
the last commit with the working tree, including staged and untracked files.

```sh
demo=$(python scripts/create_demo.py)
python -m backend.core.analysis "$demo"
```

The demo changes the result of `requireUser` from `{ email }` to `{ address }`.
The report points to stale reads at `src/checkout.ts:8` and
`tests/auth.test.ts:5`. The updated profile is reachable from the change
but has no stale read. See the [JSON schema](shared/schemas/analysis-report.json)
and a [short example](shared/examples/analysis-report.json).

Use the Python API with a local or GitHub snapshot. For a partial snapshot,
use `analyze_snapshot` so the analyzer can account for missing files and warnings.

```python
from backend.core.pipeline import analyze_files, analyze_snapshot
from backend.integrations.repository_loader import load_local_snapshot

snapshot = load_local_snapshot(".")
report = analyze_snapshot(snapshot)
print(report.risk, report.blast_radius, report.complete)
for impact in report.impacts:
    for site in impact.evidence:
        print(impact.path, site.line, site.message)

# For complete file maps, compare staged content with HEAD separately.
staged = analyze_files(snapshot.base_files, snapshot.index_files)
```

### Reading an impact report

- `changes` describes each changed file and its top-level declarations,
  class methods and public symbols. Line numbers refer to the indicated
  revision. A rename is inferred only when a unique removed declaration
  matches a unique added declaration apart from its name. Other pairs
  remain separate removals and additions.
- `impacts` gives one shortest import chain per changed source and reachable
  consumer. The analyzer follows current imports. For deleted or moved
  modules it also checks unresolved imports against their original targets.
  A chain is evidence of potential impact. Specific stale uses appear in
  `evidence` with one-based working-tree line numbers.
- `blast_radius` counts distinct current consumers, including tests. A changed
  file can be counted as a consumer of another change. A file never counts
  itself. A file reached directly and indirectly appears only in `direct_files`
  in the summary. Both paths can appear under different sources in `impacts`.

### Risk rules and limits

| Overall risk | Highest applicable finding |
| --- | --- |
| High | A current consumer still references a missing module, missing export or removed return field, or calls a newly converted class as a function. |
| Medium | A potential contract break, direct dependency on a modified implementation, or incomplete analysis needs review. |
| Low | No stronger finding, for example an isolated addition or formatting edit. |

The score is a static review heuristic. Return comparisons support a single
consistent literal shape across explicit returns, including shallow object
keys, arrays, primitives, null and void. Direct reads, destructuring and
simple local `const` bindings are supported. Nested values, full control flow,
runtime types, aliases across functions and package resolution are outside
this analysis. Inspect `issues` when `complete` is false. Examples include
skipped input, parse failures, unresolved imports, spreads, computed keys
and return values delegated to another function. A complete report covers
the supported checks only.

## FastAPI analysis service

From the project root, start the API in the shared virtual environment.

```sh
source .venv/bin/activate
python -m backend.main
```

The service reads `BACKEND_HOST` and `BACKEND_PORT` from the environment
or root `.env`. Defaults are `127.0.0.1` and `8000`. Open
[interactive API docs](http://127.0.0.1:8000/docs) or
[OpenAPI JSON](http://127.0.0.1:8000/openapi.json). Keep this unauthenticated
service on loopback and use trusted repositories. Local requests can run Git
and read files with the server user's permissions. Do not expose it through
a public proxy.

| Method and path | Request | Result |
| --- | --- | --- |
| `GET /health` | No body | Service name, version and status |
| `POST /analyze/local` | [Git root on the API machine](shared/examples/local-analysis.json) | HEAD compared with the working tree, including untracked files |
| `POST /analyze/github` | [GitHub snapshot](shared/examples/github-analysis.json) | Pull request base compared with its head |

### Try both requests

Open a second terminal in the project root. The temporary demo contains
intentional breaking changes. Its response should show high risk and six
affected files. Prefer absolute local paths. Relative paths such as `.`
resolve from the server's working directory.

```sh
source .venv/bin/activate
demo=$(python scripts/create_demo.py)
curl -sS http://127.0.0.1:8000/health
python -c 'import json,sys; print(json.dumps({"repository_path":sys.argv[1]}))' "$demo" |
  curl -sS -H 'Content-Type: application/json' --data-binary @- \
    'http://127.0.0.1:8000/analyze/local?focus=src/auth.ts'

curl -sS -H 'Content-Type: application/json' \
  --data-binary @shared/examples/github-analysis.json \
  'http://127.0.0.1:8000/analyze/github?focus=src/user.ts'
```

For a real pull request, obtain a snapshot from the
[GitHub service](docs/GITHUB_API.md) on port 8001 using `POST /github/snapshot`.
Send the complete JSON response directly to `POST /analyze/github` on port
8000. Keep GitHub credentials and session headers on the GitHub service.
The analyzer works offline once it has the file maps. By default it accepts
up to 2,000 files per GitHub revision and 1 MiB per file. Configure these
limits with `SNAPSHOT_MAX_FILES` and `SNAPSHOT_MAX_FILE_KB`.

### Response and errors

The [request schema](shared/schemas/analysis-request.json) covers the two
request bodies. The [response schema](shared/schemas/analysis-response.json)
includes repository and revision identifiers, the `graph` for the analyzed
head files and the `analysis` impact report. The optional `focus` query takes
a repository-relative POSIX path. It populates `graph.focus` without narrowing
the impact analysis. A partial analysis returns HTTP 200 with
`analysis.complete` set to false. Inspect `analysis.issues` for details.

Error bodies contain `error` (a stable code) and `detail` (a message).
The API excludes request bodies and Git command output from errors.

| HTTP status | Meaning |
| --- | --- |
| 400 | Invalid Git root or unreadable working tree |
| 403 | Local access denied |
| 404 | Missing repository path or focus file |
| 409 | Unresolved merge conflict |
| 413 | GitHub snapshot exceeds configured limits |
| 422 | Invalid JSON, request fields, paths or inconsistent metadata |
| 500 | Unexpected analysis failure |

## Optional AI diagnosis

Run `POST /agent/diagnose` with the same request body as local or GitHub
analysis. The response contains the static graph and impact report plus
`ai.status` and `ai.findings`. Each finding identifies a change or consumer
site and suggests a fix and a regression test. No edits are applied.

AI defaults to disabled. The existing analysis endpoints stay independent
of Gemini. See [Gemini setup and examples](docs/GEMINI_SETUP.md) for API key setup,
data sent to Google Gemini, the live check and the authenticated GitHub PR endpoint.

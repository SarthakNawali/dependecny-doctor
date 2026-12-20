# Dependency Doctor VS Code Extension

Diagnose code changes before they break your codebase using static TypeScript/JavaScript dependency analysis, interactive dependency graphs, and authorized GitHub pull request snapshots.

## Features

- **Local Repository Analysis**: Compare saved, uncommitted changes in your trusted Git working tree against `HEAD` via the local FastAPI engine (`http://127.0.0.1:8000`).
- **GitHub Pull Request Analysis**: Connect via PKCE GitHub OAuth handoff (`http://127.0.0.1:8001`), browse authorized public/private repositories and pull requests, and analyze base vs. head PR snapshots before merging.
- **Interactive Dependency Graph**: React Flow + Dagre hierarchical and radial graph views preserving `importer → dependency` edge direction, cycle highlighting, search, role filtering, and neighborhood highlighting.
- **Inline Diagnostics & Code Actions**: Line-level predicted impact diagnostics (`Dependency Doctor`) for local workspace analyses with Quick Fix actions to inspect the graph or reanalyze.
- **AI Diagnosis & Safe Fix Preview**: Explicit user-triggered AI reasoning via `POST /agent/diagnose` (`dependencyDoctor.diagnoseWithAI`), node-to-graph highlighting, read-only `vscode.diff` previews (`dd-fix-preview://`), copyable test suggestions, and confirmation-gated `WorkspaceEdit` application for unambiguous local edits.

For detailed Agentic AI architecture, privacy controls, and Gemini configuration, see `docs/AI_DIAGNOSIS.md` and `docs/GEMINI_SETUP.md` in the repository root.

## Reading a report

1. Select **Local** or **GitHub PR** in the sidebar, choose the source and run the analysis.
2. Review the risk and affected file counts. Click the file and line in the summary to open the first finding. Expand a file under **Needs attention** to see all its findings and dependency paths.
3. Choose **Open Dependency Graph**. When the selected file has connections, the graph starts with its imports and the files that import it. Select another file to follow its connections, or choose **All files** for a wider view. Search to narrow large graphs.
4. Use **Files** for a searchable list of changed and affected files. If **Partial analysis** appears, open it to see which checks were incomplete.

## Prerequisites

- **Node.js** 20+ (tested on Node v24.15.0) and **npm**
- **VS Code** 1.95.0+
- **Python 3.11+** with the root `.venv` dependencies installed (`requirements-dev.txt`)

## Setup & Build (Windows PowerShell)

```powershell
# 1. Install extension host and React webview dependencies
npm --prefix extension install
npm --prefix extension/webview install

# 2. Typecheck, lint, test, and build production bundles
npm --prefix extension run typecheck
npm --prefix extension run lint
npm --prefix extension run test
npm --prefix extension run build

# 3. Package VSIX installer
npm --prefix extension run package
```

## Starting the Python Backends

From the repository root (`D:\dependecny-doctor`):

```powershell
# Local Analysis Backend (port 8000)
.\.venv\Scripts\python.exe -m backend.main

# GitHub Integration Cloud Backend (port 8001)
.\.venv\Scripts\python.exe -m uvicorn cloud.main:app --host 127.0.0.1 --port 8001 --reload
```

## Debugging with F5 (Extension Development Host)

1. Open the `extension/` folder in VS Code (`D:\dependecny-doctor\extension`).
2. Press `F5` (`Run Dependency Doctor Extension`).
   - This runs `npm: build` (compiling `dist/extension.js` via `esbuild` and `dist/webview/` via Vite) and launches an Extension Development Host window.
3. Open a TypeScript/JavaScript Git repository in the Extension Development Host and click the **Dependency Doctor** icon in the Activity Bar.

## Commands

- `Dependency Doctor: Connect GitHub` (`dependencyDoctor.connectGithub`)
- `Dependency Doctor: Disconnect GitHub` (`dependencyDoctor.disconnectGithub`)
- `Dependency Doctor: Analyze Local Changes` (`dependencyDoctor.analyzeLocal`)
- `Dependency Doctor: Analyze Pull Request` (`dependencyDoctor.analyzePullRequest`)
- `Dependency Doctor: Open Dependency Graph` (`dependencyDoctor.openGraph`)
- `Dependency Doctor: Refresh Analysis` (`dependencyDoctor.refreshAnalysis`)
- `Dependency Doctor: Clear Analysis` (`dependencyDoctor.clearAnalysis`)
- `Dependency Doctor: Apply Suggested Fix` (`dependencyDoctor.applyFix`)
- `Dependency Doctor: Check Backend Status` (`dependencyDoctor.checkBackend`)

## Configuration Settings

| Setting | Default | Description |
|---|---|---|
| `dependencyDoctor.localBackendUrl` | `http://127.0.0.1:8000` | Local static analysis backend URL |
| `dependencyDoctor.cloudBackendUrl` | `http://127.0.0.1:8001` | GitHub integration backend URL |
| `dependencyDoctor.autoAnalyzeOnSave` | `false` | Auto-run local analysis when JS/TS files are saved |
| `dependencyDoctor.analysisDebounceMs` | `1500` | Debounce delay (ms) for save-triggered analysis |
| `dependencyDoctor.requestTimeoutMs` | `120000` | HTTP timeout (ms) for backend requests |
| `dependencyDoctor.showInlineDiagnostics` | `true` | Show predicted impact diagnostics for local analysis |
| `dependencyDoctor.enableAIDiagnosis` | `false` | Query `/agent/diagnose` instead of static-only routes |
| `dependencyDoctor.graphLayout` | `hierarchical` | Default graph layout (`hierarchical` or `radial`) |

## Security & Privacy

- **SecretStorage**: Application session tokens from `POST /auth/extension/exchange` are stored only in VS Code `SecretStorage` — never in settings, logs, `globalState`, `workspaceState`, or webview state.
- **PKCE OAuth Handoff**: GitHub authentication uses PKCE (`S256`) and a single-use `handoff_code` returned to an ephemeral `127.0.0.1` loopback listener or `vscode://` URI handler. GitHub tokens and installation tokens remain strictly on the cloud backend.
- **Webview CSP**: Webviews enforce `default-src 'none'`, `script-src 'nonce-...'`, `connect-src 'none'`, and load only local Vite assets via `webview.asWebviewUri`. All backend communication flows through the extension host. Note: `style-src 'unsafe-inline'` is permitted solely for React Flow's inline node/edge transform positioning.
- **Workspace Trust**: Local workspace analysis and auto-analysis on save are disabled in untrusted workspaces. File navigation enforces containment within the repository root.

## Known Limitations

- The MVP extension expects the local (`:8000`) and/or cloud (`:8001`) FastAPI backends to be running locally.
- Live Extension Development Host UI automation (`@vscode/test-electron`) requires launching VS Code locally via F5 and has not been automated headlessly.
- Cloud backend sessions are stored in process memory for single-instance local development.

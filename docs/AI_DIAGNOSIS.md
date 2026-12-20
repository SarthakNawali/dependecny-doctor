# Dependency Doctor — Agentic AI Diagnosis Integration

## Architecture Overview

Dependency Doctor runs deterministic Tree-sitter + NetworkX static analysis first, then runs **explicit user-triggered** AI reasoning on top of the validated static evidence using Developer 1's Strands Agents SDK + Google Gemini pipeline (`cloud/agents/`):

```text
VS Code Extension (UI + Safe Fix Preview/Apply)
  └─ POST /analyze/local (:8000) or POST /github/analyze (:8001)   [static only, no Gemini call]
  └─ User clicks "Generate Diagnosis" (or runs Diagnose with AI)
       ├─ Local mode: modal consent prompt -> POST http://127.0.0.1:8000/agent/diagnose
       └─ GitHub mode: authenticated bearer session -> POST http://127.0.0.1:8001/agent/diagnose
            └─ cloud/agents/doctor_agent.py (Strands Agent + 6 read-only tools -> Google Gemini)
                 └─ cloud/agents/response_validator.py (DiagnosisResponse)
```

## Key Design & Cost Controls

- **Static-First**: `analyzeLocal` and `analyzePullRequest` never invoke Gemini automatically (including when `dependencyDoctor.autoAnalyzeOnSave` is enabled).
- **Explicit Consent for Local Workspaces**: Before sending minimized local metadata (`relative paths`, `symbol/field names`, `line numbers`, `dependency chains`) to `/agent/diagnose`, the extension requests modal user approval. Raw source maps and `.env`/key files are excluded.
- **Independent AI State**: AI loading, cancellation, errors (`disabled`, `unavailable`, `timeout`, `invalid_response`), and stale checks (`head_ref` drift) are tracked independently so an AI failure never erases the static dependency graph or risk summary.

## Backend Requirements

Configure Gemini in the root `.env` (refer to [docs/GEMINI_SETUP.md](GEMINI_SETUP.md)):

```dotenv
AI_ENABLED=true
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL_ID=gemini-3.5-flash-lite
AI_TIMEOUT_SECONDS=30
```

## Safe Fix Preview & Local Edit Application

- **Preview Fix (`dependencyDoctor.previewFix`)**: Uses a read-only virtual document provider (`dd-fix-preview://`) and VS Code `vscode.diff` (or Markdown review beside the editor) without creating temporary files inside the repository.
- **Apply Fix (`dependencyDoctor.applyFix`)**: Available only on non-stale local workspace analyses when an unambiguous single-line migration matches the exact target line and SHA-256 hash; verifies Workspace Trust, rejects path traversal and symlink escapes, requires modal user approval, and applies via `vscode.WorkspaceEdit` (supporting undo) before marking the prior analysis stale.
- **GitHub PR Fixes**: Presented as read-only guidance and remote file previews.

## Recommended Tests

AI-generated `regression_test` items are displayed as **suggestions (not executed)**. Users can copy individual recommendations cleanly without auto-modifying test files or executing untrusted commands.

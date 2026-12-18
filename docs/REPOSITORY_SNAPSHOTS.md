# Dependency Doctor — GitHub Repository Snapshots & Core Engine Integration

## 1. Feature Overview

The repository snapshot subsystem transforms an authenticated GitHub pull request into two immutable source-code snapshots (`base_files` at the merge-base commit SHA and `head_files` at the head commit SHA) along with normalized `changed_files` metadata. Unchanged dependent files are preserved in both snapshots so Developer 1's static analysis engine can construct full dependency graphs and trace direct and indirect impacts before merging.

---

## 2. Repository Snapshot Architecture

```text
Client Request (POST /github/snapshot or POST /github/analyze)
  → OAuth Session Authentication (cloud/auth/permissions.py)
  → Installation & Repository Authorization (cloud/github/installation.py)
  → Installation Access Token Cache/Refresh (cloud/github/token_manager.py)
  → PR Metadata, Merge-Base & Changed Files (cloud/github/pull_requests.py)
  → Bounded Immutable Git Tree Retrieval (cloud/github/repositories.py)
  → Source Filtering, Blob Deduplication & Decoding (cloud/github/repository_fetcher.py)
  → PR Revision Consistency Re-check (cloud/github/pull_requests.py / repository_fetcher.py)
  → Snapshot Completeness & Contract Validation (cloud/github/snapshot_validator.py)
  → Core Engine Adapter (cloud/services/analysis_adapter.py → backend/routes/github.py or in-process)
```

---

## 3. Authentication & Authorization

- All snapshot endpoints require a valid Dependency Doctor session (`Authorization: Bearer <session_token>` or `dd_session` `HttpOnly` cookie).
- If `installation_id` is omitted, `InstallationService.resolve_repository_installation` resolves an active installation authorized for both the authenticated user and `{owner}/{repo}`.
- If `installation_id` is supplied, `InstallationService.verify_repository_access` verifies that the authenticated user is authorized for both the installation and the target repository.
- Installation access tokens, OAuth tokens, and private keys are never exposed in responses or logs.

---

## 4. GitHub API Operations & Commit Selection

- `GET /repos/{owner}/{repo}/pulls/{pull_number}` — retrieves `base.sha` (`target_base_ref`), `head.sha` (`head_ref`), and fork status.
- `GET /repos/{owner}/{repo}/compare/{base_sha}...{head_sha}` — resolves immutable `merge_base_sha` (`base_ref`). By default (`allow_target_base_fallback=false`), unresolved merge-bases fail cleanly with HTTP `422`.
- `GET /repos/{owner}/{repo}/pulls/{pull_number}/files` — retrieves paginated PR changed files.
- `GET /repos/{owner}/{repo}/git/trees/{commit_sha}?recursive=1` — retrieves base and head trees; if GitHub reports `truncated=true`, `RepositoryService.get_tree_bounded` falls back to bounded non-recursive traversal skipping excluded directories (`node_modules/`, `.git/`, `dist/`, etc.).
- `GET /repos/{owner}/{repo}/git/blobs/{blob_sha}` — retrieves immutable blobs concurrently, deduplicating shared blob SHAs across base and head trees.
- `GET /repos/{owner}/{repo}/contents/{path}?ref={commit_sha}` — fallback for relevant changed files missing from truncated trees.
- Before returning, PR `base.sha` and `head.sha` are re-checked to prevent mixing revisions (`409 Conflict` if unstable after bounded retries).

---

## 5. Supported Languages, Filtering & Configuration Files

Aligned with Developer 1's Tree-sitter parser (`backend/core/parser/typescript_parser.py`) and import resolver (`backend/core/parser/import_resolver.py`):

- **Included source & config extensions**: `.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.json` (plus `package.json`, `tsconfig.json`, `tsconfig.*.json`, `jsconfig.json`, including nested monorepo directories).
- **Excluded directories**: `.git/`, `node_modules/`, `dist/`, `build/`, `coverage/`, `.venv/`, `venv/`, `__pycache__/`, `.next/`, `.nuxt/`, `.pytest_cache/`, `.mypy_cache/`, `out/`.
- **Excluded files & objects**: lockfiles (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lockb`), `.env` / `.env.*`, key/certificate files (`.pem`, `.key`, `.p12`, `.pfx`, `.crt`, `.der`, `.jks`, `.keystore`, `.kdbx`, `id_rsa`, `id_ed25519`, `id_ecdsa`), `.min.js`, `.map`, binary/media/font/compiled extensions, Git submodules (`160000`), symbolic links (`120000`), and Git LFS pointer files.

*Note*: Filename filtering reduces noise and avoids fetching secret files, but does not guarantee that tracked source files contain no embedded secrets. All retrieved source code is treated as untrusted text and is never executed.

---

## 6. Changed File Normalization & Completeness Rules

- Statuses are normalized to Developer 1's `GitHubChange` schema (`added`, `modified`, `renamed`, `deleted`, `removed`, `copied`, `changed`, `unchanged`).
- `removed` is normalized to `deleted`; `renamed` entries preserve `previous_path` (or downgrade to `modified` with a warning if GitHub omits a distinct `previous_path`).
- Non-source / intentionally excluded PR changed files (such as `package-lock.json` or `.png`) are excluded from `changed_files` and documented in `metadata.warnings` so Developer 1's `analyze_snapshot_with_graph` does not emit false `skipped_file` errors.
- `SnapshotValidator` (`cloud/github/snapshot_validator.py`) enforces:
  - Non-empty immutable `base_ref`, `head_ref`, `target_base_ref`
  - Exact matching of `base_files_count`, `head_files_count`, `changed_files_count`, and `total_files`
  - `snapshot_complete == False` whenever `tree_truncated` or `files_truncated` is `True`, or any relevant source file failed retrieval
  - `POST /github/analyze` blocks incomplete snapshots (`422 snapshot_validation_error`).

---

## 7. API Endpoints

### `POST /github/snapshot`

- **Auth**: Required (`Authorization: Bearer <session_token>` or `dd_session` cookie)
- **Response headers**: `Cache-Control: no-store`, `Pragma: no-cache`
- **Request**:
  ```json
  {
    "owner": "SarthakNawali",
    "repository": "money",
    "pull_request_number": 1
  }
  ```
  *(Optional fields: `installation_id`, `allow_target_base_fallback`)*
- **Response (`200 OK`)**: `RepositorySnapshot` matching `shared/schemas/repository-snapshot.json` and `backend/models/api.py:GitHubAnalysisRequest`.

### `POST /github/analyze`

- **Auth**: Required (`Authorization: Bearer <session_token>` or `dd_session` cookie)
- **Response headers**: `Cache-Control: no-store`, `Pragma: no-cache`
- **Request**:
  ```json
  {
    "owner": "SarthakNawali",
    "repository": "money",
    "pull_request_number": 1,
    "focus": "src/auth.ts"
  }
  ```
- **Response (`200 OK`)**: Developer 1's `AnalysisResponse` (`source`, `repository`, `base_ref`, `head_ref`, `pull_request_number`, `graph`, `analysis`) without returning full source maps.

---

## 8. Resource Limits (`cloud/config.py`)

| Setting | Default | Scope |
| --- | --- | --- |
| `MAX_REPOSITORY_SIZE_MB` | `50` | Repository metadata check & cumulative decoded snapshot bytes (`413` if exceeded) |
| `MAX_SOURCE_FILE_SIZE_KB` | `512` | Per-file limit (must stay `<= backend SNAPSHOT_MAX_FILE_KB` `1024`) |
| `MAX_SOURCE_FILES` | `2000` | Maximum relevant source files per tree |
| `MAX_TREE_ENTRIES` | `20000` | Maximum tree entries processed per commit |
| `SNAPSHOT_FETCH_CONCURRENCY` | `8` | Concurrent GitHub blob/contents requests |
| `SNAPSHOT_MAX_RETRIES` | `2` | Bounded consistency retries when PR SHAs change mid-fetch |
| `SNAPSHOT_OPERATION_TIMEOUT` | `120` | Overall snapshot operation timeout (seconds) |

---

## 9. Fork & Known Limitations

- **Fork PRs**: Head trees/blobs are fetched only if accessible via authorized GitHub APIs on the repository; inaccessible fork head commits fail explicitly with HTTP `403`.
- **TypeScript path aliases**: `RepositoryFetcher` includes `tsconfig*.json` and `package.json` in snapshots, while Developer 1's `backend/core/parser/import_resolver.py` currently resolves relative imports (`./`, `../`, `/`) only and classifies path aliases (such as `@/...`) as `external`.

---

## 10. Testing Commands

### Automated Mocked Tests (No Live Credentials Required)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_snapshot_validator.py tests/unit/test_repository_fetcher.py tests/integration/test_snapshot_routes.py tests/integration/test_snapshot_engine_integration.py -v
```

### Live CLI Smoke Test (Requires Approved Live Execution)

```powershell
.\.venv\Scripts\python.exe scripts\test_repository_snapshot.py --owner SarthakNawali --repo money --pr 1
.\.venv\Scripts\python.exe scripts\test_repository_snapshot.py --owner SarthakNawali --repo money --pr 1 --analyze
```

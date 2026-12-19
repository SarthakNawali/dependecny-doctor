# Changelog

## 0.1.0

- Initial release of the Dependency Doctor VS Code Extension:
  - Activity bar container and responsive sidebar WebviewViewProvider
  - Dedicated interactive Dependency Graph WebviewPanel powered by `@xyflow/react` and `@dagrejs/dagre`
  - Local Git repository impact analysis (`POST /analyze/local` & `/agent/diagnose`)
  - PKCE GitHub OAuth extension handoff and `SecretStorage` session persistence (`GET /auth/github`, `POST /auth/extension/exchange`)
  - Authorized GitHub repository/PR selection and analysis (`POST /github/analyze` & `/agent/diagnose`)
  - Inline VS Code diagnostics, Quick Fix code actions, status bar indicator, and save-triggered debounce watcher

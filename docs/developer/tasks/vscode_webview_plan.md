# VS Code Webview implementation plan

**Goal:** VSIX using VS Code Webview and a separately installed Python backend, limited to the existing four operations.
**Spec:** [Approved design](vscode_webview_design.md).
**Constraints:** Python >=3.14.10; no Python or dependencies in VSIX; no HTTP server; no publishing, commits, or changes to existing SQL work. Work in place to preserve the current uncommitted setup changes.

1. Add Python protocol tests for render/apply/build/excel, malformed requests, preservation of inputs and existing outputs, and safe Webview HTML. Run them before implementing `twbpatch/vscode_backend.py`.
2. Implement one-request JSON over stdin/stdout with bounded messages and explicit operations. Reuse existing APIs. Add Webview adaptation with a nonce CSP and theme variables; retain normal HTML behavior.
3. Add `vscode-extension/` with TypeScript source, manifest, Node tests, and explicit VSIX file allowlist. Use a configured absolute Python executable, isolated module launch, Workspace Trust, cancellation/timeout and bounded output. Validate Webview messages; choose all paths with VS Code dialogs.
4. Build and package the VSIX; install the Python backend independently with pip and test from outside the source root. Run existing Python suite and extension tests. Inspect VSIX contents. Verify the extension in a VS Code extension host where available.
5. Document separate Python/VSIX installation and minimal use. Request a read-only review of the completed changes and repair material findings.

Security review focuses on shell injection, workspace module injection, forged Webview messages, script injection, accidental overwrites, and Python assets leaking into VSIX.

## Verification results (2026-12-01)

- Python 3.14.10: `python -m pytest -q` — 616 passed, no skips (`tmp/vscode-full-pytest.log`).
- Extension: `npm test` with `TABSDK_TEST_PYTHON` pointing to the independently wheel-installed backend — 5 passed, no skips (`tmp/vscode-extension-tests.log`). Covers all four operations, invalid messages, original/outputs protection, TWBX cleanup and cancellation.
- Browser smoke of generated nonce-CSP HTML using a stub VS Code message API — no JavaScript errors; YAML save/build/Excel messages and custom confirmation dialog verified.
- Actual packaged VSIX installed using the VS Code CLI into a dedicated temporary profile. Extension host verified activation, command registration, and Webview open/close (`tmp/vscode-final-host-result.txt`). The user's normal VS Code profile was not modified.
- VSIX archive: exactly 6 files; JavaScript, manifest and README only. No Python, wheels, virtual environments or node_modules.
- Independent review findings corrected: JSON script-like text preservation, concurrent TWB output creation, request-owned temporary directories, cancellation during directory creation.
- Artifacts: `outputs/vscode-release/tabsdk-0.1.0.vsix` and separately distributed `outputs/vscode-release/twbpatch-0.1.0-py3-none-any.whl`.
- No commit, push or Marketplace publication performed.

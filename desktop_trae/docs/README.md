# ClipForge — Documentation index

This folder holds every long-form doc for the ClipForge desktop app
(`desktop_trae/`). Each file is self-contained — read them in any order
or jump straight to the one that matches your task.

> **Start here:** if you are new to the project, read
> [architecture.md](architecture.md) first. It explains the three-layer
> model (Tauri shell → FastAPI sidecar → Vite frontend) and the
> lifecycle of a single subtitle job.

---

## Reading order by role

### 🧑‍💻 I just want to run it
1. [README.md](../README.md) — quick start, build, usage walkthrough.
2. [troubleshooting.md](troubleshooting.md) — when something breaks.
3. [build.md](build.md) — when you need a portable `.exe`.

### 🏗️ I want to change the codebase
1. [architecture.md](architecture.md) — how the pieces fit.
2. [api.md](api.md) — the HTTP + WebSocket contract.
3. [testing.md](testing.md) — how to keep it green.

### 🚢 I want to ship a release
1. [build.md](build.md) — PyInstaller + Tauri bundle pipeline.
2. [CHANGELOG.md](../CHANGELOG.md) — format conventions.
3. [troubleshooting.md](troubleshooting.md) — known issues to call out.

---

## File map

| File | Purpose | Audience | Size |
|------|---------|----------|------|
| [architecture.md](architecture.md) | Three-layer model, request/WS lifecycles, threading model, isolation guarantees. | All engineers. | ~13 sections |
| [api.md](api.md) | Every HTTP route, every payload, every status code. The WebSocket protocol spec. | Frontend + backend devs, integrators. | ~30 routes + WS schema |
| [build.md](build.md) | Step-by-step PyInstaller sidecar build, Tauri bundle, NSIS installer, CI/CD. | Release engineers. | ~10 sections |
| [testing.md](testing.md) | Test pyramid, `pytest` recipes, Playwright E2E, manual smoke, regression list. | QA, devs. | ~9 sections |
| [troubleshooting.md](troubleshooting.md) | Known issues with symptom → cause → fix → verify entries. | Everyone — first stop when stuck. | ~30 entries |
| [CHANGELOG.md](../CHANGELOG.md) | Per-release notes + the 0.1.0 bug-fix registry (B1–B9). | Anyone reading the history. | rolling |

---

## Cross-references

- **Code layout** is described in
  [architecture.md § Project layout](architecture.md#project-layout).
- **Environment variables** (the `CLIPFORGE_*` set) are documented in
  [README.md § Configuration](../README.md#configuration) and
  [architecture.md § Configuration](architecture.md#configuration).
- **Default port and data directory** are called out in
  [architecture.md § Isolation guarantees](architecture.md#isolation-guarantees).
- **The 5-step wizard** is documented in
  [README.md § Usage walkthrough](../README.md#usage-walkthrough).

---

## Conventions used in these docs

- **Code blocks** are copy-pasteable. PowerShell examples assume Windows
  PowerShell 5.1+; bash examples assume a POSIX shell.
- **File paths** are absolute unless explicitly relative. On Windows,
  backslashes are used in user-facing prose and forward slashes in shell
  examples.
- **Emoji legend** mirrors the [CHANGELOG](../CHANGELOG.md):
  - 🟢 Verified end-to-end on a real machine.
  - 🟡 Implemented and unit-tested; full E2E not repeated every release.
  - 🔵 Planned but not yet coded.
- **Cross-links** use the form `[label](file.md#section)` so the table
  of contents in each file stays authoritative.

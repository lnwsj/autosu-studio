# ADR-005: Vanilla JS Frontend (No React/Vue/Build Step)

## Status
Accepted

## Date
2026-08-04

## Context
Need to pick a frontend stack. Requirements:
- 7-step Wizard (form-heavy)
- WebSocket integration (real-time progress)
- File upload (drag-drop, chunked)
- i18n (TH/EN)
- Single-developer velocity

**Options considered:**
1. React + Vite + TypeScript
2. Vue 3 + Vite
3. Svelte + SvelteKit
4. Vanilla JS (no build)

## Decision
**Use vanilla JS** with hash-based routing, no build step, no framework.

## Consequences
### Positive
- **No build step** — edit, save, refresh
- **No node_modules** — 0 KB in static/, vs 200+ MB for React
- **Fast page loads** — no JSX runtime, no virtual DOM
- **Easy to read** — pure DOM manipulation, anyone can follow
- **CDN-friendly** — one HTML + 3 JS files
- **No version drift** — React 18 → 19 won't break us
- **Cheap hosting** — can serve from any static host

### Negative
- **No component model** — manual DOM updates
- **No reactivity** — have to wire up manually
- **State management is manual** — plain JS variables
- **Larger code per feature** — without component reuse
- **No TypeScript by default** — runtime errors vs compile-time

### Neutral
- Total ~5,500 LoC across HTML/CSS/JS
- Hash-based routing (#/jobs, #/history, etc.)
- i18n via simple dictionary lookup

## Alternatives Considered
### React + Vite
- Pro: component model, hot reload, ecosystem
- Con: 200+ MB deps, build step, version churn
- Why rejected: build step kills our "edit-save-refresh" loop

### Vue 3
- Pro: gentle learning curve, good docs
- Con: still requires build step, ecosystem lock-in
- Why rejected: same as React

### Svelte
- Pro: compiled, fast, no runtime
- Con: requires build step, smaller ecosystem
- Why rejected: build step still required

## Notes
- Files: `static/index.html`, `static/app.js`, `static/app.css`, `static/i18n.js`
- All under 1,500 lines each
- No transpilation, no minification (production)
- See [web-gotchas-registry] (user memory) for known issues

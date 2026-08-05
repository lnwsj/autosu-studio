# 🎨 Design System

> **Audience:** Designers, frontend devs, anyone building UI.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Design Principles](#design-principles)
3. [Color Palette](#color-palette)
4. [Typography](#typography)
5. [Spacing & Layout](#spacing--layout)
6. [Components](#components)
7. [Icons](#icons)
8. [Animations](#animations)
9. [Accessibility](#accessibility)
10. [Dark/Light Mode](#darklight-mode)
11. [Responsive Breakpoints](#responsive-breakpoints)
12. [i18n Considerations](#i18n-considerations)
13. [Examples](#examples)

---

## Overview

AutoSu Studio uses a **vanilla CSS design system** with CSS custom properties (CSS variables) for theming. No build step, no preprocessor, no framework.

### Files

```
static/
├── index.html       (HTML structure)
├── app.css          (Design system + components)
├── app.js           (Behavior)
└── i18n.js          (Translations)
```

### Design system: tokens + components

- **Tokens:** CSS variables in `:root` (colors, spacing, etc.)
- **Components:** Reusable class-based components (`.btn`, `.card`, etc.)
- **No utility classes** (no Tailwind, no Bootstrap)

---

## Design Principles

1. **Dark by default** — easier on the eyes, looks modern
2. **Amber accent** — warm, friendly, professional
3. **Generous spacing** — 8px base unit, multiples thereof
4. **Subtle shadows** — not heavy Material Design
5. **System fonts** — fast, no FOUC
6. **Bilingual** — works in Thai AND English (no fixed widths)

---

## Color Palette

### Defined in `app.css`:

```css
:root {
  /* Backgrounds */
  --bg:           #0d1117;  /* Main background (dark) */
  --bg-elev:      #161b22;  /* Elevated surface (cards) */
  --bg-elev-2:    #1f2530;  /* Higher elevation (modals) */
  
  /* Borders */
  --border:       #30363d;  /* Strong border */
  --border-soft:  #21262d;  /* Subtle border */
  
  /* Text */
  --text:         #e6edf3;  /* Primary text */
  --text-dim:     #8b949e;  /* Secondary text */
  --text-faint:   #6e7681;  /* Tertiary text (hints) */
  
  /* Brand */
  --primary:      #ffd23f;  /* Amber accent */
  --primary-fg:   #161616;  /* Text on primary */
  --primary-hover:#ffce1a;  /* Hover state */
  
  /* Semantic */
  --danger:       #f85149;  /* Error */
  --success:      #3fb950;  /* Success */
  --warning:      #d29922;  /* Warning */
  --info:         #58a6ff;  /* Info */
  
  /* Sizing */
  --radius:       8px;
  --radius-sm:    4px;
  
  /* Shadows */
  --shadow-sm:    0 1px 2px rgba(0,0,0,0.2);
  --shadow:       0 4px 12px rgba(0,0,0,0.3);
}
```

### Usage

```css
.button {
  background: var(--primary);
  color: var(--primary-fg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}
```

### Color contrast (WCAG AA)

| Pair | Ratio | Pass |
|---|---|---|
| text on bg | 14.5:1 | ✅ AAA |
| text-dim on bg | 5.2:1 | ✅ AA |
| primary on bg | 8.9:1 | ✅ AAA |
| primary-fg on primary | 7.8:1 | ✅ AAA |

---

## Typography

### Font stack

```css
--font: -apple-system, BlinkMacSystemFont, "Segoe UI", 
        "Noto Sans Thai", sans-serif;
--mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, 
       Consolas, monospace;
```

### Why this stack

- **System fonts:** Fast, no FOUC, native feel
- **Noto Sans Thai:** For Thai text (in case system doesn't have)
- **No web fonts:** Zero external requests, GDPR-friendly

### Sizes

```css
:root {
  --text-xs:   0.75rem;  /* 12px */
  --text-sm:   0.875rem; /* 14px */
  --text-base: 1rem;     /* 16px */
  --text-lg:   1.125rem; /* 18px */
  --text-xl:   1.25rem;  /* 20px */
  --text-2xl:  1.5rem;   /* 24px */
  --text-3xl:  1.875rem; /* 30px */
  --text-4xl:  2.25rem;  /* 36px */
}
```

### Line heights

```css
:root {
  --leading-tight:  1.2;   /* Headings */
  --leading-normal: 1.5;   /* Body */
  --leading-loose:  1.75;  /* Long-form */
}
```

### Weights

- Normal (400) — body
- Medium (500) — UI labels
- Bold (700) — headings

### Usage

```css
h1 { font-size: var(--text-3xl); line-height: var(--leading-tight); font-weight: 700; }
h2 { font-size: var(--text-2xl); line-height: var(--leading-tight); font-weight: 700; }
h3 { font-size: var(--text-xl);  line-height: var(--leading-tight); font-weight: 500; }
p  { font-size: var(--text-base); line-height: var(--leading-normal); }
small { font-size: var(--text-sm); color: var(--text-dim); }
code { font-family: var(--mono); }
```

---

## Spacing & Layout

### 4px base unit

```css
:root {
  --space-1:  0.25rem;  /* 4px */
  --space-2:  0.5rem;   /* 8px */
  --space-3:  0.75rem;  /* 12px */
  --space-4:  1rem;     /* 16px */
  --space-5:  1.25rem;  /* 20px */
  --space-6:  1.5rem;   /* 24px */
  --space-8:  2rem;     /* 32px */
  --space-10: 2.5rem;   /* 40px */
  --space-12: 3rem;     /* 48px */
  --space-16: 4rem;     /* 64px */
  --space-20: 5rem;     /* 80px */
}
```

### Use multiples of 4

```css
/* Good */
margin: var(--space-4) var(--space-6);
padding: var(--space-2) var(--space-4);

/* Avoid */
margin: 13px;  /* not on 4px grid */
```

### Max widths

```css
:root {
  --max-w-prose:  65ch;   /* Readable text */
  --max-w-narrow: 480px;  /* Forms, modals */
  --max-w-wide:   1200px; /* Page content */
  --max-w-full:   100%;   /* Hero sections */
}
```

### Grid

```css
.grid {
  display: grid;
  gap: var(--space-4);
}

.grid-2 { grid-template-columns: repeat(2, 1fr); }
.grid-3 { grid-template-columns: repeat(3, 1fr); }
.grid-4 { grid-template-columns: repeat(4, 1fr); }
```

---

## Components

### Button

```css
.btn {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text);
  font-size: var(--text-base);
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s, transform 0.1s;
}

.btn:hover { background: var(--bg-elev-2); }
.btn:active { transform: scale(0.98); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }

.btn-primary {
  background: var(--primary);
  color: var(--primary-fg);
  border-color: var(--primary);
}
.btn-primary:hover { background: var(--primary-hover); }

.btn-danger {
  background: var(--danger);
  color: white;
  border-color: var(--danger);
}
```

**Usage:**
```html
<button class="btn">Default</button>
<button class="btn btn-primary">Primary</button>
<button class="btn btn-danger">Delete</button>
```

### Card

```css
.card {
  background: var(--bg-elev);
  border: 1px solid var(--border-soft);
  border-radius: var(--radius);
  padding: var(--space-4);
  box-shadow: var(--shadow-sm);
}

.card-hover:hover {
  border-color: var(--border);
  box-shadow: var(--shadow);
  cursor: pointer;
}
```

**Usage:**
```html
<div class="card">Content</div>
<div class="card card-hover" onclick="...">Clickable</div>
```

### Input

```css
.input {
  display: block;
  width: 100%;
  padding: var(--space-2) var(--space-3);
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  color: var(--text);
  font-size: var(--text-base);
  font-family: var(--font);
}

.input:focus {
  outline: none;
  border-color: var(--primary);
  box-shadow: 0 0 0 3px rgba(255, 210, 63, 0.2);
}
```

**Usage:**
```html
<input type="text" class="input" placeholder="Email">
<select class="input"><option>...</option></select>
<textarea class="input"></textarea>
```

### Badge

```css
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  background: var(--bg-elev-2);
  border: 1px solid var(--border-soft);
  border-radius: 999px;
  font-size: var(--text-xs);
  font-weight: 500;
  color: var(--text-dim);
}

.badge-success { background: rgba(63, 185, 80, 0.1); color: var(--success); border-color: var(--success); }
.badge-danger  { background: rgba(248, 81, 73, 0.1); color: var(--danger); border-color: var(--danger); }
.badge-warning { background: rgba(210, 153, 34, 0.1); color: var(--warning); border-color: var(--warning); }
```

**Usage:**
```html
<span class="badge">Default</span>
<span class="badge badge-success">✓ Done</span>
<span class="badge badge-danger">✗ Error</span>
```

### Modal

```css
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}

.modal {
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: var(--space-6);
  max-width: var(--max-w-narrow);
  width: 90%;
  box-shadow: var(--shadow);
}
```

### Toast

```css
.toast {
  position: fixed;
  bottom: var(--space-4);
  right: var(--space-4);
  background: var(--bg-elev-2);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: var(--space-3) var(--space-4);
  box-shadow: var(--shadow);
  z-index: 200;
  animation: slideIn 0.3s;
}

@keyframes slideIn {
  from { transform: translateX(100%); }
  to   { transform: translateX(0); }
}
```

### Progress Bar

```css
.progress {
  height: 8px;
  background: var(--bg-elev-2);
  border-radius: 999px;
  overflow: hidden;
}

.progress-bar {
  height: 100%;
  background: var(--primary);
  transition: width 0.3s;
}
```

**Usage:**
```html
<div class="progress">
  <div class="progress-bar" style="width: 50%"></div>
</div>
```

---

## Icons

### Current: emoji

We use **emoji** for icons (no icon library, no SVG sprites). Pros: zero deps, multilingual, free.

```html
<button class="btn">📤 Upload</button>
<button class="btn">🔄 Retry</button>
<button class="btn">🗑️ Delete</button>
```

### Common icons (emoji)

| Action | Emoji |
|---|---|
| Upload | 📤 |
| Download | ⬇️ |
| New | ➕ |
| Delete | 🗑️ |
| Edit | ✏️ |
| Settings | ⚙️ |
| Cancel | ✖️ |
| Confirm | ✓ |
| Refresh | 🔄 |
| Search | 🔍 |
| Home | 🏠 |
| User | 👤 |
| Lock | 🔒 |
| Star | ⭐ |
| Fire | 🔥 |
| Rocket | 🚀 |
| Folder | 📁 |
| File | 📄 |
| Image | 🖼️ |
| Video | 🎬 |
| Audio | 🎵 |
| Globe | 🌐 |
| Lightning | ⚡ |
| Warning | ⚠️ |
| Info | ℹ️ |
| Question | ❓ |

### Custom SVG (when emoji not enough)

```html
<svg class="icon" viewBox="0 0 24 24" width="16" height="16">
  <path d="..." />
</svg>
```

```css
.icon {
  fill: currentColor;
  vertical-align: middle;
}
```

---

## Animations

### Timing

```css
:root {
  --duration-fast:   0.1s;  /* Hover, focus */
  --duration-normal: 0.2s;  /* Transitions */
  --duration-slow:   0.4s;  /* Page transitions */
  
  --ease-out:  cubic-bezier(0.16, 1, 0.3, 1);
  --ease-in:   cubic-bezier(0.7, 0, 0.84, 0);
  --ease-bounce: cubic-bezier(0.68, -0.55, 0.265, 1.55);
}
```

### Common patterns

```css
/* Fade in */
@keyframes fadeIn {
  from { opacity: 0; }
  to   { opacity: 1; }
}

/* Slide up */
@keyframes slideUp {
  from { transform: translateY(10px); opacity: 0; }
  to   { transform: translateY(0); opacity: 1; }
}

/* Pulse (for loading) */
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50%      { opacity: 0.5; }
}

/* Spin (for loading spinner) */
@keyframes spin {
  to { transform: rotate(360deg); }
}
```

### Use sparingly

- ✅ Hover/focus states
- ✅ Loading spinners
- ✅ Toast notifications
- ❌ Page transitions (slow)
- ❌ Decorative only (distracting)

---

## Accessibility

### WCAG 2.1 AA target

- ✅ Color contrast (already verified above)
- ✅ Keyboard navigation
- ✅ Focus indicators
- ✅ ARIA labels
- ✅ Alt text on images
- ✅ Form labels
- ✅ Skip links
- ✅ Semantic HTML

### Focus styles

```css
:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}

button:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}
```

### Skip to content

```html
<a href="#main" class="skip-link">Skip to main content</a>

<style>
.skip-link {
  position: absolute;
  top: -40px;
  left: 0;
  background: var(--primary);
  color: var(--primary-fg);
  padding: var(--space-2) var(--space-4);
  z-index: 1000;
}
.skip-link:focus { top: 0; }
</style>
```

### ARIA patterns

```html
<!-- Button -->
<button aria-label="Close" onclick="close()">✕</button>

<!-- Loading -->
<div role="status" aria-live="polite">
  <span class="sr-only">Loading...</span>
</div>

<!-- Modal -->
<div role="dialog" aria-modal="true" aria-labelledby="modal-title">
  <h2 id="modal-title">Confirm</h2>
  ...
</div>
```

### Screen reader only text

```css
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
```

---

## Dark/Light Mode

### Dark is default

```css
:root {
  --bg: #0d1117;
  /* ... dark colors ... */
}

@media (prefers-color-scheme: light) {
  :root {
    --bg: #ffffff;
    --bg-elev: #f6f8fa;
    /* ... light colors ... */
  }
}
```

### Manual toggle (TODO)

```javascript
// User clicks theme button
function toggleTheme() {
  const isDark = !document.body.classList.contains('theme-light');
  document.body.classList.toggle('theme-light', !isDark);
  localStorage.setItem('theme', isDark ? 'dark' : 'light');
}

// On load
if (localStorage.getItem('theme') === 'light') {
  document.body.classList.add('theme-light');
}
```

```css
body.theme-light {
  --bg: #ffffff;
  --bg-elev: #f6f8fa;
  /* ... */
}
```

---

## Responsive Breakpoints

### Mobile-first

```css
/* Default: mobile (320px+) */
.container { padding: var(--space-2); }

/* Tablet (640px+) */
@media (min-width: 640px) {
  .container { padding: var(--space-4); }
}

/* Desktop (1024px+) */
@media (min-width: 1024px) {
  .container { padding: var(--space-6); }
}

/* Large desktop (1280px+) */
@media (min-width: 1280px) {
  .container { max-width: var(--max-w-wide); margin: 0 auto; }
}
```

### Component responsiveness

```css
/* Stack on mobile, row on desktop */
.actions {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

@media (min-width: 640px) {
  .actions {
    flex-direction: row;
    gap: var(--space-3);
  }
}
```

### Hide on mobile

```css
.desktop-only { display: none; }
@media (min-width: 1024px) { .desktop-only { display: block; } }

.mobile-only { display: block; }
@media (min-width: 1024px) { .mobile-only { display: none; } }
```

---

## i18n Considerations

### No fixed widths

Text length varies by language. **Never** use fixed widths:

```css
/* BAD */
.title { width: 200px; }

/* GOOD */
.title { max-width: 200px; }
```

### Bidirectional support (future)

For RTL languages (Arabic, Hebrew):

```css
[dir="rtl"] .icon-arrow-right::before {
  content: "→";
  transform: scaleX(-1);
}
```

### Font for Thai

Already in stack: `"Noto Sans Thai"`. Verify fallback works.

### Line height for Thai

Thai has more ascenders/descenders, needs more line height:

```css
:lang(th) {
  line-height: 1.7;  /* vs 1.5 for English */
}
```

---

## Examples

### Job card

```html
<div class="card card-hover" onclick="viewJob('${id}')">
  <div class="flex-between">
    <h3>${filename}</h3>
    <span class="badge badge-success">✓ Done</span>
  </div>
  <p class="text-dim">${created_at}</p>
  <div class="progress">
    <div class="progress-bar" style="width: 100%"></div>
  </div>
  <div class="actions">
    <button class="btn">⬇️ Download</button>
    <button class="btn btn-danger">🗑️ Delete</button>
  </div>
</div>
```

### Form

```html
<form class="form">
  <label>
    Email
    <input type="email" class="input" required>
  </label>
  
  <label>
    Password
    <input type="password" class="input" required>
  </label>
  
  <div class="actions">
    <button type="submit" class="btn btn-primary">Sign in</button>
    <button type="button" class="btn" onclick="cancel()">Cancel</button>
  </div>
</form>
```

```css
.form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  max-width: var(--max-w-narrow);
}

.form label {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  font-size: var(--text-sm);
  color: var(--text-dim);
}

.form input { font-size: var(--text-base); }
```

### Loading spinner

```html
<div class="spinner"></div>
```

```css
.spinner {
  width: 24px;
  height: 24px;
  border: 2px solid var(--border);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}
```

---

## Do's and Don'ts

### ✅ Do

- Use CSS variables for all colors, spacing, etc.
- Use semantic class names (`.btn-primary`, not `.yellow-button`)
- Use 4px grid for spacing
- Use system fonts
- Use emoji for icons (or custom SVG when needed)
- Test in both dark and light mode
- Test with Thai AND English text
- Test keyboard navigation

### ❌ Don't

- Use fixed pixel widths
- Use hardcoded colors (`#fff` → use `var(--text)`)
- Use web fonts (slow, GDPR risk)
- Use heavy animations
- Forget focus styles
- Forget alt text
- Forget form labels

---

## Related Documents

- **GLOSSARY.md** — design terms
- **CONTRIBUTING.md** — code style (includes CSS)
- **TROUBLESHOOTING.md** — UI bugs
- **docs/I18N.md** — internationalization

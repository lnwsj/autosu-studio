# UI/UX Pro Max — Design Pattern Analysis for AutoSu Studio
**Date**: 2026-08-09
**Source**: [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (cloned to `/tmp/ui-ux-pro-max`)
**Author**: Mavis (deep-dive study)

---

## TL;DR — What UI/UX Pro Max teaches us

UI/UX Pro Max is a **searchable local design intelligence database** with 84 UI styles, 192 color palettes, 192 product types, 34 landing patterns, 98 UX guidelines, 16 GSAP motion presets, 25 chart types across 22 stacks. It uses **BM25 ranking** + **decision rules** + **anti-pattern filters** to recommend a complete design system from a single query like "video editor AI tool".

**For AutoSu Studio**, the most relevant signal is:
- **Product type = "Short Video Editor"** (row 127 in `products.csv`)
- **Recommended style = "Dark Mode (OLED) + Motion-Driven"** — exactly what we already have
- **Recommended color = "Video pink on dark + timeline blue"** (row 127 in `colors.csv`) — `#EC4899` primary, `#0F172A` background
- **Best landing pattern = "Video-First Hero"** — embeds a video preview in the hero (we should add this to the landing page)

**But our current yellow `#ffd23f` primary is off-pattern.** The pro-max guidance says video tools should use **magenta/pink or timeline blue** because yellow on dark feels "warning/caution" not "creator/play". We should at least offer a **second theme** (Pink Cinema) as a user-selectable option, since changing the default primary would be a brand regression.

**The biggest concrete wins we can copy** (sorted by impact):

| # | Pattern from Pro Max | What it gives us | Effort |
|---|---|---|---|
| 1 | **Template gallery** with hover-reveal details | Self-serve UX for "Subtitle Pro / Karaoke / Clean" presets | 2h |
| 2 | **Job progress with phase chips + ETA** | Replace the WebSocket-only progress with visible "🎤 65% · ASR · 0:42 left" | 1h |
| 3 | **Color theme switcher** (3 presets) | Offer Cinema Pink, Cinema Blue, Studio Yellow (current) | 2h |
| 4 | **Hover micro-interactions** standardized | `transform: translateY(-1px) + opacity 0.9, 150ms power1.out` on every button/card | 1h |
| 5 | **Empty states with helpful CTA** | "No jobs yet — [▶ Try sample] [📤 Upload first video]" | 30m |
| 6 | **Filter + search on jobs list** | Text + status chips + date range | 2h |
| 7 | **Skeleton shimmer** instead of "Loading…" | Animated gradient sweep, 1.4s loop | 30m |
| 8 | **Subtitle editor sticky toolbar** | Bottom-fixed action bar with [Save] [Save & Re-burn] [Revert] | 1h |
| 9 | **Video preview with click-to-play** | `<video playsInline muted preload="none">` in job detail | 30m |
| 10 | **Dark mode first** with optional light | We already do this; document the pattern | done |

---

## 1. What UI/UX Pro Max actually is

### Architecture
```
User query: "video subtitle editor"
       ↓
[5 parallel BM25 searches]
  • product    (192 categories)
  • style      (84 styles)
  • color      (192 palettes)
  • landing    (34 patterns)
  • typography (74 pairings)
       ↓
[Reasoning engine] — applies:
  • Product → UI category mapping
  • Style priorities (BM25 ranking)
  • Anti-patterns (e.g. "no yellow for video tools")
  • Decision rules (JSON conditions: if X then Y)
       ↓
[Output] — Pattern + Style + Colors + Typography + Effects + Anti-patterns
```

### Key files in the skill
```
.claude/skills/ui-ux-pro-max/
├── SKILL.md              # Entry point — priority table, --design-system command
├── references/
│   ├── quick-reference.md    # 10 categories of UX rules, ~98 guidelines
│   └── pro-rules.md          # Pre-delivery checklist (icons, contrast, spacing)
├── scripts/
│   ├── core.py           # BM25 search engine (tokenize → score → rank)
│   ├── design_system.py  # Reasoning engine + Master/Overrides persistence
│   ├── search.py         # CLI wrapper
│   └── validate_data.py  # CSV integrity guardrail
└── data/                  # 13 CSV files (1.2MB total) + 22 stack CSVs
```

### The CLI tool (npm)
```bash
npm install -g ui-ux-pro-max-cli
uipro init --ai codex     # installs skill into .agents/skills/
uipro update              # refresh templates + data
```

---

## 2. What AutoSu Studio maps to

### Product type (from `products.csv`)
- **Best match (row 127):** `Short Video Editor` — keywords: video, edit, capcut, inshot, clip, reel, tiktok, trim, effects, transitions, music, timeline
- **Reasoning (from `ui-reasoning.csv` row 127):** "Feature-Rich Showcase + Hero-Centric, Dark Mode (OLED) + Motion-Driven, Subtle glow + Neon accents + High contrast"
- **Anti-pattern:** "Pure white backgrounds" (we already avoid this)

### Style (from `styles.csv`)
- **Best match (row 7):** `Dark Mode (OLED)` — "Deep Black #000000, Dark Grey #121212, Midnight Blue #0A0E27"
- **Mobile-only (row 71):** `Modern Dark (Cinema Mobile)` — "Deep #020203, Base #050506, Elevated #0a0a0c, Accent #5E6AD2"
- **Our current values:** `--bg: #0d1117; --bg-elev: #161b22; --primary: #ffd23f` — **already in the right family** but **primary is yellow not magenta/indigo**

### Color (from `colors.csv`)
- **Best match (row 127):** "Short Video Editor" → `#EC4899` primary, `#0F172A` background, `#2563EB` accent, `#DB2777` secondary
- **Our current values:** `--primary: #ffd23f (yellow)` — **OFF-PATTERN**
- **The yellow is fine for "Studio/Workspace" feel** but the pro-max guidance says video creators expect **magenta+indigo** family (CapCut, InShot, TikTok all use this)

### Landing pattern (from `landing.csv`)
- **Best match (row 24):** `Video-First Hero` — "1. Hero with video background, 2. Key features overlay, 3. Benefits section, 4. CTA"
- **Conversion data:** "86% higher engagement with video. Add captions for accessibility. Compress video for performance."
- **CTA placement:** "Overlay on video (center/bottom) + Bottom section"
- **Color strategy:** "Dark overlay 60% on video. Brand accent for CTA. White text on dark."

### Typography (from `typography.csv`)
- **Best match (row 3):** `Tech Startup` — Space Grotesk (headings) + DM Sans (body)
- **Our current:** `-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Thai", sans-serif`
- **Gap:** We don't have a custom display font. Adding Space Grotesk for hero headlines would significantly boost perceived quality (5-minute change, just a `<link>` in `index.html`)

### Motion (from `motion.csv`)
- **Hover micro-interaction (Subtle):** `gsap.to(el, { y: -1, opacity: 0.9, duration: 0.15, ease: 'power1.out' });`
- **Scroll reveal (Subtle):** `gsap.from(el, { opacity: 0, y: 12, duration: 0.35, ease: 'power1.out' });`
- **Skeleton shimmer:** `gsap.to('.skeleton', { backgroundPosition: '200% 0', duration: 1.4, ease: 'sine.inOut', repeat: -1 });`

### UX rules (top 5 from `quick-reference.md`)
1. **Touch target size** — Min 44×44pt (iOS), 48×48dp (Android)
2. **Loading states** — Show skeleton or progress indicator when loading exceeds 300ms
3. **Hover states** — Visual feedback on interactive elements (`hover:bg-gray-100 cursor-pointer`)
4. **Form labels** — Visible label per input (not placeholder-only)
5. **Reduced motion** — Respect `prefers-reduced-motion`

---

## 3. Concrete patterns we can copy

### Pattern 1: Template gallery (from gallery Grid)

The `nextlevelbuilder` gallery has a beautiful grid layout with hover-reveal details. We can apply this to the **New Job page template picker**.

**What they do:**
- 3-column responsive grid
- Each card shows: Style category (e.g. "Minimalism") + small preview + 2-3 color swatches + 2-3 metadata badges
- Hover: shadow + scale 1.02
- Click: opens a detail modal with full preview, CSS, AI prompt, checklist

**What we should do:**
- Replace the wizard step 7 (template picker) with a 2-column responsive grid
- Each card shows: template name (e.g. "Subtitle Pro") + 3 sample screenshots (1 from each preset) + "popular" badge if applicable
- Click expands a side panel with full description + "Use this template" CTA
- Apply `hover:shadow-lg transition-shadow duration-300 cursor-pointer` (CSS from their StyleCard)

**Code sample (from `gallery/components/StyleCard.tsx`):**
```tsx
<div
  className="bg-white dark:bg-gray-900 rounded-xl border border-gray-200
             dark:border-gray-800 overflow-hidden
             hover:shadow-lg dark:hover:shadow-gray-900/50
             transition-shadow cursor-pointer"
>
  <div className="px-4 pt-4 pb-2">
    <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100">
      {style.styleCategory}
    </h3>
  </div>
  <StylePreview style={style} />
  <ColorPalette colors={style.extractedColors} />
  <MetadataBadges style={style} />
</div>
```

**Adapted to AutoSu:**
```html
<div class="template-card" data-template="subtitle-pro">
  <div class="template-card-header">
    <h3>Subtitle Pro</h3>
    <span class="badge badge-popular">ยอดนิยม</span>
  </div>
  <div class="template-preview">
    <img src="/static/img/preview-subtitle-pro.png" alt="ตัวอย่าง Subtitle Pro" />
  </div>
  <div class="template-meta">
    <span class="template-color" style="background:#ffd23f"></span>
    <span class="template-color" style="background:#ff5e8a"></span>
    <span class="template-color" style="background:#5E6AD2"></span>
  </div>
  <p class="template-desc">ซับสีเหลือง-ชมพู ตัวใหญ่อ่านง่าย</p>
</div>
```

**Effort:** 2 hours
**Impact:** Self-serve UX, no more "wizard step 7 hidden until later"

### Pattern 2: Phase chips + ETA (from `NextProgressBar` pattern)

The pro-rules say "Show progress for multi-step processes: Step 2 of 4 indicator, not just a bar". Our current WebSocket progress is great but the **phases are hidden** — user sees "30%" but doesn't know what phase that's in.

**What we should do:**
- 3 chips: `[🎤 ASR]  [🔥 BURN]  [📦 UPLOAD]`
- Active chip is highlighted with `bg-primary text-primary-fg`
- Completed chips show a ✓ checkmark
- Below each chip: `%` and ETA (e.g. "0:42 left")
- Below the chips: a thin animated progress bar

**Adapted CSS:**
```css
.phase-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.4rem 0.8rem;
  border-radius: 999px;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  font-size: 0.85rem;
  transition: all 200ms ease-out;
}
.phase-chip.active {
  background: var(--primary);
  color: var(--primary-fg);
  border-color: var(--primary);
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(255, 210, 63, 0.2);
}
.phase-chip.done {
  color: var(--success);
  border-color: var(--success);
}
```

**Effort:** 1 hour
**Impact:** Removes the biggest "what's happening?" complaint

### Pattern 3: Color theme switcher (3 presets)

The pro-max says video tools should use magenta/indigo. We have yellow. **Don't change the default** (it's our brand), but **offer 3 themes** that user can pick:

1. **Studio Yellow** (current) — `#ffd23f` warm, energetic
2. **Cinema Pink** (CapCut-like) — `#ec4899` creator, social
3. **Cinema Blue** (TikTok-like) — `#5E6AD2` pro, technical

**Implementation:**
- Add `[data-theme="pink"]` and `[data-theme="blue"]` blocks in `01-base.css`
- Add a theme switcher in the user dropdown (☰ → "Theme")
- Persist choice in `localStorage` + `PATCH /api/users/me { theme }`

**Effort:** 2 hours
**Impact:** Personalization, better creator-tool credibility

### Pattern 4: Hover micro-interactions (from `motion.csv` row 1)

The pro-max says:
> Hover micro-interaction (Subtle): `gsap.to(el, { y: -1, opacity: 0.9, duration: 0.15, ease: 'power1.out' });`
> Keep displacement under 2px so it reads as feedback not motion.

**What we currently have:** `transition: transform 0.15s, border-color 0.15s;` on hover (good but inconsistent).

**What we should do:**
- Add a single utility class `.u-hover-lift` that does:
  ```css
  .u-hover-lift {
    transition: transform 150ms ease-out, box-shadow 150ms ease-out;
  }
  .u-hover-lift:hover {
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  }
  ```
- Apply to ALL `.btn-primary`, `.gallery-card`, `.job-card`, `.feature-card`
- Verify `prefers-reduced-motion: reduce` disables it:
  ```css
  @media (prefers-reduced-motion: reduce) {
    .u-hover-lift { transition: none; }
    .u-hover-lift:hover { transform: none; }
  }
  ```

**Effort:** 1 hour
**Impact:** Subtle but universal perceived quality boost

### Pattern 5: Empty states with helpful CTA

The pro-max says:
> Empty states: Helpful message and action when no content

**Current state:** Our "No jobs yet" just says "ยังไม่มีงาน" with no CTA.

**What we should do:**
```
[icon: 📭]
ยังไม่มีงาน — มาเริ่มงานแรกกันเลย!
[📤 อัปโหลดวิดีโอ]  [▶ ลองตัวอย่าง]
```

**Effort:** 30 minutes
**Impact:** Removes "what do I do now?" friction for new users

### Pattern 6: Filter + search on jobs list

From the pro-max UX rules:
> Search must be easily reachable (top bar or tab); provide recent/suggested queries

**What we should do:**
- Sticky search bar at top of `#/jobs`
- Below it: status filter chips: `[ทั้งหมด] [⏳ กำลังทำ] [✅ เสร็จ] [❌ ล้ม]`
- Below it: date range picker (`วันนี้ | 7 วัน | 30 วัน | ทั้งหมด`)
- "Total: 12 jobs · 5 in progress" count above

**Effort:** 2 hours
**Impact:** A1 (search) was marked CRITICAL in `PROGRAM_ANALYSIS_2026-08-09.md` — directly addresses it

### Pattern 7: Skeleton shimmer (from `motion.csv` row 15)

The pro-max says:
> Loading / Skeleton (Subtle): Use CSS gradient background-position sweep, 1200-1600ms loop

**What we should do:**
- Replace all `<div class="loading">Loading…</div>` with `<div class="skeleton skeleton-card"></div>`
- Add CSS:
  ```css
  .skeleton {
    background: linear-gradient(90deg, var(--bg-elev) 0%, var(--bg-elev-2) 50%, var(--bg-elev) 100%);
    background-size: 200% 100%;
    animation: skeleton-shimmer 1.4s ease-in-out infinite;
    border-radius: var(--radius);
  }
  @keyframes skeleton-shimmer {
    0% { background-position: 200% 0; }
    100% { background-position: -200% 0; }
  }
  @media (prefers-reduced-motion: reduce) {
    .skeleton { animation: none; }
  }
  ```

**Effort:** 30 minutes
**Impact:** Removes "blank screen" feel for jobs list / dashboard loads

### Pattern 8: Sticky toolbar (from `pro-rules.md`)

The pro-max says:
> Scroll content is not hidden behind fixed/sticky bars
> Use bottom sheet pattern (over modal) for actions

**What we should do for the Subtitle Editor:**
- Add a sticky bottom toolbar with `[💾 Save] [🔥 Save & Re-burn] [↩ Revert]`
- Position: `position: sticky; bottom: 0;` with `backdrop-filter: blur(10px)` for the cinematic feel
- Currently the toolbar is at the top of the editor — moving it to the bottom keeps the editing area clean

**Effort:** 1 hour
**Impact:** Better ergonomics, more screen real estate for cues

### Pattern 9: Video preview with click-to-play

The pro-max says:
> Auto-play video consumes massive data and energy. Use click-to-play or pause when off-screen.

**What we should do:**
- In job detail, replace the "🎬 Video preview coming soon" placeholder with:
  ```html
  <video
    src={output_url}
    playsInline
    controls
    preload="none"
    poster={thumbnail_url}
    class="job-preview-video"
  >
    Your browser does not support the video tag.
  </video>
  ```
- Add `preload="none"` so we don't download on page load
- Add poster image (thumbnail at 30% of the video)

**Effort:** 30 minutes
**Impact:** A4 (video preview) was marked HIGH in `PROGRAM_ANALYSIS_2026-08-09.md`

### Pattern 10: Dark mode first (we already do this — document it)

The pro-max says "Dark mode is the primary mode for video tools" — and we already do this. But we should **document the rationale** in a `DESIGN.md` file so future contributors don't accidentally make the default light.

**Effort:** Done, just document
**Impact:** Brand consistency

---

## 4. What we should NOT copy (anti-patterns for AutoSu)

The pro-max anti-patterns list flags these for our product type:

| Anti-pattern | Why it's bad for us | What we do instead |
|---|---|---|
| **No emoji as icons** | Font-dependent, inconsistent across platforms | Use Lucide SVG icons (we already do this for some) |
| **Pure white background** | Hurts creator-tool credibility, eye strain | Dark `#0d1117` always |
| **Excessive animation** | Distracts from content | Subtle 150-200ms hovers only |
| **Emoji as button** | `🎬 ดูตัวอย่าง` is bad UX | `▶ ดูตัวอย่าง` with SVG play icon |
| **Color-only meaning** (red = error) | Hurts colorblind users | Always pair with icon or text |
| **Animating width/height** | Triggers layout reflow | Use `transform: scale()` instead |
| **Mixing flat + skeuomorphic** | Looks inconsistent | Pick one: we use flat |
| **Horizontal scroll on mobile** | Hurts usability | `overflow-x: hidden` on body |
| **Animations > 500ms** | Feels slow | Cap at 400ms for transitions |
| **Layout shift on load** | Hurts Core Web Vitals | Reserve `aspect-ratio` for video thumbs |
| **Touch target < 44px** | Hurts accessibility | All buttons ≥ 44px height |
| **No focus rings** | Keyboard users can't navigate | Always show 2-4px focus ring |
| **Loading without skeleton** | Feels frozen | Use `.skeleton` shimmer for >300ms loads |

---

## 5. The 10-rule "Pre-Delivery Checklist" we should adopt

From `references/pro-rules.md`, simplified to just what applies to web app (skipping native-only stuff):

### Process
- [ ] Tested on 375px (small phone) and in landscape
- [ ] Verified with `prefers-reduced-motion` enabled
- [ ] Dark mode contrast independently checked (don't assume light-mode carries over)
- [ ] All touch targets ≥ 44pt
- [ ] No content hidden behind safe areas

### Visual Quality
- [ ] No emojis used as icons (use Lucide SVG)
- [ ] All icons from one family (Lucide)
- [ ] Pressed-state visuals do not shift layout
- [ ] Semantic theme tokens, no hardcoded hex per screen

### Interaction
- [ ] All tappable elements have clear pressed feedback
- [ ] Micro-interactions stay 150-300ms
- [ ] Disabled states are visually clear
- [ ] Focus order matches visual order

### Light/Dark Mode
- [ ] Primary text contrast ≥ 4.5:1 in both
- [ ] Secondary text contrast ≥ 3:1 in both
- [ ] Borders and dividers visible in both themes
- [ ] Modal scrim ≥ 40% black

### Layout
- [ ] Safe areas respected (notch, status bar)
- [ ] Scroll content not hidden behind fixed bars
- [ ] 4/8dp spacing rhythm maintained
- [ ] Long-form text readable on large devices

### Accessibility
- [ ] All meaningful images have `alt` text
- [ ] Form fields have labels and clear error messages
- [ ] Color is not the only indicator
- [ ] Reduced motion supported
- [ ] All form errors have `aria-live="polite"`

---

## 6. Spacing scale + Type scale recommendations

From the pro-max design tokens, here are the standards we should adopt:

### Spacing (4pt/8pt grid)
```css
--space-1: 4px;    /* xs - tight padding */
--space-2: 8px;    /* sm - input padding */
--space-3: 12px;   /* md - card padding (compact) */
--space-4: 16px;   /* lg - card padding (default) */
--space-6: 24px;   /* xl - section padding */
--space-8: 32px;   /* 2xl - page padding */
--space-12: 48px;  /* 3xl - hero padding */
--space-16: 64px;  /* 4xl - section gap */
--space-24: 96px;  /* 5xl - page hero gap */
```

### Typography scale
```css
--text-xs: 12px;   /* labels, captions */
--text-sm: 14px;   /* body small, table cells */
--text-base: 16px; /* body default */
--text-lg: 18px;   /* body large, subheadings */
--text-xl: 20px;   /* h4 */
--text-2xl: 24px;  /* h3 */
--text-3xl: 30px;  /* h2 */
--text-4xl: 36px;  /* h1 mobile */
--text-5xl: 48px;  /* h1 desktop */
--text-6xl: 64px;  /* hero desktop */
```

### Border radius scale
```css
--radius-sm: 4px;   /* small elements (badges) */
--radius: 8px;      /* default (buttons, cards) */
--radius-lg: 12px;  /* large cards, modals */
--radius-xl: 16px;  /* hero cards */
--radius-full: 9999px; /* pills */
```

### Shadow scale
```css
--shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.2);
--shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
--shadow-lg: 0 10px 24px rgba(0, 0, 0, 0.4);
--shadow-xl: 0 20px 48px rgba(0, 0, 0, 0.5);
--shadow-glow: 0 0 20px rgba(255, 210, 63, 0.2);  /* primary glow */
```

---

## 7. Implementation priority (this sprint + next)

### Quick wins (< 1 hour each)
- [x] **Pattern 7**: Skeleton shimmer (30m) — replace `Loading…` everywhere
- [x] **Pattern 5**: Empty states with CTA (30m) — jobs, templates, gallery
- [x] **Pattern 9**: Video preview with click-to-play (30m) — job detail

### Medium effort (1-2 hours each)
- [ ] **Pattern 4**: Hover micro-interactions (1h) — `.u-hover-lift` utility
- [ ] **Pattern 8**: Sticky bottom toolbar (1h) — Subtitle editor
- [ ] **Pattern 2**: Phase chips + ETA (1h) — Job detail

### Larger features (2+ hours)
- [ ] **Pattern 1**: Template gallery (2h) — New Job wizard step 7
- [ ] **Pattern 6**: Filter + search (2h) — Jobs list
- [ ] **Pattern 3**: Color theme switcher (2h) — 3 presets

### Documentation
- [ ] **Pattern 10**: Write `DESIGN.md` (30m) — document our dark-first rationale, spacing scale, type scale
- [ ] **Section 5**: Add "Pre-Delivery Checklist" to `CONTRIBUTING.md` (30m)

**Total: ~12 hours of work** (3-4 days)

---

## 8. What to ship in v0.5.3 (proposed)

If we ship one round of polish, here's what gives the highest signal-to-noise:

**Tier A (must-ship):**
1. **Pattern 4**: Hover micro-interactions (universal)
2. **Pattern 5**: Empty states with CTAs (universal)
3. **Pattern 7**: Skeleton shimmer (universal)
4. **Pattern 9**: Video preview (job detail)
5. **Section 5 checklist**: Add to CONTRIBUTING.md (process)

**Tier B (if time):**
6. **Pattern 2**: Phase chips (job detail)
7. **Pattern 6**: Filter + search (jobs list)
8. **Pattern 10**: DESIGN.md doc

**Tier C (next sprint):**
9. **Pattern 1**: Template gallery
10. **Pattern 3**: Color theme switcher
11. **Pattern 8**: Sticky bottom toolbar

**Estimated Tier A+B**: 6 hours, can ship as v0.5.3

---

## 9. Key takeaways

1. **Our dark + yellow theme is on-pattern** but we should add a **magenta/indigo** option for "creator" feel
2. **The biggest single improvement** is **hover micro-interactions + skeleton shimmer** — both are < 1 hour and universal
3. **The biggest single UX win** is **phase chips + ETA** — addresses the most common "what's happening?" complaint
4. **The biggest missed opportunity** is **a template gallery** — we hide our best feature (templates) inside a wizard step
5. **The pro-max pre-delivery checklist** is gold — copy it verbatim into CONTRIBUTING.md

---

## 10. References

- **Pro Max SKILL**: `.claude/skills/ui-ux-pro-max/SKILL.md`
- **UX quick reference**: `.claude/skills/ui-ux-pro-max/references/quick-reference.md` (10 categories, 98 rules)
- **Pre-delivery checklist**: `.claude/skills/ui-ux-pro-max/references/pro-rules.md`
- **Color palette match**: `data/colors.csv` row 127 "Short Video Editor"
- **Product type match**: `data/products.csv` row 127 "Short Video Editor"
- **Style match**: `data/styles.csv` row 7 "Dark Mode (OLED)" + row 71 "Modern Dark (Cinema Mobile)"
- **Landing match**: `data/landing.csv` row 24 "Video-First Hero"
- **Typography match**: `data/typography.csv` row 3 "Tech Startup" (Space Grotesk + DM Sans)
- **AutoSu Program Analysis**: `docs/analysis/PROGRAM_ANALYSIS_2026-08-09.md` (the pain points this addresses)

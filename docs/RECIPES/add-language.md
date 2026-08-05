# 🍳 Recipe: Add a New UI Language (i18n)

> **Goal:** Add a new language (e.g., Japanese, Chinese, Spanish) to the UI.
> **Time:** 1-2 hours for translation + 30 min for testing
> **Audience:** Translators + developers

---

## 📋 Prerequisites

- [ ] Native speaker (or professional translator) for the language
- [ ] All current strings (TH/EN) reviewed
- [ ] Access to dev environment for testing

---

## 🎯 When to use this recipe

Use this recipe when:
- ✅ User requests support for a new language
- ✅ Translator wants to contribute
- ✅ Expanding to new market

Don't use this for:
- ❌ Single string changes — just edit `i18n.js`
- ❌ Adding new language to ASR models — separate recipe
- ❌ Translations of documentation — different workflow

---

## 📊 Step 1: Understand the i18n system

### Architecture

AutoSu Studio uses a **single file** for translations:

```
static/i18n.js
```

Structure:

```javascript
window.I18N = {
  th: {
    app_name: "AutoSu Studio",
    nav_home: "หน้าหลัก",
    // ... 200+ strings
  },
  en: {
    app_name: "AutoSu Studio",
    nav_home: "Home",
    // ... 200+ strings
  },
};
```

### How the UI uses it

```javascript
// In app.js
function t(key) {
  const lang = localStorage.getItem('lang') || 'th';
  return window.I18N[lang][key] || key;
}

// Usage:
t('app_name')  // "AutoSu Studio" (TH) or "AutoSu Studio" (EN)
t('nav_home')  // "หน้าหลัก" (TH) or "Home" (EN)
```

### Language switcher

In `app.js`, the header has a dropdown:

```html
<select id="lang-switcher">
  <option value="th">🇹🇭 ไทย</option>
  <option value="en">🇬🇧 English</option>
  <!-- ADD YOUR LANGUAGE -->
  <option value="ja">🇯🇵 日本語</option>
</select>
```

When changed:
1. Save to `localStorage.setItem('lang', 'ja')`
2. Reload the page
3. All `t()` calls now return Japanese

---

## 📝 Step 2: Extract current strings

### Find all keys

```bash
# List all keys in i18n.js
grep -oP "(?<=^\s{2})\w+(?=:)" static/i18n.js | sort -u > /tmp/i18n_keys.txt
wc -l /tmp/i18n_keys.txt
# ~200 keys
```

### Group by section

```bash
# Group by first 2 chars (heuristic for section)
cat /tmp/i18n_keys.txt | awk '{print substr($0,1,3)}' | sort | uniq -c
```

Sections typically:
- `app_*` — App metadata
- `nav_*` — Navigation
- `btn_*` — Buttons
- `wizard_*` — Wizard steps
- `model_*` — Model picker
- `template_*` — Template picker
- `error_*` — Error messages
- `success_*` — Success messages
- `status_*` — Job statuses

### Open the file

```bash
# View structure
cat static/i18n.js | head -30
```

---

## 🌐 Step 3: Add your language

### Add a new section to `i18n.js`

```javascript
window.I18N = {
  th: { /* ... existing ... */ },
  en: { /* ... existing ... */ },
  ja: {  // <-- ADD THIS
    // App metadata
    app_name: "AutoSu Studio",
    app_tagline: "AI字幕で動画を変換",
    
    // Navigation
    nav_home: "ホーム",
    nav_gallery: "ギャラリー",
    nav_history: "履歴",
    nav_dashboard: "ダッシュボード",
    nav_logout: "ログアウト",
    
    // Buttons
    btn_new_job: "📤 新規ジョブ",
    btn_upload: "📤 アップロード",
    btn_start: "🚀 字幕開始",
    btn_cancel: "キャンセル",
    btn_retry: "🔄 再試行",
    btn_download: "⬇️ ダウンロード",
    btn_delete: "🗑️ 削除",
    btn_save: "保存",
    btn_close: "閉じる",
    
    // ... continue for all 200+ keys
  },
};
```

### Pro tip: use the same keys

**MUST** use the same keys as TH and EN. Don't add or remove keys.

```javascript
// ❌ WRONG — adds a new key not in TH/EN
ja: {
  nav_home: "ホーム",
  nav_homepage: "ホームページ",  // <-- not in TH/EN, will fail validation
}

// ✅ RIGHT — same keys as TH/EN
ja: {
  nav_home: "ホーム",  // matches key in TH/EN
}
```

### Strings with placeholders

Some strings have `{variable}` placeholders. Translate but keep the placeholder:

```javascript
th: {
  job_status_done: "✅ เสร็จแล้ว {filename}",
},
en: {
  job_status_done: "✅ Done: {filename}",
},
ja: {
  job_status_done: "✅ 完了: {filename}",  // <-- keep {filename}
}
```

---

## 🌏 Step 4: Update the language switcher

### Add the option

```html
<!-- static/index.html, in the header -->
<select id="lang-switcher">
  <option value="th">🇹🇭 ไทย</option>
  <option value="en">🇬🇧 English</option>
  <option value="ja">🇯🇵 日本語</option>  <!-- ADD -->
</select>
```

### Verify language loading

```javascript
// In app.js, the language switcher handler:
const langSwitcher = document.getElementById('lang-switcher');
langSwitcher.addEventListener('change', (e) => {
  localStorage.setItem('lang', e.target.value);
  location.reload();
});

// On load:
const currentLang = localStorage.getItem('lang') || 'th';
langSwitcher.value = currentLang;
```

---

## 🧪 Step 5: Test

### Manual checklist

- [ ] Open app in browser
- [ ] Select new language from dropdown
- [ ] Page reloads
- [ ] All UI text shows in new language
- [ ] No keys showing as raw `key_name` (means missing translation)
- [ ] Switch back to TH/EN — original works
- [ ] Refresh — language persists (localStorage)

### Find missing keys

```javascript
// In browser DevTools console:
// After loading the page, run:
const lang = 'ja';
const th = window.I18N.th;
const target = window.I18N[lang];

const missing = [];
for (const key of Object.keys(th)) {
  if (!target[key] || target[key] === th[key]) {
    missing.push(key);
  }
}
console.log('Missing/untranslated keys:', missing);
```

### Visual check

- Take a screenshot of each main page in the new language
- Verify line breaks work (Thai/Chinese don't have spaces)
- Verify right-to-left (if RTL language like Arabic — needs more work)

---

## 📚 Step 6: Update documentation

### CHANGELOG.md

```markdown
## [v1.x.y] - YYYY-MM-DD

### Added
- **Japanese (ja) UI translation** — 200+ strings
```

### GLOSSARY.md (if new terms)

```markdown
### Japanese
ISO 639-1: `ja`. Used for Japanese UI translation. RTL: no.
```

### README.md (add to feature list)

```markdown
### Supported Languages

- 🇹🇭 Thai (default)
- 🇬🇧 English
- 🇯🇵 Japanese (new!)
```

---

## ✅ Final checklist

- [ ] New language added to `i18n.js` with all 200+ keys
- [ ] All keys match TH/EN keys (no additions, no removals)
- [ ] Placeholders preserved in translations
- [ ] Language switcher updated
- [ ] Manual test: all pages render in new language
- [ ] No raw keys showing (means missing translations)
- [ ] localStorage persistence works
- [ ] CHANGELOG.md updated
- [ ] README.md updated (feature list)
- [ ] Screenshots taken for visual review

---

## 🌏 Special considerations

### Right-to-left languages (Arabic, Hebrew)

**Not currently supported.** Would require:
- `dir="rtl"` on `<html>` element
- CSS adjustments (margins, paddings, icons)
- More work — open an issue before attempting

### Languages without spaces (Chinese, Japanese, Thai, Korean)

- Subtitle wrapping needs different logic
- Text alignment: usually left or center, not justified
- Font selection matters (CJK fonts like Noto Sans CJK)

### Language-specific fonts

If you want a language-specific font:

```javascript
// In app.js, the `apply_language` function:
function applyLanguage(lang) {
  document.documentElement.lang = lang;
  
  // Add language-specific class
  document.body.classList.remove('lang-th', 'lang-en', 'lang-ja');
  document.body.classList.add(`lang-${lang}`);
}
```

```css
/* In app.css */
body.lang-ja {
  font-family: 'Noto Sans JP', 'Noto Sans Thai', sans-serif;
}
```

### Date/time formatting

```javascript
// In app.js, when displaying dates:
function formatDate(iso) {
  const date = new Date(iso);
  const lang = localStorage.getItem('lang') || 'th';
  
  return date.toLocaleDateString(lang, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });
}
```

### Number formatting

```javascript
function formatBytes(bytes) {
  const lang = localStorage.getItem('lang') || 'th';
  // ... or just use Intl.NumberFormat
  return new Intl.NumberFormat(lang).format(bytes) + ' B';
}
```

---

## 🆘 Common gotchas

### "Some text shows as `key_name` raw"

A key is missing in your language. Either:
- Add the translation
- Or check if the key exists in TH/EN (if not, it was a bug)

### "Translation has wrong context"

- Ask a native speaker to review
- Some words have multiple meanings (e.g., "run" = execute vs jog)
- "Cancel" = ยกเลิก (stop action) vs ยกเลิกการจอง (cancel reservation)

### "Text overflows the box"

- Thai/Chinese/Japanese characters are wider
- Increase padding or use `text-overflow: ellipsis`
- Test with long strings

### "Pluralization is wrong"

- Some languages have 1, 2, few, many, other (e.g., Arabic)
- Use `Intl.PluralRules`:

```javascript
const pr = new Intl.PluralRules('ja');
const rule = pr.select(count);  // 'other' in Japanese (no plural)
const key = `job_count_${rule}`;
const text = t(key);
```

---

## 🧑‍🤝‍🧑 Getting help with translation

### Where to find translators

- Native speaker in your team
- Pro-translators: Gengo, ProZ, TranslatorsCafe
- Crowdsourcing: Crowdin, POEditor, Transifex
- AI: DeepL, Google Translate (with human review)

### Workflow for high quality

1. **AI first pass** — DeepL/Google for speed
2. **Native review** — human corrects
3. **Context review** — translator sees actual UI screenshots
4. **Test in app** — verify renders correctly
5. **Iterate** — fix issues found in testing

### Files to share with translator

- `static/i18n.js` (source: `th` or `en`)
- Screenshots of each page
- Style guide (e.g., formal vs casual, "you" vs "user's name")

---

## Related Documents

- **ARCHITECTURE.md** — Frontend layer
- **GLOSSARY.md** — UI terms
- **CONTRIBUTING.md** — How to contribute
- **TROUBLESHOOTING.md** — i18n issues

# 🍳 Recipe: Add a New Subtitle Template

> **Goal:** Add a new subtitle style (font, color, position, animation) to the Wizard.
> **Time:** 15-30 minutes
> **Audience:** Designers + developers

---

## 📋 Prerequisites

- [ ] A design vision: what does the template look like?
- [ ] Font available on the system (`fc-list | grep -i <name>`)
- [ ] Test video to render against

---

## 🎯 When to use this recipe

Use this recipe when:
- ✅ You want a new visual style (e.g., "TikTok Yellow", "News Ticker", "Karaoke")
- ✅ A/B testing different subtitle designs
- ✅ User requests a specific style

Don't use this for:
- ❌ Color changes only — edit existing template
- ❌ Font changes only — edit existing template
- ❌ Position changes only — same

---

## 📊 Step 1: Design the template

### Questions to answer

1. **What's the look?** (yellow text on black, white on transparent, karaoke highlight, etc.)
2. **What font?** (Noto Sans Thai, Sarabun, Kanit, etc.)
3. **What size?** (24, 32, 42, 56?)
4. **What color?** (#FFFFFF, #FFFF00, etc.)
5. **What position?** (top, middle, bottom — y% from top)
6. **Background?** (none, semi-transparent black, opaque box)
7. **Border?** (1-3px black outline, glow, shadow)
8. **Animation?** (none, fade in, karaoke, pop, typewriter)

### Document

```
Template ID:  yellow_pop
Display name: Yellow Pop (TikTok Style)
Font:         Noto Sans Thai Bold, 42pt
Color:        #FFEB3B (yellow)
Border:       2px black outline + 4px black shadow
Position:     Bottom 88%
Background:   Semi-transparent black box (opacity 0.6)
Animation:    None (instant)
```

---

## 💻 Step 2: Add template definition

### Open templates file

File: `app/core/autosu_settings.py`

```python
# Find the SUBTITLE_TEMPLATES list
SUBTITLE_TEMPLATES = [
    {
        "id": "yellow_pop",
        "name": {"th": "เหลืองป๊อป", "en": "Yellow Pop"},
        "description": {"th": "TikTok สไตล์", "en": "TikTok style"},
        "preview_color": "#FFEB3B",
        "font_size": 42,
        "font_color": "#FFEB3B",
        "border_color": "#000000",
        "border_width": 2,
        "shadow_color": "#000000",
        "shadow_offset": 4,
        "background_color": "#000000",
        "background_opacity": 60,  # %
        "position_y": 88,  # % from top
        "font_weight": "bold",
        "animation": "none",
    },
    # ... existing templates
    # ADD YOUR NEW TEMPLATE HERE
    {
        "id": "your_template_id",
        # ... fields as above
    },
]
```

### Field reference

| Field | Type | Description | Example |
|---|---|---|---|
| `id` | str | Unique identifier (kebab-case) | `"yellow_pop"` |
| `name` | dict | Display name in TH/EN | `{"th": "เหลือง", "en": "Yellow"}` |
| `description` | dict | Short description in TH/EN | `{"th": "TikTok", "en": "TikTok"}` |
| `preview_color` | str | Color shown in template picker | `"#FFEB3B"` |
| `font_size` | int | Pixel size | `42` |
| `font_color` | str | Hex color | `"#FFEB3B"` |
| `border_color` | str | Hex color for outline | `"#000000"` |
| `border_width` | int | Pixels (0 = no border) | `2` |
| `shadow_color` | str | Hex color for shadow | `"#000000"` |
| `shadow_offset` | int | Pixels (0 = no shadow) | `4` |
| `background_color` | str | Hex color for box behind text | `"#000000"` |
| `background_opacity` | int | 0-100 (0 = transparent, 100 = opaque) | `60` |
| `position_y` | int | Vertical position, % from top (0-100) | `88` |
| `font_weight` | str | "normal" or "bold" | `"bold"` |
| `animation` | str | "none", "fade_in", "pop", "karaoke" | `"none"` |

### Optional: per-language overrides

If Thai needs different font than English:

```python
{
    "id": "yellow_pop",
    "font_thai": "Noto Sans Thai",
    "font_english": "DejaVu Sans",
    # ... other fields
}
```

---

## 🎨 Step 3: Generate ASS output

### How the engine converts template → ASS

The engine reads the template dict and produces an ASS file. If your template uses only standard fields, no code change needed.

### If you need custom ASS logic

Edit `app/core/autosu_engine.py`, function `_write_ass()` or `_ass_style_line()`:

```python
def _ass_style_line(template: dict) -> str:
    """Convert template dict to ASS Style line."""
    font = template.get("font_thai", "Noto Sans Thai")  # default
    size = template.get("font_size", 42)
    color = _ass_color(template["font_color"])
    border = template.get("border_width", 0)
    border_color = _ass_color(template.get("border_color", "#000000"))
    bg = template.get("background_color", "#000000")
    bg_opacity = template.get("background_opacity", 0)
    bg_color = _ass_color(bg)
    # ASS uses alpha as 00 (opaque) - FF (transparent)
    # We use 00-FF where 00=opaque, FF=transparent (opposite of CSS)
    # Convert: ass_alpha = 255 - (bg_opacity * 255 / 100)
    ass_alpha = int(255 - (bg_opacity * 255 / 100))
    
    return (
        f"Style: Default,{font},{size},{color},"
        f"{_ass_color('#FFFFFF')},{bg_color},{ass_alpha},"
        f"{border_color},{border},0,0,0,"
        f"0,100,100,0,0,{template.get('position_y', 88)},"
        f"1,0,2,2"
    )
```

### Test the ASS output

```python
# scripts/test_template.py
from app.core.autosu_settings import SUBTITLE_TEMPLATES
from app.core.autosu_engine import _ass_style_line

for tpl in SUBTITLE_TEMPLATES:
    if tpl["id"] == "your_template_id":
        style = _ass_style_line(tpl)
        print(f"Style line for {tpl['id']}:")
        print(style)
        # Should look like: "Style: Default,Noto Sans Thai,42,&H00FFFFFF,..."
        break
```

---

## 🎬 Step 4: Generate preview MP4

### What is the preview?

When a user picks a template in the Wizard, we show a 5-second preview MP4 with that template's styling applied to a sample text. This is served from `/api/templates/{id}/preview`.

### Generate manually

```bash
# 1. Create a 5-second test video
ffmpeg -f lavfi -i "color=c=blue:s=1080x1920:d=5" -f lavfi -i "sine=frequency=440:duration=5" \
  /tmp/preview_base.mp4

# 2. Create a sample SRT
cat > /tmp/preview.srt <<'EOF'
1
00:00:00,500 --> 00:00:02,000
ทดสอบภาษาไทย
2
00:00:02,500 --> 00:00:04,500
Test English Text
EOF

# 3. Burn with the template's style
# (Use the actual ASS style from Step 3)
ffmpeg -i /tmp/preview_base.mp4 \
  -vf "subtitles=/tmp/preview.srt:force_style='FontName=Noto Sans Thai,FontSize=42,PrimaryColour=&H00FFFFFF,Outline=2,Alignment=2,MarginV=200'" \
  -c:v libx264 -c:a copy /tmp/preview_your_template.mp4

# 4. Verify
ls -la /tmp/preview_your_template.mp4
ffprobe /tmp/preview_your_template.mp4
```

### Auto-generate via API

The app has an endpoint to generate previews on demand:

```bash
# Trigger preview generation
curl -X POST https://freesub.cutdee.com/api/templates/your_template_id/preview

# Or just hit it via GET (auto-generates on first hit, caches)
curl -I https://freesub.cutdee.com/api/templates/your_template_id/preview
# Returns: Content-Type: video/mp4
```

Preview is cached at `/opt/autosu-studio/data/previews/your_template_id.mp4`.

---

## 🌐 Step 5: Update i18n

The template name and description come from the template dict. If you set both `th` and `en`, the UI auto-switches.

Verify:

```javascript
// In static/i18n.js (search for "template" or "yellow")
templates: {
    'your_template_id': {
        th: 'ชื่อภาษาไทย',
        en: 'English Name',
    },
    // ...
}
```

If not already there, add it.

---

## 🧪 Step 6: Test end-to-end

### Manual test

1. Open the app
2. Click "📤 งานใหม่" (New Job)
3. Drag a small MP4
4. In the Wizard, find your new template
5. Click on it — verify preview plays
6. Continue to "Settings" → ensure no error
7. Submit job
8. Wait for done
9. Download MP4
10. Open in VLC — verify subtitles look correct

### Automated test (optional)

```python
# scripts/test_template.py
import subprocess
from app.core.autosu_settings import SUBTITLE_TEMPLATES, AutoSuSettings

def test_template(template_id, test_video, test_srt):
    """Burn a test video with given template, verify output exists."""
    tpl = next((t for t in SUBTITLE_TEMPLATES if t["id"] == template_id), None)
    assert tpl, f"Template {template_id} not found"
    
    # Build ffmpeg filter
    style = (
        f"FontName={tpl.get('font_thai', 'Noto Sans Thai')},"
        f"FontSize={tpl['font_size']},"
        f"PrimaryColour={_ass_to_ffmpeg(tpl['font_color'])},"
        f"Outline={tpl.get('border_width', 0)},"
        f"OutlineColour={_ass_to_ffmpeg(tpl.get('border_color', '#000000'))},"
        f"Alignment=2,"
        f"MarginV={int((100 - tpl.get('position_y', 88)) * 19.2)}"  # 1080p = 1920
    )
    
    output = f"/tmp/test_{template_id}.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-i", test_video,
        "-vf", f"subtitles={test_srt}:force_style='{style}'",
        "-c:v", "libx264",
        output
    ], check=True)
    
    # Verify
    assert os.path.getsize(output) > 1000
    print(f"✓ {template_id}: {output} OK")

# Run
test_template("your_template_id", "/tmp/test.mp4", "/tmp/test.srt")
```

---

## 📚 Step 7: Update documentation

### CHANGELOG.md

```markdown
### Added
- **New template**: `your_template_id` — short description
```

### docs/TEMPLATES.md (if you have one)

```markdown
## your_template_id

| Property | Value |
|---|---|
| Display name | Yellow Pop (TH/EN) |
| Font | Noto Sans Thai Bold, 42pt |
| Color | #FFEB3B |
| Position | Bottom 88% |
| Best for | TikTok, Reels, Shorts |
```

### Take a screenshot

Add to manual/proposal if it showcases the new template:

```bash
# Generate a hero image with the new template
ffmpeg -i /tmp/preview_base.mp4 \
  -vf "subtitles=..." \
  -frames:v 1 \
  /tmp/template_your_id_screenshot.png
```

---

## ✅ Final checklist

- [ ] Template added to `SUBTITLE_TEMPLATES` in `autosu_settings.py`
- [ ] All required fields filled
- [ ] `name` and `description` have both `th` and `en`
- [ ] ASS style line generates correctly
- [ ] Preview MP4 generated and cached
- [ ] Manual test: picker shows template, preview plays, output correct
- [ ] CHANGELOG.md updated
- [ ] GLOSSARY.md updated (if introduces new term)
- [ ] i18n strings added (TH + EN)

---

## 🎨 Design tips

### What works well

| Use case | Recommended |
|---|---|
| TikTok/Reels | Yellow text, black outline, 42pt, bottom 88% |
| News broadcast | White text, black box, 32pt, bottom 80% |
| Educational | White text, semi-transparent black box, 36pt, middle |
| Music video | Karaoke-style (highlight current word) |
| Corporate | Sans serif, conservative, 28pt, bottom 85% |

### Thai-specific

- Use **Noto Sans Thai** or **Sarabun** for best readability
- Font size should be 42+ for 1080p (smaller = unreadable)
- Outline width 2-3px (Thai has many thin strokes, need outline to stand out)
- Background box: 60% opacity (lets you see video through it)

### Common mistakes

| ❌ Don't | ✅ Do |
|---|---|
| Use Comic Sans | Use Noto Sans Thai |
| Use font size < 32 | Use 42+ for 1080p |
| Skip outline | Always have 2px outline for readability |
| Use full opacity background | Use 60% so video is visible |
| Use light text on light background | High contrast always |

---

## 🚨 Common gotchas

### "Font not found" at burn time

The font isn't installed on the system. Fix:

```bash
# Check if font exists
fc-list | grep -i "noto sans thai"

# If not, install
sudo apt install fonts-noto-cjk fonts-noto-core
fc-cache -fv
```

### "Preview MP4 not generated"

Check the preview endpoint is registered:

```python
# In app/routers/autosu.py, look for /templates/{id}/preview
# If missing, add it
```

### "ASS style line has wrong format"

The `_ass_style_line` function expects specific format. If your template adds a new field, you need to update it.

### "Subtitles look wrong in VLC but OK in browser"

VLC uses libass, browser uses different. Test in multiple players.

---

## Related Documents

- **ARCHITECTURE.md** — Engine layer
- **GLOSSARY.md** — ASS, SRT, burn terms
- **TROUBLESHOOTING.md** — ffmpeg issues
- **CONTRIBUTING.md** — How to submit a PR

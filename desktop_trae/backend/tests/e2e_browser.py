"""End-to-end browser test for ClipForge UI.

Runs through:
  1. Open Vite dev URL
  2. Drop a test video file into the dropzone
  3. Verify configure step shows
  4. Click Start -> wait for transcribe -> edit -> export
  5. Capture screenshots at each step
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright


URL = "http://127.0.0.1:5183/"
VIDEO = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\Users\admin\AppData\Local\Temp\clipforge_e2e.mp4")
OUT = Path(r"C:\Users\admin\Documents\codex\autosu-studio\desktop_trae\test-output")


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(viewport={"width": 1280, "height": 820})
        page = await ctx.new_page()

        console_msgs: list[str] = []
        network_errs: list[str] = []

        page.on("console", lambda m: console_msgs.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: console_msgs.append(f"[pageerror] {e}"))
        page.on(
            "response",
            lambda r: (
                network_errs.append(f"{r.status} {r.url}") if r.status >= 400 else None
            ),
        )

        print(f"\n[1] navigate {URL}")
        await page.goto(URL, wait_until="networkidle", timeout=15000)
        await page.wait_for_selector("#dropzone", state="visible", timeout=10000)
        await page.screenshot(path=str(OUT / "01_landing.png"), full_page=True)
        print("    -> screenshot saved: 01_landing.png")

        title = await page.title()
        print(f"    -> title: {title!r}")

        # Step 1: drop file
        print(f"\n[2] upload file {VIDEO}")
        if not VIDEO.exists():
            print(f"!! video not found: {VIDEO}")
            await browser.close()
            return
        await page.locator("#file-input").set_input_files(str(VIDEO))
        await page.wait_for_selector("#panel-config:not(.hidden)", timeout=5000)
        await page.screenshot(path=str(OUT / "02_configure.png"), full_page=True)
        print("    -> screenshot saved: 02_configure.png")

        # Step 2: verify preflight
        preflight_text = await page.locator("#preflight").text_content()
        print(f"    -> preflight: {preflight_text!r}")

        # Step 3: configure: small model, th language, burn=false (faster for smoke)
        print("\n[3] configure: model=tiny, burn=true")
        await page.select_option("#opt-model", "tiny")
        await page.select_option("#opt-lang", "en")
        await page.check("#opt-burn")  # keep burn for full pipeline test

        # Step 4: click Start
        print("\n[4] click Start (upload + transcribe + burn)")
        await page.click("#btn-start")
        await page.wait_for_selector("#panel-progress:not(.hidden)", timeout=5000)
        await page.screenshot(path=str(OUT / "03_uploading.png"), full_page=True)
        print("    -> screenshot saved: 03_uploading.png")

        # Wait for edit panel (state=ready or done)
        print("\n[5] wait for transcribe+burn to complete (up to 180s)...")
        try:
            await page.wait_for_selector("#panel-edit:not(.hidden)", timeout=180000)
            await page.screenshot(path=str(OUT / "04_edit.png"), full_page=True)
            print("    -> screenshot saved: 04_edit.png (edit panel visible)")

            cue_rows = await page.locator("#cue-tbody tr").count()
            print(f"    -> {cue_rows} cue rows in editor")
        except Exception as e:
            print(f"!! edit panel never appeared: {e}")
            await page.screenshot(path=str(OUT / "05_progress_stuck.png"), full_page=True)
            print("    -> screenshot saved: 05_progress_stuck.png")
            stage = await page.locator("#progress-stage").text_content()
            pct = await page.locator("#progress-pct").text_content()
            print(f"    -> stuck at stage={stage!r} pct={pct!r}")

        # Step 6: jump to export
        if await page.locator("#panel-edit:not(.hidden)").count():
            print("\n[6] jump to export panel")
            await page.click("#btn-next-export")
            await page.wait_for_selector("#panel-export:not(.hidden)", timeout=5000)
            await page.screenshot(path=str(OUT / "06_export.png"), full_page=True)
            print("    -> screenshot saved: 06_export.png")

            mp4_href = await page.locator("#btn-export-mp4").get_attribute("href")
            srt_href = await page.locator("#btn-export-srt").get_attribute("href")
            vtt_href = await page.locator("#btn-export-vtt").get_attribute("href")
            print(f"    -> mp4 href: {mp4_href!r}")
            print(f"    -> srt href: {srt_href!r}")
            print(f"    -> vtt href: {vtt_href!r}")

            # Step 7: download MP4 via fetch (Playwright)
            print("\n[7] download MP4")
            base = URL.rstrip("/")
            mp4_url = mp4_href if mp4_href.startswith("http") else base + mp4_href
            resp = await page.request.get(mp4_url)
            mp4_size = len(await resp.body())
            mp4_path = OUT / "downloaded.mp4"
            mp4_path.write_bytes(await resp.body())
            print(f"    -> status={resp.status} size={mp4_size} saved={mp4_path}")

            # Step 8: download SRT
            print("\n[8] download SRT")
            srt_url = srt_href if srt_href.startswith("http") else base + srt_href
            resp = await page.request.get(srt_url)
            srt_text = await resp.text()
            srt_path = OUT / "downloaded.srt"
            srt_path.write_text(srt_text, encoding="utf-8")
            print(f"    -> status={resp.status} bytes={len(srt_text)}")
            print(f"    -> preview: {srt_text[:200]!r}")

            # Step 9: download VTT
            print("\n[9] download VTT")
            vtt_url = vtt_href if vtt_href.startswith("http") else base + vtt_href
            resp = await page.request.get(vtt_url)
            vtt_text = await resp.text()
            vtt_path = OUT / "downloaded.vtt"
            vtt_path.write_text(vtt_text, encoding="utf-8")
            print(f"    -> status={resp.status} bytes={len(vtt_text)}")
            print(f"    -> preview: {vtt_text[:200]!r}")

        # Final: console summary
        print("\n[10] console messages")
        errors = [m for m in console_msgs if "[error]" in m or "[pageerror]" in m]
        warns = [m for m in console_msgs if "[warn]" in m]
        for m in errors:
            print(f"    ERR  {m}")
        for m in warns:
            print(f"    WARN {m}")
        if not errors:
            print("    (no console errors)")

        print("\n[11] network errors (status >= 400)")
        for n in network_errs:
            print(f"    {n}")
        if not network_errs:
            print("    (no network errors)")

        await browser.close()
        print("\nDONE.")


if __name__ == "__main__":
    asyncio.run(main())

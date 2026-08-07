"""Generate a real Thai speech sample using Microsoft edge-tts (free, no auth).

Output: samples/thai_sample.mp3  (~30s Thai news-style narration)
"""
import asyncio
import edge_tts


TEXT = (
    "สวัสดีครับ วันนี้เราจะมาทดสอบระบบถอดเสียงภาษาไทยกัน "
    "โดยใช้โมเดลปัญญาประดิษฐ์ที่พัฒนาขึ้นเพื่อภาษาไทยโดยเฉพาะ "
    "ซึ่งจะช่วยให้การถอดเสียงมีความแม่นยำสูง "
    "และรองรับคำศัพท์ภาษาไทยได้หลากหลาย "
    "ไม่ว่าจะเป็นภาษาพูดทั่วไป ภาษาทางการ หรือศัพท์เฉพาะทาง "
    "ระบบนี้สามารถทำงานได้บนเครื่องคอมพิวเตอร์สเปกทั่วไป "
    "และยังรองรับการประมวลผลแบบเรียลไทม์อีกด้วย"
)


async def main() -> None:
    out = "samples/thai_sample.mp3"
    # th-TH-PremwadeeNeural is a natural Thai male voice
    communicate = edge_tts.Communicate(TEXT, voice="th-TH-PremwadeeNeural")
    await communicate.save(out)
    print(f"saved {out}")


if __name__ == "__main__":
    asyncio.run(main())
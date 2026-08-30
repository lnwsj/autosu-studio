"""Job runner — orchestrates probe -> transcribe -> burn pipeline in background."""
from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path

from .burn import burn_subtitles
from .probe import resolve_ffmpeg, resolve_ffprobe
from .srt import cues_to_srt
from .transcribe import get_engine

logger = logging.getLogger(__name__)


class JobRunner:
    def __init__(self, store, settings):
        self.store = store
        self.settings = settings
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self._cancelled: set[str] = set()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="clipforge-runner")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    def schedule(self, **kwargs) -> None:
        self._queue.put_nowait(kwargs)

    def cancel(self, job_id: str) -> None:
        self._cancelled.add(job_id)

    async def _loop(self) -> None:
        while True:
            try:
                item = await self._queue.get()
            except asyncio.CancelledError:
                return
            try:
                await self._run(**item)
            except Exception as e:
                logger.exception("runner task crashed: %s", e)
            finally:
                self._queue.task_done()

    async def _extract_audio(self, video_path: str, out_path: str, ffmpeg: str) -> None:
        cmd = [
            ffmpeg, "-y",
            "-i", video_path,
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            out_path,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"audio extract failed: {stderr.decode(errors='ignore')[-300:]}")

    async def _run(self, job_id: str, video_path: str, model: str,
                   language: str, burn: bool) -> None:
        settings = self.settings
        store = self.store
        try:
            ffmpeg = resolve_ffmpeg(settings.ffmpeg_path)
            ffprobe = resolve_ffprobe(settings.ffprobe_path, ffmpeg)
        except FileNotFoundError as e:
            await store.update(job_id, state="failed", error=str(e))
            return

        if job_id in self._cancelled:
            await store.update(job_id, state="cancelled")
            return

        await store.update(job_id, state="probing", progress=0.02, stage="probing")
        info = None
        try:
            from .probe import probe
            info = probe(video_path, ffmpeg_path=ffmpeg, ffprobe_path=ffprobe)
            await store.update(
                job_id, duration_sec=info.duration_sec, has_audio=info.has_audio,
            )
        except Exception as e:
            logger.warning("probe failed: %s", e)

        if info and not info.has_audio:
            await store.update(
                job_id, state="failed",
                error="video has no audio track — cannot transcribe",
            )
            return

        await store.update(job_id, state="extracting_audio", progress=0.05, stage="extracting audio")
        await store.log_line(job_id, "extracting audio track")
        work_dir = settings.work_dir / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        audio_path = str(work_dir / "audio.wav")
        try:
            await self._extract_audio(video_path, audio_path, ffmpeg)
        except Exception as e:
            await store.update(job_id, state="failed", error=str(e))
            return

        await store.update(job_id, state="transcribing", progress=0.1, stage="transcribing")
        await store.log_line(job_id, f"loading whisper model={model}")
        engine = get_engine(model_name=model, models_dir=str(settings.whisper_models_dir))

        main_loop = asyncio.get_running_loop()

        def on_progress(pct: float, msg: str) -> None:
            async def _do():
                await store.update(
                    job_id, progress=0.1 + 0.55 * pct, stage="transcribing", message=msg,
                )
                await store.log_line(job_id, msg)
            try:
                asyncio.run_coroutine_threadsafe(_do(), main_loop)
            except Exception:
                pass

        try:
            cues = await asyncio.to_thread(
                engine.transcribe, audio_path, language, on_progress,
            )
        except Exception as e:
            logger.exception("transcribe failed: %s", e)
            await store.update(job_id, state="failed", error=f"transcribe: {e}")
            return

        cues_dicts = [c.to_dict() for c in cues]
        srt_path = str(settings.output_dir / f"{job_id}.srt")
        Path(srt_path).write_text(cues_to_srt(cues_dicts), encoding="utf-8")

        await store.update(
            job_id,
            state="ready" if not burn else "burning",
            progress=0.65 if burn else 1.0,
            stage=("burning" if burn else "ready"),
            cue_count=len(cues_dicts),
            cues=cues_dicts,
            srt_path=srt_path,
        )
        await store.log_line(job_id, f"transcribed {len(cues_dicts)} cues")

        if not burn:
            return

        await store.update(job_id, progress=0.7, stage="burning")
        ass_template = Path(__file__).resolve().parent.parent / "templates" / "burn.ass"
        output_path = str(settings.output_dir / f"{job_id}.mp4")

        def on_burn(pct: float, msg: str) -> None:
            async def _do():
                await store.update(
                    job_id, progress=0.7 + 0.3 * pct, stage="burning", message=msg,
                )
                await store.log_line(job_id, msg)
            try:
                asyncio.run_coroutine_threadsafe(_do(), main_loop)
            except Exception:
                pass

        try:
            await burn_subtitles(
                video_path=video_path,
                cues=cues_dicts,
                output_path=output_path,
                ffmpeg_path=ffmpeg,
                ass_template=ass_template,
                progress=on_burn,
            )
        except Exception as e:
            logger.exception("burn failed: %s", e)
            await store.update(job_id, state="failed", error=f"burn: {e}")
            return

        await store.update(
            job_id,
            state="done",
            progress=1.0,
            stage="done",
            output_path=output_path,
        )
        await store.log_line(job_id, "job complete")

        # cleanup intermediate audio
        try:
            Path(audio_path).unlink(missing_ok=True)
        except Exception:
            pass

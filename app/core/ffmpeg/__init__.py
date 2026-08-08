"""FFmpeg utilities — path resolution + subprocess runner + ffprobe metadata.

Public API re-exported here for backward compatibility:
- ``get_ffmpeg_path()`` / ``get_ffprobe_path()`` — path resolution
- ``set_runtime_paths(ffmpeg, ffprobe)`` — override at runtime
- ``run_cmd(cmd, ...)`` — run ffmpeg/ffprobe with timeout/cancel/hwaccel
- ``ffprobe_json(path)`` — raw ffprobe JSON
- ``get_video_info(path)`` — typed ``VideoInfo``
- ``has_audio_stream(path)`` — quick boolean

Modules:
- ``paths`` — ffmpeg/ffprobe binary location
- ``runner`` — subprocess execution + ffprobe JSON parsing
"""
from .paths import (
    get_ffmpeg_path,
    get_ffprobe_path,
    set_runtime_paths,
)
from .runner import (
    ffprobe_json,
    get_video_info,
    has_audio_stream,
    run_cmd,
)

__all__ = [
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "set_runtime_paths",
    "run_cmd",
    "ffprobe_json",
    "get_video_info",
    "has_audio_stream",
]

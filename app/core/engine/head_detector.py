"""AutoSu engine — karaoke head-anchored subtitle positioning.

Uses MediaPipe BlazeFace to detect a head's Y position per cue so subtitles
can be placed just above the speaker's head. Best-effort: if the model
is missing or detection fails, falls back to a fixed 180px from the top.
"""
from __future__ import annotations

from pathlib import Path

from ...config import APP_DIR

_HEAD_MODEL_PATH = APP_DIR / "core" / "face_model" / "blaze_face.tflite"
_head_detector = None  # lazy-init singleton
_head_detector_failed = False


def log_cb_once(msg: str) -> None:
    """Stub: replaced at runtime by _install_head_detector_logger()."""
    return None


def _install_head_detector_logger(emit):
    """Install a one-time log emitter used by lazy helpers above."""
    global log_cb_once
    log_cb_once = emit  # type: ignore


def _get_head_detector():
    """Return a cached mediapipe FaceDetector or None if unavailable.

    Best-effort: gracefully returns None on any failure (no model, no lib, etc.)
    so the rest of the engine still works.
    """
    global _head_detector, _head_detector_failed
    if _head_detector is not None or _head_detector_failed:
        return _head_detector
    if not _HEAD_MODEL_PATH.exists():
        log_cb_once(f"[AutoSu] head detector model not found: {_HEAD_MODEL_PATH}")
        _head_detector_failed = True
        return None
    try:
        import mediapipe as mp  # type: ignore
        from mediapipe.tasks import python as _mp_python  # type: ignore
        from mediapipe.tasks.python import vision as _mp_vision  # type: ignore
        options = _mp_vision.FaceDetectorOptions(
            base_options=_mp_python.BaseOptions(model_asset_path=str(_HEAD_MODEL_PATH)),
            running_mode=_mp_vision.RunningMode.IMAGE,
            min_detection_confidence=0.4,
        )
        _head_detector = _mp_vision.FaceDetector.create_from_options(options)
        log_cb_once(f"[AutoSu] head detector ready (BlazeFace, model={_HEAD_MODEL_PATH.name})")
        return _head_detector
    except Exception as exc:
        log_cb_once(f"[AutoSu][WARN] head detector init failed: {exc}")
        _head_detector_failed = True
        return None


def detect_head_positions(
    video_path: Path,
    cues: list[tuple[float, float, str]],
    *,
    log=None,
) -> list[tuple[float, float, int]]:
    """For each cue, return (start, end, top_of_head_y_px) using a face detector.

    Best-effort: if no head is found, returns the fallback 180px from top.
    """
    if log is None:
        log = lambda m: None
    detector = _get_head_detector()
    if detector is None:
        return [(s, e, 180) for s, e, _ in cues]

    try:
        import cv2  # type: ignore
        import mediapipe as mp  # type: ignore
    except Exception as exc:
        log(f"[AutoSu][WARN] head detect skipped (cv2/mp missing): {exc}")
        return [(s, e, 180) for s, e, _ in cues]

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        log(f"[AutoSu][WARN] head detect skipped (cannot open {video_path})")
        return [(s, e, 180) for s, e, _ in cues]
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
    cap.release()

    sample_times: list[float] = []
    for s, e, _ in cues:
        sample_times.append(float(s))
        sample_times.append(float(s) + max(0.1, (float(e) - float(s)) / 2.0))
    sample_times = sorted(set(round(t, 2) for t in sample_times))

    time_to_y: dict[float, int] = {}
    for t in sample_times:
        cap = cv2.VideoCapture(str(video_path))
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ret, frame = cap.read()
        cap.release()
        if not ret or frame is None:
            continue
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = detector.detect(mp_image)
            if result.detections:
                det = max(result.detections, key=lambda d: (d.bounding_box.width * d.bounding_box.height))
                y = max(20, int(det.bounding_box.origin_y) - 10)
                y = int(y * height / frame.shape[0])
                time_to_y[t] = y
            else:
                time_to_y[t] = 180
        except Exception as exc:
            log(f"[AutoSu][WARN] head detect frame@t={t:.1f}s failed: {exc}")
            time_to_y[t] = 180

    n_heads = sum(1 for v in time_to_y.values() if v != 180)
    log(f"[AutoSu] head detect: {n_heads}/{len(time_to_y)} frames had a face, fallback=180px for rest")

    out: list[tuple[float, float, int]] = []
    sample_keys = sorted(time_to_y.keys())
    for s, e, _text in cues:
        if not sample_keys:
            out.append((s, e, 180))
            continue
        nearest = min(sample_keys, key=lambda t: abs(t - float(s)))
        out.append((s, e, time_to_y[nearest]))
    return out

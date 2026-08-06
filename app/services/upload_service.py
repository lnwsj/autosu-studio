"""Owner-scoped, manifest-backed chunk upload storage.

The browser receives only an opaque upload id.  Absolute server paths stay
inside this module and are resolved again only after ownership and completion
checks.  Each chunk is size-checked against the original upload declaration so
the 500 MiB limit cannot be bypassed by lying during ``/init``.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..config import UPLOAD_DIR, settings


ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".mts"}
_manifest_lock = threading.RLock()


class UploadError(RuntimeError):
    def __init__(self, code: str, status_code: int = 400):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class UploadArtifact:
    upload_id: str
    path: Path
    filename: str
    size: int
    sha256: str


def safe_filename(value: str) -> str:
    raw = Path(str(value or "")).name.strip()
    safe = "".join(ch if (ch.isalnum() or ch in "-_. ") else "_" for ch in raw).strip(" .")
    if not safe or len(safe) > 180:
        raise UploadError("invalid_filename")
    suffix = Path(safe).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise UploadError("unsupported_file_extension")
    return safe


def canonical_upload_id(value: str) -> str:
    try:
        parsed = uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise UploadError("upload_not_found", 404) from exc
    return str(parsed)


def _base_dir(user_id: int, upload_id: str) -> Path:
    canonical = canonical_upload_id(upload_id)
    return UPLOAD_DIR / str(int(user_id)) / canonical


def _manifest_path(user_id: int, upload_id: str) -> Path:
    return _base_dir(user_id, upload_id) / "manifest.json"


def _write_manifest(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _read_manifest(user_id: int, upload_id: str) -> tuple[Path, dict]:
    path = _manifest_path(user_id, upload_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        raise UploadError("upload_not_found", 404) from exc
    if int(data.get("user_id", -1)) != int(user_id) or data.get("upload_id") != canonical_upload_id(upload_id):
        raise UploadError("upload_not_found", 404)
    return path, data


def init_upload(*, user_id: int, filename: str, size: int) -> dict:
    clean_name = safe_filename(filename)
    expected_size = int(size)
    if expected_size <= 0:
        raise UploadError("invalid_file_size")
    if expected_size > settings.upload_max_bytes:
        raise UploadError("file_too_large", 413)
    upload_id = str(uuid.uuid4())
    chunk_size = min(settings.upload_chunk_bytes, expected_size)
    expected_chunks = int(math.ceil(expected_size / chunk_size))
    base = _base_dir(user_id, upload_id)
    base.mkdir(parents=True, exist_ok=False)
    manifest = {
        "upload_id": upload_id,
        "user_id": int(user_id),
        "filename": clean_name,
        "expected_size": expected_size,
        "chunk_size": chunk_size,
        "expected_chunks": expected_chunks,
        "chunks": {},
        "status": "uploading",
        "created_at": int(time.time()),
    }
    _write_manifest(base / "manifest.json", manifest)
    return {
        "upload_id": upload_id,
        "chunk_size": chunk_size,
        "expected_chunks": expected_chunks,
        "max_size": settings.upload_max_bytes,
        "filename": clean_name,
    }


def store_chunk(*, user_id: int, upload_id: str, index: int, body: bytes) -> dict:
    with _manifest_lock:
        manifest_path, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") != "uploading":
            raise UploadError("upload_not_writable", 409)
        expected_chunks = int(manifest["expected_chunks"])
        if index < 0 or index >= expected_chunks:
            raise UploadError("chunk_index_out_of_range")
        expected_size = int(manifest["chunk_size"])
        if index == expected_chunks - 1:
            expected_size = int(manifest["expected_size"]) - (index * int(manifest["chunk_size"]))
        if len(body) != expected_size:
            raise UploadError("chunk_size_mismatch")
        digest = hashlib.sha256(body).hexdigest()
        key = str(index)
        previous = (manifest.get("chunks") or {}).get(key)
        if previous:
            if int(previous.get("size", -1)) == len(body) and previous.get("sha256") == digest:
                return {"upload_id": manifest["upload_id"], "index": index, "received": len(body), "sha256": digest, "duplicate": True}
            raise UploadError("chunk_conflict", 409)
        chunk_path = manifest_path.parent / f"chunk_{index:06d}.part"
        tmp_path = chunk_path.with_suffix(".tmp")
        tmp_path.write_bytes(body)
        tmp_path.replace(chunk_path)
        manifest.setdefault("chunks", {})[key] = {"size": len(body), "sha256": digest}
        manifest["updated_at"] = int(time.time())
        _write_manifest(manifest_path, manifest)
        return {"upload_id": manifest["upload_id"], "index": index, "received": len(body), "sha256": digest, "duplicate": False}


def complete_upload(*, user_id: int, upload_id: str) -> UploadArtifact:
    with _manifest_lock:
        manifest_path, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") in {"complete", "claiming", "used"}:
            return resolve_completed(user_id=user_id, upload_id=upload_id)
        if manifest.get("status") != "uploading":
            raise UploadError("upload_not_completable", 409)
        expected_chunks = int(manifest["expected_chunks"])
        if set((manifest.get("chunks") or {}).keys()) != {str(i) for i in range(expected_chunks)}:
            raise UploadError("upload_incomplete", 409)
        target_dir = manifest_path.parent / "file"
        target_dir.mkdir(exist_ok=True)
        target = target_dir / str(manifest["filename"])
        tmp = target.with_suffix(target.suffix + ".assembling")
        total = 0
        digest = hashlib.sha256()
        try:
            with tmp.open("wb") as output:
                for index in range(expected_chunks):
                    chunk = manifest_path.parent / f"chunk_{index:06d}.part"
                    try:
                        data = chunk.read_bytes()
                    except OSError as exc:
                        raise UploadError("upload_incomplete", 409) from exc
                    expected = (manifest.get("chunks") or {})[str(index)]
                    if len(data) != int(expected["size"]) or hashlib.sha256(data).hexdigest() != expected["sha256"]:
                        raise UploadError("chunk_integrity_mismatch", 409)
                    output.write(data)
                    digest.update(data)
                    total += len(data)
        except UploadError:
            tmp.unlink(missing_ok=True)
            raise
        if total != int(manifest["expected_size"]) or total > settings.upload_max_bytes:
            tmp.unlink(missing_ok=True)
            raise UploadError("assembled_size_mismatch", 409)
        tmp.replace(target)
        for index in range(expected_chunks):
            (manifest_path.parent / f"chunk_{index:06d}.part").unlink(missing_ok=True)
        manifest.update({"status": "complete", "size": total, "sha256": digest.hexdigest(), "completed_at": int(time.time())})
        _write_manifest(manifest_path, manifest)
        return UploadArtifact(manifest["upload_id"], target, str(manifest["filename"]), total, digest.hexdigest())


def resolve_completed(*, user_id: int, upload_id: str) -> UploadArtifact:
    _, manifest = _read_manifest(user_id, upload_id)
    if manifest.get("status") not in {"complete", "claiming", "used"}:
        raise UploadError("upload_not_complete", 409)
    target = _base_dir(user_id, upload_id) / "file" / str(manifest["filename"])
    try:
        target.relative_to(_base_dir(user_id, upload_id))
    except ValueError as exc:
        raise UploadError("upload_not_found", 404) from exc
    if not target.is_file() or target.stat().st_size != int(manifest.get("size", -1)):
        raise UploadError("upload_artifact_missing", 410)
    return UploadArtifact(str(manifest["upload_id"]), target, str(manifest["filename"]), int(manifest["size"]), str(manifest["sha256"]))


def claim_for_job(*, user_id: int, upload_id: str) -> UploadArtifact:
    with _manifest_lock:
        manifest_path, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") != "complete":
            raise UploadError("upload_already_used", 409)
        artifact = resolve_completed(user_id=user_id, upload_id=upload_id)
        manifest["status"] = "claiming"
        manifest["claimed_at"] = int(time.time())
        _write_manifest(manifest_path, manifest)
        return artifact


def mark_used(*, user_id: int, upload_id: str, job_id: str) -> None:
    with _manifest_lock:
        path, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") != "claiming":
            raise UploadError("upload_claim_lost", 409)
        manifest.update({"status": "used", "job_id": str(job_id), "used_at": int(time.time())})
        _write_manifest(path, manifest)


def release_claim(*, user_id: int, upload_id: str) -> None:
    with _manifest_lock:
        path, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") == "claiming":
            manifest["status"] = "complete"
            manifest.pop("claimed_at", None)
            _write_manifest(path, manifest)


def abort_upload(*, user_id: int, upload_id: str) -> bool:
    with _manifest_lock:
        _, manifest = _read_manifest(user_id, upload_id)
        if manifest.get("status") in {"claiming", "used"}:
            raise UploadError("upload_in_use", 409)
        shutil.rmtree(_base_dir(user_id, upload_id), ignore_errors=False)
        return True


__all__ = [
    "UploadArtifact", "UploadError", "abort_upload", "claim_for_job",
    "complete_upload", "init_upload", "mark_used", "release_claim",
    "resolve_completed", "safe_filename", "store_chunk",
]

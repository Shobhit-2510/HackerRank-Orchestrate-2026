"""Media retrieval and keyframe extraction for JPG images and MP4 videos."""

from __future__ import annotations

import base64
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from .models import KeyframeSpec


class MediaExtractionError(RuntimeError):
    """Raised when media is missing, corrupt, or cannot be decoded."""


def extract_jpg_frame(file_path: Path) -> KeyframeSpec:
    """Read a JPG/JPEG image file and encode as base64."""
    if not file_path.exists() or not file_path.is_file():
        raise MediaExtractionError(f"Image file not found: {file_path}")
    data = file_path.read_bytes()
    if not data:
        raise MediaExtractionError(f"Image file is empty: {file_path}")
    b64 = base64.b64encode(data).decode("ascii")
    return KeyframeSpec(label="image", timestamp_ms=None, image_b64=b64, mime_type="image/jpeg")


def _extract_with_cv2(file_path: Path, dropoff_ms: list[int]) -> list[KeyframeSpec]:
    import cv2  # type: ignore

    cap = cv2.VideoCapture(str(file_path))
    if not cap.isOpened():
        raise MediaExtractionError(f"OpenCV could not open video: {file_path}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        duration_ms = int((frame_count / fps) * 1000) if fps > 0 and frame_count > 0 else 10000

        targets: list[tuple[str, int]] = [
            ("hook", 0),
            ("body", max(0, duration_ms // 2)),
        ]
        for idx, ts in enumerate(dropoff_ms):
            targets.append((f"dropoff_{idx}" if idx > 0 else "dropoff", max(0, ts)))
        targets.append(("cta", max(0, duration_ms - 1000)))

        keyframes: list[KeyframeSpec] = []
        for label, ts_ms in targets:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts_ms))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            enc_ok, buf = cv2.imencode(".jpg", frame)
            if not enc_ok:
                continue
            b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            keyframes.append(KeyframeSpec(label=label, timestamp_ms=ts_ms, image_b64=b64))
        if not keyframes:
            raise MediaExtractionError(f"No valid frames decoded from video: {file_path}")
        return keyframes
    finally:
        cap.release()


def _extract_with_ffmpeg(file_path: Path, dropoff_ms: list[int]) -> list[KeyframeSpec]:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise MediaExtractionError("ffmpeg binary not found on PATH.")

    targets: list[tuple[str, int]] = [("hook", 0), ("body", 5000)]
    for idx, ts in enumerate(dropoff_ms):
        targets.append((f"dropoff_{idx}" if idx > 0 else "dropoff", max(0, ts)))
    targets.append(("cta", 10000))

    keyframes: list[KeyframeSpec] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for idx, (label, ts_ms) in enumerate(targets):
            out_jpg = Path(tmpdir) / f"frame_{idx}.jpg"
            sec = f"{ts_ms / 1000.0:.3f}"
            cmd = [
                ffmpeg_bin,
                "-y",
                "-ss",
                sec,
                "-i",
                str(file_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(out_jpg),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if proc.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size > 0:
                b64 = base64.b64encode(out_jpg.read_bytes()).decode("ascii")
                keyframes.append(KeyframeSpec(label=label, timestamp_ms=ts_ms, image_b64=b64))
    if not keyframes:
        raise MediaExtractionError(f"ffmpeg could not extract frames from: {file_path}")
    return keyframes


def extract_mp4_keyframes(
    file_path: Path, dropoff_ms: Optional[list[int]] = None
) -> list[KeyframeSpec]:
    """Extract hook, body, dropoff, and CTA keyframes from an MP4 video."""
    if not file_path.exists() or not file_path.is_file():
        raise MediaExtractionError(f"Video file not found: {file_path}")
    if file_path.stat().st_size == 0:
        raise MediaExtractionError(f"Video file is empty: {file_path}")

    drop_list = dropoff_ms or []
    try:
        import cv2  # noqa: F401

        return _extract_with_cv2(file_path, drop_list)
    except ImportError:
        if shutil.which("ffmpeg"):
            return _extract_with_ffmpeg(file_path, drop_list)
        raise MediaExtractionError(
            "Neither OpenCV (cv2) nor ffmpeg is available for MP4 frame extraction."
        )

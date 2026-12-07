"""FFmpeg helpers: probing, watermark-region math, and process execution.

Kept dependency-free on purpose so the service stays light enough to run on
small hosts. The watermark is a static overlay, so all we need is its box.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


class ProcessingError(RuntimeError):
    """Raised when ffmpeg/ffprobe cannot complete a step."""


def ffprobe(path: str | Path) -> dict:
    """Return basic stream info for a video file."""
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
    except FileNotFoundError as exc:
        raise ProcessingError("ffprobe not found. Install ffmpeg.") from exc
    except subprocess.CalledProcessError as exc:
        raise ProcessingError(f"ffprobe failed: {exc.output}") from exc

    data = json.loads(out or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ProcessingError("No video stream found in the uploaded file.")

    fps = 0.0
    try:
        num, den = (video.get("avg_frame_rate") or "0/1").split("/")
        if float(den):
            fps = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        pass

    duration = 0.0
    try:
        duration = float(data.get("format", {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        pass

    return {
        "width": int(video["width"]),
        "height": int(video["height"]),
        "duration": duration,
        "fps": round(fps, 3),
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def compute_box(
    width: int, height: int, corner: str = "bottom-right", scale: float = 0.14
) -> tuple[int, int, int, int]:
    """Return (x, y, w, h) for the watermark box, kept 1px inside the frame.

    `scale` is the box side as a fraction of the shorter frame dimension.
    """
    scale = min(0.5, max(0.03, float(scale)))
    size = int(min(width, height) * scale)
    size = max(8, min(size, min(width, height) // 2))
    margin = max(2, int(size * 0.12))

    x = margin if "left" in corner else width - size - margin
    y = margin if "top" in corner else height - size - margin

    # delogo needs a little border to interpolate from
    x = max(1, min(x, width - size - 2))
    y = max(1, min(y, height - size - 2))
    return int(x), int(y), int(size), int(size)


def box_from_norm(width: int, height: int, nx: float, ny: float, nw: float, nh: float):
    """Convert a normalized (0..1) box into pixel coordinates, clamped inside the frame."""
    nx = min(1.0, max(0.0, float(nx)))
    ny = min(1.0, max(0.0, float(ny)))
    nw = min(1.0 - nx, max(0.0, float(nw)))
    nh = min(1.0 - ny, max(0.0, float(nh)))

    w = max(4, min(int(round(nw * width)), width - 2))
    h = max(4, min(int(round(nh * height)), height - 2))
    x = max(1, min(int(round(nx * width)), width - w - 1))
    y = max(1, min(int(round(ny * height)), height - h - 1))
    return x, y, w, h


def run_ffmpeg(cmd: list[str], duration: float, on_progress=None) -> None:
    """Run ffmpeg and stream `-progress pipe:1` updates to `on_progress(0..1)`."""
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    tail: list[str] = []
    assert proc.stdout is not None
    try:
        for raw in proc.stdout:
            line = raw.strip()
            tail.append(line)
            if len(tail) > 60:
                tail.pop(0)

            seconds = _parse_progress(line)
            if seconds is not None and duration > 0 and on_progress:
                on_progress(max(0.0, min(0.99, seconds / duration)))

        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()

    if proc.returncode != 0:
        raise ProcessingError("ffmpeg failed:\n" + "\n".join(tail[-25:]))
    if on_progress:
        on_progress(1.0)


def _parse_progress(line: str):
    # ffmpeg reports microseconds in out_time_us/out_time_ms
    if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
        try:
            return int(line.split("=", 1)[1]) / 1_000_000
        except ValueError:
            return None
    if line.startswith("out_time="):
        try:
            h, m, s = line.split("=", 1)[1].split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
        except (ValueError, IndexError):
            return None
    return None

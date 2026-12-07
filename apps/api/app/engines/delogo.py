"""Delogo engine: ffmpeg interpolates the watermark box from surrounding pixels.

Fast, CPU-only, and the best default when the area behind the sparkle is not
too detailed. On busy backgrounds it smears rather than reconstructs.
"""

from __future__ import annotations

from ..video import compute_box, run_ffmpeg


class DelogoEngine:
    name = "delogo"
    label = "Delogo (fast, CPU)"

    def run(self, input_path, output_path, info, options, on_progress):
        box = options.get("box")
        if box:
            x, y, w, h = box
        else:
            x, y, w, h = compute_box(
                info["width"], info["height"],
                options.get("corner", "bottom-right"),
                options.get("scale", 0.14),
            )
        vf = f"delogo=x={x}:y={y}:w={w}:h={h}"
        cmd = [
            "ffmpeg", "-hide_banner", "-y", "-i", str(input_path),
            "-vf", vf,
            "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats",
            str(output_path),
        ]
        run_ffmpeg(cmd, info["duration"], on_progress)

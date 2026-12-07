"""Crop engine: remove the edge strip that holds the watermark, then scale back.

Cheapest and most reliable for a corner logo, but it stretches the whole frame,
so it is a fallback rather than the default.
"""

from __future__ import annotations

from ..video import compute_box, run_ffmpeg


class CropEngine:
    name = "crop"
    label = "Crop (remove edge strip)"

    def run(self, input_path, output_path, info, options, on_progress):
        width, height = info["width"], info["height"]
        corner = options.get("corner", "bottom-right")
        box = options.get("box")
        if box:
            x, y, bw, bh = box
        else:
            x, y, bw, bh = compute_box(
                width, height, corner, options.get("scale", 0.14)
            )

        if "bottom" in corner:
            keep = max(2, y - 2)
            vf = f"crop={width}:{keep}:0:0,scale={width}:{height}:flags=lanczos"
        elif "top" in corner:
            start = min(height - 2, y + bh + 2)
            vf = f"crop={width}:{height - start}:0:{start},scale={width}:{height}:flags=lanczos"
        elif "right" in corner:
            keep = max(2, x - 2)
            vf = f"crop={keep}:{height}:0:0,scale={width}:{height}:flags=lanczos"
        else:
            start = min(width - 2, x + bw + 2)
            vf = f"crop={width - start}:{height}:{start}:0,scale={width}:{height}:flags=lanczos"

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

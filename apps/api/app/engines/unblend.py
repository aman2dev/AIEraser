"""Reverse alpha blending: recover the original pixels under a semi-transparent
white watermark instead of blurring them.

    watermarked = alpha * 255 + (1 - alpha) * original
    original    = (watermarked - alpha * 255) / (1 - alpha)

The mark is assumed to be white (Gemini / Veo sparkles are), so its opacity can
be recovered from the clip itself without a reference matte:

1. For several sampled frames, inpaint the box to get the clean background.
2. Solve alpha = (frame - clean) / (255 - clean) per pixel at full resolution,
   so thin arms and the bright rim of a sparkle are not averaged away.
3. Take the median alpha over time (robust to moving background detail).
4. Un-blend every frame with that alpha map.

The matte itself is never blurred and the result is never painted over with the
inpainted plate: blurring the matte spills alpha onto the background, which on a
dark scene becomes a near-black halo, and painting over pixels is the smeared
"blur" look we are trying to avoid.
"""

from __future__ import annotations

import subprocess
import tempfile

import cv2
import numpy as np

from ..video import ProcessingError

SAMPLE_COUNT = 20
ALPHA_EPS = 0.02
MAX_ALPHA = 0.85
MAX_SAMPLE_SIDE = 1920   # keep native resolution up to this long side
MAX_CLEAN_SIDE = 512     # cap the inpaint ROI so huge boxes stay fast
MAX_INPAINT_RADIUS = 128 # large enough to rebuild a big soft sparkle


def _read_exact(stream, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _grab_frame(path, timestamp: float, width: int, height: int):
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", f"{max(0.0, timestamp):.3f}", "-i", str(path),
        "-frames:v", "1", "-vf", f"scale={width}:{height}:flags=bilinear",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    expected = width * height * 3
    if len(proc.stdout) < expected:
        return None
    return np.frombuffer(proc.stdout[:expected], dtype=np.uint8).reshape(height, width, 3)


def _frame_alpha(frame: np.ndarray, clean: np.ndarray) -> np.ndarray:
    """Per-pixel alpha for one frame from a white-on-background composite.

    Given an estimate of the clean background under the mark:

        alpha = (frame - clean) / (255 - clean)

    Pixels where the background is nearly white (255 - clean small) carry no
    information, so they are marked NaN and ignored by the temporal median.
    """
    frame = frame.astype(np.float32)
    denom = 255.0 - clean
    good = denom.mean(axis=2) > 12.0
    ratio = np.zeros(frame.shape, dtype=np.float32)
    if good.any():
        ratio[good] = ((frame - clean) / np.maximum(denom, 1e-6))[good]
    alpha = ratio.mean(axis=2)
    alpha[~good] = np.nan
    return alpha


def _estimate_alpha(input_path, info, box, intensity: float) -> np.ndarray:
    width, height = info["width"], info["height"]
    x, y, bw, bh = box
    duration = info.get("duration") or 0.0

    # Sample at native resolution (up to a cap) so thin arms and bright rims
    # survive; downscaling the alpha itself was what used to erase them.
    factor = min(1.0, MAX_SAMPLE_SIDE / max(width, height))
    sw = max(8, int(round(width * factor)))
    sh = max(8, int(round(height * factor)))
    sx = int(round(x * factor))
    sy = int(round(y * factor))
    sbw = max(4, int(round(bw * factor)))
    sbh = max(4, int(round(bh * factor)))
    sx = max(0, min(sx, sw - 2))
    sy = max(0, min(sy, sh - 2))
    sbw = max(2, min(sbw, sw - sx))
    sbh = max(2, min(sbh, sh - sy))

    # Inpaint radius: far enough to reach the centre of the mark, but bounded so
    # a single inpaint stays fast.
    radius = int(round(min(sbw, sbh) * 0.75))
    radius = max(4, min(radius, MAX_INPAINT_RADIUS))
    pad = max(16, radius + 12)

    # Work only on a local region around the box, not the whole frame.
    x0, y0 = max(0, sx - pad), max(0, sy - pad)
    x1, y1 = min(sw, sx + sbw + pad), min(sh, sy + sbh + pad)
    roi_w, roi_h = x1 - x0, y1 - y0

    # The inpaint is done once per clip, so it can stay near native resolution.
    # Only very large boxes are downscaled to keep it fast.
    roi_scale = min(1.0, MAX_CLEAN_SIDE / float(max(roi_w, roi_h)))
    ew = max(8, int(round(roi_w * roi_scale)))
    eh = max(8, int(round(roi_h * roi_scale)))
    ex = min(int(round((sx - x0) * roi_scale)), ew - 2)
    ey = min(int(round((sy - y0) * roi_scale)), eh - 2)
    ebw = max(2, int(round(sbw * roi_scale)))
    ebh = max(2, int(round(sbh * roi_scale)))
    ebw = max(1, min(ebw, ew - ex))
    ebh = max(1, min(ebh, eh - ey))
    er = max(3, min(MAX_INPAINT_RADIUS, int(round(min(ebw, ebh) * 0.75))))

    # Dilate the inpaint mask a little so the mark's soft outer glow is not used
    # as context (that contamination makes the estimated opacity too low).
    dil = max(2, int(round(min(ebw, ebh) * 0.08)))
    mx0, my0 = max(0, ex - dil), max(0, ey - dil)
    mx1, my1 = min(ew, ex + ebw + dil), min(eh, ey + ebh + dil)
    small_mask = np.zeros((eh, ew), dtype=np.uint8)
    small_mask[my0:my1, mx0:mx1] = 255

    # Keep only the ROI of each sampled frame. The full frame is decoded by
    # ffmpeg anyway, but storing just the ROI keeps memory tiny.
    rois = []
    for i in range(SAMPLE_COUNT):
        t = duration * (i + 0.5) / SAMPLE_COUNT if duration > 0 else 0.0
        frame = _grab_frame(input_path, t, sw, sh)
        if frame is None:
            continue
        rois.append(frame[y0:y1, x0:x1])
    if not rois:
        raise ProcessingError("Could not sample frames to estimate the watermark.")

    # The mark is static while the background moves, so the temporal median of
    # the ROI keeps the mark and suppresses everything else. Inpainting this one
    # clean plate is far faster than inpainting every sampled frame, and gives a
    # more stable reference.
    median_roi = np.median(np.stack(rois, axis=0), axis=0).astype(np.uint8)
    small = cv2.resize(median_roi, (ew, eh), interpolation=cv2.INTER_AREA)
    clean_small = cv2.inpaint(small, small_mask, er, cv2.INPAINT_TELEA)
    clean = cv2.resize(clean_small.astype(np.float32), (roi_w, roi_h), interpolation=cv2.INTER_LINEAR)

    estimates = [_frame_alpha(roi.astype(np.float32), clean) for roi in rois]

    # Median over time suppresses the remaining (moving) background detail.
    stack = np.stack(estimates, axis=0)
    with np.errstate(all="ignore"):
        alpha_roi = np.nanmedian(stack, axis=0)
    alpha_roi = np.nan_to_num(alpha_roi, nan=0.0)
    alpha_roi = np.clip(alpha_roi * float(intensity), 0.0, MAX_ALPHA)

    alpha_small = np.zeros((sh, sw), dtype=np.float32)
    alpha_small[y0:y1, x0:x1] = alpha_roi

    alpha = cv2.resize(alpha_small, (width, height), interpolation=cv2.INTER_LINEAR)

    # Fade alpha to zero just outside the box. Without this, small estimation
    # errors in the ring get un-blended too and leave a dark halo around the
    # mark. The margin is generous enough to keep the mark's soft outer glow.
    margin = max(3, int(round(0.08 * min(bw, bh))))
    xs = np.arange(width, dtype=np.float32)
    ys = np.arange(height, dtype=np.float32)
    dx = np.maximum(np.maximum(x - xs, xs - (x + bw)), 0.0)
    dy = np.maximum(np.maximum(y - ys, ys - (y + bh)), 0.0)
    win = np.clip(1.0 - dx / margin, 0.0, 1.0)[None, :] * np.clip(1.0 - dy / margin, 0.0, 1.0)[:, None]
    alpha *= win.astype(np.float32)

    # A hard cutoff (rather than a blur) keeps alpha from spilling onto the
    # background, where a faint value would be amplified into a dark outline.
    alpha[alpha < ALPHA_EPS] = 0.0
    return alpha.astype(np.float32)


def _process_video(input_path, output_path, info, alpha: np.ndarray, on_progress):
    width, height = info["width"], info["height"]
    fps = float(info.get("fps") or 30.0)
    duration = float(info.get("duration") or 0.0)
    total = max(1, int(round(duration * fps))) if duration > 0 else 0

    decode = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", str(input_path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    encode = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
        "-r", f"{fps:.6f}", "-i", "pipe:0",
        "-i", str(input_path),
        "-map", "0:v:0", "-map", "1:a?",
        "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-shortest", str(output_path),
    ]

    dec = subprocess.Popen(decode, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    errfile = tempfile.TemporaryFile()
    enc = subprocess.Popen(encode, stdin=subprocess.PIPE, stderr=errfile)

    frame_bytes = width * height * 3
    a = alpha[..., None].astype(np.float32)
    inv = 1.0 - a
    step = max(1, total // 200) if total else 1
    idx = 0

    try:
        assert dec.stdout is not None and enc.stdin is not None
        while True:
            data = _read_exact(dec.stdout, frame_bytes)
            if len(data) < frame_bytes:
                break

            frame = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
            frame_f = frame.astype(np.float32)
            out = (frame_f - a * 255.0) / inv
            out = np.clip(out, 0.0, 255.0).astype(np.uint8)
            enc.stdin.write(out.tobytes())

            idx += 1
            if on_progress and total and idx % step == 0:
                on_progress(min(0.99, idx / total))
    finally:
        dec.wait()
        if enc.stdin:
            enc.stdin.close()
        enc.wait()
        errfile.seek(0)
        err = errfile.read().decode(errors="replace")
        errfile.close()

    if dec.returncode != 0 or enc.returncode != 0:
        raise ProcessingError("Video re-encode failed:\n" + err[-2000:])
    if on_progress:
        on_progress(1.0)


class UnblendEngine:
    name = "unblend"
    label = "Reverse alpha — recover pixels (recommended)"

    def run(self, input_path, output_path, info, options, on_progress):
        box = options.get("box")
        if not box:
            raise ProcessingError(
                "Draw a box around the watermark first, then run the unblend engine."
            )

        if on_progress:
            on_progress(0.02)

        intensity = float(options.get("intensity", 1.0))
        alpha = _estimate_alpha(input_path, info, box, intensity)
        if float(alpha.max()) < 0.03:
            raise ProcessingError(
                "Could not detect a watermark in the box. Draw a tighter box "
                "around the mark, or try the Delogo engine."
            )

        _process_video(input_path, output_path, info, alpha, on_progress)

"""Replicate ProPainter engine (GPU inpainting).

This is intentionally a stub in the MVP so the app never pretends to do
something it cannot. Wire it up in three steps:

  1. pip install replicate
  2. Upload the masked video / images to a ProPainter model on Replicate
  3. Poll the prediction and copy the result URL to `output_path`

The `on_progress` callback already receives 0..1, so progress reporting works
the same as the ffmpeg engines.
"""

from __future__ import annotations

import os

from ..video import ProcessingError


class ReplicateEngine:
    name = "replicate"
    label = "Replicate ProPainter (GPU, best quality)"

    def run(self, input_path, output_path, info, options, on_progress):
        token = os.environ.get("REPLICATE_API_TOKEN", "").strip()
        if not token:
            raise ProcessingError(
                "REPLICATE_API_TOKEN is not set. Add it to your environment to "
                "enable the GPU inpainting engine."
            )
        raise ProcessingError(
            "The Replicate engine is a stub in this MVP. See README > Roadmap "
            "for how to wire ProPainter in."
        )

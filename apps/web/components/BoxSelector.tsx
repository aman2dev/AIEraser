"use client";

import { useEffect, useRef, useState } from "react";

export type Box = { x: number; y: number; w: number; h: number };

/** Starting box, bottom-right. Drag on the frame to match the real watermark. */
export const DEFAULT_BOX: Box = { x: 0.7, y: 0.9, w: 0.25, h: 0.07 };

type Props = {
  src: string;
  value: Box | null;
  onChange: (box: Box) => void;
};

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));

export default function BoxSelector({ src, value, onChange }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const startRef = useRef<{ x: number; y: number } | null>(null);
  const draftRef = useRef<Box | null>(null);

  const [ready, setReady] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [draft, setDraft] = useState<Box | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas) return;

    setReady(false);

    const draw = () => {
      if (!video.videoWidth || !video.videoHeight) return;
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      setReady(true);
    };

    const onMeta = () => {
      if (video.readyState >= 2) {
        draw();
        return;
      }
      const t =
        Number.isFinite(video.duration) && video.duration > 0
          ? Math.min(1, video.duration * 0.25)
          : 0;
      try {
        video.currentTime = t;
      } catch {
        /* ignore */
      }
    };

    video.addEventListener("loadedmetadata", onMeta);
    video.addEventListener("loadeddata", draw);
    video.addEventListener("seeked", draw);

    if (video.readyState >= 1) onMeta();

    return () => {
      video.removeEventListener("loadedmetadata", onMeta);
      video.removeEventListener("loadeddata", draw);
      video.removeEventListener("seeked", draw);
    };
  }, [src]);

  const setDraftBoth = (b: Box | null) => {
    draftRef.current = b;
    setDraft(b);
  };

  const point = (e: React.PointerEvent) => {
    const el = wrapRef.current;
    if (!el) return { x: 0, y: 0 };
    const r = el.getBoundingClientRect();
    return {
      x: clamp01((e.clientX - r.left) / r.width),
      y: clamp01((e.clientY - r.top) / r.height),
    };
  };

  const onPointerDown = (e: React.PointerEvent) => {
    if (!ready) return;
    e.preventDefault();
    wrapRef.current?.setPointerCapture(e.pointerId);
    const p = point(e);
    startRef.current = p;
    setDrawing(true);
    setDraftBoth({ x: p.x, y: p.y, w: 0, h: 0 });
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (!drawing || !startRef.current) return;
    const p = point(e);
    const s = startRef.current;
    setDraftBoth({
      x: Math.min(s.x, p.x),
      y: Math.min(s.y, p.y),
      w: Math.abs(p.x - s.x),
      h: Math.abs(p.y - s.y),
    });
  };

  const finish = () => {
    if (!drawing) return;
    setDrawing(false);
    startRef.current = null;
    const d = draftRef.current;
    if (d && d.w > 0.008 && d.h > 0.008) onChange(d);
    setDraftBoth(null);
  };

  const shown = draft ?? value;

  return (
    <div className="selector">
      <video
        ref={videoRef}
        src={src}
        muted
        playsInline
        preload="auto"
        className="selector-video"
      />
      <div className="frame-wrap">
        <div
          ref={wrapRef}
          className="frame"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={finish}
          onPointerCancel={finish}
        >
          <canvas ref={canvasRef} className="frame-canvas" />
          {!ready && <div className="frame-loading">Loading frame…</div>}
          {shown && (
            <div
              className="box"
              style={{
                left: `${shown.x * 100}%`,
                top: `${shown.y * 100}%`,
                width: `${shown.w * 100}%`,
                height: `${shown.h * 100}%`,
              }}
            />
          )}
        </div>
      </div>
      <p className="hint">
        Drag on the frame to draw a box around the watermark. The box is stored
        relative to the video, so it stays aligned at any resolution.
      </p>
    </div>
  );
}

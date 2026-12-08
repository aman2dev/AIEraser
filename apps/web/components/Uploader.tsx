"use client";

import { useEffect, useRef, useState } from "react";
import BoxSelector, { DEFAULT_BOX, type Box } from "@/components/BoxSelector";
import { API_URL, type Job } from "@/lib/api";

type Engine = "unblend" | "delogo" | "crop" | "replicate";

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    return data?.detail ?? JSON.stringify(data);
  } catch {
    return `Request failed (${res.status})`;
  }
}

export default function Uploader() {
  const [file, setFile] = useState<File | null>(null);
  const [engine, setEngine] = useState<Engine>("unblend");
  const [intensity, setIntensity] = useState(1);
  const [box, setBox] = useState<Box | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const inputRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (!f.type.startsWith("video/")) {
      setError("Please choose a video file.");
      return;
    }
    setFile(f);
    setError(null);
    setJob(null);
    setBox(DEFAULT_BOX);
    setPreviewUrl(URL.createObjectURL(f));
  };

  const stopPolling = () => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  };

  const poll = (id: string) => {
    stopPolling();
    timerRef.current = setInterval(async () => {
      try {
        const res = await fetch(`${API_URL}/api/jobs/${id}`, { cache: "no-store" });
        if (!res.ok) throw new Error(await readError(res));
        const data: Job = await res.json();
        setJob(data);
        if (data.status === "done" || data.status === "error") {
          stopPolling();
          setBusy(false);
          if (data.status === "error") setError(data.error ?? "Processing failed.");
        }
      } catch (e) {
        stopPolling();
        setBusy(false);
        setError(e instanceof Error ? e.message : "Polling failed.");
      }
    }, 800);
  };

  const submit = async () => {
    if (!file || busy) return;
    setBusy(true);
    setError(null);
    setJob(null);

    const fd = new FormData();
    fd.append("file", file);
    fd.append("engine", engine);
    fd.append("intensity", intensity.toString());
    if (box) {
      fd.append(
        "box",
        [box.x, box.y, box.w, box.h].map((v) => v.toFixed(5)).join(","),
      );
    }

    try {
      const res = await fetch(`${API_URL}/api/upload`, {
        method: "POST",
        body: fd,
      });
      if (!res.ok) throw new Error(await readError(res));
      const data: { job_id: string } = await res.json();
      setJob({
        id: data.job_id,
        status: "queued",
        progress: 0,
        message: "Uploading…",
        error: null,
        output_name: null,
      });
      poll(data.job_id);
    } catch (e) {
      setBusy(false);
      setError(e instanceof Error ? e.message : "Upload failed.");
    }
  };

  const done = job?.status === "done";
  const pct = Math.round((job?.progress ?? 0) * 100);
  const downloadUrl =
    done && job ? `${API_URL}/api/jobs/${job.id}/download` : undefined;

  return (
    <>
      <section className="card">
        <div
          className={`drop${dragging ? " over" : ""}`}
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={(e) => {
            e.preventDefault();
            setDragging(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            pick(e.dataTransfer.files[0]);
          }}
        >
          <input
            ref={inputRef}
            type="file"
            accept="video/*"
            hidden
            onChange={(e) => pick(e.target.files?.[0])}
          />
          <div className="drop-icon" aria-hidden>
            ⤒
          </div>
          <p className="drop-title">Drop a video here</p>
          <p className="drop-sub">or click to browse · mp4, mov, webm</p>
          {file && (
            <p className="file-info">
              {file.name} · {(file.size / 1024 / 1024).toFixed(1)} MB
            </p>
          )}
        </div>

        {previewUrl && (
          <div className="box-section">
            <div className="section-head">
              <span>Box the watermark</span>
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  setBox(DEFAULT_BOX);
                  setJob(null);
                }}
              >
                Reset
              </button>
            </div>
            <BoxSelector
              src={previewUrl}
              value={box}
              onChange={(b) => {
                setBox(b);
                setJob(null);
              }}
            />
          </div>
        )}

        <div className="options">
          <label className="wide">
            <span>Engine</span>
            <select
              value={engine}
              onChange={(e) => setEngine(e.target.value as Engine)}
            >
              <option value="unblend">
                Reverse alpha — recover pixels (recommended)
              </option>
              <option value="delogo">Delogo — fast fallback</option>
              <option value="crop">Crop — remove edge strip</option>
              <option value="replicate">
                Replicate ProPainter — GPU (needs key)
              </option>
            </select>
          </label>

          {engine === "unblend" && (
            <label className="slider wide">
              <span>
                Intensity <b>{intensity.toFixed(2)}×</b>{" "}
                <small>· 1.00 is exact; lower leaves a faint mark, higher over-darkens</small>
              </span>
              <input
                type="range"
                min={0.8}
                max={1.2}
                step={0.01}
                value={intensity}
                onChange={(e) => setIntensity(Number(e.target.value))}
              />
            </label>
          )}
        </div>

        <button className="primary" onClick={submit} disabled={!file || busy}>
          {busy ? "Working…" : "Remove watermark"}
        </button>

        {error && <p className="error">{error}</p>}
      </section>

      {job && !done && (
        <section className="card">
          <div className="row">
            <span>{job.message}</span>
            <span>{pct}%</span>
          </div>
          <div className="bar">
            <div className="fill" style={{ width: `${pct}%` }} />
          </div>
        </section>
      )}

      {done && downloadUrl && job && (
        <section className="card">
          <h2>Done</h2>
          <video className="preview" src={downloadUrl} controls playsInline />
          <a
            className="primary link"
            href={downloadUrl}
            download={`aieraser-${job.id}.mp4`}
          >
            Download clean video
          </a>
        </section>
      )}
    </>
  );
}

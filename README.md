# AIEraser

Upload a short video and remove the visible **Gemini / Veo sparkle watermark**
from the corner. Turborepo monorepo: **Next.js** web app + **FastAPI** video API
+ ffmpeg.

```
apps/web (Next.js)  ──upload──►  apps/api (FastAPI)  ──►  ffmpeg  ──► output.mp4
        ▲                                  │
        └──────── poll /api/jobs/{id} ◄────┘
```

## How it works

The Gemini sparkle is a **static, semi-transparent overlay** in a fixed corner,
so you don't need AI to remove it — you need its bounding box:

1. `ffprobe` reads resolution/duration.
2. You draw the watermark box on a real frame in the browser; it is sent as
   normalized coordinates (`0..1`), so it stays aligned at any resolution or
   aspect ratio (e.g. 9:16 Flow clips).
3. An engine rewrites that region:
   - **unblend** (default) — reverse alpha blending. Estimates the mark's
     opacity from the clip, then recovers the pixels underneath instead of
     painting over them:
     `original = (pixel - alpha·255) / (1 - alpha)`. The opacity matte is
     estimated at native resolution (thin arms and bright rims survive), taken
     as a temporal median (the mark is static, the scene moves), and is never
     blurred or painted over. This is what tools like Erasio do, and it avoids
     the smeared "blur" look.
   - **delogo** — ffmpeg interpolates the box from surrounding pixels (fast fallback).
   - **crop** — cuts the edge strip and scales back (stretches the frame).
   - **replicate** — GPU inpainting stub (see Roadmap).

> This removes the *visible* sparkle only. Veo videos also carry an invisible
> **SynthID** watermark, and stripping watermarks may violate Google's terms.
> Use it on content you own.

## Repo layout

```
.
├─ apps/
│  ├─ web/                 Next.js 16 (App Router, TypeScript)
│  │  ├─ app/              layout, page, globals.css
│  │  ├─ components/       Uploader.tsx
│  │  └─ lib/api.ts        API URL + types
│  └─ api/                 FastAPI service
│     └─ app/
│        ├─ main.py        routes + CORS
│        ├─ jobs.py        in-memory jobs + worker threads
│        ├─ video.py       ffprobe, box math, ffmpeg runner
│        └─ engines/       unblend / delogo / crop / replicate
├─ turbo.json
├─ pnpm-workspace.yaml
└─ docker-compose.yml
```

## Prerequisites

- Node 20+ and **pnpm** (`npm i -g pnpm`)
- Python 3.10+ and **ffmpeg** on PATH

## Quickstart

```bash
# 1. JS deps (Next.js + turbo)
pnpm install

# 2. Python deps for the API (once)
python3 -m venv apps/api/.venv
source apps/api/.venv/bin/activate
pip install -r apps/api/requirements.txt

# 3. Run both apps with Turborepo
pnpm dev
```

- Web: <http://localhost:3000>
- API: <http://localhost:8000> (docs at `/docs`)

`pnpm dev` runs `uvicorn` and `next dev` in parallel. Keep the venv activated in
the shell that runs it (or install the Python deps globally).

### Run the pieces separately

```bash
pnpm api:dev   # FastAPI only
pnpm web:dev   # Next.js only
```

### With Docker

```bash
docker compose up --build
```

## Configuration

| App | Env | Default | Meaning |
|---|---|---|---|
| web | `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | API base URL |
| api | `DATA_DIR` | `apps/api/data` | Upload/output storage |
| api | `MAX_UPLOAD_MB` | `500` | Upload cap |
| api | `CORS_ORIGINS` | `http://localhost:3000,...` | Allowed web origins |
| api | `REPLICATE_API_TOKEN` | — | Enables the GPU engine |

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness + available engines |
| `POST` | `/api/upload` | Multipart: `file`, `engine`, `box` (normalized `x,y,w,h`), optional `corner`/`scale` |
| `GET` | `/api/jobs/{id}` | Status + progress (poll ~1s) |
| `GET` | `/api/jobs/{id}/download` | Finished mp4 |

```bash
# box = x,y,w,h as fractions of the frame (here: bottom-right 9:16 watermark)
curl -F file=@clip.mp4 -F engine=unblend -F box=0.70,0.90,0.25,0.07 \
  http://localhost:8000/api/upload
```

For `unblend`, `intensity` (0.8–1.2, default `1.0`) scales the recovered
opacity. `1.00` is the exact value; lower leaves a faint mark, higher over-darkens
the patch.

## Hosting notes

Video work is CPU/memory-heavy, so free tiers are tight:

- **Render free** (512 MB, 0.1 CPU, sleeps): short/low-res clips only. Jobs run
  in a background thread, but the instance can sleep mid-job.
- **Railway**: no permanent free tier; the ~$5 Hobby plan is fine.
- **Hugging Face Spaces (free CPU: 2 vCPU / 16 GB)**: best free option — deploy
  the API Dockerfile.
- **Vercel** is great for `apps/web`, but *not* for ffmpeg jobs (no long-running
  processes); point `NEXT_PUBLIC_API_URL` at the API host instead.
- Storage is ephemeral on free hosts; add S3/R2 for anything real.

## Roadmap

- [ ] Wire **Replicate ProPainter** (`apps/api/app/engines/replicate.py`):
      upload frames/mask, poll the prediction, save the result.
- [x] **Alpha-unblend** engine (`unblend`) — reverse alpha blending.
- [ ] Auto-detect the watermark box (temporal-variance scan per corner).
- [ ] Redis + RQ worker so jobs survive restarts and scale horizontally.
- [ ] Object storage + signed download URLs.

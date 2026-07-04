# Brainrot Video Generation API

[![CI](https://github.com/mohasali/ai-video-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/mohasali/ai-video-pipeline/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

An end-to-end, fully automated short-form video pipeline. Send a single API request with a topic, and the service writes a character dialogue script with an LLM, synthesizes each line in a cloned character voice, composites the audio over gameplay footage with animated character overlays, uploads the finished vertical video (1080×1920) to Backblaze B2 object storage, and posts a status notification to Discord.

Built with **FastAPI**, **OpenRouter**, **edge-tts + RVC voice conversion**, and **MoviePy**.

## Architecture

The pipeline runs as a FastAPI background task and moves through five stages:

```
POST /generate
      │
      ▼
┌─────────────────────┐
│ 1. Script Generation │  script_gen.py — prompt template + topic → OpenRouter
│                      │  LLM → validated JSON dialogue script
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ 2. Voice Generation  │  voice_gen.py — edge-tts synthesizes each line (with
│                      │  speed control), then RVC converts it into the
│                      │  character's cloned voice
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ 3. Video Assembly    │  video_assembly.py — builds a timing timeline
│                      │  (timeline.py), concatenates audio with pauses,
│                      │  overlays character images on looped gameplay
│                      │  footage, mixes background music, renders MP4
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ 4. Storage Upload    │  storage.py — uploads the MP4 to Backblaze B2 via its
│                      │  S3-compatible API, returns a presigned download URL
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ 5. Notify & Cleanup  │  api.py — Discord webhook alert with the download link;
│                      │  all intermediate job files are deleted
└─────────────────────┘
```

Every job gets a unique ID, and all intermediate artifacts (script JSON, audio clips, temp video files) are namespaced by that ID so concurrent jobs never collide.

### Job state

> **Note on `JOB_STORE`:** Jobs are currently held in an in-memory dictionary for simplicity. In a production environment, this would be swapped out for Redis or a relational database, so job state survives restarts and can be shared across multiple workers.

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Health check + available characters, backgrounds, music, and categories |
| `POST` | `/generate` | Queue a video job. Returns a `job_id` immediately |
| `GET` | `/status/{job_id}` | Poll job state (`queued` → `processing` → `completed` / `failed`) |
| `GET` | `/videos` | List all rendered videos in object storage |
| `GET` | `/videos/{job_id}/download` | Redirect to a presigned download URL for a video |
| `DELETE` | `/videos/{job_id}` | Delete a video from object storage |
| `POST` | `/upload/youtube` | Ingest a YouTube video as background footage or music |
| `GET` / `POST` | `/prompts` | List or create prompt templates |
| `DELETE` | `/prompts/{name}` | Delete a prompt template |

All endpoints require an `x-api-key` header matching `API_SECRET_KEY`.

Example request:

```bash
curl -X POST http://localhost:8000/generate \
  -H "x-api-key: $API_SECRET_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "category": "Volleyball",
    "topic": "Why the libero is secretly the most important player",
    "voices": ["Peter Griffin", "Stewie Griffin"],
    "background": "minecraft",
    "music": "Super Bell Hill Theme",
    "speed": 1.25
  }'
```

## Setup

### Prerequisites

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) on your PATH
- An [OpenRouter](https://openrouter.ai/) API key (for script generation)
- A [Backblaze B2](https://www.backblaze.com/cloud-storage) bucket and an application key (S3-compatible)
- Character overlay images, RVC voice models, and at least one background clip — see the **[assets blueprint](assets/README.md)** for the exact layout (these are gitignored, so you supply your own)

### 1. Configure environment

```bash
cp .env.example .env
# then edit .env with your own keys
```

| Variable | Required | Purpose |
|---|---|---|
| `API_SECRET_KEY` | ✅ | Key clients must send in `x-api-key` |
| `OPENROUTER_API_KEY` | ✅ | OpenRouter key for script generation |
| `B2_KEY_ID`, `B2_APPLICATION_KEY` | ✅ | Backblaze B2 S3-compatible credentials |
| `B2_BUCKET`, `B2_ENDPOINT` | ✅ | Target bucket and its regional S3 endpoint |
| `DISCORD_WEBHOOK_URL` | — | Job status notifications (disabled if unset) |
| `ALLOWED_ORIGINS` | — | Comma-separated CORS origins |
| `LLM_MODEL` | — | OpenRouter model slug (default `openai/gpt-4o-mini`) |
| `B2_REGION`, `B2_URL_EXPIRY`, `HOST`, `PORT`, `LOG_LEVEL` | — | Sensible defaults provided |

### 2. Run locally

```bash
git clone https://github.com/mohasali/ai-video-pipeline.git
cd ai-video-pipeline

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

python api.py
# → http://127.0.0.1:8000 (interactive docs at /docs)
```

### 3. Run with Docker

```bash
docker build -t video-gen-api .

docker run -p 8000:8000 \
  --env-file .env \
  -v "$(pwd)/models:/app/models" \
  -v "$(pwd)/assets:/app/assets" \
  video-gen-api
```

Models and media assets are mounted as volumes rather than baked into the image, keeping the image small and the assets swappable. All credentials are supplied through `--env-file`, so no interactive setup step is needed.

## Testing

The test suite is isolated from the heavy ML/media stack: the pure logic
(timeline scheduling, TTS text cleaning) is unit-tested directly, and the cloud
stages (OpenRouter script generation, Backblaze B2 upload) are covered by smoke
tests that **mock the API clients** — so everything runs in seconds with no
models, ffmpeg, API keys, or network access.

```bash
pip install -r requirements-dev.txt   # full stack, or just: pytest boto3 openai python-dotenv
pytest
```

## Project Structure

```
├── api.py                # FastAPI app, auth, job orchestration, Discord alerts
├── config.py             # Env loading, paths, characters, dynamic asset scanning
├── script_gen.py         # Stage 1 — LLM script generation
├── voice_gen.py          # Stage 2 — edge-tts + RVC voice cloning
├── video_assembly.py     # Stage 3 — MoviePy composition & render
├── storage.py            # Stage 4 — Backblaze B2 (S3-compatible) upload
├── media_downloader.py   # YouTube asset ingestion (yt-dlp)
├── timeline.py           # Pure timeline math (unit-tested)
├── text_utils.py         # Pure text helpers (unit-tested)
├── tests/                # Pytest suite (no ML dependencies)
├── prompts/              # Prompt templates ({{TOPIC}}, {{CAST_LIST}})
├── assets/               # Backgrounds & music (gitignored)
└── models/               # RVC voice models (gitignored)
```

## Design Notes

- **Fail-soft pipeline** — non-essential steps (Discord alerts, background music) log failures and continue; essential stage failures mark the job `failed` with the error recorded in the job store.
- **Speed control lives in synthesis** — playback speed is applied through the edge-tts `rate` parameter at generation time, so no lossy post-hoc time-stretching is needed.
- **Secrets are environment-only** — nothing sensitive is committed; see `.env.example`.

## License

Released under the [MIT License](LICENSE).

> **Note:** No character artwork or trained voice models are distributed with this
> repository. The included characters reference third-party (Family Guy) likenesses
> and are intended as an example configuration only — bring your own assets per the
> [assets blueprint](assets/README.md).

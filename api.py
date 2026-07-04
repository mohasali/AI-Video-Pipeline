from fastapi import FastAPI, HTTPException, BackgroundTasks, Security, Depends
from fastapi.security.api_key import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel
from typing import List, Optional, Dict
import logging
import os
import uuid
import uvicorn
import asyncio
import requests
import shutil
from datetime import datetime

# Import Modules
import config
import script_gen
import voice_gen
import video_assembly
import storage
import media_downloader

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Video Gen API", version="1.4")

API_KEY_NAME = "x-api-key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

async def get_api_key(api_key_header: str = Security(api_key_header)):
    if api_key_header == config.API_SECRET_KEY:
        return api_key_header
    else:
        raise HTTPException(
            status_code=403, 
            detail="Could not validate credentials"
        )

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,  # Comma-separated list via ALLOWED_ORIGINS env var
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- JOB STORE ---
# NOTE: In-memory for simplicity. In production, swap for Redis or a
# relational database so jobs survive restarts and scale across workers.
JOB_STORE: Dict[str, dict] = {}

# --- HELPER: Discord Notification ---
def send_discord_alert(message: str, status: str = "info") -> None:
    """Post a status embed to Discord. Failures are logged, never fatal."""
    if not config.DISCORD_WEBHOOK_URL:
        logger.debug("DISCORD_WEBHOOK_URL not configured; skipping alert.")
        return

    colors = {"success": 5763719, "error": 15548997, "info": 3447003}
    payload = {"embeds": [{"description": message, "color": colors.get(status, 3447003)}]}
    try:
        response = requests.post(config.DISCORD_WEBHOOK_URL, json=payload, timeout=10)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.error("Discord notification failed: %s", e)

# --- HELPER: Cleanup Function ---
def cleanup_job_data(job_id):
    """
    Deletes all temporary files and folders created for a specific job.
    """
    logger.info("[%s] Starting cleanup...", job_id)


    # Define all paths to clean
    paths_to_remove = [
        os.path.join(config.OUTPUT_DIR, f"{job_id}_script.json"),       # The Script
        os.path.join(config.OUTPUT_DIR, f"{job_id}_final.mp4"),         # The Video
        os.path.join(config.OUTPUT_DIR, f"{job_id}_audio"),             # Audio Folder
        os.path.join(config.OUTPUT_DIR, f"{job_id}_temp")               # Temp Video Folder
    ]

    for path in paths_to_remove:
        try:
            if os.path.isfile(path):
                os.remove(path)
                logger.info("Deleted file: %s", os.path.basename(path))
            elif os.path.isdir(path):
                shutil.rmtree(path)
                logger.info("Deleted folder: %s", os.path.basename(path))
        except OSError as e:
            logger.warning("Failed to delete %s: %s", os.path.basename(path), e)

# --- DATA MODEL ---
class VideoRequest(BaseModel):
    category: str           
    topic: str              
    voices: List[str]       
    background: str         
    music: Optional[str] = "none"
    speed: Optional[float] = 1.25

class YouTubeRequest(BaseModel):
    url: str
    type: str  # "music" or "background"

class PromptRequest(BaseModel):
    name: str
    content: str

# --- WORKER: The "Engine" ---
def process_video_job(job_id: str, request: VideoRequest):
    logger.info("[%s] Job started: %s", job_id, request.topic)
    send_discord_alert(f"🚀 **Job Started**\nTopic: {request.topic}\nID: `{job_id}`", "info")
    
    JOB_STORE[job_id]["status"] = "processing"

    try:
        # 1. GENERATE SCRIPT
        script_path = script_gen.generate_script(job_id, request.category, request.topic, request.voices)
        if not script_path: raise Exception("Script generation failed")

        # 2. GENERATE VOICES
        audio_dir = asyncio.run(voice_gen.generate_voices(job_id, script_path,request.speed))
        if not audio_dir: raise Exception("Audio generation failed")

        # 3. ASSEMBLE VIDEO
        final_output = video_assembly.render_video(
            job_id, script_path, audio_dir, 
            request.background, request.music
        )
        if not final_output: raise Exception("Video rendering failed")

        # 4. UPLOAD TO OBJECT STORAGE (Backblaze B2)
        download_url = storage.upload_file(final_output, job_id)

        if download_url:
            # 5. SUCCESS: NOTIFY & CLEANUP
            cleanup_job_data(job_id) # <--- WIPES EVERYTHING

            JOB_STORE[job_id]["status"] = "completed"
            JOB_STORE[job_id]["download_url"] = download_url

            send_discord_alert(f"✅ **Job Complete!**\nTopic: {request.topic}\n[⬇️ Download video]({download_url})", "success")
        else:
            # Fallback: Keep file locally if upload fails
            JOB_STORE[job_id]["status"] = "completed_local_only"
            send_discord_alert(f"⚠️ **Job Done (Upload Failed)**\nFile saved locally.", "error")

    except Exception as e:
        logger.exception("[%s] Job failed", job_id)
        JOB_STORE[job_id]["status"] = "failed"
        JOB_STORE[job_id]["error"] = str(e)
        send_discord_alert(f"❌ **Job Failed**\nID: `{job_id}`\nError: {str(e)}", "error")
        
        # Optional: Cleanup even on failure? 
        # Usually better to keep files for debugging, but uncomment below if you want aggressive cleaning.
        # cleanup_job_data(job_id)

# --- ENDPOINTS ---

@app.get("/")
def health_check(api_key: str = Depends(get_api_key)):
    return {
        "status": "online",
        "options": {
            "characters": list(config.CHARACTERS.keys()),
            "backgrounds": list(config.BACKGROUNDS.keys()),
            "music": list(config.MUSIC_TRACKS.keys()),
            "categories": list(config.PROMPT_TEMPLATES.keys())
        }
    }

@app.post("/generate")
async def generate_video(
    request: VideoRequest, 
    background_tasks: BackgroundTasks, 
    api_key: str = Depends(get_api_key) # <--- THIS LOCKS IT
):
    if request.category not in config.PROMPT_TEMPLATES:
        raise HTTPException(status_code=400, detail="Invalid category")
    
    job_id = str(uuid.uuid4())[:8]
    
    JOB_STORE[job_id] = {
        "status": "queued",
        "created_at": datetime.now().isoformat(),
        "request": request.dict()
    }
    
    background_tasks.add_task(process_video_job, job_id, request)
    
    return {"job_id": job_id, "status": "queued"}

@app.get("/status/{job_id}")
def get_job_status(job_id: str, api_key: str = Depends(get_api_key)):
    """Returns the current state of a job (queued / processing / completed / failed)."""
    if job_id not in JOB_STORE:
        raise HTTPException(status_code=404, detail="Job not found")
    return JOB_STORE[job_id]

# --- VIDEO LIBRARY ENDPOINTS ---

@app.get("/videos")
def list_videos(api_key: str = Depends(get_api_key)):
    """List every rendered video currently in object storage."""
    try:
        return {"videos": storage.list_videos()}
    except (BotoCoreError, ClientError, RuntimeError) as e:
        logger.exception("Failed to list videos")
        raise HTTPException(status_code=502, detail=f"Storage backend error: {e}")

@app.get("/videos/{job_id}/download")
def download_video(job_id: str, api_key: str = Depends(get_api_key)):
    """Redirect to a short-lived presigned URL for the requested video.

    Large media is served directly from B2 rather than proxied through the
    API, so the app never streams gigabytes of video traffic.
    """
    try:
        url = storage.get_download_url(job_id)
    except (BotoCoreError, ClientError, RuntimeError) as e:
        logger.exception("Failed to build download URL for %s", job_id)
        raise HTTPException(status_code=502, detail=f"Storage backend error: {e}")

    if not url:
        raise HTTPException(status_code=404, detail="Video not found")
    return RedirectResponse(url)

@app.delete("/videos/{job_id}")
def delete_video(job_id: str, api_key: str = Depends(get_api_key)):
    """Delete a video from object storage."""
    try:
        deleted = storage.delete_video(job_id)
    except (BotoCoreError, ClientError, RuntimeError) as e:
        logger.exception("Failed to delete video %s", job_id)
        raise HTTPException(status_code=502, detail=f"Storage backend error: {e}")

    if not deleted:
        raise HTTPException(status_code=404, detail="Video not found")
    return {"status": "deleted", "job_id": job_id}

# --- ASSET MANAGEMENT ENDPOINTS ---

@app.post("/upload/youtube")
def upload_youtube_asset(req: YouTubeRequest, api_key: str = Depends(get_api_key)):
    """
    Downloads a YouTube video as either MP3 (Music) or MP4 (Background).
    """
    if req.type == "music":
        output_dir = os.path.join(config.ASSETS_DIR, "music")
        dl_type = "audio"
    elif req.type == "background":
        output_dir = os.path.join(config.ASSETS_DIR, "backgrounds")
        dl_type = "video"
    else:
        raise HTTPException(status_code=400, detail="Invalid type. Use 'music' or 'background'")

    # Run Downloader
    result = media_downloader.download_youtube_media(req.url, output_dir, dl_type)
    
    if result["success"]:
        config.refresh_assets() # Update the dropdown lists immediately
        return {"status": "success", "file": result["filename"]}
    else:
        raise HTTPException(status_code=500, detail=result["error"])

@app.get("/prompts")
def list_prompts(api_key: str = Depends(get_api_key)):
    """
    Returns the content of all prompt templates.
    """
    prompts_data = {}
    for name, path in config.PROMPT_TEMPLATES.items():
        with open(path, "r", encoding="utf-8") as f:
            prompts_data[name] = f.read()
    return prompts_data

@app.post("/prompts")
def create_prompt(req: PromptRequest, api_key: str = Depends(get_api_key)):
    """
    Creates or overwrites a prompt file.
    """
    safe_name = media_downloader.sanitize_filename(req.name)
    if not safe_name:
        raise HTTPException(status_code=400, detail="Invalid filename")
        
    file_path = os.path.join(config.PROMPTS_DIR, f"{safe_name}.txt")
    
    try:
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(req.content)
        
        config.refresh_assets()
        return {"status": "success", "name": safe_name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/prompts/{name}")
def delete_prompt(name: str, api_key: str = Depends(get_api_key)):
    """
    Deletes a prompt file.
    """
    if name not in config.PROMPT_TEMPLATES:
        raise HTTPException(status_code=404, detail="Prompt not found")
    
    file_path = config.PROMPT_TEMPLATES[name]
    
    try:
        os.remove(file_path)
        config.refresh_assets()
        return {"status": "deleted", "name": name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    logger.info("Starting Video Gen API on %s:%s", host, port)
    uvicorn.run(app, host=host, port=port)
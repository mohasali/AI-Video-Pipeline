import logging
import os

from dotenv import load_dotenv

# Load environment variables from a local .env file (no-op in production
# where variables are injected by the container/orchestrator).
load_dotenv()

logger = logging.getLogger(__name__)

# --- SECRETS & SETTINGS (from environment) ---
API_SECRET_KEY = os.getenv("API_SECRET_KEY")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")  # optional

# LLM script generation (OpenRouter — OpenAI-compatible API)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
# Optional attribution headers OpenRouter uses for its rankings.
OPENROUTER_SITE_URL = os.getenv("OPENROUTER_SITE_URL")   # optional
OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME")   # optional

# Object storage (Backblaze B2 via its S3-compatible API)
B2_KEY_ID = os.getenv("B2_KEY_ID")
B2_APPLICATION_KEY = os.getenv("B2_APPLICATION_KEY")
B2_BUCKET = os.getenv("B2_BUCKET")
B2_ENDPOINT = os.getenv("B2_ENDPOINT")  # e.g. https://s3.us-west-004.backblazeb2.com
B2_REGION = os.getenv("B2_REGION", "us-west-004")
# Lifetime (seconds) of the presigned download URL returned after upload.
# Defaults to 7 days, the maximum a SigV4 signature allows.
B2_URL_EXPIRY = int(os.getenv("B2_URL_EXPIRY", "604800"))

ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",") if o.strip()
]

if not API_SECRET_KEY:
    raise RuntimeError(
        "API_SECRET_KEY is not set. Copy .env.example to .env and fill in your values."
    )

# --- BASE PATHS ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
MODELS_DIR = os.path.join(BASE_DIR, "models")
PROMPTS_DIR = os.path.join(BASE_DIR, "prompts")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

# Ensure directories exist
for d in [ASSETS_DIR, PROMPTS_DIR, OUTPUT_DIR, 
          os.path.join(ASSETS_DIR, "backgrounds"), 
          os.path.join(ASSETS_DIR, "music")]:
    os.makedirs(d, exist_ok=True)

# --- 1. HARDCODED CHARACTERS ---
CHARACTERS = {
    "Peter Griffin": {
        "image": os.path.join(ASSETS_DIR, "characters", "peter.png"),
        "model": os.path.join(MODELS_DIR, "peter.pth"),
        "index": os.path.join(MODELS_DIR, "peter.index"),
        "tts_voice": "en-US-GuyNeural",
        "pitch_shift": -2,
        "position": "left"
    },
    "Stewie Griffin": {
        "image": os.path.join(ASSETS_DIR, "characters", "stewie.png"),
        "model": os.path.join(MODELS_DIR, "stewie.pth"),
        "index": os.path.join(MODELS_DIR, "stewie.index"),
        "tts_voice": "en-GB-RyanNeural",
        "pitch_shift": 6,
        "position": "right"
    }
}

# --- 2. DYNAMIC SCANNERS ---

def get_backgrounds():
    bg_dict = {}
    path = os.path.join(ASSETS_DIR, "backgrounds")
    if os.path.exists(path):
        for file in os.listdir(path):
            if file.lower().endswith((".mp4", ".mov", ".avi")): # Expanded extensions
                key = os.path.splitext(file)[0]
                bg_dict[key] = os.path.join(path, file)
    return bg_dict

def get_music():
    music_dict = {"none": None}
    path = os.path.join(ASSETS_DIR, "music")
    if os.path.exists(path):
        for file in os.listdir(path):
            if file.lower().endswith(".mp3"):
                key = os.path.splitext(file)[0]
                music_dict[key] = os.path.join(path, file)
    return music_dict

def get_prompts():
    prompt_dict = {}
    if os.path.exists(PROMPTS_DIR):
        for file in os.listdir(PROMPTS_DIR):
            if file.lower().endswith(".txt"):
                key = os.path.splitext(file)[0]
                prompt_dict[key] = os.path.join(PROMPTS_DIR, file)
    return prompt_dict

# --- STATE MANAGEMENT ---
# Initialize
BACKGROUNDS = get_backgrounds()
MUSIC_TRACKS = get_music()
PROMPT_TEMPLATES = get_prompts()

def refresh_assets():
    """Updates the global asset dictionaries on demand."""
    global BACKGROUNDS, MUSIC_TRACKS, PROMPT_TEMPLATES
    BACKGROUNDS = get_backgrounds()
    MUSIC_TRACKS = get_music()
    PROMPT_TEMPLATES = get_prompts()
    logger.info("Assets refreshed")
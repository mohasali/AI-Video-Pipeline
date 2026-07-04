import asyncio
import json
import logging
import os

import edge_tts
import torch
import scipy.io.wavfile as wavfile
from rvc_python.infer import RVCInference

import config
from text_utils import clean_text_for_flow

logger = logging.getLogger(__name__)

# --- PYTORCH 2.6 FIX ---
_original_load = torch.load
def unsafe_load(*args, **kwargs):
    if 'weights_only' not in kwargs:
        kwargs['weights_only'] = False
    return _original_load(*args, **kwargs)
torch.load = unsafe_load
# -----------------------

def extract_audio_component(data):
    if hasattr(data, 'dtype'): return data
    if isinstance(data, (tuple, list)):
        for item in data:
            result = extract_audio_component(item)
            if result is not None: return result
    return None


async def generate_voices(job_id, script_path, speed=1.0):
    """Generate character voice clips for every line in the script.

    Note: `speed` is applied here via the edge-tts `rate` parameter —
    the audio is synthesized at the target speed, so no post-hoc
    time-stretching is required downstream.
    """
    logger.info("[%s] Generating voices...", job_id)

    if not os.path.exists(script_path):
        logger.error("[%s] Script not found at %s", job_id, script_path)
        return None

    with open(script_path, "r", encoding="utf-8") as f:
        script_data = json.load(f)

    # Create Job-Specific Audio Folder
    # output/1234_audio/
    job_audio_dir = os.path.join(config.OUTPUT_DIR, f"{job_id}_audio")
    os.makedirs(job_audio_dir, exist_ok=True)

    logger.info("[%s] Loading RVC engine...", job_id)
    rvc = RVCInference(device="cpu")

    for i, line in enumerate(script_data):
        char_name = line["character"]
        text = clean_text_for_flow(line["dialogue"])

        # Look up character in Config
        if char_name not in config.CHARACTERS:
            logger.warning("[%s] Character '%s' not in config. Skipping.", job_id, char_name)
            continue
            
        char_config = config.CHARACTERS[char_name]

        # Files
        base_tts_file = os.path.join(job_audio_dir, "temp_base.mp3")
        final_file = os.path.join(job_audio_dir, f"{i:02d}_{char_name.split()[0]}.wav")

        try:
            # A. TTS
            speed_int = int((speed - 1.0) * 100)
            rate_str = f"+{speed_int}%"
            if speed_int == 0: rate_str = "+0%"
            communicate = edge_tts.Communicate(text, char_config["tts_voice"], rate=rate_str)
            await communicate.save(base_tts_file)

            # B. RVC
            rvc.load_model(char_config["model"])
            
            raw_response = rvc.vc.vc_single(
                sid=0,
                input_audio_path=base_tts_file,
                f0_up_key=char_config["pitch_shift"],
                f0_method="rmvpe",
                file_index=char_config["index"],
                index_rate=0.75,
                filter_radius=3,
                resample_sr=0,
                rms_mix_rate=0.25,
                protect=0.33,
                f0_file="",
                file_index2=""
            )

            # C. Save
            audio_array = extract_audio_component(raw_response)
            if audio_array is not None:
                wavfile.write(final_file, rvc.vc.tgt_sr, audio_array)
            
        except Exception:
            # RVC/TTS can raise a wide range of errors per line; a single
            # bad line shouldn't kill the whole job, so log and continue.
            logger.exception("[%s] Error processing line %d", job_id, i)

        # Cleanup temp file
        if os.path.exists(base_tts_file):
            os.remove(base_tts_file)

    logger.info("[%s] Audio generation complete.", job_id)
    return job_audio_dir
import json
import logging
import os

import numpy as np
import scipy.io.wavfile as wavfile
from moviepy.editor import *

import config
from timeline import DEFAULT_PAUSE_DURATION, build_timeline

logger = logging.getLogger(__name__)

# NOTE: Playback speed is handled upstream in voice_gen.py via the
# edge-tts `rate` parameter, so no post-hoc time-stretching is needed here.

def render_video(job_id, script_path, audio_dir, background_key, music_key):
    logger.info("[%s] Assembling video...", job_id)

    # 1. Validate Paths
    if not os.path.exists(script_path) or not os.path.exists(audio_dir):
        logger.error("[%s] Script or audio directory missing.", job_id)
        return None

    # 2. Get Asset Paths from Config
    if background_key not in config.BACKGROUNDS:
        logger.error("[%s] Background '%s' not found.", job_id, background_key)
        return None
    bg_path = config.BACKGROUNDS[background_key]

    music_path = None
    if music_key in config.MUSIC_TRACKS:
        music_path = config.MUSIC_TRACKS[music_key]

    # 3. Prepare Data
    with open(script_path, 'r', encoding='utf-8') as f:
        raw_script = json.load(f)

    # Temp folder for this job
    temp_dir = os.path.join(config.OUTPUT_DIR, f"{job_id}_temp")
    os.makedirs(temp_dir, exist_ok=True)

    # --- AUDIO LOOP: read each clip, collect (character, duration) segments ---
    master_audio_array = []
    segments = []
    sample_rate = 0

    for i, line in enumerate(raw_script):
        char_name = line["character"]
        fname = f"{i:02d}_{char_name.split()[0]}.wav"
        fpath = os.path.join(audio_dir, fname)

        if not os.path.exists(fpath):
            logger.warning("[%s] Missing audio clip, skipping: %s", job_id, fname)
            continue

        sr, audio_data = wavfile.read(fpath)
        if sample_rate == 0: sample_rate = sr
        duration = len(audio_data) / sr

        segments.append((char_name, duration))
        master_audio_array.append(audio_data)

        # Insert inter-line pause
        if DEFAULT_PAUSE_DURATION > 0:
            silence = np.zeros(int(sr * DEFAULT_PAUSE_DURATION), dtype=audio_data.dtype)
            master_audio_array.append(silence)

    if not master_audio_array:
        logger.error("[%s] No audio clips found; aborting render.", job_id)
        return None

    # Pure, unit-tested timeline math (see timeline.py)
    timeline_data, current_time_cursor = build_timeline(segments, DEFAULT_PAUSE_DURATION)

    # Combine Audio
    combined_audio_path = os.path.join(temp_dir, "master_audio.wav")
    final_audio_data = np.concatenate(master_audio_array)
    wavfile.write(combined_audio_path, sample_rate, final_audio_data.astype(np.int16))

    # --- VIDEO LOOP ---
    try:
        bg_clip = VideoFileClip(bg_path)
    except OSError as e:
        logger.error("[%s] Could not open background '%s': %s", job_id, bg_path, e)
        return None

    # Loop/Crop Background
    if bg_clip.duration < current_time_cursor:
        bg_clip = bg_clip.loop(duration=current_time_cursor)
    else:
        bg_clip = bg_clip.subclip(0, current_time_cursor)

    bg_clip = bg_clip.resize(height=1920)
    if bg_clip.w > 1080:
        bg_clip = bg_clip.crop(x1=bg_clip.w/2 - 540, x2=bg_clip.w/2 + 540, width=1080, height=1920)
    bg_clip = bg_clip.without_audio()

    layers = [bg_clip]

    # Add Characters
    for item in timeline_data:
        char_name = item["character"]
        
        # Look up Position/Image in Config
        if char_name in config.CHARACTERS:
            char_conf = config.CHARACTERS[char_name]
            img_path = char_conf["image"]
            pos_setting = char_conf.get("position", "center") # default center
            
            # Map "left"/"right" to MoviePy coordinates
            if pos_setting == "left": position = ("left", "bottom")
            elif pos_setting == "right": position = ("right", "bottom")
            else: position = ("center", "bottom")

            if os.path.exists(img_path):
                clip = (ImageClip(img_path)
                        .set_start(item["start"])
                        .set_duration(item["duration"])
                        .resize(height=800)
                        .set_pos(position)
                        .crossfadein(0.1))
                layers.append(clip)

    # Audio Mix
    voice_track = AudioFileClip(combined_audio_path)
    final_audio = voice_track

    if music_path and os.path.exists(music_path):
        try:
            music_clip = AudioFileClip(music_path)
            if music_clip.duration < current_time_cursor:
                music_clip = music_clip.loop(duration=current_time_cursor)
            else:
                music_clip = music_clip.subclip(0, current_time_cursor)
            music_clip = music_clip.volumex(0.1) # 10% volume
            final_audio = CompositeAudioClip([music_clip, voice_track])
        except (OSError, IOError, ValueError) as e:
            # Music is non-essential: log it and render with voice only.
            logger.warning("[%s] Music mix failed (%s); continuing without music.", job_id, e)

    # Render
    final_video = CompositeVideoClip(layers, size=(1080, 1920))
    final_video.audio = final_audio
    
    output_filename = f"{job_id}_final.mp4"
    final_output_path = os.path.join(config.OUTPUT_DIR, output_filename)

    final_video.write_videofile(
        final_output_path,
        fps=30,
        codec='libx264',
        preset='ultrafast',
        audio_codec='aac',
        threads=4
    )

    logger.info("[%s] Video rendered: %s", job_id, final_output_path)
    return final_output_path
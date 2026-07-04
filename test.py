import os
import torch 
import asyncio
import edge_tts
from rvc_python.infer import RVCInference
import scipy.io.wavfile as wavfile
import config
from text_utils import clean_text_for_flow

# --- CONFIGURATION ---
TEST_CHARACTER = "Stewie Griffin" 
TEST_TEXT = "This is a test. We want to see if the pauses disappear. When we remove the dots, does it flow better? Let's find out right now."
SPEEDS_TO_TEST = [1.25] # Testing slightly faster speeds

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

async def run_speed_test():
    print(f"--- 🧪 FLOW TEST FOR: {TEST_CHARACTER} ---")

    if TEST_CHARACTER not in config.CHARACTERS:
        print(f"❌ Error: Character '{TEST_CHARACTER}' not found in config.py")
        return

    char_config = config.CHARACTERS[TEST_CHARACTER]
    output_dir = "test_flow_audio"
    os.makedirs(output_dir, exist_ok=True)

    print("[*] Loading RVC Engine...")
    rvc = RVCInference(device="cpu")
    rvc.load_model(char_config["model"])

    for speed in SPEEDS_TO_TEST:
        # TEST 1: Standard (With Pauses)
        await process_audio(rvc, char_config, output_dir, speed, TEST_TEXT, "Standard")
        
        # TEST 2: No Pauses (Flow Mode)
        flow_text = clean_text_for_flow(TEST_TEXT)
        await process_audio(rvc, char_config, output_dir, speed, flow_text, "FlowFixed")

    print(f"\n--- TEST COMPLETE ---")
    print(f"Check folder '{output_dir}' to compare 'Standard' vs 'FlowFixed'.")

async def process_audio(rvc, char_config, output_dir, speed, text, label):
    print(f"\n[...] Processing [{label}] at {speed}x...")
    
    temp_tts_file = os.path.join(output_dir, f"temp_{label}_{speed}.mp3")
    final_file = os.path.join(output_dir, f"{label}_{speed}x.wav")

    try:
        # 1. TTS
        speed_int = int((speed - 1.0) * 100)
        rate_str = f"+{speed_int}%"
        if speed_int == 0: rate_str = "+0%"

        communicate = edge_tts.Communicate(text, char_config["tts_voice"], rate=rate_str)
        await communicate.save(temp_tts_file)

        # 2. RVC
        raw_response = rvc.vc.vc_single(
            sid=0,
            input_audio_path=temp_tts_file,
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

        # 3. Save
        audio_array = extract_audio_component(raw_response)
        if audio_array is not None:
            wavfile.write(final_file, rvc.vc.tgt_sr, audio_array)
            print(f"✅ Saved: {final_file}")

    except Exception as e:
        print(f"❌ Error: {e}")

    if os.path.exists(temp_tts_file):
        os.remove(temp_tts_file)

if __name__ == "__main__":
    asyncio.run(run_speed_test())
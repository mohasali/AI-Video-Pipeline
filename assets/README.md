# Assets Blueprint

The media assets that drive the pipeline are **not committed** — they are
either large binaries or copyrighted material. This file is the blueprint:
supply your own files in the layout below and the app picks them up
automatically.

```
assets/
├── characters/     # one PNG per character (transparent background recommended)
├── backgrounds/    # looping gameplay clips (.mp4/.mov/.avi)
└── music/          # background tracks (.mp3)
models/             # RVC voice models, one .pth + .index pair per character
```

Backgrounds and music are scanned dynamically at runtime (see
`get_backgrounds()` / `get_music()` in [`config.py`](../config.py)) and can also
be ingested from YouTube via the `POST /upload/youtube` endpoint. Characters
and their voice models are registered explicitly in the `CHARACTERS` dict.

## Adding a character

A character needs **two** things: an overlay image and an RVC voice model.

1. Drop the overlay image in `assets/characters/`, e.g. `assets/characters/peter.png`.
2. Drop the trained RVC model pair in `models/`, e.g. `models/peter.pth` and `models/peter.index`.
3. Register it in the `CHARACTERS` dict in [`config.py`](../config.py):

```python
CHARACTERS = {
    "Peter Griffin": {
        "image": os.path.join(ASSETS_DIR, "characters", "peter.png"),
        "model": os.path.join(MODELS_DIR, "peter.pth"),
        "index": os.path.join(MODELS_DIR, "peter.index"),
        "tts_voice": "en-US-GuyNeural",  # any edge-tts voice
        "pitch_shift": -2,               # RVC f0 semitone shift
        "position": "left",              # "left" | "right" | "center"
    },
}
```

| Field | Purpose |
|---|---|
| `image` | PNG composited over the background while this character speaks |
| `model` / `index` | RVC voice-conversion model + FAISS index |
| `tts_voice` | Base [edge-tts](https://github.com/rany2/edge-tts) voice (`edge-tts --list-voices`) |
| `pitch_shift` | Semitone f0 shift applied during voice conversion |
| `position` | Where the overlay is anchored on the 1080×1920 canvas |

## Notes

- Keep character images reasonably high-resolution; they are scaled to 800px tall.
- Any `.mp4` in `assets/backgrounds/` becomes selectable via the `background` field.
- Training RVC models is out of scope here — see the
  [RVC project](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI)
  for producing the `.pth` + `.index` pairs.

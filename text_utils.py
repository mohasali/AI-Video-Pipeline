"""Pure text-processing helpers.

Kept free of heavy dependencies (torch, moviepy, etc.) so they can be
unit-tested in isolation.
"""

import re


def clean_text_for_flow(text: str) -> str:
    """Rewrite punctuation so the TTS engine speaks continuously.

    Periods and commas cause edge-tts to insert long "breath" pauses.
    Periods are converted to commas (a much shorter pause), while ``?``
    and ``!`` are kept because they add intonation without long pauses.

    Args:
        text: Raw dialogue line.

    Returns:
        The cleaned line, with collapsed whitespace and trimmed ends.
    """
    text = text.replace(".", ", ")
    # Collapse double spaces created by the replacement
    text = re.sub(" +", " ", text)
    return text.strip()

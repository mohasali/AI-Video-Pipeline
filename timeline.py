"""Pure timeline-building logic for video assembly.

Separated from the rendering code (moviepy / numpy / file IO) so the
scheduling math can be unit-tested without touching media libraries.
"""

from typing import Dict, List, Sequence, Tuple

DEFAULT_PAUSE_DURATION = 0.15


def build_timeline(
    segments: Sequence[Tuple[str, float]],
    pause_duration: float = DEFAULT_PAUSE_DURATION,
) -> Tuple[List[Dict], float]:
    """Compute start times for each spoken segment.

    Args:
        segments: Ordered ``(character_name, duration_seconds)`` pairs,
            one per audio clip.
        pause_duration: Silence inserted after each segment.

    Returns:
        A ``(timeline, total_duration)`` tuple where ``timeline`` is a
        list of ``{"character", "start", "duration"}`` dicts and
        ``total_duration`` is the full length of the assembled audio
        track (including trailing pause), in seconds.

    Raises:
        ValueError: If any duration or the pause duration is negative.
    """
    if pause_duration < 0:
        raise ValueError("pause_duration must be >= 0")

    timeline: List[Dict] = []
    cursor = 0.0

    for character, duration in segments:
        if duration < 0:
            raise ValueError(f"Negative duration for {character!r}: {duration}")
        timeline.append(
            {
                "character": character,
                "start": cursor,
                "duration": duration,
            }
        )
        cursor += duration + pause_duration

    return timeline, cursor

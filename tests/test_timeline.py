"""Unit tests for timeline.build_timeline (the video-assembly scheduling
logic), isolated from moviepy/numpy/file IO."""

import pytest

from timeline import DEFAULT_PAUSE_DURATION, build_timeline


class TestBuildTimeline:
    def test_empty_input(self):
        timeline, total = build_timeline([])
        assert timeline == []
        assert total == 0.0

    def test_single_segment(self):
        timeline, total = build_timeline([("Peter Griffin", 2.0)], pause_duration=0.15)
        assert timeline == [{"character": "Peter Griffin", "start": 0.0, "duration": 2.0}]
        assert total == pytest.approx(2.15)

    def test_two_segments_start_times_include_pause(self):
        timeline, total = build_timeline(
            [("Peter Griffin", 2.0), ("Stewie Griffin", 3.0)], pause_duration=0.15
        )
        assert timeline[0]["start"] == pytest.approx(0.0)
        # Second clip starts after first clip + pause
        assert timeline[1]["start"] == pytest.approx(2.15)
        assert total == pytest.approx(2.0 + 0.15 + 3.0 + 0.15)

    def test_zero_pause(self):
        timeline, total = build_timeline([("A", 1.0), ("B", 1.0)], pause_duration=0.0)
        assert timeline[1]["start"] == pytest.approx(1.0)
        assert total == pytest.approx(2.0)

    def test_zero_duration_segment_allowed(self):
        timeline, total = build_timeline([("A", 0.0), ("B", 1.0)], pause_duration=0.15)
        assert timeline[0]["duration"] == 0.0
        assert timeline[1]["start"] == pytest.approx(0.15)

    def test_order_preserved(self):
        segments = [("A", 1.0), ("B", 2.0), ("C", 0.5)]
        timeline, _ = build_timeline(segments)
        assert [e["character"] for e in timeline] == ["A", "B", "C"]

    def test_starts_are_monotonically_increasing(self):
        timeline, _ = build_timeline([("A", 1.0), ("B", 2.0), ("C", 0.5)])
        starts = [e["start"] for e in timeline]
        assert starts == sorted(starts)

    def test_default_pause_matches_constant(self):
        _, total = build_timeline([("A", 1.0)])
        assert total == pytest.approx(1.0 + DEFAULT_PAUSE_DURATION)

    def test_negative_duration_raises(self):
        with pytest.raises(ValueError, match="Negative duration"):
            build_timeline([("A", -1.0)])

    def test_negative_pause_raises(self):
        with pytest.raises(ValueError, match="pause_duration"):
            build_timeline([("A", 1.0)], pause_duration=-0.1)

    def test_many_segments_total_is_sum(self):
        segments = [(f"char_{i}", 1.5) for i in range(20)]
        _, total = build_timeline(segments, pause_duration=0.15)
        assert total == pytest.approx(20 * (1.5 + 0.15))

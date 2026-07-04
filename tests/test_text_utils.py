"""Unit tests for text_utils.clean_text_for_flow (pure logic, no ML)."""

import pytest

from text_utils import clean_text_for_flow


class TestCleanTextForFlow:
    def test_periods_become_commas(self):
        assert clean_text_for_flow("Hello. World.") == "Hello, World,"

    def test_question_and_exclamation_preserved(self):
        # ? and ! carry intonation and must survive cleaning
        assert clean_text_for_flow("Really?! No way!") == "Really?! No way!"

    def test_no_double_spaces_introduced(self):
        result = clean_text_for_flow("One. Two. Three.")
        assert "  " not in result

    def test_whitespace_trimmed(self):
        assert clean_text_for_flow("  padded text  ") == "padded text"

    def test_empty_string(self):
        assert clean_text_for_flow("") == ""

    def test_text_without_punctuation_unchanged(self):
        assert clean_text_for_flow("no punctuation here") == "no punctuation here"

    def test_ellipsis_collapsed(self):
        result = clean_text_for_flow("Wait...")
        assert "." not in result

    def test_existing_commas_untouched(self):
        assert clean_text_for_flow("a, b, c") == "a, b, c"

    @pytest.mark.parametrize(
        "text",
        [
            "Peter, what are you doing?",
            "This is a test. It has two sentences.",
            "Mixed! Punctuation? Everywhere.",
        ],
    )
    def test_never_returns_leading_or_trailing_space(self, text):
        cleaned = clean_text_for_flow(text)
        assert cleaned == cleaned.strip()

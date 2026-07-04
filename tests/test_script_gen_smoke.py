"""Smoke tests for the OpenRouter script-generation stage.

The OpenAI/OpenRouter client is mocked, so these run offline with no API key
and no network. They verify prompt injection, markdown-fenced JSON parsing,
file output, and fail-soft handling of bad responses.
"""

import json
from unittest.mock import MagicMock

import pytest

import config
import script_gen


def _fake_completion(content):
    """Build a stand-in for an OpenAI ChatCompletion response."""
    message = MagicMock()
    message.content = content
    choice = MagicMock()
    choice.message = message
    completion = MagicMock()
    completion.choices = [choice]
    return completion


@pytest.fixture
def registered_template(tmp_path, monkeypatch):
    """Register a temp prompt template and redirect output to tmp_path."""
    template = tmp_path / "Test.txt"
    template.write_text("Cast: {{CAST_LIST}} | Topic: {{TOPIC}}", encoding="utf-8")
    monkeypatch.setitem(config.PROMPT_TEMPLATES, "Test", str(template))
    monkeypatch.setattr(config, "OUTPUT_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def fake_client(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(script_gen, "_client", client)
    return client


def test_generates_and_writes_valid_json(fake_client, registered_template):
    dialogue = [
        {"character": "Peter Griffin", "dialogue": "Hey."},
        {"character": "Stewie Griffin", "dialogue": "Blast!"},
    ]
    # Response wrapped in a ```json fence to exercise clean_json_output.
    fake_client.chat.completions.create.return_value = _fake_completion(
        "```json\n" + json.dumps(dialogue) + "\n```"
    )

    out_path = script_gen.generate_script(
        "job1", "Test", "Volleyball", ["Peter Griffin", "Stewie Griffin"]
    )

    assert out_path is not None
    with open(out_path, encoding="utf-8") as f:
        assert json.load(f) == dialogue


def test_prompt_template_variables_are_injected(fake_client, registered_template):
    fake_client.chat.completions.create.return_value = _fake_completion("[]")

    script_gen.generate_script("job1", "Test", "Volleyball", ["Peter Griffin"])

    sent_prompt = fake_client.chat.completions.create.call_args.kwargs["messages"][0][
        "content"
    ]
    assert "Peter Griffin" in sent_prompt
    assert "Volleyball" in sent_prompt
    assert "{{TOPIC}}" not in sent_prompt


def test_unknown_category_returns_none(fake_client):
    assert script_gen.generate_script("job1", "NoSuchCategory", "t", ["x"]) is None
    fake_client.chat.completions.create.assert_not_called()


def test_invalid_json_returns_none(fake_client, registered_template):
    fake_client.chat.completions.create.return_value = _fake_completion(
        "sorry, I can't do that"
    )
    assert script_gen.generate_script("job1", "Test", "t", ["x"]) is None


def test_clean_json_output_strips_fence():
    assert script_gen.clean_json_output('```json\n{"a": 1}\n```').strip() == '{"a": 1}'
    assert script_gen.clean_json_output('{"a": 1}') == '{"a": 1}'

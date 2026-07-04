import json
import logging
import os
import re

from openai import OpenAI, OpenAIError

import config

logger = logging.getLogger(__name__)

# OpenRouter model slug. Any model available on OpenRouter works; override
# via the LLM_MODEL env var (e.g. "anthropic/claude-3.5-sonnet",
# "google/gemini-2.0-flash-001", "openai/gpt-4o").
MODEL = os.getenv("LLM_MODEL", "openai/gpt-4o-mini")

_client = None


def get_client() -> OpenAI:
    """Lazily build the LLM client so imports never fail on missing config.

    OpenRouter exposes an OpenAI-compatible endpoint, so we reuse the OpenAI
    SDK and only swap the base URL and key.
    """
    global _client
    if _client is None:
        if not config.OPENROUTER_API_KEY:
            raise RuntimeError("OPENROUTER_API_KEY is not set (see .env.example).")
        # Optional attribution headers used by OpenRouter's model rankings.
        default_headers = {}
        if config.OPENROUTER_SITE_URL:
            default_headers["HTTP-Referer"] = config.OPENROUTER_SITE_URL
        if config.OPENROUTER_APP_NAME:
            default_headers["X-Title"] = config.OPENROUTER_APP_NAME
        _client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=config.OPENROUTER_API_KEY,
            default_headers=default_headers or None,
        )
    return _client

def clean_json_output(raw_text):
    """Removes markdown code blocks if present."""
    match = re.search(r"```(?:json)?\s*(.*)\s*```", raw_text, re.DOTALL)
    if match:
        return match.group(1)
    return raw_text

def generate_script(job_id, category, topic, selected_voices):
    logger.info("[%s] Generating script for: %s", job_id, topic)

    # 1. Get the Prompt Template Path
    if category not in config.PROMPT_TEMPLATES:
        logger.error("[%s] Category '%s' not found in config.", job_id, category)
        return None

    template_path = config.PROMPT_TEMPLATES[category]

    # 2. Read and Inject Variables
    try:
        with open(template_path, "r", encoding="utf-8") as f:
            template = f.read()
    except FileNotFoundError:
        logger.error("[%s] Prompt file missing at %s", job_id, template_path)
        return None

    cast_string = ", ".join(selected_voices)
    final_prompt = template.replace("{{CAST_LIST}}", cast_string)
    final_prompt = final_prompt.replace("{{TOPIC}}", topic)

    # 3. Call LLM
    try:
        completion = get_client().chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": final_prompt}],
        )

        if not completion.choices:
            logger.error("[%s] LLM returned no choices. Response: %s", job_id, completion)
            return None

        raw_response = completion.choices[0].message.content
        if not raw_response:
            logger.error("[%s] LLM message content is empty.", job_id)
            return None

        clean_text = clean_json_output(raw_response)
        script_data = json.loads(clean_text)

    except OpenAIError as e:
        logger.exception("[%s] LLM API call failed: %s", job_id, e)
        return None
    except json.JSONDecodeError as e:
        logger.error("[%s] LLM returned invalid JSON: %s", job_id, e)
        return None

    # 4. Save to Job-Specific File
    output_path = os.path.join(config.OUTPUT_DIR, f"{job_id}_script.json")
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(script_data, f, indent=2)

    logger.info("[%s] Script saved: %s", job_id, output_path)
    return output_path
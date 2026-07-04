"""Shared test setup.

`config` reads secrets from the environment at import time (and raises if
`API_SECRET_KEY` is missing), so we seed dummy values *before* any test module
imports it. `setdefault` means a real local `.env` still wins if present.
"""

import os

os.environ.setdefault("API_SECRET_KEY", "test-secret")
os.environ.setdefault("OPENROUTER_API_KEY", "test-openrouter-key")
os.environ.setdefault("B2_KEY_ID", "test-key-id")
os.environ.setdefault("B2_APPLICATION_KEY", "test-app-key")
os.environ.setdefault("B2_BUCKET", "test-bucket")
os.environ.setdefault("B2_ENDPOINT", "https://s3.test.backblazeb2.com")

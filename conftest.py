"""Root conftest — repo root import path, .env loading, pytest markers."""

import os
from pathlib import Path


def _load_dotenv():
    """Load KEY=VALUE pairs from a repo-root .env into os.environ (no deps).

    Lets live e2e tests pick up credentials (e.g. META_ACCESS_TOKEN) from a
    local .env file without exporting them in the shell. Existing environment
    variables always win.
    """
    env_path = Path(__file__).parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live: end-to-end test that hits a real external API (deselect with "
        "'-m \"not live\"').",
    )

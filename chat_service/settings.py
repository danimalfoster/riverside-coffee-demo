"""Settings for the chat service, read from the environment (or the repo's .env locally)."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_env() -> None:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


load_env()


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


AGENT_ID = os.environ.get("RIVERSIDE_AGENT_ID", "")
ENVIRONMENT_ID = os.environ.get("RIVERSIDE_ENVIRONMENT_ID", "")

# Limits. Each one has an environment variable so they can be tuned on the host without a deploy.
CHAT_BUDGET_CENTS = _int("CHAT_BUDGET_CENTS", 50)            # hard cap per chat, enforced by Anthropic
QUESTIONS_PER_CHAT = _int("QUESTIONS_PER_CHAT", 6)
QUESTIONS_PER_IP_PER_DAY = _int("QUESTIONS_PER_IP_PER_DAY", 10)
QUESTIONS_PER_DAY = _int("QUESTIONS_PER_DAY", 200)            # whole site
MAX_QUESTION_CHARS = _int("MAX_QUESTION_CHARS", 500)
TURN_TIMEOUT_SECONDS = _int("TURN_TIMEOUT_SECONDS", 180)
CHAT_IDLE_MINUTES = _int("CHAT_IDLE_MINUTES", 30)

CLIENT_IP_HEADER = os.environ.get("CLIENT_IP_HEADER", "").strip()

ALLOWED_ORIGINS = [o.strip() for o in os.environ.get(
    "ALLOWED_ORIGINS", "https://louisvilledataguy.com,http://localhost:4321,http://localhost:8000"
).split(",") if o.strip()]

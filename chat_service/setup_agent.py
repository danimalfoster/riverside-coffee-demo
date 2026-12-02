"""Create or update the chatbot's agent and sandbox environment at Anthropic.

Run this once, and again after changing agent_config.py. It creates the agent and
environment the first time and prints their ids; add those to .env (and to the host's
settings) as RIVERSIDE_AGENT_ID and RIVERSIDE_ENVIRONMENT_ID. Later runs update the same
agent, which creates a new version that new chats pick up.

Usage:
    .venv\\Scripts\\python chat_service\\setup_agent.py
"""

import os
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_config as cfg  # noqa: E402
from settings import load_env  # noqa: E402


def main() -> None:
    load_env()
    client = anthropic.Anthropic()

    env_id = os.environ.get("RIVERSIDE_ENVIRONMENT_ID")
    if not env_id:
        env = client.beta.environments.create(name=cfg.ENVIRONMENT_NAME, config=cfg.ENVIRONMENT_CONFIG)
        env_id = env.id
        print(f"Created environment {env_id}")
    else:
        print(f"Using environment {env_id}")

    agent_id = os.environ.get("RIVERSIDE_AGENT_ID")
    fields = dict(name=cfg.AGENT_NAME, model=cfg.MODEL, system=cfg.SYSTEM_PROMPT, tools=cfg.TOOLS)
    if not agent_id:
        agent = client.beta.agents.create(**fields)
        print(f"Created agent {agent.id} (version {agent.version})")
    else:
        current = client.beta.agents.retrieve(agent_id)
        agent = client.beta.agents.update(agent_id, version=current.version, **fields)
        print(f"Updated agent {agent.id} to version {agent.version}")

    print("\nAdd these to .env and to the host's environment settings:")
    print(f"RIVERSIDE_AGENT_ID={agent.id}")
    print(f"RIVERSIDE_ENVIRONMENT_ID={env_id}")


if __name__ == "__main__":
    main()

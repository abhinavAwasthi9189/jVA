"""Loads config.toml (and the API key from the environment) into one object."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

# The project root is the folder that contains the `jarvis` package.
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config.toml"
DEFAULT_PROMPT_PATH = ROOT / "prompts" / "system.md"


@dataclass
class Config:
    """All settings in one place, so the rest of the code never reads files or env."""

    base_url: str
    model: str
    api_key: str
    max_steps: int
    llm_timeout: int
    output_limit: int
    command_timeout: int
    permission_timeout: int
    approve_words: list
    deny_words: list
    auto_run: list
    search_enabled: bool
    search_model: str
    search_result_limit: int
    exit_phrases: list
    extra_blocked: list
    system_prompt: str


def load_config(path=None):
    """Read config.toml, the system prompt, and VELONA_API_KEY."""
    path = Path(path) if path else DEFAULT_CONFIG_PATH

    with open(path, "rb") as f:
        data = tomllib.load(f)

    api_key = os.environ.get("VELONA_API_KEY")
    if not api_key:
        raise RuntimeError(
            "VELONA_API_KEY is not set. Export it in your shell before running Jarvis."
        )

    llm = data["llm"]
    prompt = DEFAULT_PROMPT_PATH.read_text().replace("{home}", str(Path.home()))

    return Config(
        base_url=llm["base_url"],
        model=llm["model"],
        api_key=api_key,
        max_steps=llm["max_steps"],
        llm_timeout=llm["timeout"],
        output_limit=llm["output_limit"],
        command_timeout=data["executor"]["command_timeout"],
        permission_timeout=data["permission"]["timeout"],
        approve_words=data["permission"]["approve"],
        deny_words=data["permission"]["deny"],
        auto_run=data["permission"]["auto_run"],
        search_enabled=data["search"]["enabled"],
        search_model=data["search"]["model"],
        search_result_limit=data["search"]["result_limit"],
        exit_phrases=data["session"]["exit_phrases"],
        extra_blocked=data["safety"]["extra_blocked"],
        system_prompt=prompt,
    )

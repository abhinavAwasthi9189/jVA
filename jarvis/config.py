"""Loads config.toml (and the API key from the environment) into one object."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .context import build as build_context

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
    context_messages: int
    command_timeout: int
    permission_timeout: int
    approve_words: list
    deny_words: list
    auto_run: list
    search_enabled: bool
    search_model: str
    search_result_limit: int
    search_max_per_request: int
    exit_phrases: list
    goodbyes: list
    junk_reply: str
    extra_blocked: list
    tts_enabled: bool
    tts_voice: str
    tts_player: str
    tts_length_scale: float
    tts_volume: float
    stt_enabled: bool
    stt_model: str
    stt_device: str
    stt_compute_type: str
    stt_language: str
    stt_push_to_talk: bool
    stt_silence_ms: int
    stt_max_seconds: int
    stt_listen_timeout: int
    stt_idle_timeout: int
    stt_vad_threshold: float
    stt_max_no_speech: float
    stt_min_logprob: float
    stt_close_on_junk: bool
    stt_samplerate: int
    stt_input_volume: int
    stt_highpass_hz: int
    context_folders: list
    context_apps: dict
    ui_width: int
    ui_height: int
    ui_margin: int
    ui_vertical: str
    wake_enabled: bool
    wake_model: str
    wake_aliases: list
    wake_cooldown: float
    system_prompt: str


def load_config(path=None):
    """Read config.toml, the system prompt, and ASSISTANT_API_KEY."""
    path = Path(path) if path else DEFAULT_CONFIG_PATH

    with open(path, "rb") as f:
        data = tomllib.load(f)

    api_key = os.environ.get("ASSISTANT_API_KEY")
    if not api_key:
        raise RuntimeError(
            "ASSISTANT_API_KEY is not set. Export it in your shell before running Jarvis."
        )

    llm = data["llm"]
    ctx = data["context"]
    # Fill the prompt's placeholders: the user's home dir and today's date. The model
    # has no clock, so without the date it anchors searches to its training year.
    # {context} is the scanned "where things are" map (see jarvis/context.py).
    prompt = (
        DEFAULT_PROMPT_PATH.read_text()
        .replace("{home}", str(Path.home()))
        .replace("{date}", date.today().isoformat())
        .replace("{context}", build_context(ctx["folders"], ctx["apps"]))
    )

    tts = data["tts"]
    # Resolve the voice path against the project root, so the same config works
    # no matter which folder Jarvis is started from.
    voice = Path(tts["voice"])
    if not voice.is_absolute():
        voice = ROOT / voice

    stt = data["stt"]
    ui = data["ui"]
    wake = data["wake"]
    # Resolve the wake model against the project root, like the Piper voice above.
    wake_model = Path(wake["model"])
    if not wake_model.is_absolute():
        wake_model = ROOT / wake_model

    return Config(
        base_url=llm["base_url"],
        model=llm["model"],
        api_key=api_key,
        max_steps=llm["max_steps"],
        llm_timeout=llm["timeout"],
        output_limit=llm["output_limit"],
        context_messages=llm["context_messages"],
        command_timeout=data["executor"]["command_timeout"],
        permission_timeout=data["permission"]["timeout"],
        approve_words=data["permission"]["approve"],
        deny_words=data["permission"]["deny"],
        auto_run=data["permission"]["auto_run"],
        search_enabled=data["search"]["enabled"],
        search_model=data["search"]["model"],
        search_result_limit=data["search"]["result_limit"],
        search_max_per_request=data["search"]["max_per_request"],
        exit_phrases=data["session"]["exit_phrases"],
        goodbyes=data["session"]["goodbyes"],
        junk_reply=data["session"]["junk_reply"],
        extra_blocked=data["safety"]["extra_blocked"],
        tts_enabled=tts["enabled"],
        tts_voice=str(voice),
        tts_player=tts["player"],
        tts_length_scale=tts["length_scale"],
        tts_volume=tts["volume"],
        stt_enabled=stt["enabled"],
        stt_model=stt["model"],
        stt_device=stt["device"],
        stt_compute_type=stt["compute_type"],
        stt_language=stt["language"],
        stt_push_to_talk=stt["push_to_talk"],
        stt_silence_ms=stt["silence_ms"],
        stt_max_seconds=stt["max_seconds"],
        stt_listen_timeout=stt["listen_timeout"],
        stt_idle_timeout=stt["idle_timeout"],
        stt_vad_threshold=stt["vad_threshold"],
        stt_max_no_speech=stt["max_no_speech"],
        stt_min_logprob=stt["min_logprob"],
        stt_close_on_junk=stt["close_on_junk"],
        stt_samplerate=stt["samplerate"],
        stt_input_volume=stt["input_volume"],
        stt_highpass_hz=stt["highpass_hz"],
        context_folders=ctx["folders"],
        context_apps=ctx["apps"],
        ui_width=ui["width"],
        ui_height=ui["height"],
        ui_margin=ui["margin"],
        ui_vertical=ui["vertical"],
        wake_enabled=wake["enabled"],
        wake_model=str(wake_model),
        wake_aliases=wake["aliases"],
        wake_cooldown=wake["cooldown"],
        system_prompt=prompt,
    )

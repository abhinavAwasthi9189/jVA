"""Text-to-speech with Piper: turns the brain's `say` text into sound.

Piper synthesizes a WAV locally (fully offline), and a small player program
(pw-play by default) sends it to PipeWire. If Piper or the voice model is
missing, we print the line and stay silent, so a broken speaker never takes
down a session.
"""

import os
import subprocess
import tempfile
import wave
from pathlib import Path

try:
    from piper_tts import PiperVoice, SynthesisConfig
except ImportError:                      # Piper is not installed in this venv yet
    PiperVoice = None
    SynthesisConfig = None


class Speaker:
    """Speaks text out loud, and prints it so text-only mode still shows replies."""

    def __init__(self, cfg, on_speak_start=None, on_speak_end=None):
        self.cfg = cfg
        # Mic-mute hook. Phase 3 will pass real callbacks here so Jarvis stops
        # listening while it talks and does not hear itself. No-ops for now.
        self.on_speak_start = on_speak_start or (lambda: None)
        self.on_speak_end = on_speak_end or (lambda: None)
        self.voice = self._load_voice()

    def say(self, text):
        """Print the line, then speak it. Printing is never skipped."""
        print(text)
        if self.voice is None or not text.strip():
            return

        self.on_speak_start()
        try:
            self._speak(text)
        finally:
            self.on_speak_end()

    # --- internals ---

    def _load_voice(self):
        """Load the Piper voice once at startup, or return None to stay silent."""
        if not self.cfg.tts_enabled:
            print("[tts] Speech is disabled in config; replies will only be printed.")
            return None
        if PiperVoice is None:
            print("[tts] Piper is not installed; replies will only be printed.")
            return None
        if not Path(self.cfg.tts_voice).exists():
            print(f"[tts] Voice model not found at {self.cfg.tts_voice}; "
                  "replies will only be printed.")
            return None
        try:
            return PiperVoice.load(self.cfg.tts_voice)
        except Exception as exc:         # bad/corrupt model, missing espeak data, ...
            print(f"[tts] Could not load the voice ({type(exc).__name__}); "
                  "replies will only be printed.")
            return None

    def _speak(self, text):
        """Synthesize to a temporary WAV and play it, then clean the file up."""
        # mkstemp gives us a unique file name safely; wave.open needs a path.
        handle, name = tempfile.mkstemp(suffix=".wav")
        os.close(handle)
        path = Path(name)
        try:
            with wave.open(str(path), "wb") as wav:
                self.voice.synthesize_wav(
                    text,
                    wav,
                    SynthesisConfig(
                        length_scale=self.cfg.tts_length_scale,
                        volume=self.cfg.tts_volume,
                    ),
                )
            # A list (no shell=) means the spoken text can never be run as a command.
            subprocess.run([self.cfg.tts_player, str(path)], check=False)
        except OSError as exc:           # player missing, or no sound server
            print(f"[tts] Could not play audio ({exc}); turning speech off.")
            self.voice = None
        finally:
            path.unlink(missing_ok=True)

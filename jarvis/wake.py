"""Wake-word daemon: a tiny, always-on listener for the word "jarvis".

It runs one small Vosk recognizer over the microphone and does nothing else. When it
hears the wake word it gets out of the way:

  1. it closes the microphone, because only one program may hold the mic at a time;
  2. it runs one session (the dialog) as a child process and waits for it to exit;
  3. it opens the microphone again and goes back to listening.

Nothing here touches the network, and nothing is ever sent anywhere: Vosk runs the
wake word on your machine. Only the *session* talks to the LLM, and only with the text
of your request.

The vocabulary is restricted to the wake word (plus a catch-all), which keeps the CPU
cost low and stops Vosk from trying to transcribe the whole room.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import sounddevice as sd
from vosk import KaldiRecognizer, Model, SetLogLevel

from .config import ROOT

# Vosk prints a banner and per-utterance logs. We only want our own output.
SetLogLevel(-1)

# Vosk and the wake model expect 16 kHz mono.
RATE = 16000
# One read is a quarter of a second: plenty for a single word, and cheap on the CPU.
BLOCK = 4000


class WakeDaemon:
    def __init__(self, cfg, session_command=None):
        self.cfg = cfg
        self.aliases = [a.lower() for a in cfg.wake_aliases]
        self.model_path = cfg.wake_model
        self.cooldown = cfg.wake_cooldown
        # What a session is: the Phase 4 dialog, run with the same Python we run under.
        self.session_command = session_command or [
            sys.executable, str(ROOT / "main_cli.py"), "--gui",
        ]
        self._model = None
        self._stream = None

    def run(self):
        """Listen forever. Each time the wake word is heard, run one session."""
        self._load_model()
        print(f"[wake] Listening for {', '.join(self.aliases)} ...")
        while True:
            self._open_mic()
            try:
                self._listen_until_wake()
            finally:
                self._release_mic()
            self._run_session()
            # Drop any trailing sound (the last words of the session) before listening
            # again, so the tail of a goodbye cannot start a fresh session.
            time.sleep(self.cooldown)

    # --- listening ---

    def _load_model(self):
        if not Path(self.model_path).is_dir():
            raise RuntimeError(
                f"Vosk model not found at {self.model_path}. "
                "Download it first (see running.md, Phase 5)."
            )
        self._model = Model(self.model_path)

    def _open_mic(self):
        self._stream = sd.InputStream(
            samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
        )
        self._stream.start()

    def _release_mic(self):
        """Close the capture stream so the session process can take the microphone."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _listen_until_wake(self):
        """Read audio until the wake word appears."""
        # A fresh recognizer each time, so nothing carries over from the last session.
        grammar = json.dumps(self.aliases + ["[unk]"])
        recognizer = KaldiRecognizer(self._model, RATE, grammar)
        while True:
            data, overflowed = self._stream.read(BLOCK)
            if overflowed:
                continue                      # a dropped block only delays the word
            audio = data.tobytes()
            if recognizer.AcceptWaveform(audio):
                if self._heard(json.loads(recognizer.Result()).get("text", "")):
                    return
            # Also watch the in-progress text: it fires the moment "jarvis" is
            # recognised, instead of waiting for the pause that ends an utterance.
            elif self._heard(json.loads(recognizer.PartialResult()).get("partial", "")):
                return

    def _heard(self, text):
        """True if any alias appears anywhere in what Vosk wrote down."""
        text = text.lower()
        return any(alias in text for alias in self.aliases)

    # --- one session ---

    def _run_session(self):
        """Run one session and wait for it to finish before listening again."""
        print("[wake] Wake word heard - starting a session.")
        try:
            subprocess.run(self.session_command, cwd=ROOT)
        except FileNotFoundError as exc:
            print(f"[wake] Could not start the session: {exc}")
        print("[wake] Session ended - listening again.")

"""Speech-to-text: silero VAD decides when you start and stop talking; faster-whisper
writes down what you said. Both models are already on disk (Whisper downloads once),
and nothing is sent anywhere.

Two pieces:
  `Transcriber` - audio in, text out.
  `Listener`    - drives the microphone and returns one utterance as text.

The VAD is the same silero model faster-whisper uses internally (`vad.get_vad_model`),
so we do not install silero separately. It speaks in probabilities: we feed it a short
window of audio and take the probability for the newest 32 ms frame.
"""

import time
from collections import deque

import numpy as np
from faster_whisper import WhisperModel, vad

# Whisper and silero VAD both expect 16 kHz mono. Recording at any other rate would be
# treated as 16 kHz, so the words would come out wrong (slow or fast speech).
REQUIRED_RATE = 16000

# How many 32 ms frames of history the VAD sees. A lone frame has no context, so a
# short window makes it much steadier at the start of a sentence.
VAD_WINDOW_FRAMES = 8


class Transcriber:
    """Turns recorded audio into text with faster-whisper."""

    def __init__(self, cfg):
        self.language = cfg.stt_language
        self.model = WhisperModel(
            cfg.stt_model,
            device=cfg.stt_device,
            compute_type=cfg.stt_compute_type,
        )

    def text(self, audio):
        """Text for one utterance. Empty string if nothing recognisable was said."""
        if audio is None or len(audio) == 0:
            return ""
        # Whisper's front-end works on a fixed scale, so a quiet recording loses
        # detail in the log-mel step. Bring the loudest sample up near full scale,
        # but cap the boost at 10x: blowing near-silence up to full scale is how
        # Whisper ends up inventing whole sentences.
        peak = float(np.abs(audio).max())
        if peak > 1e-5:
            audio = audio * min(0.7 / peak, 10.0)
        segments, _info = self.model.transcribe(
            audio,
            language=self.language,
            # Strip silence before transcribing. Without this, Whisper invents polite
            # filler like "Thank you." when handed near-silence.
            vad_filter=True,
            # Do not let one guessed word bias the next: short commands stay honest.
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()


class Listener:
    """Waits for speech on the mic and returns one utterance as text."""

    def __init__(self, cfg, mic, transcriber=None, vad_model=None):
        if mic.samplerate != REQUIRED_RATE:
            raise ValueError(
                f"stt.samplerate must be {REQUIRED_RATE}, got {mic.samplerate}. "
                "Whisper would mis-hear the recording."
            )
        self.cfg = cfg
        self.mic = mic
        self.transcriber = transcriber or Transcriber(cfg)
        self.vad = vad_model or vad.get_vad_model()
        # Length of one frame in milliseconds, so we can measure silence in seconds.
        self.frame_ms = 1000 * mic.blocksize / mic.samplerate

    def hear(self, push_to_talk=None, timeout=None):
        """Return what was said, or None if nothing was heard.

        push_to_talk=True waits for Enter first (so Jarvis is not listening to the room
        the whole time). False starts recording as soon as speech is detected, which is
        what a yes/no answer needs.
        """
        push = self.cfg.stt_push_to_talk if push_to_talk is None else push_to_talk
        # The mic runs the whole session, so the queue holds sound from before we were
        # asked to listen. Drop it, or the first thing we record is stale.
        self.mic.flush()
        if push:
            input("  (press Enter, then speak) ")
            self.mic.flush()           # and drop the sound of you reading the prompt
        elif not self._wait_for_speech(timeout or self.cfg.stt_listen_timeout):
            return None

        audio = self._record_until_silence()
        if audio is None:
            return None
        return self.transcriber.text(audio) or None

    # --- internals ---

    def _wait_for_speech(self, timeout):
        """Block until the VAD hears speech. False if none arrives in time."""
        window = deque(maxlen=VAD_WINDOW_FRAMES)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.mic.is_open():
                return False           # the session is closing: stop waiting at once
            frame = self.mic.read(timeout=0.5)
            if frame is None:
                continue
            window.append(frame)
            if self._speech_prob(window) >= self.cfg.stt_vad_threshold:
                return True
        return False

    def _record_until_silence(self):
        """Record until the VAD has seen enough quiet. None if speech never started."""
        window = deque(maxlen=VAD_WINDOW_FRAMES)
        chunks = []
        started = False
        silence_ms = 0.0
        max_frames = int(self.cfg.stt_max_seconds * 1000 / self.frame_ms)

        while len(chunks) < max_frames:
            if not self.mic.is_open():
                break                      # session closing: stop recording now
            frame = self.mic.read(timeout=1.0)
            if frame is None:
                break                      # mic closed, or nothing arriving at all
            window.append(frame)
            chunks.append(frame)

            if self._speech_prob(window) >= self.cfg.stt_vad_threshold:
                started = True
                silence_ms = 0.0
            elif started:
                silence_ms += self.frame_ms
                if silence_ms >= self.cfg.stt_silence_ms:
                    break                  # you stopped talking: end of turn

        if not started:
            return None
        return np.concatenate(chunks)

    def _speech_prob(self, window):
        """Silero's speech probability for the newest frame, judged in context."""
        if len(window) < VAD_WINDOW_FRAMES:
            return 0.0                     # not enough history to judge yet
        return float(self.vad(np.concatenate(window))[-1])

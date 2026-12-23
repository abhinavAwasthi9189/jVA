"""Microphone input through PipeWire.

`Mic` keeps one capture stream open and drops each 32 ms frame into a queue, so a
listener can read frames one at a time without the device buffer overflowing.

Two things happen to the sound before you ever see it:

  * The input gain is pinned to a safe value. This laptop's codec switches on a
    microphone boost of +10 dB above about 45% volume, and that clips the ADC. A
    clipped recording is not "loud" anywhere useful: the distortion is spread over
    the whole spectrum, and Whisper answers with invented sentences.
  * A high-pass removes the very loud rumble below ~100 Hz that the built-in mic
    picks up from the chassis. It eats most of the headroom and fools the VAD.

`mute()` is the important part: while Jarvis is speaking we throw frames away, so it
never hears itself. The queue holds nothing, so when we unmute there is no stale audio
from its own voice waiting to be transcribed.
"""

import queue
import subprocess

import numpy as np
import sounddevice as sd


def _pactl(*args):
    """Run pactl and return its stdout, or "" if it is missing or unhappy."""
    try:
        done = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout


def _default_source():
    """Name of the microphone PipeWire will use, or "" if we cannot ask."""
    return _pactl("get-default-source").strip()


def _source_volume(name):
    """The source's volume as a string like "35%", or None if unreadable."""
    for line in _pactl("get-source-volume", name).splitlines():
        if "Volume:" in line:
            parts = line.split("Volume:")[1].split("/")
            if len(parts) > 1:
                return parts[1].strip()
    return None


def _biquad_hp(fc, samplerate, q=0.70710678):
    """Coefficients of one 2nd-order Butterworth high-pass section.

    A biquad is just the standard "two past inputs, two past outputs" filter. `q`
    at 1/sqrt(2) is what makes it maximally flat (no boost at the corner).
    """
    w0 = 2 * np.pi * fc / samplerate
    alpha = np.sin(w0) / (2 * q)
    cos_w0 = np.cos(w0)
    a0 = 1 + alpha
    return ((1 + cos_w0) / 2 / a0,      # b0
            -(1 + cos_w0) / a0,         # b1
            (1 + cos_w0) / 2 / a0,      # b2
            -2 * cos_w0 / a0,           # a1
            (1 - alpha) / a0)           # a2


class HighPass:
    """4th-order high-pass: two biquad sections in a row.

    One section rolls off at 12 dB per octave, which is too gentle to beat a
    rumble that is 30 dB louder than your voice; two in a row make it 24 dB per
    octave. State is carried between blocks, so filtering block by block gives the
    same result as filtering the whole recording.
    """

    def __init__(self, fc, samplerate):
        self._coeffs = [_biquad_hp(fc, samplerate) for _ in range(2)]
        self.reset()

    def reset(self):
        """Forget the filter's history (past inputs x1,x2 and outputs y1,y2)."""
        self._state = [[0.0, 0.0, 0.0, 0.0] for _ in self._coeffs]

    def __call__(self, block):
        out = block.astype(np.float64)
        for i, (b0, b1, b2, a1, a2) in enumerate(self._coeffs):
            x1, x2, y1, y2 = self._state[i]
            done = np.empty_like(out)
            for n, value in enumerate(out):
                result = b0 * value + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
                x2, x1, y2, y1 = x1, value, y1, result
                done[n] = result
            self._state[i] = (x1, x2, y1, y2)
            out = done
        return out.astype(np.float32)


class Mic:
    def __init__(self, cfg):
        self.samplerate = cfg.stt_samplerate
        # 512 samples = 32 ms at 16 kHz. That is silero VAD's native frame size, so the
        # VAD can judge each frame on its own without extra cropping.
        self.blocksize = 512
        self.volume = cfg.stt_input_volume
        self._queue = queue.Queue()
        self._muted = False
        self._stream = None
        self._filter = HighPass(cfg.stt_highpass_hz, self.samplerate)
        # Where the volume came from, so close() can hand it back untouched.
        self._source = None
        self._old_volume = None

    # --- lifecycle ---

    def open(self):
        """Start capturing. Calling it twice is harmless."""
        if self._stream is not None:
            return
        self._pin_volume()
        self._stream = sd.InputStream(
            samplerate=self.samplerate,
            blocksize=self.blocksize,
            channels=1,
            dtype="float32",
            callback=self._on_audio,
        )
        self._stream.start()

    def close(self):
        if self._stream is None:
            return
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self._restore_volume()

    def is_open(self):
        """True while the capture stream is running. False after close()."""
        return self._stream is not None

    # --- muting (wired to the speaker's start/end hooks) ---

    def mute(self):
        """Start throwing audio away. Called just before Jarvis speaks."""
        self._muted = True
        self.flush()

    def unmute(self):
        """Start keeping audio again, discarding whatever arrived while muted."""
        self.flush()
        # The filter sat untouched while Jarvis spoke, so its history is stale; a
        # leftover value would arrive as a click at the start of your sentence.
        self._filter.reset()
        self._muted = False

    # --- reading ---

    def flush(self):
        """Throw away everything captured so far."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def read(self, timeout=None):
        """The next block of mono float32 audio, or None if nothing arrived in time."""
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    # --- internals ---

    def _pin_volume(self):
        """Force the input gain to a value that will not clip, and remember the old one."""
        name = _default_source()
        if not name:
            return
        self._source = name
        self._old_volume = _source_volume(name)
        _pactl("set-source-volume", name, f"{self.volume}%")

    def _restore_volume(self):
        if self._source and self._old_volume:
            _pactl("set-source-volume", self._source, self._old_volume)
        self._source = self._old_volume = None

    def _on_audio(self, indata, frames, time_info, status):
        # Runs on PortAudio's own thread. Keep it short and never raise in here,
        # or PortAudio kills the stream.
        if self._muted:
            return
        self._queue.put(self._filter(indata[:, 0]))

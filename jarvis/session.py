"""One Jarvis session: greet, listen, think, act, exit.

The session does not know whether it is talking to a terminal or a window. Everything
it shows or asks goes through a small `ui` object (TerminalUI in main_cli.py, DialogUI
in jarvis/ui.py). Keeping the logic here means the Phase 4 dialog reuses it unchanged,
and the session can still run without any UI (a plain TerminalUI).

The `ui` object must provide:
    notice(text)             a one-off line (warnings, "loading ...")
    status(text)             the live state: listening / thinking / speaking
    say(text)                a line Jarvis says
    command(command, auto)   a command about to run (auto = read-only, no prompt)
    ask_request(listen)      get one request; returns text or None
    ask_answer(prompt, listen)  get a yes/no answer; returns text or None
    finished()               the session is over
`listen` is a zero-arg callable that records one utterance and returns text or None;
it is None when there is no microphone (then the ui falls back to typing).
"""

import random

from .audio import Mic
from .brain import Agent
from .permission import Permission
from .stt import Listener
from .tts import Speaker

# What Jarvis says when a session starts (used after the wake word in Phase 5).
GREETING = "Yes?"


class Session:
    def __init__(self, cfg, ui, greet=None):
        self.cfg = cfg
        self.ui = ui
        self.greet = greet
        self.speaker = Speaker(cfg)
        self.mic = None
        self.listener = None
        self._stopping = False
        self._open_mic()

        if self.listener is not None:
            # Jarvis must not hear itself: mute the mic for exactly as long as it speaks.
            self.speaker.on_speak_start = self.mic.mute
            self.speaker.on_speak_end = self.mic.unmute

        permission = Permission(
            cfg.approve_words,
            cfg.deny_words,
            auto_run=cfg.auto_run,
            timeout=cfg.permission_timeout,
            input_fn=self._hear_answer,
            on_command=ui.command,          # the ui shows the command, not permission.py
        )
        self.agent = Agent(cfg, speak=self._say, permission=permission)

    def run(self):
        """Greet, then handle requests until the user says goodbye (or interrupts)."""
        try:
            if self.greet:
                self._say(self.greet)
            while not self._stopping:
                request = self._hear_request()
                if self._stopping:
                    break
                if self._heard_junk():
                    self._junk()
                    continue
                if request is None:
                    # Nothing said for the whole idle window: end quietly (AGENTS.md 4.5).
                    self.ui.notice("[session] no speech - closing.")
                    break
                if not request.strip():
                    continue
                if any(phrase in request.lower() for phrase in self.cfg.exit_phrases):
                    self._say(random.choice(self.cfg.goodbyes))
                    break
                self.agent.run(request)
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            if self.mic is not None:
                self.mic.close()
            self.ui.finished()

    def stop(self):
        """End the session now: release the mic (restoring the input gain) and stop.

        Called from the UI thread when the window is closed, so it does the one cleanup
        that must not be skipped: giving the microphone's volume back.
        """
        self._stopping = True
        if self.mic is not None:
            self.mic.close()
            self.mic = None

    # --- internals ---

    def _heard_junk(self):
        """True if the last utterance was thrown away as invented (see stt.py)."""
        return self.listener is not None and self.listener.last_junk

    def _junk(self):
        """An utterance nobody can trust: do not act on it, and undo our own launch.

        Whisper invents words from noise and the model will happily act on them - that is
        how an app ends up opening on its own. So the words never reach the model at all.
        If we had just opened something ourselves, we close it again; a window you opened
        is never touched, because we only hold handles to our own (Agent.close_launched).
        """
        self._say(self.cfg.junk_reply)
        if not self.cfg.stt_close_on_junk:
            return
        closed = self.agent.close_launched()
        if closed:
            self._say("I have closed it again, sir.")
            for command in closed:
                self.ui.notice(f"[junk] closed: {command}")

    def _open_mic(self):
        """Open the microphone and load the speech model, or fall back to typing."""
        if not self.cfg.stt_enabled:
            return
        try:
            self.ui.notice("[stt] Loading the speech model ...")
            self.mic = Mic(self.cfg)
            self.mic.open()
            self.listener = Listener(self.cfg, self.mic)
        except Exception as exc:               # no mic, bad model, no sound server
            self.ui.notice(f"[stt] Voice input unavailable ({type(exc).__name__}: {exc}); "
                           "you can type instead.")
            self.mic = self.listener = None

    def _say(self, text):
        """Print + speak a line (Speaker) and show it in the ui (dialog)."""
        self.speaker.say(text)
        self.ui.say(text)

    def _listen_once(self, timeout):
        """Record one utterance, or None if no speech starts within `timeout` seconds.

        There is no Enter key here: the microphone is already open, so after Jarvis
        stops speaking we simply start listening (the VAD decides when you finish).
        """
        if self.listener is None:
            return None
        return self.listener.hear(push_to_talk=False, timeout=timeout)

    def _hear_request(self):
        """Listen for one request. A long silence means the user has walked away."""
        self.ui.status("listening")
        listen = self._listen_arg(self.cfg.stt_idle_timeout)
        return self.ui.ask_request(listen)

    def _hear_answer(self, prompt):
        """Yes/no for one command. Used by Permission as its input_fn."""
        self.ui.status("waiting for your answer")
        self._say("Okay?")
        answer = self.ui.ask_answer(prompt, self._listen_arg(self.cfg.stt_listen_timeout))
        if answer is None and self._heard_junk():
            # An invented answer is just an unclear one: say so, and let the permission
            # flow treat it as a denial (denying is the safe direction).
            self._say(self.cfg.junk_reply)
        return answer

    def _listen_arg(self, timeout):
        """The callable a ui uses to record one utterance, or None when there is no mic."""
        if self.listener is None:
            return None
        return lambda: self._listen_once(timeout)

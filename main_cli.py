"""Phases 1-3 entry point: talk (or type) to Jarvis in the terminal; it speaks back.

Voice input is optional. If the microphone or the speech model is missing, Jarvis says
so once and falls back to typing, so a broken mic is never fatal.
"""

from jarvis.audio import Mic
from jarvis.brain import Agent
from jarvis.config import load_config
from jarvis.permission import Permission
from jarvis.stt import Listener
from jarvis.tts import Speaker


def main():
    cfg = load_config()
    speaker = Speaker(cfg)

    mic = None
    listener = None
    if cfg.stt_enabled:
        try:
            print("[stt] Loading the speech model ...")
            mic = Mic(cfg)
            mic.open()
            listener = Listener(cfg, mic)
        except Exception as exc:                  # no mic, bad model, no sound server
            print(f"[stt] Voice input unavailable ({type(exc).__name__}: {exc}); "
                  "you can type instead.")
            mic = listener = None

    if listener is not None:
        # Jarvis must not hear itself: mute the mic for exactly as long as it speaks.
        speaker.on_speak_start = mic.mute
        speaker.on_speak_end = mic.unmute

    def hear_request():
        """One request from me, by voice or by typing."""
        if listener is None:
            return input("You: ")

        print("You: ", end="", flush=True)
        text = listener.hear()
        print(text or "[did not catch that]")
        return text

    def hear_answer(prompt):
        """Yes/no for one command. The brain has already said what it wants to do."""
        print(prompt.strip())                     # keep the question in the transcript
        speaker.say("Okay?")
        return listener.hear(push_to_talk=False, timeout=cfg.stt_listen_timeout)

    permission = Permission(
        cfg.approve_words,
        cfg.deny_words,
        auto_run=cfg.auto_run,
        timeout=cfg.permission_timeout,
        input_fn=hear_answer if listener is not None else input,
    )
    agent = Agent(cfg, speak=speaker.say, permission=permission)

    if listener is None:
        print("Jarvis (text mode). Type a request, or 'exit' to quit.\n")
    else:
        print("Jarvis (voice mode). Press Enter, then speak; pause to finish.\n")

    try:
        while True:
            try:
                request = hear_request()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if request is None or not request.strip():
                continue

            if any(phrase in request.lower() for phrase in cfg.exit_phrases):
                speaker.say("Bye!")
                break

            agent.run(request)
    finally:
        if mic is not None:
            mic.close()


if __name__ == "__main__":
    main()

"""Entry point for Jarvis.

No flag: talk or type in the terminal, exactly like Phases 1-3.
`--gui`: the same session, shown in a small always-on-top dialog (Phase 4).

The session logic lives in jarvis/session.py; this file only supplies the terminal
`ui` and picks which front end to run.
"""

import sys

from jarvis.config import load_config
from jarvis.session import Session


class TerminalUI:
    """Shows a session in the terminal and reads typed answers. The session's `ui`."""

    def notice(self, text):
        print(text)

    def status(self, text):
        pass                      # the terminal shows state through what it prints

    def say(self, text):
        pass                      # Speaker already printed it

    def command(self, command, auto):
        if auto:
            print(f"\nCommand: {command}  (read-only, running without asking)")
        else:
            print(f"\nCommand: {command}")

    def ask_request(self, listen):
        if listen is None:
            return input("You: ")
        print("You: ", end="", flush=True)
        input("  (press Enter, then speak) ")
        text = listen()
        print(text or "[did not catch that]")
        return text

    def ask_answer(self, prompt, listen):
        if listen is None:
            return input(prompt)
        print(prompt.strip())
        return listen()

    def finished(self):
        pass


def main():
    cfg = load_config()

    if "--gui" in sys.argv[1:]:
        from jarvis.ui import run_gui
        run_gui(cfg)
        return

    session = Session(cfg, TerminalUI())
    if session.listener is None:
        print("Jarvis (text mode). Type a request, or 'exit' to quit.\n")
    else:
        print("Jarvis (voice mode). Press Enter, then speak; pause to finish.\n")
    session.run()


if __name__ == "__main__":
    main()

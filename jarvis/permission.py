"""Decide whether a command needs permission, and ask for it.

Two kinds of command run without asking: read-only ones (ls, cat, grep, git status, ...)
and launch-only ones that just open a window (konsole, steam, okular, flatpak run <app>).
Anything that might change files or the system asks first. Phase 1 asks with typed yes/no;
later phases pass a different `input_fn` (voice or a dialog button) without changing this
logic.
"""

import os
import re
import select
import sys

# Shell syntax that can hide a command or write data. If any of it appears, we always ask.
RISKY_SYNTAX = re.compile(
    r"`"        # backtick command substitution
    r"|\$\("    # $(...) command substitution
    r"|>>?"     # > or >> writes to a file
    r"|<"       # < reads from a file / heredoc
)

# Split a chained command into parts on shell operators. Each part is checked on its own,
# so `ls; rm -rf ~` is not treated as an `ls` command.
SEGMENT_SPLIT = re.compile(r"\|\||&&|[;|&\n]")

# `git` is only auto-run for these read-only subcommands.
GIT_READ_ONLY = {
    "status", "log", "diff", "show", "branch", "remote", "describe",
    "rev-parse", "ls-files", "blame", "shortlog", "tag",
}

# `find` is only auto-run when it cannot delete or run anything.
FIND_DANGEROUS = {
    "-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls",
}

# `konsole` only opens a window. `konsole -e <program>` would run any program without
# asking first, which is the one thing this flow exists to prevent, so that still asks.
KONSOLE_RUNS_PROGRAM = "-e"

# `flatpak run <app>` just opens an app, but `flatpak install/update/remove` changes the
# system, and extra options can run something inside the sandbox (`--command=sh`). So only
# the exact shape `flatpak run <app-id>` is auto; anything else asks.
FLATPAK_APP_ID = re.compile(r"[A-Za-z0-9_.\-]+")


class Permission:
    def __init__(self, approve, deny, auto_run=(), timeout=0, input_fn=input,
                 on_command=None):
        self.approve = {w.lower() for w in approve}
        self.deny = {w.lower() for w in deny}
        self.auto_run = set(auto_run)
        self.timeout = timeout
        self._input = input_fn
        # How a command is shown before it runs. The default prints it for the terminal;
        # the Phase 4 dialog passes a callback that puts it in the window instead.
        self._on_command = on_command or self._print_command

    def classify(self, command):
        """Return "auto" if the command is read-only, otherwise "ask"."""
        if not command.strip():
            return "ask"
        if RISKY_SYNTAX.search(command):
            return "ask"
        for segment in SEGMENT_SPLIT.split(command):
            segment = segment.strip()
            if segment and not self._segment_is_safe(segment):
                return "ask"
        return "auto"

    def show_auto(self, command):
        """Show a read-only command we are running without asking."""
        self._on_command(command, True)

    def ask(self, command):
        """Show `command` and return True if the user approves it."""
        self._on_command(command, False)
        for prompt in ("Run it? [y/n] ", "Please answer yes or no. [y/n] "):
            answer = self._read(prompt)
            if answer is not None:
                return answer
        print("  Did not understand that - treating it as no.")
        return False

    # --- internals ---

    def _print_command(self, command, auto):
        """Default display: write the command to the terminal."""
        if auto:
            print(f"\nCommand: {command}  (running without asking)")
        else:
            print(f"\nCommand: {command}")

    def _segment_is_safe(self, segment):
        tokens = segment.split()
        name = os.path.basename(tokens[0].strip("'\""))
        if name not in self.auto_run:
            return False
        if name == "git":
            return len(tokens) > 1 and tokens[1] in GIT_READ_ONLY
        if name == "find":
            return not any(t in FIND_DANGEROUS for t in tokens)
        if name == "konsole":
            return KONSOLE_RUNS_PROGRAM not in tokens
        if name == "flatpak":
            # Exactly `flatpak run <app-id>`, nothing else.
            return (len(tokens) == 3 and tokens[1] == "run"
                    and FLATPAK_APP_ID.fullmatch(tokens[2]) is not None)
        return True

    def _read(self, prompt):
        text = self._get_input(prompt)
        if text is None:                       # timed out
            print("  No answer - treating it as no.")
            return False
        return self._interpret(text)

    def _interpret(self, text):
        """True = approve, False = deny, None = not understood."""
        cleaned = text.lower().strip().strip(".!?")
        if cleaned in self.approve:
            return True
        if cleaned in self.deny:
            return False

        # Also accept a leading word, e.g. "yes please" or "no thanks".
        words = cleaned.split()
        if not words:
            return None
        if words[0] in self.approve:
            return True
        if words[0] in self.deny:
            return False
        return None

    def _get_input(self, prompt):
        if not self.timeout:                   # 0 = wait as long as it takes
            return self._input(prompt)

        # Timed read: watch stdin for up to `timeout` seconds.
        sys.stdout.write(prompt)
        sys.stdout.flush()
        ready, _, _ = select.select([sys.stdin], [], [], self.timeout)
        if not ready:
            print()
            return None
        return sys.stdin.readline()

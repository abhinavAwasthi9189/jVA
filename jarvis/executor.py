"""Runs one approved shell command and reports what happened."""

import os
import shlex
import subprocess

# GUI apps must not block the agent loop, so they are launched in the background
# and we do not wait for them to finish. Matched on the first word of the command.
DETACHED_LAUNCHERS = {
    "xdg-open", "kde-open", "gtk-launch", "dolphin", "nautilus",
    "firefox", "chromium", "google-chrome", "code",
    # Needed by the app list in [context.apps]: each one opens a window and would
    # otherwise hold the agent loop for the whole command timeout.
    "konsole", "steam", "okular",
}

# Commands recognised by their first two words. `flatpak run <app>` opens a window and
# then waits for it to close, so it has to be detached; bare `flatpak` is deliberately
# left out, so `flatpak install ...` is still waited on (and timed out) like any other
# command that changes the system.
DETACHED_PAIRS = {("flatpak", "run")}


def run(command, timeout, output_limit):
    """Run `command` and return a result dict.

    Result keys: stdout, stderr, exit_code, timed_out, detached, proc.
    `proc` is the Popen handle for a detached launch (None otherwise), kept so the app
    can be closed again later.
    """
    if _is_detached(command):
        proc = subprocess.Popen(
            command,
            shell=True,
            start_new_session=True,          # detach from our process group
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"stdout": "", "stderr": "", "exit_code": 0,
                "timed_out": False, "detached": True, "proc": proc}

    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return {"stdout": exc.stdout or "", "stderr": exc.stderr or "",
                "exit_code": None, "timed_out": True, "detached": False, "proc": None}

    return {"stdout": proc.stdout, "stderr": proc.stderr,
            "exit_code": proc.returncode, "timed_out": False, "detached": False,
            "proc": None}


def format_result(result, limit, timeout=None):
    """Turn a result into the text we send back to the model.

    Long output is truncated to the last `limit` characters.
    """
    parts = []
    if result["detached"]:
        parts.append("Command launched in the background (not waited on).")
    else:
        parts.append(f"exit code: {result['exit_code']}")
    if result["stdout"]:
        parts.append("stdout:\n" + result["stdout"])
    if result["stderr"]:
        parts.append("stderr:\n" + result["stderr"])
    if result["timed_out"]:
        parts.append(f"Command timed out after {timeout}s and was killed.")

    text = "\n".join(parts)
    if len(text) > limit:
        text = "...[earlier output truncated]...\n" + text[-limit:]
    return text


def _is_detached(command):
    """True if the command starts with a known GUI launcher."""
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if not words:
        return False
    if os.path.basename(words[0]) in DETACHED_LAUNCHERS:
        return True
    return len(words) > 1 and (os.path.basename(words[0]), words[1]) in DETACHED_PAIRS

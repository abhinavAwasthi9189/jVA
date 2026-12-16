"""Runs one approved shell command and reports what happened."""

import os
import shlex
import subprocess

# GUI apps must not block the agent loop, so they are launched in the background
# and we do not wait for them to finish. Matched on the first word of the command.
DETACHED_LAUNCHERS = {
    "xdg-open", "kde-open", "gtk-launch", "dolphin", "nautilus",
    "firefox", "chromium", "google-chrome", "code",
}


def run(command, timeout, output_limit):
    """Run `command` and return a result dict.

    Result keys: stdout, stderr, exit_code, timed_out, detached.
    """
    if _is_detached(command):
        subprocess.Popen(
            command,
            shell=True,
            start_new_session=True,          # detach from our process group
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"stdout": "", "stderr": "", "exit_code": 0,
                "timed_out": False, "detached": True}

    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return {"stdout": exc.stdout or "", "stderr": exc.stderr or "",
                "exit_code": None, "timed_out": True, "detached": False}

    return {"stdout": proc.stdout, "stderr": proc.stderr,
            "exit_code": proc.returncode, "timed_out": False, "detached": False}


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
        first = shlex.split(command)[0]
    except (ValueError, IndexError):
        return False
    return os.path.basename(first) in DETACHED_LAUNCHERS

"""Hard block list. A command matching any rule here never runs, even if you say yes."""

import re

# Each rule: (label used in tests, compiled regex, reason spoken to the user).
RULES = [
    ("sudo", re.compile(r"\bsudo\b"),
     "commands run with sudo are blocked"),

    ("dd", re.compile(r"\bdd\b"),
     "raw disk writes with dd are blocked"),

    ("mkfs", re.compile(r"\bmkfs(\.\w+)?\b"),
     "formatting a disk is blocked"),

    ("fork-bomb", re.compile(r":\s*\(\s*\)\s*\{"),
     "fork bombs are blocked"),

    ("chmod-777-root", re.compile(r"\bchmod\b.*\b777\b.*\s/(\s|$|\*)"),
     "chmod 777 on the root directory is blocked"),

    ("block-device-write", re.compile(r">\s*/dev/(sd|nvme|hd|vd|mmcblk|loop)"),
     "writing directly to a disk device is blocked"),

    ("pipe-to-shell", re.compile(r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(\w*/)?(ba|z|k|da)?sh\b"),
     "piping a download straight into a shell is blocked"),

    # rm -rf of / or ~ (paths deeper than that are allowed, e.g. ~/Downloads).
    ("rm-rf-root", re.compile(r"\brm\b[^|;&]*\s-[a-z]*r[a-z]*f[a-z]*\s+(/|~|\$HOME)(\s|$|\*)"),
     "recursively deleting the root or home directory is blocked"),
    ("rm-fr-root", re.compile(r"\brm\b[^|;&]*\s-[a-z]*f[a-z]*r[a-z]*\s+(/|~|\$HOME)(\s|$|\*)"),
     "recursively deleting the root or home directory is blocked"),
    ("rm-r-f-root", re.compile(r"\brm\b[^|;&]*\s+-r\b[^|;&]*\s+-f\b[^|;&]*\s+(/|~|\$HOME)(\s|$|\*)"),
     "recursively deleting the root or home directory is blocked"),
]


def check_command(command, extra_blocked=()):
    """Return a spoken reason if the command is blocked, otherwise None.

    `extra_blocked` is a list of regex strings from config.toml.
    """
    for _label, pattern, reason in RULES:
        if pattern.search(command):
            return reason

    for pattern in extra_blocked:
        try:
            if re.search(pattern, command):
                return "this command matches a rule you added in config"
        except re.error:
            # A broken custom pattern should not crash Jarvis; ignore it.
            continue

    return None

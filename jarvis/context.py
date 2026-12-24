"""Builds the "where things are" block that is added to the system prompt.

The model cannot see this machine, so it guesses folder paths and app commands and
gets them wrong. Instead of a list written by hand (which goes stale the moment a
project or book changes), this walks the folders named in config.toml and prints a
short tree. It runs once at startup; nothing here touches the network or the mic.
"""

from pathlib import Path

INDENT = "  "          # one indent step per folder level
HEADER = "WHERE THINGS ARE ON THIS MACHINE"


def build(folders, apps):
    """Render the config `[context]` entries as one plain-text block."""
    lines = [HEADER, "(paths are absolute; always quote a path that contains a space)"]

    for entry in folders:
        path = Path(entry["path"]).expanduser()
        if not path.is_dir():
            continue       # moved or deleted since config was written: skip silently
        lines.append("")
        lines.append(f"{entry['label']} -> {path}")
        lines.extend(_tree(path, entry["depth"], entry.get("files", False)))

    if apps:
        lines.append("")
        lines.append("Apps (use these exact commands; never guess one):")
        width = max(len(name) for name in apps)
        for name, command in apps.items():
            note = "  (terminal program)" if command.startswith("konsole -e") else ""
            lines.append(f"  {name:<{width}}  ->  {command}{note}")

    return "\n".join(lines)


def _tree(root, depth, files):
    """Indented folder names under `root`, `depth` levels deep.

    Folders are shown at every level; files only at the deepest level, and only when
    the entry sets `files = true` (used for the book folder, which holds no folders).
    """
    out = []

    def walk(folder, level):
        if level > depth:
            return
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return         # no permission, or the folder vanished: leave it out
        for child in entries:
            if child.is_dir() and not _hidden(child):
                out.append(INDENT * level + child.name + "/")
                walk(child, level + 1)
        if files and level == depth:
            for child in entries:
                if child.is_file() and not _hidden(child):
                    out.append(INDENT * level + child.name)

    walk(root, 1)
    return out


def _hidden(path):
    """Dot-files and dot-folders (.git, .venv, ...) only add noise."""
    return path.name.startswith(".")

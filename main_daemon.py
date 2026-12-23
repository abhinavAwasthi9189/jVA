"""Phase 5 entry point: the always-on wake-word daemon.

Run it by hand to test:

    .venv/bin/python main_daemon.py

or install the `systemd --user` service so it starts at login (see running.md, Phase 5).
"""

from jarvis.config import load_config
from jarvis.wake import WakeDaemon


def main():
    cfg = load_config()
    if not cfg.wake_enabled:
        print("[wake] Disabled in config.toml ([wake] enabled = false).")
        return
    WakeDaemon(cfg).run()


if __name__ == "__main__":
    main()

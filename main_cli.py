"""Phase 1 entry point: type a request, Jarvis plans and runs commands (no voice/GUI)."""

from jarvis.brain import Agent
from jarvis.config import load_config


def main():
    cfg = load_config()
    agent = Agent(cfg)

    print("Jarvis (text mode). Type a request, or 'exit' to quit.\n")
    while True:
        try:
            request = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not request:
            continue
        if any(phrase in request.lower() for phrase in cfg.exit_phrases):
            print("Jarvis: Bye!")
            break

        agent.run(request)


if __name__ == "__main__":
    main()

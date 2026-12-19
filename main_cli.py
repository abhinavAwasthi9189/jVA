"""Phase 1-2 entry point: type a request, Jarvis plans, runs commands and speaks (no GUI)."""

from jarvis.brain import Agent
from jarvis.config import load_config
from jarvis.tts import Speaker


def main():
    cfg = load_config()
    speaker = Speaker(cfg)
    agent = Agent(cfg, speak=speaker.say)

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

"""The brain: calls the model, enforces the JSON contract, runs the agent loop."""

import json

from openai import OpenAI

from . import executor, safety
from .permission import Permission

# Sent once if the model's first reply is not valid JSON.
JSON_NUDGE = (
    "Your previous reply was not valid JSON. "
    'Reply with ONE JSON object only, like {"say": "...", "command": null, '
    '"search": null, "done": true}.'
)

# Framing for the search model: we only want fresh facts, not a chatty answer.
SEARCH_INSTRUCTION = (
    "You are a web search tool. Answer the question with current, factual "
    "information from the web. Be concise."
)


class Agent:
    def __init__(self, config, speak=print, permission=None):
        self.cfg = config
        self.speak = speak
        # Permission is injectable so later phases can swap in voice or a dialog.
        self.permission = permission or Permission(
            config.approve_words,
            config.deny_words,
            auto_run=config.auto_run,
            timeout=config.permission_timeout,
        )
        self.client = OpenAI(base_url=config.base_url, api_key=config.api_key)
        # Apps this turn started, as (Popen handle, command). Held by handle, so closing
        # them can never touch a window the user opened (see close_launched).
        self.launched = []

    def run(self, request):
        """Handle one user request until the task is done, denied, or the cap is hit."""
        # Only the current turn's launches can be closed again: if the request turns out
        # to have been misheard, older windows were opened on purpose and must stay.
        self.launched = []
        messages = [
            {"role": "system", "content": self.cfg.system_prompt},
            {"role": "user", "content": request},
        ]
        searches_left = self.cfg.search_max_per_request

        for _step in range(self.cfg.max_steps):
            reply = self._reply(messages)
            if reply is None:
                self.speak("Sorry, I could not get a valid reply from the model.")
                return

            self.speak(reply["say"])
            messages.append({"role": "assistant", "content": json.dumps(reply)})

            if reply["search"] is not None:
                # Looking something up needs no command and no permission.
                if searches_left > 0:
                    searches_left -= 1
                    result = self._search(reply["search"])
                else:
                    result = (
                        "The search budget for this request is used up. "
                        "Answer now with the information you already have, or finish."
                    )
                messages.append({"role": "user", "content": result})
                continue

            command = reply["command"]
            if command is None:
                # No command needed. If the model doesn't say it's done, stop anyway
                # rather than loop forever with nothing to do.
                return

            reason = safety.check_command(command, self.cfg.extra_blocked)
            if reason:
                self.speak(f"I cannot run that: {reason}.")
                messages.append({
                    "role": "user",
                    "content": f"That command is blocked and was not run: {reason}.",
                })
                continue

            # Safety first, then decide: read-only runs freely, anything else asks.
            if self.permission.classify(command) == "auto":
                self.permission.show_auto(command)
            elif not self.permission.ask(command):
                messages.append({
                    "role": "user",
                    "content": "The user denied that command. It was not run.",
                })
                continue

            result = executor.run(command, self.cfg.command_timeout, self.cfg.output_limit)
            if result["proc"] is not None:
                self.launched.append((result["proc"], command))
            messages.append({
                "role": "user",
                "content": executor.format_result(
                    result, self.cfg.output_limit, self.cfg.command_timeout
                ),
            })

        self.speak("I have reached my step limit, so I am stopping here.")

    def close_launched(self):
        """Close the apps this turn opened, and return the commands that were closed.

        Only processes we started ourselves and are still holding: a program matched by
        name would risk closing a Krita the user opened by hand. `poll()` reaps a process
        that already exited, so its id cannot be reused by something else later.
        """
        closed = []
        for proc, command in self.launched:
            if proc.poll() is None:          # still running
                proc.terminate()
                closed.append(command)
        self.launched = []
        return closed

    def _reply(self, messages):
        """Ask the model and parse its JSON. Retry once with a nudge if it is invalid."""
        for _attempt in (1, 2):
            raw = self._call(messages)
            parsed = parse_reply(raw)
            if parsed is not None:
                return parsed
            messages.append({"role": "user", "content": JSON_NUDGE})
        return None

    def _call(self, messages):
        response = self.client.chat.completions.create(
            model=self.cfg.model,
            messages=self._window(messages),
            timeout=self.cfg.llm_timeout,
        )
        return response.choices[0].message.content

    def _window(self, messages):
        """Trim what we send: the system prompt, the original request, and the last N messages.

        The full history stays in memory; only the slice sent to the model is capped, so a
        long session does not grow without bound.
        """
        limit = max(1, self.cfg.context_messages)
        # messages[0] is the system prompt, messages[1] the user's original request.
        if len(messages) <= limit + 2:
            return messages
        return messages[:2] + messages[-limit:]

    def _search(self, query):
        """Call the search model and return the text to feed back to the brain."""
        if not self.cfg.search_enabled:
            return "Web search is disabled in config, so no results are available."

        try:
            response = self.client.chat.completions.create(
                model=self.cfg.search_model,
                messages=[
                    {"role": "system", "content": SEARCH_INSTRUCTION},
                    {"role": "user", "content": query},
                ],
                timeout=self.cfg.llm_timeout,
            )
        except Exception as exc:                      # search is best-effort
            return f"The web search failed ({type(exc).__name__})."

        text = response.choices[0].message.content or ""
        # The answer is at the top of a search reply, so keep the FIRST N chars.
        text = text[: self.cfg.search_result_limit]
        return f"Web search results for {query!r}:\n{text}"


def parse_reply(raw):
    """Parse the model's reply into {say, command, search, done}, or None if invalid."""
    if not raw:
        return None

    # Tolerate stray text or ``` fences around the JSON object.
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    say = data.get("say")
    done = data.get("done")
    if "command" not in data or not isinstance(say, str) or not isinstance(done, bool):
        return None
    command = data["command"]
    if command is not None and not isinstance(command, str):
        return None
    # "search" is optional; missing means no search.
    search = data.get("search")
    if search is not None and not isinstance(search, str):
        return None

    return {"say": say, "command": command, "search": search, "done": done}

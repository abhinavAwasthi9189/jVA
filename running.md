# running.md — how to run and test Jarvis

Phase 1 is text-only: type a request, Jarvis plans commands, runs the safe ones,
asks before the risky ones, and can look things up on the web.

Phase 2 adds offline speech with Piper: every reply is printed **and** spoken out
loud. Still no microphone and no GUI.

## One-time setup

```bash
cd /home/abhinav/Documents/gitdemo/Python/current/jVA
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Then download the voice model once (63 MB; it is git-ignored, so a fresh clone
needs this step again):

```bash
.venv/bin/python -m piper.download_voices --download-dir models en_GB-alan-medium
```

`VELONA_API_KEY` must be in your bash environment (it already is). Jarvis reads it at
startup and never prints it.

## Run

```bash
.venv/bin/python main_cli.py
```

You'll see a `You:` prompt. Type a request. Read-only requests run straight away:

```
You: list the files in my downloads folder
Jarvis: Listing the files in your Downloads folder.

Command: ls -la /home/abhinav/Downloads  (read-only, running without asking)
Jarvis: Your Downloads folder has around 50 items ...
```

Requests that change something ask first:

```
You: create a folder called demo in my home directory
Jarvis: Creating a folder named demo in your home directory.

Command: mkdir -p /home/abhinav/demo
Run it? [y/n] yes
Jarvis: Done, I created the demo folder.
```

Questions needing current facts are answered from the web, with no command and no prompt:

```
You: what are the newest Claude and DeepSeek models right now?
Jarvis: Let me look that up.
Jarvis: Anthropic's newest is Claude Fable 5.2; DeepSeek's newest is V4.1 Flash 1214 ...
```

Type `exit` (or `bye bye`) to quit.

## What asks, and what doesn't

- **Runs without asking:** commands whose *every* part is on the `[permission] auto_run`
  list in `config.toml` (`ls`, `cat`, `grep`, `find`, `git status`, `date`, `xdg-open`, …).
  A plain pipe between two such commands is fine.
- **Always asks:** anything that changes files or the system (`mkdir`, `rm`, `mv`,
  `git push`, `apt`, …), and anything containing `>`, `<`, `>>`, `$(...)` or backticks —
  even if it starts with `ls`.
- **Never runs, even if you say yes:** the hard block list in `jarvis/safety.py`
  (`sudo`, `dd`, `mkfs`, fork bombs, `chmod 777 /`, disk-device writes, `curl | sh`,
  `rm -rf /` or `~`). The safety check runs *before* the auto/ask decision.
- **No command at all:** web searches (the `search` field). They cost money, so the model
  is told to use them only when it needs current information.

## Test checklist (Phase 1)

- [ ] **Read-only path** — "list the files in my downloads folder" runs an `ls` with no prompt.
- [ ] **Changing path** — "create a folder called demo" asks `Run it? [y/n]`, then runs on `yes`.
- [ ] **Deny path** — answer `no`; Jarvis doesn't run it and offers/stop.
- [ ] **Unclear answer** — type `maybe`; Jarvis asks once more, then treats it as no.
- [ ] **Search path** — "what are the newest Claude and DeepSeek models?" gets a current
      answer with no permission prompt.
- [ ] **Hard block** — ask for something blocked (e.g. deleting your home dir if the model
      proposes `rm -rf ~`); Jarvis refuses and says why.
- [ ] **Exit** — type `exit` to leave cleanly.

## Test checklist (Phase 2 — speech)

- [ ] **Speaks a reply** — ask anything ("what is the date today?"); Jarvis prints the reply
      *and* says it out loud.
- [ ] **Speaks every step** — "list the files in my downloads folder" speaks both the
      "Listing the files…" line and the summary at the end.
- [ ] **Speed sounds right** — if it is too fast or slow, change `[tts] length_scale`
      in `config.toml` (>1 slower, <1 faster).
- [ ] **Off switch** — set `[tts] enabled = false`, restart; replies are printed only, and
      you see `[tts] Speech is disabled in config`.
- [ ] **Missing voice** — temporarily point `[tts] voice` at a bad path; Jarvis warns once
      and keeps working in text only, instead of crashing.
- [ ] **No sound device** — playback failure prints `[tts] Could not play audio …` once and
      turns speech off for the rest of the session.

## Notes / gotchas

- The model name in `config.toml` must include the provider prefix:
  `deepseek/deepseek-v4.1-flash` (the API rejects the bare `deepseek-v4.1-flash`).
- `config.toml` holds every tunable: models, base URL, step cap, timeouts, approve/deny
  words, the auto-run list, exit phrases, and extra block-list patterns.
- **Search cost:** `[search] model` defaults to `perplexity/sonar-pro-search`
  (~₹4–5 per search, including a ₹1.76 per-search fee). Set it to `perplexity/sonar`
  for a cheaper option, or `enabled = false` to turn search off entirely.
  `[search] max_per_request` caps how many searches one request may use (default 2).
- **Context window:** `[llm] context_messages` caps how much history is sent to the model
  (default 12). The system prompt and your original request are always kept; older steps
  are dropped. The full history stays in memory, so only what we send is limited.
- **When to search:** decided by the rules in `prompts/system.md`, not by code. The prompt
  also carries today's date, so "latest"/"newest" questions search the correct year.
- `permission.timeout = 0` means "wait forever", which is right for typing. The voice/UI
  phases will set it to 20 seconds.
- GUI launchers (`xdg-open`, `dolphin`, `firefox`, …) are started in the background so
  they never block the loop. Edit `DETACHED_LAUNCHERS` in `jarvis/executor.py` to add more.
- See `prompts/system.md` for the instructions the model receives (Fedora/KDE, launchers,
  the JSON contract, when to search).
- **Speech (Phase 2):** `jarvis/tts.py` runs Piper for each reply and plays the WAV with
  `pw-play` (PipeWire). Everything is local: no audio leaves your machine.
  - The voice model lives in `models/`, which is git-ignored (63 MB). Re-download it with the
    `piper.download_voices` command above if it is missing.
  - The voice path in `config.toml` is relative to the project folder, so Jarvis works from
    any directory.
  - Speech never blocks correctness: if Piper, the model, or the sound server is missing,
    Jarvis prints a one-line warning and carries on in text only.
  - Other Piper voices (e.g. `en_US-lessac-medium`) work too — download one the same way and
    point `[tts] voice` at it.
  - `jarvis/tts.py` calls the `on_speak_start` / `on_speak_end` hooks around playback: the
    place where Phase 3 will mute the microphone so Jarvis doesn't transcribe itself. They
    are no-ops today.

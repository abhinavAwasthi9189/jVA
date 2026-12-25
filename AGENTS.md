# AGENTS.md — Jarvis (voice-activated laptop assistant)

Read this whole file first. Build in the phases below, **one phase at a time**.
Do not start the next phase until I say the current one works.

## 0. How to work with me

- I want to understand the code. Keep code simple and readable, with short comments on *why*, not *what*.
- When you ask me for a permission (install a package, run a command, edit a file), explain it in 1–2 sentences first.
- I make git commits myself. After each good-enough change, **ask me to commit**. Never commit on your own.
- Keep the **Code Map** (section 9) updated. Read it first each session and open only the files you need.
- `running.md` = how to run and test. If it doesn't exist, ask me whether you should self-test or I have my own plan.
- Don't add libraries, features or abstractions I didn't ask for. If you think one is needed, ask first.

## 1. What Jarvis is

A personal assistant for my laptop. I talk to it, it works like opencode: it decides on a **terminal command** to run and a **spoken reply**. It can open folders, apps and browsers, and answer questions.

**Two parts:**

1. **Wake daemon** — tiny, always running in the background, only listens for the word "jarvis". Nothing else.
2. **Session** — starts when the daemon hears the wake word. Shows a small dialog, listens to my tasks, asks the LLM, runs commands (with my permission), speaks replies. Ends when I say "bye bye" or "exit".

## 2. My environment

- Fedora Linux, **KDE Plasma** (probably Wayland; check `echo $XDG_SESSION_TYPE`).
- Python only. Use a venv in the project folder.
- LLM: my **velona.in** API, which is OpenAI-compatible. `VELONA_API_KEY` is already set in my bash environment.
  - Use the `openai` Python SDK with a configurable `base_url`. Ask me for the base URL if you don't know it.
  - Default model: `deepseek-v4.1-flash`. Everything (model, base URL) goes in `config.toml`, nothing hardcoded.
- Audio goes through PipeWire. Use `sounddevice` for mic input.
- Everything speech-related runs **locally and offline** (wake word, STT, TTS). Only the *text* of my request goes to the LLM API.

## 3. Wake word ("Jarvis")

- Use **Vosk** with the small English model, in a continuous stream.
- Restrict its vocabulary with a grammar (`["jarvis", "[unk]"]`) to keep CPU low and accuracy high.
- Trigger when the word `jarvis` appears anywhere in a result, so "hello jarvis", "come on jarvis", "hey jarvis" all work.
- Keep a list of **aliases** in `config.toml` (e.g. common mishearings like "jar vis", "service"). I will tune it. Don't guess aliases yourself beyond `jarvis`.
- When triggered, the daemon **releases the microphone**, starts the session as a subprocess, waits for it to exit, then resumes listening. Only one process may hold the mic at a time.
- Run as a `systemd --user` service (provide the `.service` file and install steps in `running.md`). Start at login, restart on failure.

## 4. Session behaviour

1. Dialog appears (section 7). Jarvis says a short greeting ("Yes?").
2. Listen for my speech. Use **faster-whisper** (`base` model first, configurable) plus a voice-activity detector (silero-vad) to know when I've stopped talking.
3. If my text contains an exit phrase (`bye bye`, `ba-bye`, `exit`, configurable), say a short goodbye, close the dialog and end the session. This check is **plain string matching in code**, never the LLM.
4. Otherwise send to the brain (section 5) and run the loop.
5. If I say nothing for N seconds (default 30, configurable), end the session quietly.
6. **Mute the mic while Jarvis speaks**, so it doesn't hear itself.
7. Conversation history lives only for the session and is dropped when it ends.

## 5. Brain: LLM contract and agent loop

Every LLM reply must be **JSON only**:

```json
{"say": "Opening your Downloads folder.", "command": "xdg-open ~/Downloads", "done": false}
```

- `say`: short, natural, spoken to me. No markdown, no code, no file dumps.
- `command`: one shell command, or `null` if none is needed.
- `done`: `true` when the task is finished.

**Loop (opencode style):**

1. Send my request plus history to the LLM.
2. If `command` is not null: go through the permission flow (section 6). If approved, run it, capture stdout, stderr and exit code, and send them back to the LLM as the next message.
3. Repeat until `done` is true, I deny a command, or the step cap is reached (default **8**, configurable).
4. Always speak `say` (via TTS) and show it in the dialog.

Robustness:
- If the reply isn't valid JSON, retry once with a "reply with valid JSON only" nudge, then speak a short failure message.
- Truncate long command output before sending it to the LLM (e.g. last 4,000 chars).
- Command timeout (default 30s). Long-running GUI apps (browsers, file manager) must be launched detached (`Popen` with a new session, no waiting) so they don't block the loop.
- The system prompt must tell the model about: Fedora, KDE Plasma, my home dir, useful launchers (`xdg-open`, `kde-open`, `gtk-launch`, `dolphin`, `firefox`), and the JSON contract. Keep it in `prompts/system.md`, not inside code.

## 6. Permission flow (IMPORTANT)

**Jarvis asks before every command that could change something; read-only commands run without asking.**

Read-only commands whose *every* part is on the `[permission] auto_run` list in `config.toml` (`ls`, `cat`, `grep`, `find`, `git status`, `date`, `xdg-open`, …) run silently. Everything else asks. Redirection (`>`, `<`, `>>`), command substitution (`$(...)`, backticks) and chained commands fall back to asking, and the hard block list below always runs first, so nothing on it can auto-run.

For each command:
1. Show the exact command in the dialog.
2. Speak a short summary, e.g. "I want to open your Downloads folder. Okay?" Never read out the raw command character by character.
3. Wait for my answer, by voice **or** by clicking Yes/No in the dialog:
   - Approve: "yes", "yeah", "go ahead", "do it", "okay".
   - Deny: "no", "cancel", "stop", "don't".
   - Anything unclear → ask once more, then treat as deny.
   - No answer within 20 seconds → deny.
4. If denied, tell the LLM "user denied this command" so it can suggest something else or stop.

**Hard block list** (`safety.py`), never runs even if I say yes, and Jarvis tells me why: `sudo`, `rm -rf` on `/` or `~`, `dd`, `mkfs*`, fork bombs, `chmod -R 777 /`, writing to block devices, piping downloads into a shell (`curl ... | sh`). Easy to extend in config.

Do **not** build a mode that trusts the model's own "this is safe" tag, and do not auto-run anything that changes files or the system. Only the read-only allowlist is auto.

Web lookups need no permission: the model's `search` field calls the search model directly, with no shell involved (see section 5 and `config.toml`).

## 7. Dialog UI (KDE Plasma)

- **PySide6**, frameless, small window docked to the **right edge** of the screen, vertically centered or near the top (configurable).
- Always above other windows while the session is active.
- Shows: what I said, Jarvis's reply, the pending command with Yes/No buttons, and a small status line (listening / thinking / speaking).
- Dark, minimal, readable. No fancy animations.
- Closes when the session ends.

**Always-on-top on KDE is the tricky part.** Try in this order and tell me what works:
1. `Qt.WindowStaysOnTopHint` + `Qt.FramelessWindowHint` (works on X11, may be ignored on Wayland).
2. A **KWin window rule** created by a setup script (keep above, no titlebar, fixed position on the right edge, don't steal focus handling issues). Match on the window's class/title. Document how to install and remove the rule in `running.md`.
3. If neither works, ask me before trying a KWin script.

Explain whichever approach you choose in 1–2 sentences before doing it.

## 8. Phases

Stop at the end of each phase and ask me to test and commit.

**Phase 1: text brain + executor (no voice, no GUI).**
CLI where I type a request. Implements the JSON contract, agent loop, permission flow (read-only auto, typed y/n for the rest), safety blocklist, web search, `config.toml`, system prompt file. *Done when:* a read-only request (e.g. "list my downloads") runs without asking, a changing request (e.g. "create a folder called demo") asks and runs after yes, and the session ends cleanly.

**Phase 2: text-to-speech.**
Add **Piper** (offline). Speak the `say` field. Mic muting hook is stubbed here. *Done when:* Jarvis speaks each reply.

**Phase 3: speech-to-text.**
Add faster-whisper + VAD. Push-to-talk first (press Enter, then speak), then automatic end-of-speech detection. Add voice yes/no for permissions and the exit phrases. *Done when:* I can run a full task by voice in the terminal.

**Phase 4: dialog window.**
PySide6 dialog (section 7) wired to the same session logic. Logic and UI stay separate so the session can run without the UI. *Done when:* the dialog sits on the right, stays on top, shows everything, and closes on "bye bye".

**Phase 5: wake daemon.**
Vosk wake word, mic hand-off to the session, `systemd --user` service. *Done when:* after login I can say "hello jarvis" and the whole thing starts and ends by voice.

**Phase 6: polish.**
Idle timeout, error messages spoken nicely, logging to a file, config cleanup, README-level notes in `running.md`.

## 9. Project layout and Code Map

```
jarvis/
  AGENTS.md
  running.md            # how to run/test (you create and maintain)
  config.toml
  prompts/system.md
  jarvis/
    config.py           # loads config.toml
    context.py          # "where things are" map added to the prompt
    brain.py            # LLM call + JSON parsing + agent loop
    executor.py         # runs commands, timeouts, detached launch
    safety.py           # hard block list
    permission.py       # ask-for-permission flow (voice/UI/typed)
    tts.py              # Piper
    stt.py              # faster-whisper + VAD
    audio.py            # mic stream, mute while speaking
    wake.py             # Vosk wake-word daemon
    session.py          # one session: greet → listen → loop → exit
    ui.py               # PySide6 dialog
  main_cli.py           # phases 1–3 entry point
  main_daemon.py        # phase 5 entry point
```

### Code Map (keep this updated)

> For every file: its purpose and key functions, one line each.
> Agents read this first and open only the files needed.

| File | Purpose | Key functions | Talks to |
|------|---------|---------------|----------|
| `config.toml` | All tunables: base URL, models, search, step cap, timeouts, approve/deny words, auto-run list, exit phrases, goodbye + junk lines, context map (folders + app commands), extra blocks, dialog size/position, wake word/model, junk thresholds | — | read by `config.py` |
| `prompts/system.md` | System prompt sent to the model: JSON contract, Fedora/KDE, how to open things, and the `{context}` placeholder filled with the machine map | — | read by `config.py` |
| `requirements.txt` | Pinned deps (`openai`, `piper-tts`, `sounddevice`, `faster-whisper`, `PySide6`, `vosk`) | — | — |
| `running.md` | How to run and test; Phases 1–5 checklists, mic notes and service install | — | — |
| `main_cli.py` | Entry point: terminal (default) or dialog (`--gui`); supplies `TerminalUI` and starts a `Session` | `main`, `TerminalUI` | `config.py`, `session.py`, `ui.py` |
| `main_daemon.py` | Phase 5 entry point: starts the always-on wake-word daemon | `main` | `config.py`, `wake.py` |
| `jarvis.service` | `systemd --user` unit for the wake daemon (starts at login, restarts on failure) | — | installed to `~/.config/systemd/user/` |
| `jarvis/config.py` | Loads `config.toml` (llm, search, context, permission, tts, stt, ui, wake) + `ASSISTANT_API_KEY` + prompt (fills `{home}`/`{date}`/`{context}`) into one `Config` | `load_config`, `Config` | reads files/env, `context.py` |
| `jarvis/context.py` | Builds the "where things are" block for the system prompt: scans the `[context]` folders live and lists `[context.apps]` launch commands | `build`, `_tree`, `_hidden` | `pathlib`, called by `config.py` |
| `jarvis/brain.py` | LLM call, JSON contract parsing (`say`/`command`/`search`/`done`), context window, the agent loop; remembers the apps this turn launched so they can be closed again | `Agent.run`, `Agent.close_launched`, `Agent._reply`, `Agent._call`, `Agent._window`, `Agent._search`, `parse_reply` | `openai`, `safety.py`, `permission.py`, `executor.py` |
| `jarvis/safety.py` | Hard block list; refuses dangerous commands even if approved | `check_command`, `RULES` | called by `brain.py` |
| `jarvis/permission.py` | Classifies a command as auto (read-only, or a launch-only command like `konsole`/`steam`/`okular`/`flatpak run <app>`) or risky (ask), then asks via an injectable `input_fn` (typed/voice/dialog); `konsole -e <program>` and non-`run` flatpak always ask | `Permission.classify`, `Permission.ask`, `Permission.show_auto`, `Permission._segment_is_safe`, `Permission._interpret`, `Permission._print_command` | called by `brain.py` |
| `jarvis/executor.py` | Runs one approved command with a timeout; launches GUI apps detached (incl. `flatpak run`, `konsole`, `steam`) and hands back the process so it can be closed later | `run`, `format_result`, `_is_detached` | called by `brain.py` |
| `jarvis/tts.py` | Offline Piper speech: prints the line, synthesizes it, plays via PipeWire; mute hooks | `Speaker.say`, `Speaker._speak`, `Speaker._load_voice` | `piper_tts`, `pw-play`, called by `session.py` |
| `jarvis/audio.py` | Mic capture: one 16 kHz stream, pins input volume, high-passes each block, queue + mute | `Mic.open/close/is_open/mute/unmute/flush/read`, `HighPass`, `_pin_volume`, `_pactl` | `sounddevice`, `pactl`, read by `stt.py`/`session.py` |
| `jarvis/stt.py` | Offline speech-to-text: silero VAD finds start/stop, faster-whisper writes the words; a segment that looks invented is dropped and flagged (`last_junk`) instead of acted on | `Transcriber.text`, `Listener.hear`, `Listener.last_junk`, `Listener._wait_for_speech`, `Listener._record_until_silence`, `Listener._speech_prob` | `faster_whisper`, `vad`, `audio.py`, called by `session.py` |
| `jarvis/session.py` | One session: greet → listen → run → listen again → exit; drives a `ui` object, so it runs with or without a window. Hands-free: silence for `[stt] idle_timeout` ends it. Junk speech is answered and re-listened, closing only apps Jarvis opened | `Session.run`, `Session._junk`, `Session._heard_junk`, `Session._open_mic`, `Session._say`, `Session._hear_request`, `Session._hear_answer`, `Session._listen_once`, `Session._listen_arg` | `audio.py`, `stt.py`, `tts.py`, `brain.py`, `permission.py`, a `ui` |
| `jarvis/ui.py` | Phase 4 PySide6 dialog: frameless always-on-top window, right edge; auto-listens after each reply (no Enter); bridges the worker-thread session to Qt signals | `JarvisWindow`, `DialogUI`, `run_gui` | `PySide6`, `session.py` |
| `jarvis/wake.py` | Phase 5 wake-word daemon: Vosk listens for "jarvis", then releases the mic, runs a session subprocess, and resumes | `WakeDaemon.run`, `WakeDaemon._listen_until_wake`, `WakeDaemon._heard`, `WakeDaemon._run_session` | `vosk`, `sounddevice`, `main_cli.py` (subprocess) |
| `jarvis/__init__.py` | Marks the package (empty) | — | — |

## 10. Rules

- Python only. Prefer the standard library when it's enough.
- Pin dependencies in `requirements.txt` as you add them, and tell me what each one is for.
- Never log or print `VELONA_API_KEY`.
- Never run a command from the LLM without going through `permission.py`. If any code path does, that's a bug.
- If something in this file is unclear or conflicts with reality (e.g. KDE behaves differently), ask me instead of guessing.

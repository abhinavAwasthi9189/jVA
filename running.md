# running.md — how to run and test Jarvis

Phase 1 is text-only: type a request, Jarvis plans commands, runs the safe ones,
asks before the risky ones, and can look things up on the web.

Phase 2 adds offline speech with Piper: every reply is printed **and** spoken out
loud. Still no microphone and no GUI.

Phase 3 adds offline listening with faster-whisper: you press Enter, speak, and Jarvis
writes down what it heard. Yes/no answers can be spoken too. The dialog and the wake
word still come later.

Phase 4 adds the dialog: the same session, shown in a small always-on-top window on the
right edge instead of the terminal. The wake word still comes in Phase 5.

Phase 5 adds the wake word: a tiny always-on daemon listens only for "jarvis", then
hands the microphone to a session and goes back to listening when it ends.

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

`ASSISTANT_API_KEY` must be in your bash environment (it already is). Jarvis reads it at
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
- **Also runs without asking:** opening an app — the launch-only commands from
  `[context.apps]` (`konsole`, `steam`, `okular`, `flatpak run <app>`). Opening a window
  does not change your files, and being asked every single time got in the way. Two
  exceptions are narrowed down in `jarvis/permission.py`: `konsole -e <program>` asks,
  because it would run *any* program unapproved, and only `flatpak run <app>` is auto —
  `flatpak install`, `update` and `remove` change the system, so they ask.
- **Always asks:** anything that changes files or the system (`mkdir`, `rm`, `mv`,
  `git push`, `apt`, …), and anything containing `>`, `<`, `>>`, `$(...)` or backticks —
  even if it starts with `ls`.
- **Never runs, even if you say yes:** the hard block list in `jarvis/safety.py`
  (`sudo`, `dd`, `mkfs`, fork bombs, `chmod 777 /`, disk-device writes, `curl | sh`,
  `rm -rf /` or `~`). The safety check runs *before* the auto/ask decision.
- **No command at all:** web searches (the `search` field). They cost money, so the model
  is told to use them only when it needs current information.

## What Jarvis knows about your machine

The model can't see your laptop, so it used to guess paths and app commands. Now every
run starts by scanning the `[context]` section of `config.toml` and pasting a short map
into the system prompt (`jarvis/context.py`):

- **folders** — each entry is a folder plus a depth. Your gitdemo projects are listed
  three levels deep (`Python/current/jVA`), Downloads one level, and the books in
  `booky wooky`. Dot-folders like `.git` are skipped.
- **apps** — the exact command to launch each app, including the four Flatpaks
  (Kdenlive, Krita, Obsidian, OBS Studio), which have no plain command of their own.

Because it is scanned live, a new project or book appears on the next run with no edit.
To see exactly what the model is told:

```bash
.venv/bin/python -c "import jarvis.config as c; print(c.load_config().system_prompt)"
```

Edit the `[context]` tables in `config.toml` to add a folder or an app. Nothing else
needs changing. (The launch commands in `[context.apps]` run without asking — opening a
window isn't a change to your files, see the section above.)

## When it mishears (the junk guard)

Whisper has no way to say "I am not sure". Handed noise, it answers anyway with a
confident-sounding sentence, and the model will happily act on words you never said —
that is how a window used to open on its own. Now every transcribed segment is checked
against two numbers Whisper leaves behind, and an utterance that looks invented is
thrown away before it ever reaches the model:

| config key (`[stt]`) | meaning |
|---|---|
| `max_no_speech` (0.25) | how sure the model is that this was *not* speech |
| `min_logprob` (-0.9) | how unsure the model was of the words it produced |

Either one failing throws the whole utterance away. The defaults were measured on this
machine: real speech scored under **0.11 / -0.71** even when very quiet, clipped or
noisy (a short "yes" was the worst case), while a 400 ms fragment scored **0.39 / -0.88**
and pure noise produced no text at all. So the thresholds sit in the gap between the two.

What happens then:

- Jarvis says the `[session] junk_reply` line and **keeps listening** — a misheard
  request no longer ends the session.
- If it had just opened something itself, it closes it again (`close_on_junk = true`).
  Only windows **Jarvis** launched are ever touched: it holds the process handle, so a
  Krita you opened by hand can never be closed by mistake. Nothing from an earlier
  request is touched either, only the turn that just finished.
- A junk answer to a yes/no question counts as **no**, and Jarvis tells you it didn't
  catch it. Denying is the safe direction.

If it starts throwing away real speech, raise `min_logprob` towards `-0.7` and lower
`max_no_speech` towards `0.15`. To check what it actually heard, set
`[stt] enabled = false` in `config.toml`: Jarvis then runs exactly the same session but
you type your requests instead.

## Speaking to it (Phase 3)

```bash
.venv/bin/python main_cli.py
```

Voice mode starts automatically. At the `You:` prompt, **press Enter, then speak**, and
pause when you are done — half a second of quiet ends your turn:

```
You: (press Enter, then speak) open my downloads folder
You: open my downloads folder
Jarvis: Listing the files in your Downloads folder.  ...
```

When Jarvis asks permission for a risky command, it does **not** wait for Enter: answer
"yes" or "no" out loud, or click/type it, within `[stt] listen_timeout` seconds. A silent
answer counts as "no". Say "bye bye", "let's wrap it up" or "exit" to leave.

Everything runs on your machine: the wake word, speech recognition and speech all stay
local, and only the *text* of your request goes to the LLM.

### Why the microphone settings matter

Two `[stt]` settings exist because of this laptop's built-in mic, and they are not
optional cosmetics — without them Whisper hears invented sentences instead of you:

- `input_volume = 35` — the codec switches on an extra **+10 dB "Internal Mic Boost"**
  above roughly 45% volume. That boost clips the recording *inside the chip*, before any
  software can help, and a clipped recording transcribes as nonsense. Jarvis pins the
  PipeWire source to this value while the mic is open and puts your old value back when
  the session ends, so other apps are not left quiet.
- `highpass_hz = 120` — the mic picks up a very loud rumble below ~100 Hz from the
  chassis. It eats the recording's headroom and makes the voice detector think you are
  always talking. Jarvis filters it out of every block.

If you ever move Jarvis to a different machine and the transcripts get worse, these are
the first two knobs to try: raise `input_volume` while the transcript stays clean, and
lower `highpass_hz` if the ends of words are being cut off.

## The dialog (Phase 4)

```bash
.venv/bin/python main_cli.py --gui
```

A small dark window appears on the right edge, vertically centred, and says "Yes?". It
shows what you said, Jarvis's reply, any pending command, and a status line
(listening / thinking / speaking / waiting for your answer). The plain command (no
`--gui`) is unchanged: everything still works in the terminal.

- **To ask something:** just speak. When the session starts, and again after every reply,
  it listens on its own; pause when you are done and half a second of quiet ends your
  turn. There is nothing to press.
- **Idle:** say nothing for `[stt] idle_timeout` seconds (default 30) and the session
  ends quietly, so the wake daemon can take the microphone back.
- **To allow a command:** say "yes"/"no", or click the **Yes**/**No** buttons. No answer
  within `[stt] listen_timeout` seconds counts as "no".
- **To finish:** say "bye bye", "let's wrap it up", or `exit`. The window closes and the
  session ends with a random butler's farewell (`[session] goodbyes`).
- **No microphone:** the window shows a text box instead; type and press Enter.

`[ui]` in `config.toml` sets the window's `width`, `height`, `margin` (from the screen
edge) and `vertical` (`"center"` or `"top"`).

### Staying on top (KDE / Wayland)

Approach 1 from `AGENTS.md` §7 is in use: a frameless window with Qt's
`WindowStaysOnTopHint`. If the window does **not** stay above other windows, tell me and
we move to approach 2 — a KWin window rule (keep-above + fixed position), which is the
reliable route on Wayland. That would add a small setup script; I would not add it unless
the hint turns out not to be enough.

## The wake word (Phase 5)

First download the Vosk model once (40 MB; `models/` is git-ignored, so a fresh clone
needs this again):

```bash
curl -L -o models/vosk.zip \
  https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
unzip -d models models/vosk.zip && rm models/vosk.zip
```

Run the daemon by hand to try it:

```bash
.venv/bin/python main_daemon.py
```

It prints `[wake] Listening for jarvis ...` and waits. Say **"jarvis"** (or "hello
jarvis", "hey jarvis" — it matches anywhere). It releases the microphone, opens the
Phase 4 dialog, and waits. Talk to it as usual; when the session ends ("bye bye"), the
window closes, the daemon takes the microphone back and listens again. `Ctrl+C` stops
the daemon.

`[wake]` in `config.toml` holds the tunables:

- `aliases` — the words that start a session. `["jarvis"]` to begin with; add
  mishearings as you notice them (e.g. `"jar vis"`, `"service"`).
- `cooldown` — seconds ignored after a session, so the tail of a "bye bye" cannot
  immediately start a new one.
- `model` — the Vosk model folder (relative to the project).
- `enabled` — `false` disables the daemon without uninstalling anything.

### Run it at login (systemd --user)

The daemon reads `ASSISTANT_API_KEY` when it starts, but a `systemd --user` service does
**not** inherit your bash environment, so the key goes in a private file first:

```bash
printf 'ASSISTANT_API_KEY=%s\n' "$ASSISTANT_API_KEY" > ~/.config/jarvis.env
chmod 600 ~/.config/jarvis.env
```

Run that in a shell that has `ASSISTANT_API_KEY` set. If it is still empty afterwards
(`wc -c < ~/.config/jarvis.env` shows a very small number), the variable is not exported
in that shell — Jarvis will then start but refuse to talk to the model.

Then install and start the service (it is the `jarvis.service` file in this folder):

```bash
mkdir -p ~/.config/systemd/user
cp jarvis.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jarvis.service
```

- **Check it:** `systemctl --user status jarvis.service` and
  `journalctl --user -u jarvis.service -f` (the live log).
- **Stop it for now:** `systemctl --user stop jarvis.service`.
- **Remove it:** `systemctl --user disable --now jarvis.service` and delete
  `~/.config/systemd/user/jarvis.service`.

The unit starts with `graphical-session.target` (your KDE login) and restarts on failure.
It needs `WAYLAND_DISPLAY` to open the dialog; your user session already exports it
(check with `systemctl --user show-environment | grep WAYLAND`). If the dialog ever
fails to appear under the service but works when you run `main_daemon.py` by hand, that
is the environment — tell me.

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

## Test checklist (Phase 3 — listening)

- [ ] **Push-to-talk** — press Enter, say "list the files in my downloads folder"; the
      `You:` line shows what Whisper heard and the request runs.
- [ ] **End of speech** — stop talking for ~0.8 s and Jarvis finishes the turn by itself
      (no extra Enter).
- [ ] **Voice yes** — a changing request (e.g. "create a folder called demo") asks
      permission; answering "yes" out loud runs it.
- [ ] **Voice no** — the same request answered with "no" is not run.
- [ ] **Silent answer** — stay quiet: after `listen_timeout` seconds the command is
      treated as denied, not run.
- [ ] **Exit by voice** — say "bye bye"; Jarvis says goodbye and the session ends.
- [ ] **Junk speech** — stay silent (or make a small cough/noise) instead of speaking:
      Jarvis should say `junk_reply` and keep listening, *not* end the session and *not*
      run anything. Nothing should open on its own.
- [ ] **Does not hear itself** — while Jarvis is speaking, its own voice is never
      transcribed as your next request.
- [ ] **Gain restored** — after Jarvis exits, your microphone volume is back to the value
      it had before you started (check with `pactl get-source-volume @DEFAULT_SOURCE@`).
- [ ] **No mic at all** — temporarily set `[stt] enabled = false` (or unplug the mic);
      Jarvis warns once and falls back to typing instead of crashing.

## Test checklist (Phase 4 — dialog)

- [ ] **Window shows** — `main_cli.py --gui` opens the dark window on the right edge,
      vertically centred, and says "Yes?".
- [ ] **Stays on top** — click another window; the dialog stays above it. (If not, that is
      the Wayland limitation — say so and we add the KWin rule.)
- [ ] **Shows the conversation** — your request and Jarvis's reply both appear in the
      window, and the status line changes (listening → thinking → speaking).
- [ ] **Read-only command** — "list my downloads" shows the command with "(read-only)"
      and runs with no buttons.
- [ ] **Button yes** — "create a folder called demo" shows the command with Yes/No; click
      **Yes** and it runs.
- [ ] **Button no** — the same request, click **No**; the command is not run.
- [ ] **Voice answer** — the same request, answer "yes"/"no" out loud instead of clicking.
- [ ] **Silent answer** — the same request, stay quiet: after `listen_timeout` seconds it
      is treated as denied.
- [ ] **Talk button** — clicking **Talk** (or pressing Enter) starts listening.
- [ ] **Closes on exit** — say "bye bye"; the window closes and the process ends.
- [ ] **No mic** — set `[stt] enabled = false`; the window shows a text box and typed
      requests still work.

## Test checklist (Phase 5 — wake word)

- [ ] **Starts and listens** — `main_daemon.py` prints `[wake] Listening for jarvis ...`
      and stays running (no error about the model).
- [ ] **Wakes on the word** — say "jarvis"; the daemon starts a session and the dialog
      appears.
- [ ] **Also wakes in a phrase** — "hello jarvis" and "hey jarvis" both work.
- [ ] **Mic hand-off** — while the session is open, the daemon is not also recording
      (only one process holds the mic), and the session can hear you.
- [ ] **Resumes after a session** — say "bye bye"; the dialog closes and the daemon goes
      back to listening (the log shows "Session ended - listening again").
- [ ] **No double-trigger** — the tail of your "bye bye" does not immediately start a new
      session (that is `[wake] cooldown`).
- [ ] **Starts at login** — after the service is enabled and you log out and back in,
      `systemctl --user status jarvis.service` shows it running.
- [ ] **Restarts on crash** — `pkill -f main_daemon.py`; systemd brings it back within a
      few seconds.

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
  - `jarvis/tts.py` calls the `on_speak_start` / `on_speak_end` hooks around playback.
    Phase 3 points them at the microphone's mute/unmute, so Jarvis never transcribes its
    own voice.
- **Listening (Phase 3):** `jarvis/audio.py` opens one capture stream and hands out
  32 ms blocks; `jarvis/stt.py` decides when you started and stopped with the silero
  voice detector and writes down the result with faster-whisper.
  - Whisper and the VAD both assume 16 kHz. `[stt] samplerate` must stay 16000; Jarvis
    refuses to start listening otherwise, because the words would come out wrong.
  - `push_to_talk = false` makes Jarvis start recording as soon as you speak, with no
    Enter — useful once you trust it, and it is what spoken yes/no answers always use.
  - `silence_ms` is how long a pause ends your turn (raise it if Jarvis cuts you off
    mid-sentence). `max_seconds` stops one very long utterance.
  - `vad_threshold` is the voice-detector's confidence bar (0–1). Raise it if background
    noise is being mistaken for speech; lower it if quiet speech is missed.
  - Faster/lighter model: set `[stt] model = "tiny"`. More accurate: `"small"`. The model
    is downloaded once, on first run, and then cached.
  - There is a known incompatibility between the installed `av` version and
    faster-whisper 1.2.1's *file* decoding. Jarvis never hits it: it always hands Whisper
    a numpy array of samples, never a filename.
- **Dialog (Phase 4):** the session logic lives in `jarvis/session.py` and knows nothing
  about windows; `jarvis/ui.py` is the PySide6 front end and `TerminalUI` in `main_cli.py`
  is the terminal one. Both drive the same `Session`.
  - The session runs in a worker thread and Qt runs the window on the main thread, so the
    two talk over Qt signals (widgets may only be touched from the main thread).
  - The yes/no wait reuses `[stt] listen_timeout` (20 s) as its timeout; a spoken answer
    and a button click race, and whichever arrives first wins.
  - Always-on-top uses Qt's `WindowStaysOnTopHint` (approach 1 of `AGENTS.md` §7). If
    Wayland ignores it, the fallback is a KWin window rule — not added yet.

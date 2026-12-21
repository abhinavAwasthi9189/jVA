# running.md — how to run and test Jarvis

Phase 1 is text-only: type a request, Jarvis plans commands, runs the safe ones,
asks before the risky ones, and can look things up on the web.

Phase 2 adds offline speech with Piper: every reply is printed **and** spoken out
loud. Still no microphone and no GUI.

Phase 3 adds offline listening with faster-whisper: you press Enter, speak, and Jarvis
writes down what it heard. Yes/no answers can be spoken too. The dialog and the wake
word still come later.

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
answer counts as "no". Say "bye bye" or "exit" to leave.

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
- [ ] **Does not hear itself** — while Jarvis is speaking, its own voice is never
      transcribed as your next request.
- [ ] **Gain restored** — after Jarvis exits, your microphone volume is back to the value
      it had before you started (check with `pactl get-source-volume @DEFAULT_SOURCE@`).
- [ ] **No mic at all** — temporarily set `[stt] enabled = false` (or unplug the mic);
      Jarvis warns once and falls back to typing instead of crashing.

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

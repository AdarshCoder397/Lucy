# Jarvis for Mac

A voice assistant that controls your Mac. Speak in English, Hindi or Hinglish: it opens apps, clicks, types, scrolls, highlights things on screen, prepares WhatsApp messages, and plans bigger jobs. A small orb shows what it is doing.

## What you need
- An Apple Silicon Mac with macOS 14 or later (built and tested on macOS 27).
- Apple's Command Line Tools: `xcode-select --install`
- [Cua Driver](https://github.com/trycua/cua), which does the clicking and typing. Give it Accessibility and Screen Recording permission.
- For anything beyond the built-in commands, one brain: the ChatGPT app (Codex), Claude's command-line program, Antigravity's `agy`, a local model, or an API key.

## Set up
1. Download or clone this folder to a permanent place. Don't move it afterwards.
2. In Terminal, in this folder, run `bash build.sh launcher`
3. Copy the new `Jarvis.app` to your Desktop and open it. Allow Microphone and Speech Recognition when macOS asks.
4. Right-click the orb and choose a brain.

Click the orb to mute it, press Escape twice to stop a task, and use the x to quit.

## Privacy
While the orb is unmuted, speech that isn't a built-in command goes to the brain you chose, together with the text on your screen. Your settings and any API key stay in `~/.jarvis/config.json`, outside this folder. Recent speech is kept in `inbox.jsonl`, which `.gitignore` keeps out of Git. Never commit that file.

## Commands and files
`python3 mc.py launch | stop | status | say "<command>" | bench | test`

| File | Job |
|---|---|
| `orb.swift` | Floating orb, microphone, shortcuts: Control-Option-Space opens the prompt box, Control-Option-M mutes, Control-Option-B changes the brain |
| `look.swift` | How the orb and its bubble look. `tests/draw_look.swift` draws every state to a picture |
| `jarvis/brains.py` | Codex and Claude, and switching between the three brains |
| `sign-in-claude.command` | Opens Claude's own sign-in (also in the orb's menu) |
| `overlay.swift`, `jarvis/overlay.py` | The cursor and on-screen drawings, above every window |
| `ocr.swift` | Reads on-screen text with Apple Vision |
| `jarvis/intents.py` | Turns speech into commands. No side effects |
| `jarvis/actions.py`, `whatsapp.py`, `browser.py` | Carry out commands |
| `jarvis/agent.py`, `mcp_tools.py` | The Antigravity brain, its tools and the approval rules |
| `jarvis/brain.py` | Other brains (local or API key) |
| `jarvis/daemon.py` | Watches for commands, handles interruptions |
| `jarvis/cua.py`, `hud.py`, `screen.py`, `config.py` | Cursor control, speech and echo lock, screen reading, settings |
| `build.sh` | Builds the Swift parts only when their source changed. `./build.sh launcher` also builds `Jarvis.app` for this folder |

**Switching brains:** right-click the orb and pick Codex, Claude or Antigravity, press Control-Option-B, or say "use Codex", "change brain", "which brain are you using". The conversation carries over.
- With "Switch When One Runs Out" on, Jarvis moves to another brain when one hits its limit, finishes the request there, and returns to your choice when the limit resets.
- Each is that company's own program with your own sign-in, at its fastest model and lowest thinking: Codex `gpt-6-luna` (through the ChatGPT app), Claude `claude-haiku-5-5`, Antigravity `gemini-4-hydrogen-low`. Change them in `llm.models`.
- The Claude desktop app can't be called by other programs, so Claude uses its official command, which needs a one-time sign-in.
- All three can only use Jarvis's own tools, with the same approval rules.
- `python3 -B tests/test_brains.py` checks switching offline. `python3 -B tests/one.py codex "a request"` sends one real request on a pretend Mac.

**Brain:** edit `llm` in `~/.jarvis/config.json`.
- `auto` (default): uses Ollama, LM Studio or MLX if one is running on this Mac. Nothing leaves the Mac.
- `antigravity`: hands questions to Antigravity's official `agy` command, using your Antigravity sign-in and quota. It acts only through the Jarvis tools in `jarvis/mcp_tools.py`, which work only while Jarvis is handling a request. Its own tools are blocked for Jarvis sessions, and your Antigravity settings are not changed.
- `claude_cli`: uses the `claude` command, after you log in to it.
- `anthropic`: needs `api_key`.
- `openai`: any compatible service. Needs `base_url` and `model`, plus `api_key` for hosted ones.

With a hosted brain, on-screen text is sent to that service when a question needs it. Pictures are sent only if `send_screenshot` is true.

**Safety:** messages always need a spoken "yes" (`confirm_sends`). Brain clicks on things like Send, Delete or Pay, typing in Terminal, and unusual shortcuts also ask first. While the orb is unmuted, speech that isn't a built-in command goes to the brain, which ignores talk not meant for it. Set `brain_needs_name` to true to require "Jarvis".

## Everyday controls
- Two Antigravity conversations take turns, so a new request never waits for the last one to wind up. Thinking starts at your first short pause; nothing is done or said until the sentence is final.
- Say "change your voice", "talk slower", "set your speed to deliberate". Say "from now on ..." to save a preference in `~/.jarvis/instructions.txt`, which you can edit.
- Press Escape twice to stop. Moving the mouse makes Jarvis wait before its next click.
- "Show me where ..." points without clicking. "Remind me in ten minutes to ..." works while Jarvis is running.
- `python3 -Bu tests/hard.py chrome notes` runs real phrases through the real brain on a pretend Mac. It uses your Antigravity quota.

## Live listening and steering
- `ear.swift` keeps the microphone and two macOS recognisers open all the time, so words are no longer lost between sentences. Nothing is downloaded. If this Mac or language lacks them, the orb falls back to the older listener.
- The first recogniser is trusted by default; the second repairs names (apps, profiles, contacts) and is shown to the brain as a second opinion.
- Opening, scrolling and volume run as soon as they are clear, even mid-sentence. Nothing else runs before you finish.
- Speak while a task is running: the next step waits, and your change goes into the same task. "Stop" acts at your first short pause.
- Jarvis hears you while it speaks and removes its own words. A "yes" that overlaps its own voice is ignored, so an echo can never approve anything.
- `python3 -Bu tests/live.py a` (or `b`) tests this with speech arriving word by word. It uses your Antigravity quota.
- With Apple's Hindi speech files installed, the second listener is Apple's newer Hindi recogniser. It writes Hinglish in Roman letters. Leave the orb's language on English (India).
- `python3 -Bu tests/hinglish.py a` (or `b`) checks Hinglish through the real brain on a pretend Mac.

## Smart switching
Each request is sorted on this Mac, instantly and without any AI. "Turn smart switching off" keeps to the fast model.

| Level | Example | Who |
|---|---|---|
| Easy | write a two-line poem | Fast model, low effort |
| Medium | summarise, explain, email, sheets | Fast model, medium effort (the fast one answers if the medium one isn't up yet) |
| Hard | several jobs, research, compare | Strong model plans on low effort, fast model does it |
| Very hard | "think hard", "use the best model" | Strongest planner on medium effort, fast model does it |

- "That's wrong" or "try again" gets a longer think; a second complaint, or steps that fail twice, gets a plan.
- What is left is read from Codex and Antigravity every five minutes, at no cost. Under 12%, a brain with at least 30% left takes over, unless you picked the low one by name. Under 20%, another brain writes the plans.
- A brain that takes over gets the recent talk, older talk in brief, the plan, what is done, what the last steps returned and what was already said.
- `routes.jsonl` lists which model answered and how fast, never what was said.

## Highlights
"Highlight the Save button", "circle File in red", "underline Florida", "highlight every Florida", "I can't find the download button". It fades after four seconds. Pictures and unnamed icons need the brain.

## Planning harder requests
Requests with several parts, or words like "research", "compare" and "go through", are planned first by a stronger model on low effort. The fast model then carries the plan out. Simple requests go straight to the fast one.

| Brain | Plans | Does the work |
|---|---|---|
| Codex | gpt-6.2-sol | gpt-6-luna |
| Claude | claude-opus-5-6 | claude-haiku-5-5 |
| Antigravity | gemini-helium-low | gemini-4-hydrogen-low |

- The planner only writes text. It has no tools, so every step still passes the usual checks.
- The first step (opening an app or page) starts while the rest of the plan is being written.
- If the fast model fails twice, it asks for a new plan, at most two per request.
- Turn it off by right-clicking the orb and choosing "Plan Harder Tasks First", or say "turn planning off". Say "plan this out" to ask for a plan.
- To change a planner, set `llm.planners` in `~/.jarvis/config.json`, for example `{"codex": "gpt-6.3-astra"}`.

## Scrolling by voice
"Keep scrolling", "scroll down slowly" (until you say stop), "scroll to the bottom", and "a little more".

Ideas taken from OsmoDive (MIT) are credited in NOTICES.md.

## Aiming, listening and looks
- **It never sees itself.** The orb, its bubble, the cursor and the drawings are left out of the pictures Jarvis reads (and out of your own screenshots). If the orb covers something Jarvis has to click, it fades and lets the click through.
- **Web links** are clicked by their exact place from the browser. If the page doesn't change, Jarvis presses that same link directly, and says so if it still didn't work.
- **Sound from this Mac is ignored.** Apple's voice processing removes whatever the speakers play from the microphone. Turn it off in the orb's menu: Settings, "Ignore Sound Playing on This Mac". If a microphone doesn't support it, only sentences with "Jarvis" count while something is playing.
- `JarvisOrb.app/Contents/MacOS/JarvisOrb --sound-check FILE` (started with `open`) measures how much speaker sound still gets through.
- Say "move faster" or "slow down" for the cursor's pace.

## Signing in to Claude
Pick Claude in the orb's menu or say "use Claude". If it isn't signed in, its sign-in page opens in your browser. Finish there and Jarvis switches by itself; until then it uses another brain.

## Independent and quiet
- Jarvis asks only before critical steps: sending messages, paying, permanent deletion, running Terminal commands, installing or posting something you didn't ask for. The rules are in `jarvis/critical.py`.
- Ordinary actions are done silently; the orb shows the result. Answers, problems and questions are spoken. To hear everything, set `"talk": "all"` in `~/.jarvis/config.json`.
- There is one pointer, the Mac's own. It glows while Jarvis moves it, and lets go if you move the mouse.
- "Click that" presses what was last highlighted, found afresh. Text you typed or said is never treated as a button.

## Learning, long jobs and several screens

- **Learning.** Jarvis remembers the exact steps that did a request, and does the same request from memory next time, without waiting for an AI. It also notes what didn't work in an app and what did, and in quiet moments the stronger model turns failed requests into short tips. Everything is in `~/.jarvis/learned.json` on this Mac, but tips that fit a request are sent to your AI brain with it. Requests about messages, passwords, payments and deleting are never stored. Say "what have you learned" or "forget everything you learned", or set `"learn": false` in the config.
- **Track record.** Every request, how it was done, how long it took and whether it went right is kept in `~/.jarvis/activity.jsonl` on this Mac. If you complain or have to ask again, that request counts as wrong, and your AI brain is told what went wrong next time. Words about messages, passwords and payments are not kept. Ask "what have you done today" or "what did you get wrong today". "Forget everything you learned" clears it.
- **Staying on the job.** If a way fails, Jarvis tries up to two more before it says it couldn't. A quick question such as the time doesn't end a running job.
- **Until you say stop.** "Keep scrolling reels until I tell you to stop" runs without the AI, and waits while you ask for something else.
- **Cursor.** Jarvis has its own blue cursor on every screen. Buttons and links are pressed directly; your mouse is borrowed for a moment only where a real click is needed, then put back.

## Repetitive jobs

With a Google Sheet open, say "send today's connection requests" or "send 5 connection requests". Jarvis reads the sheet, opens each profile, sends the request, checks that it went out, ticks the row and goes on, without using the AI for each row. It needs a LinkedIn link column and a "Request sent?" checkbox. It stops at once at a LinkedIn limit or security check, or when you say "stop"; next time it carries on at the first unticked row. LinkedIn's rules don't allow automation and it can restrict accounts, so use it sparingly.

For other jobs over a sheet, describe the job once; Jarvis works out the steps, remembers them in `~/.jarvis/jobs.json`, and starts without the AI next time.

Jarvis asks before messages, payments, deleting, and posting or installing something you didn't ask for. Say "ask me first" to be asked before connection requests too.

## Chrome profiles and the menu bar

Say "open the Sam media 00 profile", "switch the account to Nadir", or spell it: "S A M media 0 0". Jarvis uses the Profiles menu at the top of the screen, goes by your own words, and checks that the right window came to the front.

- "Copy the sheet link and open it in the X profile" takes the sheet along. Add "then do the same from row 572" to carry on with the requests there. If you don't name a row or an account, it asks which account to send from. It works in any profile that can edit the sheet, signed in to Google or not, in Chrome or Brave.
- "Go to row 632", then "start sending connections": it starts at that row.
- It never asks whose LinkedIn it is. Another spelling of the account's name is accepted and a new name is learnt. If the LinkedIn belongs to another account in the sheet, Jarvis goes to the right profile, or does that person's rows if you named no account or row. If it can do neither, it says so once; ask again and it goes ahead. It also remembers which profile each account's requests were sent from.
- "File > Export as PDF" and other menu bar items work in any app.


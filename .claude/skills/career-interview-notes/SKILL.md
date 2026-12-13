---
name: career-interview-notes
description: Record a real job interview call on the user's Mac - their microphone and the other side's audio as two separate tracks - transcribe it locally, and write interview notes afterwards - every question asked, how the call went, the user's answers with an honest mark, facts about the process, a comparison against the vacancy's requirements, what to learn - plus a history and a question bank across all interviews. The skill uploads nothing and suggests nothing during the call. Use when the user is about to have, is in, or has just finished an interview and wants it recorded or written up - "start interview notes for X", "record the interview", "stop recording", "transcribe the interview", "write up yesterday's interview", "what do they ask at my interviews?" - in any language. For a mock interview use career-resume-tailor; for the thank-you note, the calendar and the tracker row use career-apply.
argument-hint: "setup | start <company or application folder> [stage] | stop | notes <recording folder> | history"
---

# Interview notes

A recorder and a note-taker for real interviews. Before the call it checks the setup,
during the call it records and keeps quiet, after the call it transcribes the recording on
this machine and writes notes the user can learn from: what was asked, how it went, what the
company said, how the questions map to the posting, and what to learn next. Over several
interviews it keeps a history and a bank of real questions, which answers "what do they want
at interviews, and how does it match the postings".

**What it does not do.** It gives no hints, answers or screen reading while the interview is
on. If the user asks for help with an interview question during a recording, say that this
skill writes notes after the call and offer a mock interview (`career-resume-tailor`, step 7)
for practice. Reading or coaching happens before or after, never during.

## Ground rules

- **The user starts and stops every recording** in chat. Never start one on a schedule, in
  an unattended run, or because a calendar event says an interview is on.
- **Consent.** Before the call, remind the user in one line to tell the interviewer at the
  start that they take notes with a transcription tool (in many places recording a call
  without saying so is not allowed; it is also the honest thing). The user decides; note in
  the notes file whether it was said, as the user tells it.
- **Recorded and transcribed here.** The recording, the transcript and the notes live in
  `career/`; speech recognition runs on this machine (whisper.cpp), and this skill uploads
  and sends nothing. As with all `career/` files, Claude reads the transcript while it
  works, and a kit folder in a cloud-synced place (iCloud Drive, OneDrive, Dropbox, a synced
  Documents folder) copies the recordings to that cloud: mention this once before the first
  recording. Audio is large (about 230 MB per hour for both tracks): after the notes are
  confirmed, offer to delete the `.wav` files; the transcript stays.
- **Truth.** Notes come from the transcript and from what the user adds; marks on answers
  are honest. Nothing is invented, guessed from tone, or softened. See
  `references/notes-format.md`.
- **Language.** Talk to the user in the language they write in (English when unclear). Notes,
  history and the question bank are in that language; questions are quoted as asked. Kit
  files stay in English.
- **The recorder is macOS-only** (14.2 or newer). On Windows or Linux the user records the
  call with the meeting tool, OBS or a phone and gives the file to `transcribe.py --mixed`
  (no speaker labels then).

## Setup - once, days before the first interview

Not on the interview day: permissions and a model download take a few minutes and a calm
head. From the project root:

1. **Build and check:** `python3 .claude/skills/career-interview-notes/scripts/recorder.py setup`.
   It compiles the recorder (needs the Command Line Tools: `xcode-select --install`, or
   Xcode) into `~/.cache/career-kit/bin`, and reports whether `whisper-cli` and a model are
   there. The cache folder is used so that a synced Documents folder does not get binaries
   and models; `CAREER_KIT_CACHE` moves it.
2. **whisper.cpp:** `brew install whisper.cpp` (or a build from
   https://github.com/ggml-org/whisper.cpp). Ask before installing.
3. **A model** into `~/.cache/career-kit/whisper/`. Recommend
   `ggml-large-v3-turbo-q5_0.bin` (about 570 MB; multilingual, and it copes with calls
   that switch between languages); `ggml-large-v3-turbo.bin` (about 1.6 GB) is a little
   better and slower. Source: https://huggingface.co/ggerganov/whisper.cpp/tree/main. It is a
   download: name the file, the source and the size and wait for the user's yes, then

   ```bash
   mkdir -p ~/.cache/career-kit/whisper && curl -L -o ~/.cache/career-kit/whisper/ggml-large-v3-turbo-q5_0.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin
   ```
4. **Permissions and a test:** `recorder.py test --say` records 6 seconds and plays a
   sentence through the speakers. macOS asks once for **Microphone** and for **System Audio
   Recording Only** (under Screen & System Audio Recording) and grants them to the app that
   launched the recorder - so where the recorder is started matters:
   - **Claude desktop app:** run every `recorder.py` command in the app's Terminal panel
     (the `run_in_terminal` tool, then `read_terminal` for the output), not in the Bash
     tool. The panel belongs to the Claude app, which can ask for and hold the permissions;
     the Bash tool's own helper cannot ask and is refused without a dialog.
   - **Claude Code in a terminal:** the Bash tool is fine; the terminal app gets the prompts.
   - **Anything else:** `recorder.py start --via-terminal` opens Terminal.app with the start
     line, or the user pastes the line from `recorder.py command --out <dir>`.
   From then on start the recorder the same way every time, because the permission belongs
   to that app.
   Read the result: mic peak and system peak should both be well above 0; the output
   says what to fix when one is silent. `recorder.py mics` lists microphones for `--mic`.
5. **Headphones.** Say it once: with loudspeakers the microphone also hears the interviewer,
   and the "Me" track then contains their words too. Headphones or earbuds keep the tracks
   clean. Pick the sound devices before the call and do not switch them while recording -
   the system track follows the output device that was active at the start.

## Start - right before the call

1. **Which vacancy.** Find the application folder in `career/applications/` from the
   company the user names (the tracker row helps); several matches - ask. No folder: offer
   to use `career/interviews/<YYYY-MM-DD>-<company>/` in its place (the recording and the
   notes go there, as below) and to build the pack later with `career-resume-tailor`; the
   notes then compare against the posting only if the user gives its text or link.
2. **Which stage.** From the user, or from `progress.md` and the tracker's Next step
   (`recruiter`, `technical`, `practical`, `manager`, `final`, ...).
3. **Record.** The folder `<application folder>/interviews/<YYYY-MM-DD>-<stage>/`, then
   `recorder.py start --out <that folder>` (or the terminal way from Setup). After about
   10 seconds `recorder.py status --out <folder>`: while the user says a word and the
   meeting tool plays its sounds, both peaks are above 0. Report in one line - "recording,
   mic ok, system ok" - and fix anything that is not, before the call. A start that
   failed (a permission that was not granted yet) leaves nothing behind: start again into
   the same folder. A folder that already holds a recording is refused, because a
   recording is never written over: a second part of the same call goes into a new
   folder, `<YYYY-MM-DD>-<stage>-2`.
4. **One line about consent** (Ground rules), then: "I am quiet until you say stop." Say
   nothing else while the call is on. If the user types a remark during the call ("she
   also asked about X in the chat"), append it with the time to `notes-live.md` in the
   recording folder and answer with one word. No hints, no answers, no screenshots.

## Stop, transcribe

1. On "stop": `recorder.py stop --out <folder>`. It waits for the files to close and prints
   the length. If the user closed the lid or the Mac slept, part of the call is missing. The
   recorder's clock stops during a sleep, so a sleep is not filled with silence: the tracks
   come out shorter than the call (a `warning:` line from half a minute on), and the
   transcript's times after the sleep are early by as much; say so. A `warning:` line means
   that a track is much shorter than the call (part of its audio did not arrive: the Mac
   slept, or the sound device changed): say so and name the track. A short dropout is
   filled with silence (`gap_frames_filled` of a track in `meta.json`). If the recorder was
   killed or the Mac shut down there is no `meta.json`; the audio that reached the disk is
   still in `mic.wav` and `system.wav`, `transcribe.py` reads it, and the notes say that
   the end of the call may be missing.
2. `transcribe.py <folder>` - in the background (it takes a few minutes per hour of audio
   on Apple Silicon; say so and go on with what does not need it). Add `--language <code>`
   (`en`, `de`, `es`, ...) when the user says the whole call was in one language; `auto` (default) picks the language
   from the first half-minute of speech on each track and is right for calls in one language,
   less so for calls that switch mid-way - then `--language` for the main one, and the notes say
   where the other language was. The transcript lands in `transcript.md` (one line per
   utterance, `Me` / `Interviewer`, timestamps) and `transcript.json`.
3. Read `transcript.md` end to end. Check the speakers: if "Me" lines carry the
   interviewer's words (speakers were on), write in the notes header that the tracks are not
   clean and attribute speakers from context. If the audio was very short or silent, say so
   rather than writing notes from nothing.
4. Ask the user only what the transcript cannot tell, in one message: the interviewers'
   names and roles if not said aloud, whether the consent line was said, anything from the
   meeting chat. Then write.

## Write the notes

Read `references/notes-format.md` and follow it. Inputs: the transcript and `notes-live.md`
if any; from the application folder `vacancy.md`, `fit-analysis.md`, `progress.md` and the
prep file (`<Company>_<Role>_prep.md`, one per language as `<Company>_<Role>_prep.<lang>.md`,
or `prep.md` in an older pack); and `career/candidate.md` for the marks (what the
candidate can honestly claim decides whether an answer was accurate). Write
`<application folder>/interview-notes-<YYYY-MM-DD>.md`. In chat give the short version:
the number of questions and their main topics, the marks in one line (how many ✅ 🟡 ❌),
the facts about the next step, and the three things to learn. The rest is in the file.

Then, in this order:

1. `progress.md` and the tracker row - follow "Track" in `career-apply`: Status
   `interview`, Progress with the date and stage, Next step and Due from what the company
   said. A date for the next stage → the calendar step there (step 5).
2. `career/interviews/history.md` - one row; `career/interviews/questions.md` - add the
   questions, merge repeats, rewrite "Patterns". Create both files from the templates in
   the reference on the first interview.
3. Offer, without doing: a thank-you note (`career-apply`, Track), moving "What to learn and
   rehearse" into the prep file (into every language version of it, so that they stay the
   same), a mock interview on the weak topics
   (`career-resume-tailor`, step 7), and deleting the `.wav` files.

## Without the recorder

A file from Zoom, Teams, a phone or another system:
`transcribe.py --mixed <file> --out <recording folder>`. One speaker stream, no labels; the
notes attribute speakers from context and say so in the header. Non-WAV files are converted
with ffmpeg when it is installed (`brew install ffmpeg`).

## History - on request

"What do they ask at interviews?", "how do the interviews match the postings?" → read
`career/interviews/questions.md` and `history.md` and answer from them; bring each Outcome
in `history.md` up to date from the tracker first, and rewrite "Patterns" if it is older
than the last interview. For the match question, also read the
`fit-analysis.md` of each interviewed vacancy: which requirements were probed in calls,
which were never asked, what was asked that no posting mentioned.

## Scripts

All commands run from the project root. `recorder.py` and `transcribe.py` need Python 3.10+
and no packages. Where `python3 --version` shows 3.9 (the Command Line Tools' Python), run
them with the kit's `<py>` (`career/.venv/bin/python`, `career-setup` step 8) instead.

| Command | What it does |
|---|---|
| `python3 .claude/skills/career-interview-notes/scripts/recorder.py setup` | build the recorder, check whisper-cli and the model |
| `... recorder.py test [--seconds 6] [--say]` | short recording into the cache, levels, permission prompts |
| `... recorder.py mics` | microphones: uid and name, for `--mic` |
| `... recorder.py start --out <folder> [--mic <uid>] [--via-terminal]` | start recording (`--via-terminal`: through Terminal.app) |
| `... recorder.py command --out <folder> [--mic <uid>]` | print the start line for a terminal |
| `... recorder.py status --out <folder>` | running? elapsed, peak levels |
| `... recorder.py stop --out <folder>` | stop, close the files, print the length |
| `... transcribe.py <folder> [--language auto] [--model <path>]` | transcript with speakers from mic.wav + system.wav |
| `... transcribe.py --mixed <file> --out <folder>` | transcript of one mixed file |

Exit code 0 is fine; 1 means something is missing or failed and the message says what to do.
`status` and `stop` work however the recorder was started. The recording survives Claude's
turn ending; a sleep (the lid closed) costs part of the call ("Stop, transcribe", step 1),
so the Mac stays awake with the lid open until the call ends.

## Outputs

| File | Content |
|---|---|
| `<application folder>/interviews/<date>-<stage>/mic.wav`, `system.wav` | the two tracks, 16 kHz mono |
| `.../meta.json`, `status.json`, `recorder.log`, `notes-live.md` | recorder facts, the user's remarks during the call |
| `.../transcript.md`, `transcript.json`, `whisper/`, `transcribe.log` | the transcript and whisper's raw output |
| `<application folder>/interview-notes-<date>.md` | the notes |
| `career/interviews/history.md`, `career/interviews/questions.md` | across all interviews |

## References

- `references/notes-format.md` - the notes, the history and the question bank: sections,
  marks, merging rules.

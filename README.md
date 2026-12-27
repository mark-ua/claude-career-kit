# AI Career Kit

*Formerly Claude Career Kit: the same repository, the same commands.*

[![tests](https://github.com/mark-ua/claude-career-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/mark-ua/claude-career-kit/actions/workflows/tests.yml)

What is new: [latest release](https://github.com/mark-ua/claude-career-kit/releases/latest)

Agent skills for a job search, from the first search to a sent application. They
help you get a profile recruiters can find, fresh vacancies ranked by real fit, a resume
tailored to each job, interview prep, and applications that leave only after your yes.
Everything works from one private folder of facts about you.

The kit works in any language. The agent answers in the language you write in, and
English is the default.

## Works with

| Agent | Status | What works |
|---|---|---|
| [Claude Code](https://code.claude.com/docs) (desktop app or CLI) | supported | everything in this README |
| [OpenAI Codex](https://developers.openai.com/codex) (ChatGPT desktop app, CLI, IDE) | preview | setup, the job search on public boards and watch lists, tailored resumes and letters, interview prep, profile reviews, and application packages handed to you to send yourself. In this version Codex does not send applications. The browser skills need the ChatGPT desktop app with its browser extension; the CLI and the IDE have no browser |

Both agents work from the same folder and the same `career/` data, so you can switch: a
search started in one can go on in the other. A yes you gave in one agent's chat does not
carry over - the other agent shows you the package again. The shared rules are in
[AGENTS.md](AGENTS.md); `CLAUDE.md` imports them for Claude Code and adds what is
Claude's own. Other agents that read `AGENTS.md` and skills in `.agents/skills` may work
too, but they have not been tried.

## What's inside

| Skill | What it does | Try saying |
|---|---|---|
| `career-setup` | Collects your facts from a resume, your LinkedIn or a short interview into a private `career/` folder. The skills for your own job search read from it. On request it builds your story bank: your own stories for interviews, told once and reused | "Set up the career kit for me", "Build my story bank" |
| `career-profile-upgrade` | Audits your LinkedIn and Indeed profiles for recruiter and ATS search, proposes changes, and applies the ones you approve in your own browser | "Check my LinkedIn" |
| `career-job-hunt` | Searches LinkedIn (Jobs and your connections' posts), Indeed, DOU, Djinni and the boards of the regions you chose for fresh vacancies and ranks them by fit. Each result has a link, score, region, stack, domain and risks, and a posting that looks stale or like a fraud is marked or left out. Leaves out what you already applied to or turned down | "Find fresh jobs for me" |
| `career-resume-tailor` | From a vacancy link, builds an ATS-safe PDF resume, a cover letter, a study list and a brief on the company and its CEO. Before a call it writes a one-screen brief for that stage, and it runs a mock interview on request | "Tailor my resume to this job: \<link>" |
| `career-apply` | Runs the whole path: finds vacancies, prepares a pack for the ones you pick, shows exactly what would be sent, and after your yes sends the resume and letter through the company's own site, Gmail, LinkedIn or Djinni (direct channels first), or hands you everything ready to send (by default on Indeed and DOU). Keeps a log and refuses repeats it knows about. Keeps one tracker of vacancies, applications and answers. Before a cold application it looks for people you know at the company; after an answer it helps with a pay question, a test task, a rejection or an offer | "Find jobs and apply", "They replied, update the tracker", "They made me an offer" |
| `career-profile-review` | Helps someone else. From their LinkedIn PDF it makes a personal update plan with ready-to-paste texts, plus an ATS-safe resume. It needs no access to their account | "Make an update plan and a resume from this LinkedIn PDF" |
| `career-interview-notes` | Records a real interview call on your Mac only if the other side agrees: you tell them at the start that the call is recorded for your own notes, and the agent asks you to confirm their yes before it starts the recorder. Your microphone and the other side are two tracks; it transcribes them on your machine and writes notes afterwards: every question, how it went, your answers with an honest mark, the next steps, how the questions match the posting, what to learn. Keeps a question bank across interviews. Gives no hints during the call. A call that was not recorded gets its notes from what you remember | "Start interview notes for \<company>", "What do they ask at my interviews?" |
| `career-kit-share` | Packages a clean copy of the kit for a friend and checks that none of your personal data is in it | "Prepare a copy of the kit for a colleague" |

## The path of one application

```mermaid
flowchart LR
    A[Find] --> B{You pick}
    B --> C[Prepare resume,<br/>letter, study list]
    C --> D{You approve<br/>the exact package}
    D --> E[Script checks]
    E --> F[Send one]
    F --> G[Log and track]
    E -. refused .-> C
```

1. **Find.** The agent searches the job boards and shows a ranked, numbered list.
2. **You pick** the numbers. Nothing leaves your computer yet.
3. **Prepare.** For each pick: a tailored PDF resume, a cover letter, a study list and a
   company brief.
4. **You approve** the exact package: channel, recipient, text, file, form answers.
   Before it goes out, a second agent that did not write it audits it against your facts.
5. **Send**, one at a time. A script refuses a package without the auditor's GO, one that
   changed after the audit or your yes (also when only the facts it rests on changed), a
   known repeat, a resume that failed its checks, or your current employer.
6. **Log and track.** What was sent, where and when. One file,
   `career/applications/tracker.md`, then shows the vacancies that wait for your decision
   and every application: its status, the latest news, the next step and the date it is
   due. Show the agent an answer ("they replied, update the tracker") or edit the file
   yourself. After 10 days without an answer the agent offers a short follow-up where there is a
   thread to write in - e-mail, a LinkedIn conversation, a Djinni chat (at most two per
   application, each with your yes); after 45 days it offers to close the row, and after
   an interview it offers a thank-you note. It asks about an application that it handed to you
   when you never said whether you sent it. When an answer sets a date for a call or an
   interview, the agent offers to put it in your calendar with a reminder that morning - the
   employer's own invitation first, otherwise a standard `.ics` file that Calendar, Outlook
   or Google Calendar imports after your yes. When an answer asks about pay, sets a test
   task, says no or makes an offer, the agent has a routine for each: what to ask, what to
   compare, a draft that you send. It never runs code that a recruiter sent and never
   lowers your pay figure for you.

This is a tool for a few careful applications, not for mass applying. Most real runs of
`career-apply` so far went through company sites and e-mail. LinkedIn Easy Apply, Indeed's
own form and running on Windows have not been tried in practice yet, and sites change
their pages without notice. Watch your first sends closely.

## How it works

```
your kit folder/
├── README.md, AGENTS.md     AGENTS.md: the rules every agent follows
├── CLAUDE.md                imports AGENTS.md for Claude Code
├── .claude/skills/          the skills (no personal data)
├── .agents/skills/          short entry points to the same skills, for Codex
└── career/                  YOUR data: stored only on your computer, ignored by git
    ├── candidate.md             goals, preferences, what may and may not be said
    ├── master-resume.json       every job, bullet and skill: the "truth bank"
    ├── stories.md               optional: your own stories for interviews
    ├── network/                 optional: a list of your contacts and their companies
    ├── trends.md                current hiring trends, refreshed about monthly
    ├── resume/                  your general resume
    ├── profiles/<platform>/     profile snapshots, change log, metrics
    ├── job-search/              search reports, saved postings, jobs already seen
    ├── applications/tracker.md  vacancies to decide on, applications and their progress
    ├── applications/<date>_<company>_<role>/
    │                            resume, letter, prep, send log, progress and interview
    │                            notes for one job
    ├── interviews/              history and question bank across your interviews
    └── reviews/<date>_<name>/   profile reviews you made for other people
```

Every skill for your own job search reads the same two files, `candidate.md` and
`master-resume.json`. A tailored resume, a profile edit and a job score therefore all
rest on the same facts. (`career-profile-review` takes its facts only from what the
other person sent.)

Tailoring selects, orders and words what you have really done. It never invents
experience: a skill you don't have goes on your study list, not into the resume.

## Quick start

With Claude Code:

1. Install **Claude Code** (desktop app or CLI). For the browser skills, also install
   the [Claude in Chrome](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn)
   extension in Google Chrome or Microsoft Edge. In the CLI, connect the browser by
   starting `claude --chrome` or with the `/chrome` command
   ([setup guide](https://code.claude.com/docs/en/chrome)).
2. Get the kit:

   ```bash
   git clone https://github.com/mark-ua/claude-career-kit.git
   ```

   Or download the ZIP from the green **Code** button and unzip it.
3. In Claude Code, open **the folder that contains this README**. The skills live in
   the hidden `.claude` folder next to it, so opening a folder one level up won't
   find them.
4. Say **"set up the career kit for me"** or run `/career-setup`. The agent asks for
   your resume or LinkedIn and a few questions: target roles, where you can work and
   which countries or regions to search in, pay, exclusions, and what must stay
   confidential. Then it creates your `career/` files.
5. Use it. For example:
   - "check my LinkedIn" (or `/career-profile-upgrade linkedin`)
   - "find fresh jobs for me" (or `/career-job-hunt`)
   - "tailor my resume to https://..." (or `/career-resume-tailor <link>`)
   - "apply to 1 and 3" after a search (or `/career-apply 1 3`)
   - "where do my applications stand?" (or `/career-apply status`)
   - "run a mock interview for that job"
   - "start interview notes for \<company>" right before a real call (a Mac only; run
     `/career-interview-notes setup` some days earlier)

With Codex (preview):

1. Install Codex: the ChatGPT desktop app, or the Codex CLI or IDE extension. For the
   browser skills, use the desktop app with the ChatGPT browser extension.
2. Get the kit as in step 2 above, and open **the folder that contains this README** as
   the project. Codex finds the skills in the hidden `.agents` folder there and reads
   `AGENTS.md`. Do not use Codex's `/import` for this kit: the kit already brings its own
   entry points, and an imported copy would go stale.
3. Say "set up the career kit for me", or name a skill with `$`: `$career-setup`,
   `$career-job-hunt`, `$career-apply status`.
4. Codex prepares application packages and hands them to you: you send them yourself.
   Commands that need the network (installing packages, reading public job boards) ask
   for your permission first.

## Updating

### From 2.18 to 2.19

In a clone there is nothing to move; with a ZIP you move your `career/` ("By hand or from a ZIP"
below). Nothing in `career/` changes. A package you approved before the update is shown again and
needs a new yes, as after every update. The resume checker compares more than before: it stops a
resume whose education or certificates your master resume does not hold, and one that prints a fact
marked "(unconfirmed)" there. The first `tracker.py sync` may ask about applications that you were
handed long ago and never reported. A transcript that an earlier version wrote stays as it is, since
nobody can tell whether you corrected it: to transcribe that recording again, name a new folder.

### From 2.16 or 2.17 to 2.18

In a clone there is nothing to move; with a ZIP you move your `career/` ("By hand or from a ZIP"
below). Nothing in `career/` changes. Two
files are new and optional - `career/stories.md` and `career/network/Connections.csv` - and
the agent offers both. A package you approved before the update is shown again and needs a
new yes, as after every update: its code covers the kit's version. The agent also asks
whether your LinkedIn profile is complete and says the same as your resume: the link stays
on a resume only then.

### From 2.15 to 2.16

In a clone there is nothing to move. Settle every package in `sending` or
`unconfirmed` first. A package you approved before the update is shown again and needs a
new yes: its code now also covers the facts it rests on. To go back to 2.15.0 in a clone, run
`git checkout v2.15.0` - only when `outbox.py list` shows no package `approved`, `sending`,
`unconfirmed` or BROKEN - and `git checkout main` (or the branch you were on) to return.

### From 2.14 or older to 2.15

Do this check first. Version 2.15 adds
`AGENTS.md` and the folder `.agents/skills/`, and `CLAUDE.md` becomes a short file that
imports `AGENTS.md`. Look in the kit folder for an `AGENTS.md` of your own, your own edits
to `CLAUDE.md`, and `career-*` folders in `.agents/skills/` (Codex's `/import` makes them).
Copy anything you want to keep to another place and remove it from the kit folder before
you update. `git pull` refuses only when one of your files stands exactly where the kit
puts its own; other files you keep in those folders stay and get mixed with the kit's. With
a ZIP, unpack the new version next to the old folder, compare, and move `career/` over. To
go back to 2.14.1 in a clone, run `git checkout 714879d` - only when `outbox.py list` shows
no package `approved`, `sending`, `unconfirmed` or BROKEN - and `git checkout main` (or the
branch you were on) to return; with a ZIP, unpack 2.14.1 into a new folder and move
`career/` there.

### New versions

In a git clone of this repository the agent looks for a new version by
itself: at the first kit task of a chat, at most once in 24 hours for all agents together.
When there is one and it can be installed, the agent shows you its release notes and asks;
when it cannot be installed from there, the agent says why. It installs only after your yes
in that chat, only the version it showed you (with the ones in between, which it names), and
never while files of the kit are changed in your folder or an application is approved,
sending or unconfirmed. Then you start a new chat. Installing needs Git 2.31 or newer. To
look for a new version, the kit asks GitHub for its latest release; the request carries
nothing about you or from `career/`. The agent may ask for your permission for that one
command; the yes to install is a separate question. Say "not this version" to skip one, or
ask for a new version at any time. To switch the check off, run
`python3 .claude/skills/career-kit-share/scripts/kit_update.py --disable` (`--enable`
switches it on). The time of the last check and your choices are kept in
`career/.kit-update.json`. A fork or a copy from a ZIP is never checked by itself.

### By hand or from a ZIP

To update the kit later by hand, run `git pull` in the cloned folder: it does not touch your
`career/` folder. With a ZIP, rename the old kit folder, unpack the new version and give it the
old name. Then delete the empty `career/` in it and move your own `career/` there (and your
`.claude/settings.local.json`, if you have one). Never copy the new folder over the old one in
the Finder of a Mac: "Replace" puts the empty `career/` in the place of yours.
A package you approved before an update is shown again and needs a new yes: its code covers the kit's version.
[CHANGELOG.md](CHANGELOG.md) says what each version changed. Then start a new Claude Code session
(or a new Codex chat): a session that is already open keeps the skill texts it has loaded. If you
go on in an open Claude Code session anyway, a small hook that ships with the kit
(`.claude/settings.json`) tells Claude which skills changed since it loaded them, and
Claude re-reads them before it goes on. The hook adds nothing otherwise; on Windows it
needs Git Bash, which comes with Git for Windows. If the kit folder already holds a
`.claude/settings.json` of your own, `git pull` refuses to overwrite it, and with a ZIP it stays
behind in the old folder: put your entries into `.claude/settings.local.json`, which the kit
never touches, and move that file aside before you pull.

### From version 1.x

In version 2 four skills got the `career-` prefix. `git pull` removes the old files for you.
With a ZIP move only your `career/` into the new folder, as above: the old folders
`profile-upgrade`, `resume-tailor`, `job-hunt` and `profile-review` stay behind, so that you do
not have each skill twice.

## Requirements

- **An AI agent:** Claude Code (desktop app or CLI; it needs a Claude subscription or an
  API account), or OpenAI Codex as a preview (the ChatGPT desktop app, the Codex CLI or
  the IDE extension, with a ChatGPT plan or an API key).
- **[Claude in Chrome](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn)
  extension**, for `career-profile-upgrade`, `career-job-hunt`, sending with
  `career-apply`, and `career-resume-tailor` when a posting is behind a login. It needs
  a paid Claude plan: if Claude Code is signed in with an API key, the browser
  connection stays off. It does not work from WSL. Claude works in your Chrome, in
  sessions you are already signed in to. With Codex the browser skills need the ChatGPT
  desktop app and its browser extension; to upload a resume into a form, turn on "Allow
  access to file URLs" for the extension. It doesn't type passwords or pass "I am not
  a robot" checks; you do those.
- **The Indeed connector (optional)**, to search Indeed the way Indeed permits for AI
  assistants: add "Indeed" in Claude's connector settings and sign in to Indeed there.
  Without it the agent asks before it reads Indeed in the browser.
- **Python 3.10 or newer**, to build the PDF resumes and plans and to check them before
  anything is sent (`python3` on macOS/Linux, `py -3` on Windows). Setup installs the
  dependencies after you agree. On a Mac, the `python3` that comes with Apple's developer tools can be 3.9: install
  a current Python from Homebrew or python.org (then run its `Install Certificates.command`
  once, or the kit cannot ask GitHub). On Windows, if `py` is not found, use `python`.
- **On Linux**, one of these fonts: Liberation Sans, DejaVu Sans, Noto Sans or Arimo.
- **For `career-interview-notes` (optional):** a Mac with macOS 14.2 or newer and the
  Command Line Tools (`xcode-select --install`),
  [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (`brew install whisper.cpp`) and a
  whisper model (about 570 MB, downloaded once after you agree). macOS asks for Microphone
  and System Audio Recording the first time. On Windows and Linux the transcription
  of a call you recorded with another tool works. Notes from what you remember need none of this
  and work everywhere.

## Know this before you start

- **Account risk.** LinkedIn's rules prohibit software that automates activity on the
  site; its help page names AI agents, and a degraded experience, restricted functions
  or a restricted account as the consequences. Indeed's terms (September 2026) forbid AI
  agents from reading its site or sending applications; what Indeed permits is its own
  connector for AI assistants. So the kit searches Indeed through that connector once you
  have connected it, and by default hands an Indeed application to you to submit - as it
  does on DOU, whose rules forbid automated applications too. The skills work at low
  volume, one page at a time, with no bulk actions. It is still automation, though, and an
  account restriction can't be ruled out, so using the browser skills is your
  decision. Some uses don't need your accounts on these sites at all:
  `career-profile-review`, `career-resume-tailor` with a pasted posting (both may
  search the public web), and `career-setup` from a resume file.
- **Your data is stored locally.** `career/` is in `.gitignore`. The agent reads these
  files while it works, so their content goes to its provider (Anthropic for Claude,
  OpenAI for Codex) like the rest of the
  conversation. If the kit folder sits in iCloud Drive, OneDrive or Dropbox (including
  a synced "Documents" folder), that cloud gets a copy too. Keep the kit somewhere
  else if you don't want that.
- **Nothing is published without your yes.** Before a profile edit, the agent shows the
  before and after and waits for you, unless you asked for one specific entry and gave
  all its details. Afterwards it rereads the page to verify.
- **Nothing is sent without your yes.** Only `career-apply` sends, and only after you
  have seen the recipient, the exact text, the files and the form answers. Only the
  resume and the letter go out, plus, in a follow-up or a thank-you note, a file you choose
  to add, such as a portfolio PDF; your prep notes stay with you. Forms that need an
  account, sign-ins, security checks and sensitive questions are left to you.
- **Truth only.** No invented skills, titles, dates or numbers.
- **Your contacts.** To see whom you know at a company, the kit can read a list in
  `career/network/` with the names and companies of your contacts - your own, or a copy of
  your LinkedIn connections made before 20 December 2026: LinkedIn says its later copies have
  no companies, so keep an older one. It holds other people's names and jobs. The agent does
  not open it: a script prints only the people under the name of the company you are
  applying to - for a company with a similar name, only that name and a number - and those
  lines go to the agent's provider like the rest of the conversation; the agent says so
  before the first lookup. A company name is what your contact wrote, so it can hold a
  person's name; a similar name is printed only when it is a plain name, otherwise only
  counted. Keep one table in that file, under one header: what the script cannot read in
  one way it does not read, and it names the line. Two companies can have one name, so you
  say whether a line is the company you mean. The note to a person you know is drafted for
  you and sent by you; the kit writes to one of them only when you name that person as the
  recipient of an application or of a later message, after your yes like every send (with
  Codex you send it yourself). Without the file the agent simply asks you; on LinkedIn
  your connections, filtered by "Current company", show whom you know there.
- **Recording interviews.** `career-interview-notes` records a call only when you tell it
  to, and only if the other side agrees: tell them at the start that the call is recorded
  for your own notes, and the agent asks you to confirm their yes before it starts the
  recorder. If they say no, nothing is recorded, and the agent writes the notes from what you
  remember. The audio and the transcript stay in `career/` and are sent nowhere. The agent
  gives you no hints during the call; the notes come afterwards.

## Helping someone else

`career-profile-review` is for helping a friend, colleague or follower. Ask them for:

1. their LinkedIn profile as a PDF. On their own profile page it's under
   **Resources** or **More** → **Save to PDF** (the button name varies);
2. the role they are aiming for, and where and how they want to work;
3. anything that must not be mentioned, for example because their current employer
   can see the profile.

Tell them that an AI assistant will read what they send.

The agent makes two files in `career/reviews/<date>_<name>/`:

- **a LinkedIn update plan**: what to change, where to find it in LinkedIn, and
  ready-to-paste texts with character counts. It comes as a PDF to read and a DOCX to
  copy from;
- **an ATS-safe resume** built from their profile.

Facts that are unknown are left as [placeholders] for the person to fill in or
delete, so nothing is made up. You send the files yourself, and you can delete the
folder when you're done.

## FAQ

**Do I need LinkedIn Premium?** No.

**Does it work for other professions and countries?** Yes. Roles, keywords, work
format and exclusions come from your `candidate.md`. Search patterns are ready for
LinkedIn, Indeed, DOU and Djinni. For other boards, the agent uses their own filters.
Setup asks which countries or regions to search in, in your order of priority, and shows
the default list (Ukraine, USA, Europe, UK and Ireland, Canada and Australia, Japan and
China); your own country can go first, "worldwide remote" can be a region, and you can say
"only Europe" or "USA first" at any time. The kit knows the public job boards of each of
these regions and which remote boards filter by country; every report says which region
each vacancy is open in. For a region the kit has no boards for, name the job boards you
use there during setup.

**Which language does it speak?** The one you write in, with English as the default.
Resumes and profile texts are in English unless a posting or profile is in another
language.

**How do I add a new fact about myself?** Tell the agent, for example "remember that I
have experience with X" or "add certificate Y to my profiles".

**Does it remember what I skipped?** Yes. A search leaves out the jobs you applied to, were
rejected for or turned down, on any board, and says where you were in contact with a
company before. Turn a vacancy down with a reason ("skip 3, too much travel"): the
reason is used when the next vacancies are scored.

**Can the search run every day?** Yes. Ask the agent to schedule it ("run the job search every
weekday morning"). It can also run several times a day, and a site with stricter limits
can be kept to one of those runs: tell the agent how often, and it notes this in
`career/candidate.md`. A scheduled run searches, writes the report and adds new vacancies to
the tracker; it never sends anything. Each scheduled run searches two or three of your
regions with the full budget, and the next run continues down your list. It needs the
Claude app and Chrome to be open (with Codex, scheduled runs of the kit have not been tried yet).

**Can it catch new vacancies faster?** Good roles often close within a day or two. Two
things help, and the agent can set both up on request:
- a **watch list** in `career/candidate.md`: the job boards of companies that rarely open a
  fitting role. Every search reads them through their public APIs (Ashby, Lever,
  Greenhouse, Workable and others), so a role is seen the day it opens;
- a **pulse**: a short check every hour or so between the full searches. It reads the
  public RSS feeds you name (DOU, Djinni) and the watch list without a browser or any
  account, scores only what is new, and sends a notification for strong matches. LinkedIn
  and Indeed stay with the full searches.

A fresh strong match can then take the **fast lane** in `career-apply`: the resume and
letter go out first, still audited and only after your yes, and interview prep comes when
an interview is agreed.

**Why does nobody answer?** Ask the agent. It counts your own applications: by channel,
by job board and by fit score, with the stage each one reached, and says where the search
stops - few answers, calls that do not go on, a stage that fails - and what to change
there. With fewer than about 20 applications in a group it says that the numbers are too
few to tell.
The strongest lever is usually a person: an application that someone at the company passes
on is answered far more often than one that comes through a form.

**Can I edit the tracker?** Yes. The agent and its script keep your text; notes belong in the
Progress and Next step columns. Keep the three tables, their columns, the IDs and the
English status values: the script finds the rows by them. Headings and notes can be in
any language. To drop a vacancy set its status to `skipped` or `closed` instead of
deleting the row.

**How do I share the kit?** Send the GitHub link. Or say "prepare a copy of the kit"
to get a zip without your data.

## Tests

The scripts - the guard in front of every send, the resume builder and its checker, the
tracker, the pulse, the interview recorder and transcriber, the export with its leak
check - have a test suite in `.claude/skills/career-kit-share/tests`. It needs only the
standard library, never reads a `career/` folder (every test builds its own project with
made-up people and companies), and is set up to run on GitHub on Linux, macOS and Windows
for every push - the badge at the top shows the latest result.

```bash
python3 -B -m unittest discover -s .claude/skills/career-kit-share/tests
```

With the kit's interpreter (`career/.venv/bin/python`, on Windows
`career/.venv/Scripts/python.exe`) the tests that build PDFs run too. A few tests run the
previous version's `outbox.py` from the git history; they are skipped in a ZIP copy. What
the agent does in the browser cannot be tested this way: sites change their pages without
notice, which is why the skills read every page back and stop when it looks different.

## License

MIT, see [LICENSE](LICENSE). This project is not affiliated with LinkedIn, Indeed,
DOU, Djinni, Anthropic or OpenAI.

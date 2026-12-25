# Changelog

What each version of the kit changed, newest first. The version of a copy is in
`.claude/skills/career-kit-share/kit.json`.

## 2.17.0 - 2026-12-25

**The kit tells you about a new version** and installs it after your yes, in Claude Code and
in Codex. Nothing in `career/` has to change.

- `career-kit-share/scripts/kit_update.py` (new): at the first kit task of a chat the agent
  runs `--check`. In a git clone of the kit's own repository it asks GitHub for the latest
  release, at most once in 24 hours for all agents together. A new version that can be
  installed is shown with its page, commit and whole release notes, and the agent asks; one
  that cannot is told with the reason. A version is told only when GitHub also gives the
  commit of its tag: without it the daily check stays quiet until the next day, and
  `--check --now` says why. `--check --now` looks at once, `--later` and
  `--skip <version>` put it off, `--disable` switches the check off.
- The yes counts for what was shown: an offer code stands for the release's ID, tag, commit
  and text, and only the last check in this folder, at this commit, counts. `--install`
  refuses when any of them changed since, when files of the kit are changed in the folder,
  when an application is approved, sending or unconfirmed - also one in a hidden folder -
  or its log cannot be read or is a link, when an application folder is a link that leads
  to another lock or to nowhere, for a new major version, for notes that cannot be shown
  whole, and when `main` cannot simply move forward (`git merge --ff-only`). It overwrites
  no file of yours. An offer names the versions in between that it brings along, also one
  you skipped. Before git changes a file the installer looks whether it may write all of
  them, and what git itself writes after them: a sandbox can forbid that, and the agent then
  asks for permission for this one command. On Windows it does not see a closed folder.
  After an installation, kit work goes on in a new chat. If one stops halfway (a full disk,
  a computer that went off), the answer or the next `--check` says so and names the way to
  finish it or to go back.
- While it installs a version the kit holds `outbox.py`'s own lock on `career/applications`,
  also before the first application, so that no application is approved or sent meanwhile. A
  lock file that says anything else is left alone, however old, and so is a copy of its own
  one where the disk tells the two apart. If the lock is lost while files change, the answer
  says so: look at the applications of the last minutes before you go on. A lock file that a
  cut-off installation left is named when the kit next offers or installs a version, with
  what to make sure of before you delete it.
- The request to GitHub carries nothing about the user. A ZIP copy, a fork and the kit's
  source folder are not checked and get no file.
- The time of the last request and your choices are kept in `career/.kit-update.json`,
  next to an empty `career/.kit-update.lock`, because Codex lets a command write neither
  `.git` nor the user's cache folder. Both are written only where git ignores them and
  never through a link; this is looked at again before every write. When only the offer
  cannot be saved, the version is still told that day, without a code. Without a network
  permission in Codex the script asks for one first and keeps the day's request.
- A command with valid arguments answers with one JSON object on standard output, also
  after an error that nobody foresaw: the daily check stays quiet then. What `--install`
  answers follows how far it came: a refusal before git changed a file, "not finished" from
  then until the new version is seen in place, and "installed" after that, whatever else
  fails. For a kit whose own `kit.json` cannot be read no request to GitHub is spent:
  `--check --now` says what is wrong, the daily check stays quiet.
- `AGENTS.md` has the rule for every agent: only the main agent of a chat with the user
  looks for a new version, never a reviewer, another subagent or an unattended run.

## 2.16.0 - 2026-12-18

The guard in front of every send (`career-apply`, `outbox.py`) now checks in code three
things that 2.15 left to the agent. Nothing in `career/` has to change; a package approved
before the update is shown again and needs a new yes.

- **Hand-off only with the code shown.** `outbox.py handoff <folder> --code <code>
  --evidence <why>` is the one way to record `handed-off`: it runs the checks under the
  lock and refuses a package that changed after it was shown. `finish --status handed-off`
  is refused from every status. Until now a package approved, recorded as `failed` and
  changed afterwards could be handed off with a text the user never saw (found in Codex's
  review). A hand-off from `approved` ends that yes to send; from `sending` it waits until
  `failed` says the final button was not pressed.
- **The audit's GO is a record.** `outbox.py audit <folder> --code <code> --verdict GO|NO-GO`
  stores the reviewer's verdict in `send-log.json`; `begin` refuses a code without a GO, and
  a NO-GO also stops `approve` and `handoff`. A later verdict for the same code replaces the
  earlier one; a NO-GO for a code stays until an audit of that code says GO. `audit.md`
  stays the human record. `check` prints whether this code has a verdict, before its last
  line, `code:`.
- **The code covers what the package rests on.** Besides the package it now stands for
  `candidate.md`, `master-resume.json`, the folder's `resume.json`, `vacancy.md` and
  `forbid.json`, the kit's version and, for a follow-up, the application it follows. A
  change to any of them is a new package: a new audit, a new yes. `begin` and `check` name
  what changed. `audit` refuses a code that no longer matches, so a verdict on an older
  version is never recorded for the new one.
- The send log keeps schema 1. New fields are only added: `audit` and `no_go_codes` at
  the top; `package`, `sources` and `no_go_at` in `approval`; `via`, `code` and
  `approval_withdrawn` in a hand-off's history entry. 2.15 reads and settles such a log.
  2.15 refuses to send a package that 2.16 approved, and 2.16 one that 2.15 approved. New
  tests run 2.15's `outbox.py` from the git history (the CI now fetches the whole history
  and fails without it); they are skipped in a ZIP copy.
- Codex's review of the first 2.16 preview, all fixed with tests: a NO-GO is kept per code
  (`no_go_codes`), so going back to a refused text does not lift it; a NO-GO after the
  user's yes needs a new yes (`no_go_at` in `approval`); the commands read the package and
  its sources again just before they write, so a file saved meanwhile is caught. A record
  that the commands did not write stops them: an audit record with a field missing, a
  time not in the form `audit` writes, a snapshot that does not match its code, or no
  object; a time of the yes that is no full time. While `approval` holds `no_go_at`,
  whatever its value, `begin` needs a new yes. The log is local, so these checks find
  damage, not who wrote a verdict. An unreadable source, a
  `kit.json` without a version and an unreadable or missing file of the application a
  follow-up follows give no code; a folder named only `_followup` ends in a refusal, not
  a traceback.

## 2.15.0 - 2026-12-17

**AI Career Kit** (formerly Claude Career Kit): the kit now works with OpenAI Codex as a
preview, besides Claude Code. The repository, its address and the update commands stay the
same. Nothing in `career/` changes.

- `AGENTS.md` (new) holds the rules every agent follows: language, privacy, truth, the
  user's yes, the tracker, which skill does what, and the capabilities the skills need with
  a fallback for each. `CLAUDE.md` imports it and maps the capabilities to Claude Code's own
  tools.
- `.agents/skills/` (new): one short generated entry point per skill, where Codex looks for
  skills. It sends the agent to the full text in `.claude/skills/`, so each skill is still
  written once. Every skill ends with the line `End of <skill>.`, so an agent can tell that
  it read the whole text.
- The skills name what they need - the user's browser, an independent reviewer, a
  notification, a terminal that can ask for macOS permissions - instead of one agent's
  tools. The audit before a send asks for a reviewer that gets none of the conversation's
  history; no reviewer, no send.
- Codex in this preview prepares packages and hands them to you; it does not send.
- `career-apply`: a hand-off (channel `manual`, or a package the user sends by hand) runs
  no `approve` and no `begin`: the user's yes to hand it over never allows a send, and a
  package another conversation approved keeps its status. Indeed's default hand-off too;
  without a reviewer the user hears that the package was not audited; a package in
  `sending` is handed over only while the final button was certainly not pressed,
  otherwise it is `unconfirmed`. The calendar steps moved to
  `career-apply/references/calendar.md`; `--open` only where the agent may open files.
- `career-kit-share`: the export writes `AGENTS.md` and the entry points in `.agents/skills`
  (the only folder allowed), and stops before writing anything when an entry-point folder
  was not made by the kit (for example a copy from Codex's `/import`), when an `AGENTS.md`
  or `CLAUDE.md` in the target is not a version the kit shipped, or when a path it writes is
  in the way (a file where it needs a folder, a folder where it writes a file, a symlink).
  For a skill dropped from the kit only its unchanged generated entry point is removed
  (with a `.DS_Store` or `Thumbs.db` next to it); every other file in that folder stays,
  whatever its name, and a folder named like a kit skill in another case, or whose entry
  point names another skill (a renamed copy), is left alone. `--to-dir` writes every file
  first, each through a temporary file next to it, and removes what the kit no longer
  ships after that, so a write the disk refuses leaves every file whole and a copy that
  the same export, run again, completes - also a first export into a new folder, which
  gets `kit.json` first, and a new entry point, whose folder goes with a refused file. The
  kit's rules are merged into an existing `.gitignore` the same way, so a refused write no
  longer cuts the file and loses the user's own rules (an old flaw). A folder where the zip
  should go is reported without a traceback. `--entry-points` writes the entry points into the project itself;
  `--check` reports what is missing, out of date or retired.
- `outbox.py`, `tracker.py`, `history.py`: a send log whose `schema` is not 1 (a later kit's,
  or anything else) is refused and left as it is.
- Tests: the entry points, `AGENTS.md` and `CLAUDE.md`, the wording of the skills, the export
  of the entry points, a newer send log, and a zip unpacked into an empty folder that passes
  the contract tests on its own.
- Before you update: see "Updating from 2.14 or older to 2.15" in the README.

## 2.14.1 - 2026-12-17

- `career-apply`: a file listed twice in `extra_attachments`, the second time in another
  case (`Portfolio.pdf`, `PORTFOLIO.PDF`), is now refused as listed twice on every system.
  On Linux, where file names are case-sensitive, the refusal said the second file was not
  in the folder, and one test failed there.

## 2.14.0 - 2026-12-16

- `career-interview-notes` records a call only if the other side agrees. You tell them at
  the start that the call is recorded for your own notes, and Claude asks you to confirm
  their yes before it starts the recorder, never earlier. Without a yes nothing is
  recorded, and the notes are written from your remarks and from memory; if someone objects
  later in the call, the recording stops. The README says so where it presents the skill.
- `career-apply`: a follow-up or a thank-you note can carry a file besides the resume when
  you ask for it - a portfolio or a work sample, PDF or DOCX, listed in `extra_attachments`
  and shown at the yes like everything else (until now the guard took one file, the
  resume). `outbox.py` refuses such a file in an application itself and with a form
  channel, and refuses a private note or the resume itself. It checks the file's words and
  what goes out with it unseen - properties, the XMP of its pictures, comments and their
  authors, tracked changes, field codes, picture descriptions, bookmarks, the old
  properties a PDF keeps after an update - and its link targets against `forbid.json` (what
  the programs that made the file write about themselves does not count), and
  refuses a local path in its properties or links, an e-mail address in its properties or
  comments, and a file embedded in it. `CLAUDE.md` allows the files you approved to leave
  `career/`, not only the resume.
- `outbox.py` also reads the footnotes, endnotes and comments of a DOCX resume, and refuses
  a damaged one with a message instead of stopping with an error.
- Tests: 62 for the extra files, with DOCX and PDF files written by the standard library.

## 2.13.0 - 2026-12-15

- Search regions: `career-setup` asks which countries or regions to search in, most
  important first, and writes the list into `career/candidate.md` ("Search regions"). The
  default, shown and changeable, is Ukraine, USA, Europe, UK and Ireland, Canada and
  Australia, Japan and China; your own country can go first, "Worldwide remote" can be an
  entry, and "only Europe" or "USA first" changes the list later.
- `career-job-hunt` searches region by region. A new reference (regions.md in its
  references folder) says which sources each region uses - its LinkedIn location, Indeed
  country site, the country filters of the remote boards - and names the public job boards
  of each region that answered plain requests in December 2026 (about forty, from Sweden's
  JobTech API and Jobindex to Built In, Job Bank, CareerOne, Japan Dev and eChinacities),
  with the boards that block plain requests or forbid them in robots.txt, so that no run
  tries them. Eligibility is judged per region (the national-board rule now holds for any
  region; a posting's region is read on the posting, never from the board), and every
  report has a Region column and per-region counts in the run notes.
- Budget: a search you start covers every region with a share of the result pages; a
  scheduled run takes two or three regions in turn with the full budget and the next one
  continues down the list, reading where it stopped from the previous report's second
  line. The caps per run are unchanged. A `candidate.md` from an earlier version has no
  list yet: a conversation asks for it once, a scheduled run uses the default and says so.
- Tests: the new field is checked against the pulse script's reading of `candidate.md`,
  and the default list is spelled the same in every file that names it.

## 2.12.0 - 2026-12-15

- A hook that ships with the kit (`.claude/settings.json`, script
  `career-kit-share/scripts/kit_freshness.py`) tells Claude when a skill's text changed
  on disk after the open session loaded it - after `git pull` or an unzip over the kit -
  so that Claude re-reads the skill instead of following the old copy. It runs on every
  prompt, after a compaction and on resume, prints nothing when nothing changed, never
  blocks a prompt, and reads only skill names and timestamps from the session transcript.
  It judges by file dates and by content, so an unzip that keeps the archive's dates is
  noticed too, unless it happens in the very turn that invoked the skill. On Windows it
  needs Git Bash, which comes with Git for Windows.
- README: start a new session after an update.

## 2.11.1 - 2026-12-13

- Tests: the export test for a folder that holds only `.git` also passes on Windows (it
  wrote its own sample file with Windows line ends and then compared the bytes).

## 2.11.0 - 2026-12-13

- New skill `career-interview-notes`: records a real interview call on a Mac as two
  tracks (your microphone, the other side), transcribes it on your machine with
  whisper.cpp and writes the notes afterwards - the questions, your answers with an
  honest mark, facts about the process, a comparison with the posting, what to learn -
  plus a history and a question bank across interviews. No hints during the call.
- Tests: the scripts now have a test suite (`.claude/skills/career-kit-share/tests`,
  standard library only, made-up data), set up to run on GitHub on Linux, macOS and
  Windows with Python 3.10 and 3.13 for every push; `.gitattributes` keeps LF line ends.
- Indeed: its terms (Site Rules, September 2026) forbid AI agents on the site. The search
  uses Indeed's own connector once you connect it and reads the site only when you choose
  that; an Indeed application is handed to you to submit, as on DOU.
- Export: the leak check also finds handles, terms written with `%20` or escaped in JSON,
  and phone numbers without the country code. It stops on a line under "Export check
  terms" that is not a list item (write it as `- term`), a UTF-16 file, an unreadable
  `.gitignore` in the target folder and an incomplete `kit.json`. A number in an employer's
  name stays in the term ("Web 2.0", "24/7"), and a name that is checked only with its
  number ("Proseware 365") is named in the report.
- `career-job-hunt`: pulse and board-list runs also read BambooHR, Rippling and Pinpoint.
- `career-job-hunt`: a title word with a dot in it ("Vue.js") no longer cuts the list short, a
  title word that starts with a dot also matches inside a longer name, and skip lists without a
  full stop now work.
- `career-job-hunt`: a double space in a watch-list name no longer fails every pulse, and a Pulse
  or watch-list line that wraps onto the next line is read whole.
- `career-job-hunt`: a source that answers very slowly no longer holds up the pulse.
- `career-resume-tailor`: hidden text and files over 2.5 MB fail the check.
- `career-resume-tailor`: the check warns over 2 MB and about letter-spaced words.
- `career-resume-tailor`: a certificate date marked "(unconfirmed)" fails the check.
- `career-resume-tailor`: a forbidden name is found next to "_" or split over two lines.
- `career-resume-tailor`: a link with an accented letter no longer stops the check.
- `career-resume-tailor`: dates with month names in any language get a plain hyphen.
- `career-resume-tailor`: a forbidden name is also found without its accents, without its
  legal form ("Acme" for "Acme GmbH") and written as one word in a link or an address.
- `career-resume-tailor`: a translated job can no longer print other years than the master
  resume, or a job the master marks "(unconfirmed)".
- `career-apply`: `tracker.py stats` shows how applications fared per channel and source.
- `career-apply`: the current-employer check knows more spellings and mail domains.
- `career-apply`: a job dated "2017-21" no longer counts as the current employer; one whose
  end date is still ahead ("Jan 2025 - Jun 2028", a contract) does.
- `career-apply`: jobs at hidden employers ("Stealth Mode") are not mixed up by title; the same
  title at a hidden employer gets a note that asks you whether it is the same job.
- `career-apply`: your yes to a package counts 24 hours of real time, also when the computer's
  time zone changes in between; an approved package you decide not to send can be closed as failed.
- `career-apply`: an Indeed or DOU application handed to you gets no follow-up offers (it went
  through the board's form, there is no thread to write in).
- `career-apply`: "apply to B2" finds the row in a board-list report.
- `career-profile-review`: paste blocks need a limit; an emoji counts as two characters.

## 2.10.0 - 2026-12-09

- The prep file is named after the company and the role (`<Company>_<Role>_prep.md`,
  one file per language on request).

## 2.9.0 - 2026-12-08

- `career-apply` offers to put an interview date in your calendar: the employer's own
  invitation first, otherwise a standard `.ics` file with a reminder that morning.

## 2.8.0 - 2026-12-07

- Board-list runs: a daily browser-free search over a long list of company job boards.
- More sources for the pulse: Himalayas, freehire, public Telegram channels,
  SmartRecruiters, Teamtailor, Breezy and Comeet boards.

## 2.7.1 - 2026-12-07

- Company names written as glued board slugs are matched ("northwindlabs" is "Northwind Labs").

## 2.7.0 - 2026-12-03

- Watch list of company job boards, read through their public APIs in every search.
- Pulse: an hourly check of RSS feeds and the watch list without a browser.
- Fast lane in `career-apply` for fresh strong matches.

## 2.6.0 - 2026-12-03

- Follow-ups for applications without an answer, and closing them after 45 days.
- Echo check: phrases of 5+ words copied from the posting are reported.
- Date ranges are printed with a plain hyphen, which every ATS import splits.

## 2.5.0 - 2026-12-02

- The scheduled search can run several times a day, with per-site run limits and pauses.

## 2.4.0 - 2026-11-30

- The job search also reads the posts of your LinkedIn connections.

## 2.3.0 - 2026-11-30

- The search knows where you applied and what you turned down, on any board.

## 2.2.0 - 2026-11-30

- One local tracker of vacancies, applications and their progress.
- An independent audit before every send.

## 2.1.0 - 2.1.3 - 2026-11-30

- All skills got the `career-` prefix.
- New skill `career-apply`: prepares, shows and, after your yes, sends an application.
- 2.1.1: LinkedIn's new Open to Work form; every saved text is read back.
- 2.1.2: README wording; Djinni as a channel.
- 2.1.3: proofreading fixes in skills and scripts.

## 1.2.0 - 2026-11-16

- Fixes from a three-pass review.

## 1.1.0 - 2026-11-16

- First public version: setup, profile upgrade, resume tailoring, job search, profile
  review for another person, and the export with its leak check.

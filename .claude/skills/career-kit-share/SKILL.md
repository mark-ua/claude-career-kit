---
name: career-kit-share
description: Prepare a clean, shareable copy of the career skills kit (career-setup, career-profile-upgrade, career-resume-tailor, career-job-hunt, career-apply, career-profile-review, career-interview-notes) - as a zip for colleagues or friends, or written into a folder such as a git checkout for publishing - with the owner's personal data left out and a leak check run first. Use whenever the user asks to share, export, copy, package or publish the career/job-search skills - "prepare a copy of the kit for a colleague", "export the career kit", "update the GitHub copy of the kit" - in any language.
---

# Share the career kit

The kit is built so that the skills hold **no personal data**: everything about the
owner lives in `career/`. Sharing is a copy of the skills plus the kit's root files
(README, CHANGELOG, AGENTS.md, CLAUDE.md, LICENSE, .gitignore, the tests workflow for
GitHub) and a generated entry point per skill in `.agents/skills/` for Codex and other
agents, after two checks that nothing personal slipped into a skill file:

- the **script** catches known identifiers (name, e-mail, phone, handles, profile
  URLs and personal domains, employers, schools, the names of people reviewed with
  `career-profile-review`, and the "Export check terms" list in `career/candidate.md`);
- a **read-through** catches what no word list can: a personal fact rewritten as an
  "example" (a preference, a situation, a gap that is recognisably the owner's).

Both are needed. A clean script run alone is not proof that the kit is safe to send -
say so if the read-through was skipped.

Talk to the user in the language they write in (English when it is unclear). The kit
itself is written in English.

## Steps

0. **Before publishing a changed kit, run its tests** from the project root (they use
   made-up data only and never read `career/`):

   ```bash
   python3 -B -m unittest discover -s .claude/skills/career-kit-share/tests
   ```

   With the kit's venv interpreter (`career/.venv/bin/python`, on Windows
   `career/.venv/Scripts/python.exe`) the tests that build PDFs run too; with a plain
   `python3` they are skipped. A failure is fixed before the export, not after. A copy for
   a friend from an unchanged kit does not need this step.

1. Run the export script from the project root:

   ```bash
   python3 .claude/skills/career-kit-share/scripts/export_kit.py
   ```

   On Windows use `py -3` in place of `python3`. Options:
   - `--out <path.zip>` (default `dist/career-kit_<YYYY-MM-DD>.zip`)
   - `--to-dir <folder>` - write the clean kit into a folder (for example a git
     checkout) instead of a zip. The folder must be new, empty (a `.git` folder alone
     is fine) or hold an earlier copy of the kit. The kit's own skill folders and
     root files are replaced, the kit's rules are added to `.gitignore`, and
     everything else - `.git`, other skills, `career/` - is left alone. If the disk
     refuses a file halfway, every file in the folder is still whole: fix the cause and
     run the same export again. Add `--out` to get a zip as well.
   - `--project <root>` (default: current directory)
   - `--extra-term '<text>'` (repeatable) - extra terms for this run. The names of
     people reviewed with `career-profile-review` are taken from `career/reviews/`
     automatically; use this for anyone else.
   - `--allow '<term>'` (repeatable) - skip one term, see step 2; `--allow phone` turns
     the phone-number check off
   - `--allow-empty-terms` - only when `career/` holds no personal data yet
   - `--mark-reviewed` - record the export as read through, see step 3
   - `--show-terms` - list the private terms that were checked. The list is personal
     data: do not paste it anywhere.
   - `--entry-points` - write only the entry points in `.agents/skills/` into this project
     (for an agent that reads them here); `--entry-points --check` reports the ones that
     are missing, out of date or retired. An entry-point folder the kit did not make, and an
     `AGENTS.md` or `CLAUDE.md` it never shipped, stop the export before anything is written.

   The script blocks the export and writes nothing when it finds a private term in a
   file's text or in a file name, a file of an unknown type, a file named like a copy that a program made
   (`notes copy.md`, `notes 2.md`), a file that is not
   UTF-8 (UTF-16 included), a `.json` file that is not valid JSON, a symlink, a
   `career/` folder that is set up only halfway (a missing file or no "Export check
   terms" section), a line under "Export check terms" that is not a list item, a second section of that name, an
   incomplete `kit.json`, a `.gitignore` in the `--to-dir` folder that cannot be read
   as UTF-8, or no private terms to check against. Caches, backups and everything whose
   name starts with a dot are left out and listed after `not shipped (junk)`. Lines of "Export
   check terms" that the report names by number hold two terms or a note in another form:
   rewrite them as `- term  # note`, one term per line.

2. **If the export is blocked**, do not work around it.
   - Leak hit: open the file, replace the personal detail with a neutral example (or
     move the fact into `career/`), rerun.
   - Unknown file type: remove the file from the skill folder if it does not belong
     to the kit. Only a file that is a real part of the kit (for example a font) may
     be added to `kit.json` → `binary_files`, after opening it and confirming it
     carries no personal data.
   - A `STOP` or `error:` line names what to fix: a line under "Export check terms"
     becomes `- term` in `career/candidate.md` (write protocol of `career-setup`), the
     target folder's `.gitignore` is saved as UTF-8, a JSON file or `kit.json` is
     repaired. The check itself is never removed or weakened.
   - False positive (a common word that equals a private term, or a phrase the script
     took from an employer's name before its number: "Design Studio" from "Design Studio
     5"; or one word of a listed name, "Sons" of "Contoso and Sons"): tell the user which
     term matched and where, and rerun with `--allow '<term>'` only on their say-so.
     Never allow a person's name or e-mail, with one exception: a part of the owner's name
     that is an ordinary word too (Page, Long, Green), or a first name that the kit's own
     examples use (Alex or Michael), when every place shown is that word in the kit's own
     text and none is the person. An employer, school or client may be allowed
     only when its name is a word the kit itself needs (an employer called "LinkedIn",
     say); the GitHub handle a kit is published under may stay in the README and LICENSE. The site of a profile link is a term too: the domain of a public
     service that only hosts the owner's page (a job board the kit names, say) may be
     allowed, the owner's own domain never. `--allow` covers every file: the script
     prints where the term was found, so make sure that these are the only places.
   - Phone hit (`[phone number]` with the last four digits of the owner's number): the
     check joins all the digits of a file, so unrelated numbers can form it. Find those
     digits in the file; when they are not the owner's number, rerun with `--allow phone`
     only on the user's say-so. That turns the phone check off for the whole run: read
     every place it then lists as allowed, and never use it for the real number.

3. **Read-through.** The script lists the files changed since the last read-through
   (the first time it says that every file is new). Read each of them, tests included, and
   compare the examples and wording with `career/candidate.md`: no example may mirror the
   owner's profession, situation, preferences, exclusions, gaps, stack or employers - or the
   details of anyone whose profile was reviewed. Rewrite anything that does and rerun the
   script. When the read-through is done, rerun once with `--mark-reviewed` so that
   the next export lists only what changes after this point - never for files nobody
   read. Report to the user that this was done and what, if anything, was changed.

4. **Report** the zip path or folder, the skills included with the kit version, and
   what is *not* included (`career/` - personal data, resumes, applications, search
   history, interview recordings, profile reviews, the story bank and the contacts file). Remind the user that the recipient
   needs an AI agent - Claude Code, or OpenAI Codex as a preview - a browser connection for
   the browser skills (README, "Requirements"), and Python 3.10+; optional: Indeed's connector, and for `career-interview-notes`
   a Mac with macOS 14.2+, whisper.cpp and a model (README, "Requirements"). After a
   `not checked on its own` line, an employer's name before its number ("Proseware" of
   "Proseware 365") is checked only with the number: ask whether the employer is also
   called by that name alone, and if so add it under "Export check terms" in
   `career/candidate.md` (write protocol of `career-setup`) and rerun.

5. Do not send the zip anywhere yourself (e-mail, chat, upload), and do not commit,
   push or publish the folder, unless the user asks for that step and names where it
   goes. For a public repository, also check the commit author name and e-mail
   (`git config user.name` / `user.email`) before the first push: both become public
   with the commits. GitHub's `<id>+<login>@users.noreply.github.com` address keeps
   a work or personal e-mail out of them.

## When a new skill is added to the kit

Add its folder name to `kit.json` and bump `version`. Keep personal examples out of
skill files - use neutral ones from a different profession than the owner's.

Every new version gets an entry at the top of `assets/CHANGELOG.md` (the export puts the
file at the kit's root), and a script that changes gets its tests in `tests/` changed with
it. `assets/tests.yml` runs the tests on GitHub for every push (the export puts it at
`.github/workflows/tests.yml`).

## What the recipient does

Unzip the file into a folder of its own (with the `unzip` command:
`unzip <file>.zip -d career-kit`) or clone the repository, open **the folder that
contains `README.md`** in Claude Code or Codex, and say "set up the career kit for me"
in any language. The README inside explains the rest.

End of career-kit-share.

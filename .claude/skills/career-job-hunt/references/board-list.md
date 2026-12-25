# Board-list run

`career-job-hunt` sends here from "Board-list run" in `SKILL.md`, before the first step of
such a run. The steps of a full run and of the pulse that this text names are those of
`SKILL.md` ("Workflow", "Pulse"); the budget, the history script and the rules for an
unattended run ("Scheduled run") hold here as there.

A list of employers worth watching can be far longer than the hourly watch list should
carry - for example every company of a region that has a public job board
(`references/sources.md`, "Finding more company boards", says where such lists come from).
When `candidate.md` has an entry for such a list (the boards file, the remote boards,
the report prefix, a letter for its row numbers - `B` by default, another one for each
further list - and how often), a board-list run reads it, usually once a day as a
scheduled task. Like the pulse it needs no browser and no account.

```bash
<py> .claude/skills/career-job-hunt/scripts/pulse.py --boards <boards file> --no-feeds --no-state --cards <scratch folder>/board-cards.json
```

The boards file is a JSON list of `{"name", "system", "slug"}` - the fields of a watch-list
line, plus an optional `"company"`: the employer's name as it writes it, which the cards carry
instead of the short `name`, so that `history.py` matches them with earlier rows - or `{"title_words": [...], "skip_words": [...], "boards": [...]}`; without its own
title words the watch list's apply. The script reads Ashby, Lever, Greenhouse, Workable,
Recruitee, Personio, HiBob, Screenloop, SmartRecruiters, Teamtailor, Breezy, Comeet, BambooHR,
Rippling and Pinpoint boards (endpoints in `references/sources.md`, "Watch list"); a board of
another system (Workday, for example) is named once in a `note:` line and left out - read it by
hand or drop it from the file. A board-list run:

1. Run the script, then read the remote boards that the entry names (`references/sources.md`,
   "Remote boards"): one plain request per board and query, newest first, postings since the
   previous report with the same prefix (at most 3 days), titles matching the title words.
   Put those cards through `history.py match` too. "HISTORY FAILED": as in the pulse, step 2.
2. Pre-filter on the card: a job tied to a country, city or office where the candidate cannot
   work (on-site, hybrid, "Remote - United States") is recorded `excluded: location <where>`
   without reading. The first run on a new list sees every open job of every board, and most
   go this way; later runs see only what is new.
3. The rest: steps 3-6 of a full run (read, filter, score, vacancy files, `seen.json`), then
   `tracker.py sync`. About 25 descriptions per run; more are `unread: budget` and the next
   board-list run reads them first. Eligibility is read on the posting, as for the watch list.
4. Report: `career/job-search/<prefix>-<YYYY-MM-DD>.md` with the sections of a full report;
   the second line starts with "Scheduled run" and says how many boards were read, open jobs,
   matching titles and new cards. Row numbers carry the entry's letter (`B1`, `B2`, ...), so
   that they never clash with a full report or the pulse. A board that failed goes into the
   run notes with its error; a slug that fails on three runs in a row is named as a candidate
   for removal from the boards file (the user decides).
5. Notify as the pulse does (step 6), with the row's own number.
6. Never a browser, a sign-in, an application, a message or any other send.

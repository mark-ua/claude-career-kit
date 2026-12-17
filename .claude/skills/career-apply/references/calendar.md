# An interview date in the user's calendar

`career-apply`, stage 7 ("An answer", point 5) sends here. A request to add the date is not
the yes: show the event first. Unattended runs only note the date.

- Ask first whether it is already there: Gmail and Outlook often add invitations by
  themselves, and a second event is a duplicate. The employer's invitation comes next (it
  keeps the meeting link and later changes): after the yes the agent may press only the mail
  program's own "Add to calendar" control. An attached `.ics`, a link in the text and
  "Yes / Maybe / No" (a reply to the organizer) are the user's to press; the user then
  sets the morning reminder on that event. An invitation from a domain that is neither
  the company's nor a calendar or scheduling service, or one that asks to install
  software, is reported (Ground rules, "Recipient"); the user decides. The kit's own
  event: only with no invitation, or when the user wants it.
- Time and zone as the invitation gives them; an abbreviation (EST, CET) means its city's
  zone - if it does not fit the season, ask. The user's zone is the IANA zone of the city
  in `candidate.md` ("Location / time zone"), never a stored `UTC+n`; with no zone in the
  invitation use it and say so.
- Run `calendar_event.py` on the application's folder (no folder: `career/applications/`)
  without `--open` (`SKILL.md`, "Scripts") and show what it prints, with the title (in the
  user's language, like "Interview: <role> at <company>"), the length (60 minutes unless
  stated), the reminder (09:00 unless the user wants another time), the location and the
  description. Only what the user approves goes in; a meeting link only if the user
  asks for it, never passwords or codes. Suggest a personal calendar, not the current
  employer's, or a neutral title.
- After the yes run it again with `--open` (same file, same UID) when the agent's shell may
  open a file with the user's default app; where it may not (Codex's sandbox: AGENTS.md,
  CALENDAR_APP), give the user the file's path to open instead. Calendar on macOS or
  Outlook on Windows shows the event to add; with no app for `.ics` the script or
  Windows says so. Google Calendar: the user imports the file (Settings → Import &
  export) or uses the mail's button; it may use its own default notification. On macOS
  an agent with CALENDAR_APP (AGENTS.md) may instead type the approved fields into
  Calendar, only if the user granted Calendar, with no invitees.
- In `progress.md` (no folder: the row): the date, time and how it was added (invitation,
  kit file, by the user, not added); Next step and Due: the interview and its date. A
  moved interview gets a new file; for a moved or cancelled one the user deletes the old
  event.

## `calendar_event.py`

It needs only the standard library. `--tz` and `--user-tz` take an IANA zone
(`Europe/Lisbon`) or the offset an invitation gives (`+01:00`, `UTC-05:00`; it ignores
daylight saving); abbreviations, a start in the past and a time that a clock change skips or
repeats are refused. Optional: `--minutes` (60), `--description`, `--location`,
`--remind-before <minutes>`. Put the texts in single quotes (bash and PowerShell) so that
`$` stays as it is, and check the title, location and description it prints. On Windows
IANA zones need `tzdata`, which the kit's requirements install into its venv; without it
ask before installing it (`<py> -m pip install tzdata`), or pass the offset of that day.

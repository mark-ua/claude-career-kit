# Interview notes - what to write and where

Everything here is built from the transcript and from what the user says. Nothing is
invented: a question that was not asked, an answer that was not given or a fact the
company did not state does not appear. Where the transcript is unclear (whisper misheard a
term, two people talked at once), write what is audible and mark it `(?)`.

## Contents
- Files
- interview-notes-<date>.md
- career/interviews/history.md
- career/interviews/questions.md
- Honesty rules

## Files

| File | Content |
|---|---|
| `<application folder>/interviews/<YYYY-MM-DD>-<stage>/` | the recording: `mic.wav`, `system.wav`, `meta.json`, `recorder.log`, then `transcript.md`, `transcript.json`, `whisper/` |
| `<application folder>/interview-notes-<YYYY-MM-DD>.md` | the notes for this interview (below); a second interview on the same day gets `-2` |
| `<application folder>/progress.md` | one entry: date, stage, who, the next step and its date, and every pay figure that was said, into the pay log (career-apply, Track; `outcomes.md`, "Pay") |
| `career/applications/tracker.md` | the row: Status `interview`, Progress, Next step, Due (career-apply, Track) |
| `career/interviews/history.md` | one row per interview, all companies |
| `career/interviews/questions.md` | the question bank across interviews, with the patterns on top |

`<stage>` is a short slug: `recruiter`, `technical`, `practical`, `manager`, `final`,
`test-task-review`, or another lowercase word that fits. With no application folder,
`career/interviews/<YYYY-MM-DD>-<company>/` takes its place for the recording and the notes
(SKILL.md, "Start"; no `progress.md` then, only the tracker row), and the history links to
the notes there.

Notes and the history are written in the user's language (`AGENTS.md`, Language).
Questions are quoted in the language they were asked in; a translation may follow in
brackets when the two languages differ.

## interview-notes-<date>.md

```markdown
# <Company> - <Role>: <stage>, <YYYY-MM-DD>

<HH:MM>-<HH:MM> (<zone>) · <length> min · <Zoom / Teams / Meet / phone> · language: <...>
Interviewers: <name, role> (as introduced in the call or as the user says; "(?)" when unsure)
Recording: interviews/<folder>/transcript.md, the one that these notes follow (or: none - not recorded, notes from memory)
Consent: <who agreed to the recording, and when>, as the user said

## How it went
- [00:00] intro, who is who
- [03:10] questions about the resume: the two latest jobs, why the move
- [12:40] technical block: ...
- [41:00] practical task: ...
- [71:00] my questions
- [84:00] next steps: <what they said>
(5-10 lines with timestamps; this is the flow, not the content)

## Questions
Numbered, in the order asked, each with the timestamp and a tag:
`[knowledge]` `[practical]` `[behavioral]` `[resume]` `[motivation]` `[logistics]`.
A follow-up question is indented under its parent.

1. [03:10] [resume] "Tell me about your last project and your role in it."
   1a. [05:02] [resume] "Which part of it was yours alone?"
2. [12:40] [knowledge] "How do you decide which metric shows that a redesign worked?"
...

## My answers, in short
For every question: 1-2 lines of what the user actually said, then a mark - ✅ clear and
correct, 🟡 partial, unclear, too long or without a concrete example, ❌ wrong, did not know,
or contradicted the resume. The mark is an honest reading of the transcript, not of what the
user knows. Quote a phrase from the transcript when it is the point ("I said 'sign-ups went
up' but gave no number").

1. ✅ Described the <X> redesign: my part, the team of N, the result in numbers.
2. 🟡 Named two metrics, gave no baseline; the interviewer asked twice how it was measured.
...

## Facts about the process and the company
Only what was said in the call: next steps and their dates, who writes to whom, format of
the next stage, team size, product, stack, salary or contract words, location and office
rules. No meeting links, codes or passwords.

## My questions and their answers
- "<my question>" - <their answer in a line>

## Against the vacancy
A table from `fit-analysis.md` (or `vacancy.md` when there is no analysis):

| Requirement (their words) | Asked? | Questions | How it went |
|---|---|---|---|
| Experience with design systems | yes | 2, 2a, 5 | 🟡 |
| Clear spoken English | the whole call | - | ✅ |
| Experience with X | no | - | - |

Then two lists:
- **Asked but not in the posting**: ... (these show what the team cares about)
- **In the posting but not asked**: ... (may come at the next stage)

## What to learn and rehearse
3-7 items, each one concrete and tied to a question number: a topic to learn (point to the
prep file's "Learn" section when it is already there), an answer to make shorter or more
concrete, a story to prepare or to repair (it goes to the story bank, career-setup, when
the user agrees). Items for the next stage of this company go into the prep
file as well when the user agrees: `<Company>_<Role>_prep.md`, every language version
`<Company>_<Role>_prep.<lang>.md` alike (career-resume-tailor keeps them the same), or `prep.md`
in an older pack.

## To do
- thank-you note (offer, career-apply Track) - to <name>
- next stage: <date> - calendar (career-apply Track, step 5)
- tracker and progress.md updated: <yes / what is left>
```

## career/interviews/history.md

```markdown
# Interviews

| Date | Company | Role | Stage | Length | Questions | Main topics | Outcome | Notes |
|---|---|---|---|---|---|---|---|---|
| 2026-01-15 | <Company> | <Role> | technical | 85 min | 23 | user research, design systems, metrics, a redesign case | waiting / next stage <date> / rejected / offer | [notes](../applications/<folder>/interview-notes-2026-01-15.md) |
```

One row per interview, newest first. Outcome follows the tracker row (career-apply,
Track): bring it up to date each time this file is written or read for an answer. Create
the file with the header on the first interview.

## career/interviews/questions.md

The bank of real questions across all interviews, for seeing what interviewers want.

```markdown
# Interview questions - all companies

## Patterns (updated <date>, after N interviews)
- Asked in every interview so far: ...
- Topics by frequency: <topic> (N), <topic> (N), ...
- Recurring weak spots (🟡/❌ twice or more): ...
- Asked but rarely in postings: ...
- Lessons after a no (kept when this section is rewritten): <date, company: one change>

## By topic

### <Topic, e.g. Metrics and research>
- "How do you decide which metric shows that a redesign worked?" - <Company> technical 2026-01-15 (🟡); <Company 2> recruiter 2026-02-02 (✅)
- ...

### <Topic>
...
```

Rules:
- One line per distinct question. A question asked again elsewhere in other words joins the
  existing line as another source, keeping the first wording; add the new wording in
  brackets when it adds something.
- Each source: company, stage, date, and the mark from the notes.
- Topics follow what the interviews cover: the fields of the candidate's own profession
  (for a product designer: research, interaction design, design systems, metrics, tools)
  and the ones every interview has - process, leadership, behavioral, motivation, resume,
  logistics, salary, practical tasks. Add a topic when none fits.
- "Patterns" is rewritten after each interview from the whole file: counts, what is always
  asked, where the marks are weak twice or more. The line "Lessons after a no" stays as it is
  (`career-apply`, `outcomes.md`, "A no", writes it). The patterns are the answer to "what do they want at
  interviews, and how does it match the postings".

## Honesty rules

- The marks are for the user's own eyes and should be useful, not kind: a vague answer is
  🟡 even if the interviewer nodded.
- Do not guess the interviewer's opinion or the outcome from tone; write what was said.
- The transcript is the source; the user's memory adds to it ("she also asked about X in
  the chat") and is marked "(from memory)". Notes of a call without a recording are from
  memory throughout: a mark there is the user's own view and is written "(own view)".
- Candidate facts for any rehearsal text come from `career/candidate.md` and
  `career/master-resume.json`, as in `career-resume-tailor`.

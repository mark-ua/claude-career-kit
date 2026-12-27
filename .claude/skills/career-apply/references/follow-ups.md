# Messages on top of an application

`career-apply`, stage 7 ("Track") sends here before a message is drafted for an application that
is already out: a follow-up, a reply in a conversation, a thank-you note, an extra line the
user wants to add. Each one is a package of its own - a folder `<folder>_followup`, the same
`vacancy.key`, `repeat_reason`, `outbox.py check`, the audit and yes 2 - as `SKILL.md` says
there. This file says what goes into that folder and what the message says. Stage numbers
are those of `SKILL.md`; how each channel carries the message: `references/channels.md`.

In the folder of such a message:

- `vacancy.md`, `keywords.json` and `resume.json` are copied from the application;
  `forbid.json` is written again from today's `candidate.md` (career-resume-tailor step 4);
- the LinkedIn link is checked as for a new pack
  (`.claude/skills/career-resume-tailor/references/resume-rules.md`): when the link may not
  stay, the copy of `resume.json` in this folder and the signature of the message go
  without it. The pack that is already out is not changed;
- the resume PDF is built again with `build_resume.py`. If the checker says a job, an
  education entry or a certificate does not match the master resume (the master changed
  since, for example a job that ended, or the older pack was checked less strictly),
  change only the fields it names, copied from the master - nothing else
  - and say in the package that the attached resume differs from the one sent in that point;
- an e-mail carries the resume again; a LinkedIn message may go without it - a package with
  channel `linkedin-message` only. A package with channel `manual` always lists the resume,
  also when its text is meant for a LinkedIn conversation: the user says whether they
  attached it. A text that the user only wants to read in the chat is no package: it has no
  code, and no hand-off is recorded for it;
- a file the user asks to add (a portfolio, a work sample) is copied into the folder and listed
  in `extra_attachments`: PDF or DOCX, never a private note or the resume again; `check` reads
  its words, properties and links (`references/channels.md`, "Extra files");
- an application sent without the kit has no folder to copy from: the message gets a new
  folder `<date>_<company>_<role>_followup` with the vacancy's seen.json key; ask the user
  which resume went out; if they do not know, the message goes without a file where the
  channel allows it, or with the general resume (`career/resume/`, copied in, with the
  same check of its link) after the user agrees.

**The follow-up itself**, in the language of the application, to the same recipient:
60-120 words - the role by name; one concrete point taken from the resume or letter that
was sent (nothing new: no skill, number or fact that was not in that package); one polite
question about the next step or the timeline. No "just checking in", no pressure, no
complaint about the silence. Channels: Gmail answers the first e-mail in its thread
(`references/channels.md`, "Follow-up by e-mail"); LinkedIn writes in the same
conversation and counts toward the LinkedIn limits; Djinni has a chat with the employer
after an application - the user pastes the text there (channel `manual`, hand-off; the
package still lists the resume file, and the user says whether they attached it).
A follow-up that the user wrote and sent by themselves needs no package; how its date is
recorded: `SKILL.md`, "Recording a send or an answer that the kit did not see".

**Thank-you note.** When a row becomes `interview` (or the user tells about an interview
that took place), offer a short thank-you note to the interviewer for the same or the next
day: 60-120 words, one thing from the conversation as the user told it, one line of
continued interest, nothing claimed that was not in the package or said in the interview,
and no question about the timeline. By default the user sends it; if the kit is to send
it, it is a message on top of the application (above), addressed to the interviewer the
user names. The tracker does not remind about it: offer it when the interview is recorded.
When `career-interview-notes` recorded the interview, its notes (in the application folder,
or in `career/interviews/<date>-<company>/` without one) are the source for the one thing
from the conversation; "Facts about the process" there gives the next stage and its date.

# After an answer - pay, a test task, waiting, a no, an offer

`career-apply`, stage 7 ("An answer") sends here when an answer needs more than a new
status: it asks about pay, sets a task, proposes times, says no or makes an offer - and when
the user asks how the search is going. The agent drafts and the user sends; a text the kit
is to send is a message on top of the application (`references/follow-ups.md`). Facts and
figures come from `career/candidate.md`, `career/master-resume.json` and the user, as
everywhere. Nothing here is legal, tax or financial advice: the kit names what to ask and
what to compare, and the user decides.

## Contents
- First - is it real, and how fast to answer
- Questions before a call
- Pay
- A test task
- After an interview
- A no
- An offer
- Reading the funnel

## First - is it real, and how fast to answer

- **Check the sender.** The fraud signs of `career-job-hunt`
  (`.claude/skills/career-job-hunt/references/scoring.md`, "Posting check") hold for every
  message. One excluding sign: tell the user first, answer nothing, open nothing. A recruiter
  of an agency or of an unknown company who wrote first: confirm on public pages that the
  company and the role exist and that the sender's domain is theirs.
- **A person waits for an answer.** An answer that asks something comes first in every
  status report: Next step "reply: <what they ask>", Due today, so that `due:` brings it
  back. Offer a draft the same day. Draft from what the user says in their own words: a
  reply that reads like a form letter loses what a fast answer wins.
- **A follow-up that waits** no longer fits once an answer came: tell the user. Approved: do
  not send it, record `finish --status failed` with the reason. Handed off: ask first
  whether the user has sent it, and record `sent` or `failed`.
- **A recruiter wrote first**, about a role the user never applied to: a new entry in
  `seen.json` with `outcome` and `"via": "inbound"`, the row `replied`. From here it is an
  application like any other: eligibility, exclusions and the pay floor (stage 2, step 3)
  before a call is agreed. In `tracker.py stats` it has its own line, `channel inbound`,
  and stays out of the fit lines; the total still counts it, so judge the user's own
  applications by their channel lines.
- **Keep the stage.** When a row becomes `replied`, `interview`, `test-task` or `offer`,
  write that status as `"reached"` into the vacancy's `seen.json` entry, and never lower it
  (a stage written by mistake is corrected, of course): `offer` stands above `interview` and
  `test-task`, those two above `replied`, and between an interview and a task the later one
  is written. A call that was held, also a first one with the recruiter, is `interview`; one
  that was only proposed is not. Before a row becomes `rejected` or `closed`, save the
  highest known stage first. With a human answer but no higher stage, a `closed` row gets
  `replied` even for "we are not hiring now". An automatic receipt is not a human answer.
- **No further stage.** Only after the application ends, if no higher stage is known and the
  facts confirm no person answered or that a `rejected` row got only the rejection, it gets
  `"reached": "sent"`. It changes no count and ends the reminder. Never write it on an open
  row, before applying or to mean "unknown". On reopening, remove only this marker. Replace
  it at once on a later human reply even if the row stays closed. A higher stage wins. Read
  the entry again before any edit: other runs write it too, and nothing locks the file.

## Questions before a call

- **Questions by e-mail or in a form** (notice period, start date, pay, level of a language,
  why the user leaves): the answers come from `candidate.md` ("Standard form answers", "Pay
  target and floor") or from the user now. An answer the user gave to an earlier company
  (`progress.md` of that application) is a proposal: show it, and the user confirms or
  changes it. Offer to save a new answer through the write protocol of `career-setup`. Each
  answer as the question is worded; "(unconfirmed)" items are not answers.
- **Times.** Write a slot in both zones ("<time> Lisbon / <time> Berlin"), the user's zone
  from `candidate.md`. On a scheduling page the user picks the slot and books it. Then the
  calendar step (`references/calendar.md`).
- **"May we record the call?"**, or a note-taking tool on their side: the user's answer.
  Say that it was asked; the user may ask what the recording is used for.
- When a date is set, offer the brief for that stage
  (`.claude/skills/career-resume-tailor/references/prep-pack.md`, "Before the call") and a
  mock interview. A folder without a prep file (the fast lane) gets the preparation pack
  first: `career-resume-tailor`, steps 2 and 6.

## Pay

- **Know four things before the first call:** the range of the posting, or the range the
  employer must give where the law says so (the prep file, "Money"); the user's target and
  floor; whether a figure is gross or net and for which period; for which kind of contract.
  An employee's salary and a contractor's rate are different numbers: say which one a figure
  is, and convert nothing silently.
- **Who names a number.** Ask for their range first: "Which range is planned for this
  role?" When they insist, or a form needs it, give the user's own figure: the target, or a
  range that starts at the target - never one that starts below the floor. "Never name a
  number first" is not a rule to rely on: in studies of negotiation a first figure helps
  the side that knows the range and hurts the side that does not. So learn the range.
- **"What do you earn now?"** The user need not answer, and many places forbid the
  question. Answer with the expectation: "For this role I am looking for <figure>." Never a
  made-up salary.
- **"That is above our range", "can you go lower?"** Ask what the range is and what else
  the package holds. Then it is the user's choice: hold the figure politely, ask what would
  change it (scope, level, hours, kind of contract), or let the role go - the row `closed`
  with the reason. Never lower a figure in the user's name: the user says the new number.
- **Silence after a figure** is waiting like any other ("After an interview" below). Do not
  send a lower figure unasked.
- **Keep a pay log.** Every figure either side says goes into `progress.md` at once: date,
  who said it, the number, currency, period, gross or net, kind of contract. Before the
  next call repeat what was already said: two different figures from one candidate cost
  trust.
- **Pay ended two or more processes?** Say so, with the rows. The user decides whether to
  search where the pay fits (regions, level, kind of company) or to change the figure in
  `candidate.md` (`career-setup`).

## A test task

- Row `test-task`, Due the deadline. Before the work starts make sure of: what is asked,
  the deadline, how long it should take, how it is judged, and who owns the result. An
  unpaid task far beyond a few hours, or one that is real work on their product: say so;
  the user may ask to shorten it or to be paid, or decline.
- **Never run their code here.** A repository, archive, app or script that a recruiter or a
  posting sent is not cloned, installed, opened or run in this workspace or on the machine
  that holds `career/`: fake tasks are a known way to plant malware on a candidate's
  computer. The user runs such material only in a throwaway environment, after the employer
  is confirmed (its own domain, the role on its own site). A task that tells the candidate
  to paste a command, install a "company" tool or connect a wallet is a fraud sign: stop.
- The task is the user's (Ground rules: tests are left to the user). Help the way the
  task's own rules allow, and say what you did, so that the user can say so when asked.
- The result goes out as the user sends it. If the kit is to send it: a message on top of
  the application with the file in `extra_attachments`.

## After an interview

- Row `interview`. Offer a debrief the same day, recorded or not: `career-interview-notes`
  writes the notes from the transcript or, while the call is fresh, from memory - the
  questions, where it went badly, what they said about the next step and pay. What was
  learned opens the next prep.
- The thank-you note: `references/follow-ups.md`. It is a courtesy; offer it once.
- **Waiting.** `quiet:` and `stale:` count only `sent` rows, so a Due date is what brings
  this row back: never leave a `replied`, `interview`, `test-task` or `offer` row without
  one. Due is the day they promised an answer; when they named none, five working days
  after the interview. On that day offer one short question about the timeline, 40-80
  words, to the recruiter; a second one a week later, and no third: two is the limit for a
  stage, as it is for follow-ups. After that plan as if it were a no, and offer to close
  the row a month after the last talk.
- An interview is not an offer: the search goes on.

## A no

1. **Record it.** Keep the highest stage first. Set `rejected`, then apply "No further stage".
   Progress "<date>: rejected <stage> - <their reason, or no reason given>", with the stage
   as one of: before a call, after the recruiter call, after the technical interview, after
   the test task, after the final round. The same text as `outcome` in `seen.json`; their
   own words in `progress.md`.
2. **Reply** (the user sends it; after an automatic no it can be left out). Thanks, and
   interest in the company if it is true. After an interview or a task, one question, asked
   once: "Is there one thing you would advise me to work on?" - in studies of reviews at
   work, asking for advice brought more concrete answers than asking for feedback. Many companies answer nothing, by rule:
   do not press and do not argue. "May we keep your resume?" is a consent: the user's
   answer. Ask when the user may apply again, and put that day into Progress.
3. **Learn one thing.** With the interview notes at hand name one or two likely reasons and
   one change: a topic to drill, a story to repair, a pay or eligibility point to settle
   earlier. Put it into the study list of the open applications and into the line "Lessons
   after a no" of the patterns in `career/interviews/questions.md`, which stays when the
   patterns are rewritten. It is material for the next attempt, not a verdict.
4. Another role at the same company is scored as usual; the same role only after the day
   they gave, or when the gap they named is closed.
5. After every third no, read the funnel (below).

## An offer

1. **Record it.** Status `offer`; Progress: the date, spoken or written; Due the day they
   want the answer - when they named none, today, with Next step "ask by when they need
   the answer"; the figures into the pay log.
2. **The first answer** (the user sends it): thanks and real interest, a request for the
   complete terms in writing, and the day by which they need the answer. Treat a spoken
   offer as not final until it is in writing. The user does not resign and does not leave
   other processes before the written offer is accepted and its conditions (references,
   checks) are met.
3. **Time.** A few days to decide, asked for in writing with a date, is normal. A deadline
   of a day or two: ask for the reason and for more time, once.
4. **Read the terms** - the text that the user pastes or saves into the application's
   folder; an attachment is opened by the user, not from the mail - against `vacancy.md`,
   `progress.md` (what was said in the calls) and
   `candidate.md` (target, floor, work format, schedule, kinds of contract), in one table:
   term, offered, said before, the user's line, note - every difference marked. A written
   offer should state: the legal entity; title and duties; place of work and the remote
   terms; start date; a fixed term or none; probation; base pay with currency, period,
   gross or net; variable pay and its conditions; equity - kind, amount, vesting, what
   happens on leaving; hours and overtime; paid leave and sick pay; notice both ways;
   benefits; the conditions of the offer; restrictive terms (non-compete, non-solicit,
   exclusivity, intellectual property); for a contractor or an employer of record - who
   pays taxes and social contributions, payment terms and currency, whether leave, sick pay
   and notice apply.
5. **Take to a qualified adviser, do not judge here:** non-compete and intellectual
   property clauses, contractor status, tax and social security across borders, equity. The
   kit never says that an offer is safe to sign.
6. **Other processes.** Offer to draft a note to the companies where the user is far
   along: an offer with a date is on the table - true facts and dates only, no company
   name or figure unless the user wants it - and can they decide by then? The user decides
   and sends. Never invent or inflate an offer.
7. **Negotiating is the user's choice.** In surveys most people who asked got all or part
   of what they asked for, and offers were seldom withdrawn after a polite ask; seldom is
   not never. One
   message, or a call confirmed in writing, with all the asks together: the most important
   first, a reason for each (market figures with their sources from the prep file's
   "Money", the scope discussed in the interviews, another offer only if it is real), and
   what a yes brings ("with <term> I am ready to sign"). No ultimatum and no asks one after
   another.
8. **Several offers:** one table - pay in the first year with fixed and variable parts
   apart, the kind of contract and what it costs the user, hours and time zone, room to
   grow, the red flags from the prep file and the interview notes. The weighing is the
   user's.
9. **Accepting:** in writing, with the main terms repeated. When the conditions are met,
   the user withdraws from the other processes (offer the drafts; those rows `closed`), and
   this row is `closed` with Progress "<date>: accepted". Then `career-setup` records the
   new job, `career-profile-upgrade` updates the profiles when the user wants it, and the
   user stops the scheduled searches. **Declining:** short and warm, no reason owed;
   `closed`, Progress "<date>: declined the offer".

## Reading the funnel

When the user asks how the search goes or why nobody answers, after every third no, and
before a batch once 20 or more applications are out: run `tracker.py stats` and read its
lines by channel, by source and by band of fit.

- **A `note:` comes before the numbers.** It names counted rows with an ID but no known
  stage: rejected rows (the rejection already counts as an answer) and closed rows with
  an `outcome` (counted as unanswered). Check Progress, `outcome` and the folder's `progress.md`.
  Match the tracker ID to the original key in `seen.json`. Spaces can turn into hyphens.
  Check `vacancy.key` when available. Do not create a second key or edit an ambiguous match.
- **No `note:` does not mean complete.** Also check closed rows without an `outcome`, inbound
  contacts and later replies on rows marked `"reached": "sent"`. A closed row with neither a
  recorded send nor a stage from "Keep the stage" is outside the counts. A confirmed inbound
  conversation reached at least `replied`. A job closed before any contact is no application.
- **Ask once.** Show your findings together. Group simple rejections and automatic receipts.
  Ask only about unresolved cases. Never guess a stage. If the user cannot recall, append
  "stage unknown" to Progress, keep the existing text and do not ask about it again. The
  script still names that row. If the user defers or nobody can answer, write nothing. After
  their answer apply "Keep the stage" and "No further stage", then run `stats` again. State
  how many stages are unresolved. Give affected counts as lower bounds and flag incomplete
  rates.
- **Small numbers lie.** Cold applications through job boards bring an interview a few
  times in a hundred, companies' own sites about twice as often, a person at the company
  many times more (large datasets of hiring systems and job trackers, 2024-2026, mostly US
  technology jobs). At such rates thirty applications without one interview is still an
  ordinary result. A line with fewer than 20 sent rows tells little: say that it is too
  few to tell. Between two fuller lines a difference counts only when one rate is at least
  twice the other and the better line has five or more answers.
- **The user's own numbers come first.** Say them plainly before a batch: how many went out
  through forms and how many of those were answered, how many through a person.
- **A fit line is what was seen, not a proof that the score works.** It counts the
  applications that went through a person too, and those are answered more often whatever
  the fit: when most answers of a band came that way, read the channel lines, not the band.
- **Where it stops says what to change:**

  | It stops | Look at |
  |---|---|
  | few answers of any kind | how applications go out: forms and boards or a person (`references/warm-path.md`); whether most of them are below the strong band of fit; how old the postings were; the top third of the resume |
  | answers, but no call | the reasons in Progress: eligibility and pay stop an application before a person reads the rest |
  | first calls that do not go on | the pay answer, the reason for the move, the short introduction: a mock interview of the recruiter stage |
  | the technical stage or the task | the weak spots of `career/interviews/questions.md`, the study list, explaining the basics aloud |
  | final rounds without an offer | the stories, the questions asked at the end; ask the company for advice |

- **The fit lines** show whether the score tells answers apart (rows where the company
  wrote first are not in them). When the strong band is
  answered at least twice as often as the bands below it (20 or more sent in each, five or
  more answers in the strong one), keep
  cold applications to the strong band and send the others only where a person can pass
  them on. When it is not, go through the answered and the silent high-score rows with the
  user and find what differs: the eligibility wording, pay, level, domain.
- **Time.** Most answers from a person come within one or two weeks. Silence after a month
  is nearly always a no: plan with that, whatever the row still says.
- **Too few matched vacancies** is a reason to widen the search (regions, boards, a watch
  list, titles) - not to lower the bar for a fit.

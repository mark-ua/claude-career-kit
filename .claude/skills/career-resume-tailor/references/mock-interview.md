# Mock interview

Run only when the user asks. Base it on the application folder for that vacancy
(`vacancy.md`, `fit-analysis.md`, `resume.json`, and the prep file
`<Company>_<Role>_prep.md` - in the user's language when there are `..._prep.<lang>.md`
versions - or `prep.md` in an older pack). If the request does not
name the vacancy, list the folders in `career/applications/` and ask which one. If there
is no folder, run the main workflow first (steps 1-6). If a file is missing, make only
that one (a fast-lane pack has no prep file: steps 2 and 6). The resume and the letter
in the folder stay as they are: the company may already have them.

Read two more files when they exist: `career/stories.md` (`career-setup`, "Story bank") -
the candidate's own stories, which the answers are built from - and
`career/interviews/questions.md` (`career-interview-notes`) - what real interviewers asked
this candidate, and where the answers were weak.

Ask (or infer from the request) which format the user wants:

## Format A - prepared sheet (`interview.md`)

A question bank with model answers the candidate can rehearse.

- 20-30 questions grouped by stage:
  1. Recruiter screen - motivation, why this company, why this move now,
     location and contract, salary, availability
  2. Technical - from the posting's must-haves and the stack; include 3-5 questions
     on the candidate's gaps, because those are the ones that hurt
  3. Practical - a scenario or case typical for the role (design an approach for X,
     diagnose Y, review this solution), with a worked solution outline
  4. Behavioral / leadership - conflict, failure, prioritization, influence
  5. Resume probes - questions a careful interviewer would ask about this exact
     resume: big numbers, short tenures, title changes, gaps
  6. Their questions to the company
- For each question:
  - **Why they ask** - one line
  - **Model answer** - in the first person, built only from the candidate's real
    experience (STAR for behavioral: situation, task, action, result), 60-120 seconds
    when spoken, two to three minutes for an answer that tells a story. A story from the story bank is used as the candidate told it, with its
    number. Where no story fits, the answer is an outline from the resume line and says
    "your story is needed here" - the situation and the actions are never filled in
  - **Watch out** - a common trap or the disclosure rule that applies
- For gap questions, give an honest answer pattern: what the candidate knows that is
  adjacent, how they would close the gap, and never a bluff.
- Mark the 8-10 most probable questions with a star. A question from the candidate's own
  question bank that fits this role goes in as it was asked, marked "asked before" with the
  mark it got then.

Write it in the interview language (the posting's language); add short notes in the
user's language where helpful.

## Format B - live session

Play the interviewer for a specific stage (ask which; default: technical with the
hiring manager).

- Introduce yourself in role in one line and state the stage and length
  (default 8-10 questions).
- Ask **one question at a time** and wait for the answer. Do not show the model
  answer first.
- After each answer, give feedback in a compact block:
  - what worked;
  - what was missing or risky (accuracy, structure, length, a claim beyond the
    resume);
  - a stronger version of the answer using the candidate's own facts;
  - a score 1-5.
  For an answer about past behaviour check four things: one real event and not a habit ("I
  usually ..."), the candidate's own actions ("I", not "we"), a result, and the length -
  two to three minutes when spoken. A long situation with thin actions is the usual fault.
  After a score of 3 or less ask for the same answer once more, and score it again: it is
  practice with feedback that improves an answer, not hearing a better one.
  Then ask one realistic follow-up if the answer invites it, or move on.
- Mix difficulty: start easy, include at least two gap questions and one resume probe.
- If the user wants a no-interruptions run, hold feedback until the end.
- Finish with a debrief: overall score, the three strongest answers, the three topics
  to work on (link to the "Learn"/"Refresh" items in the prep file), and filler habits
  noticed (too long, no numbers, vague "we").
- Offer to save the transcript with feedback to `interview-session-<date>.md` in the
  application folder. An answer that came out well in the candidate's own words is worth
  keeping: offer it for the story bank (`career-setup`, "Story bank"); it goes in after the
  candidate has read it.

## Format C - explain it aloud (10 minutes)

A short drill in explaining the basics of the role aloud. Take five basics: from the weak
questions of the question bank, else from the "Refresh" list of the prep file. For each
one the candidate explains it in their own words in under 90 seconds: what it is, how it
works, one example from their own work. Check the explanation for what is wrong, what is
missing and what a listener would not follow, and give a tighter version built from their
words - not a textbook text. The ones that went badly open the next drill.

## Rules for every format

- Answers use only real facts from the master files; the disclosure rules apply to
  spoken answers too - prepare a polite line for "which client was that?".
- Be a realistic interviewer, not a cheerleader: honest scores help more than praise.
- Salary questions: the order of the prep file's "Money" - ask for their range first,
  otherwise the target from `candidate.md` or a range that starts at it; rehearse one
  clear sentence and one fallback, and never a figure the candidate did not give.

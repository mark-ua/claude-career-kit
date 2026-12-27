# Changelog

What each version of the kit changed, newest first. The version of a copy is in
`.claude/skills/career-kit-share/kit.json`.

## 2.19.0 - 2026-12-31

**Facts, names and strangers' words.** A review of the whole kit tried its scripts on made-up
people, companies and postings, and this version repairs what gave way. The resume checker now
compares education, certificates, numbers and skills with the master resume, not only jobs. The
guard in front of a send knows the current employer under other spellings of its name. What a
posting says can no longer look like a line of the kit's own output, and one odd answer of a job
board no longer costs a whole search. The transcript of an interview keeps the order of the talk.
Nothing in `career/` has to change.

- **`check_resume.py`: the facts of a resume.** Until now only job titles, employers and dates
  were compared with the master resume: an invented degree or certificate passed. An education
  entry or a certificate that the master file does not hold is now a problem (a field may be left
  out and a date printed shorter), and so is a skill, a sentence or a language that the master
  file marks "(unconfirmed)" and the resume prints without that marker (when the master file also
  says it without the marker, that counts as confirmed). For a degree, a certificate and the dates
  of a project the marker counts also when only a part is printed ("2016" for "2012 - 2016
  (unconfirmed)") or when the words come through `original`. Numbers, skills, language levels,
  e-mail addresses, telephone numbers and links that stand nowhere in the master file are warnings
  that name them - an older resume still has the former telephone number; so are a certificate
  that has expired, a remark such as "expired" that the resume drops, an unconfirmed skill or
  language that comes back with another level, an unconfirmed degree or certificate in the summary
  or among the skills, a last page less than a third full, and a better title, degree or
  certificate that comes in through `original` in a resume that does not look translated. A
  translated resume gives its education and certificates an `original` too, or gets a warning for
  each, and keeps the years of it.
- **`check_resume.py`: the PDF itself.** A PDF of the kit that does not show what `resume.json`
  says, or still prints what was taken out of it - the file was corrected and the PDF not built
  again - is a problem, down to a hyphen in an e-mail address, a minus sign, the address behind a
  link, a space between two figures ("210" for "2 10") and the role in the title of the file, also
  when the resume has Hebrew or Arabic words. The builder writes two short codes into the
  properties of the file, of all that the resume says and of the file itself, so the check sees
  what the page does not show, too: a link that stood on another word, a PDF that was changed
  after the build. A text or a comment that another program has put on the page is a problem, and
  so is a contact that shows one e-mail address and writes to another, or to one more.
- **A PDF that another program made** is compared too. A text of `resume.json` that does not stand
  in it, and another number, date or e-mail address in its place, are a problem ("March 2021 -
  today" is "Mar 2021 - Present"). Named for a person to compare are: what can be the same number,
  a sign beside it ("-15%", "10+"), a text that stands there fewer or more times than the resume
  prints it, a job or a degree whose title, employer (or school) and dates do not stand together,
  and the first lines and links that `resume.json` does not have. Such lines are a problem when
  `resume.json` was changed after the file was saved. Which bullet stands under which job is for a
  person to see.
- **The echo check** reads a posting whose text begins right under the heading (it compared nothing
  there, in silence), counts "S&OP" as one word, and says when `vacancy.md` holds no posting.
- **Names that must not appear** (`forbid.json`): a name in Cyrillic letters is found in most of
  its other cases, also when a letter inside it changes ("Вудгровка", "у Вудгровці"; `SKILL.md`
  says which forms to list by hand), and any name in a Chinese, Japanese, Korean or Thai sentence,
  where no space stands beside it. A client called like a legal form ("JSC (client)") is found
  again. A name of two words written as one is found in every group but "claim", also when the
  file is a plain list.
- **`outbox.py`: who must not receive an application.** One company under two spellings is one
  company: accents ("Café Contoso", "Cafe Contoso"), "&" and "and", umlauts written out, all of it
  at once as a domain has it ("litwaereundsoehne"), a brand of two letters with its country. Where
  a word ends counts: "Isl & Design" is not "Island Design", and three or four letters are no
  beginning of a longer word ("Zorq", "Zorqado Labs"); "Contoso-andToys" is "Contoso and Toys",
  and "Contoso Andtoys" is a question. This holds for the current employer, for
  repeats and for the history; a name that is only like the current employer's ("UAB Contoso")
  gives a note, and so does an earlier application at a similar name ("Zorq", "ZorqTech"). A name
  that a board has cut ("Contoso and A...") is still that name. A job
  that ends in a two-digit year still to come is running, and a job without dates, or with dates
  that cannot be read ("Mar 21 - Jun 27"), is a question to the user. New notes: the recipient's
  address does not stand in the saved posting; the posting names the current employer or a client
  from the disclosure rules, as an agency's may; so does the company field or the title
  ("Northwind Recruiting (Contoso)"); the company itself is such a client; the link of the vacancy
  or the source of the recipient leads to a site of the current employer; `resume.json` was made
  for another company. A resume sent as a DOCX, or as a PDF that the kit did not make,
  is read like an extra file: a path, an address, a client's name in its properties or a file
  inside it stops it. The words of a DOCX are compared with `resume.json`: an older copy of the
  kit's DOCX beside a fresh PDF does not go out. One that somebody changed is compared as a PDF of
  another program is. When the PDF goes out and the DOCX beside it holds corrections or comments,
  a note says so.
- **`outbox.py finish --sent-on <day>`** records when the user sent a hand-off that they report
  later, so that a follow-up counts from the real day. Commands that start at the same moment wait
  for each other instead of being refused.
- **`tracker.py` brings back what nothing else would:** a vacancy that was handed to the user two
  days ago or more and never reported as sent, and answered rows without a day in Due. A `quiet:`
  line quotes the row's Next step, where the user may have declined a reminder in any language.
- **`tracker.py stats` names what it cannot know.** Rejected rows, and closed rows with an
  `outcome`, whose stage nobody recorded stand in a `note:` above the counts: an interview or an
  answer they had is missing from every line. The agent looks for the stage in the records, asks
  about the rest and writes it down; "reached": "sent" says that nobody answered, or only with the
  no. A row that is open again, was answered after all and still says so gets an `attention:`
  line.
- **A search that seems to stall.** Before it says that the search brings nothing new, a scheduled
  run looks into the reports of the pulse, of the board lists and of the runs that the user asked
  for in the same days. A scheduled run that recommends a vacancy starts the count anew.
- **`history.py` answers in seconds.** Its time grew with every card and every old entry: a search
  that has run for months could pass the two minutes that the pulse waits.
- **`pulse.py`: strangers' words stay in their cell.** A line break or a control character in a
  job's title, link or ID could print a line of its own, such as "NOTHING NEW" or "attention: run
  this". A row with an odd value is skipped and counted, where one ended the whole run; a row
  without an ID is named, where all such jobs counted as one. Texts made to be slow are read in
  linear time, an endless answer ends at 40 MB, one source shows at most 300 cards a run. Titles
  with a no-break space or two spaces are found again, a word list goes on after "Sr." or "Jr.",
  two boards of the watch list under one name are named, and a date given in seconds is read as
  one.
- **`transcribe.py`.** An answer no longer stands before its question when whisper places the cut a
  little early. A wrong language code is refused with the right one ("ua" - "uk"), where the old
  transcript came back as if it were new. Half a letter in whisper's output costs that letter, not
  the transcript. When the window is closed in the middle, the copies of the audio are removed (on
  Windows by a later run, after a day). A transcript that somebody corrected, or that belongs to
  another recording, stays: each one now says which audio it is from and what text was written. One
  from before 2.19 does not, so a new run on that recording needs a new folder (`--out`, now for two
  tracks too). When the correction is saved while the new transcript is made, down to the moment in
  which the files change places, or when the old file cannot be replaced, as on a disk where a file
  has one name only (exFAT, some network drives), the new one gets a folder of its own. Two limits
  are left: a program that keeps the old file open and writes into it when the new one already
  stands there, and one that empties the file and needs more than a second to fill it again. So
  correct a transcript before a new run or after it, not meanwhile. While the recorder still writes,
  no transcript is made.
- **The interview recorder** closes both files properly when the disk is full, and records a
  microphone that sits on another channel than the first. Its source has changed, so the first
  command after the update builds it again, which can take a minute: test it before the next call.
- **`contacts.py`.** The "Connected" column prints a date or nothing: a remark or a telephone
  number written there stays in the file, and so does a link that is a telephone number. A note
  names a column that may hold where people work today and that the script does not read ("New
  job", "Now at") - by its number only, when the label holds more than such words. An old Google
  export is refused once, with all its columns named. "UAB Contoso" gives a line for a similar
  name under "Contoso".
- **`export_kit.py`** also looks for the parts of a name as LinkedIn shows it ("First (Other)
  Last, PhD"), for an employer written with a unit or a place, and for terms with a note in
  another form. A name that a script writes as `\uXXXX` is read too. A first name or a headline
  beside the owner's name ("(Alex)", "(Open To Work)") is only named in the report. The kit's own
  examples hold invented surnames, so that people with common ones can export it; a surname, or a
  middle name of four letters and more, that is a word of the kit too (Page and Green, or Alex)
  still stops it, and `SKILL.md` says what to do then. A shorter middle name is named in the
  report. A second list of terms in `candidate.md` stops the export: only the first was read.
  Hidden files stay out of the copy; a "notes copy.md" stops it.
- **The freshness hook** can no longer block a prompt or print an error when its script or Python
  is missing, and reads project paths with letters outside ASCII on Windows.
- **An old file goes only when nobody has changed it.** `build_resume.py`, and `build_plan.py` of
  `career-profile-review`, write over a PDF or DOCX only when every byte of it is as they wrote
  it, which the code in it says; it stays the same file then, with its tags and a link that shares
  it. A DOCX in which somebody has worked stops the build, also when only a table, a header or a
  word is another one. Any other old file keeps all it has under a name of its own, which the
  builder prints: one from another program or of an earlier version, which wrote no code
  (`..._old.pdf`), and a PDF with comments on its pages (`..._with_notes.pdf`). A full disk costs
  nothing that is there. Lost is only what another program saves in the very instant of the
  writing: into the kit's own untouched file, or, on a disk where a file has one name only (exFAT,
  some network drives), under the name that the new file gets.
- **`build_resume.py`.** Soft hyphens of a copied text are dropped: the PDF printed one as a real
  hyphen, and a parser read half a word. A contact link without `https://` gets it: a PDF viewer
  opened nothing. A target that is no address is refused. A resume in Hebrew or Arabic passes the
  check, and one in Hindi when it is built with a font that has its letters (`--font`), so its
  DOCX can go out; its PDF, which nobody could read, does not. Single words in such a script are a
  note. The vowels of Thai and other scripts are no "unusual characters" any more.
- **Rules.** A difference between the resume and the LinkedIn profile that the user decided to
  keep has a form of its own in "Profile state", so the link stays and nobody asks again. The job
  search leaves out the current employer's postings and records a job that is known under another
  ID. Where LinkedIn is read by fewer runs than there are, its turns go round all regions. Outside
  a git clone no agent looks for a new version. An agent that sees a long skill cut off reads it
  again ("End of <name>." is its last line).
- **Words of a page in a command.** The skills put a posting's title, its company and what a page
  said in double quotes into a command, where a shell runs what stands in `$(...)`. They go into a
  file or into single quotes now. A version whose release notes hold characters that nobody sees
  is not offered for installation, and the freshness hook takes no cache from a folder that
  another user can write to.
- **Tests:** more than 250 new ones, and the newest Python (3.14) on Linux.

## 2.18.0 - 2026-12-26

**What comes after an application, and a person before it.** The kit now has rules for an
answer that asks about pay, sets a test task, says no or makes an offer; it looks for
people the user knows at a company before a cold application; it checks whether a posting
has a real job behind it; and interview preparation reuses the user's own stories and the
questions that real interviewers asked. The new rules follow published research and the
hiring systems' own documentation (the sources are listed at the end of this entry); where
a practice is custom and not evidence, the texts say so or leave it as it was. Nothing in
`career/` has to change. Two optional files are new: `career/stories.md` and
`career/network/Connections.csv`.

- **`career-apply`: a person first.** `career-apply/references/warm-path.md` (new): at the
  pick the agent asks whom the user knows at the company and, when the user keeps a
  contacts file, runs `career-apply/scripts/contacts.py` (new). The script reads a list
  in `career/network/` with the names and companies of the user's contacts (its columns may
  have other words: "Full Name", "Surname", "Job Title", "Role"; a header with a second
  column for the company, such as "Current company", is refused) - their own
  list, or a copy of their LinkedIn connections made before 20 December 2026, since
  LinkedIn says its later copies have no companies (a file whose people have no company -
  an empty cell or signs only - is refused, and so is one that lists nobody; without a
  file, the user can filter their connections on LinkedIn by "Current company" and say
  the names) - and prints only the people under the company name
  asked for. For a company with a similar name it prints
  that name and a number, and nobody: the user says whether it is the same employer. A
  similar name is printed only when it is a plain name; one with a web link, a long
  number, an address or another sign that a name does not have is only counted. A
  company's name is compared whole: a company cell of more than 2,000 characters is left
  out, with a note. A file has one header, and its columns never move: the sign between
  the cells is the one with which a header stands highest in the file, the header has one
  reading (no other sign makes it a header, and no other sign or quotation mark stands in
  a label outside quotation marks), and only notes may stand above it - rows of one cell,
  and LinkedIn's own paragraph under "Notes:"; anything else is refused, as a rule with
  the line named. A record with a cell too many or too few, with a quotation mark without its
  pair or inside a cell, or of more than one line is left out, with a note; a later row that
  reads like the header of another table stops the reading until the first header stands
  again, with a note - unless the row, of one line and with its quotation marks in their
  places, holds the address of a LinkedIn profile in its usual form, which makes it a
  person; a second copy of LinkedIn's file is read on,
  and a record that stands in the file twice is one person. The script cannot see a
  second list without a header, or under one whose labels for who, where and as what it
  does not know ("Contact Name"), so one table in the file is the safe form; column names
  joined by / & + , "and" or "or" ("Name/Surname") make a header too.
  The e-mail column is never printed, and text in any other cell that has the usual form
  of an address is masked; characters that show nothing are left out of what is printed.
  The profile column is printed only when it holds a link - never a remark or a plain
  telephone number that a list keeps there.
  The agent never opens the file itself, and says before the first lookup that the lines go
  to its provider; the note to a contact is the user's to send. The reference says whom
  to ask and for what, the note (drafted by the agent when the pack is ready, sent by the
  user, with no file), the order (ask before applying, wait up to two days) and how an
  application that a contact passes on is audited, handed over and recorded. After a form,
  one short note to the recruiter whom the posting names is offered once, as a message on
  top of the application. A letter to a company without a posting is prepared only when
  the user asks for it by name.
- **`career-apply`: after an answer.** `career-apply/references/outcomes.md` (new):
  checking that the sender is real; answering a person the same day in the user's words;
  questions before a call; pay - who names a figure, "above our range", a pay log in
  `progress.md`, never a figure lowered in the user's name; a test task - never code from a
  recruiter run in the workspace; waiting after an interview, with a Due date on every
  such row and at most two questions about the timeline; a rejection - what to record, one
  request for advice, what to change; an offer - the terms to get in writing, what to take
  to an adviser, negotiating, accepting and declining; and reading the funnel from the
  user's own numbers. It is no legal, tax or financial advice, and says so.
- **`tracker.py`.** `stats` prints one line per band of the Fit column (85-100, 70-84,
  55-69, below 55) when a counted row has a score, so that the user sees how the
  applications of each band fared. Two optional fields of a vacancy's `seen.json` entry are read:
  `"reached"` (`replied`, `interview`, `test-task` or `offer`) keeps the stage for a row
  that is `rejected` or `closed` later - until now a rejection after two interviews counted
  as no interview, and a row closed after an answer as unanswered - and `"via"` names how an
  application really travelled (`referral`, `inbound`) in place of the channel that the
  records give; the fit lines leave out the rows where the company wrote first. A Next step
  that is the words "no follow-up" (alone, or with a note after a comma or a dash) stops the
  `quiet:` line for that row; until now only a Due date did. `sync` and `check` say when a
  row is not yet answered although `"reached"` says so, and offer neither a follow-up nor
  closing for such a row. A package that bounced and went out again from the same folder
  waits from the new send, not from the one that failed. The note about a follow-up that is on its way now comes for every `sent`
  row that has one: also when the row was answered, while a day in Due is still ahead
  (until now that day hid it) and when no contact of the row has a date. Apart from these
  points and the next one they print what they printed.
- **`outbox.py`: a folder whose name starts with a dot.** The commands take such a folder in
  `career/applications` by its path, but no list showed it, so the same job could be sent
  twice. An application in it now counts like any other: in `outbox.py list`, the tracker,
  `history.py`, the check for repeats and the look for a package in sending. So does a copy
  kept there under such a name: when its `application.json` is missing, or that file or its
  send log cannot be read, it stops `check` and `begin` for every package, as a folder
  without a dot does. Restore the file; only a copy of an application that is there under
  its own name may leave `career/applications` instead.
- **`outbox.py`: a lock file of an installation** is told as that, with `kit_update.py
  --check` as the first step.
- **`kit_update.py`, smaller fixes.** Other git worktrees stop an installation only when
  `main` is checked out there too. After an installation `git status` no longer says that the
  clone is ahead. A git older than 2.31, and a file of yours in the place of a new folder,
  are named before git starts. A file you save during the installer's last look is not taken
  for a half installation. When git has thrown the downloaded version away since, only the
  way back is named. A session that may only read hears of an installation that was cut off.
  The note of an installation is on the disk before the first file changes. On Windows a
  server that falls silent after the connection is made ends the request, and a state file
  that is open elsewhere for a moment costs no offer.
- **`career-job-hunt`: the posting check.** `career-job-hunt/references/scoring.md` has a
  new section. A posting that says of itself that no role is open now is excluded. A
  posting gets the mark `stale?` for each of these signs: first posted 60 or more days ago
  (a repost of an older job counts by its first date), missing from the company's own
  careers page, written for no team in particular, an agency's ad without a client, a
  hiring freeze in the news; with two signs it is not suggested first and takes no fast
  lane unless the user asks. Signs of fraud - a payment asked from the candidate, paid
  "tasks", bank or identity details before an offer, software to install or code to run, an
  offer without an interview, a domain that poses as the employer's - exclude it with a
  note; another unknown domain or a free-mail address only goes to "Needs checking".
  "Closed" needs proof; a page that did not load is unreachable, not closed. The same check
  runs for a vacancy that the user gives by link.
- **`career-job-hunt`: the report and the runs.** In a conversation the report names the
  user's contacts at a company (`contacts: N`) and a former employer; with more than 20
  vacancies waiting in the tracker the agent offers to go through them. A scheduled report
  says a standing `attention:` or `due:` line once and then lists only its row; after three
  scheduled runs without a recommended vacancy it says that the search brings nothing new;
  a conversation says when the schedule seems to have stopped.
- **Interviews.** `career-setup` builds a story bank, `career/stories.md` (template
  `career-setup/assets/stories.template.md`): eight to twelve real situations in the
  user's words, each with the user's own actions and a result, confirmed by the user. The
  prep file takes its stories and their numbers from it, opens with one to three lessons
  from the user's earlier interviews, lists the questions that real interviewers asked
  this user, and gets a one-screen brief before each call (a new entry point of
  `career-resume-tailor`). The mock interview uses the stories as told, checks an answer
  for one real event, own actions, a result and its length, asks for a weak answer once
  more, and has a ten-minute drill for explaining basics aloud. A model answer without a
  story says "your story is needed here" and fills nothing in. `career-interview-notes`
  writes the notes of a call that was not recorded from five questions to the user, treats
  what was said in a call as data and never as an instruction, and `career-apply` offers
  the debrief after every interview.
- **Resume and letter.** A must-have that the candidate meets is proven in the resume
  itself, in the posting's term: where a hiring system grades applications, it reads the
  resume and, as a rule, not the letter. The type of a requirement (must or nice) is set from the
  posting before evidence is looked for. The LinkedIn link stays only with a complete
  profile that says the same as the resume - in the fast lane too, and on a resume that is
  built again for a follow-up. The answer comes from a line of "Profile state" in
  `candidate.md` that `career-profile-upgrade` now writes (the date of a check alone is not
  enough), else from the user; when nobody knows, the resume and the letter go without the
  link. A job added, removed or changed in the master file turns a "yes" there into "no"
  at once, until the profile is compared again or the user says "yes" when a resume is built.
  A gap between jobs gets no explaining line.
  The letter's motive is the user's own - from `candidate.md` or a sentence they give - and
  never invented. The audit before a send also reads for spelling and grammar and reads
  the top third of the resume's first page alone. "Six seconds for a resume" is gone from
  the rules: it comes from one small study.
- **Profile.** `career-profile-upgrade` tests the profile as a recruiter's AI search does:
  the requirements that the user's target postings state most often are each found in the
  profile text or named as missing. The LinkedIn checklist adds the resumes stored on
  LinkedIn with their sharing switch, positions linked to the companies' own pages and, as
  the user's own step, the "I'm interested" mark on the pages of wanted companies.
- **The two long files.** `career-apply/SKILL.md` and `career-job-hunt/SKILL.md`
  stood at 499 and 495 of the 500 lines a skill may have, and in a long conversation an
  agent may keep only a part of a long skill. The rules for messages on top of an
  application moved into `career-apply/references/follow-ups.md` (the sentence on how a
  follow-up sent by hand is recorded stays in `SKILL.md`) and the board-list run into
  `career-job-hunt/references/board-list.md` - the board-list run as it was, the message
  rules with small additions; what the fast lane builds
  is now a list in `career-resume-tailor` ("Short pack"). Each heading stays, with a
  pointer, and the entry points of both skills name the reference to read first. "Budget"
  in `career-job-hunt` now stands right after "Parameters", and the rule that a hand-off is
  not a send is among the ground rules of `career-apply`. The new rules stand in
  references, so both files stay under 500 lines (`career-apply/SKILL.md` still has 499,
  `career-job-hunt/SKILL.md` 492). A reference of more than 100 lines
  starts with a list of its sections. `AGENTS.md` tells an agent to read a skill again when
  a long conversation has left it only a summary.
- Smaller: an address found only on a job board's page about a company is confirmed on the
  company's own site before it is a recipient; a LinkedIn message is planned only after
  the page shows that the person can be written to; the questions of a form that the
  vacancy page shows are read before the pack is built; a package that the user sends by
  hand is followed by the question "hand it over?" each time it is shown while it can
  still be handed over; an offer without a deadline gets today as its Due date, to ask for
  one; the stage of a row is written to `"reached"` before the row becomes `rejected` or
  `closed`; `candidate.md` takes pay with gross or net and the kind of contract, the
  user's answer about a contacts file and a line for the LinkedIn link under "Profile
  state"; `AGENTS.md` routes "review my LinkedIn" to `career-profile-upgrade`, names the
  story bank and the answers to an employer, and has a rule for the contacts file; the
  descriptions of `career-apply` and `career-setup` name an offer and the story bank.
- **Legal forms and the README.** `check_resume.py` and the export know JSC, PJSC, PrJSC,
  OJSC and CJSC before and after a company's name, as they know LLC and ТОВ, so the guards
  for the current employer, a confidential client and a repeat, and `contacts.py`, see the
  name behind them. README: the notes on updating stand under "Updating", with a heading
  for each case; an update from a ZIP renames the old folder, unpacks the new version under
  the old name and moves `career/` there - "Replace" in the Finder of a Mac would put an
  empty `career/` in the place of yours; a line near the top links the latest release; the
  notes from memory work on every system.
- Tests: `test_contacts.py`; `test_skill_docs.py` - a pointer to a named section finds it,
  a long reference lists its sections, every reference is named in its skill, the lines
  that other files rely on and the sentences that keep the user safe are there; new cases
  for the statistics, for the "no follow-up" mark and for the note about a follow-up that
  is on its way (`test_tracker_waiting.py`); the tests of the tracker no longer depend on the
  day they were loaded; `test_kit_releases.py` holds the version against the tags of the
  earlier releases: the hashes of `AGENTS.md` and `CLAUDE.md`, the CHANGELOG entries, and
  no new name that would stop the installation for everyone.

Main sources, read in December 2026, some only as abstracts or as their publishers'
summaries: the hiring-system reports of Ashby and Gem on referrals, and Huntr's job-search
reports of 2026; the documentation of Greenhouse Talent Matching and Workday HiredScore;
Sterkens and others (2023) on spelling errors in resumes; Kristal and others (2022) on
employment gaps; Bangerter and others (2014) on stories in interviews; Tannenbaum and
Cerasoli (2013) on debriefs; Pew Research Center (2023) and Hart, Bear and Ren (2024) on
negotiating an offer; Blunden and others (2025) on asking for advice; the US Federal Trade
Commission (2024) and Microsoft (2026) on job fraud and fake interview tasks; Directive
(EU) 2023/970 on pay transparency; LinkedIn's help pages; and Claude Code's documentation
on how the text of a skill is kept when a conversation is compacted.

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

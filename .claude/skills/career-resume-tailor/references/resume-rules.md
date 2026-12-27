# Resume rules: ATS-safe, short, readable

## Contents
- How resumes are actually screened
- Keywords - mirror, do not stuff
- Structure and order
- Summary
- Experience bullets
- Length and readability
- File
- Final checks

## How resumes are actually screened (why these rules exist)

This section is the durable baseline. When `career/trends.md` has a newer, sourced
note on ATS or AI screening, that note wins.

1. **Parsing.** The ATS (Workday, Greenhouse, Lever, Ashby, iCIMS, SmartRecruiters,
   Teamtailor...) extracts text into fields. Tables, columns, text boxes, icons and
   headers/footers get scrambled or dropped. The builder script already produces a
   safe layout - do not work around it.
2. **Knock-out questions and filters.** Location, work authorization, years of
   experience, salary. These reject automatically; the resume cannot fix them, so
   check eligibility before writing.
3. **Search and ranking.** Recruiters search and filter by job title and hard skills.
   Some of the large systems can also grade an application, where the employer has
   turned that on: they compare the resume with the posting's qualifications, one by one,
   and show the recruiter which were found. As their makers describe it, such a grade reads
   the resume - as a rule not the cover letter or the form answers - and it matches
   meaning, so a related term can count. It orders the recruiter's list; the rejecting is
   done by people and by the employer's own filters (point 2). No two systems work alike,
   so take this as a working rule, not as a fact about every employer. A person's
   search stays literal, so exact terms for titles and tools still matter most; repeating
   a word ten times does not help and reads as spam to the human.
4. **Human skim.** Well under a minute, most of it on the top third of page one:
   headline, summary, the latest job's title and first bullets. If the match is not
   obvious there, the rest is not read. (The often quoted "six seconds" comes from one
   small study; measured times run from a few seconds to about half a minute.)

So: make the match obvious at the top, use the posting's exact terms where they are
true, keep it short, and prove claims with numbers.

## Keywords - mirror, do not stuff

- Use the posting's exact wording for things the candidate really has: if they write
  "Stakeholder Management", do not write "working with stakeholders". Give acronym
  and full form once: "Search Engine Optimization (SEO)".
- Each important keyword appears where it carries the most weight: once in the
  summary or headline if central, once in Skills, and in an experience bullet **of a
  job where the master resume shows it was used**. If the master file does not tie
  the skill to any job, it goes in Skills only - do not invent the context. Two or
  three natural mentions are enough.
- Their exact words for hard keywords only (tools, methods, certifications, the job
  title, domain terms) - those are what an ATS and a recruiter search for. Never hand
  back the posting's sentences or its informal and company-made words ("wear many hats",
  "move the needle"): no run of 5+ words copied from the posting or the company's site. A
  recruiter who finds their own sentence in a resume reads it as generated from the
  posting. The checker reports such runs as `echo` warnings (`--vacancy`).
- The job title in the headline may match the posting's title only when the
  candidate has held that title or did that whole job under another title. Real
  titles in the Experience section are not altered.
- Never: hidden or white text, keywords in the file's metadata, a pasted copy of the
  job description, a keyword block with skills the candidate does not have, invented
  tools/metrics/certificates, "currently learning X" unless `candidate.md` says so.
- A missing must-have keyword is information for the user, not a defect to patch.
  There is no coverage percentage to reach.
- Proof stands in the resume itself. For every must-have that the candidate meets, the
  resume holds one plain statement: the posting's term, where it was used and, when the
  posting asks for years, for how long - counted from the dates of the jobs that show it,
  or as the user says. A proof that lives only in the cover letter may never be read: a
  grade of that kind does not look there (above), and a recruiter may not open the letter.

## Structure and order

1. Name, headline, contact line (city + country + time zone, e-mail, phone, LinkedIn when
   the link may stay (see below); add the work arrangement the candidate wants, such as
   "Open to remote", when relevant)
2. Summary - 3-4 lines
3. Skills - 3-5 labeled groups, most relevant group first
4. Professional Experience - reverse chronological
5. Projects - only if they add proof the jobs do not
6. Education, Certifications, Languages

No photo, date of birth, marital status, full street address, "References available
on request", or objective statement.

- The LinkedIn link stays only when the profile is complete and its titles, employers and
  dates equal the resume, or differ only where the user wants them to. A link to an empty
  profile does not help, and one to a profile
  that says something else is a red flag. Take the answer from the line of "Profile
  state" in `candidate.md` that `career-profile-upgrade` writes after it has compared the
  two: "yes" there keeps the link, and "no" with what differs takes it out. "yes, with a known
  difference: <what>, decided <date>" keeps it too: the user knows that the two differ in
  that one point (a job title in its older wording, say) and wants the link
  all the same. That point is no finding for the audit and no reason to ask again; any other
  difference is a new one and takes the link out until the user has decided. When the link goes,
  say so in the summary of the pack, with what differs and that a new comparison brings it
  back. The date of a
  check alone says nothing. A job added, removed or changed in the master file turns that
  "yes" into "no - ... profile not compared yet" at once (write protocol of
  `career-setup`), so no date has to be compared - two changes on one day have the same
  date. Such a "not compared yet", no such line, or no "yes" or "no" with a date in it:
  ask the user now whether the profile shows the jobs, titles and dates of the master
  file, and write the answer on that line with today's date (write protocol of
  `career-setup`) - an agent without a browser has no other way back to the link; when
  nobody knows, the resume goes without the link. Only the link goes: the titles and dates stay
  those of the master file, and neither the profile nor a pack that is already out is
  changed for this. This rule is for the user's own resume: a
  resume built from another person's profile (`career-profile-review`) keeps that
  profile's link.
- A gap between jobs gets no line that explains it: an explanation does not make up for
  the gap. The dates stay true, the summary says the years of relevant experience in
  figures, and a form or an interviewer that asks gets an honest answer.

## Summary (3-4 lines)

Formula: *who you are in their terms* + *years and scope* + *2 strongest proofs that
match their top requirements* + *what you bring to this kind of company*. Written
without "I". No adjectives that cannot be checked ("passionate", "results-driven").

## Experience bullets

- Pattern: **action verb + what + how/with what + measurable result**.
  "Cut onboarding drop-off from 41% to 23% by redesigning the first-run flow after
  12 user interviews."
- Order bullets by relevance to this vacancy, not by chronology or pride.
- Latest/most relevant role: 5-7 bullets. Previous: 3-4. Older than ~8-10 years or
  irrelevant: a single line or title + dates only.
- One or two lines per bullet. One idea per bullet.
- Prefer numbers the candidate has already approved in the master file. Never
  round up or create new metrics. If a number is needed and missing, ask.
- Vary the verbs; avoid "responsible for", "helped with", "worked on".
- Follow the candidate's style preferences in `candidate.md` (for example, which
  numbers they prefer to show).

## Length and readability

- 1 page for up to ~7 years of experience; 2 pages maximum for senior profiles.
  A second page must be at least one-third full - otherwise cut to one page.
- Cut in this order: irrelevant skills → old roles' bullets → duplicate proofs →
  nice-to-have details. Never cut the proof of a must-have requirement.
- Plain words, short sentences, consistent tense (present for the current role, past
  for earlier ones), consistent date format "Mon YYYY - Mon YYYY" with a plain hyphen: some
  ATS imports (Workday among them) split a range only on "-" and drop a date joined by a
  long dash. The builder prints a plain hyphen whatever the JSON says; the checker warns
  about a PDF that still has the long one.
- Text that sounds machine-written lowers trust in 2026: avoid stock phrases
  ("leveraged cutting-edge", "spearheaded synergies"), em-dash chains, and empty
  triads. Concrete nouns and numbers read as human.

## File

- PDF from the builder (text-based) is the default; DOCX only when asked for.
- Under 2 MB: LinkedIn takes uploads under 2 MB, and some ATS (Greenhouse among them) do not
  read a resume over 2.5 MB. The checker warns over 2 MB and fails over 2.5 MB.
- Words are printed as words: letters spaced out for style ("S U M M A R Y") are read as single
  letters, and the checker warns about them.
- File name: `First_Last_Role_Company.pdf` - recruiters download dozens of
  "resume.pdf".
- US/Canada: Letter size and "resume"; elsewhere A4; the word "CV" is fine in
  Europe.

## Final checks

- [ ] Checker: no structural problems (hidden text - white, under 4 pt or off the page - included),
  sections in order, both parsers agree
- [ ] Preview looked at: no orphan lines, no job split awkwardly across pages
- [ ] Top third of page one shows the match with this vacancy
- [ ] Every must-have requirement the candidate meets is visibly proven
- [ ] Titles, employers, dates identical to the master file - and to LinkedIn when the link is in,
  except for the known difference that "Profile state" names
- [ ] Education and certificates as the master file has them; no number or skill without a source
- [ ] Truth pass done: nothing that is not in the master files
- [ ] Disclosure rules respected
- [ ] Spelling checked; no leftover text about a different company

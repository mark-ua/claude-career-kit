# Filtering and scoring

Two stages: **hard filters** decide whether a vacancy is shown at all; the **score**
ranks what is left. Keep them separate - a perfect stack match the candidate cannot
legally take is not an 80, it is excluded.

## Contents
- Stage 1 - hard filters
- Eligibility per region
- Posting check - is there a real job behind it
- Stage 2 - score
- Labels
- One-line rationale

## Stage 1 - hard filters (from `candidate.md`)

Exclude, with a short reason, when the posting clearly states any of:

- location or work-authorization requirements the candidate does not meet in the
  posting's region ("Eligibility per region" below): single-country remote,
  citizenship/clearance, "EU residents only", required relocation, hybrid/on-site when
  the candidate is remote-only;
- an employer, country, market or industry on the candidate's exclusion list. Judge
  this by the employer itself, not only by what the posting says: take the company's
  country from the card, its company page on the board, or one quick lookup, and
  exclude when it is on the list. If the country cannot be established, show the
  vacancy under "Needs checking" and say so;
- the employer the candidate works for now (a job in `master-resume.json` that still runs),
  under any spelling, or an agency's posting that names it: `excluded: current employer`, and
  a line in the run notes, since the user may want to know that it is hiring;
- a required language the candidate does not have at the needed level;
- seniority far from target (internship/junior for a senior, or the reverse);
- pay stated and clearly below the candidate's floor;
- not actually the candidate's profession (same keyword, different field);
- no vacancy behind the posting, or signs of fraud ("Posting check" below);
- closed, expired, or older than the freshness window; duplicates.

If the text is **silent or ambiguous** about eligibility ("Remote", no countries),
do not exclude and do not assume: put it under "Needs checking" and cap the score at
69. Say exactly what must be clarified (for example "contractors outside the EU?").

Exception - national boards. A posting on a national board of an entry in "Search
regions" (`references/regions.md`: DOU and Djinni for Ukraine, the boards in each entry's
table, and a board listed in `candidate.md` with its country in parentheses) that names no
location restriction is taken as open to that country: no cap, no "needs checking" for
eligibility - provided "Eligible to work in / as" covers that country, as an employee or a
contractor. A national board of a country where the candidate has no authorization gives
no presumption: the posting must say that contractors abroad are welcome. Remote boards,
aggregators, LinkedIn, Indeed and company boards are never national boards.

Apply the candidate's preferences exactly as written in `candidate.md`, including
the ones that widen the search rather than narrow it.

## Eligibility per region

A posting's scope is where the employer hires for it, read from the posting (the location
line, "remote within <country>", "must be located in ...", time zones, work authorization,
contractors, the employer's country) - never from the board it was found on. The words that
open or close a posting for each region: `references/regions.md`, "Open here when". Judge
the scope against the regions of this run ("Search regions" in `candidate.md`, or the ones
the request named) and "Eligible to work in / as":

- eligible to work in a country of the entry (citizen, resident, permit): employee roles,
  "remote within <country>", hybrid and on-site there are open;
- only as a contractor or B2B from abroad: open when the posting allows contractors or any
  location ("worldwide", "remote - anywhere", an employer of record); closed when it wants
  "remote within <country>", payroll or W2 only, "must be located in ...", or that country's
  work authorization;
- neither: excluded, unless the posting offers relocation or sponsorship and `candidate.md`
  allows relocation there;
- the vacancy's **Region** is the first entry of the list it is open in; open everywhere:
  the entry "Worldwide remote" when the list has one, otherwise `worldwide`;
- open only outside the list (in a scheduled run: outside every entry of "Search regions", not
  only of this run's): `excluded: outside the regions: <where>`, one line under
  "Screened out"; three or more cards sharing a place are counted in the run notes so that
  the user can add it;
- a country both inside an entry and under "Exclusions - countries / markets": the
  exclusion wins - the job is not open there, and an employer from that country is excluded
  by the employer rule above whatever the job's scope;
- silent or ambiguous ("Remote", no countries): Needs checking, cap 69, as above; the Region
  column shows the best reading with "?" ("Europe?").

## Posting check - is there a real job behind it

Two kinds of postings cost effort or do harm: an ad that nobody is hiring for (left open,
kept to collect resumes, a frozen role) and bait for a fraud. Check every posting that is
read in full. All the signs below can be seen on the posting, in the answer of `history.py`
and on public pages. Write what was seen ("posted 70 days ago, not on their careers page"),
never a verdict on the company.

**No vacancy behind it**

- Excluded, `excluded: no current vacancy`: the text says of this posting itself that no
  role is open now - it collects applications for a talent pool or for "future openings",
  or it carries a line such as "not for a current vacancy" (some places now require a
  posting to say whether a vacancy exists; a line that it does counts for the posting). A
  general sentence of the company about itself ("we are always looking for talented
  people") under a posting for a named role is not such a sign.
- Named under "risks" as `stale?` with the signs seen. Each line below is one sign:
  - age: first posted 60 or more days ago. The first date counts - the one the board shows,
    or an earlier day on which the kit saw the same job. `history.py` answers `seen` or
    `reopened` with the key of that earlier posting, not with a date: when it is the same
    job (title, company and place agree), take `first_seen` of that key from `seen.json` -
    the job is at least that old. A day of contact with the company, or the first sight of
    another role there, says nothing about this posting. A posting that the board marks
    reposted, republished or evergreen is judged by its first date too, and counts here,
    once, when that date cannot be found: a new date on an old job is not a fresh posting;
  - not on the company's own careers page, when that page was read anyway - no lookup is
    made for this sign alone, and being there does not clear a posting;
  - wording that fits any team: no product, team, manager or place of work named;
  - an agency's ad that names no client. One fact is one sign: the team that such an ad
    cannot name is not counted a second time;
  - a hiring freeze or layoffs at the company in the last three months, when a lookup was
    made anyway.
- Two or more of these signs: the vacancy is not among the 1-3 suggested first, takes the
  fast lane of `career-apply` only when the user, told the signs, asks for it, and its row
  says what to check before a pack is built (the role on the company's own page, a
  recruiter to ask). The score stays as it is: it says how
  well the job fits, not whether it is open. One sign alone is common - a senior role often
  stays open for two months.
- "Closed" needs proof: the page says so, the deadline has passed, or the address answers
  404 or 410 or leads back to the list of jobs. A page that did not load is unreachable, not
  closed: the card stays `unread` and is tried again.

**Fraud**

- Excluded, `excluded: scam signs: <which>`, and named in the run notes, so that the user
  knows the ad when it comes back - any one of: a payment, deposit, fee or cryptocurrency
  asked from the candidate; paid "tasks" such as rating, liking, "boosting" or "optimizing"
  apps or products; identity, tax or bank details wanted before a written offer; money or
  parcels to pass on; software to install, code to run or a command to paste before the
  employer is confirmed; an offer without an interview; an address to apply at, or a sender,
  on a domain that poses as the employer's (a letter or a word off the known one).
- Named under "risks", and the vacancy goes to "Needs checking": first contact by an
  unexpected text or messenger message; a push to leave the board for a messenger at once; a
  free-mail address for a company that has its own domain, or another domain that belongs
  neither to the employer, nor to the agency the posting names, nor to a hiring system
  they use; pay far above the market for
  vague duties; pressure to decide today; a form that collects personal data on a site
  that is neither the employer's nor its hiring system; a recruiter's profile that is new
  or almost empty.
- A domain counts as the employer's when the company's known site links to it, or when
  the board's page about the company and the posting agree on it. A hiring system counts
  when the employer's own careers page uses it. An address that differs from the known one
  by a letter or a word is not the employer's until that is confirmed.
- The same signs hold for a message from a recruiter and for a test task: `career-apply`
  checks them when an answer comes (`.claude/skills/career-apply/references/outcomes.md`).

## Stage 2 - score (0-100)

| Component | Points | How to judge |
|---|---|---|
| Role and seniority | 25 | Title and responsibilities match a target role at the right level (25); adjacent role or one level off (12-18); stretch (≤10) |
| Stack and requirements | 30 | Share of **must-have** requirements covered by the candidate's *confirmed* skills. All: 30. Each missing must-have: −5 to −8 depending on how central it is. Nice-to-haves add up to +3, never above 30 |
| Eligibility and terms | 20 | Explicitly open to the candidate in the posting's region (country and contract type) (10); employment type and schedule fit preferences (5); pay stated and at/above target (5), not stated (2), below target but above floor (1) |
| Domain | 10 | One of the candidate's interest domains or a domain they have worked in (8-10); neutral (5); a domain they would rather avoid (0-2) |
| Edge | 15 | The role wants the candidate's differentiators (from `candidate.md`), offers growth they are looking for, or the company quality is evidently high (product, funded, good reviews). Evidence required for each point |

Rules:

- Count a skill as covered only if it is in the confirmed skills of the master
  files. Skills on the "do not claim" list count as missing even if related.
- Years-of-experience requirements: within 1 year short is fine; more is a
  missing must-have.
- Do not reward keyword overlap by itself; a posting that lists 30 technologies is
  judged on its real must-haves.
- Stay calibrated: most postings land between 40 and 75. A score above 85 means
  "apply today".

## Labels

| Score | Label | Where it goes |
|---|---|---|
| 85-100 | strong | Recommended |
| 70-84 | good | Recommended |
| 55-69 | worth a look | Recommended (lower part) or Needs checking |
| < 55 | weak | Screened out, one line |

## One-line rationale

For each recommended vacancy write: the two strongest matches, then the main gap or
risk. Example: "Senior role on a B2B product, design-system ownership · needs
motion design (gap), salary not stated".

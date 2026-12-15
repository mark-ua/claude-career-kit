# Filtering and scoring

Two stages: **hard filters** decide whether a vacancy is shown at all; the **score**
ranks what is left. Keep them separate - a perfect stack match the candidate cannot
legally take is not an 80, it is excluded.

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
- a required language the candidate does not have at the needed level;
- seniority far from target (internship/junior for a senior, or the reverse);
- pay stated and clearly below the candidate's floor;
- not actually the candidate's profession (same keyword, different field);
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
- open only outside the list: `excluded: outside the regions: <where>`, one line under
  "Screened out"; three or more cards sharing a place are counted in the run notes so that
  the user can add it;
- a country both inside an entry and under "Exclusions - countries / markets": the
  exclusion wins - the job is not open there, and an employer from that country is excluded
  by the employer rule above whatever the job's scope;
- silent or ambiguous ("Remote", no countries): Needs checking, cap 69, as above; the Region
  column shows the best reading with "?" ("Europe?").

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

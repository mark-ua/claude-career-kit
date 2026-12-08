# Claude Career Kit

Claude Code skills for a job search, from the first search to a sent application. They
help you get a profile recruiters can find, fresh vacancies ranked by real fit, a resume
tailored to each job, interview prep, and applications that leave only after your yes.
Everything works from one private folder of facts about you.

The kit works in any language. Claude answers in the language you write in, and
English is the default.

## What's inside

| Skill | What it does | Try saying |
|---|---|---|
| `career-setup` | Collects your facts from a resume, your LinkedIn or a short interview into a private `career/` folder. The skills for your own job search read from it | "Set up the career kit for me" |
| `career-profile-upgrade` | Audits your LinkedIn and Indeed profiles for recruiter and ATS search, proposes changes, and applies the ones you approve in your own browser | "Check my LinkedIn" |
| `career-job-hunt` | Searches LinkedIn (Jobs and your connections' posts), Indeed, DOU and Djinni for fresh vacancies and ranks them by fit. Each result has a link, score, stack, domain and risks. Leaves out what you already applied to or turned down | "Find fresh jobs for me" |
| `career-resume-tailor` | From a vacancy link, builds an ATS-safe PDF resume, a cover letter, a study list and a brief on the company and its CEO. Runs a mock interview on request | "Tailor my resume to this job: <link>" |
| `career-apply` | Runs the whole path: finds vacancies, prepares a pack for the ones you pick, shows exactly what would be sent, and after your yes sends the resume and letter through the company's own site, Gmail, LinkedIn, Indeed or Djinni (direct channels first), or hands you everything ready to send. Keeps a log and refuses repeats it knows about. Keeps one tracker of vacancies, applications and answers | "Find jobs and apply", "They replied, update the tracker" |
| `career-profile-review` | Helps someone else. From their LinkedIn PDF it makes a personal update plan with ready-to-paste texts, plus an ATS-safe resume. It needs no access to their account | "Make an update plan and a resume from this LinkedIn PDF" |
| `career-kit-share` | Packages a clean copy of the kit for a friend and checks that none of your personal data is in it | "Prepare a copy of the kit for a colleague" |

## The path of one application

```mermaid
flowchart LR
    A[Find] --> B{You pick}
    B --> C[Prepare resume,<br/>letter, study list]
    C --> D{You approve<br/>the exact package}
    D --> E[Script checks]
    E --> F[Send one]
    F --> G[Log and track]
    E -. refused .-> C
```

1. **Find.** Claude searches the job boards and shows a ranked, numbered list.
2. **You pick** the numbers. Nothing leaves your computer yet.
3. **Prepare.** For each pick: a tailored PDF resume, a cover letter, a study list and a
   company brief.
4. **You approve** the exact package: channel, recipient, text, file, form answers.
5. **Send**, one at a time. A script refuses a package that changed after your yes, a
   known repeat, a resume that failed its checks, or your current employer.
6. **Log and track.** What was sent, where and when. One file,
   `career/applications/tracker.md`, then shows the vacancies that wait for your decision
   and every application: its status, the latest news, the next step and the date it is
   due. Show Claude an answer ("they replied, update the tracker") or edit the file
   yourself. After 10 days without an answer Claude offers a short follow-up where there is a
   thread to write in - e-mail, a LinkedIn conversation, a Djinni chat (at most two per
   application, each with your yes); after 45 days it offers to close the row, and after
   an interview it offers a thank-you note. When an answer sets a date for a call or an
   interview, Claude offers to put it in your calendar with a reminder that morning - the
   employer's own invitation first, otherwise a standard `.ics` file that Calendar, Outlook
   or Google Calendar imports after your yes.

This is a tool for a few careful applications, not for mass applying. `career-apply` is
new in 2.1.0 and should be treated as a beta: it was reviewed in several passes but has
had only a couple of real runs. Sending through company sites, LinkedIn, Indeed and
Djinni and running on Windows have not been tested. Watch the first one closely.

## How it works

```
your kit folder/
├── README.md, CLAUDE.md
├── .claude/skills/          the skills (no personal data)
└── career/                  YOUR data: stored only on your computer, ignored by git
    ├── candidate.md             goals, preferences, what may and may not be said
    ├── master-resume.json       every job, bullet and skill: the "truth bank"
    ├── trends.md                current hiring trends, refreshed about monthly
    ├── resume/                  your general resume
    ├── profiles/<platform>/     profile snapshots, change log, metrics
    ├── job-search/              search reports, saved postings, jobs already seen
    ├── applications/tracker.md  vacancies to decide on, applications and their progress
    ├── applications/<date>_<company>_<role>/
    │                            resume, letter, prep, send log and progress for one job
    └── reviews/<date>_<name>/   profile reviews you made for other people
```

Every skill for your own job search reads the same two files, `candidate.md` and
`master-resume.json`. A tailored resume, a profile edit and a job score therefore all
rest on the same facts. (`career-profile-review` takes its facts only from what the
other person sent.)

Tailoring selects, orders and words what you have really done. It never invents
experience: a skill you don't have goes on your study list, not into the resume.

## Quick start

1. Install **Claude Code** (desktop app or CLI). For the browser skills, also install
   the [Claude in Chrome](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn)
   extension in Google Chrome or Microsoft Edge. In the CLI, connect the browser by
   starting `claude --chrome` or with the `/chrome` command
   ([setup guide](https://code.claude.com/docs/en/chrome)).
2. Get the kit:

   ```bash
   git clone https://github.com/mark-ua/claude-career-kit.git
   ```

   Or download the ZIP from the green **Code** button and unzip it.
3. In Claude Code, open **the folder that contains this README**. The skills live in
   the hidden `.claude` folder next to it, so opening a folder one level up won't
   find them.
4. Say **"set up the career kit for me"** or run `/career-setup`. Claude asks for
   your resume or LinkedIn and a few questions: target roles, where you can work,
   pay, exclusions, and what must stay confidential. Then it creates your `career/`
   files.
5. Use it. For example:
   - "check my LinkedIn" (or `/career-profile-upgrade linkedin`)
   - "find fresh jobs for me" (or `/career-job-hunt`)
   - "tailor my resume to https://..." (or `/career-resume-tailor <link>`)
   - "apply to 1 and 3" after a search (or `/career-apply 1 3`)
   - "where do my applications stand?" (or `/career-apply status`)
   - "run a mock interview for that job"

To update the kit later, run `git pull` in the cloned folder, or download the ZIP
again and unzip it over the old one. Neither touches your `career/` folder.

**Coming from version 1.x?** In version 2 four skills got the `career-` prefix. If you
unzip over an old copy, delete the folders `profile-upgrade`, `resume-tailor`,
`job-hunt` and `profile-review` from `.claude/skills/` so that you do not have each
skill twice. `git pull` removes the old files for you.

## Requirements

- **Claude Code**, desktop app or CLI. It needs a Claude subscription or an API
  account.
- **[Claude in Chrome](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn)
  extension**, for `career-profile-upgrade`, `career-job-hunt`, sending with
  `career-apply`, and `career-resume-tailor` when a posting is behind a login. It needs
  a paid Claude plan: if Claude Code is signed in with an API key, the browser
  connection stays off. It does not work from WSL. Claude works in your Chrome, in
  sessions you are already signed in to. It doesn't type passwords or pass "I am not
  a robot" checks; you do those.
- **Python 3.10 or newer**, to build the PDF resumes and plans and to check them before
  anything is sent (`python3` on macOS/Linux, `py -3` on Windows). Setup installs the
  dependencies after you agree. On a Mac, the `python3` that comes with Apple's developer tools can be 3.9: install
  a current Python from python.org or Homebrew. On Windows, if `py` is not found, use
  `python`.
- **On Linux**, one of these fonts: Liberation Sans, DejaVu Sans, Noto Sans or Arimo.

## Know this before you start

- **Account risk.** LinkedIn's terms prohibit software that automates activity on the
  site, and Indeed and job boards have similar rules. The skills work at low volume,
  one page at a time, with no bulk actions. It is still automation, though, and an
  account restriction can't be ruled out, so using the browser skills is your
  decision. Some uses don't need your accounts on these sites at all:
  `career-profile-review`, `career-resume-tailor` with a pasted posting (both may
  search the public web), and `career-setup` from a resume file.
- **Your data is stored locally.** `career/` is in `.gitignore`. Claude reads these
  files while it works, so their content goes to Claude like the rest of the
  conversation. If the kit folder sits in iCloud Drive, OneDrive or Dropbox (including
  a synced "Documents" folder), that cloud gets a copy too. Keep the kit somewhere
  else if you don't want that.
- **Nothing is published without your yes.** Before a profile edit, Claude shows the
  before and after and waits for you, unless you asked for one specific entry and gave
  all its details. Afterwards it rereads the page to verify.
- **Nothing is sent without your yes.** Only `career-apply` sends, and only after you
  have seen the recipient, the exact text, the files and the form answers. Only the
  resume and the letter go out; your prep notes stay with you. Forms that need an
  account, sign-ins, security checks and sensitive questions are left to you.
- **Truth only.** No invented skills, titles, dates or numbers.

## Helping someone else

`career-profile-review` is for helping a friend, colleague or follower. Ask them for:

1. their LinkedIn profile as a PDF. On their own profile page it's under
   **Resources** or **More** → **Save to PDF** (the button name varies);
2. the role they are aiming for, and where and how they want to work;
3. anything that must not be mentioned, for example because their current employer
   can see the profile.

Tell them that Claude, an AI assistant, will read what they send.

Claude makes two files in `career/reviews/<date>_<name>/`:

- **a LinkedIn update plan**: what to change, where to find it in LinkedIn, and
  ready-to-paste texts with character counts. It comes as a PDF to read and a DOCX to
  copy from;
- **an ATS-safe resume** built from their profile.

Facts that are unknown are left as [placeholders] for the person to fill in or
delete, so nothing is made up. You send the files yourself, and you can delete the
folder when you're done.

## FAQ

**Do I need LinkedIn Premium?** No.

**Does it work for other professions and countries?** Yes. Roles, keywords, work
format and exclusions come from your `candidate.md`. Search patterns are ready for
LinkedIn, Indeed, DOU and Djinni. For other boards, Claude uses their own filters.

**Which language does it speak?** The one you write in, with English as the default.
Resumes and profile texts are in English unless a posting or profile is in another
language.

**How do I add a new fact about myself?** Tell Claude, for example "remember that I
have experience with X" or "add certificate Y to my profiles".

**Does it remember what I skipped?** Yes. A search leaves out the jobs you applied to, were
rejected for or turned down, on any board, and says where you were in contact with a
company before. Turn a vacancy down with a reason ("skip 3, too much travel"): the
reason is used when the next vacancies are scored.

**Can the search run every day?** Yes. Ask Claude to schedule it ("run the job search every
weekday morning"). It can also run several times a day, and a site with stricter limits
can be kept to one of those runs: tell Claude how often, and it notes this in
`career/candidate.md`. A scheduled run searches, writes the report and adds new vacancies to
the tracker; it never sends anything. It needs the Claude app and Chrome to be open.

**Can it catch new vacancies faster?** Good roles often close within a day or two. Two
things help, and Claude can set both up on request:
- a **watch list** in `career/candidate.md`: the job boards of companies that rarely open a
  fitting role. Every search reads them through their public APIs (Ashby, Lever,
  Greenhouse, Workable and others), so a role is seen the day it opens;
- a **pulse**: a short check every hour or so between the full searches. It reads the
  public RSS feeds you name (DOU, Djinni) and the watch list without a browser or any
  account, scores only what is new, and sends a notification for strong matches. LinkedIn
  and Indeed stay with the full searches.

A fresh strong match can then take the **fast lane** in `career-apply`: the resume and
letter go out first, still audited and only after your yes, and interview prep comes when
an interview is agreed.

**Can I edit the tracker?** Yes. Claude and its script keep your text; notes belong in the
Progress and Next step columns. Keep the three tables, their columns, the IDs and the
English status values: the script finds the rows by them. Headings and notes can be in
any language. To drop a vacancy set its status to `skipped` or `closed` instead of
deleting the row.

**How do I share the kit?** Send the GitHub link. Or say "prepare a copy of the kit"
to get a zip without your data.

## License

MIT, see [LICENSE](LICENSE). This project is not affiliated with LinkedIn, Indeed,
DOU, Djinni or Anthropic.

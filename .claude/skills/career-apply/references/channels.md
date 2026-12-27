# Channels

The steps below describe how the sites normally work. They have not been checked
against every layout: if the page looks different, stop and read it again, and if it
is still unclear, hand off. Never press a final button you are not sure about.

## Contents
- Choosing
- Common to every channel
- Extra files
- Gmail, and follow-up by e-mail
- Company site
- LinkedIn Easy Apply
- LinkedIn message
- Indeed
- DOU and Djinni
- Manual

## Choosing

Before a cold application look for a person the user knows at the company
(`references/warm-path.md`); an application that a contact passes on goes as that file says.
Use the channel the posting explicitly asks for. Otherwise look at the company's own
careers page first (find it with a web search for the company name plus "careers"; check
that the domain is the company's) and take the first that is available:

| Situation | Channel (`application.json` → `channel`) |
|---|---|
| the same vacancy on the company's site, with a form that needs no account | `company-site` |
| an address for applications in the posting or on the company's site (jobs@, careers@, hr@, a named recruiter) | `gmail` |
| Djinni's on-site response, the user is signed in there | `djinni` (see "DOU and Djinni") |
| LinkedIn "Easy Apply" | `linkedin-easy-apply` |
| Indeed's own apply form | `manual` (hand off; `indeed` only as "Indeed" below says) |
| LinkedIn, the poster is shown and can be messaged free of charge | `linkedin-message` |
| anything else: an account is required, DOU's on-site response | `manual` (hand off) |

A general address (info@, support@, sales@) is not a channel for applications unless the
company says so. An address found only on a job board's page about the company is confirmed
on the company's own site first: such addresses often reach nobody. Say at yes 2 when the company asks for its form but gets an e-mail:
some companies read only their hiring system.

One vacancy, one channel.

## Common to every channel

- Set the text of a field in one operation, then read it back: editors can drop line
  breaks or characters.
- **Files:** find the file input with the page-reading tools and use the extension's
  file-upload tool with the absolute path (macOS `/Users/...`, Windows `C:\...`).
  Do not click "Attach" or "Upload": that opens a system dialog the extension cannot
  see. Wait until the page shows the file name and the upload is finished. If the tool
  refuses the path or finds no input, the user attaches the file by hand. Attach every file
  the package lists - the resume, then each extra file - and no other.
- Close nothing that asks "Discard?" or "Leave site?"; tell the user instead.
- Boxes ticked in advance ("Follow company", newsletters, job alerts): untick them.

## Extra files

A message on top of an application (a follow-up, a reply, a thank-you note: a folder
`<folder>_followup`, `_followup2`, ...) may carry files besides the resume when the user asks
for them: a portfolio, a work sample, an overview of a project. Only in a message (`gmail`,
`linkedin-message`, or `manual` for a chat the user writes in); an application itself sends
the resume and the letter only.

- Copy the file into the package folder and list its name in `extra_attachments`. PDF or
  DOCX only. A name that looks like a private note (prep, notes, interview, study, brief,
  vacancy, cover letter, fit analysis; a case study is fine) is refused: name the file for
  what it is, such as `Northwind_Checkout_Redesign.pdf`. The resume goes in `attachments`,
  never here.
- `check` reads the file against `forbid.json`: its words, what goes out with it unseen - the
  properties (title, author, company, XMP packets, the earlier properties a PDF keeps after
  an update), comments and their authors, tracked changes, field codes, picture descriptions,
  bookmarks - and where its links lead (what the programs that made the file write about
  themselves, such as their names and IDs, does not count). It refuses a local path
  (`/Users/...`, `C:\Users\...`, `/Volumes/...`, a `file:` or `smb:` link) in the properties
  or link targets, an e-mail address in the properties or comments (an address shown on the
  page or in a `mailto:` link is fine), a file embedded in it, and the resume (a copy, the
  other format, or the title the kit gives a resume). A path printed on a page - a header or
  footer that the browser adds when it prints - comments, tracked changes, a file with little
  readable text, a file that looks like a resume (the candidate's name with "Experience" and
  "Education" headings: an About page, or a resume that belongs in `attachments`) and e-mail
  files over 25 MB in all are notes: look at every page. Fix a refused file where it was made
  (clear its properties, accept the changes, export it again) and tell the user what changed;
  a private note under a new name is still a private note.
- The package at yes 2 names each file with its link, and a PDF's page count ("Also
  attached"); the audit reads each one in full. A changed file is a new package: new code,
  new yes.

## Gmail (`gmail`)

1. Open `https://mail.google.com/`. Read which account is open. It must be the address
   on the resume or the sending address in `candidate.md`. Several accounts may be
   signed in: never send from a work or school account. A different account → stop and
   ask the user to switch.
2. Search Sent for the recipient's address: an earlier application to the same role
   means stop and ask - unless this package is a message on top of that application
   (see "Follow-up by e-mail" below).
3. Compose. Fill To, Subject, body; leave Cc and Bcc empty. Attach the PDF and each extra
   file the package lists. Never put personal data or text in a URL (`?to=...&body=...`):
   type it into the fields.
4. Read back From, To (autocomplete may have replaced the address), subject, body and
   attachments. A signature Gmail adds by itself is part of the message: if it was not
   in the approved text, show it or remove it.
5. Send once. Before running `finish`, wait about a minute and look at Sent and then at
   the inbox and Spam. The message in Sent is **not** proof of delivery: it appears there
   even when the mail is refused. Any failure notice from the mail system ("Delivery
   Status Notification (Failure)", "Address not found", a group that does not exist or
   is not open to posting) → `failed`, with the reason as evidence. No notice →
   `sent`, evidence: the message in Sent with the attachment, no failure notice so far.
   A notice can also come later. A "Delay" notice is not a failure; Gmail keeps trying.
6. After a bounce do not send to a second address found on the site on your own: say
   what failed, then suggest the next channel (the posting's own reply form, usually a
   hand-off). It needs a new package and a new yes 2.

Gmail saves a draft as soon as text is typed. If the message is not sent, say that a
draft remains. Attachments over 25 MB are not accepted; a resume should be far below
1 MB.

### Follow-up by e-mail

A follow-up or another message on top of an application answers the application's own
e-mail, so the thread stays together. Steps 1, 4, 5 and 6 above apply; instead of step 2
and 3: find that e-mail in Sent (the recipient and subject from the application's
`application.json`), open it, press Reply (not Reply all, not Forward), keep the subject
Gmail fills in ("Re: ..."; the package's `subject` is that text), check that To is the
same single address, type the body and attach the resume and each extra file the package
lists. The earlier e-mail is shown quoted under the reply: leave it, and say at yes 2 that
it goes along quoted. If the earlier e-mail cannot be found in Sent, stop and ask; do not
start a new thread on your own.

## Company site (`company-site`)

1. Open the vacancy on the company's site or the hiring system it links to
   (Greenhouse, Lever, Workable, ...). Check company, title and that it is open; put
   the page's address into `recipient.source`.
2. Account required, CAPTCHA, or a required consent → hand off. For a consent that
   only the user can give, fill in the rest and leave the box and the submit button to
   them.
3. After the user agreed to open the form (stage 4), fill it in **without submitting**.
   Questions: same rules as Easy Apply, step 3. Resume upload: "Files" above. If the
   site fills fields in from the resume by itself, check every one.
4. Put the answers into `application.json`, `check`, the audit, package, yes 2, `begin`,
   Submit once. Evidence: the confirmation page. An e-mail confirmation may come later.

## LinkedIn Easy Apply (`linkedin-easy-apply`)

Limits for LinkedIn in `candidate.md`, with a usage log if it names one, apply to every
step below and to LinkedIn messages.

1. Open `https://www.linkedin.com/jobs/view/<id>/`. An "Applied" mark → stop. "Apply"
   with an external arrow leaves LinkedIn → `company-site`.
2. After the user agreed to open the form (stage 4), press Easy Apply and go through
   the pages **without submitting**. Contact data: compare with the resume. The e-mail
   is a list and the one selected may not be the one on the resume: choose the resume's
   address. Resume: check that the tailored PDF is the selected one - earlier files may be
   offered first. Seen in November 2026: the page has no file input until "Upload resume"
   is pressed, and pressing it opens the system dialog. So the user presses it and picks
   the file; give them the path, then go on. "Next" and "Review" do not submit.
3. Answer from the candidate files. Unknown, sensitive or legal questions → ask the
   user. "Years of experience with X": the number the master resume proves; 0 is an
   honest answer. Work authorization and sponsorship: exactly as in `candidate.md`.
   Salary: the figure from `candidate.md` only if the user agrees to state it here.
   A preselected answer is checked like any other. A required letter *file* → ask the
   user; only the resume is uploaded.
4. On the review page untick "Follow <company>". Put every answer into
   `application.json`, run `check` and the audit, show the package, and wait for yes 2.
5. After `begin`: Submit once. Evidence: "Application submitted", or the job in
   My Jobs → Applied.

Closing the form asks "Save this application?" (Discard / Save); uploaded files are not
kept either way. In a form you opened and did not submit, ask the user which. A new
question on the last page changes the package → new yes.

## LinkedIn message (`linkedin-message`)

- Only to the poster shown on the vacancy ("Meet the hiring team"), an existing
  connection the user named, or someone already in a conversation with the user.
  Opening a person's profile shows them the visit: ask first, or write from the
  vacancy page.
- Before the package is built, read on the page whether this person can be written to free
  of charge now (a first-degree connection, or a profile open to messages): the state of the
  connection decides whether this channel exists.
- If the button costs an InMail credit or asks for Premium, stop. A connection request
  is not a message: do not send one unless the user asks for it as its own package
  (the note is limited to 200-300 characters).
- Read the earlier conversation first; if HR already answered or declined, stop and
  ask.
- Paste the short form, attach the PDF and each extra file (if the conversation takes no
  files, leave `attachments` and `extra_attachments` empty and say so in the package), read
  back the name at the top, send once. Pressing Enter may send: insert line breaks with the
  text in one operation. Evidence: the bubble with time and files in the conversation.
- If the vacancy also has Easy Apply, that is normally the better channel: a message
  alone may never reach the company's hiring system.

## Indeed (`indeed`)

Indeed's terms (Site Rules, last updated September 2026) forbid submitting job applications
"by automated means, in bulk or otherwise, other than by automated tools that the Site
explicitly offers", and its connector for AI assistants has no tool that applies. So the
default is a hand-off: the package is prepared, audited (where a REVIEWER is available) and
shown as always, handed over with no `approve` (career-apply, stage 5), and the user opens
the vacancy and submits it (channel `manual`). Only when the user has been told this and
still asks for it: channel `indeed`, one application, the steps below.

1. Open the vacancy from the search page's side pane (see
   `.claude/skills/career-job-hunt/references/sources.md`). "Applied" → stop. "Apply on
   company site" → `company-site`. Security check → hand off; never try to pass it.
2. Check the signed-in account. After the user agreed to open the form (stage 4), press
   "Apply with Indeed" (it opens a new tab, `smartapply.indeed.com`) and go through the
   pages **without submitting**. With a filled-in profile the form can open directly on
   the review page: "Submit your application" is then one click away and the resume
   already chosen is the profile's own one. Press nothing before step 3 is done.
3. Resume: choose the tailored file **for this application**: Edit next to Resume → "Use
   a different resume" opens a dialog that has a file input. If the page says the
   upload replaces the resume stored in the profile, stop and ask: the stored one is
   looked after by `career-profile-upgrade`.
4. Questions: same rules as Easy Apply, step 3. Employer questions are often pages
   long and may include assessments: those are the user's.
5. Review page: the resume shown must be the tailored one. The page says that submitting
   accepts Indeed's terms and sends the data to the employer, possibly in another country,
   and may mention calls or text messages: quote that in the package → audit → yes 2 →
   `begin` → Submit once. Evidence: "Your application has been submitted", or the job
   under My jobs → Applied. Closing an unfinished form is blocked by a leave-page
   question: leave the tab to the user.

## DOU and Djinni (`dou`, `djinni`)

**DOU.** Its application rules (`https://dou.ua/applications-rules/`, November 2026)
forbid automated application tools and giving others access to the profile to apply;
the stated penalty is a blocked profile. So the default is that the user presses Apply.
Only when the user has been told this and still asks for it: channel `dou`, one
application, the steps of "Company site" with the same yeses. Read the vacancy page first:
the Apply button may be inactive, for example until private messages are enabled in the
DOU profile. Name the setting and change it only on the user's yes.

**Djinni.** Its terms page had no rule about this in November 2026 (it speaks to
employers). With the user signed in by themselves: channel `djinni`, the steps of "Company
site". Not signed in, the form has no file field and takes an e-mail: do not use it; ask
the user to sign in, or hand off.

**Any other board** has no channel of its own: hand off.

## Manual (`manual`)

Prepare everything the same way, show the package and its code, ask whether to hand it
over, then hand off:
`outbox.py handoff <folder> --code <code shown> --evidence '<why>'` (career-apply, stage 5).
When the user reports that they sent it, run `finish --status sent --evidence "user reported"`,
with `--sent-on <YYYY-MM-DD>` when that was another day.

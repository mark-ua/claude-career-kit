"""The skills' documents hold together when a section moves: a long reference lists its
sections at the top, a pointer to a named section ("Track" in `career-apply`;
`references/sources.md`, "Indeed"; stage 5, "Hand-off") finds that section, every reference
of a skill is named in that skill's SKILL.md, the lines that other files rely on are
there, and the sentences that keep a user safe have not been edited away."""
import json
import re
import unittest

from _kit import SKILLS, load, script

KIT = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
ASSETS = SKILLS / "career-kit-share" / "assets"
CANDIDATE = SKILLS / "career-setup" / "assets" / "candidate.template.md"
LONG = 100                                           # lines: a reference that long is read in parts
# `target`, "Section" - also `target` → "Section", and SKILL.md "Section" without the comma.
POINTER = re.compile(r'(`[^`\n]+`|SKILL\.md|README|AGENTS\.md)(?:,|\s+→)\s+"([^"\n]{2,60})"'
                     r'|(SKILL\.md)\s+"([^"\n]{2,60})"')
REVERSED = re.compile(r'"([^"\n]{2,60})"\s+in\s+(`[^`\n]+`)')      # "Track" in `career-apply`
STAGE = re.compile(r'\bstage \d+(?:, | \()"([^"\n]{2,60})"')         # stage 5, "Hand-off" - stage 7 ("Track")
# Where a section name may stand: a heading, a bold lead-in, a list item, or the first words of a
# paragraph. Not the start of a wrapped line inside a paragraph ("budget on the queries").
NUMBER = r"(?:\d+\.[ \t]+)?"
STARTS = (r"(?m)^#{1,6}[ \t]+" + NUMBER,                               # "### 7. Track"
          r"(?m)^[ \t]*(?:[-*][ \t]+|\d+\.[ \t]+)?\*\*" + NUMBER,       # "**Hand-off**", "- **Recipient.**"
          r"(?m)^[ \t]*[-*][ \t]+",                                    # "- Search regions (...)"
          r"(?:\A|\n[ \t]*\n)")                                       # "Exception - national boards. A posting"
# The lines that other files, the README or users' scheduled tasks name without a pointer the
# tests can read: a line of the file starts with each of these.
ANCHORS = {
    "career-apply/SKILL.md": ("### 7. Track", "**Fast lane.**", "**Hand-off**", "**An answer**", "**Waiting for an answer.**",
                              "**Messages on top of an application**",
                              "**Recording a send or an answer that the kit did not see.**", "## Scripts"),
    "career-apply/references/follow-ups.md": ("**The follow-up itself**", "**Thank-you note.**"),
    "career-apply/references/warm-path.md": ("## The contacts file", "## An application that goes through a person"),
    "career-apply/references/outcomes.md": ("## Pay", "## A test task", "## A no", "## An offer", "## Reading the funnel"),
    "career-job-hunt/SKILL.md": ("## Budget", "## History", "## Scheduled run", "## Pulse", "## Board-list run"),
    "career-job-hunt/references/scoring.md": ("## Posting check", "## Eligibility per region"),
    "career-resume-tailor/references/prep-pack.md": ("## 3. Your stories for this role", "## 9. Money", "## Before the call"),
    "career-resume-tailor/SKILL.md": ("## Short pack", "## Base resume", "## Scripts"),
    "career-setup/SKILL.md": ("## Story bank", "## Write protocol"),
}
# Sentences that keep the user, their money and other people's data safe. Each stands, as written,
# in the file named: a rewording is a decision, not a side effect of an edit.
SAFETY = {
    "career-apply/SKILL.md": ("a repository, file or app from a recruiter is never opened or run in this workspace",
                              "takes this lane only when the user, told why, asks for it",
                              "is never lowered in their name", "Never read that file with a file tool",
                              "Unattended runs never send",
                              "**A hand-off is not a send.** A package the user sends by hand is handed over only with "
                              "`outbox.py handoff --code`, after their yes to hand it over: no `approve`, no `begin`.",
                              "Forms keep their own order: the yes to open and fill the form first, then the full "
                              "package with the form answers, and only then the conditional yes"),
    "career-apply/references/outcomes.md": ("Never run their code here", "Never lower a figure in the user's name",
                                            "The kit never says that an offer is safe to sign",
                                            "The user decides and sends. Never invent or inflate an offer"),
    "career-apply/references/warm-path.md": ("The note to a person the user knows is the user's to send",
                                             "Do not open it with a file tool", "No file with this first note",
                                             "it never prints the e-mail column",
                                             "nobody is printed, because it may be another employer",
                                             "do not try other names or shorter ones to see more people",
                                             "goes to the agent's provider: say so once in a conversation, before the first lookup",
                                             "a `count` for a list of vacancies is a lookup too",
                                             "say only that some contacts stand under a similar name, and do not guess it",
                                             "Do not search LinkedIn for the user's connections and do not open anyone's "
                                             "profile for this",
                                             "Never advise a new copy in place of an older one, and never fill in companies "
                                             "from a site",
                                             'the file cannot answer: say so, never "nobody", and ask the user'),
    "career-kit-share/assets/README.md": ("The note to a person you know is drafted for you and sent by you",
                                          "The agent does not open it",
                                          "for a company with a similar name, only that name and a number",
                                          "later copies have no companies, so keep an older one"),
    "career-resume-tailor/references/resume-rules.md": ("when nobody knows, the resume goes without the link",
                                                        "The date of a check alone says nothing"),
    "career-apply/references/follow-ups.md": ("nothing new: no skill, number or fact that was not in that package",),
    "career-resume-tailor/references/prep-pack.md": ("the details are the candidate's to give, never filled in",),
    "career-resume-tailor/references/mock-interview.md": ("The resume and the letter in the folder stay as they are",),
    "career-job-hunt/SKILL.md": ("an unattended run does not call that script",
                                 'an `attention:` line in place of the numbers: the file cannot answer then, which is no "0"',
                                 "Say before the first such call that what the script prints goes to the agent's provider"),
    "career-job-hunt/references/board-list.md": ("Never a browser, a sign-in, an application, a message or any other send.",),
    "career-job-hunt/references/scoring.md": ("unreachable, not closed",),
    "career-kit-share/assets/AGENTS.md": ("Never open or list that file",
                                          "Say before the first lookup that what it prints goes to the agent's provider",
                                          "For a similar name it prints no person"),
}


def documents():
    """(skill, path) of every SKILL.md and reference of the kit's skills."""
    for name in KIT["skills"]:
        for path in [SKILLS / name / "SKILL.md", *sorted((SKILLS / name / "references").glob("*.md"))]:
            yield name, path


def prose(text):
    """The lines of a Markdown text that stand outside its fenced blocks."""
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            yield line


def headings(text):
    """The text of every "## " heading outside the fenced blocks, in order."""
    return [line[3:].strip() for line in prose(text) if line.startswith("## ")]


def flat(text):
    """A text as one line: a wrapped sentence reads as written."""
    return re.sub(r"\s+", " ", text)


def short_name(heading):
    """A heading the way a contents list may name it: no number, no note in brackets or after a
    dash, no code marks ("3. Audit checklist (score each 0-5)" -> "audit checklist")."""
    heading = re.sub(r"^\d+\.\s*", "", heading)
    return re.split(r" \(| - ", heading)[0].replace("`", "").strip().casefold()


def target_of(skill, target):
    """The kit file a pointer's target names, or None when it names something else (a file of
    the user's `career/` folder other than candidate.md, a value, a status)."""
    target = target.strip("`")
    found = re.fullmatch(r"\.claude/skills/([a-z0-9-]+)/([A-Za-z0-9_./-]+)", target)
    if found:
        return SKILLS / found.group(1) / found.group(2)
    if re.fullmatch(r"references/[A-Za-z0-9_.-]+\.md", target):
        return SKILLS / skill / target
    if target == "SKILL.md":
        return SKILLS / skill / "SKILL.md"
    if target in KIT["skills"]:
        return SKILLS / target / "SKILL.md"
    if target in ("AGENTS.md", "README", "README.md"):
        return ASSETS / (target if target.endswith(".md") else target + ".md")
    if target in ("candidate.md", "career/candidate.md"):
        return CANDIDATE
    return None


def pointers(text):
    """(target, section name) of every named-section pointer in a document. A stage of the
    workflow ("stage 5, "Hand-off"") points into the SKILL.md of the document's own skill."""
    text = flat(text)
    for found in POINTER.finditer(text):
        yield (found.group(1), found.group(2)) if found.group(1) else (found.group(3), found.group(4))
    for found in REVERSED.finditer(text):
        yield found.group(2), found.group(1)
    for found in STAGE.finditer(text):
        yield "SKILL.md", found.group(1)


def names_a_section(text, name):
    """True when `name`, written as it is, opens a heading ("### 7. Track"), a bold lead-in
    ("**Waiting for an answer.**", "- **Recipient.**"), a list item ("- Search regions (...)") or a
    paragraph of `text`. The contents list at the top does not count: it only repeats the names.
    "A → B" names the field B under the heading A; only B may differ in its capital letter."""
    text = re.sub(r"(?ms)^## Contents\n.*?(?=^## |\Z)", "", text)
    parts = [part.strip() for part in name.split("→")]
    for number, part in enumerate(parts):
        wanted = re.escape(part)
        if number and part[:1].isalpha():                 # "must not be named" for "- Must not be named ..."
            wanted = "[" + re.escape(part[0].lower() + part[0].upper()) + "]" + re.escape(part[1:])
        if not any(re.search(start + wanted, text) for start in STARTS):
            return False
    return True


class Contents(unittest.TestCase):
    def test_a_long_reference_lists_its_sections_at_the_top(self):
        """A reference of more than 100 lines has "## Contents" as its first section, and that
        list names every other section, so an agent that reads only the top knows what is below."""
        checked = 0
        for name in KIT["skills"]:
            for path in sorted((SKILLS / name / "references").glob("*.md")):
                text = path.read_text(encoding="utf-8")
                if len(text.splitlines()) <= LONG:
                    continue
                checked += 1
                with self.subTest(file=path.relative_to(SKILLS).as_posix()):
                    heads = headings(text)
                    self.assertIn("Contents", heads, "add a '## Contents' list")
                    self.assertEqual(heads.index("Contents"), 0, "Contents comes before the other sections")
                    listed = flat(text.split("## Contents", 1)[1].split("\n## ", 1)[0]).replace("`", "").casefold()
                    for head in heads[1:]:
                        self.assertIn(short_name(head), listed, f"'## {head}' is not in the contents list")
        self.assertGreater(checked, 5)

    def test_the_check_reads_headings_and_not_fenced_text(self):
        text = "# T\n\n## Contents\n- One\n\n## One (note)\n```markdown\n## Inside a template\n```\n## 2. Two - more\n"
        self.assertEqual(headings(text), ["Contents", "One (note)", "2. Two - more"])
        self.assertEqual([short_name(h) for h in headings(text)[1:]], ["one", "two"])


class Pointers(unittest.TestCase):
    def test_a_pointer_to_a_named_section_finds_it(self):
        """`references/x.md`, "Section" - `career-apply`, "Scripts" - "Track" in `career-apply`:
        the file exists and a line of it starts with that name. A section that moves to another
        file, or gets another name, must leave a line with the old name that says where it went."""
        checked = 0
        for skill, path in documents():
            for target, name in sorted(set(pointers(path.read_text(encoding="utf-8")))):
                file = target_of(skill, target)
                if file is None:
                    continue
                checked += 1
                with self.subTest(file=path.relative_to(SKILLS).as_posix(), points_to=f"{target}, \"{name}\""):
                    self.assertTrue(file.is_file(), f"{file} does not exist")
                    self.assertTrue(names_a_section(file.read_text(encoding="utf-8"), name),
                                    f"no line of {file.relative_to(SKILLS).as_posix()} starts with \"{name}\"")
        self.assertGreater(checked, 25)

    def test_the_check_finds_pointers_and_tells_a_missing_section(self):
        text = ('See `references/a.md`, "First part" and "Track" in `career-apply`; SKILL.md "Pulse" too,\n'
                'and `candidate.md`, "Disclosure rules → must not be named". `sent`, "a status" is no pointer.\n'
                'Hand it over (stage 5, "Hand-off"); `career-apply`, stage 7 ("An answer", point 5) sends here.')
        self.assertEqual(sorted(pointers(text)), [
            ("SKILL.md", "An answer"), ("SKILL.md", "Hand-off"), ("SKILL.md", "Pulse"),
            ("`candidate.md`", "Disclosure rules → must not be named"),
            ("`career-apply`", "Track"), ("`references/a.md`", "First part"), ("`sent`", "a status")])
        self.assertIsNone(target_of("career-apply", "`sent`"))
        self.assertEqual(target_of("career-apply", "`references/a.md`"), SKILLS / "career-apply" / "references" / "a.md")
        doc = ("# Skill\n\n## Contents\n- Old name\n- Budget\n\n## Ground rules\n- **Recipient.** An address\n"
               "### 7. Track\n**Waiting for an answer.** A short\n- Search regions (x):\n\n## Disclosure rules\n"
               "- Must not be named or described:\n\nException - national boards. A posting spends its\n"
               "budget on the queries, and Track is named in the middle of this line.\n\n4. **Read the terms** first.\n")
        for name in ("Ground rules", "Recipient", "Track", "Waiting for an answer", "Search regions", "Read the terms",
                     "Ground rules → Recipient", "Disclosure rules → must not be named", "Exception - national boards"):
            self.assertTrue(names_a_section(doc, name), name)
        for name in ("An address", "answer", "Pulse", "Ground rules → Pulse",
                     "Budget",              # only the contents list and a wrapped line hold the word
                     "Old name",            # a renamed section that the contents list still names
                     "ground rules",        # a name is written as its heading writes it
                     "A posting"):          # the middle of a paragraph
            self.assertFalse(names_a_section(doc, name), name)


class Anchors(unittest.TestCase):
    def test_the_lines_that_other_files_rely_on_are_there(self):
        """A heading or a lead-in that the README, another skill or a user's scheduled task names in
        plain words: renaming it breaks them, and no pointer check would see it."""
        for name, anchors in ANCHORS.items():
            lines = (SKILLS / name).read_text(encoding="utf-8").splitlines()
            for anchor in anchors:
                with self.subTest(file=name, line=anchor):
                    self.assertTrue(any(line.startswith(anchor) for line in lines), f"no line starts with {anchor!r}")

    def test_the_sentences_that_keep_the_user_safe_are_there(self):
        """What must never be run, opened, lowered, invented or sent stands in the file as written."""
        for name, sentences in SAFETY.items():
            text = flat((SKILLS / name).read_text(encoding="utf-8"))
            for sentence in sentences:
                with self.subTest(file=name, sentence=sentence):
                    self.assertIn(sentence, text)


class References(unittest.TestCase):
    def test_every_reference_is_named_in_its_skill(self):
        """SKILL.md names each file in the skill's references/ folder, so the file is never an orphan
        that no agent is sent to."""
        for name in KIT["skills"]:
            skill_md = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
            for path in sorted((SKILLS / name / "references").glob("*.md")):
                with self.subTest(skill=name, reference=path.name):
                    self.assertIn(f"`references/{path.name}`", skill_md)


class Contracts(unittest.TestCase):
    """What one skill writes and another skill or a script reads is named the same on both sides."""

    @classmethod
    def setUpClass(cls):
        cls.tracker = load(script("career-apply", "tracker.py"), "kit_tracker_for_doc_tests")
        cls.apply = flat((SKILLS / "career-apply" / "SKILL.md").read_text(encoding="utf-8"))
        cls.outcomes = flat((SKILLS / "career-apply" / "references" / "outcomes.md").read_text(encoding="utf-8"))
        cls.hunt = flat((SKILLS / "career-job-hunt" / "SKILL.md").read_text(encoding="utf-8"))

    def test_the_stages_a_row_can_reach_are_those_the_script_counts(self):
        """`"reached"` in seen.json: the statuses the skill tells the agent to write are the ones stats reads."""
        named = "`replied`, `interview`, `test-task` or `offer`"
        self.assertEqual(self.tracker.REACHED, ("replied", "interview", "test-task", "offer"))
        self.assertIn(f"a row that became {named} gets that status as `\"reached\"`", self.apply)
        self.assertIn(f"When a row becomes {named}, write that status as `\"reached\"`", self.outcomes)
        for status in self.tracker.REACHED:
            self.assertIn(status, self.tracker.ANSWERED)

    def test_a_stage_nobody_recorded_is_asked_about_with_the_words_the_script_reads(self):
        """`"reached": "sent"` settles the note of `tracker.py stats`; no document may name another word for it."""
        self.assertEqual(self.tracker.NO_FURTHER, "sent")
        self.assertNotIn(self.tracker.NO_FURTHER, self.tracker.REACHED)
        keep = self.outcomes[self.outcomes.index("**Keep the stage.**"):self.outcomes.index("## Questions before a call")]
        for text in (f'gets `"reached": "{self.tracker.NO_FURTHER}"`', "Never write it on an open row",
                     "Only after the application ends", "save the highest known stage first",
                     "On reopening, remove only this marker", "later human reply even if the row stays closed",
                     "also a first one with the recruiter, is `interview`",
                     "a `closed` row gets `replied`"):
            self.assertIn(text, keep)
        funnel = self.outcomes[self.outcomes.index("## Reading the funnel"):]
        for text in ("**A `note:` comes before the numbers.**", "counted rows with an ID",
                     "rejection already counts as an answer", "closed rows with an `outcome`",
                     "Never guess a stage", "do not ask about it again", "affected counts as lower bounds",
                     "Do not create a second key or edit an ambiguous match",
                     "**No `note:` does not mean complete.**", "confirmed inbound conversation"):
            self.assertIn(text, funnel)
        self.assertIn('Keep the highest stage first. Set `rejected`, then apply "No further stage"', self.outcomes)
        self.assertIn("For missing stages, even without a `note:`", self.apply)
        self.assertIn("Keep the highest stage before a row becomes", self.apply)
        self.assertIn('On reopening clear only `"reached": "sent"`; a late answer replaces it', self.apply)

    def test_a_search_stalls_only_when_no_run_found_anything(self):
        """A full run leaves out what the pulse found first, so its own reports alone prove no stall. The other
        reports are read, not seen.json: the user's own applications are `recommended` there too, and `first_seen`
        is the day of the first card, not of the recommendation."""
        rule = self.hunt[self.hunt.index("- when the search stalls:"):self.hunt.index("- the last message is short")]
        for text in ("three scheduled runs in a row without a recommended vacancy",
                     "each further miss", "including this run (fixed or rotating, by date then numeric suffix)",
                     "A scheduled recommendation resets the streak",
                     "the other reports from the start of the oldest of those days through now",
                     "the pulse, the board lists, runs the user asked for", "Count each recommended job once",
                     'Exclude "Needs checking"', "last such run note in this streak as written", "between none and some",
                     "the user decides", "no offer to widen the search", "all sources of these runs were blocked",
                     "such a note is left out of the comparison"):
            self.assertIn(text, rule)
        self.assertNotIn("seen.json", rule)
        self.assertIn('Mark each uncertain row "Needs checking"', self.hunt)
        self.assertIn('do not count toward "how many scheduled runs a day" or a streak', self.hunt)   # board lists say "Scheduled run" too
        self.assertEqual(self.hunt.count("three scheduled runs in a row"), 1)

    def test_the_rules_that_two_files_share_say_the_same(self):
        """Places where a review found two texts, or a text and the script, apart. Each line here is one of
        those: change both sides together."""
        warm = flat((SKILLS / "career-apply" / "references" / "warm-path.md").read_text(encoding="utf-8"))
        tailor = flat((SKILLS / "career-resume-tailor" / "SKILL.md").read_text(encoding="utf-8"))
        audit = self.apply[self.apply.index("It checks from scratch:"):self.apply.index("It answers GO or NO-GO")]
        for name in ("`references/follow-ups.md`", "`references/outcomes.md`", "`references/warm-path.md`"):
            self.assertIn(name, audit)                       # the reviewer of a message gets the file with its rules
        self.assertEqual(audit.count('"should fix"'), 2)     # the top third and the spelling do not stop a send
        for text in (self.apply, warm):                      # the mark, as tracker.py reads it
            self.assertRegex(text, r'"no follow-up, [^"]+"')
            self.assertTrue(self.tracker.not_wanted(re.search(r'"(no follow-up, [^"]+)"', text).group(1)))
        self.assertIn("stays out of the fit lines", self.outcomes)
        self.assertEqual(self.hunt.count("`Regions: <names> (fixed)`"), 2)   # the stall check knows both kinds of run
        self.assertIn("has held the same words in full", self.hunt)   # another date of a row is a new line
        self.assertNotIn("Three entry points", tailor)
        # found apart in a later review of the 2.18 preview
        entry = self.apply[self.apply.index("Entry points"):self.apply.index("## Ground rules")]
        for name in ("read `references/outcomes.md` in full first", "read `references/follow-ups.md` in full, then stage 7",
                     "A reference that cannot be read: say so and stop"):
            self.assertIn(name, entry)                       # the reference is named where the request comes in
        self.assertIn("read `references/board-list.md` in full before its first step",
                      self.hunt[:self.hunt.index("## Ground rules")])
        self.assertIn("`similar name` line", warm)           # the kinds of line that contacts.py prints
        self.assertIn('"similar name: M"', self.hunt)
        contacts = script("career-apply", "contacts.py").read_text(encoding="utf-8")
        for kind in ('print(" | ".join(("contact", ', 'print(f"similar name | '):
            self.assertIn(kind, contacts)
        followups = flat((SKILLS / "career-apply" / "references" / "follow-ups.md").read_text(encoding="utf-8"))
        for text in (self.apply, followups):                 # outbox.py: only this channel takes a package without a file
            self.assertIn("channel `linkedin-message`", text)
        self.assertIn("the LinkedIn link is checked first (`references/resume-rules.md`)", tailor)   # the short pack too
        # found apart in a second review of the 2.18 preview
        rules = flat((SKILLS / "career-resume-tailor" / "references" / "resume-rules.md").read_text(encoding="utf-8"))
        upgrade = flat((SKILLS / "career-profile-upgrade" / "SKILL.md").read_text(encoding="utf-8"))
        template = (SKILLS / "career-setup" / "assets" / "candidate.template.md").read_text(encoding="utf-8")
        self.assertIn('the line of "Profile state" in `candidate.md` that `career-profile-upgrade` writes', rules)   # the reader,
        self.assertIn("write the line that the resume rules read", upgrade)          # the skill that writes that line,
        self.assertIn("one line that each run replaces", upgrade)
        self.assertIn("- LinkedIn link on resumes - is the profile complete", template)   # and its place
        for text in (rules, upgrade):                        # a yes without its date says nothing
            self.assertIn("today's date", text)
        self.assertIn("the LinkedIn link is checked as for a new pack", followups)   # a resume that is built again
        self.assertIn("keeps that profile's link", rules)                           # another person's resume: career-profile-review
        self.assertIn('A similar name printed as "-"', warm)                        # contacts.py: a name it does not print
        self.assertIn('is printed as "-": one line for all such names', flat(contacts))
        # found in a third review of the 2.18 preview: one reading, LinkedIn's address, a whole company, a reset "yes"
        for text in ("It has one reading, or the file is refused with its line named", "One row is a person whatever its cells say",
                     "A company's name is compared whole", "only a plain name"):
            self.assertIn(text, flat(contacts))
        # since the fourth review the reference does not list the causes of a note again: each note names its own
        # cause and line, and the rules stand in the script (above)
        for text in ("says that some records were not read, why, and from which line",
                     "An `attention:` line instead of people says what to change"):
            self.assertIn(text, warm)
        for text in ("is longer than {CELL}", "reads like the header of another table",
                     "or a quotation mark without its pair or inside a cell"):
            self.assertIn(text, contacts)                    # the notes that name their causes
        setup = flat((SKILLS / "career-setup" / "SKILL.md").read_text(encoding="utf-8"))
        protocol = setup[setup.index("## Write protocol"):]
        self.assertIn("When the edit adds or removes a job, or changes the employer, the title or the dates of one, "
                      'set the LinkedIn line of "Profile state" in `candidate.md`', protocol)   # every writer of a job
        self.assertIn('A "yes" comes back only from a new comparison', protocol)
        self.assertIn('A job added, removed or changed in the master file turns that "yes" into "no', rules)
        self.assertIn("an agent without a browser has no other way back to the link", rules)   # the user is asked
        self.assertIn('A job added, removed or changed there turns the LinkedIn line of "Profile state" into "no"', upgrade)
        for path in (SKILLS / "career-apply" / "references" / "follow-ups.md", SKILLS / "career-profile-upgrade" / "SKILL.md"):
            self.assertIn("`.claude/skills/career-resume-tailor/references/resume-rules.md`", flat(path.read_text(encoding="utf-8")))
        self.assertIn("before a row becomes `rejected` or `closed`", self.apply)
        self.assertIn("Before a row becomes `rejected` or `closed`, save the highest known stage first", self.outcomes)
        self.assertIn("once the user says that the application went through the person", warm)
        self.assertEqual(len(re.findall(r"(?m)^- \*\*[^*]+\*\*.* → ", (SKILLS / "career-resume-tailor" / "SKILL.md")
                                        .read_text(encoding="utf-8").split("Entry points:")[1].split("\n\n")[1])), 5)

    def test_the_search_keeps_the_fields_that_the_tracking_writes(self):
        """career-job-hunt rewrites its own seen.json entries; it must not drop what career-apply wrote."""
        keep = re.search(r"Keep the other fields of an existing entry \(([^)]*)\)", self.hunt)
        self.assertIsNotNone(keep)
        for field in ("pack", "applied", "outcome", "followed_up", "reached", "via"):
            self.assertIn(f"`{field}`", keep.group(1))

    def test_the_fit_bands_are_the_labels_of_the_scoring_rules(self):
        """The bands of `tracker.py stats` start where the labels of scoring.md start: 85, 70, 55."""
        scoring = (SKILLS / "career-job-hunt" / "references" / "scoring.md").read_text(encoding="utf-8")
        labels = re.findall(r"(?m)^\| (\d+)-(\d+) \| (strong|good|worth a look) \|", scoring)
        self.assertEqual([(int(low), int(high)) for low, high, _ in labels], [(85, 100), (70, 84), (55, 69)])
        self.assertEqual([floor for floor, _ in self.tracker.FIT_BANDS], [85, 70, 55, 0])
        self.assertEqual([name for _, name in self.tracker.FIT_BANDS],
                         ["fit 85-100", "fit 70-84", "fit 55-69", "fit below 55"])

    def test_the_words_that_stop_follow_up_offers_are_the_ones_the_script_reads(self):
        template = (SKILLS / "career-apply" / "assets" / "tracker.template.md").read_text(encoding="utf-8")
        for text in (self.apply, flat(template)):
            self.assertIn('"no follow-up"', text)
        self.assertTrue(self.tracker.not_wanted("no follow-up"))
        self.assertTrue(self.tracker.not_wanted("No follow-up, they answer in two weeks"))
        self.assertFalse(self.tracker.not_wanted("no follow-up yet"))

    def test_the_story_bank_template_has_the_fields_the_skills_fill(self):
        """career-setup creates career/stories.md from this template; the prep file and the mock
        interview name a story by its number."""
        template = (SKILLS / "career-setup" / "assets" / "stories.template.md").read_text(encoding="utf-8")
        self.assertIn("\n## S1. ", template)
        for field in ("Where and when", "Shows", "Proves the resume line", "Situation", "Task", "Actions", "Result",
                      "Learned", "Do not say", "Source", "Told at"):
            self.assertRegex(template, rf"(?m)^- {field}: ")
        self.assertTrue(template.rstrip().endswith("-->"), "the example stays inside the comment")
        setup = (SKILLS / "career-setup" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("`assets/stories.template.md`", setup)
        for name in ("career-resume-tailor/references/prep-pack.md", "career-resume-tailor/references/mock-interview.md",
                     "career-interview-notes/SKILL.md"):
            self.assertIn("story bank", (SKILLS / name).read_text(encoding="utf-8").casefold(), name)

    def test_a_moved_section_keeps_its_heading_and_names_its_new_file(self):
        """Other files and users' scheduled tasks point at these headings by name."""
        hunt = (SKILLS / "career-job-hunt" / "SKILL.md").read_text(encoding="utf-8")
        section = hunt.split("\n## Board-list run\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("read `references/board-list.md` completely", flat(section))
        self.assertRegex(flat(section), r"never opens a browser, signs in, applies, messages or sends")
        apply = (SKILLS / "career-apply" / "SKILL.md").read_text(encoding="utf-8")
        stub = apply.split("\n**Messages on top of an application**", 1)[1].split("\n\n", 1)[0]
        self.assertIn("read `references/follow-ups.md`", flat(stub))
        for word in ("`<folder>_followup`", "`vacancy.key`", "`repeat_reason`", "`outbox.py check`", "the audit", "yes 2"):
            self.assertIn(word, flat(stub))


if __name__ == "__main__":
    unittest.main()

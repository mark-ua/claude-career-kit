"""check_resume.py as the gate before a send: what a resume may not name (forbid.json), print as a fact
("(unconfirmed)") or change (titles, employers, dates against the master resume) - read with the eyes of
the last check before career-apply sends the file.
The fixtures are those of test_check_resume.py; the made-up companies are Microsoft's sample names."""
import json
import unittest

from _kit import load, run, script
from test_check_resume import CHECK, DASH, NEEDS_PDF, PLAIN, Project, draw_pdf, resume

OUTBOX = script("career-apply", "outbox.py")
LABELS_DE = {"summary": "Profil", "skills": "Kenntnisse", "experience": "Berufserfahrung", "projects": "Projekte",
             "education": "Ausbildung", "certifications": "Zertifikate", "languages": "Sprachen"}


def translated(master):
    """A German resume of the master's jobs: each job keeps the master's version in "original"."""
    data = resume()
    data["meta"]["labels"] = LABELS_DE
    for job, source in zip(data["experience"], master["experience"]):
        job["original"] = {k: source[k] for k in ("title", "company", "dates")}
    data["experience"][1].update(title="Produktdesignerin", dates="Juni 2016 - Feb. 2021")
    return data


class Functions(unittest.TestCase):
    """The forbid and keyword rules of the module, without a PDF."""

    @classmethod
    def setUpClass(cls):
        cls.module = load(CHECK)

    def named(self, entry, text):
        """True when the forbid entry (or one of its bare parts) is found in text, as the check reads it."""
        flat = self.module.norm(text)
        return any(self.module.forbidden(part, flat) for part in self.module.bare_parts(entry))

    def test_a_note_in_brackets_after_a_spaced_dash_or_a_hash_is_not_needed(self):
        """An entry with a note is found by its bare name: "(NDA)", " - note", " – note", " # note"."""
        for entry in ("Woodgrove Bank (NDA client)", "Woodgrove Bank - NDA client", "Woodgrove Bank – NDA client",
                      "Woodgrove Bank # NDA client"):
            with self.subTest(entry=entry):
                self.assertTrue(self.named(entry, "Designed payment screens for Woodgrove Bank."))

    def test_a_legal_form_after_a_comma_is_not_needed(self):
        """"Litware, Inc." and "Litware, GmbH" are found where the resume writes "Litware"."""
        for entry in ("Litware, Inc.", "Litware, GmbH"):
            with self.subTest(entry=entry):
                self.assertTrue(self.named(entry, "Built the Litware ordering portal."))

    def test_keywords_in_capitals_and_their_plurals(self):
        """"API" is found in "REST APIs", "SOLID" as written, "content strategy" in "content strategies"."""
        found, norm = self.module.found, self.module.norm
        self.assertTrue(found("API", norm("Designed REST APIs")))
        self.assertTrue(found("SOLID", norm("Follows SOLID principles")))
        self.assertTrue(found("content strategy", norm("Wrote content strategies")))
        self.assertFalse(found("API", norm("Designed rapid prototypes")))

    # Until 2.11.0: an entry written with its legal form and no comma - "Litware GmbH", "Tailspin Toys Inc.",
    # "ТОВ Контосо" - was searched only as written, so a resume (and, through outbox.py, which imports
    # bare_parts(), a message) that named the client the usual way ("Litware", "Контосо") passed.
    def test_a_legal_form_is_not_needed(self):
        """A forbid entry with its legal form after the name (GmbH, Inc., Ltd) or before it (ТОВ, LLC) is found without it."""
        cases = {"Litware GmbH": "Built the Litware ordering portal.",
                 "Tailspin Toys Inc.": "Designed checkout flows for Tailspin Toys.",
                 "Woodgrove Bank Ltd": "Designed payment screens for Woodgrove Bank.",
                 "Contoso & Co.": "Designed payment screens for Contoso.",
                 "ТОВ «Контосо»": "Проєктувала екрани оплати для Контосо.",
                 "LLC Contoso": "Designed payment screens for Contoso."}
        self.assertEqual({entry: self.named(entry, text) for entry, text in cases.items()},
                         {entry: True for entry in cases})

    def test_words_that_only_look_like_a_legal_form_stay(self):
        """"A/B testing", "AG Grid", "PLC programming", "Hewlett-Packard" and "Inc. 5000" are not cut down to one word."""
        for entry in ("A/B testing", "AB testing", "AG Grid", "PLC programming", "Hewlett-Packard", "Inc. 5000"):
            with self.subTest(entry=entry):
                self.assertEqual(self.module.bare_parts(entry), [entry])
        self.assertFalse(self.named("AB testing", "Wrote usability testing plans."))

    # Until 2.11.0: "what follows a dash is a note" held only for a dash with spaces around it: "Woodgrove
    # Bank—NDA client" (the closed em dash of American English) was searched as one term, so "Woodgrove Bank"
    # in the resume passed.
    def test_a_note_after_a_closed_dash_is_not_needed(self):
        """A note after a closed en or em dash ("Woodgrove Bank—NDA client") is dropped like one after " - "."""
        for entry in ("Woodgrove Bank—NDA client", "Woodgrove Bank–NDA client"):
            with self.subTest(entry=entry):
                self.assertTrue(self.named(entry, "Designed payment screens for Woodgrove Bank."))
        self.assertEqual(self.module.bare_parts("Hewlett-Packard - former client"),
                         ["Hewlett-Packard - former client", "Hewlett-Packard"])

    # Caught before 2.11.0 shipped: the new "-ies" plural rule wrote a lower-case "(?:y|ies)" into the
    # case-sensitive pattern of a short term, so "DRY" or "NY" in keywords.json no longer matched itself.
    def test_short_upper_case_keyword_ending_in_y_is_found(self):
        """A short keyword in capitals that ends in "Y" ("DRY", "NY") is found where the resume writes it."""
        found, norm = self.module.found, self.module.norm
        self.assertEqual({term: found(term, norm(f"Follows {term} principles in {term} teams")) for term in ("DRY", "NY")},
                         {"DRY": True, "NY": True})
        self.assertFalse(found("DRY", norm("a dry run")), "a short term is still case-sensitive")

    def test_a_name_written_as_one_word_is_found_and_a_longer_word_is_not(self):
        """A name of two words is found written as one (a domain, an e-mail, a handle); a word that goes on is another word."""
        forbidden, norm = self.module.forbidden, self.module.norm
        for text in ("woodgrovebank.example", "jane@woodgrovebank.example", "@WoodgroveBank", "WoodgroveBankAPI notes"):
            with self.subTest(text=text):
                self.assertTrue(forbidden("Woodgrove Bank", norm(text)))
        for term, text in (("First Bank", "Built the first banking app."), ("Ace Bank", "Designed marketplace banking."),
                           ("Woodgrove Bank", "Read woodgrovebanking news.")):
            with self.subTest(text=text):
                self.assertFalse(forbidden(term, norm(text)))
        self.assertFalse(forbidden("First Bank", norm(self.module.rejoined("Shipped it first.\nBank partners signed off."))),
                         "a sentence that ends at a line end is not joined to the next one")

    # Until 2.11.0: a translated job was compared only through "original", so it could print another year
    # than the master's ("Juni 2015" for "Jun 2016") and pass. Month names and the form of a date may change
    # with the language; the years may not.
    def test_a_translated_job_keeps_the_years_of_the_master(self):
        """A translated job that prints a year its "original" does not have fails the master comparison."""
        compare, master = self.module.compare_with_master, resume()
        for dates in ("Juni 2016 - Feb. 2021", "06/2016 - 02/2021", "seit 2016, bis 2021"):
            with self.subTest(dates=dates):
                data = translated(master)
                data["experience"][1]["dates"] = dates
                self.assertEqual(compare(data, master), [])
        data = translated(master)
        data["experience"][1]["dates"] = "Juni 2015 - Feb. 2021"
        self.assertEqual(compare(data, master), [f'experience[2] prints the dates "Juni 2015 - Feb. 2021" for "Jun 2016 '
                                                 f'{DASH} Feb 2021" in "original" - a translation keeps the years of the '
                                                 "master resume, and a job that ended does not become current"])


@NEEDS_PDF
class Gate(Project):
    """Built resumes against forbid.json and the master resume."""

    def forbid_report(self, data, forbid):
        """The --json report of data built into a PDF and checked with forbid as forbid.json."""
        pdf = self.built(data)
        return self.report(pdf, "--forbid", self.write("forbid.json", forbid))

    def test_a_two_word_name_with_hyphens_in_a_link_is_found(self):
        """A two-word forbidden name joined by hyphens in a repository link is found ("woodgrove-bank-ui-kit")."""
        data = resume()
        data["projects"][0]["description"] = "Repository: github.com/janeroe/woodgrove-bank-ui-kit."
        report = self.forbid_report(data, ["Woodgrove Bank"])
        self.assertEqual((report["ok"], report["forbidden_found"]), (False, ["Woodgrove Bank"]))

    def test_a_translated_resume_of_confirmed_facts_passes(self):
        """A translated job whose "original" is a confirmed master job passes the master comparison."""
        self.assertTrue(self.report(self.built(translated(resume())), *self.full(resume()))["ok"])

    def test_keyword_coverage_is_counted_on_the_built_resume(self):
        """Keywords in capitals and plurals are covered by a built resume; the coverage is information only."""
        data = resume()
        data["skills"].append({"label": "Practice", "items": "REST APIs, content strategies, SOLID"})
        keywords = self.write("keywords.json", {"must": ["API", "content strategy", "SOLID"], "nice": ["Kubernetes"]})
        report = self.report(self.built(data), "--keywords", keywords)
        self.assertEqual((report["keywords"]["must"]["missing"], report["keywords"]["nice"]["missing"]), ([], ["Kubernetes"]))
        self.assertTrue(report["ok"])

    # Until 2.11.0: "an underscore is a separator" held next to a term but not between its words:
    # "contoso_ui_kit" named Contoso and "woodgrove-bank-ui-kit" named Woodgrove Bank, but
    # "woodgrove_bank_ui_kit" passed - with the plain list that career-profile-review writes as forbid.json.
    def test_a_two_word_name_joined_by_underscores_is_found(self):
        """A two-word forbidden name joined by underscores ("woodgrove_bank_ui_kit") fails the check."""
        data = resume()
        data["projects"][0]["description"] = "Repository: github.com/janeroe/woodgrove_bank_ui_kit."
        report = self.forbid_report(data, ["Woodgrove Bank"])
        self.assertEqual((report["ok"], report["forbidden_found"]), (False, ["Woodgrove Bank"]))

    # Until 2.11.0: a disclosure name written as one word ("woodgrovebank.example", an e-mail or a handle) passed
    # the resume check, while outbox.py refused the same sentence in message.md or a form answer. outbox checks
    # the attached PDF only through this checker, so the resume went out with a name the message could not carry.
    def test_a_name_written_as_one_word_fails_the_resume_as_it_fails_the_message(self):
        """A disclosure name written together in the resume fails the check, as it does in message.md."""
        sentence = "Built the woodgrovebank.example design kit."
        forbid = {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank"]}
        if OUTBOX.is_file():                      # the reference: the same sentence in message.md is refused
            (self.root / "career" / "master-resume.json").write_text(json.dumps(resume()), encoding="utf-8")
            self.write("forbid.json", forbid)
            pdf = self.built()
            self.write("message.md", f"Dear Contoso team,\n{sentence}\n")
            self.write("application.json", {
                "vacancy": {"key": "other:contoso-product-designer", "title": "Product Designer", "company": "Contoso", "url": ""},
                "channel": "company-site", "recipient": {"name": "", "address": "", "source": "the posting"},
                "message_file": "message.md", "attachments": [pdf.name], "form_answers": []})
            done = run(OUTBOX, "check", self.folder, cwd=self.root)
            self.assertIn("- message.md: forbidden terms present: ['Woodgrove Bank']", done.stdout)
        data = resume()
        data["experience"][0]["bullets"].append(sentence)
        report = self.forbid_report(data, forbid)
        self.assertEqual((report["ok"], report["forbidden_found"]), (False, ["Woodgrove Bank"]))

    # Until 2.11.0: names were compared letter for letter, accents included: a client listed as "Crédit Contoso"
    # passed in a resume that wrote "Credit Contoso" (English text often drops the accents), and "Litware
    # Zurich" passed where the resume wrote "Litware Zürich". A reader sees the client named.
    def test_a_name_with_other_accents_is_found(self):
        """A forbidden name is found whether the resume writes it with or without its accents."""
        refused = {}
        for entry, bullet in (("Crédit Contoso", "Designed payment screens for Credit Contoso."),
                              ("Litware Zurich", "Designed the Litware Zürich ordering portal.")):
            data = resume()
            data["experience"][0]["bullets"].append(bullet)
            report = self.forbid_report(data, {"disclosure": [entry]})
            refused[entry] = not report["ok"] and report["forbidden_found"] == [entry]
        self.assertEqual(refused, {"Crédit Contoso": True, "Litware Zurich": True})

    # Until 2.11.0: in a translated resume a job was compared through "original", the master's title, employer
    # and dates copied unchanged - "(unconfirmed)" included. When the translation left the marker out, the
    # unconfirmed fact was printed as a fact and the check passed, while an English resume with the same job
    # failed. career-setup/SKILL.md: the marker stays "so the resume checker refuses any resume that would print it".
    def test_an_unconfirmed_master_job_fails_through_a_translation(self):
        """A translated job whose master version is marked "(unconfirmed)" fails the check and is named."""
        master = resume()
        master["experience"][1]["dates"] = "Jun 2016 - Feb 2021 (unconfirmed)"
        english = json.loads(json.dumps(master))
        self.assertFalse(self.report(self.built(english), *self.full(master))["ok"], "the English resume is refused")
        report = self.report(self.built(translated(master)), *self.full(master))
        self.assertFalse(report["ok"], "the translated resume prints the unconfirmed dates as a fact")
        self.assertEqual(report["master_mismatches"],
                         ['experience[2] "Product Designer" at "Fabrikam" (Jun 2016 - Feb 2021 (unconfirmed)) is marked '
                          '"(unconfirmed)" in the master resume - confirm it with the user, or leave the job out'])

    # Until 2.11.0: the forbid search read only pdfplumber's text. A heading set with character spacing (the
    # "tracking" of Word, Canva or InDesign) is read by pdfplumber as single letters ("C O N T O S O") and by
    # pypdf as the word; the check passed with only the letter-spacing warning, and a person reads the name.
    def test_a_name_set_with_character_spacing_is_found(self):
        """A forbidden name in a heading set with character spacing fails the check."""
        def paint(sheet, font):
            text = sheet.beginText(50, 400)
            text.setFont(font, 12)
            text.setCharSpace(4)
            text.textLine("CONTOSO PAYMENTS REDESIGN")
            sheet.drawText(text)
        pdf = draw_pdf(self.folder / "tracked.pdf", PLAIN, paint=paint)
        report = self.report(pdf, "--forbid", self.write("forbid.json", {"disclosure": ["Contoso"]}))
        self.assertTrue([w for w in report["warnings"] if w.startswith("letter-spaced text")], "the warning is given")
        self.assertEqual((report["ok"], report["forbidden_found"]), (False, ["Contoso"]))

    # Until 2.11.0: "(unconfirmed)" was looked for in pdfplumber's text only, which reads a line set with
    # character spacing as single letters ("( u n c o n f i r m e d )"), so the marker passed.
    def test_unconfirmed_set_with_character_spacing_fails(self):
        """"(unconfirmed)" in a line set with character spacing fails the check."""
        def paint(sheet, font):
            text = sheet.beginText(50, 400)
            text.setFont(font, 10)
            text.setCharSpace(4)
            text.textLine("Cut costs by 30% (unconfirmed)")
            sheet.drawText(text)
        report = self.report(draw_pdf(self.folder / "tracked.pdf", PLAIN, paint=paint))
        self.assertIn('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out', report["problems"])


if __name__ == "__main__":
    unittest.main()

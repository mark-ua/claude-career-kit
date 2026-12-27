"""export_kit.py: the forms in which a name, an employer and a term of the list are really written, and
the files that stand in a skill folder without being a part of it.

Each test builds the small project of test_export_kit.py (a two-skill kit and a career/ folder for a
made-up person) in a temp folder and runs the script there, so that a zip shows whether anything
was written. Until 2.18.0 every form below went out in the copy without a word, unless a comment
says otherwise."""
import json
import re
import shutil
import unittest

import test_export_kit as base
from _kit import SKILLS, load

EXPORT = load(base.SCRIPT, "kit_export_names")
CLEAN_JOB = [{"title": "Florist", "company": "Contoso Ltd"}]
MASTER = {"name": "Jane Roe", "contact": [], "experience": CLEAN_JOB, "education": []}
HEAD = "# Candidate profile\n\n## Identity\n- Name: {name}\n\n## Export check terms\n"      # its list starts on line 7


class NameCase(base.KitCase):
    def person(self, name="Jane Roe", listed="-\n", **master):
        """A career/ folder for this name, with these lines under "Export check terms"."""
        (self.career / "candidate.md").write_bytes((HEAD.format(name=name) + listed).encode("utf-8"))
        data = dict(MASTER, name=name, **master)
        (self.career / "master-resume.json").write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def exported(self, text, *args):
        """Export with a file that holds this text."""
        if self.out.exists():
            self.out.unlink()
        self.put("notes.md", text.encode("utf-8"))
        return self.export(*args)

    def assertCaught(self, *texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertBlocked(self.exported(text))

    def assertClean(self, *texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertExported(self.exported(text))

    def note(self, start):
        """The report lines that begin so."""
        return [line for line in self.exported("Nothing personal.\n").stdout.splitlines() if line.startswith(start)]


class Names(NameCase):
    def test_a_name_in_brackets_before_the_surname(self):
        """The form LinkedIn shows: the surname after the brackets is checked, and the name inside them, unless it
        is a first name that the kit's own text uses too: "Alex" alone would stop every export."""
        self.person("Qvillan (Alex) Qvorenko")
        self.assertCaught("Alex Qvorenko wrote this", "Mr Qvorenko", "QVORENKO")
        self.assertClean("Alex said")
        self.assertTrue(self.note("not checked on its own, a short part of a name")[0].endswith(": Alex"))
        self.person("Wei (Quilliam) Zhqang, PhD")
        self.assertCaught("Quilliam Zhqang", "Dr Zhqang")
        self.assertClean("A PhD thesis.")

    def test_a_name_in_escapes(self):
        """Scripts and tests write other alphabets as \\uXXXX, where a plain search finds nothing."""
        def escaped(word, form):
            return "".join(form.format(ord(c)) for c in word)
        self.person("Кванна Ліндкварр", "- Квінтберг\n")
        self.assertCaught(escaped("Ліндкварр", "\\u{:04x}"), escaped("Ліндкварр", "\\U{:08x}"),
                          "x = '" + escaped("Квінтберг", "\\u{:04X}") + "'")
        self.person("Jane Qvorenko")
        self.assertCaught(escaped("Qvorenko", "\\x{:02x}"), escaped("Qvorenko", "\\u{{{:x}}}"))
        self.person("Jane Zqvar")
        self.assertCaught("print('Hi\\nZqvar')", "'x\\tZqvar'")
        self.assertClean("[\\u0400-\\u04ff] \\ud83d \\Uffffffff \\u12 C:\\users\\xeno")

    def test_a_former_surname_or_another_spelling_in_brackets(self):
        """One name after the surname, "née ...", square brackets, and a full name in another alphabet."""
        for name, text in (("Qanna Lindqvarr (Halvquarn)", "Ms Halvquarn"),
                           ("Qanna (née Halvquarn) Lindqvarr", "Halvquarn"),
                           ("Qanna (née Halvquarn) Lindqvarr", "Ms Lindqvarr"),
                           ("Qanna [Qannie] Lindqvarr", "Lindqvarr"),
                           ("Qanna (Qannie Lindqvarr", "Lindqvarr"),
                           ("Кванна Ліндкварр (Qanna Lindqvarr)", "Ms Lindqvarr"),
                           ("Qanna Lindqvarr (legal name: Qanna Halvquarn Lindqvarr)", "Ms Halvquarn"),
                           ("Qanna Lindqvarr / Кванна Ліндкварр", "пані Ліндкварр")):
            with self.subTest(name=name):
                self.person(name)
                self.assertCaught(text)

    def test_what_is_no_name_gives_no_term(self):
        """Pronouns, letters after the name and a phrase in brackets are not taken for names."""
        for name in ("Jane Roe (she/her)", "Jane Roe (She/Her/Hers)", "Jane Roe (Open to work)", "Jane Roe, MBA (PMP)",
                     "Jane Roe (they/them), PhD"):
            with self.subTest(name=name):
                self.assertEqual({t for t in EXPORT.name_terms(name) if t}, {name, "Jane Roe", "Roe"})

    def test_a_headline_beside_the_name_gives_no_term(self):
        """Words that are no form of the name - in brackets, after a sign, also when the name is in another
        alphabet - stop no export; the report names them. The surname is still checked."""
        for name in ("Qvilla Zqvar (Open To Work)", "Qvilla Zqvar (Scrum Master)", "Qvilla Zqvar (Remote)",
                     "Qvilla Zqvar (Germany)", "Квілла Жквар | Product Designer",
                     "Квілла Жквар / Head Planner", "Квілла Жквар (Open To Work)"):
            with self.subTest(name=name):
                self.person(name)
                self.assertClean("Open to work, remote, Germany. A Scrum Master, a product designer, a head planner.")
                self.assertCaught("Zqvar wrote" if "Zqvar" in name else "пані Жквар")
                self.assertEqual(len(self.note("not checked on its own")), 1)

    def test_the_name_again_beside_the_name(self):
        """Another spelling, another alphabet, after a label or a word such as "formerly": all of it is checked."""
        for name in ("JANE ZQVAR (Jane Quillane Zqvarro)", "Qvillan Zqvar (Quillan Zqvarro)",
                     "Zqvar (formerly Vilna Zqvarro)",
                     "Jane Zqvar (legal name: Vilna Zqvarro)", "Жканна Жквар | Zhqanna Zqvarro",
                     "Жканна Жквар (Zhqanna Zqvarro)", "東京 (Vilna Zqvarro)",
                     "Vquene Zqvar (Vquene Zqvarro)", "(Vilna Zqvarro)",
                     "Jane/Vilna Zqvarro", "Jane [Vilna] Zqvarro"):
            with self.subTest(name=name):
                self.assertIn("Zqvarro", EXPORT.name_terms(name))
                self.assertNotIn("Jane", EXPORT.name_terms(name))

    def test_a_word_of_the_plain_name_is_checked_also_when_the_kit_uses_it(self):
        """"Green" between the first and the last name can be half of a surname, and "QVILLA" in capitals may be a first name:
        2.18.0 stopped on each of these words, and the preview of 2.19.0 let them out with a line in the report."""
        for name, word in (("Qvilla Green Zqvar", "Green"), ("Qvilla White Page", "White"), ("Qvilla White Page", "Page"),
                           ("QVILLA Green", "Green"), ("Qvorenko Grant", "Grant"), ("Qvilla Zqvar - Green", "Green"),
                           ("Dr. Qvilla Grant Zqvar, PhD", "Grant"), ("Qvilla (Qvanna) Green Zqvar", "Green"),
                           ("Zqvar, Qvilla Page", "Page"), ("Qvilla Green Zqvar | Head Planner", "Green"),
                           ("Dr. Gr" "een", "Green"), ("Pa" "ge Jr.", "Page"), ("GREEN Qvilla", "Green"),
                           ("Qvilla Zqvar - \u201cGreen\u201d", "Green")):
            with self.subTest(name=name, word=word):
                self.person(name)
                self.assertCaught(f"Memo to {word}.")
                self.assertExported(self.exported(f"Memo to {word}.", "--allow", word))        # the user looked at it
        self.person("Jane (Alex) Zqvar")          # a word in brackets, and the first one of all, are only named
        self.assertClean("Memo to Alex and Jane.")
        (self.career / "master-resume.json").write_bytes(json.dumps(dict(MASTER, name="Qvilla Zqvar")).encode("utf-8"))
        (self.career / "candidate.md").write_bytes((HEAD.format(name="Qvilla Green Zqvar") + "-\n").encode("utf-8"))
        self.assertCaught("Memo to Green.")       # the name in candidate.md counts like the one in the resume

    def test_a_short_middle_word_is_named_in_the_report(self):
        """Two or three letters would hit ordinary words ("Li" in a list, "Ann" in an example): not checked, but said so."""
        for name, words in (("Qvilla Li Zqvar", "Li"), ("Qvilla Ann Zqvar", "Ann"), ("Jane de la Zqvar", ""), ("Jane Q. Zqvar", ""),
                            ("Qvilla \u201cAnn\u201d Zqvar", "Ann"), ("Qvilla Zqvar (Qvilla Li Qvatrenko)", "Li"),
                            ("Qvilla An" "n-Li Zqvar", "Ann, Li")):
            with self.subTest(name=name):
                self.person(name)
                self.assertEqual([line.rsplit(": ", 1)[1] for line in self.note("not checked on its own")], [words] if words else [])

    def test_a_first_name_alone_is_still_not_checked(self):
        """The documented limit stays: "Jane" of "Jane Roe" is too common a word, in every form of the name."""
        for name in ("Jane Roe", "Roe, Jane", "Dr. Jane Roe, MBA", "Jane Roe | Florist"):
            with self.subTest(name=name):
                self.person(name)
                shown = self.shown_terms(self.exported("Nothing personal.\n", "--show-terms"))
                self.assertIn("Roe", shown)
        self.person("Jane Roe")
        self.assertClean("Jane said hello.")

    def test_a_headline_after_a_dash(self):
        """"Jane Roe — Head Florist", with and without spaces, is checked as "Jane Roe" and by the surname."""
        for name in ("Jane Lindqvarr — Head Florist", "Jane Lindqvarr—Florist", "Jane Lindqvarr - Head Florist",
                     "Jane Lindqvarr: Florist", "Jane Lindqvarr · Head Florist"):
            with self.subTest(name=name):
                self.assertLessEqual({"Jane Lindqvarr", "Lindqvarr"}, EXPORT.name_terms(name))

    def test_each_half_of_a_hyphenated_surname(self):
        """Either half is a surname people use alone; also with a typographic hyphen and before a comma."""
        for name in ("Qarta Lindqvarr-Okaqvor", "Qarta Lindqvarr\u2011Okaqvor", "Lindqvarr-Okaqvor, Qarta"):
            with self.subTest(name=name):
                self.person(name)
                self.assertCaught("Ms Lindqvarr", "Qarta Okaqvor")
        self.assertIn("Qee", EXPORT.name_terms("Ann Qvith-Qee"))

    def test_a_part_too_short_to_check_is_named_in_the_report(self):
        """"Min" and "jun" of "Qim Min-jun" would hit "15 min" and "Jun 2019": the report says that they are not
        checked. A particle ("Al-") is no name."""
        self.person("Qim Min-jun")
        self.assertClean("15 min in Jun")
        self.assertEqual(len(self.note("not checked on its own, a short part of a name")), 1)
        self.person("Qmar Al-Zqayed")
        self.assertCaught("Mr Zqayed")
        self.assertEqual(self.note("not checked on its own"), [])

    def test_a_surname_written_first(self):
        """Capitals, a comma, a patronymic or an ending that only surnames have show that the surname stands first."""
        for name, text in (("HALVQUARN Qanna", "Ms Halvquarn"), ("Halvquarn, Qanna Elin", "Elin wrote it"),
                           ("Qvorenko Qvillan", "Mr Qvorenko"), ("Жкваренко Жквандр", "пан Жкваренко"),
                           ("Жквельник Жквандр Жквандрович", "пан Жквельник"), ("Qvowicka Qanna", "Ms Qvowicka")):
            with self.subTest(name=name):
                self.person(name)
                self.assertCaught(text)
        for name in ("Qvillan Qvorenko", "Лю" "бов Жкваренко", "JANE ROE", "Jane Qvetrova"):
            with self.subTest(name=name):
                self.assertNotIn(name.split()[0], EXPORT.name_terms(name))


class Employers(NameCase):
    def employer(self, company):
        self.person(experience=[{"title": "Glassblower", "company": company}])

    def test_the_name_before_a_unit_a_place_or_a_note(self):
        """What stands before a dash, a colon or a dot in the middle is the employer's name."""
        for company in ("Fabrikam Glassworks - Bergen office", "Fabrikam Glassworks — R&D centre",
                        "Fabrikam Glassworks—R&D centre", "Fabrikam Glassworks: Restoration team",
                        "Fabrikam Glassworks – Bergen", "Fabrikam Glassworks · Bergen",
                        "Fabrikam Glassworks GmbH - Bergen office", "Fabrikam Glassworks (Bergen) - R&D",
                        "Fabrikam Glassworks [Bergen]"):
            with self.subTest(company=company):
                self.employer(company)
                self.assertCaught("the Fabrikam Glassworks kiln")

    def test_a_general_word_before_the_sign_is_no_name(self):
        """"Freelance - Fabrikam Glassworks": the client is checked, the word "freelance" is not."""
        for company in ("Freelance - Fabrikam Glassworks", "Self-employed: Fabrikam Glassworks",
                        "Contract — Fabrikam Glassworks Ltd"):
            with self.subTest(company=company):
                self.employer(company)
                self.assertCaught("the Fabrikam Glassworks kiln")
                self.assertClean("Freelance, self-employed or on a contract.")
        self.employer("Freelance - various clients")
        self.assertClean("Freelance work for various people.")

    def test_a_second_company_after_the_sign(self):
        """An agency and its client: both are checked."""
        self.employer("Northwind Staffing - Tailspin Toys")
        self.assertCaught("sent by Northwind Staffing", "the Tailspin Toys shop")
        self.employer("Tailspin Toys - contract via Northwind Staffing")
        self.assertCaught("sent by Northwind Staffing")

    def test_one_word_after_the_sign_is_named_in_the_report(self):
        """"Bergen" may be a town or a client: it is not checked, and the report says so."""
        self.employer("Fabrikam Glassworks - Bergen")
        lines = self.note("not checked on its own, one word after a dash")
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith(": Bergen"), lines)

    def test_a_name_with_a_hyphen_or_numbers_stays_whole(self):
        """No sign, no split: "Litware-Adatum", "24/7 ..." and a number before the dash keep the rules they had."""
        for company in ("Litware-Adatum", "24/7 Adatum Support", "Studio 5 - 7"):
            with self.subTest(company=company):
                self.assertEqual(EXPORT.company_terms(company), {company})
        unchecked = set()
        self.assertIn("Proseware 365", EXPORT.company_terms("Proseware 365 - Bergen office", unchecked))
        self.assertEqual(unchecked, {"Proseware"})

    def test_a_school_with_a_faculty_after_the_sign(self):
        """The same for a school."""
        self.person(education=[{"degree": "BA", "school": "Litware Academy (LA) - Faculty of Glass"}])
        self.assertCaught("studied at the Litware Academy")


class ListedTerms(NameCase):
    LINES = ("Proseware Lighthouse #NDA client", "Proseware Lighthouse# NDA client",
             "Proseware Lighthouse - NDA client",
             "Proseware Lighthouse — NDA client", "Proseware Lighthouse—NDA client", "Client: Proseware Lighthouse",
             "Client:Proseware Lighthouse", "Proseware Lighthouse // NDA client", "Proseware Lighthouse [NDA client]",
             "[x] Proseware Lighthouse", "[ ] Proseware Lighthouse # client", "Proseware Lighthouse and Litware",
             "Litware / Proseware Lighthouse", "Litware & Proseware Lighthouse", "Proseware Lighthouse | client",
             "Client = Proseware Lighthouse", "**Proseware Lighthouse** NDA client",
             '"Proseware Lighthouse" NDA client', "Proseware Lighthouse\tNDA client",
             "Proseware Lighthouse (NDA client", "Client: Proseware Lighthouse, Litware",
             "Клієнт: Proseware Lighthouse")

    def test_a_deeper_heading_inside_the_list(self):
        """"### Private terms ..." under the list's heading is a part of the section: its terms are checked and
        nothing stops. A second section of the same level still stops, also behind such a heading."""
        inside = "- Adatum\n\n### Private terms of clients\n- Proseware Lighthouse\n"
        self.person(listed=inside)
        self.assertCaught("the Proseware Lighthouse account", "Adatum")
        self.assertClean("Nothing personal.")
        self.person(listed=inside + "\n## Style\n-\n\n### Export check terms\n- Litware\n")
        result = self.exported("Nothing personal.")
        self.assertBlocked(result)
        self.assertTrue(any("more than one section" in s for s in self.stops(result)), result.stdout)

    def test_a_part_that_is_an_ordinary_word(self):
        """"Ends" of "Contoso and Ends" may stop an export; the note says what to do, and it works."""
        self.person(listed="- Contoso and Ends\n")
        result = self.exported("It ends here.")
        self.assertBlocked(result)
        self.assertIn("use --allow for that part", result.stdout)
        self.assertExported(self.exported("It ends here.", "--allow", "Ends"))

    def test_a_note_in_another_form_does_not_hide_the_term(self):
        """The likely term of every such line is checked."""
        for line in self.LINES:
            with self.subTest(line=line):
                self.person(listed=f"- {line}\n")
                self.assertCaught("the Proseware Lighthouse account")

    def test_both_terms_of_one_line(self):
        """"A and B" and "A / B" are two terms."""
        for line in ("Zephyrine and Quuxley", "Zephyrine / Quuxley", "Zephyrine/Quuxley", "zephyrine & quuxley"):
            with self.subTest(line=line):
                self.person(listed=f"- {line}\n")
                self.assertCaught("Zephyrine told me", "Quuxley told me")

    def test_a_label_or_a_note_is_no_term(self):
        """"Client", "Nickname" and "NDA" are words the kit itself uses."""
        self.person(listed="- Client: Proseware Lighthouse\n- Nickname - Zephyrine\n"
                           "- Litware - NDA client, my former employer\n")
        self.assertClean("A client under an NDA; a nickname; the former employer.")

    def test_the_report_names_the_line_and_not_the_term(self):
        """The line numbers and the right form, also after a comment of several lines; the term is not printed."""
        listed = ("<!-- one\ntwo -->\n- Adatum # a client\n- Proseware Lighthouse - NDA client\n\n1. Zephyrine\n"
                  "* Client: Litware # since May\n")                              # lines 7-8, 9, 10, 11, 12, 13
        self.person(listed=listed)
        lines = self.note("career/candidate.md")
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("line 10, 13:", lines[0])
        self.assertIn('"- term  # note"', lines[0])
        output = self.exported("Nothing personal.\n").stdout
        for word in ("Proseware", "Lighthouse", "Litware", "Adatum", "Zephyrine"):
            self.assertNotIn(word, output)

    def test_a_second_list_stops_the_export(self):
        """Only the first section is read, so a second one (an old "Private terms", an empty template above the
        filled list) is refused instead of passed over."""
        for heading in ("## Export check terms", "## Private terms"):
            with self.subTest(heading=heading):
                self.person(listed=f"-\n\n{heading}\n- Proseware Lighthouse\n")
                result = self.exported("the Proseware Lighthouse account")
                self.assertBlocked(result)
                self.assertTrue(any("more than one section" in s for s in self.stops(result)), result.stdout)

    def test_lines_in_the_right_form_are_not_named(self):
        """A bare term, a note after " # ", one in round brackets, a list with commas, links and numbers. (This
        held before, too: the new note must not become noise.)"""
        self.person(listed="".join(f"- {line}\n" for line in (
            "Proseware Lighthouse", "Proseware Lighthouse  # NDA - client", "Litware (NDA client)",
            "Adatum, Wingtip # two",
            "Project X-17", "17 - 19", "24/7 Adatum", "O'Neil", "AT&T", "`Zephyrine`", "Fabrikam, Inc.",
            "https://proseware.example/lighthouse", "zeph@proseware.example", "Tailspin-Toys", "C#", "Зефірина")))
        self.assertEqual(self.note("career/candidate.md"), [])


class PeopleWithCommonNames(unittest.TestCase):
    """The kit's own files hold no ordinary surname, so that the people who have one can export the kit. The names
    are written here letter by letter, or this file would hold them itself. A name that fails here stands in a new
    example or comment: write an invented one there."""
    GIVEN, OWN = "Vqx" "ona", "Zkv" "imm"
    SURNAMES = """
        Г.а.р.н.и.й О.л.е.н.к.а Н.о.в.и.й З.е.л.е.н.и.й Д.о.б.р.и.й Ї.ж.а.к С.и.н.і.й
        С.о.к.і.л З.і.р.к.а Б.е.р.е.г Л.а.с.т.і.в.к.а Б.е.р.е.з.а К.н.и.г.а К.р.и.н.и.ц.я К.л.е.н Д.у.б К.р.а.в.е.ц.ь S.o.k.i.l Z.i.r.k.a B.e.r.e.z.a
        S.m.i.t.h L.e.e H.i.l.l Y.o.u.n.g F.o.x B.a.k.e.r M.o.s.s
        J.o.h.n.s.o.n W.i.l.l.i.a.m.s B.r.o.w.n J.o.n.e.s G.a.r.c.i.a M.i.l.l.e.r D.a.v.i.s R.o.d.r.i.g.u.e.z
        M.a.r.t.i.n.e.z H.e.r.n.a.n.d.e.z L.o.p.e.z G.o.n.z.a.l.e.z W.i.l.s.o.n A.n.d.e.r.s.o.n T.h.o.m.a.s
        T.a.y.l.o.r M.o.o.r.e J.a.c.k.s.o.n M.a.r.t.i.n P.e.r.e.z T.h.o.m.p.s.o.n H.a.r.r.i.s S.a.n.c.h.e.z
        C.l.a.r.k R.a.m.i.r.e.z L.e.w.i.s R.o.b.i.n.s.o.n W.a.l.k.e.r A.l.l.e.n K.i.n.g W.r.i.g.h.t S.c.o.t.t
        T.o.r.r.e.s N.g.u.y.e.n F.l.o.r.e.s A.d.a.m.s N.e.l.s.o.n H.a.l.l R.i.v.e.r.a
        M.i.t.c.h.e.l.l C.a.r.t.e.r R.o.b.e.r.t.s G.o.m.e.z P.h.i.l.l.i.p.s E.v.a.n.s T.u.r.n.e.r D.i.a.z
        P.a.r.k.e.r C.r.u.z E.d.w.a.r.d.s C.o.l.l.i.n.s R.e.y.e.s S.t.e.w.a.r.t M.o.r.r.i.s M.o.r.a.l.e.s
        M.u.r.p.h.y C.o.o.k R.o.g.e.r.s G.u.t.i.e.r.r.e.z O.r.t.i.z M.o.r.g.a.n C.o.o.p.e.r P.e.t.e.r.s.o.n
        B.a.i.l.e.y K.e.l.l.y H.o.w.a.r.d R.a.m.o.s K.i.m C.o.x W.a.r.d R.i.c.h.a.r.d.s.o.n W.a.t.s.o.n
        B.r.o.o.k.s C.h.a.v.e.z W.o.o.d J.a.m.e.s B.e.n.n.e.t.t M.e.n.d.o.z.a R.u.i.z H.u.g.h.e.s P.r.i.c.e
        A.l.v.a.r.e.z C.a.s.t.i.l.l.o S.a.n.d.e.r.s P.a.t.e.l M.y.e.r.s R.o.s.s F.o.s.t.e.r J.i.m.e.n.e.z
        P.o.w.e.l.l J.e.n.k.i.n.s P.e.r.r.y R.u.s.s.e.l.l S.u.l.l.i.v.a.n B.e.l.l C.o.l.e.m.a.n B.u.t.l.e.r
        H.e.n.d.e.r.s.o.n B.a.r.n.e.s F.i.s.h.e.r V.a.s.q.u.e.z S.i.m.m.o.n.s G.r.a.h.a.m M.u.r.r.a.y F.o.r.d
        C.a.s.t.r.o M.a.r.s.h.a.l.l O.w.e.n.s H.a.r.r.i.s.o.n F.e.r.n.a.n.d.e.z W.e.l.l.s W.e.b.b T.u.c.k.e.r
        F.r.e.e.m.a.n B.u.r.n.s H.e.n.r.y S.n.y.d.e.r S.i.m.p.s.o.n C.r.a.w.f.o.r.d J.o.r.d.a.n P.o.r.t.e.r
        H.u.n.t.e.r M.a.s.o.n S.h.a.w G.o.r.d.o.n W.a.r.r.e.n D.i.x.o.n P.a.l.m.e.r S.t.o.n.e K.n.i.g.h.t
        R.i.c.e R.o.s.e C.o.l.e D.e.a.n B.e.r.g E.l.l.i.s W.o.l.f K.l.e.i.n M.ü.l.l.e.r S.c.h.m.i.d.t
        S.c.h.n.e.i.d.e.r F.i.s.c.h.e.r W.e.b.e.r M.e.y.e.r W.a.g.n.e.r B.e.c.k.e.r S.c.h.u.l.z H.o.f.f.m.a.n.n
        K.o.c.h B.a.u.e.r R.i.c.h.t.e.r S.c.h.w.a.r.z B.r.a.u.n Z.i.m.m.e.r.m.a.n.n K.r.a.u.s.e L.e.h.m.a.n.n
        K.ö.h.l.e.r M.a.i.e.r K.a.i.s.e.r F.u.c.h.s V.o.g.e.l I.v.a.n.o.v P.e.t.r.o.v S.i.d.o.r.o.v
        S.m.i.r.n.o.v K.u.z.n.e.t.s.o.v P.o.p.o.v V.o.l.k.o.v N.o.v.a.k N.o.w.a.k K.o.w.a.l.s.k.i
        W.i.ś.n.i.e.w.s.k.i Z.i.e.l.i.ń.s.k.i Ш.е.в.ч.е.н.к.о Б.о.н.д.а.р.е.н.к.о К.о.в.а.л.е.н.к.о
        К.р.а.в.ч.е.н.к.о Т.к.а.ч.е.н.к.о М.е.л.ь.н.и.к П.е.т.р.е.н.к.о І.в.а.н.е.н.к.о С.а.в.ч.е.н.к.о
        S.h.e.v.c.h.e.n.k.o B.o.n.d.a.r.e.n.k.o K.o.v.a.l.e.n.k.o K.r.a.v.c.h.e.n.k.o T.k.a.c.h.e.n.k.o
        M.e.l.n.y.k P.e.t.r.e.n.k.o I.v.a.n.e.n.k.o S.a.v.c.h.e.n.k.o B.o.y.k.o Б.о.й.к.о К.р.а.в.ч.у.к
        K.r.a.v.c.h.u.k О.л.і.й.н.и.к П.о.л.і.щ.у.к L.y.s.e.n.k.o Л.и.с.е.н.к.о R.u.d.e.n.k.o Р.у.д.е.н.к.о
        M.o.r.o.z М.о.р.о.з М.а.р.ч.е.н.к.о Г.о.н.ч.а.р.е.н.к.о П.е.т.р.о.в.а І.в.а.н.о.в.а S.i.l.v.a
        S.a.n.t.o.s F.e.r.r.e.i.r.a C.o.s.t.a O.l.i.v.e.i.r.a R.o.s.s.i R.u.s.s.o F.e.r.r.a.r.i B.i.a.n.c.h.i
        D.u.b.o.i.s M.o.r.e.a.u L.a.u.r.e.n.t S.i.m.o.n M.i.c.h.e.l L.e.r.o.y D.u.r.a.n.d P.e.t.i.t R.o.u.x
        W.a.n.g Z.h.a.n.g L.i.u C.h.e.n Y.a.n.g H.u.a.n.g Z.h.a.o W.u Z.h.o.u S.i.n.g.h K.u.m.a.r S.h.a.r.m.a
        K.h.a.n A.l.i A.h.m.e.d H.a.s.s.a.n S.a.y.e.d I.b.r.a.h.i.m T.a.n.a.k.a S.a.t.o S.u.z.u.k.i
        T.a.k.a.h.a.s.h.i W.a.t.a.n.a.b.e I.t.o Y.a.m.a.m.o.t.o P.a.r.k C.h.o.i J.u.n.g K.a.n.g C.h.o Y.o.o.n
        J.a.n.g L.i.m H.a.n.s.e.n J.o.h.a.n.s.s.o.n A.n.d.e.r.s.s.o.n N.i.l.s.s.o.n L.a.r.s.s.o.n O.l.s.e.n
        J.e.n.s.e.n N.i.e.l.s.e.n C.h.u.r.c.h B.o.n.d L.o.r.d S.h.a.r.p A.d.l.e.r H.o.r.n K.r.a.u.s S.t.e.i.n
        R.o.t.h B.u.s.c.h S.o.m.m.e.r W.i.n.t.e.r F.r.a.n.k E.r.n.s.t K.o.v.á.c.s N.a.g.y T.ó.t.h S.z.a.b.ó
        H.o.r.v.a.t P.o.p.e.s.c.u G.e.o.r.g.e.s.c.u P.a.p.a.d.o.p.o.u.l.o.s D.i.m.i.t.r.o.v I.v.a.n.o.v.a
        P.e.t.r.o.v.a N.o.w.i.c.k.a K.o.w.a.l.s.k.a N.o.w.i.c.k.i K.a.p.l.a.n L.e.v.y C.o.h.e.n F.r.i.e.d.m.a.n
        K.a.t.z W.e.i.s.s K.o.v.a.c M.a.r.k.o O.r.l.o.v B.o.g.d.a.n К.в.і.т.к.а A.l.e.x.a.n.d.e.r A.r.n.o.l.d
        B.a.r.k.e.r B.a.r.r.e.t.t B.a.t.e.s B.i.s.h.o.p B.l.a.k.e B.o.y.d B.r.a.d.l.e.y B.r.y.a.n.t B.u.r.k.e
        B.u.r.t.o.n B.u.s.h B.y.r.n.e C.a.r.p.e.n.t.e.r C.a.r.r.o.l.l C.h.a.p.m.a.n C.h.a.m.b.e.r.s
        C.h.a.n.d.l.e.r C.h.a.n.g C.h.r.i.s.t.e.n.s.e.n C.l.a.r.k.e C.r.a.n.e C.u.n.n.i.n.g.h.a.m R.a.y R.o.y
        Б.о.н.д.а.р Г.о.н.ч.а.р К.о.в.а.л.ь К.р.а.в.е.ц.ь К.у.ш.н.і.р Л.и.т.в.и.н П.а.в.л.е.н.к.о
        Р.о.м.а.н.е.н.к.о С.и.д.о.р.е.н.к.о Т.к.а.ч.у.к В.а.с.и.л.е.н.к.о В.о.л.о.ш.и.н Ю.р.ч.е.н.к.о
        З.а.х.а.р.ч.е.н.к.о Ш.е.в.ч.у.к М.а.з.у.р Т.к.а.ч П.о.п.о.в.и.ч З.а.й.ц.е.в С.о.л.о.в.ь.е.в
        В.а.с.и.л.ь.е.в В.о.л.к.о.в К.о.з.л.о.в Л.е.б.е.д.е.в М.о.р.о.з.о.в Н.о.в.и.к.о.в С.о.к.о.л.о.в R.a.o
        D.a.s A.b.e L.i.n L.a.u H.o N.g X.u S.u.n M.a Z.h.u G.u.o H.e G.a.o L.u.o V.u V.o B.u.i N.g.o L.y V.o.s
        K.o.k
        """.replace(".", "").split()
    FIRST_NAMES = """
        A.l C.h.i.p C.l.a.u.d.e D.a.l.e D.o.n E.d K.i.t L.e.n M.a.c M.a.j.o.r N.o.r.m R.a.v.i R.i.c.h S.a.l T.r.e.y V.a.l W.i.n
        A.l.e.x A.n.n.a A.n.n.i.e H.a.n.n.a M.a.r.k J.a.n.e J.o.h.n N.i.c.k M.i.c.h.a.e.l W.i.l.l.i.a.m W.i.l.l
        G.r.a.n.t P.a.g.e A.p.r.i.l J.u.n.e J.a.n M.a.r O.t.t.o R.o.b.e.r.t D.a.n.i.e.l D.a.v.i.d P.a.u.l
        P.e.t.e.r K.a.t.e H.e.l.e.n M.a.r.i.a J.u.l.i.a S.o.p.h.i.a O.l.i.v.i.a E.m.m.a O.l.e.k.s.a.n.d.r
        D.m.y.t.r.o O.k.s.a.n.a I.r.y.n.a M.a.r.t.a V.i.k.t.o.r S.e.r.g.e.y O.l.e.n.a N.a.t.a.l.i.a T.o.m.m.y
        S.t.e.v.e K.e.v.i.n B.r.i.a.n E.r.i.c J.a.s.o.n T.o.n.y C.i.n.d.y G.r.a.c.e A.m.a.n.d.a E.u.g.e.n.e
        H.u.g.o L.e.o N.o.a.h N.i.n.a А.н.д.р.і.й О.л.е.н.а Н.а.т.а.л.і.я С.е.р.г.і.й Д.м.и.т.р.о І.в.а.н
        М.а.р.і.я О.л.ь.г.а A.a.r.o.n A.b.b.y A.d.a.m A.d.r.i.a.n A.i.d.a.n A.l.a.n A.l.b.e.r.t A.l.i.c.e
        A.l.i.c.i.a A.l.i.n.a A.l.l.e.n A.m.e.l.i.a A.m.y A.n.d.r.e.a A.n.d.r.e.w A.n.d.r.i.i A.n.g.e.l.a
        A.n.n.e A.n.t.o.n A.n.t.o.n.i.o A.r.t.e.m A.r.t.h.u.r B.a.r.b.a.r.a B.e.l.l.a B.e.n.j.a.m.i.n B.e.t.t.y
        B.i.l.l B.o.b B.o.h.d.a.n B.r.u.n.o C.a.r.l C.a.r.l.a C.a.r.l.o.s C.a.r.o.l C.a.r.o.l.i.n.e
        C.h.a.r.l.e.s C.h.a.r.l.o.t.t.e C.h.l.o.e C.h.r.i.s C.h.r.i.s.t.i.n.a C.h.r.i.s.t.o.p.h.e.r C.l.a.i.r.e
        C.l.a.r.a C.o.l.i.n C.o.n.n.o.r D.a.n.a D.a.r.y.a D.e.a.n D.e.n.i.s D.e.n.n.i.s D.i.a.n.a D.i.e.g.o
        D.o.m.i.n.i.c D.o.n.n.a D.o.r.i.s D.o.r.o.t.h.y D.r.e.w D.y.l.a.n E.d.w.a.r.d E.l.e.n.a E.l.i.a.s
        E.l.i.s.a E.l.i.z.a.b.e.t.h E.l.l.a E.l.l.e.n E.m.i.l E.m.i.l.y E.r.i.k E.r.i.k.a E.t.h.a.n E.v.a
        E.v.a.n F.a.t.i.m.a F.e.l.i.x F.i.o.n.a F.l.o.r.i.a.n F.r.a.n.k F.r.e.d G.a.b.r.i.e.l G.a.r.y
        G.e.o.r.g.e G.e.o.r.g.i.a G.i.n.a G.r.e.g G.r.e.g.o.r.y H.a.l H.a.r.r.y H.e.a.t.h.e.r H.e.c.t.o.r
        H.e.n.r.y I.a.n I.g.o.r I.h.o.r I.l.y.a I.n.n.a I.r.i.n.a I.s.a.a.c I.s.a.b.e.l I.v.a.n I.v.y J.a.c.k
        J.a.c.o.b J.a.k.e J.a.m.e.s J.a.m.i.e J.a.n.e.t J.e.a.n J.e.f.f J.e.n.n.i.f.e.r J.e.n.n.y J.e.r.e.m.y
        J.e.r.r.y J.e.s.s.i.c.a J.i.m J.o.a.n J.o.e J.o.n.a.s J.o.n.a.t.h.a.n J.o.r.d.a.n J.o.r.g.e J.o.s.e
        J.o.s.e.p.h J.o.s.h.u.a J.u.a.n J.u.d.y J.u.l.i.a.n J.u.s.t.i.n K.a.r.e.n K.a.r.i.m K.a.r.l
        K.a.t.a.r.i.n.a K.a.t.e.r.y.n.a K.a.t.h.e.r.i.n.e K.a.t.h.y K.e.i.t.h K.e.n K.e.n.n.e.t.h K.i.m
        K.i.r.i.l.l K.y.l.e L.a.r.r.y L.a.u.r.a L.a.u.r.e.n L.e.n.a L.e.o.n L.e.o.n.a.r.d L.i.a.m L.i.l.y
        L.i.n.d.a L.i.s.a L.o.u.i.s L.u.c.a.s L.u.c.y L.u.i.s L.u.k.e M.a.k.s.y.m M.a.r.c.o M.a.r.c.u.s
        M.a.r.g.a.r.e.t M.a.r.i.e M.a.r.i.n.a M.a.r.i.o M.a.r.t.h.a M.a.r.t.i.n M.a.r.y M.a.t.e.o M.a.t.t.h.e.w
        M.a.y.a M.e.g.a.n M.e.l.i.s.s.a M.i.a M.i.g.u.e.l M.i.l.a M.o.h.a.m.e.d M.o.n.i.c.a N.a.d.i.a N.a.n.c.y
        N.a.t.a.l.i.e N.a.t.h.a.n N.e.d N.e.i.l N.i.c.h.o.l.a.s N.i.c.o.l.e N.i.k.i.t.a N.i.k.o.l.a.i N.o.r.a
        O.l.e.g O.l.e.h O.l.g.a O.l.h.a O.m.a.r O.s.c.a.r P.a.b.l.o P.a.m.e.l.a P.a.t.r.i.c.i.a P.a.t.r.i.c.k
        P.a.u.l.a P.a.v.e.l P.a.v.l.o P.e.d.r.o P.e.t.r.o P.h.i.l.i.p P.i.e.r.r.e P.r.i.y.a R.a.c.h.e.l
        R.a.l.p.h R.a.y.m.o.n.d R.e.b.e.c.c.a R.e.g.i.n.a R.e.n.a.t.a R.i.c.a.r.d.o R.i.c.h.a.r.d R.i.t.a
        R.o.g.e.r R.o.m.a.n R.o.n.a.l.d R.o.s.a R.u.s.l.a.n R.u.s.s.e.l.l R.u.t.h R.y.a.n S.a.m.a.n.t.h.a
        S.a.m.u.e.l S.a.n.d.r.a S.a.r.a S.a.r.a.h S.e.a.n S.e.b.a.s.t.i.a.n S.e.r.h.i.i S.e.r.g.i.o S.h.a.r.o.n
        S.h.i.r.l.e.y S.i.l.v.i.a S.i.m.o.n S.o.f.i.a S.t.a.n.i.s.l.a.v S.t.e.f.a.n S.t.e.l.l.a S.t.e.p.h.e.n
        S.t.e.v.e.n S.t.u.a.r.t S.u.s.a.n S.v.i.t.l.a.n.a S.y.l.v.i.a T.a.r.a.s T.a.t.i.a.n.a T.e.d T.e.r.e.s.a
        T.e.r.r.y T.e.t.i.a.n.a T.h.e.o T.h.e.o.d.o.r T.h.e.r.e.s.a T.h.o.m.a.s T.i.m T.i.m.o.t.h.y T.i.n.a
        T.o.d.d T.o.m.a.s T.r.a.c.y V.a.l.e.n.t.i.n.a V.a.l.e.r.i.a V.a.n V.a.n.e.s.s.a V.a.s.y.l V.i.c.t.o.r
        V.i.c.t.o.r.i.a V.i.n.c.e.n.t V.i.r.a V.i.t.a.l.i.i V.o.l.o.d.y.m.y.r W.a.l.t.e.r W.e.n.d.y Y.a.n.a
        Y.a.r.o.s.l.a.v Y.u.l.i.a Y.u.r.i.i Y.u.r.i Z.a.r.a Z.h.a.n.n.a
        """.replace(".", "").split()

    @classmethod
    def setUpClass(cls):
        cls.kit = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
        files, _, _ = EXPORT.kit_files(SKILLS, cls.kit)
        cls.texts = {}
        for src, rel, kind in files:
            if kind == "text":                    # as scan() reads it: with its \\uXXXX escapes too
                text = src.read_text(encoding="utf-8")
                cls.texts[rel.as_posix()] = EXPORT.collapse(text) + "\n" + EXPORT.collapse("\n".join(
                    EXPORT.unescaped(line) for line in text.splitlines() if "\\" in line))
        cls.whole = "\0".join(cls.texts.values())

    def hits(self, name):
        """{term: the first of the kit's files that holds it} for a person of this name."""
        patterns = {term: EXPORT.term_regex(term) for term in EXPORT.name_terms(name)     # "in": quick, and most are not
                    if all(word in self.whole for word in re.findall(r"[^\W_]+", EXPORT.fold(term)))}
        return {term: next((rel for rel, text in self.texts.items() if pattern.search(text)), "between two files")
                for term, pattern in patterns.items() if pattern and pattern.search(self.whole)}

    def test_the_kit_holds_no_common_surname(self):
        """Hundreds of surnames of many languages, each with a made-up first name before and after it. A surname that is an
        ordinary word of the kit is not in the list - Page, Long, Green, White, Day, Li: see step 2 of SKILL.md."""
        for surname in self.SURNAMES:
            with self.subTest(surname=surname):
                self.assertEqual(self.hits(f"{self.GIVEN} {surname}"), {})
                self.assertEqual(self.hits(f"{surname.upper()} {self.GIVEN}"), {})

    def test_a_common_first_name_beside_the_surname(self):
        """In brackets, behind a slash or a comma, after a title, or in place of a part of a double surname it stops nothing.
        In the middle or at the end of the plain name it may be a surname: it stops, alone, and --allow lets it pass.
        Only a first name that the kit's text holds can stop an export at all: "Grant", "April"."""
        held = [first for first in self.FIRST_NAMES if EXPORT.fold(first) in self.whole
                and EXPORT.term_regex(first).search(self.whole)]
        self.assertIn("April", held)
        for first in held:
            for form in ("{given} ({first}) {own}", "{given} {own} ({first})", "{first} ({given}) {own}",
                         "{first}/{given} {own}", "{own}, {first}", "Dr. {first} {own}", "{first} {own}-{first}",
                         "{given} {first} {own}", "{caps} {first}", "{own}enko {first}"):
                name = form.format(first=first, given=self.GIVEN, own=self.OWN, caps=self.OWN.upper())
                plain = form in ("{caps} {first}", "{own}enko {first}") or form == "{given} {first} {own}" and len(first) >= 4
                with self.subTest(name=name):
                    self.assertEqual(set(self.hits(name)), {first} if plain else set())
                    self.assertTrue({self.OWN, self.OWN.upper(), self.OWN + "enko"} & EXPORT.name_terms(name))

    def test_nobodys_whole_name_stands_in_the_kit(self):
        """--allow lets a word such as "Green" pass, and never a whole name: so no common first name stands right before
        such a word anywhere, not even in the script's own list. Write an invented first name there."""
        surnames = ("green", "white", "page", "grant", "long", "li", "day")
        firsts = "|".join(re.escape(name) for name in map(EXPORT.fold, self.FIRST_NAMES) if name not in (*surnames, "kit", "len"))
        pattern = re.compile(rf"(?<!{EXPORT.ALNUM})(?:{firsts})[\W_]*(?:{'|'.join(surnames)})(?!{EXPORT.ALNUM})")
        found = {(rel, hit.group()) for rel, text in self.texts.items() for hit in pattern.finditer(text)}
        self.assertEqual({hit for hit in found if hit[1].replace(" ", "") != "mich" "aelpage"}, set())      # that is a job board

    def test_the_words_kept_out_are_words_of_the_kit(self):
        """A word in KIT_WORDS that stands nowhere else in the kit would stop the people whose surname it is."""
        others = " ".join(text for rel, text in self.texts.items() if not rel.endswith("/export_kit.py"))
        for word in sorted(EXPORT.KIT_WORDS):
            with self.subTest(word=word):
                self.assertTrue(word in EXPORT.GENERAL | EXPORT.PARTICLES or EXPORT.term_regex(word).search(others))

    def test_a_whole_export(self):
        """The script itself writes the kit's zip for such a person."""
        case = NameCase("exported")
        self.addCleanup(case.doCleanups)
        case.setUp()
        first, surname = self.FIRST_NAMES[0], self.SURNAMES[0]
        case.person(f"{self.GIVEN} ({first}) {surname}", experience=[])
        shutil.rmtree(case.skills)
        for skill in self.kit["skills"]:
            shutil.copytree(SKILLS / skill, case.skills / skill, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
        result = case.export()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(case.out.is_file())


class NoTermIsLost(unittest.TestCase):
    def test_the_whole_string_stays_a_term(self):
        """What is taken apart is still checked as written."""
        for name in ("Qvillan (Alex) Qvorenko", "Qarta Lindqvarr-Okaqvor", "Halvquarn, Qanna"):
            self.assertIn(name, EXPORT.name_terms(name))
        for company in ("Fabrikam Glassworks - Bergen office", "Freelance - Adatum"):
            self.assertIn(company, EXPORT.company_terms(company))


class ForeignFiles(NameCase):
    HIDDEN = (".notes.md", ".#notes.md", (".vscode", "settings.json"), (".ipynb_checkpoints", "a.md"), ".env",
              (".pytest_cache", "README.md"), (".git", "config"), (".git", "HEAD.md"),
              ("references", ".old", "deep", "b.md"))
    COPIES = ("notes copy.md", "notes copy 2.md", "notes 2.md", "notes (1).md",
              "notes (conflicted copy 2026-01-01).md", "notes (Ann's conflicted copy 2026-01-01).md",
              "notes - Copy.md", "notes - Copy (2).md", "Copy of notes.md",
              "notes (copy).md", "notes копия.md", "notes.sync-conflict-20260101-120000-ABCDEFG.md", "photo copy.png")

    def test_what_starts_with_a_dot_is_left_out_and_listed(self):
        """A hidden file or folder inside a skill is not shipped, whatever its type, and the report lists it."""
        for name in self.HIDDEN:
            self.put(name, b"{}")
        result = self.export()
        self.assertExported(result)
        self.assertEqual(set(self.zip_names()), base.MINIMAL_ZIP)
        junk = next(line for line in result.stdout.splitlines() if line.startswith("not shipped (junk):"))
        for name in self.HIDDEN:
            self.assertIn("career-demo/" + "/".join(name if isinstance(name, tuple) else (name,)), junk)

    def test_a_copy_that_a_program_made_stops_the_export(self):
        """An old copy may hold what the file no longer does: the export stops and names it."""
        for name in self.COPIES:
            with self.subTest(name=name):
                path = self.put(name, b"clean\n")
                result = self.export()
                self.assertBlocked(result)
                self.assertTrue(any(f"a program made: career-demo/{name} - " in s for s in self.stops(result)),
                                result.stdout)
                path.unlink()

    def test_a_copied_folder_is_named_once(self):
        """All the files of "references 2" are one line of the report."""
        self.put(("references 2", "a.md"), b"clean\n")
        self.put(("references 2", "b.md"), b"clean\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertEqual(len(self.stops(result)), 1, result.stdout)
        self.assertIn("career-demo/references 2 - ", self.stops(result)[0])

    def test_ordinary_names_are_shipped(self):
        """"copy" and a number inside a name are no sign of a copy. (This held before, too.)"""
        names = ("web-copy.md", "copy.md", "photocopy.md", "part-2.md", "v2.md", "plan 2026.md", "notes (draft).md",
                 "copying notes.md", "board-DESKTOP-layout.md")
        for name in names:
            self.put(name, b"clean\n")
        self.assertExported(self.export())
        self.assertLessEqual({base.Z_DEMO + name for name in names}, set(self.zip_names()))

    def test_no_file_of_the_kit_has_such_a_name(self):
        """The real kit is not stopped by its own files."""
        kit = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
        _, _, problems = EXPORT.kit_files(SKILLS, kit)
        self.assertEqual([p for p in problems if "a program made" in p], [])


if __name__ == "__main__":
    unittest.main()

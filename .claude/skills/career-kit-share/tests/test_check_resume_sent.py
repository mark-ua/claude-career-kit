"""check_resume.py and build_resume.py: what goes out is what was checked. The builder writes a short code of the resume into
the properties of the PDF, so a file from another state of resume.json is known also where the page does not show it; what
another program has put on the page is no text for a parser; a contact can show one address and lead to another; and an
older resume still has the former number. The fixtures are those of test_check_resume.py."""
import copy
import json
import re
import unittest

from _kit import load, run
from test_check_resume import BUILD, CHECK, FONTS, NEEDS_PDF, PLAIN, Project, draw_pdf, resume

BUILDER, CHECKER = load(BUILD, "kit_build_resume_sent"), load(CHECK, "kit_check_resume_sent")
P = "https://work.example/portfolio"


def mark(data):
    return BUILDER.document_mark(BUILDER.ascii_dates(BUILDER.validate(BUILDER.clean(copy.deepcopy(data)))))


class Mark(unittest.TestCase):
    def test_the_mark_of_a_resume_that_did_not_change(self):
        """When this fails because the builder prints the same resume.json in another way, give MARK a new number: with the old
        one every PDF that waits to be sent would be refused after the update."""
        data = resume()
        self.assertEqual(mark(data), "r1-5cadb5eebc4a")
        data["meta"].update(company="Litware", page_size="letter")          # printed nowhere
        data["experience"][0]["note"] = "ask about this"
        data["projects"].append({"name": "Draft", "include": False})
        self.assertEqual(mark(data), "r1-5cadb5eebc4a")

    def test_links_of_a_pdf_without_a_mark(self):
        """A PDF of an older builder: a link that moved to its neighbour, which has the same target as the one behind it."""
        def contacts(*links):
            return dict(resume(), contact=[{"text": f"Page {n}", "link": link} for n, link in enumerate(links)])
        one, two = "https://work.example/a", "https://work.example/b"
        now = contacts(one, two, two)
        text = "\n".join(BUILDER.printed_texts(BUILDER.validate(copy.deepcopy(now))))
        texts = {"pypdf": text, "pdfplumber": BUILDER.ascii_dates(text)}
        for links, fits in (([one, two, two], True), ([one, one, two, two, two], True), ([one, one, two], False), ([one, two], False)):
            with self.subTest(links=links):
                found = [x for x in CHECKER.only_in_pdf(now, texts, links) if "link" in x]
                self.assertEqual(found == [], fits)

    def test_every_change_that_a_reader_sees_or_a_click_shows_is_another_mark(self):
        def summary(text):
            return lambda d: d.update(summary=text)
        for name, change in (
                ("a space in a figure", summary(resume()["summary"].replace("400", "4 00"))),
                ("a sign", summary(resume()["summary"] + "!")),
                ("the link of another contact", lambda d: d.update(contact=[*d["contact"][:2], {"text": "example.com/in/jane-roe"},
                                                                            {"text": "Portfolio", "link": d["contact"][2]["link"]}])),
                ("the role", lambda d: d["meta"].update(target_role="Design Lead")),
                ("the order", lambda d: d["experience"].reverse())):
            with self.subTest(change=name):
                data = resume()
                change(data)
                self.assertNotEqual(mark(data), mark(resume()))


@NEEDS_PDF
class Sent(Project):
    def test_a_pdf_whose_page_does_not_show_the_change(self):
        """Two contacts that change their link, a phone number that opened the e-mail, "210" and "2 10": in the preview of 2.19.0
        the old PDF passed."""
        def contacts(*some):
            return lambda d: d.update(contact=[*d["contact"][:2], *some])
        mail = resume()["contact"][1]["link"]
        for name, before, after in (
                ("the wrong word was the link", contacts({"text": "LinkedIn", "link": P}, {"text": "Portfolio"}),
                 contacts({"text": "LinkedIn"}, {"text": "Portfolio", "link": P})),
                ("a neighbour has the same link", contacts({"text": "+47 555 0142", "link": mail}), contacts({"text": "+47 555 0142"})),
                ("a space between two words", lambda d: d.update(summary=d["summary"] + " Ran notable reviews."),
                 lambda d: d.update(summary=d["summary"] + " Ran not able reviews.")),
                ("a space in a figure", lambda d: d.update(summary=d["summary"] + " Ran 210-person teams."),
                 lambda d: d.update(summary=d["summary"] + " Ran 2 10-person teams."))):
            with self.subTest(change=name):
                old, now = resume(), resume()
                before(old)
                after(now)
                pdf = self.built(old)
                self.assertTrue(self.report(pdf, "--resume", self.folder / "resume.json")["ok"])
                self.write("resume.json", now)
                report = self.report(pdf, "--resume", self.folder / "resume.json")
                self.assertEqual(report["only_in_pdf"], ["(something that the page does not show, such as a space between two words or the place of a link)"]
                                 if name != "a space in a figure" else ["cut handoff time from 3 days to 4 hours. Ran 210-person teams."])
                self.assertFalse(report["ok"])

    def test_a_pdf_that_another_program_has_changed(self):
        """A script changes the page and keeps the code of the resume in the properties. The code of the file does not fit any more."""
        import io
        from pypdf import PdfWriter
        pdf = self.built(resume())
        fresh = pdf.read_bytes()
        def with_a_password():                    # it opens without one, and its properties are not to be read in the file
            writer, out = PdfWriter(clone_from=io.BytesIO(fresh)), io.BytesIO()
            writer.encrypt("", "secret")
            writer.write(out)
            return out.getvalue()

        for name, change in (("a byte more", lambda: fresh + b"\n"), ("PDFium", lambda: (fresh + b"\n").replace(b"/Producer (", b"/Producer(")),
                             ("a password", with_a_password), ("an older kit", None)):
            with self.subTest(change=name):
                if change:
                    pdf.write_bytes(change())
                else:                             # no code: its text alone is compared
                    writer, out = PdfWriter(clone_from=str(pdf)), io.BytesIO()
                    writer.add_metadata({"/Producer": "ReportLab PDF Library - (opensource)"})
                    writer.write(out)
                    pdf.write_bytes(out.getvalue())
                report = self.report(pdf, "--resume", self.folder / "resume.json")
                said = [p for p in report["problems"] if p.startswith("the PDF was changed after the build")]
                self.assertEqual((report["ok"], len(said), report["only_in_pdf"]), (not change, int(bool(change)), []))
                self.assertEqual(any("has saved this PDF again after the build" in w for w in report["warnings"]), not change)
        before = re.sub(rb" r\d-[0-9a-f]{12} [0-9a-f]{12}\)", b")" + b" " * 29, fresh)          # as 2.18.0 wrote it, and with something added behind it
        for content, told in ((before, False), (before + b"\n%%EOF\n", True)):
            pdf.write_bytes(content)
            report = self.report(pdf, "--resume", self.folder / "resume.json")
            self.assertEqual((report["problems"], any("has saved this PDF again after the build" in w for w in report["warnings"])), ([], told))

    def test_a_space_between_two_figures(self):
        """"2 10-person teams" and "210-person teams" have the same letters and digits. The end of a line is a space, or stands in a
        word that is longer than the line."""
        for mine, page, same in (("Ran 2 10-person teams.", "Ran 210-person teams.", False), ("Ran 210-person teams.", "Ran 2 10-person teams.", False),
                                 ("Ran 2 10-person teams.", "Ran 2\n10-person teams.", True), ("Ran 2\u00a010-person teams.", "Ran 2 10-person teams.", True),
                                 ("Codes 1000,1001,1002,1003,1004,1005,1006", "Codes 1000,1001,1002,1003,10\n04,1005,1006", True),
                                 ("Codes 1000,1001", "Codes 10\n00,1001", False), ("Codes 1000,1001", "Codes 10 00,1001", False),
                                 ("In 2019 | 12 people", "In 2019\n| 12 people", True)):
            with self.subTest(mine=mine, page=page):
                data = dict(resume(), summary=mine)
                now = "\n".join(BUILDER.printed_texts(BUILDER.ascii_dates(BUILDER.validate(BUILDER.clean(copy.deepcopy(data))))))
                shown = BUILDER.clean({"summary": mine})["summary"]
                self.assertIn(shown, now)
                self.assertEqual(CHECKER.only_in_pdf(data, {"pdfplumber": now.replace(shown, page)}) == [], same)

    def test_figures_in_a_file_of_another_program(self):
        """Its texts are looked for by their words, and each figure is compared with the one in its place: a person sees both when it can be
        one number, and a DOCX has every space as it was typed. sure: (in a DOCX, in a PDF)."""
        for mine, theirs, sure in (
                ("Ran 2 10-person teams", "Ran 210-person teams", (True, False)), ("Ran 210-person teams", "Ran 2 10-person teams", (True, False)),
                ("Ran 2 10-person teams", "Ran 2\n10-person teams", None), ("3.5 years", "35 years", (True, True)), ("35 years", "3.5 years", (True, True)),
                ("a ratio of 3:1", "a ratio of 31", (True, True)), ("Since 2019 - 2021", "Since 2019\u20132021", None),
                ("Since 2019 - 2021", "Since 20192021", (True, True)),
                ("10,000 users", "10000 users", None), ("10'000 users", "10,000 users", None), ("5 000 users", "5\u202f000 users", None),
                ("10,000 users", "10 000 users", (False, False)), ("Ran 2 100-person teams", "Ran 2100-person teams", (False, False)),
                ("1.250 seconds", "1250 seconds", (False, False)), ("3.5 years", "3-5 years", (False, False)), ("10\u00b2 tiles", "102 tiles", (False, False)),
                ("1,250,000 orders", "125,0000 orders", (True, True)), ("1,250,000 orders", "1 250 000 orders", (False, False)),
                ("Sold 10,00,000 books", "Sold 1,000,000 books", (False, False)), ("Grew 2 1/2 shops", "Grew 2\u00bd shops", (False, False)),
                ("Ran 2 10-person teams", "Ran 210-person teams, then ran 2 10-person teams", None),
                # another figure in its place, also one digit more at the beginning or the end of the text
                ("Led 15 designers", "Led 5 designers", (True, True)), ("Mar 2021 - Present", "Mar 2017 - Present", (True, True)),
                ("English (C1)", "English (C2)", (True, True)), ("Served 250 clients", "Served 1,250 clients", (True, True)),
                ("Led a team of 5", "Led a team of 50", (True, False)), ("8 years of practice", "18 years of practice", (True, False)),
                ("Led a team of 5", "Led a team of 5.5", (True, False)), ("Led a team of 5", "Led a team of 5 000", (False, False)),
                ("Led a team of 5", "Led a team of 5 2019 - 2021", None), ("Led a team of 5", "Led a team of 5\n000 users", None),
                ("Shipped version 2. 10 teams use it", "Shipped version 2.10 teams use it", (False, False)),
                # signs that touch a word or a figure
                ("Costs fell by -15% there", "Costs fell by +15% there", (False, False)), ("Costs fell by 15 % there", "Costs fell by 15% there", None),
                ("Costs fell by -15% there", "Costs fell by 15% there", (False, False)), ("Costs fell by 10-15% there", "Costs fell by 10 - 15% there", None),
                ("A budget of $5M there", "A budget of \u20ac5M there", (False, False)), ("Tools written in C++", "Tools written in C", (False, False)),
                ("10+ years of practice", "10 years of practice", (False, False)), ("Python + SQL here", "Python, SQL here", None)):
            with self.subTest(mine=mine, theirs=theirs):
                for exact, expected in zip((True, False), sure or (None, None)):
                    missing, pieces, found = CHECKER.compared({"summary": mine}, {"pypdf": "", "pdfplumber": f"Jane Roe\n{theirs}."}, exact)
                    self.assertEqual(([one for *_, one in found], missing, pieces), ([] if sure is None else [expected], [], []))
        found = CHECKER.compared({"summary": "Ran 2 10-person teams, 1,250,000 orders"}, {"a": "Ran 210-person teams, 1 250 000 orders"}, True)[2]
        self.assertEqual(found, [("Ran 2 10-person", "Ran 210-person", True), ("teams, 1,250,000 orders", "teams, 1 250 000 orders", False)])
        data = resume()
        data["projects"], data["certifications"], data["languages"] = [], [], ""
        data["summary"] = "Product designer with 8 years. Ran 2 10-person teams, 3.5 hours to hand over, in 24/7 shops."
        self.write("resume.json", data)
        lines = ["Product designer with 8 years. Ran 210-person teams, 35 hours to hand over, in 24-7 shops." if "8 years" in line else line
                 for line in PLAIN if "Built a Figma library of 400 components that cut" not in line]
        report = self.report(draw_pdf(self.folder / "drawn.pdf", lines), "--resume", self.folder / "resume.json")
        self.assertTrue(any(p.startswith('the PDF shows "teams, 35 hours" where the resume JSON says "teams, 3.5 hours"') for p in report["problems"]),
                        report["problems"])
        for shown, mine in (("Ran 210-person", "Ran 2 10-person"), ("in 24-7 shops", "in 24/7 shops")):
            self.assertIn(f'the PDF shows "{shown}" where the resume JSON says "{mine}" - look at the page: is it the same?', report["warnings"])
        self.assertTrue(any(w.startswith("lines of the PDF that the resume JSON does not say") and "Ran 210-person" in w for w in report["warnings"]))

    def test_a_text_that_stands_twice_has_to_be_right_twice(self):
        """One right copy hid a wrong one: "210-person" in a bullet, the phrase right in the summary; a job title that also stands in the
        headline."""
        two = {"summary": "Managed 2 10-person teams.", "experience": [{"title": "Product Designer", "bullets": ["Managed 2 10-person teams"]}],
               "headline": "Product Designer | Figma"}
        page = "Product Designer | Figma\nManaged 2 10-person teams.\nProduct Designer\nManaged 2 10-person teams"
        for change, expected in ((("", ""), ([], [], [])), (("\nManaged 2 10", "\nManaged 210"), ([], [], [("Managed 2 10-person", "Managed 210-person", True)])),
                                 (("\nProduct Designer\n", "\nHead of Design\n"), ([], ["Product Designer"], []))):
            with self.subTest(change=change):
                shown = page[:25] + page[25:].replace(*change, 1) if change[0] else page
                if "210" in change[1]:            # only the last one of the two
                    shown = page[::-1].replace("2 10"[::-1], "210"[::-1], 1)[::-1]
                self.assertEqual(CHECKER.compared(two, {"a": shown}, True), expected)
        jobs = {"experience": [{"title": "Lead", "dates": "Jan 2017 - Feb 2021"}, {"title": "Aide", "dates": "Jan 2012 - Feb 2014"}]}
        self.assertEqual(CHECKER.compared(jobs, {"a": "Aide, Jan 2012 - Feb 2014. Lead, Jan 2016 - Feb 2021"})[2],
                         [("Jan 2017 - Feb", "Jan 2016 - Feb", True)])          # not the dates of the other job
        self.assertEqual(CHECKER.compared(jobs, {"a": "Aide, Jan 2012 - Feb 2014. Lead"}), (["Jan 2017 - Feb 2021"], [], []))
        self.assertEqual(CHECKER.compared({"summary": "Write to jane-roe@example.com now"}, {"a": "Write to janeroe@example.com now"}),
                         (["jane-roe@example.com"], [], []))
        year = {"certifications": [{"name": "Certified Planner", "issuer": "Litware Institute", "issued": "Apr 2019"}]}
        for shown, expected in (("Certified Planner, Litware Institute, 2019", ([], [], [])),
                                ("Certified Planner, Litware Institute, 2023", ([], [], [("Institute, 2019", "Institute, 2023", True)])),
                                # the year in front, and the one of the next line behind it: a right file was refused
                                ("2019 Certified Planner, Litware Institute\n2012 - 2016 Bellows College", ([], ["Certified Planner, Litware Institute, 2019"], [])),
                                ("2023 Certified Planner, Litware Institute\n2012 - 2016 Bellows College", (["Certified Planner, Litware Institute, 2019"], [], []))):
            with self.subTest(shown=shown):
                self.assertEqual(CHECKER.compared(year, {"a": shown}), expected)
        # a parser can lose the space between two texts; what is far apart does not belong together; one place of an employer is one job's
        self.assertEqual(CHECKER.compared({"headline": "Designer", "summary": "Led a team"}, {"a": "DesignerLed a team"}), ([], ["Designer", "Led a team"], []))
        self.assertEqual(CHECKER.compared({"headline": "Designer", "summary": "Led a team"}, {"a": "DesignerLed a team"}, True), (["Designer", "Led a team"], [], []))
        one = {"experience": [{"title": "Aide", "company": "Litware", "dates": "Jan 2017 - Feb 2021"}]}
        for words, pieces in (("", []), ("wrote words " * 30, ["Aide | Litware | Jan 2017 - Feb 2021"])):
            self.assertEqual(CHECKER.compared(one, {"a": f"Aide, Litware\n{words}\nJan 2017 - Feb 2021"}), ([], pieces, []))
        three = {"experience": [{"title": title, "company": company, "dates": dates} for title, company, dates in (
            ("Lead", "Contoso", "Jan 2021 - Present"), ("Aide", "Contoso", "Jan 2019 - Dec 2020"), ("Head", "Litware", "Jan 2017 - Dec 2018"))]}
        self.assertEqual(CHECKER.compared(three, {"a": "Lead, Jan 2021 - Present, Contoso\nAide, Jan 2019 - Dec 2020\nHead, Jan 2017 - Dec 2018, Contoso\nLitware"}),
                         ([], ["Aide | Contoso | Jan 2019 - Dec 2020", "Head | Litware | Jan 2017 - Dec 2018"], []))
        for shown, theirs in (("from 45 to 2 minutes; 12 shops", "to 2 minutes"), ("from 45 to 120 minutes, 12", "to 120 minutes"), ("from 4 to 12 minutes, 45", "from 4 to")):          # no dates
            self.assertEqual([(there, sure) for _, there, sure in CHECKER.compared({"summary": "Cut it from 45 to 12 minutes"}, {"a": f"Cut it {shown}"}, True)[2]], [(theirs, True)])
        words = {"summary": "Wrote 40,476 104 labels for shops"}    # a line of another text between, and a space that can be one between thousands
        self.assertEqual(CHECKER.compared(words, {"a": "Wrote 40 476 104 labels\nJane Roe\nfor shops"}), ([], ["Wrote 40,476 104 labels for shops"], []))
        self.assertEqual(CHECKER.compared(words, {"a": "Wrote 40 477 104 labels\nJane Roe\nfor shops"}), (["Wrote 40,476 104 labels for shops"], [], []))
        for shown, exact, sure in (("Grew from 3.9\n2\n13 shops", False, [False]), ("Grew from 3.9\n13 shops", False, []),       # a page number,
                                   ("Grew from 3.9 +351 555 13 shops", False, [False]), ("Grew from 3.9 2 13 shops", True, [True]),     # another column
                                   ("Grew from 13 3.9 shops", False, [True]), ("Grew from 3.9 130 shops", False, [True])):
            with self.subTest(shown=shown):
                self.assertEqual([one for *_, one in CHECKER.compared({"summary": "Grew from 3.9 13 shops"}, {"a": shown}, exact)[2]], sure)

    def test_years_and_telephone_numbers_in_their_place(self):
        """A degree "2012 - 2019" for "2012 - 2016" was "only in pieces" when both right years stood in a job, and so was a telephone number."""
        data = {"contact": [{"text": "+351 555 012 345"}], "experience": [{"title": "Planner", "company": "Contoso", "dates": "Jan 2012 - Feb 2016", "bullets": ["Moved 345 crates"]},
                                                                          {"title": "Aide", "company": "Litware", "dates": "2009 - 2011"}],
                "education": [{"degree": "BA, Planning", "school": "Bellows College", "dates": "2012 - 2016"}], "certifications": [{"name": "Certified Planner", "issuer": "Litware Institute", "issued": "Apr 2016"}]}
        right = {"phone": "+351 555 012 345", "aide": "Aide, Litware, 2009 - 2011", "degree": "BA, Planning, Bellows College, 2012 - 2016", "certificate": "Certified Planner, Litware Institute, 2016"}
        year, line, phone = "2012 - 2016", right["certificate"], right["phone"]
        for change, others, pieces in (
                ({}, [], []), ({"degree": "BA, Planning, Bellows College, 2012 - 2019"}, [(year, "2012 - 2019")], []), ({"degree": "2010 - 2016 BA, Planning, Bellows College"}, [(year, "2010 - 2016")], []),
                ({"degree": "BA, Planning\nBellows College\n2012 - 2019"}, [(year, "2012 - 2019")], []), ({"aide": "Aide, Litware, 2008 - 2011"}, [("2009 - 2011", "2008 - 2011")], []),
                ({"certificate": "2019 Certified Planner (Litware Institute)"}, [(line, "2019")], []), ({"certificate": "2012 Certified Planner (Litware Institute)"}, [], [line]),
                ({"phone": "+351 555 012 445"}, [(phone, "+351 555 012 445")], []), ({"phone": "+351 555 012 3455"}, [(phone, "+351 555 012 3455")], []),
                # right ones in a form of their own, and what a person may add
                ({"degree": "BA, Planning, Bellows College, Sep 2012 - Jun 2016"}, [], [year]), ({"degree": "BA, Planning, Bellows College, 2012-16"}, [], [year]), ({"degree": "BA, Planning, Bellows College, 2016"}, [], [year]),
                ({"degree": "BA, Planning (grade 3.95), Bellows College (founded 2019), 2012 -\n2016"}, [], []), ({"degree": "2012 - 2016 | BA, Planning | Bellows College"}, [], []),
                ({"certificate": "2016 Certified Planner (Litware Institute)"}, [], [line]),
                # another true year in front of the right one
                ({"certificate": "Certified Planner, Litware Institute, valid until 2019, issued 2016"}, [], [line]),
                ({"degree": "BA, Planning, Bellows College, exchange year in Porto 2014 - 2015, degree 2012 - 2016"}, [], [])):
            page = "{phone}\nPlanner, Contoso, Jan 2012 - Feb 2016\nMoved 345 crates\n{aide}\n{degree}\n{certificate}".format(**{**right, **change})
            for exact in (True, False):
                with self.subTest(change=change, exact=exact):
                    self.assertEqual(CHECKER.compared(data, {"a": page}, exact), ([], pieces, [(*one, True) for one in others]))

    def test_a_company_with_its_whole_time_above_its_titles(self):
        """The usual form of a promotion. Its years are true, resume.json does not hold them, and a right file was refused for them; and a
        certificate whose issuer is a number raised an error."""
        jobs = {"experience": [{"title": "Senior Planner", "company": "Contoso", "dates": "2019 - 2021"}, {"title": "Planner", "company": "Contoso", "dates": "2017 - 2019"}]}
        for page, others in (("Contoso, 2017 - 2021\nSenior Planner, 2019 - 2021\nPlanner, 2017 - 2019", []), ("Contoso 2017 - 2021\n2019 - 2021 Senior Planner\n2017 - 2019 Planner", [])):
            with self.subTest(page=page):
                self.assertEqual([one for one in CHECKER.compared(jobs, {"a": page}, True)[2] if one[2]], others)
        for issuer in (365, None, ["Litware"]):
            odd = {"certifications": [{"name": "Certified Planner", "issuer": issuer, "year": 2016}, {"issuer": "Litware", "year": "2016"}]}
            self.assertEqual(len(CHECKER.compared(odd, {"a": "2019 Certified Planner"}, True)), 3)
        for mine, theirs in (("+44 20 5550 0123", "+44 (0)20 5550 0123"), ("+351 555 012 345", "Phone: +351 555 012 345 | 2")):
            with self.subTest(theirs=theirs):
                self.assertEqual([one for one in CHECKER.compared({"contact": [{"text": mine}]}, {"a": theirs}, True)[2] if one[2]], [])

    def test_a_fact_that_belongs_to_another_entry(self):
        """A better title at an older job, an employer or a degree in the place of another: every word of it stands somewhere in resume.json, and
        so nothing was said. Each title, place and date has to stand as often as it is printed, and the three of an entry together."""
        data = {"headline": "Senior Buyer", "summary": "Ships international JavaScript apps in a team based in Porto.", "experience": [
                    {"title": "Senior Buyer", "company": "Fabrikam", "location": "Remote", "dates": "Mar 2021 - Present", "bullets": ["Wrote 40 guides"]},
                    {"title": "Buyer", "company": "Litware", "dates": "Jan 2017 - Feb 2021", "bullets": ["Ran the lab"]},
                    {"title": "Intern", "company": "Adatum", "dates": "Jan 2015 - Dec 2016"}],
                "education": [{"degree": "BSc", "school": "Bellows College", "dates": "2011 - 2015"}], "projects": [{"name": "Atlas", "dates": "Jan 2017 - Feb 2021"}]}
        page = ("Senior Buyer\nShips international JavaScript apps in a team based in Porto.\nSenior Buyer, Fabrikam, Remote\nMar 2021 - Present\nWrote 40 guides\n"
                "Buyer, Litware\nJan 2017 - Feb 2021\nRan the lab\nIntern, Adatum\nJan 2015 - Dec 2016\nBSc, Bellows College 2011 - 2015\nAtlas Jan 2017 - Feb 2021")
        for old, new, named in (("", "", []), ("\nBuyer, L", "\nSenior Buyer, L", ["Senior Buyer"]), ("Intern, A", "Buyer, A", ["Buyer", "Intern"]),
                                ("\nBuyer, Litware", "\nBuyer, Fabrikam", ["Fabrikam", "Litware"]), ("\nBSc", "\nMBA", ["BSc"]),
                                ("Atlas Jan 2017 - Feb 2021", "Atlas 2011 - 2015", ["Jan 2017 - Feb 2021", "Atlas | Jan 2017 - Feb 2021"])):
            with self.subTest(new=new):
                missing, pieces, figures = CHECKER.compared(data, {"a": page.replace(old, new) if old else page})
                self.assertEqual((figures, [text for text in pieces + missing if text in named], bool(pieces + missing)), ([], named, bool(named)))
        swapped = page.replace("Mar 2021 - Present", "#").replace("Jan 2017 - Feb 2021\nRan", "Mar 2021 - Present\nRan").replace("#", "Jan 2017 - Feb 2021")
        self.assertEqual(CHECKER.compared(data, {"a": swapped}), ([], ["Senior Buyer | Fabrikam | Mar 2021 - Present", "Buyer | Litware | Jan 2017 - Feb 2021"], []))
        self.assertEqual(CHECKER.compared(data, {"a": page.replace("Intern, A", "Buyer, A")}, True)[0], ["Intern"])           # a DOCX loses no space
        self.assertEqual(CHECKER.compared(data, {"a": page.replace("Ships inter", "Shipsinter")}), ([], [], []))
        two = {"experience": [{"title": "Lead", "company": "Contoso Ltd", "dates": "Mar 2021 - Present"}, {"title": "Aide", "company": "Contoso", "dates": "Jan 2017 - Feb 2021"}]}
        self.assertEqual(CHECKER.compared(two, {"a": "Contoso Ltd\nLead\nMar 2021 - Present\nAide\nJan 2017 - Feb 2021"}), ([], [], []))      # the company once, above both
        data["name"] = "Jane Roe"
        self.assertEqual(dict(CHECKER.lines_apart(data, page.splitlines())), {})
        self.assertEqual(dict(CHECKER.lines_apart(data, [*page.splitlines(), "Java", "MBA", "Senior Buyer"])), {"Java": True, "MBA": True, "Senior Buyer": True})

    def test_the_same_dates_and_the_same_company_in_another_form(self):
        """Many people write "March 2021 - today" in a file of their own: the right file was refused, and with resume.json brought in line
        the master resume refused it. "Fabrikam" for "Fabrikam Ltd" is a question."""
        job = {"experience": [{"title": "Lead", "company": "Fabrikam Ltd", "dates": "Mar 2021 - Present"}, {"title": "Aide", "company": "Litware", "dates": "Jan 2017 - Feb 2021"}]}
        page = "Lead, Fabrikam Ltd, {}\nAide, Litware, {}"
        for first, second, same in (("March 2021 - Present", "January 2017 \u2013 February 2021", True), ("03/2021 - today", "01.2017 - 02.2021", True), ("Mar 2021 \u2013 now", "Jan 2017-Feb 2021", True),
                                    ("2021-03 - Present", "2017/01 - 2021/02", True), ("Mar '21 - Present", "Jan-17 - Feb-21", True), ("03-2021 to now", "Jan 2017 until Feb 2021", True), ("Mar 2021 to 2022", "Jan 2017 - Feb 2021", False),
                                    ("Mar 21 - Present", "Jan 17 - Feb 21", True), ("Mar 22 - Present", "Jan 17 - Feb 21", False),
                                    ("May 2021 - Present", "Jan 2017 - Feb 2021", False), ("05/2021 - today", "01/2017 - 02/2021", False), ("2021 - Present", "Jan 2017 - Feb 2021", False)):
            with self.subTest(first=first):
                shown = page.format(first, second)
                for exact in (True, False):
                    self.assertEqual(CHECKER.compared(job, {"a": shown}, exact) == ([], [], []), same)
                if same or not first.startswith("2021 "):          # a line can hold the end of a date, and compared() names the text that is missing
                    self.assertEqual(CHECKER.lines_apart({"name": "Jane Roe", **job}, shown.splitlines()) == [], same)
        self.assertEqual(CHECKER.compared(job, {"a": page.format("Mar 2021 - Present", "Jan 2017 - Feb 2021").replace(" Ltd", "")}), ([], [], [("Fabrikam Ltd", "Fabrikam", False)]))
        self.assertEqual(CHECKER.compared(job, {"a": page.format("Mar 2021 - Present", "Jan 2017 - Feb 2021").replace("Fabrikam Ltd", "Contoso Ltd")})[0], ["Fabrikam Ltd"])
        one = {"experience": [{"title": "Aide", "company": "Litware", "dates": "Jan 2017 - Feb 2021"}]}
        for shown in ("Jan '17 - Feb '21\tAide, Litware", "Jan 17 - Feb 21 \u00b7 Aide, Litware", "Jan-17 - Feb-21: Aide, Litware", "Litware (Jan '17 - Feb '21) Aide", "Jan '17 to Feb '21 Aide, Litware",
                      "Aide, Litware 2017-01 to 2021-02", "Aide, Litware January 17 to February 21", "Aide, Litware Jan. 17 until Feb. 21", "Litware, Aide 01/2017 to 02/2021"):
            with self.subTest(shown=shown):
                self.assertEqual(CHECKER.compared(one, {"a": shown}, True), ([], [], []))
        for text, form in (("In March we grew 3.2021 times; 24/7, 12/2019", "In March we grew Mar 2021 times; 24/7, Dec 2019"), ("from 45 to 12 minutes, 3 to 5", "from 45 to 12 minutes, 3 to 5"),
                           ("Jan '17 to now", "Jan 2017 - Present"), ("2021-03 to now", "Mar 2021 - Present"), ("March 21 to today", "Mar 2021 - Present"), ("Sept. 21 to Present", "Sep 2021 - Present"),
                           ("from 2000 to 50,000 readers", "from 2000 to 50,000 readers"), ("from 45 to 2012 shops", "from 45 to 2012 shops"), ("from 2000 to about 50 readers", "from 2000 to about 50 readers"), ("'17 to '21", "'17 - '21"), ("Fall 2019 to Spring 2021", "Fall 2019 - Spring 2021"), ("2019 to Win" "ter 2021", "2019 - Win" "ter 2021"), ("1 March 2021 to 15 April 2022", "1 Mar 2021 - 15 Apr 2022"), ("2019 to mid 2021", "2019 - mid 2021"), ("Jan 17 until Feb 21", "Jan 2017 - Feb 2021"), ("2012 to 2016", "2012 - 2016"), ("Marktstr. 12", "Marktstr. 12"),
                           ("Decreased 30 costs", "Decreased 30 costs"), ("reports for marketing\n15 designers", "reports for marketing\n15 designers"), ("On May 21 we", "On May 21 we"), ("Mar 21 to today", "Mar 2021 - Present"), ("by March\n15 with", "by March\n15 with")):
            self.assertEqual("".join(sign for _, sign in CHECKER.in_one_form(text)), form)
        self.assertEqual(CHECKER.compared({"contact": [{"text": "Marktstr. 12, Munich"}]}, {"a": "Marsstr. 12, Munich"})[0], ["Marktstr. 12, Munich"])

    def test_every_action_of_a_pdf_is_a_link(self):
        """The first action of a link jumps on the page, and a second one writes to somebody else."""
        import io
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

        def to(target):
            return DictionaryObject({NameObject("/S"): NameObject("/URI"), NameObject("/URI"): TextStringObject(target)})
        jump = DictionaryObject({NameObject("/S"): NameObject("/GoTo"), NameObject("/D"): TextStringObject("top"), NameObject("/Next"): ArrayObject([to("mailto:next@x.example")])})
        place = PdfWriter()                       # LibreOffice opens the first page at a place: no link
        place.root_object[NameObject("/OpenAction")] = ArrayObject([place.add_blank_page(100, 100).indirect_reference, NameObject("/XYZ")])
        kept = io.BytesIO()
        place.write(kept)
        self.assertEqual(CHECKER.link_targets(PdfReader(kept)), [])
        writer = PdfWriter()
        page = writer.add_blank_page(100, 100)
        page[NameObject("/Annots")] = ArrayObject([
            DictionaryObject({NameObject("/Subtype"): NameObject("/Link"), NameObject("/A"): to("mailto:first@x.example")}),
            DictionaryObject({NameObject("/Subtype"): NameObject("/Link"), NameObject("/A"): jump, NameObject("/AA"): DictionaryObject({NameObject("/D"): to("mailto:down@x.example")})})])
        page[NameObject("/AA")] = DictionaryObject({NameObject("/O"): to("mailto:page@x.example")})
        writer.root_object[NameObject("/OpenAction")] = to("mailto:open@x.example")
        out = io.BytesIO()
        writer.write(out)
        self.assertEqual([link.split(":")[1].split("@")[0] for link in CHECKER.link_targets(PdfReader(out))], ["first", "next", "down", "open", "page"])

    def test_an_address_in_a_sentence(self):
        """The contact line was compared with the master resume, and the summary was not."""
        master = {"contact": [{"text": "jane&roe@example.com"}], "summary": "Ran support@contoso.example"}
        for text, told in (("Write to roe@example.com", ["roe@example.com"]), ("Write to Jane&Roe@example.com", []), ("Ran support@contoso.example", [])):
            with self.subTest(text=text):
                self.assertEqual(CHECKER.contacts_not_in_master({"contact": [{"text": "jane&roe@example.com"}], "summary": text}, master), told)

    def test_capitals_without_accents_are_a_question(self):
        for mine, theirs, answer in (("J\u00e9r\u00f4me Lef\u00e8vreq", "JEROME LEFEVREQ", ([], [], [("J\u00e9r\u00f4me Lef\u00e8vreq", "JEROME LEFEVREQ", False)])),
                                     ("I\u015f\u0131lq Roe", "I\u015eILQ ROE", ([], [], [("I\u015f\u0131lq Roe", "I\u015eILQ ROE", False)])),
                                     ("J\u00e9r\u00f4me Lef\u00e8vreq", "JEROMA LEFEVREQ", (["J\u00e9r\u00f4me Lef\u00e8vreq"], [], []))):
            with self.subTest(theirs=theirs):
                self.assertEqual(CHECKER.compared({"name": mine}, {"a": f"{theirs}\nPlanner"}), answer)

    def test_facts_exchanged_between_entries(self):
        """An employer that stands in several entries, or is written without "Ltd": titles, employers and dates that had changed places passed without a word."""
        def job(title, company, dates):
            return {"title": title, "company": company, "dates": dates}
        four = [job("Lead", "Contoso", "Jan 2021 - Present"), job("Aide", "Contoso", "Jan 2019 - Dec 2020"), job("Head", "Litware", "Jan 2017 - Dec 2018"), job("Clerk", "Litware", "Jan 2015 - Dec 2016")]
        two = [job("Lead", "Contoso Ltd", "Jan 2019 - Present"), job("Clerk", "Litware Inc", "Jan 2015 - Dec 2018")]

        def page(jobs):
            return "\n".join(f"{one['title']}\n{one['company']}\n{one['dates']}" for one in jobs)

        def named(jobs, text):
            return CHECKER.compared({"experience": jobs}, {"a": text})[1]
        self.assertEqual(named(four, page(four)), [])
        for n, key in ((1, "title"), (1, "company"), (0, "dates")):
            wrong = [dict(one) for one in four]
            wrong[n][key], wrong[n + 2 if n else 2][key] = wrong[n + 2 if n else 2][key], wrong[n][key]
            with self.subTest(key=key):
                self.assertTrue(named(four, page(wrong)))
        short = page(two).replace(" Ltd", "").replace(" Inc", "")
        self.assertEqual(named(two, short), [])
        self.assertEqual(named(two, short.replace("2019 - Present", "#").replace("2015 - Dec 2018", "2019 - Present").replace("#", "2015 - Dec 2018")),
                         ["Lead | Contoso Ltd | Jan 2019 - Present"])
        whole, torn = page([dict(four[0], company="Litware"), dict(four[2], company="Contoso")]), "Lead Jan 2021 -\nLitware Present\nHead Jan 2017 -\nContoso Dec 2018"
        for readings in ({"a": whole, "b": torn}, {"a": torn, "b": whole}):                    # one parser reads the dates in pieces, and what the other saw was dropped
            self.assertTrue(CHECKER.compared({"experience": [four[0], four[2]]}, readings)[1])
        three = [four[0], four[2], four[1]]       # each employer once above its jobs, and the last one under the wrong employer
        above = "Contoso\nLead\nJan 2021 - Present\n{}Litware\nHead\nJan 2017 - Dec 2018{}"
        self.assertEqual(named(three, above.format("Aide\nJan 2019 - Dec 2020\n", "")), [])
        self.assertEqual(named(three, above.format("", "\nAide\nJan 2019 - Dec 2020")), ["Aide | Contoso | Jan 2019 - Dec 2020"])

    def test_what_a_program_repeats_on_every_page(self):
        """The name and the title on top of each page and its number at the foot: they broke a sentence that goes on over the page, and one
        more "UX Designer" in them hid a wrong one below."""
        pages = ["Jane Roe | UX Designer\nJane Roe\nUX Designer\nLed a team of ten\nPage 1 of 2", "Jane Roe | UX Designer\nplanners and made\n2 apps\nPage 2 of 2"]
        self.assertEqual(CHECKER.joined_pages(pages), "Jane Roe | UX Designer\nJane Roe\nUX Designer\nLed a team of ten\nplanners and made\n2 apps")
        self.assertEqual(CHECKER.joined_pages(["Jan 2017 - Feb 2021\nLed", "Jan 2012 - Feb 2014\nMade 2"]), "Jan 2017 - Feb 2021\nLed\nJan 2012 - Feb 2014\nMade 2")
        self.assertEqual(CHECKER.joined_pages(["", "", "a\n3"]), "a")
        feet = ["Led the check-\nJane Roe | Page 1 of 2", "out team\nJane Roe | Page 2 of 2"]            # with words in it, and a word goes on over the page
        self.assertEqual(CHECKER.joined_pages(feet), "Led the check-\nout team\nJane Roe | Page 1 of 2")
        self.assertEqual(CHECKER.lines_apart({"name": "Jane Roe", "summary": "Led the check-out team", "experience": []}, CHECKER.joined_pages(feet).splitlines()), [])

    def test_the_contacts_in_a_file_of_another_program(self):
        """A telephone number has groups of any size, but no digit more; the address of a page is compared sign by sign."""
        for mine, theirs, expected in (
                ("+47 555 01 234", "+47 55501234", ([], [], 0)), ("+47 555 01 234", "Bergen | +47 555 01 234 | 2019", ([], [], 0)),
                ("+47 555 01 234", "+47 555 01 2340", ([], [], 1)), ("+47 555 01 234", "+47 555 10 234", ([], [], 1)), ("+47 555 01 234", "+47 333 88 999", (["+47 555 01 234"], [], 0)),
                ("linkedin.com/in/jane-roe", "www.linkedin.com/in/\njane-roe", ([], [], 0)), ("linkedin.com/in/jane-roe", "linkedin.com/in/jane-roe-2", ([], [], 1)),
                ("linkedin.com/in/jane-roe", "linkedin.com/in/janeroe", ([], [], 1))):
            with self.subTest(mine=mine, theirs=theirs):
                missing, pieces, figures = CHECKER.compared({"contact": [{"text": mine}]}, {"a": f"Jane Roe\n{theirs}\nSummary"}, True)
                self.assertEqual((missing, pieces, len(figures)), expected)
                self.assertEqual([sure for *_, sure in figures], [mine.startswith("+")] * len(figures))          # another number, and a page to compare

    def test_lines_that_resume_json_does_not_say(self):
        """The name on top of the page stood in the address, and so "Jane Doe" was no news. A line that puts the words of the JSON in
        another order says nothing new; page numbers and headings are nobody's claim."""
        data = {"name": "Jane Roe", "contact": [{"text": "jane.roe@example.com"}], "experience": [
            {"title": "Product Designer", "company": "Fabrikam", "location": "Remote", "dates": "Jun 2016 \u2013 Feb 2021", "bullets": ["Made 2 apps"]},
            {"title": "Aide", "company": "Litware", "dates": "Mar 2021 - Present"}]}
        found = dict(CHECKER.lines_apart(data, ["Jane Doe", "Jane Roe", "Page 1 of 2", "2 / 2", "- 2 -", "35%", "50", "About me", "SUMMARY", "Led a studio of 23 designers",
                                                "Product Designer, Fabrikam", "Fabrikam, Remote, Jun 2016-Feb 2021", "2016", "Made 20 apps",
                                                "Fabrikam | Mar 2021 - Present"]))
        self.assertEqual(found, {"Jane Doe": True, "35%": True, "50": True, "Led a studio of 23 designers": True, "Made 20 apps": True,
                                 "Fabrikam | Mar 2021 - Present": True})          # the dates of the other job
        # the bullets that Word's "o" and arrows become, numbers of a list, a word broken at the end of a line, a decimal comma
        data = {"name": "Jane Roe", "summary": "Led the product design of 5 apps, grade 4,75", "experience": [{"title": "Aide", "company": "Litware"}]}
        jobs = dict(data, experience=[{"title": "Deputy Aide", "company": "Litware Toys", "location": "Remote", "dates": "Mar 2021 - Present"}])
        for line, new in (("Aide, Litware Toys", False), ("Deputy Aide, Litware", False), ("Deputy Aide at Litware", False), ("Deputy Aide, Litware To", True), ("Litware Toys CV", True), ("Jane Roe CV", None), ("Mar 2021 - Deputy Aide", False), ("Remote Led the product design", False), ("Deputy Aide", None),
                          ("Litware Toys (Mar 2021 to Present)", None), ("Remote | Litware Toys | from Mar 2021 until now", None), ("Deputy Aide, Toy Litware", True)):
            with self.subTest(line=line):
                self.assertEqual(dict(CHECKER.lines_apart(jobs, [line])), {} if new is None else {line: new})
        facts = {"name": "Jane Roe", "contact": [{"text": "+351 555 0142"}, {"text": "jane.roe@example.com"}], "summary": "Cut the build from 45 to 12 minutes",
                 "experience": [{"title": "Aide", "company": "Zorq", "dates": "Jan 2017 - Feb 2021"}], "education": [{"degree": "BA, Design", "school": "Bellows College"}],
                 "certifications": [{"name": "Certified Planner", "issuer": "Litware Institute", "year": "2019"}]}
        # a label says nothing in front of a fact of its own kind; in front of another one it is a word of a title
        for line, new in (("Phone (+351) 555-0142", None), ("Phone no. +351 555 0142", None), ("Phone (+351) 555-0143", True), ("E-mail address: jane.roe@example.com", None), ("Position | Aide", None),
                          ("Employer Zorq", None), ("Period: 01/2017 - 02/2021", None), ("Degree: BA, Design", None), ("Organisation: Litware Institute", None), ("Date: 2019", None), ("Name: Jane Roe", None),
                          ("Aide, Mobile: Jan 2017 - Feb 2021", True), ("Aide, Web: Zorq", True), ("School Aide", True), ("Company Aide", True), ("Mobile: Jan 2017 - Feb 2021", False), ("Company name: Zorq", None), ("Employer / Dates: Zorq, Jan 2017 - Feb 2021", None), ("Dates / Employer: Zorq, Jan 2017 - Feb 2021", None),
                          ("Degree / School: BA, Design, Bellows College", None), ("Position: Mobile Aide", True), ("Position, Web: Zorq Aide", True), ("Name Company Aide", True), ("Contact Data", None),
                          # a second number beside the right one, one digit more, no "+"; an issuer is no employer
                          ("+351 555 0142 | +351 555 0143", True), ("Phone: +351 555 0142 3", True), ("+351 555 0142, +351 555 0142", None), ("Phone: 351 555 0142", False), ("Zorq, Jan 2017 - Feb 2021, 15", True),
                          ("Date: 2019 - 2020", True), ("Employer: Litware Institute", False), ("Certified Planner, 2019", None),
                          ("Degree: Certified Planner, Litware Institute, 2019", False), ("Contact Information", None), ("TECH STACK:", None), ("Honors & Awards", None), ("Honors", True),
                          ("Zorq, Jan '17 - Feb '21: Aide", None)):
            with self.subTest(line=line):
                self.assertEqual(dict(CHECKER.lines_apart(facts, [line])), {} if new is None else {line: new})
        for lines, expected in ((["Cut the build from 45 to", "12 minutes"], {}), (["Cut the build from 45", "to 2 minutes"], {"to 2 minutes": True}), (["Jane Roe, Aide", "Jane Roe", "Aide", "Zorq"], {"Jane Roe, Aide": False}), (["Jan '17 -", "Feb '21 Aide"], {"Feb '21 Aide": False}),
                                (["Jane Roe", "Jane Roe", "+351 555 0142 | jane.roe@example.com", "jane.roe@example.com"], {}), (["Aide", "Zorq", "Aide"], {"Aide": True})):
            with self.subTest(lines=lines):
                self.assertEqual(dict(CHECKER.lines_apart(facts, lines)), expected)
        for headline in ("", "Designer"):         # the place once more, above the next page
            there = dict(facts, headline=headline, contact=[{"text": "Porto, Portugal"}])
            self.assertEqual(CHECKER.lines_apart(there, ["Jane Roe", "Porto, Portugal", "Aide", "Porto, Portugal"]), [])
        aided = {"name": "Jane Roe", "summary": "Aided the shop", "experience": [{"title": "Aide", "company": "Zorq"}]}          # the title in a longer word
        self.assertEqual(CHECKER.lines_apart(aided, ["the shop; Aided"]), [("the shop; Aided", False)])
        for lines, expected in ((["o Led the product", "o design of 5 apps"], {}), (["\u00d8 Led the product", "\u00d8 5 apps"], {}), (["1. Led the product"], {}),
                                (["o Led 5 studios", "o Led the product"], {"o Led 5 studios": True}), (["R Led the product", "R 5 apps"], {"R Led the product": True, "R 5 apps": True}),
                                (["5 Led the product"], {"5 Led the product": True}), (["Led the prod-", "uct design of 5"], {}), (["grade 4,75, Led"], {"grade 4,75, Led": False}), (["5 apps \u00b7 grade 4.75"], {"5 apps \u00b7 grade 4.75": False}),
                                (["Led the pro"], {"Led the pro": True}), (["Jane Roe - Resume - Page 1"], {}),
                                # labels, headings and dates in a form of one's own say nothing new; a title with one more word does
                                (["Company: Litware, March 2021 \u2013 today"], {"Company: Litware, March 2021 \u2013 today": True}), (["WHERE I WORKED"], {"WHERE I WORKED": False}),
                                (["Awards: 12"], {"Awards: 12": True}), (["Resume - page 2"], {}), (["Core Competencies"], {"Core Competencies": False}), (["Licenses & Certifications"], {"Licenses & Certifications": False}), (["CERTIFIED PLANNER"], {"CERTIFIED PLANNER": True}),
                                (["Position: Aide with Litware"], {}), (["Jane Roe | 1 / 2", "3 | Jane Roe"], {}), (["Led the product design of 5 apps, page 1"], {"Led the product design of 5 apps, page 1": True}),
                                (["Litware Led the product design"], {"Litware Led the product design": True}), (["Jane Roe Led the product design"], {"Jane Roe Led the product design": True}),
                                # a word is a label in front of ":" or of a contact, and not in front of a title; words of headings can be a degree
                                (["Mobile Aide"], {"Mobile Aide": True}), (["Web Aide at Litware"], {"Web Aide at Litware": True}), (["Email: Aide"], {"Email: Aide": True}), (["Aide, no degree"], {"Aide, no degree": True}),
                                (["University degree"], {"University degree": True}), (["Core Data"], {"Core Data": True}), (["Learning and Development"], {"Learning and Development": False}),
                                (["Aide at Litware"], {}), (["Litware | Aide"], {}), (["Lead Aide"], {"Lead Aide": True}), (["Aide \u00b7 Litware \u00b7 5 apps"], {"Aide \u00b7 Litware \u00b7 5 apps": True}),
                                # what stands behind the 90th sign was cut off in the message
                                (["Led the product design of 5 apps, grade 4,75 " + "apps " * 9 + "at Zorq"], {"Led the product design of 5 apps, grade 4,75 " + "apps " * 8 + "apps": True, "at Zorq": True})):
            with self.subTest(lines=lines):
                self.assertEqual(dict(CHECKER.lines_apart(data, lines)), expected)

    def test_links_that_resume_json_does_not_have(self):
        """A click on the right address wrote to somebody else, and nothing on the page shows it."""
        data = {"contact": [{"text": "jane&roe@example.com"}, {"text": "+47 555 01 234", "link": "tel:+4755501234"},
                            {"text": "LinkedIn", "link": "https://www.linkedin.com/in/jane-roe"}, {"text": "old@example.com", "include": False}]}
        for link, page, expected in (("mailto:jane%26roe@example.com", "", (0, 0)), ("mailto:roe@example.com", "", (1, 0)), ("mailto:old@example.com", "", (1, 0)),
                                     ("mailto:jane&roe@example.com?cc=john@example.com", "", (1, 0)), ("mailto:john@example.com", "see john@example.com", (0, 1)),
                                     ("tel:0047 555 01 234", "", (0, 0)), ("tel:+4755501299", "", (0, 1)), ("http://linkedin.com/in/jane-roe/", "", (0, 0)),
                                     ("https://linkedin.com/in/jane-roe?utm_source=x", "", (0, 0)), ("https://linkedin.com/in/john-doe", "", (0, 1))):
            with self.subTest(link=link):
                self.assertEqual(tuple(map(len, CHECKER.links_apart(data, [link], page))), expected)

    def test_a_blank_link_and_a_phone_number_in_brackets(self):
        """"link": " " made the city a link to "%20", and the check refused every new PDF; "tel:(202) ..." stopped the builder."""
        data = resume()
        data["contact"][0]["link"] = " "
        data["contact"] += [{"text": "(202) 555-0142", "link": "tel:(202) 555-0142"},
                            {"text": "Skype", "link": "skype:jane.roe?chat", "include": False}]
        report = self.report(self.built(data), "--resume", self.folder / "resume.json")
        self.assertEqual((report["ok"], report["only_in_pdf"], report["warnings"]), (True, [], []))

    def test_what_another_program_has_put_on_the_page(self):
        """A viewer adds a typed text or a comment behind the file, and the PDF still says that the kit made it."""
        import io
        from pypdf import PdfWriter
        from pypdf.annotations import FreeText, Text
        pdf = self.built(resume())
        writer = PdfWriter(str(pdf), incremental=True)
        writer.add_annotation(0, FreeText(text="Also: PhD in Design", rect=(45, 60, 400, 84)))
        writer.add_annotation(0, Text(text="for me: not a word about Woodgrove Bank", rect=(500, 700, 520, 720)))
        written = io.BytesIO()
        writer.write(written)
        pdf.write_bytes(written.getvalue())
        forbid = self.write("forbid.json", {"claim": [], "disclosure": ["Woodgrove Bank"]})
        report = self.report(pdf, "--resume", self.folder / "resume.json", "--forbid", forbid)
        self.assertEqual(report["forbidden_found"], ["Woodgrove Bank"])
        self.assertTrue(any(p.startswith("another program has put something on its pages: ['Also: PhD in Design'") for p in report["problems"]),
                        report["problems"])
        writer = PdfWriter(clone_from=str(pdf))              # the same in a PDF that another program made
        writer.metadata = {"/Producer": "Another program", "/Title": "Jane Roe"}
        writer.write(str(pdf))
        report = self.report(pdf, "--resume", self.folder / "resume.json")
        self.assertFalse(any("on its pages" in p for p in report["problems"]), report["problems"])
        self.assertTrue(any("'Also: PhD in Design'" in w and "look whether it is meant to go out" in w for w in report["warnings"]), report["warnings"])

    def test_notes_in_the_old_pdf_are_kept_when_a_new_one_is_built(self):
        """A person writes corrections into the PDF as comments, the check says "build it again", and they were gone."""
        import io
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Text
        from pypdf.generic import NullObject
        pdf = self.built(resume())
        writer = PdfWriter(str(pdf), incremental=True)
        for text in ("35% was for the web shop only", "Drop the line on Jira"):
            writer.add_annotation(0, Text(text=text, rect=(500, 700, 520, 720)))
        writer.pages[0]["/Annots"].get_object().append(NullObject())          # an empty entry hid the others
        written = io.BytesIO()
        writer.write(written)
        pdf.write_bytes(written.getvalue())
        report = self.report(pdf, "--resume", self.folder / "resume.json")
        self.assertEqual([("35% was for the web shop only" in p, "changed after the build" in p) for p in report["problems"]], [(True, False)])
        for name in ("_with_notes", "_with_notes2"):
            done = run(BUILD, self.folder / "resume.json", pdf, "--font", *FONTS, cwd=self.root)
            self.assertEqual(done.returncode, 0, done.stderr)
            kept = pdf.with_name(pdf.stem + name + ".pdf")
            self.assertIn(f"it is {kept} now", done.stdout)
            self.assertEqual((len(CHECKER.added_notes(PdfReader(str(kept)))), CHECKER.added_notes(PdfReader(str(pdf)))), (2, []))
            pdf.write_bytes(kept.read_bytes())
        pdf.unlink()
        self.assertNotIn("note:", run(BUILD, self.folder / "resume.json", pdf, "--font", *FONTS, cwd=self.root).stdout)

    def test_a_right_pdf_of_another_program(self):
        """A page number in the middle of a paragraph and a table break a text up for the parsers: the words are all there, and the
        refusal had no way out. A word or a figure that is not there is still refused."""
        texts = {"pypdf": "Introduced monthly usability sessions that\n2\nreduced support tickets by 35%.\nEnglish German\nC1 B2", "pdfplumber": ""}
        for text, whole in (("Introduced monthly usability sessions that reduced support tickets by 35%.", True), ("English (C1), German (B2)", True),
                            ("Introduced monthly usability sessions that reduced support tickets by 3%.", False), ("French (C1)", False),
                            ("reduced support tickets by 350%", False), ("reduced support tickets by 5%", False)):
            with self.subTest(text=text):
                self.assertEqual(CHECKER.in_pieces(text, texts), whole)
        for text, there in (("Cut costs by 12%", "Cut costs by 21%"), ("jane.roe@example.com", "Jane Roe\njane-roe@example.com"),
                            ("+47 555 01 234", "+47 555 10 234"), ("Served 250 clients", "clients served: 1,250"), ("Ran 5 shops", "shops ran: 5.5")):
            self.assertFalse(CHECKER.in_pieces(text, {"a": there}), text)
        for text, there in (("Served 1,250 clients", "clients served: 1 250"), ("Served 1 250 clients", "clients served: 1,250")):
            self.assertTrue(CHECKER.in_pieces(text, {"a": there}), text)
        label = "\u05d3\u05d5\u05d0\u05f4\u05dc"                           # a parser gives the line back as "address :label"
        for shown, whole in (("yael.roe@example.com", True), ("yael-roe@example.com", False)):
            self.assertEqual(CHECKER.in_pieces(f"{label}: yael.roe@example.com", {"a": f"Yael Roe\n{shown} :{label[::-1]}"}), whole)
        self.assertTrue(CHECKER.in_pieces("Support tickets", {"a": "7\ntick-\nets, sup-\nport"}))
        self.assertTrue(CHECKER.in_pieces("\u0627\u0644\u0639\u0631\u0628\u064a\u0629 (B2)", {"a": "(B2) \u0629\u06cc\u0628\u0631\u0639\u0644\u0627"}))
        data = resume()
        data["projects"], data["certifications"], data["languages"] = [], [], ""
        data["headline"] = "Product Designer | Design Systems | Figma, Prototyping"
        data["summary"] = "Product designer with 8 years in web and mobile apps for grocery delivery. Built a Figma library of 400 components."
        data["contact"][0]["text"] = "Springfield, Freedonia"
        lines = [line for line in PLAIN if "Built a Figma library of 400 components that cut" not in line]
        lines[5:5] = ["Page 1 of 2", "Built a Figma library of 400 components."]
        data["experience"][0]["bullets"], data["experience"][0]["intro"] = [], ""
        data["experience"][0]["location"] = "Springfield, Freedonia"
        self.write("resume.json", data)
        report = self.report(draw_pdf(self.folder / "drawn.pdf", lines), "--resume", self.folder / "resume.json")
        self.assertEqual([p for p in report["problems"] if "resume JSON" in p], [])
        self.assertTrue(any(w.startswith("texts of the resume JSON that stand in the PDF in pieces") for w in report["warnings"]), report["warnings"])
        for title, ours in (("Jane Roe - Resume", False), ("Portfolio", False)):          # many scripts use ReportLab
            self.assertEqual(CHECKER.built_by_the_kit({"/Producer": "ReportLab PDF Library", "/Title": title, "/Author": "Jane Roe", "/Creator": "(unspecified)"}), ours)

    def test_a_contact_that_leads_somewhere_else(self):
        """The address was corrected in the text and not in the link: the page is right, and the answer goes to the old one."""
        for text, link, problem, warning in (
                ("jane\u00ad.roe@example.com", "mailto: jane.roe@example.com", False, False), ("jane&roe@example.com", "mailto:jane&roe@example.com", False, False),
                ("jane.roe@example.com", "mailto:jane.roe+cv@example.com", False, False), ("+44 (0)20 5550 0123", "tel:+442055500123", False, False),
                ("+351 555 012 345 / +351 555 012 678", "tel:+351555012678", False, False), ("Vue.js, Node.js", P, False, False),
                ("linkedin.com/in/jane-roe-8a12b3", "https://linkedin.com/in/jane-roe", False, True),
                ("LinkedIn: linkedin.com/in/jane-roe", "https://linkedin.com/in/john-doe", False, True),
                ("LinkedIn: linkedin.com/in/jane-roe", "https://linkedin.com/in/jane-roe?a=1", False, False),
                ("jane.roe@example.com", "mailto:old.address@example.com", True, False),
                ("\u90ae\u7bb1jane.roe@example.com", "mailto:jane.roe@example.com", False, False),
                ("'jane.roe@example.com'", "mailto:jane.roe@example.com", False, False), ("0171/5550123", "tel:+491715550123", False, False),
                ("+43 664 / 555 01 23", "tel:%2B436645550123", False, False), ("0171/5550123", "tel:+491715550132", False, True),
                ("jane.roe@example.com", "mailto:jane.roe@example.co", True, False), ("jane.roe@example.com", "mailto:roe@example.com", True, False),
                ("Write to jane.roe@example.com", "mailto:Jane.Roe@example.com?subject=Hello", False, False),
                ("(202) 555-0142", "tel:+12025550142", False, False), ("+47 555 01 23", "tel:+475550132", False, True),
                ("linkedin.com/in/jane-roe", "https://www.linkedin.com/in/jane-roe/", False, False),
                ("linkedin.com/in/jane-roe", "https://no.linkedin.com/in/jane-roe", False, False),
                ("linkedin.com/in/jane-roe", "https://www.linkedin.com/in/john-doe/", False, True),
                ("janeroe.example", "https://janeroe.example/work?from=cv", False, False), ("Portfolio", P, False, False),
                ("jane&roe@example.com", "mailto:roe@example.com", True, False), ("Mail: jane&roe@example.com", "mailto:roe@example.com", True, False),
                ("jane'roe@example.com", "mailto:roe@example.com", True, False), ("roe@example.com", "mailto:jane&roe@example.com", True, False),
                ("jane&roe@example.com", "mailto:jane%26roe+cv@example.com", False, False), ("jane/roe@example.com", "mailto:roe@example.com", False, True),
                ("jane=roe@example.com", "mailto:roe@example.com", False, True), ("+47 555 01 234|jane.roe@example.com", "mailto:jane.roe@example.com", False, False),
                ("*jane.roe@example.com*", "mailto:jane.roe@example.com", False, False), ("medium.com/@jane.roe", "https://medium.com/@jane.roe", False, False),
                ("example.com/jane,roe", "https://example.com/jane", False, True), ("example.com/jane,roe", "https://example.com/jane,roe", False, False),
                ("jane.roe@example.com", "https://example.com", False, True), ("+47 555 01 234", "mailto:jane.roe@example.com", False, True),
                ("+47 555 01 234", "https://messenger.example/4755501234", False, False), ("(202) 555-0142", "tel:25550142", False, True),
                # the end of an address behind any other sign, two apostrophes, quotes, more recipients
                ("jane.o\u2019roe@example.com", "mailto:roe@example.com", True, False), ("jane\u2013roe@example.com", "mailto:roe@example.com", False, True),
                ("d'arcy.o'roe@example.com", "mailto:roe@example.com", True, False), ("d'arcy.o'roe@example.com", "mailto:d'arcy.o'roe@example.com", False, False),
                ('"jane".roe@example.com', "mailto:roe@example.com", False, True), ('"jane.roe@example.com"', "mailto:jane.roe@example.com", False, False),
                ("jane=ann/roe@example.com", "mailto:ann/roe@example.com", True, False), ("jane.o\u2019roe@example.com", "mailto:jane.o'roe@example.com", False, False),
                ("jane.roe@example.com", "mailto:jane.roe@example.com?cc=john.doe@litware.example", True, False),
                ("jane.roe@example.com", "mailto:jane.roe@example.com?subject=Hi&bcc=john.doe@litware.example", True, False),
                ("jane.roe@example.com, j.roe@example.org", "mailto:jane.roe@example.com,j.roe@example.org", False, False),
                ("jane.roe@example.com | janeroe.example", "https://janeroe.example", False, False),
                # a "+" in front of a number that is dialled at home, a dash of a word processor, a messenger
                ("(202) 555-0142", "tel:+2025550142", False, True), ("0171 5550123", "tel:+1715550123", False, True),
                ("(202) 555\u20130142", "tel:+12025550199", False, True), ("(202) 555\u20130142", "tel:+12025550142", False, False),
                ("+47 555 01 234", "https://wa.me/4755501234", False, False), ("+47 555 01 234", "https://wa.me/4755501299", False, True),
                ("+47 555 01 234", "sms:+47 555 01 299", False, True),
                # a page behind a label, with a port, or without what tells it from others
                ("Portfolio: janeroe.example", "https://johndoe.example", False, True), ("Portfolio: janeroe.example", "https://janeroe.example/work", False, False),
                ("Site: example.com:8080/cv", "https://example.com:9090/cv", False, True), ("linkedin.com/in/jane-roe", "https://www.linkedin.com/", False, True),
                ("scholar.google.com/citations?user=AbC", "https://scholar.google.com/citations", False, True),
                ("linkedin.com/in/jane-roe?utm_source=x", "https://linkedin.com/in/jane-roe", False, False)):
            with self.subTest(text=text, link=link):
                problems, warnings = CHECKER.links_elsewhere({"contact": [{"text": text, "link": link}]})
                self.assertEqual((bool(problems), bool(warnings)), (problem, warning))

    def test_contacts_and_languages_that_the_master_file_does_not_hold(self):
        master, mine = resume(), resume()
        master["contact"].append({"text": "+47 555 01 23", "link": "tel:+475550123"})
        master["languages"] = "English (B1), Freedonian (native)"
        mine["contact"] = [{"text": "Bergen"}, {"text": "jane-roe@example.com", "link": "mailto:jane-roe@example.com"},
                           {"text": "555 01 23"}, {"text": "Portfolio", "link": P}]
        report = self.report(self.built(mine), *self.full(master))
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["contacts_not_in_master"], ["jane-roe@example.com", P])
        self.assertEqual(report["languages_not_in_master"], ["English (C1)"])
        self.assertEqual(len([w for w in report["warnings"] if "that the master resume does not hold" in w]), 2)
        wrong = dict(resume(), contact=[{"text": "jane.roe@example.com", "link": "mailto:old.address@example.com"},
                                        {"text": "+47 555 01 23", "link": "tel:+475550132"}])
        report = self.report(self.built(wrong), "--resume", self.folder / "resume.json")
        self.assertTrue(any('its link writes to "old.address@example.com"' in p for p in report["problems"]), report["problems"])
        self.assertTrue(any('its link leads to "tel:+475550132"' in w for w in report["warnings"]), report["warnings"])
        held = {"contact": [{"text": "+351 555 012 345", "link": "tel:+351555012345"}, {"text": "Mail: jane.roe@example.com"},
                            {"text": "LinkedIn", "link": "https://linkedin.com/in/jane-roe-8a12b3"}]}
        for a, b, same in (("+47 555 01 234", "555 01 234", True), ("0047 555 01 234", "tel:+4755501234", True), ("(202) 555-0142", "+1 202 555 0142", True),
                           ("+39 02 5550 0123", "02 5550 0123", True), ("+380 55 500 01 23", "055 500 01 23", True), ("4755501234", "+47 555 01 234", True),
                           ("06 20 555 0123", "+36 20 555 0123", True), ("8 (029) 555-01-23", "+375 29 555-01-23", True), ("8 (050) 555-01-23", "+380505550123", True),
                           ("1-202-555-0142", "(202) 555-0142", True), ("38 (050) 555-01-23", "050 555 01 23", True), ("91-98555 00123", "98555 00123", True),
                           ("11 5555-0123", "tel:+5491155550123", True), ("55 5555 0123", "tel:+5215555550123", True), ("8 495 555 01 23", "+7 495 555 01 23", True),
                           ("07555 501234", "0555 501234", False), ("0171 5550123", "071 5550123", False), ("030 55501234", "55501234", False),
                           ("47 555 01 234", "55 01 234", False), ("06 20 555 0123", "+37 20 555 0123", False),
                           ("(202) 555-0142", "2 555-0142", False), ("(212) 555-0142", "555-0142", False), ("(11) 95555-0123", "1 95555-0123", False),
                           ("12025550142", "(202) 555-0142", True), ("380555000123", "055 500 01 23", True), ("+20 2 555 0142", "2 555 0142", True),
                           ("+47 555 01 234 ext. 12", "tel:+4755501234;ext=12", True), ("+47 555 01 234 x13", "tel:+4755501234;ext=12", False),
                           ("+47 555 01 234", "tel:+4755501234;ext=12", True), ("+47 555 01 234", "55 01 234", False),
                           ("+47 555 01 234", "+46 555 01 234", False), ("+47 555 01 234", "+47 555 01 23", False), ("+351 555 012 345", "55 012 345", False),
                           ("(202) 555-0142", "+20 25 55 01 42", False), ("47 555 01 234", "+47 555 01 234", True), ("8 (495) 555-01-23", "+84 955 550 123", False)):
            with self.subTest(a=a, b=b):
                self.assertEqual((CHECKER.same_number(a, b), CHECKER.same_number(b, a)), (same, same))
        self.assertEqual(CHECKER.numbers_in("+1 202 555 0142 ext. 12, 0171/5550123 or +351 555 012 345 / +351 555 012 678"),
                         ["+1 202 555 0142 ext. 12", "0171/5550123", "+351 555 012 345", "+351 555 012 678"])
        self.assertEqual(CHECKER.numbers_in("Some Street 12 / 10115 Springfield"), [])
        self.assertEqual(CHECKER.numbers_in("+1\u2011202\u2011555\u20110142"), ["+1-202-555-0142"])
        for text, told in (("janeroe.co", ["janeroe.co"]), ("Portfolio: johndoe.example", ["johndoe.example"]), ("janeroe.com", []), ("Vue.js, Node.js", []),
                           ("jane.roe@example.com&john.doe@litware.example", ["john.doe@litware.example"]), ("roe@example.org", ["roe@example.org"])):
            self.assertEqual(CHECKER.contacts_not_in_master({"contact": [{"text": text}]}, {"contact": [
                {"text": "janeroe.com"}, {"text": "jane.roe@example.com"}, {"text": "jane.o\u2019roe@example.org"}]}), told)
        for text, link in (("+351 555 012 34", ""), ("Phone", "tel:+35155501234"), ("jane.roe@example.co", ""), ("Mail", "mailto:jane.roe@example.co"),
                           ("linkedin.com/in/jane-roe", ""), ("LinkedIn", "https://linkedin.com/in/jane-roe"), ("LinkedIn", "https://linkedin.com")):
            with self.subTest(text=text, link=link):                         # a part of the right one is another one
                self.assertEqual(len(CHECKER.contacts_not_in_master({"contact": [{"text": text, "link": link}]}, held)), 1)
        for ours, theirs, told in (("roe@example.com", "jane&roe@example.com", 1), ("jane&roe@example.com", "roe@example.com", 1), ("jane/roe@example.com", "roe@example.com", 1),
                                   ("jane&roe@example.com", "Mail: Jane&Roe@example.com", 0), ("jane.roe@example.com", "'jane.roe@example.com'", 0)):
            for key in ("text", "link"):          # the end of an address is another person's
                with self.subTest(ours=ours, theirs=theirs, key=key):
                    one = {"text": "Mail", key: ours if key == "text" else f"mailto:{ours}"}
                    self.assertEqual(len(CHECKER.contacts_not_in_master({"contact": [one]}, {"contact": [{"text": theirs}]})), told)
        self.assertEqual(CHECKER.contacts_not_in_master({"contact": [{"text": "Site", "link": "https://example.com"}]},
                                                        {"contact": [{"text": "jane.roe@example.com"}]}), ["https://example.com"])
        for ours, theirs, told in (("https://linkedin.com/in/jane-roe", "https://www.linkedin.com/in/jane-roe/?utm_source=share", 0),
                                   ("https://linkedin.com/in/jane-roe", "https://www.linkedin.com/in/jane-roe/en", 0),
                                   ("https://linkedin.com/in/jane-roe", "https://www.linkedin.com/in/jane-roe-2", 1),
                                   ("https://linkedin.com/in/jane-roe?a=1", "https://linkedin.com/in/jane-roe", 1)):
            self.assertEqual(len(CHECKER.contacts_not_in_master({"contact": [{"text": "LinkedIn", "link": ours}]},
                                                                {"contact": [{"text": "LinkedIn", "link": theirs}]})), told)
        mine["languages"] = "English | Freedonian (native)"                  # less is no new fact, and a bar is a comma
        mine["contact"] = [*master["contact"][:2], {"text": "+351 555 012 345, +351 555 012 678 (Viber 24/7)"}, {"text": "+44 20 5550 0123"}]
        master["contact"] += [mine["contact"][2], {"text": "+44 (0)20 5550 0123", "include": False}]
        report = self.report(self.built(mine), *self.full(master))
        self.assertEqual((report["contacts_not_in_master"], report["languages_not_in_master"], report["warnings"]), ([], [], []))

    def test_a_name_beside_a_sign_of_an_address(self):
        """An anchor and a "+" for a space separate words in an address; "C#" and "C++" keep their signs."""
        for tail, found in (("work#contoso", ["Contoso"]), ("contoso#results", ["Contoso"]), ("?client=woodgrove+bank", ["Woodgrove Bank"]),
                            ("work", [])):
            with self.subTest(link=tail):
                data = resume()
                data["contact"][2] = {"text": "Portfolio", "link": "https://work.example/" + tail}
                forbid = self.write("forbid.json", {"disclosure": ["Contoso", "Woodgrove Bank"]})
                self.assertEqual(self.report(self.built(data), "--forbid", forbid)["forbidden_found"], found)
        self.assertFalse(CHECKER.forbidden("C", "C# and C++"))
        for term, text in (("C++Builder", "C++Builder 12"), ("Visual C++", "Visual C++17"), ("Visual C#", "Visual C#10"), ("A+B testing", "A+B testing"),
                           ("Kubernetes", "Docker+Kubernetes")):
            with self.subTest(term=term):
                self.assertTrue(CHECKER.forbidden(term, text))

    def test_headings_as_the_page_prints_them(self):
        """A space too many or a soft hyphen in a heading of one's own: "missing section headings" after every build."""
        data = resume()
        data["meta"]["labels"] = {"experience": "Work  Experience ", "education": "Educa\u00adtion and training"}
        report = self.report(self.built(data), "--resume", self.folder / "resume.json")
        self.assertEqual((report["ok"], report["problems"]), (True, []))


class Scripts(unittest.TestCase):
    def test_the_signs_of_other_scripts_are_usual(self):
        """The vowels and tones of Thai and Hindi, the comma of Arabic, the joiner of Persian; not an accent that stands alone."""
        for text in ("\u0e19\u0e31\u0e01\u0e2d\u0e2d\u0e01\u0e41\u0e1a\u0e1a", "\u0921\u093f\u091c\u093c\u093e\u0907\u0928\u0930\u0964",
                     "\u062a\u0635\u0645\u064a\u0645\u060c \u0628\u062d\u062b", "\u0645\u06cc\u200c\u0634\u0648\u062f", "\u05d1\u05f3"):
            with self.subTest(text=text):
                self.assertEqual(CHECKER.odd_characters(text), [])
        self.assertEqual(CHECKER.odd_characters("cafe\u0301 \u200dx \u2605"), ["\u0301", "\u200d", "\u2605"])

    def test_a_heading_that_one_parser_turns_round(self):
        """pypdf gives Hebrew and Arabic lines back from their end: the headings were "missing", and no DOCX could go out."""
        label = "\u05e0\u05d9\u05e1\u05d9\u05d5\u05df \u05ea\u05e2\u05e1\u05d5\u05e7\u05ea\u05d9"
        for shown in (label, label[::-1]):
            present, in_order, missing = CHECKER.section_report(f"Jane Roe\n{shown}\nmore\n", {"experience": label}, ["experience"])
            self.assertEqual((present, in_order, missing), (["experience"], True, []))

    def test_scripts_that_the_builder_draws_wrong(self):
        """Hindi and Tamil need their vowels moved, Hebrew and Arabic their direction; Thai, Greek and Chinese do not."""
        for text, wrong in (("\u05e2\u05d1", True), ("\u0639\u0631", True), ("\u0921\u093f", True), ("\u0ba4\u0bae\u0bbf", True),
                            ("\u0e19\u0e31\u0e01", False), ("\u4e2d\u6587", False), ("\u03b1\u0416\u00e9a", False)):
            with self.subTest(text=text):
                self.assertEqual({BUILDER.drawn_wrong(c) for c in text}, {wrong})

    @NEEDS_PDF
    def test_a_character_that_no_parser_reads_back_is_named_by_the_builder(self):
        self.assertEqual(BUILDER.missing_glyphs(["A\U00020bb7"], FONTS[0]), ["\U00020bb7"])


if __name__ == "__main__":
    unittest.main()

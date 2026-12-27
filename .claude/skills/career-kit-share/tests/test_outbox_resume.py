"""outbox.py with a real resume attached: check reruns check_resume.py on the file.

The resume PDF is built with career-resume-tailor/scripts/build_resume.py from a made-up
master resume; the tests skip themselves without reportlab, pypdf and pdfplumber, or when
the builder finds no TrueType font on the machine.

A test with an "Until 2.11.0" comment pins down a defect found in a review and fixed; the
comment says what happened before.
"""
import datetime as dt
import io
import json
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from _kit import child_env, has, load, run, script

OUTBOX = script("career-apply", "outbox.py")
BUILDER = script("career-resume-tailor", "build_resume.py")
FOLDER = "2026-01-10_northwind_product-designer"
PDF = "Jane_Roe_Product_Designer_Northwind.pdf"
MASTER = {
    "meta": {"page_size": "a4"},
    "name": "Jane Roe",
    "headline": "Product Designer | Design systems | Figma",
    "contact": [{"text": "Lisbon, Portugal"}, {"text": "jane.roe@example.com", "link": "mailto:jane.roe@example.com"}],
    "summary": "Product designer with eight years of practice in interface design for web and mobile products. "
               "Built design systems and onboarding flows for subscription billing.",
    "skills": [{"label": "Design", "items": "Interaction design, Design systems, User research, Usability testing"},
               {"label": "Tools", "items": "Figma, FigJam, Framer, Miro, Jira"}],
    "experience": [
        {"title": "Senior Product Designer", "company": "Fabrikam Ltd", "location": "Remote", "dates": "Mar 2021 - Present",
         "intro": "Design lead for the billing console of a subscription product.",
         "bullets": ["Built a design system of 120 components and cut design handoff from three days to one",
                     "Started a research library that halved repeated customer interviews in one year",
                     "Mentored two junior designers and set up weekly design critiques with the developers"]},
        {"title": "UX Designer", "company": "Tailspin Toys", "location": "Lisbon", "dates": "Jan 2017 - Feb 2021",
         "intro": "Designer in a team of six for an online store.",
         "bullets": ["Redesigned the checkout flow for web and mobile and documented 300 user journeys",
                     "Prototyped 15 product features together with engineers",
                     "Ran monthly usability tests with five customers on new checkout ideas"]}],
    "projects": [],
    "education": [{"degree": "BA, Graphic Design", "school": "Bellows College", "dates": "2012 - 2016"}],
    "certifications": [],
    "languages": "English (C1)",
}


def write_json(path, data):
    Path(path).write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build(master, folder, name=PDF, docx=None):
    """resume.json (the master with the vacancy in meta) and the PDF built from it, in `folder`."""
    resume = {**master, "meta": {"page_size": "a4", "target_role": "Product Designer", "company": "Northwind"}}
    write_json(Path(folder) / "resume.json", resume)
    args = [Path(folder) / "resume.json", Path(folder) / name] + (["--docx", Path(folder) / docx] if docx else [])
    return run(BUILDER, *args, cwd=folder)


@unittest.skipUnless(has("reportlab", "pypdf", "pdfplumber"), "needs reportlab, pypdf and pdfplumber")
class ResumeAttached(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stock = tempfile.TemporaryDirectory()
        cls.addClassCleanup(stock.cleanup)
        cls.stock = Path(stock.name)
        built = build(MASTER, cls.stock)
        if built.returncode:
            raise unittest.SkipTest("build_resume.py cannot build a PDF here: " + (built.stderr or built.stdout).strip())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.career = self.root / "career"
        self.apps = self.career / "applications"
        self.apps.mkdir(parents=True)
        (self.career / "job-search").mkdir()
        write_json(self.career / "master-resume.json", MASTER)
        (self.career / "candidate.md").write_bytes(b"# Candidate profile\n\n- Name: Jane Roe\n")

    def package(self, name=FOLDER, stock=None, message=None, **over):
        """An e-mail to the address in the posting with the resume attached; keyword arguments change any field."""
        folder = self.apps / name
        folder.mkdir()
        app = {"vacancy": {"key": "other:northwind-product-designer", "title": "Product Designer", "company": "Northwind",
                           "url": ""},
               "channel": "gmail", "from": "jane.roe@example.com", "subject": "Application: Product Designer - Jane Roe",
               "recipient": {"name": "", "address": "jobs@northwind.example", "source": "the posting"},
               "message_file": "message.md", "attachments": [PDF], "form_answers": []}
        for field in ("key", "title", "company", "url"):
            if field in over:
                app["vacancy"][field] = over.pop(field)
        app.update(over)
        write_json(folder / "application.json", app)
        body = message or "Hello,\n\nI would like to apply for the Product Designer role at Northwind.\n\nJane Roe\n"
        (folder / "message.md").write_bytes(body.encode("utf-8"))
        write_json(folder / "forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank"]})
        for file in ("resume.json", PDF):
            shutil.copyfile((stock or self.stock) / file, folder / file)
        newer = (folder / "resume.json").stat().st_mtime + 5
        os.utime(folder / PDF, (newer, newer))
        return folder

    def outbox(self, *args, **env):
        return run(OUTBOX, *args, cwd=self.root, env=child_env(**env))

    def code(self, folder):
        result = self.outbox("check", folder)
        found = re.search(r"^code: ([0-9a-f]{12})$", result.stdout, re.M)
        self.assertTrue(found, f"check gave no code:\n{result.stdout}{result.stderr}")
        return found.group(1)

    def approve(self, folder):
        code = self.code(folder)
        self.ok(self.outbox("audit", folder, "--code", code, "--verdict", "GO"))   # the reviewer's GO, then the yes
        return self.ok(self.outbox("approve", folder, "--code", code))

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def refused(self, result, *words):
        text = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, text)
        self.assertNotIn("Traceback", text)
        for word in words:
            self.assertIn(word, text)
        return result

    def test_a_package_with_a_resume_that_passes_the_checker_gets_a_code(self):
        """Letter, recipient, subject and a resume that check_resume.py accepts: OK and a code."""
        result = self.ok(self.outbox("check", self.package()))
        self.assertRegex(result.stdout, r"(?m)^code: [0-9a-f]{12}$")

    def test_a_changed_resume_file_or_another_attachment_is_another_package(self):
        """One byte more in the approved PDF, the same resume built once more, or another file of the same content, and begin refuses."""
        folder = self.package()
        self.approve(folder)
        approved = (folder / PDF).read_bytes()
        with open(folder / PDF, "ab") as handle:
            handle.write(b"\n")
        self.refused(self.outbox("begin", folder), f"{PDF}: the PDF was changed after the build", "refused: fix the problems")
        (folder / PDF).write_bytes(approved)
        self.ok(build(MASTER, folder, PDF))       # another second in its properties
        if (folder / PDF).read_bytes() != approved:
            self.refused(self.outbox("begin", folder), "the package changed after the user's yes")
        other = self.package("2026-01-11_northwind_product-designer-again")
        self.approve(other)
        copy = "Jane_Roe_Designer_Northwind.pdf"
        shutil.copyfile(other / PDF, other / copy)
        app = read_json(other / "application.json")
        app["attachments"] = [copy]
        write_json(other / "application.json", app)
        self.refused(self.outbox("begin", other), "the package changed after the user's yes")

    def another_program(self, path, change=lambda writer: None, **properties):
        """Save a PDF as another program does: its own properties, and nothing of the kit's."""
        from pypdf import PdfWriter
        writer = PdfWriter(clone_from=str(path))
        writer.metadata = {"/Producer": "Another program", "/Title": "Jane Roe", **{f"/{key}": value for key, value in properties.items()}}
        change(writer)
        out = io.BytesIO()
        writer.write(out)
        path.write_bytes(out.getvalue())

    def test_a_resume_older_than_resume_json(self):
        """One with the builder's code was compared with resume.json as a whole, so its date says nothing: a remark was added there. One of
        2.18.0 is built again. In a person's own PDF can still stand what the JSON has lost, and "rebuild it" put the kit's in its place."""
        folder = self.package()
        fresh = (folder / PDF).read_bytes()

        def check():
            older = (folder / "resume.json").stat().st_mtime - 60
            os.utime(folder / PDF, (older, older))
            return self.outbox("check", folder)

        self.assertNotIn("resume.json", self.ok(check()).stdout)
        (folder / PDF).write_bytes(re.sub(rb" r\d-[0-9a-f]{12} [0-9a-f]{12}\)", b")" + b" " * 29, fresh))
        self.refused(check(), f"{PDF} is older than resume.json - build it again")
        self.another_program(folder / PDF)
        self.assertIn(f"note: resume.json was changed after {PDF} was saved - what it has lost since may still stand in the PDF", self.ok(check()).stdout)
        jobs = json.loads(json.dumps(MASTER["experience"]))
        jobs[1]["bullets"].append("Led a studio of 23 designers")    # taken out of resume.json after the file was saved
        with tempfile.TemporaryDirectory() as other:
            self.ok(build(dict(MASTER, experience=jobs), other, PDF))
            (folder / PDF).write_bytes((Path(other) / PDF).read_bytes())
        self.another_program(folder / PDF)
        self.refused(check(), f'{PDF} says "', 'Led a studio of 23 designers", and resume.json, which was changed after it, does not - take it out there',
                     "save the PDF once more in that program")
        (folder / PDF).write_bytes(fresh)
        write_json(folder / "resume.json", dict(read_json(folder / "resume.json"), headline="Product Designer | Figma"))
        self.refused(check(), "it was built from another version; build it again")

    def test_a_resume_that_was_made_for_another_company_or_another_paper(self):
        """The folder was copied for the next vacancy, and resume.json in it is the old one."""
        folder = self.package()
        data = read_json(folder / "resume.json")
        for company, asked in (("Contoso", True), ("Northwind Ltd", False), ("Confidential", False), ("", False)):
            with self.subTest(company=company):
                write_json(folder / "resume.json", dict(data, meta=dict(data["meta"], company=company)))
                words = self.ok(self.outbox("check", folder)).stdout
                self.assertEqual("resume.json was made for Contoso (meta.company), and this application goes to Northwind" in words, asked)
        for size, asked in (("a4", False), ("letter", True), ("", False)):
            with self.subTest(size=size):
                write_json(folder / "resume.json", dict(data, meta=dict(data["meta"], page_size=size)))
                self.assertEqual("not the size that the resume JSON asks for" in self.ok(self.outbox("check", folder)).stdout, asked)

    def test_a_pdf_of_another_program_is_read_as_an_extra_file_is(self):
        """Its properties, a file inside it, an address behind a link: the same file in extra_attachments was refused, as the resume it got a
        code. A PDF of the builder has none of them."""
        folder = self.package()
        fresh = (folder / PDF).read_bytes()
        self.another_program(folder / PDF)
        words = self.ok(self.outbox("check", folder)).stdout
        self.assertIn("another program made this PDF, not build_resume.py", words)
        self.assertNotIn("lines of the PDF", words)
        for name, change, properties, said in (
                ("a client", lambda w: None, {"Subject": "version for Woodgrove Bank"}, "(properties and links): forbidden terms present: ['Woodgrove Bank']"),
                ("a claim", lambda w: None, {"Company": "Kubernetes team"}, "(properties and links): forbidden terms present: ['Kubernetes']"),
                ("a path", lambda w: None, {"SourceFile": "/Users/jane/Fabrikam/cv.indd"}, "a local path in its properties or links ['/Users/jane"),
                ("a file", lambda w: w.add_attachment("contract.txt", b"secret"), {}, "has files embedded in it ['contract.txt']")):
            with self.subTest(name=name):
                (folder / PDF).write_bytes(fresh)
                self.another_program(folder / PDF, change, **properties)
                self.refused(self.outbox("check", folder), f"{PDF}", said)

        def leads_to(target):                     # the page is right, and a click on the address goes to another person
            def change(writer):
                from pypdf.generic import NameObject, TextStringObject
                for ref in writer.pages[0]["/Annots"]:
                    ref.get_object()["/A"].get_object()[NameObject("/URI")] = TextStringObject(target)
            (folder / PDF).write_bytes(fresh)
            self.another_program(folder / PDF, change)
            return self.outbox("check", folder)
        self.refused(leads_to("mailto:roe@example.com"), 'a link in the PDF leads to "mailto:roe@example.com", an address that neither its page nor the resume JSON shows')
        words = self.ok(leads_to("https://www.linkedin.com/in/john-doe")).stdout
        self.assertIn('note: links in the PDF that the resume JSON does not have lead to "https://www.linkedin.com/in/john-doe" - look whether they are right', words)
        self.assertIn('note: links in the PDF that the resume JSON does not have lead to "mailto:jane.roe+cv@example.com"', self.ok(leads_to("mailto:jane.roe+cv@example.com")).stdout)
        # "2 0 R" and "/Subtype /XML" stand in the bytes of every PDF, and are no claim
        (folder / PDF).write_bytes(fresh)
        self.another_program(folder / PDF)
        for terms in ({"claim": ["R", "C", "XML", "ID"], "disclosure": []}, ["Kubernetes", "R", "Root", "Pages", "Catalog", "ID"]):          # a plain list too
            write_json(folder / "forbid.json", terms)
            words = self.ok(self.outbox("check", folder)).stdout
        self.assertIn('a viewer shows its title, "Jane Roe"', words)
        def left_over(writer):                    # a text that no page shows: a client's name in it counts, a claim does not
            from pypdf.generic import TextStringObject
            writer._add_object(TextStringObject("(Kubernetes R)"))
        write_json(folder / "forbid.json", {"claim": ["Kubernetes"], "disclosure": []})
        (folder / PDF).write_bytes(fresh)
        self.another_program(folder / PDF, left_over)
        self.assertNotIn("Kubernetes", self.ok(self.outbox("check", folder)).stdout)
        write_json(folder / "forbid.json", {"claim": [], "disclosure": ["Kubernetes"]})
        self.refused(self.outbox("check", folder), "(left in its bytes): forbidden terms present: ['Kubernetes']")
        # words of a program in an XMP packet are no claim, and its title and its author are for a person to see
        packet = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><illustrator:Type>Document</illustrator:Type><xmpG:swatchName>R=41 G=171 B=226</xmpG:swatchName>'
                  "<dc:title><rdf:Alt><rdf:li>{}</rdf:li></rdf:Alt></dc:title></rdf:RDF></x:xmpmeta>")

        def described(words):
            def change(writer):
                from pypdf.generic import DecodedStreamObject, NameObject
                stream = DecodedStreamObject()
                stream.set_data(packet.format(words).encode("utf-8"))
                writer.root_object[NameObject("/Metadata")] = writer._add_object(stream)
            (folder / PDF).write_bytes(fresh)
            self.another_program(folder / PDF, change, Title="Resume for Contoso", Author="John Smithq")
            return self.outbox("check", folder)
        write_json(folder / "forbid.json", {"claim": ["R", "Illustrator", "Title", "Kubernetes"], "disclosure": []})
        self.assertIn('its properties show the title "Resume for Contoso" and the author "John Smithq" - look whether an employer may see that',
                      self.ok(described("Jane Roe")).stdout)
        self.refused(described("Kubernetes lead"), "(properties and links): forbidden terms present: ['Kubernetes']")
        self.another_program(folder / PDF)
        write_json(folder / "resume.json", dict(read_json(folder / "resume.json"), skills=[{"label": "Design", "items": ["Figma"]}]))
        self.refused(self.outbox("check", folder), "no resume can be built from the resume JSON as it is now (skills[1]")

    def test_the_resume_checker_is_run_again_on_the_attached_file(self):
        """A "claim" term, a job unlike the master resume, no resume.json or a damaged PDF block the package."""
        folder = self.package()
        write_json(folder / "forbid.json", {"claim": ["Framer"], "disclosure": []})
        self.refused(self.outbox("check", folder), f"{PDF}: forbidden terms present: ['Framer']")
        write_json(folder / "forbid.json", {"claim": [], "disclosure": []})
        master = json.loads(json.dumps(MASTER))
        master["experience"][1]["title"] = "Designer"
        write_json(self.career / "master-resume.json", master)
        self.refused(self.outbox("check", folder), "does not match any job in the master resume")
        write_json(self.career / "master-resume.json", MASTER)
        (folder / PDF).write_bytes(b"%PDF-1.4 not really")
        newer = (folder / "resume.json").stat().st_mtime + 5
        os.utime(folder / PDF, (newer, newer))
        self.refused(self.outbox("check", folder), f"{PDF}: the resume checker failed")
        (folder / "resume.json").unlink()
        self.refused(self.outbox("check", folder), "resume.json is missing - the attachment cannot be checked")

    def test_words_copied_from_the_posting_are_a_note(self):
        """With vacancy.md in the folder, 5+ words of the posting in the message are an "echo" note, not a problem."""
        folder = self.package(message="Hello,\n\nAt Northwind I want to shape the future of our billing console "
                                      "together with engineers.\n\nJane Roe\n")
        (folder / "vacancy.md").write_bytes(b"# Product Designer at Northwind\n- URL: https://northwind.example/jobs/1\n\n"
                                            b"You will shape the future of our billing console together with engineers.\n")
        result = self.ok(self.outbox("check", folder))
        self.assertTrue(any(line.startswith("note: echo in message.md:") and "billing console" in line
                            for line in result.stdout.splitlines()), result.stdout)

    def test_e_mail_is_outside_the_daily_limit_and_indeed_inside(self):
        """Five LinkedIn applications started today stop an Indeed one, not an e-mail."""
        day = dt.date.today()
        for number in range(5):
            folder = self.package(f"2026-02-{number + 1:02}_litware{number}_ui-designer", key=f"linkedin:41000000{number:02}",
                                  title=f"UI Designer {number}", company=f"Litware{number}", channel="linkedin-message",
                                  url=f"https://www.linkedin.com/jobs/view/41000000{number:02}/", attachments=[],
                                  recipient={"name": "Pat Poster", "address": "", "source": "the posting"},
                                  message=f"Hello Pat,\n\nAbout the UI Designer {number} role at Litware{number}.\n")
            self.approve(folder)
            self.ok(self.outbox("begin", folder))
            self.ok(self.outbox("finish", folder, "--status", "sent", "--evidence", "the sent bubble"))
        mail = self.package()
        self.approve(mail)
        self.ok(self.outbox("begin", mail))
        self.ok(self.outbox("finish", mail, "--status", "sent", "--evidence", "in Sent, no failure notice"))
        board = self.package("2026-01-12_contoso_product-designer", key="indeed:0123abcd", company="Contoso",
                             channel="indeed", url="https://www.indeed.com/viewjob?jk=0123abcd",
                             message="Hello,\n\nI would like to apply for the Product Designer role at Contoso.\n")
        self.approve(board)
        result = self.outbox("begin", board)
        if dt.date.today() != day:
            self.skipTest("the day changed during the test")
        self.refused(result, "5 LinkedIn / Indeed applications were already started today")

    def test_the_manual_channel_is_approved_and_handed_off_never_begun(self):
        """channel manual: begin refuses; handoff with the code shown records handed-off and ends the yes."""
        folder = self.package(channel="manual")
        self.approve(folder)
        self.refused(self.outbox("begin", folder), "channel is manual - hand off instead of sending")
        self.ok(self.outbox("handoff", folder, "--code", self.code(folder), "--evidence", "the user pastes it"))
        log = read_json(folder / "send-log.json")
        self.assertEqual(log["status"], "handed-off")
        self.assertNotIn("approval", log)

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_docx_resume_is_checked_by_its_words_and_needs_its_pdf(self):
        """A .docx is checked by its words only (a note says so) and needs the PDF of the same name."""
        folder = self.package()
        docx = PDF[:-4] + ".docx"
        self.ok(build(MASTER, folder, PDF, docx))
        newer = (folder / "resume.json").stat().st_mtime + 5
        for name in (PDF, docx):
            os.utime(folder / name, (newer, newer))
        app = read_json(folder / "application.json")
        app["attachments"] = [docx]
        write_json(folder / "application.json", app)
        self.assertIn(f"note: {docx}: its layout was not checked - open it and look at it",
                      self.ok(self.outbox("check", folder)).stdout.splitlines())
        write_json(folder / "forbid.json", {"claim": ["Framer"], "disclosure": []})
        self.refused(self.outbox("check", folder), f"{docx}: forbidden terms present: ['Framer']")
        write_json(folder / "forbid.json", {"claim": ["Word", "Template"], "disclosure": ["Woodgrove Bank"]})
        self.ok(self.outbox("check", folder))     # the names of the format's own elements are nobody's words
        from docx import Document
        clean, changed = (folder / docx).read_bytes(), Document(str(folder / docx))
        changed.core_properties.title = "/Users/jane/Fabrikam/cv.docx"
        changed.core_properties.comments = "draft for Woodgrove Bank"
        changed.save(str(folder / docx))
        self.refused(self.outbox("check", folder), f"{docx}: a local path in its properties or links ['/Users/jane",
                     f"{docx} (properties and links): forbidden terms present: ['Woodgrove Bank']")
        (folder / docx).write_bytes(clean)
        write_json(folder / "forbid.json", {"claim": [], "disclosure": []})
        (folder / PDF).unlink()
        self.refused(self.outbox("check", folder), f"{docx}: build the PDF of the same name too")

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_docx_that_says_something_else_than_resume_json(self):
        """An older DOCX copied back last, beside a fresh PDF: it was only looked through for forbidden names. One that another
        program saved may have a layout and words of its own: a person reads those, but no text of the JSON may be missing."""
        import datetime as dt
        from docx import Document
        docx = PDF[:-4] + ".docx"
        new = dict(MASTER, summary=MASTER["summary"] + " Costs: +15%. Profit: -25%.", languages="English (C1), Portuguese (B2)")
        write_json(self.career / "master-resume.json", new)
        folder = self.package()
        app = read_json(folder / "application.json")
        write_json(folder / "application.json", dict(app, attachments=[docx]))
        with tempfile.TemporaryDirectory() as other:
            self.ok(build(new, other, PDF, docx))
            fresh = (Path(other) / docx).read_bytes()

        def check(words):
            self.ok(build(new, folder, PDF))
            (folder / docx).write_bytes(words)
            return self.outbox("check", folder)

        def saved(change):                        # by Word: the date of the last change is another one
            path = folder / "by hand.docx"
            path.write_bytes(fresh)
            document = Document(str(path))
            change(document)
            document.core_properties.modified = dt.datetime(2026, 1, 9, 12, 0)
            document.save(str(path))
            words = path.read_bytes()
            path.unlink()
            return words

        self.assertNotIn("resume.json", self.ok(check(fresh)).stdout)
        jobs = [dict(j) for j in new["experience"]]
        jobs[1]["bullets"] = [*jobs[1]["bullets"], "Led a studio of 23 people"]
        for name, older, shown in (
                ("signs", dict(new, summary=MASTER["summary"] + " Costs: -15%. Profit: +25%."), "Costs: -15%."),
                ("levels", dict(new, languages="English (B2), Portuguese (C1)"), "English (B2), Portuguese (C1)"),
                ("more", dict(new, experience=jobs), "Led a studio of 23 people"),
                ("less", dict(new, languages=""), "English (C1), Portuguese (B2)")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as other:
                self.ok(build(older, other, PDF, docx))
                self.refused(check((Path(other) / docx).read_bytes()), f"{docx} does not say what resume.json says: ", shown,
                             "build it again")
        self.assertNotIn("resume.json", self.ok(check(saved(lambda d: None))).stdout)
        words = self.ok(check(saved(lambda d: d.add_paragraph("References on request")))).stdout
        self.assertIn(f'note: {docx} says more than resume.json, or has other signs or another order: "References on request" - read it', words)
        self.refused(check(saved(lambda d: d.paragraphs[-1].clear())),
                     f'{docx}: texts of resume.json are missing in it: "English (C1), Portuguese (B2)"', "build only the PDF again")

        def another_date(document):               # its words all stand somewhere in the file, and so nothing was said
            document.add_paragraph("Curriculum Vitae")
            document.add_paragraph("Driving licence: B")
            line = next(p for p in document.paragraphs if "Mar 2021 - Present" in p.text)
            line.runs[0].text = line.text.replace("Mar 2021", "Mar 2017")
        self.refused(check(saved(another_date)), f'{docx} says "Mar 2017 - Present" where resume.json says "Mar 2021 - Present"')

        def more_lines(document):                 # they were "1 more", and a heading came first
            for text in ("Curriculum Vitae", "Driving licence: B", "Speaks at meetups", "English (C1)  |  Portuguese (B2)"):
                document.add_paragraph(text)
        words = self.ok(check(saved(more_lines))).stdout
        self.assertIn('order: "Driving licence: B"; "Speaks at meetups"; "English (C1) | Portuguese (B2)"; "English (C1), Portuguese (B2)"; '
                      '"Curriculum Vitae" - read it', words)
        self.assertIn(f"note: {docx} was changed or saved in another program after the build - look for lines in it that are struck out", words)

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_design_of_the_persons_own_with_the_title_of_the_kit(self):
        """A script of theirs made it with the same library: "built from another version, build it again", and that put the kit's in its place."""
        from docx import Document
        docx, folder = PDF[:-4] + ".docx", self.package()
        write_json(folder / "application.json", dict(read_json(folder / "application.json"), attachments=[docx]))
        self.ok(build(MASTER, folder, PDF, docx))
        mine = Document()
        mine.core_properties.title = "Jane Roe - Resume"
        table = mine.add_table(1, 2)
        lines = [p.text for p in Document(str(folder / docx)).paragraphs]
        table.cell(0, 0).text, table.cell(0, 1).text = "\n".join(lines[:9]), "\n".join(["My profile", *lines[9:]])
        mine.save(str(folder / docx))
        words = self.ok(self.outbox("check", folder)).stdout
        self.assertIn(f'note: {docx} says more than resume.json, or has other signs or another order: "My profile"', words)
        self.assertIn(f"{folder / docx}".replace(".docx", "_old.docx"), self.ok(build(MASTER, folder, PDF, docx)).stdout)
        whole = bytearray((folder / docx).read_bytes())          # a byte that no text needs: Word would not open the file
        whole[whole.index(b"docProps/thumbnail.jpeg") + 60] ^= 255
        (folder / docx).write_bytes(whole)
        self.refused(self.outbox("check", folder), f"{docx} is damaged (a full disk, a broken copy)")

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_space_that_is_gone_in_a_docx_is_another_number(self):
        """"2 10-person teams" became "210-person teams": in a file as it was built, in one that a script changed and whose dates are the old
        ones, in one of 2.18.0, and in an old one that was saved in Word a minute before resume.json."""
        from docx import Document
        docx, folder = PDF[:-4] + ".docx", self.package()
        write_json(folder / "application.json", dict(read_json(folder / "application.json"), attachments=[docx]))

        def as_built(document):
            return False

        def by_a_script(document):
            document.paragraphs[0].runs[0].bold = False
            return True

        def of_an_older_kit(document):
            document.core_properties.identifier = ""
            return True

        def saved_in_word(document):
            document.core_properties.modified = document.core_properties.modified.replace(year=2026)
            return True

        def checks(before, now, *ways):
            """[(the way, the answer of outbox.py)] for the DOCX of one summary beside the resume.json and the PDF of another."""
            old, new = (dict(MASTER, summary=f"{text} {MASTER['summary']}") for text in (before, now))
            write_json(self.career / "master-resume.json", new)
            with tempfile.TemporaryDirectory() as other:
                self.ok(build(old, other, PDF, docx))
                fresh = (Path(other) / docx).read_bytes()
            self.ok(build(new, folder, PDF))
            for way in ways:
                (folder / docx).write_bytes(fresh)
                document = Document(str(folder / docx))
                if way(document):
                    document.save(str(folder / docx))
                if way is saved_in_word:
                    past = (folder / "resume.json").stat().st_mtime - 60
                    os.utime(folder / docx, (past, past))
                yield way, self.outbox("check", folder)

        shown = {as_built: "it was built from another version: build it again", of_an_older_kit: "or changed after the build: write into resume.json",
                 by_a_script: f'{docx} says "Managed 210-person" where resume.json says "Managed 2 10-person"',
                 saved_in_word: f'{docx} says "Managed 210-person" where resume.json says "Managed 2 10-person"'}
        for way, result in checks("Managed 210-person teams.", "Managed 2 10-person teams.", *shown):
            with self.subTest(way=way.__name__):
                self.refused(result, shown[way], "210-person")
        for way, result in checks("A notable result.", "A not able result.", as_built, by_a_script):
            with self.subTest(way=way.__name__, change="a space between two words"):
                if way is as_built:
                    self.refused(result, "notable", shown[as_built])
                    continue                      # in the file of a person it is for a person to read
                self.assertRegex(self.ok(result).stdout, r"says more than resume\.json, or has other signs or another order: .*notable")
        for _, result in checks("Served 10 000 shops.", "Served 10,000 shops.", by_a_script):
            self.assertIn(f'note: {docx} says "Served 10 000 shops" where resume.json says "Served 10,000 shops" - is it the same?', self.ok(result).stdout)

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_docx_changed_by_hand_is_the_persons_work(self):
        """Links, a page number, a tracked change and a hyphen that never ends a line change no word. When resume.json is
        brought in line with the file it goes out, though it is the older one of the two; the builder does not write over it."""
        from docx import Document
        from docx.oxml import OxmlElement
        docx = PDF[:-4] + ".docx"
        folder = self.package()
        app = read_json(folder / "application.json")
        write_json(folder / "application.json", dict(app, attachments=[docx]))

        def node(name, text=None, **attributes):
            out = OxmlElement(f"w:{name}")
            if text:
                out.text = text
            for key, value in attributes.items():
                out.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + key, value)
            return out

        def by_hand(change):
            self.ok(build(dict(MASTER, headline="Product Designer | End-to-end work"), folder, PDF))
            write_json(self.career / "master-resume.json", dict(MASTER, headline="Product Designer | End-to-end work"))
            (folder / docx).unlink(missing_ok=True)
            self.ok(build(dict(MASTER, headline="Product Designer | End-to-end work"), folder, PDF, docx))
            document = Document(str(folder / docx))
            change(document)
            document.core_properties.last_modified_by = "Jane Roe"
            document.core_properties.modified = document.core_properties.modified.replace(year=2026)
            document.save(str(folder / docx))
            return self.outbox("check", folder)

        def field_link(document):                 # as Pages writes it, and often Word
            run = next(p for p in document.paragraphs if "jane.roe@example.com" in p.text).runs[0]._r
            before, _, after = run.text.partition("jane.roe@example.com")
            run.text = before
            for part in (node("fldChar", fldCharType="begin"), node("instrText", ' HYPERLINK "mailto:jane.roe@example.com" '),
                         node("fldChar", fldCharType="separate"), node("t", "jane.roe@example.com"), node("fldChar", fldCharType="end"),
                         node("t", after)):
                run.append(part)

        def tracked(document):
            paragraph = next(p for p in document.paragraphs if "eight years" in p.text)
            deleted, gone = node("del", author="Jane"), node("r")
            gone.append(node("delText", "nine"))
            deleted.append(gone)
            paragraph._p.insert(1, deleted)

        def no_break(document):
            run = next(p for p in document.paragraphs if "End-to-end" in p.text).runs[0]._r
            before, after = run.text.split("-to", 1)
            run.text = before
            run.append(node("noBreakHyphen"))
            run.append(node("t", "to" + after))

        for change in (field_link, tracked, no_break):
            with self.subTest(change=change.__name__):
                words = self.ok(by_hand(change)).stdout
                self.assertNotIn("resume.json", words)

        def reworded(document):
            run = next(p for p in document.paragraphs if "15 product features" in p.text).runs[0]
            run.text = "Prototyped 15 product features side by side with engineers"
        self.refused(by_hand(reworded), 'it says "Prototyped 15 product features side by side with engineers"')
        words, old = (folder / docx).read_bytes(), (folder / docx).stat().st_mtime
        jobs = json.loads(json.dumps(MASTER["experience"]))
        jobs[1]["bullets"][1] = "Prototyped 15 product features side by side with engineers"
        mine = dict(MASTER, headline="Product Designer | End-to-end work", experience=jobs)
        self.refused(build(mine, folder, PDF, docx), "after the build and may hold corrections", "build the PDF only")
        self.assertEqual((folder / docx).read_bytes(), words)
        self.ok(build(mine, folder, PDF))
        write_json(self.career / "master-resume.json", mine)
        os.utime(folder / docx, (old - 60, old - 60))
        self.assertNotIn("resume.json", self.ok(self.outbox("check", folder)).stdout)

        def moved_link(document):
            part = document.part.relate_to("mailto:john.doe@litware.example", "http://schemas.openxmlformats.org/officeDocument/2006/"
                                           "relationships/hyperlink", is_external=True)
            self.assertTrue(part)
        self.assertIn('links in it that resume.json does not have lead to "mailto:john.doe@litware.example"', self.ok(by_hand(moved_link)).stdout)

        def opens_another_mailbox(document):      # the page shows jane.roe@..., and a click writes to roe@...
            link = document.part.relate_to("mailto:roe@example.com", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
            document.paragraphs[2]._p.append(node("hyperlink"))
            document.paragraphs[2]._p[-1].set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", link)
        self.refused(by_hand(opens_another_mailbox), 'a link in it leads to "mailto:roe@example.com", an address that neither its page nor resume.json shows')

        def another_name_on_top(document):        # and it was "and 3 more", behind the headings
            for number in range(14):
                document.add_paragraph(f"Zorq{'abcdefghijklmn'[number]} talks")
            document.sections[0].header.paragraphs[0].text = "Jane Doe"
        self.assertIn('"Jane Doe"', self.ok(by_hand(another_name_on_top)).stdout.split("says more than resume.json")[1])

        def another_title(document):              # the title of the other job, whose words all stand in the file
            run = next(run for p in document.paragraphs for run in p.runs if MASTER["experience"][1]["title"] in run.text)
            run.text = run.text.replace(MASTER["experience"][1]["title"], MASTER["experience"][0]["title"])
        self.assertIn("fewer or more times: ", by_hand(another_title).stdout)

        def drawn_shape(document):                # a link of an old Word stands in the shape itself
            document.paragraphs[2].runs[0]._r.append(node("pict"))
            shape = document.paragraphs[2].runs[0]._r[-1]
            shape.append(shape.makeelement("{urn:schemas-microsoft-com:vml}shape", {"href": "mailto:john.doe@litware.example"}))
        self.refused(by_hand(drawn_shape), 'a link in it leads to "mailto:john.doe@litware.example"')
        self.assertIn("a part of it is another file (altChunk) whose words were not read", self.ok(by_hand(lambda d: d.element.body.insert(0, node("altChunk")))).stdout)

        def building_block(document, words="[Type here] TBD Kubernetes"):          # it stands on no page: Word offers it to insert
            from docx.opc.packuri import PackURI
            from docx.opc.part import Part
            block = Part(PackURI("/word/glossary/document.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document.glossary+xml",
                         b'<w:glossaryDocument xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:glossaryDocument>' % words.encode(),
                         document.part.package)
            document.part.relate_to(block, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/glossaryDocument")
        write_json(folder / "forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank"]})
        self.assertNotIn("Kubernetes", self.ok(by_hand(building_block)).stdout)
        self.refused(by_hand(lambda document: building_block(document, "Built for Woodgrove Bank")),
                     "(building blocks of its template): forbidden terms present: ['Woodgrove Bank'] - copy its text into a new document, or send the PDF")

        def page_field(document):                 # "PAGE \\* Arabic" is Word's way to write a number, and no language of the user
            document.sections[0].footer.paragraphs[0].add_run()._r.append(node("instrText", " PAGE \\* Arabic \\* MERGEFORMAT "))
        write_json(folder / "forbid.json", {"claim": ["Arabic"], "disclosure": []})
        self.ok(by_hand(page_field))
        write_json(folder / "forbid.json", {"claim": [], "disclosure": []})

        reworded_file = by_hand(reworded)         # the corrected DOCX stays at home, and the PDF goes out
        self.assertEqual(reworded_file.returncode, 1)
        write_json(folder / "application.json", dict(app, attachments=[PDF]))
        self.assertIn("note: the DOCX beside it was changed after the build, and only the PDF goes out: ", self.ok(self.outbox("check", folder)).stdout)
        write_json(folder / "application.json", dict(app, attachments=[docx]))
        self.ok(by_hand(lambda d: None))
        whole = (folder / docx).read_bytes()
        for name, broken in (("cut", whole[:9000]), ("one byte", whole[:len(whole) // 2] + bytes([whole[len(whole) // 2] ^ 1]) + whole[len(whole) // 2 + 1:])):
            (folder / docx).write_bytes(broken)
            with self.subTest(name=name):
                self.refused(self.outbox("check", folder), f"{docx} is damaged (a full disk, a broken copy) - save it once more in the program that made it")
        (folder / docx).write_bytes(whole)

        words = by_hand(lambda d: d.add_paragraph("Led a studio of 23 designers"))
        self.assertIn('says more than resume.json, or has other signs or another order: "Led a studio of 23 designers"', self.ok(words).stdout)
        os.utime(folder / docx, (old - 60, old - 60))                 # taken out of resume.json after the file was saved
        self.refused(self.outbox("check", folder), '"Led a studio of 23 designers", and resume.json, which was changed after it, does not')
        for name, change in (("Google Docs", lambda core: None), ("TextEdit", lambda core: re.sub(r"<dcterms:.*</dcterms:modified>", "", core)),
                             ("Pages", lambda core: re.sub(r"<dcterms:created.*?</dcterms:created>", "", core)),
                             ("textutil", lambda core: re.sub(r"<(dc:identifier|cp:revision)>.*?</\1>", "", core))):
            self.ok(build(MASTER, folder, PDF))
            (folder / docx).unlink()
            self.ok(build(MASTER, folder, PDF, docx))
            with zipfile.ZipFile(folder / docx) as z:
                parts = {n: z.read(n) for n in z.namelist()}
            core = change(parts.pop("docProps/core.xml").decode("utf-8"))
            parts.update({"docProps/core.xml": core.encode("utf-8")} if core else {})
            with zipfile.ZipFile(folder / docx, "w") as z:
                for part, content in parts.items():
                    z.writestr(part, content)
            with self.subTest(saved_by=name):
                self.refused(build(MASTER, folder, PDF, docx), "after the build and may hold corrections")

        self.ok(build(MASTER, folder, PDF))
        (folder / docx).unlink()
        self.ok(build(MASTER, folder, PDF, docx))
        document = Document(str(folder / docx))   # a script leaves the dates of the file as they are, and other words
        reworded(document)
        document.save(str(folder / docx))
        self.refused(build(MASTER, folder, PDF, docx), "after the build and may hold corrections")
        jobs = json.loads(json.dumps(MASTER["experience"]))
        jobs[1]["bullets"][1] = "Prototyped 15 product features side by side with engineers"
        self.ok(build(dict(MASTER, experience=jobs), folder, PDF))       # the way that the refusal names
        write_json(self.career / "master-resume.json", dict(MASTER, experience=jobs))
        self.assertNotIn("resume.json", self.ok(self.outbox("check", folder)).stdout)

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_the_layout_that_a_person_adds_to_a_docx(self):
        """SKILL.md: bring the JSON in line with the file and build only the PDF. The DOCX is the older one then, and its page number, its
        header and its own headings have no place in the JSON. A claim beside them is still stopped."""
        from docx import Document
        docx, folder = PDF[:-4] + ".docx", self.package()
        app = dict(read_json(folder / "application.json"), attachments=[docx])
        write_json(folder / "application.json", app)
        mine = dict(MASTER, summary=f"{MASTER['summary']} Case studies at https://janeroe.example.",
                    contact=[*MASTER["contact"], {"text": "LinkedIn", "link": "linked\u00adin.com/in/jane-roe"}])
        write_json(self.career / "master-resume.json", mine)
        self.ok(build(mine, folder, PDF, docx))
        (self.root / "none").mkdir()
        (self.root / "none" / "docx.py").write_text("raise ImportError('no python-docx here')\n", encoding="utf-8")
        self.ok(self.outbox("check", folder, PYTHONPATH=str(self.root / "none")))              # its words are read without python-docx

        document = Document(str(folder / docx))
        document.sections[0].header.paragraphs[0].text = "Jane Roe - Resume"
        document.sections[0].footer.paragraphs[0].text = "Page 1 of 2"
        next(p for p in document.paragraphs if p.text == "SKILLS").runs[0].text = "Skills"
        document.paragraphs[0].runs[0].text = "JANE ROE"
        document.add_paragraph("References available on request.")
        for link in ("mailto:jane.roe@example.co", "https://janeroe.example/", "https://www.linkedin.com/in/jane-roe/"):
            document.part.relate_to(link, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
        document.core_properties.modified = document.core_properties.modified.replace(year=2026)

        def save():
            document.save(str(folder / docx))
            past = (folder / "resume.json").stat().st_mtime - 60
            os.utime(folder / docx, (past, past))
            return self.outbox("check", folder)

        words = self.ok(save()).stdout
        self.assertIn(f'note: {docx} says more than resume.json, or has other signs or another order: ', words)
        self.assertIn('links in it that resume.json does not have lead to "mailto:jane.roe@example.co" - look', words)
        document.add_paragraph("Led a studio of 23 designers")
        self.refused(save(), f'{docx} says "Led a studio of 23 designers", and resume.json', "save the file once more in that program")
        def one_byte(whole):                      # inside the packed text
            place = whole.index(b"word/document.xml") + 60
            return whole[:place] + bytes([whole[place] ^ 255]) + whole[place + 1:]

        for number, broken in enumerate((lambda whole: b"", lambda whole: whole[:20_000], one_byte)):
            damaged = broken((folder / docx).read_bytes())
            (folder / docx).write_bytes(damaged)          # a full disk, a broken copy: Word can often repair it
            told = self.ok(build(mine, folder, PDF, docx)).stdout
            kept = folder / docx.replace(".docx", "_damaged.docx" if number < 2 else "_damaged2.docx")
            self.assertEqual((f"it is {kept} now" in told, kept.is_file() and kept.read_bytes()), (bool(number), number > 0 and damaged))
        self.assertNotIn("resume.json", self.ok(self.outbox("check", folder)).stdout)
        (folder / docx).write_bytes(b"{\\rtf1 corrected}")
        self.refused(build(mine, folder, PDF, docx), "after the build and may hold corrections")

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_a_resume_with_hebrew_headings_goes_out_as_a_docx(self):
        """In the PDF its words begin at the wrong end. The check of that PDF refused the DOCX too, which SKILL.md asks for."""
        fonts = load(BUILDER, "kit_build_resume_hebrew")
        labels = {"experience": "\u05e0\u05d9\u05e1\u05d9\u05d5\u05df \u05ea\u05e2\u05e1\u05d5\u05e7\u05ea\u05d9", "skills": "\u05db\u05d9\u05e9\u05d5\u05e8\u05d9 UX"}
        try:
            if fonts.missing_glyphs(labels.values(), fonts.find_fonts(None)[1]):
                self.skipTest("no font of this computer has Hebrew letters")
        except SystemExit:
            self.skipTest("no usable font")
        folder, docx = self.package(), PDF[:-4] + ".docx"
        mine = read_json(folder / "resume.json")
        mine["meta"]["labels"] = labels
        write_json(folder / "resume.json", mine)
        self.ok(run(BUILDER, folder / "resume.json", folder / PDF, "--docx", folder / docx, cwd=folder))
        self.refused(self.outbox("check", folder), "the builder cannot draw this script right", "send the DOCX")
        pdf_app = read_json(folder / "application.json")
        write_json(folder / "application.json", dict(pdf_app, attachments=[docx]))
        self.assertNotIn("cannot draw", self.ok(self.outbox("check", folder)).stdout)

        word = labels["skills"].split()[0]        # one word of it in an English resume: a question, no refusal
        mine = dict(MASTER, summary=f"{MASTER['summary']} Speaks {word}.")
        write_json(self.career / "master-resume.json", mine)
        (folder / docx).unlink()
        self.ok(build(mine, folder, PDF, docx))
        self.assertNotIn("cannot draw", self.ok(self.outbox("check", folder)).stdout)
        write_json(folder / "application.json", pdf_app)
        self.assertIn(f"the builder cannot draw these words right in the PDF: {word} - write them in Latin letters, or send the DOCX",
                      self.ok(self.outbox("check", folder)).stdout)

    def test_the_current_employer_is_never_the_sender(self):
        """An e-mail from an account on the current employer's domain is refused."""
        folder = self.package(**{"from": "jane.roe@fabrikam.example"})
        self.refused(self.outbox("check", folder), "the current employer (fabrikam)")

    # Until 2.11.0: is_employer() matched a mail domain only against the employer's whole glued name
    # (equal, or the domain label starting with it). An employer written "Contoso S.A." (key
    # "contososa": the dotted legal form is not dropped) or "Fabrikam Systems" (key
    # "fabrikamsystems") was not recognised at jane.roe@contoso.example / @fabrikam.example, so
    # check said OK for an e-mail sent from the work account, while "Contoso Ltd" was refused.
    def test_mail_domain_of_an_employer_with_a_longer_name_is_refused(self):
        """An e-mail from the current employer's own domain is refused, whatever legal form or second word its name has."""
        passed = []
        for number, employer in enumerate(("Contoso S.A.", "Fabrikam Systems")):
            master = json.loads(json.dumps(MASTER))
            master["experience"][0]["company"] = employer
            write_json(self.career / "master-resume.json", master)
            stock = self.root / f"stock{number}"
            stock.mkdir()
            self.ok(build(master, stock))
            domain = employer.split()[0].lower()
            folder = self.package(f"2026-01-1{number}_northwind_product-designer", stock=stock,
                                  **{"from": f"jane.roe@{domain}.example"})
            if "the current employer" not in self.outbox("check", folder).stdout:
                passed.append(employer)
        self.assertEqual(passed, [])


if __name__ == "__main__":
    unittest.main()

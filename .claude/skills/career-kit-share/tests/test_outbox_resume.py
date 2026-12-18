"""outbox.py with a real resume attached: check reruns check_resume.py on the file.

The resume PDF is built with career-resume-tailor/scripts/build_resume.py from a made-up
master resume; the tests skip themselves without reportlab, pypdf and pdfplumber, or when
the builder finds no TrueType font on the machine.

A test with an "Until 2.11.0" comment pins down a defect found in a review and fixed; the
comment says what happened before.
"""
import datetime as dt
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from _kit import child_env, has, run, script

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
        """One byte more in the approved PDF, or another file of the same content, and begin refuses."""
        folder = self.package()
        self.approve(folder)
        with open(folder / PDF, "ab") as handle:
            handle.write(b"\n")
        self.refused(self.outbox("begin", folder), "the package changed after the user's yes")
        other = self.package("2026-01-11_northwind_product-designer-again")
        self.approve(other)
        copy = "Jane_Roe_Designer_Northwind.pdf"
        shutil.copyfile(other / PDF, other / copy)
        app = read_json(other / "application.json")
        app["attachments"] = [copy]
        write_json(other / "application.json", app)
        self.refused(self.outbox("begin", other), "the package changed after the user's yes")

    def test_a_resume_older_than_resume_json_is_rebuilt_first(self):
        """A PDF built before the last change of resume.json is a problem."""
        folder = self.package()
        older = (folder / "resume.json").stat().st_mtime - 60
        os.utime(folder / PDF, (older, older))
        self.refused(self.outbox("check", folder), f"{PDF} is older than resume.json - rebuild it")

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
        self.assertIn(f"note: {docx}: only its words were checked - open it and look at it",
                      self.ok(self.outbox("check", folder)).stdout.splitlines())
        write_json(folder / "forbid.json", {"claim": ["Framer"], "disclosure": []})
        self.refused(self.outbox("check", folder), f"{docx}: forbidden terms present: ['Framer']")
        write_json(folder / "forbid.json", {"claim": [], "disclosure": []})
        (folder / PDF).unlink()
        self.refused(self.outbox("check", folder), f"{docx}: build the PDF of the same name too")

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

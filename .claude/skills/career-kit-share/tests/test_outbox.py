"""outbox.py: the guard in front of every send - check, approve, begin, finish and list.

Each test builds a project of its own in a temporary folder (career/applications,
career/job-search, master-resume.json, candidate.md) with made-up people and companies and
runs the script there as Claude does. The packages here are LinkedIn messages, the one
channel that may go without a resume file, so no PDF is needed; test_outbox_resume.py
attaches a real resume.

A test with an "Until 2.11.0" comment pins down a defect found in a review and fixed; the
comment says what happened before.
"""
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from _kit import child_env, load, run, script

OUTBOX = script("career-apply", "outbox.py")
KEY = "linkedin:4000000001"
URL = "https://www.linkedin.com/jobs/view/4000000001/"
FOLDER = "2026-01-10_northwind_product-designer"
FORBID = {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank"]}
MASTER = {
    "meta": {"page_size": "a4"},
    "name": "Jane Roe",
    "headline": "Product Designer | Design systems | Figma",
    "contact": [{"text": "Lisbon, Portugal"}, {"text": "jane.roe@example.com", "link": "mailto:jane.roe@example.com"}],
    "summary": "Product designer with eight years of interface design for web and mobile products.",
    "skills": [{"label": "Design", "items": "Design systems, User research, Prototyping"}],
    "experience": [
        {"title": "Senior Product Designer", "company": "Fabrikam Ltd", "location": "Remote", "dates": "Mar 2021 - Present",
         "bullets": ["Built a design system of 120 components for four product teams"]},
        {"title": "UX Designer", "company": "Tailspin Toys", "location": "Lisbon", "dates": "Jan 2017 - Feb 2021",
         "bullets": ["Redesigned the checkout flow for web and mobile"]}],
    "education": [{"degree": "BA, Graphic Design", "school": "Bellows College", "dates": "2012 - 2016"}],
}


def write_json(path, data):
    Path(path).write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def master_with(company, dates="Mar 2021 - Present", job=0):
    """The synthetic master resume with another employer (and dates) for one of its jobs."""
    master = json.loads(json.dumps(MASTER))
    master["experience"][job].update(company=company, dates=dates)
    return master


def shift(stamp, **delta):
    """A time written by the script, moved by a timedelta, in the same format."""
    return (dt.datetime.fromisoformat(stamp) - dt.timedelta(**delta)).isoformat(timespec="seconds")


class OutboxCase(unittest.TestCase):
    """A throw-away project and the commands, as they are typed from its root folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.career = self.root / "career"
        self.apps = self.career / "applications"
        self.apps.mkdir(parents=True)
        (self.career / "job-search").mkdir()
        self.seen_path = self.career / "job-search" / "seen.json"
        write_json(self.career / "master-resume.json", MASTER)
        (self.career / "candidate.md").write_bytes(b"# Candidate profile\n\n- Name: Jane Roe\n")

    # ---- packages

    def package(self, name=FOLDER, message=None, forbid=FORBID, **over):
        """A LinkedIn message to the poster of the vacancy; keyword arguments change any field."""
        folder = self.apps / name
        folder.mkdir()
        app = {"vacancy": {"key": KEY, "title": "Product Designer", "company": "Northwind", "url": URL},
               "channel": "linkedin-message", "from": "Jane Roe",
               "recipient": {"name": "Pat Poster", "address": "", "source": "the posting, Meet the hiring team"},
               "message_file": "message.md", "attachments": [], "form_answers": []}
        for field in ("key", "title", "company", "url"):
            if field in over:
                app["vacancy"][field] = over.pop(field)
        app.update(over)
        write_json(folder / "application.json", app)
        if message is None:
            message = ("Hello Pat,\n\nI would like to apply for the {title} role at {company}.\n\nJane Roe\n"
                       .format(**app["vacancy"]))
        (folder / "message.md").write_bytes(message.encode("utf-8"))
        write_json(folder / "forbid.json", forbid)
        return folder

    def other(self, number, **over):
        """A package for another vacancy at another company: no repeat check connects the two."""
        values = {"key": f"linkedin:41000000{number:02}", "title": f"UX Researcher {number}",
                  "company": f"Litware{number} Studio", "url": f"https://www.linkedin.com/jobs/view/41000000{number:02}/"}
        values.update(over)
        return self.package(f"2026-02-{number + 1:02}_litware{number}_ux-researcher", **values)

    def edit(self, folder, change):
        app = read_json(folder / "application.json")
        change(app)
        write_json(folder / "application.json", app)

    # ---- commands

    def outbox(self, *args, cwd=None, **env):
        return run(OUTBOX, *args, cwd=cwd or self.root, env=child_env(**env))

    def code(self, folder):
        result = self.outbox("check", folder)
        found = re.search(r"^code: ([0-9a-f]{12})$", result.stdout, re.M)
        self.assertTrue(found, f"check gave no code:\n{result.stdout}{result.stderr}")
        return found.group(1)

    def audit(self, folder, verdict="GO", code=None, **env):
        return self.outbox("audit", folder, "--code", code or self.code(folder), "--verdict", verdict, **env)

    def approve(self, folder, **env):
        """The usual order: the reviewer's GO for the code, then the user's yes to it."""
        code = self.code(folder)
        self.ok(self.audit(folder, code=code, **env))
        return self.ok(self.outbox("approve", folder, "--code", code, **env))

    def handoff(self, folder, evidence="the user sends it", code=None):
        return self.outbox("handoff", folder, "--code", code or self.code(folder), "--evidence", evidence)

    def begin(self, folder, **env):
        return self.outbox("begin", folder, **env)

    def finish(self, folder, status, evidence="seen on the site"):
        return self.outbox("finish", folder, "--status", status, "--evidence", evidence)

    def sending(self, folder):
        self.approve(folder)
        self.ok(self.begin(folder))

    def sent(self, folder):
        self.ok(self.finish(folder, "sent", "user reported"))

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

    # ---- records

    def log(self, folder):
        return read_json(folder / "send-log.json")

    def status(self, folder):
        return self.log(folder)["status"] if (folder / "send-log.json").exists() else "prepared"

    def seen(self):
        return read_json(self.seen_path)

    def problems(self, result):
        return [line[2:] for line in result.stdout.partition("PROBLEMS:")[2].splitlines() if line.startswith("- ")]

    def notes(self, result):
        return [line[6:] for line in result.stdout.splitlines() if line.startswith("note: ")]


class Check(OutboxCase):
    def test_a_clean_package_gets_ok_and_a_code(self):
        """check prints OK and a 12-character package code, exits 0 and writes no record."""
        folder = self.package()
        result = self.ok(self.outbox("check", folder))
        self.assertRegex(result.stdout, r"(?m)^OK$")
        self.assertRegex(result.stdout, r"(?m)^code: [0-9a-f]{12}$")
        self.assertFalse((folder / "send-log.json").exists())
        self.assertFalse(self.seen_path.exists())

    def test_the_folder_is_one_inside_career_applications(self):
        """FOLDER may be typed relative to the project root; a folder elsewhere is an error."""
        self.package()
        self.ok(self.outbox("check", Path("career") / "applications" / FOLDER))
        (self.career / "elsewhere").mkdir()
        result = self.outbox("check", self.career / "elsewhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not a folder inside career/applications", result.stderr)

    def test_the_vacancy_must_be_named(self):
        """Key, title and company are required; the link may be empty only for an other:... key."""
        result = self.refused(self.outbox("check", self.package(key="", title=" ", company="")))
        for field in ("title", "company", "key"):
            self.assertIn(f"vacancy.{field} is empty", self.problems(result))
        self.assertNotIn("code:", result.stdout)
        self.refused(self.outbox("check", self.other(1, url="")), "vacancy.url is empty")
        self.ok(self.outbox("check", self.other(2, key="other:litware2-ux-researcher", url="")))

    def test_the_channel_is_one_of_the_documented_ones(self):
        """channel must be one of company-site, gmail, linkedin-*, indeed, dou, djinni, manual."""
        self.refused(self.outbox("check", self.package(channel="telegram")), "channel must be one of")

    def test_gmail_needs_one_address_a_sender_a_subject_and_a_message(self):
        """gmail: exactly one plain recipient address, the sending address, a subject and message_file."""
        folder = self.package(channel="gmail", message_file=None, subject="", attachments=["x.pdf"],
                              recipient={"name": "", "address": "jobs@northwind.example, hr@northwind.example",
                                         "source": "the posting"})
        problems = self.problems(self.refused(self.outbox("check", folder)))
        for problem in ('recipient.address must be exactly one plain e-mail address (one with other signs goes by the channel "manual")',
                        '"from" must be the Gmail address the message is sent from', "subject is empty",
                        "gmail needs message_file"):
            self.assertIn(problem, problems)

    def test_the_recipient_is_said_where_it_was_found(self):
        """recipient.source is required (shown at yes 2); a LinkedIn message needs the person's name."""
        folder = self.package(recipient={"name": "", "address": "", "source": " "})
        problems = self.problems(self.refused(self.outbox("check", folder)))
        self.assertIn("recipient.source is empty - say where the recipient was found", problems)
        self.assertIn("recipient.name is empty", problems)

    def test_message_md_is_the_plain_text_that_is_sent(self):
        """A heading, a Subject: line or Markdown marks in message.md would be sent as text: a problem."""
        for number, body in enumerate(("# Application\n\nHello Pat, about Northwind.\n",
                                       "Subject: Application\n\nHello, Northwind.\n",
                                       "Hello Pat,\n\nI am **very** keen on Northwind.\n")):
            with self.subTest(body=body):
                self.refused(self.outbox("check", self.other(number, message=body)),
                             "message.md has a heading, a Subject: line or Markdown marks")

    def test_message_file_is_message_md_in_this_folder(self):
        """message_file must be message.md in the folder and not empty."""
        folder = self.package(message_file="cover-letter.md")
        (folder / "cover-letter.md").write_bytes(b"Hello Pat, about Northwind.\n")
        self.refused(self.outbox("check", folder), "message_file must be message.md in this folder")
        self.edit(folder, lambda app: app.update(message_file="message.md"))
        (folder / "message.md").write_bytes(b" \n")
        self.refused(self.outbox("check", folder), "message.md is empty")
        (folder / "message.md").unlink()
        self.refused(self.outbox("check", folder), "message_file must be message.md in this folder")

    def test_placeholders_and_unconfirmed_items_block(self):
        """An unfilled [placeholder], TODO or an "(unconfirmed)" item is never sent."""
        folder = self.package(message="Dear [Hiring Manager],\n\nI would like to join Northwind. TODO\n",
                              form_answers=[{"question": "Notice period?", "answer": "Two weeks (unconfirmed)"}])
        text = self.refused(self.outbox("check", folder)).stdout
        self.assertIn("message.md: unfilled placeholders or tags", text)
        self.assertIn("[Hiring Manager]", text)
        self.assertIn('contains "(unconfirmed)"', text)

    def test_form_answers_need_a_question_and_an_answer(self):
        """Every form answer has its question and a non-empty answer."""
        folder = self.package(form_answers=[{"question": "", "answer": "Yes"}, {"question": "Start date?", "answer": " "}])
        text = self.refused(self.outbox("check", folder)).stdout
        self.assertIn("form_answers: no question for the answer 'Yes'", text)
        self.assertIn("no answer for: Start date?", text)

    def test_forbid_json_is_required(self):
        """Without forbid.json the "do not claim" and disclosure rules cannot be checked."""
        folder = self.package()
        (folder / "forbid.json").unlink()
        self.refused(self.outbox("check", folder), "forbid.json is missing")

    def test_claim_terms_are_notes_in_a_message_and_other_terms_block(self):
        """A "claim" term in a message is a note; a plain list and "disclosure" terms block in every text."""
        honest = self.other(1, message="Hello Pat,\n\nI have not used Kubernetes yet; Litware1 Studio would teach me.\n")
        notes = self.notes(self.ok(self.outbox("check", honest)))
        self.assertTrue(any("Kubernetes" in note and "must not be claimed" in note for note in notes), notes)
        listed = self.other(2, message="Hello Pat,\n\nMy Kubernetes practice fits Litware2 Studio.\n",
                            forbid=["Kubernetes"])
        self.refused(self.outbox("check", listed), "message.md: forbidden terms present: ['Kubernetes']")
        client = self.other(3, message="Hello Pat,\n\nI redesigned the Woodgrove Bank portal.\n",
                            form_answers=[{"question": "Largest client?", "answer": "woodgrove-bank"}],
                            recipient={"name": "Pat Poster", "address": "pat@woodgrovebank.example",
                                       "source": "the posting"})
        problems = self.problems(self.refused(self.outbox("check", client)))
        for label in ("message.md", 'answer to "Largest client?"', "recipient"):
            self.assertIn(f"{label}: forbidden terms present: ['Woodgrove Bank']", problems)

    # Until 2.11.0 (the validation of the merged kit, and the final check of its fixes): a disclosure entry
    # written with a legal form ("Fabrikam Sp. z o.o.") did not catch the bare name in a message, and an
    # entry with a number after a comma ("Fabrikam, 7300") stopped checking the number on its own, while
    # a comma inside a number ("7,300") forbade every "7" (so it was in 2.10.0).
    def test_a_disclosure_entry_catches_its_bare_name_and_its_numbers(self):
        """'Fabrikam Sp. z o.o.' also refuses 'Fabrikam'; 'Fabrikam, 7300' also refuses '7300', '7,300' not '7'."""
        named = self.other(1, message="Hello Pat,\n\nI redesigned the Fabrikam portal.\n",
                           forbid={"claim": [], "disclosure": ["Fabrikam Sp. z o.o."]})
        self.refused(self.outbox("check", named), "message.md: forbidden terms present: ['Fabrikam']")
        counted = self.other(2, message="Hello Pat,\n\nThe portal grew to 7300 daily users.\n",
                             forbid={"claim": [], "disclosure": ["Fabrikam, 7300"]})
        self.refused(self.outbox("check", counted), "message.md: forbidden terms present: ['7300']")
        team = self.other(3, message="Hello Pat,\n\nI led a team of 7 designers.\n",
                          forbid={"claim": [], "disclosure": ["7,300"]})
        self.ok(self.outbox("check", team))

    def test_the_attachment_is_the_resume_and_only_the_resume(self):
        """Exactly one .pdf or .docx in this folder (none only for a LinkedIn message), never a private note."""
        self.refused(self.outbox("check", self.other(1, attachments=["a.pdf", "b.pdf"])),
                     "attachments must list the resume, exactly one file")
        self.refused(self.outbox("check", self.other(2, channel="indeed", attachments=[])),
                     "attachments must list the resume, exactly one file")
        folder = self.package()
        (folder / "cover-letter.md").write_bytes(b"text")
        (self.apps / "stray.pdf").write_bytes(b"%PDF-1.4")
        for name in ("cover-letter.md", "missing.pdf", str(Path("..") / "stray.pdf"), str(self.apps / "stray.pdf")):
            with self.subTest(name=name):
                self.edit(folder, lambda app: app.update(attachments=[name]))
                self.refused(self.outbox("check", folder), "attachment must be a .pdf or .docx in this folder")
        for name in ("Northwind_Product-Designer_prep.pdf", "cover-letter.docx", "fit-analysis.pdf"):
            with self.subTest(name=name):
                (folder / name).write_bytes(b"%PDF-1.4")
                self.edit(folder, lambda app: app.update(attachments=[name]))
                self.refused(self.outbox("check", folder), f"{name} looks like a private note, not a resume")

    def test_application_json_holds_the_documented_fields_only(self):
        """An unknown field, a file that is not a JSON object, or a vacancy field that is not text is refused."""
        self.refused(self.outbox("check", self.other(1, cc="boss@northwind.example")), "unknown fields ['cc']")
        folder = self.package()
        for content in (b'{"vacancy": ', b'["a list"]', b'{"vacancy": {"key": 5}}',
                        '{"channel": "gmail"}'.encode("utf-16")):
            with self.subTest(content=content):
                (folder / "application.json").write_bytes(content)
                self.refused(self.outbox("check", folder), "refused:")

    def test_files_saved_by_a_windows_editor_are_read(self):
        """A BOM and CRLF line ends in application.json and message.md change nothing."""
        folder = self.package()
        for name in ("application.json", "message.md"):
            data = (folder / name).read_bytes()
            (folder / name).write_bytes(b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n"))
        self.ok(self.outbox("check", folder))

    def test_non_ascii_packages_are_checked_and_printed(self):
        """Cyrillic titles, companies and letters pass check and are listed as written."""
        folder = self.package(title="Дизайнер інтерфейсів", company="Нортвінд",
                              message="Вітаю,\n\nХочу відгукнутися на вакансію у компанії Нортвінд.\n\nJane Roe\n")
        self.ok(self.outbox("check", folder))
        self.sent(folder)
        self.assertIn("Дизайнер інтерфейсів | Нортвінд", self.ok(self.outbox("list")).stdout)


class CurrentEmployer(OutboxCase):
    def employer(self, company, dates="Mar 2021 - Present", job=0):
        write_json(self.career / "master-resume.json", master_with(company, dates, job))

    def test_the_current_employer_never_receives_an_application(self):
        """A running job's employer is refused as the hiring company, with legal words, "The" or a second word."""
        for number, company in enumerate(("Fabrikam", "FABRIKAM, LIMITED", "The Fabrikam Corporation", "Fabrikam Europe")):
            with self.subTest(company=company):
                self.refused(self.outbox("check", self.other(number, company=company)), "the current employer (fabrikam)")

    def test_a_job_without_an_end_date_is_running(self):
        """"Mar 2021 – Present" (long dash), "2021 –" and "2021 -" are running jobs."""
        folder = self.other(1, company="Fabrikam")
        for dates in ("Mar 2021 – Present", "2021 –", "2021 -", "since 2021"):
            with self.subTest(dates=dates):
                self.employer("Fabrikam Ltd", dates)
                self.refused(self.outbox("check", folder), "the current employer (fabrikam)")

    def test_an_address_at_the_current_employer_is_refused(self):
        """The recipient's address or the sending account on the employer's mail domain is refused."""
        folder = self.other(1, recipient={"name": "Pat Poster", "address": "talent@careers.fabrikam.example",
                                          "source": "the company's site"})
        self.refused(self.outbox("check", folder), "the current employer (fabrikam)")
        sender = self.other(2, **{"from": "jane.roe@fabrikam.example"})
        self.refused(self.outbox("check", sender), "the current employer (fabrikam)")

    # Until 2.11.0: a mail domain matched only an employer key it starts with, so an address at
    # fabrikam.example passed when the running job's employer was "Fabrikam Systems" ("Contoso
    # S.A." and coho.example for "Coho Winery" likewise), while "Fabrikam Ltd" was refused.
    def test_an_address_at_an_employer_with_a_longer_name_is_refused(self):
        """The recipient's address on the employer's domain is refused when its name has a second word or "S.A."."""
        for number, (employer, address) in enumerate((("Fabrikam Systems", "talent@fabrikam.example"),
                                                      ("Contoso S.A.", "hr@jobs.contoso.example"),
                                                      ("Coho Winery", "pat.poster@coho.example"))):
            with self.subTest(employer=employer):
                self.employer(employer)
                folder = self.other(number, recipient={"name": "Pat Poster", "address": address,
                                                       "source": "the company's site"})
                self.refused(self.outbox("check", folder), "the current employer")

    # Until 2.11.0: the first word of the employer's name was never compared with a mail domain, so a
    # sender at dev.example passed for "Dev Contoso" (a label shorter than a name prefix needs).
    def test_a_top_level_domain_is_no_employer_word(self):
        """The first word of the employer's name is matched with the domain, never with the top-level domain (.dev)."""
        self.employer("Dev Contoso")
        self.ok(self.outbox("check", self.other(1, **{"from": "jane.roe@example.dev"})))
        self.refused(self.outbox("check", self.other(2, **{"from": "jane.roe@dev.example"})), "the current employer")

    def test_a_former_employer_may_receive_an_application(self):
        """A job with an end date is over: its employer is not blocked."""
        result = self.ok(self.outbox("check", self.package(company="Tailspin Toys")))
        self.assertNotIn("current employer", result.stdout)

    def test_a_cyrillic_employer_with_its_legal_form_is_recognised(self):
        """Quotation marks, case and the legal form ТОВ do not hide a Cyrillic employer."""
        self.employer("ТОВ «Нортвінд»", "з 2021")
        folder = self.package(company="НОРТВІНД", message="Вітаю,\n\nПишу щодо вакансії у Нортвінд.\n")
        self.refused(self.outbox("check", folder), "the current employer (нортвінд)")

    def test_without_the_master_resume_nothing_is_approved(self):
        """The current employer cannot be known without master-resume.json: a problem."""
        (self.career / "master-resume.json").unlink()
        self.refused(self.outbox("check", self.package()), "master-resume.json cannot be read")

    def test_running_and_finished_dates(self):
        """still_running(): open ranges, "since", "Present" in any language and "2021-03" run; "2017-21" has ended."""
        still_running = load(OUTBOX).still_running
        for dates in ("Mar 2021 – Present", "Mar 2021 - Present", "2021 –", "2021 -", "since 2021", "03/2021 – now",
                      "з 2021", "2021 – дотепер", "seit 2021", "2021 - heute", "Mar 2021 - Present (4 yrs)", "2021-03",
                      "2011-12", "since Mar '21", "since March"):
            with self.subTest(dates=dates):
                self.assertTrue(still_running(dates))
        for dates in ("Jan 2017 - Feb 2021", "2017 – 2021", "2019 - 05/21", "03/2019 - 12/2020", "Mar – Aug 2021",
                      "2017-21", "2017–21", "Mar 2017 – Feb 21", "2021 – 21", "2010–11", "2012-13", "from '16 to '19",
                      "from 2016 to 2019"):
            with self.subTest(dates=dates):
                self.assertFalse(still_running(dates))

    # Until 2.11.0: a legal form in front of the name stayed in the company key unless it was ТОВ:
    # "ПрАТ «Нортвінд»" became "пратнортвінд" and "ООО «Нортвинд»" "ооонортвинд", so a vacancy of
    # "Нортвінд" / "Нортвинд" passed check although that employer's job was still running.
    def test_a_cyrillic_legal_form_in_front_does_not_hide_the_current_employer(self):
        """The current employer with a Cyrillic legal form in front (ПрАТ, ООО, ТзОВ) is still the current employer."""
        missed = []
        for number, (employer, company) in enumerate((("ПрАТ «Нортвінд»", "Нортвінд"), ("ООО «Нортвинд»", "Нортвинд"),
                                                      ("ТзОВ «Нортвінд»", "НОРТВІНД"))):
            self.employer(employer)
            result = self.outbox("check", self.other(number, company=company))
            if "the current employer" not in result.stdout:
                missed.append(employer)
        self.assertEqual(missed, [])

    # Until 2.11.0: still_running() read only "/21", ".21" and "'21" as a two-digit end year, so a
    # former job written "2017-21" or "2017–21" counted as running and its employer was refused as
    # "the current employer" - a refusal nothing can override.
    def test_a_two_digit_end_year_ends_the_job(self):
        """A former job written "2017-21" or "2017–21" is over: its employer may receive an application."""
        blocked = []
        for number, dates in enumerate(("2017-21", "2017–21")):
            self.employer("Tailspin Toys", dates, job=1)
            result = self.outbox("check", self.other(number, company="Tailspin Toys"))
            if "the current employer" in result.stdout:
                blocked.append(dates)
        self.assertEqual(blocked, [])


class ApproveAndBegin(OutboxCase):
    def test_begin_needs_the_users_yes(self):
        """begin refuses a package that was never approved and writes nothing."""
        folder = self.package()
        self.refused(self.begin(folder), "the user's yes to this package is needed first")
        self.assertFalse((folder / "send-log.json").exists())

    def test_approve_takes_only_the_code_of_the_package_shown(self):
        """A made-up code, or the code shown before a change ("yes, but change X"), approves nothing."""
        folder = self.package()
        self.refused(self.outbox("approve", folder, "--code", "0" * 12), "code differs")
        code = self.code(folder)
        (folder / "message.md").write_bytes(b"Hello Pat,\n\nA shorter note about the Northwind role.\n\nJane Roe\n")
        self.refused(self.outbox("approve", folder, "--code", code), "code differs")
        self.assertFalse((folder / "send-log.json").exists())

    def test_approve_refuses_a_package_with_problems(self):
        """Problems block the approval even with the right code."""
        folder = self.package()
        code = self.code(folder)
        self.edit(folder, lambda app: app["recipient"].update(source=""))
        self.refused(self.outbox("approve", folder, "--code", code), "recipient.source is empty", "fix the problems")

    def test_the_yes_is_recorded_and_allows_one_press(self):
        """approve stores code and time; begin marks the package sending once; a second begin is refused."""
        folder = self.package()
        code = self.code(folder)
        self.assertIn(f"approved: {code}", self.ok(self.outbox("approve", folder, "--code", code)).stdout)
        log = self.log(folder)
        self.assertEqual((log["status"], log["approval"]["code"]), ("approved", code))
        self.refused(self.begin(folder), "no GO from the audit for this package")
        self.assertIn(f"audit recorded: GO for {code}", self.ok(self.audit(folder, code=code)).stdout)
        self.assertIn("OK - press the final button once", self.ok(self.begin(folder)).stdout)
        last = self.log(folder)["history"][-1]
        self.assertEqual((last["status"], last["channel"]), ("sending", "linkedin-message"))
        self.refused(self.begin(folder), "status is sending", "never resend")

    def test_any_change_to_what_is_sent_after_the_yes_is_refused(self):
        """Whatever is sent changed after the yes is another package: begin refuses, the status stays approved."""
        changes = {
            "message": lambda f: (f / "message.md").write_bytes((f / "message.md").read_bytes() + b"PS: soon.\n"),
            "line ends": lambda f: (f / "message.md").write_bytes((f / "message.md").read_bytes().replace(b"\n", b"\r\n")),
            "recipient": lambda f: self.edit(f, lambda app: app["recipient"].update(name="Sam Other")),
            "form answer": lambda f: self.edit(f, lambda app: app["form_answers"].append(
                {"question": "Notice?", "answer": "Two weeks"})),
            "subject": lambda f: self.edit(f, lambda app: app.update(subject="Hello")),
            "sender": lambda f: self.edit(f, lambda app: app.update(**{"from": "Jane R."})),
            "channel": lambda f: self.edit(f, lambda app: app.update(channel="linkedin-easy-apply")),
            "attachments": lambda f: self.edit(f, lambda app: app.update(attachments=["resume.pdf"])),
        }
        for number, (what, change) in enumerate(changes.items()):
            with self.subTest(change=what):
                folder = self.other(number)
                self.approve(folder)
                change(folder)
                self.refused(self.begin(folder), "refused:")
                self.assertEqual(self.status(folder), "approved")

    def test_the_code_stands_for_what_is_sent_not_for_file_layout(self):
        """Key order, indentation or a BOM in application.json and new private notes do not change the package."""
        folder = self.package()
        self.approve(folder)
        app = read_json(folder / "application.json")
        text = json.dumps(dict(reversed(list(app.items()))), ensure_ascii=True, indent=4)
        (folder / "application.json").write_bytes(b"\xef\xbb\xbf" + text.encode("ascii"))
        (folder / "Northwind_Product-Designer_prep.md").write_bytes(b"private notes\n")
        (folder / "audit.md").write_bytes(b"GO\n")
        self.ok(self.begin(folder))

    def test_the_yes_is_valid_for_a_day(self):
        """begin accepts a yes of 22 hours and refuses one of 25 hours or one dated in the future."""
        for number, (hours, accepted) in enumerate(((22, True), (25, False), (-2, False))):
            with self.subTest(hours=hours):
                folder = self.other(number)
                self.approve(folder)
                log = self.log(folder)
                log["approval"]["at"] = shift(log["approval"]["at"], hours=hours)
                write_json(folder / "send-log.json", log)
                if accepted:
                    self.ok(self.begin(folder))
                    self.ok(self.finish(folder, "failed", "not pressed"))
                else:
                    self.refused(self.begin(folder), "the yes is older than a day")

    def test_one_package_in_sending_at_a_time(self):
        """While another package is in sending, begin refuses; after its result it goes on."""
        first, second = self.other(1), self.other(2)
        self.approve(second)
        self.sending(first)
        self.refused(self.begin(second), f"{first.name} is still in sending - finish it first")
        self.ok(self.finish(first, "sent"))
        self.ok(self.begin(second))

    def test_a_package_in_a_hidden_folder_counts_as_any_other(self):
        """The commands take a folder whose name starts with a dot by its path. So the list shows it, it holds back
        another package while it is in sending, and the same job is not applied to twice. A folder with a dot that
        holds no application is a program's own."""
        hidden, again = self.package(".northwind"), self.package("2026-01-11_northwind_product-designer")
        other = self.other(1)
        (self.apps / ".sync").mkdir()
        (self.apps / ".sync" / "log.json").write_bytes(b"{")
        self.assertIn(".northwind | prepared", self.ok(self.outbox("list")).stdout)
        self.approve(other)
        self.sending(hidden)
        self.refused(self.begin(other), ".northwind is still in sending - finish it first")
        self.refused(self.outbox("check", again), "already applied to this job: .northwind (sending)")
        self.sent(hidden)
        self.refused(self.outbox("check", again), "already applied to this job: .northwind (sent)")
        self.ok(self.begin(other))
        listed = self.ok(self.outbox("list")).stdout
        self.assertIn(".northwind | sent", listed)
        self.assertNotIn(".sync", listed)
        (hidden / "application.json").unlink()        # a log alone is an application too: it says what was sent
        self.assertIn(".northwind | sent | application.json is missing", self.ok(self.outbox("list")).stdout)

    def test_only_hidden_programs_folders_are_no_applications(self):
        (self.apps / ".sync").mkdir()
        self.assertIn("no applications yet", self.ok(self.outbox("list")).stdout)

    def test_begin_checks_for_a_repeat_again(self):
        """The same job sent from another folder after the yes makes begin refuse."""
        first = self.package()
        second = self.package("2026-01-11_northwind_product-designer-djinni", key="djinni:555123",
                              url="https://djinni.co/jobs/555123-product-designer/")
        self.approve(first)
        self.approve(second)
        self.ok(self.begin(first))
        self.ok(self.finish(first, "sent"))
        self.refused(self.begin(second), "already applied to this job")
        self.assertEqual(self.status(second), "approved")

    def test_five_linkedin_or_indeed_applications_a_day(self):
        """At most 5 LinkedIn and Indeed applications are started a day; the ones of yesterday do not count."""
        day = dt.date.today()
        old = self.other(0)
        self.sending(old)
        self.ok(self.finish(old, "sent"))
        log = self.log(old)
        yesterday = str(day - dt.timedelta(days=1))
        for entry in log["history"]:
            entry["at"] = yesterday + entry["at"][10:]
        write_json(old / "send-log.json", log)
        for number in range(1, 6):
            folder = self.other(number)
            self.sending(folder)
            self.ok(self.finish(folder, "sent"))
        sixth = self.other(6)
        self.approve(sixth)
        result = self.begin(sixth)
        if dt.date.today() != day:
            self.skipTest("the day changed during the test")
        self.refused(result, "5 LinkedIn / Indeed applications were already started today")
        self.assertEqual(self.status(sixth), "approved")

    def test_a_damaged_send_log_stops_every_command(self):
        """A send-log.json that cannot be trusted is never guessed at."""
        folder = self.package()
        (folder / "send-log.json").write_bytes(b'{"status": "ready", "history": []}')
        for command in (("check", folder), ("begin", folder), ("finish", folder, "--status", "sent", "--evidence", "x")):
            with self.subTest(command=command[0]):
                self.refused(self.outbox(*command), "is damaged - do not send")

    # Until 2.11.0: the time of the yes was stored and compared as local time without its offset.
    # When the computer's time zone changed between approve and begin, the age was off by the
    # difference: a yes given 30 hours earlier at UTC+9 passed begin at UTC-3, and a yes given a
    # minute earlier at UTC+14 was refused at UTC-11 as "older than a day" (the same happens in the
    # hour that comes twice when clocks go back).
    @unittest.skipIf(os.name == "nt", "the test sets a POSIX TZ value")
    def test_the_yes_is_valid_for_24_hours_across_a_time_zone_change(self):
        """A yes is valid for 24 hours of real time, whatever the time zone of the computer does."""
        fresh = self.other(1)
        self.approve(fresh, TZ="AAA-14")              # POSIX notation: 14 hours east of UTC
        early = self.begin(fresh, TZ="BBB11")         # right after, 11 hours west of UTC
        if early.returncode == 0:
            self.ok(self.finish(fresh, "failed", "not pressed"))
        old = self.other(2)
        self.approve(old, TZ="CCC-9")
        log = self.log(old)
        log["approval"]["at"] = shift(log["approval"]["at"], hours=30)       # the yes was given 30 hours ago
        write_json(old / "send-log.json", log)
        late = self.begin(old, TZ="DDD3")
        self.assertEqual(early.returncode, 0, early.stderr)
        self.refused(late, "the yes is older than a day")

    def test_the_time_of_the_yes_is_stored_as_tracker_py_reads_it(self):
        """approve keeps "at" as local time without an offset: tracker.py counts a fresh yes as a follow-up on its way."""
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        self.assertRegex(log["approval"]["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
        self.assertFalse(load(script("career-apply", "tracker.py")).expired(log))


class Finish(OutboxCase):
    def test_a_full_send_is_logged_step_by_step(self):
        """approve, begin, finish: send-log.json keeps every step with the evidence; list shows the result."""
        folder = self.package()
        self.sending(folder)
        self.assertIn("recorded: sent", self.ok(self.finish(folder, "sent", "the sent bubble with time")).stdout)
        log = self.log(folder)
        self.assertEqual([entry["status"] for entry in log["history"]], ["approved", "sending", "sent"])
        self.assertEqual(log["history"][-1]["evidence"], "the sent bubble with time")
        listed = self.ok(self.outbox("list")).stdout
        self.assertIn(f"{FOLDER} | sent | Product Designer | Northwind | {KEY} | linkedin-message", listed)
        self.assertIn("the sent bubble with time", listed)

    def test_sent_writes_applied_into_seen_json(self):
        """sent writes "applied" (today) and the pack into a new entry made as the job search would make it."""
        days = [str(dt.date.today())]
        self.sent(self.package())
        days.append(str(dt.date.today()))
        entry = self.seen()[KEY]
        self.assertIn(entry["applied"], days)
        self.assertEqual((entry["pack"], entry["title"], entry["company"], entry["url"], entry["verdict"]),
                         (FOLDER, "Product Designer", "Northwind", URL, "recommended"))

    def test_sent_keeps_what_the_search_wrote(self):
        """An existing entry keeps its fields (unread becomes recommended); other entries are untouched."""
        write_json(self.seen_path, {
            KEY: {"title": "Product Designer", "company": "Northwind", "first_seen": "2026-01-02",
                  "verdict": "unread: over budget", "score": 81, "pack": FOLDER},
            "djinni:7": {"title": "UX Writer", "company": "Contoso", "verdict": "excluded: below 55"}})
        self.sent(self.package())
        seen = self.seen()
        self.assertEqual(seen["djinni:7"], {"title": "UX Writer", "company": "Contoso", "verdict": "excluded: below 55"})
        self.assertEqual((seen[KEY]["first_seen"], seen[KEY]["score"], seen[KEY]["verdict"]),
                         ("2026-01-02", 81, "recommended"))
        self.assertIn("applied", seen[KEY])

    def test_seen_json_is_created_when_it_is_missing(self):
        """sent creates career/job-search/seen.json when the search has not made it yet."""
        shutil.rmtree(self.career / "job-search")
        self.sent(self.package())
        self.assertIn("applied", self.seen()[KEY])

    def test_failed_takes_back_only_what_this_package_wrote(self):
        """failed removes only the applied mark this package wrote, never another pack's or a follow-up's."""
        folder = self.package()
        self.sent(folder)
        self.ok(self.finish(folder, "failed", "Delivery Status Notification (Failure)"))
        self.assertNotIn("applied", self.seen()[KEY])
        self.sent(folder)
        follow = self.package(FOLDER + "_followup", repeat_reason="the user asked for a follow-up")
        self.sent(follow)
        self.ok(self.finish(follow, "failed", "bounced"))
        self.assertIn("applied", self.seen()[KEY])
        other = self.other(1, key="djinni:9", url="https://djinni.co/jobs/9-ux-researcher/")
        self.ok(self.handoff(other, "login wall"))
        write_json(self.seen_path, {"djinni:9": {"title": "UX Researcher", "company": "Contoso", "verdict": "recommended",
                                                 "applied": "2026-01-03", "pack": "2026-01-03_contoso_by-hand"}})
        self.ok(self.finish(other, "failed", "the user did not send it"))
        self.assertEqual(self.seen()["djinni:9"]["applied"], "2026-01-03")

    def test_every_result_can_follow_begin_or_an_interrupted_run(self):
        """From sending (also left by an interrupted run): sent, failed or unconfirmed. A hand-off waits until it is
        known that the final button was not pressed (failed)."""
        for number, status in enumerate(("sent", "failed", "unconfirmed")):
            with self.subTest(status=status):
                folder = self.other(number)
                self.sending(folder)
                if status == "failed":
                    self.refused(self.handoff(folder, "login wall"), "status is sending",
                                 "find out whether the final button was pressed")
                    self.assertEqual(self.status(folder), "sending")
                self.ok(self.finish(folder, status))
                self.assertEqual(self.status(folder), status)

    def test_results_that_cannot_follow_are_refused(self):
        """finish records only a result that can follow the current status; a refusal changes nothing."""
        folder = self.package()

        def impossible(*statuses):
            before = self.status(folder)
            for status in statuses:
                self.refused(self.finish(folder, status), f"{status} is not possible from there")
            self.assertEqual(self.status(folder), before)

        impossible("failed", "unconfirmed")               # prepared: nothing was pressed
        self.ok(self.handoff(folder, "login wall"))
        impossible("unconfirmed")
        self.ok(self.finish(folder, "failed", "the user did not send it"))
        impossible("unconfirmed")
        self.ok(self.finish(folder, "sent", "user reported"))
        impossible("unconfirmed")
        self.ok(self.finish(folder, "sent", "confirmation e-mail arrived"))
        self.ok(self.finish(folder, "failed", "a bounce arrived later"))

    def test_a_package_that_may_be_with_the_employer_is_never_sent_again(self):
        """sent, unconfirmed and handed-off packages are refused by audit, approve, handoff and begin."""
        for number, status in enumerate(("sent", "unconfirmed", "handed-off")):
            with self.subTest(status=status):
                folder = self.other(number)
                code = self.code(folder)
                if status == "handed-off":
                    self.ok(self.handoff(folder, code=code))
                else:
                    self.sending(folder)
                    self.ok(self.finish(folder, status))
                word = "handed off - ask the user" if status == "handed-off" else "never resend"
                self.refused(self.begin(folder), word)
                for command in ("approve", "handoff", "audit"):
                    extra = {"approve": (), "handoff": ("--evidence", "again"), "audit": ("--verdict", "GO")}[command]
                    self.refused(self.outbox(command, folder, "--code", code, *extra), word)
                self.assertEqual(self.status(folder), status)

    def test_after_failed_a_new_yes_is_needed(self):
        """failed spends the yes: begin refuses until the package is approved again."""
        folder = self.package()
        self.sending(folder)
        self.ok(self.finish(folder, "failed", "the page showed another account"))
        self.refused(self.begin(folder), "the user's yes to this package is needed first")
        self.approve(folder)
        self.ok(self.begin(folder))

    def test_an_unreadable_seen_json_is_named_after_the_result_is_recorded(self):
        """If seen.json cannot be updated, sent is still recorded and the same finish can run again later."""
        for content in (b"", b'{"broken": ', b"[]", '{"k": {"title": "Дизайнер"}}'.encode("cp1251")):
            with self.subTest(content=content):
                folder = self.package()
                self.seen_path.write_bytes(content)
                result = self.finish(folder, "sent", "Application submitted")
                self.assertEqual(result.returncode, 1)
                self.assertIn("sent IS recorded, but seen.json was not updated", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.status(folder), "sent")
                self.assertEqual(self.seen_path.read_bytes(), content)
                self.seen_path.write_bytes(b"{}")
                self.ok(self.finish(folder, "sent", "Application submitted"))
                self.assertIn("applied", self.seen()[KEY])
                shutil.rmtree(folder)

    def test_evidence_is_kept_as_written(self):
        """Evidence with non-ASCII letters, quotation marks and a pipe is stored and listed unchanged."""
        evidence = 'Сторінка "Заявку надіслано" | it\'s there – ok'
        folder = self.package()
        self.ok(self.finish(folder, "sent", evidence))
        self.assertEqual(self.log(folder)["history"][-1]["evidence"], evidence)
        self.assertIn(evidence, self.ok(self.outbox("list")).stdout)

    def test_one_writing_command_at_a_time(self):
        """A held lock stops handoff, approve, begin and finish but not check or list; a lock of 10+ minutes is cleared."""
        folder = self.package()
        lock = self.apps / ".outbox.lock"
        lock.write_bytes(b"")
        self.refused(self.handoff(folder), "another outbox command is running", str(lock))
        self.refused(self.outbox("approve", folder, "--code", "0" * 12), "another outbox command is running")
        self.ok(self.outbox("check", folder))
        self.ok(self.outbox("list"))
        old = time.time() - 3600
        os.utime(lock, (old, old))
        self.ok(self.handoff(folder))
        self.assertFalse(lock.exists())

    def test_the_lock_of_an_installation_is_told_as_that(self):
        """Its file is not to be deleted before somebody has looked whether the kit is whole. A lock file that says
        nothing can be another command's, or one that an installation is just making. Windows: nobody opens the file,
        because its owner could not remove it then."""
        folder, posix = self.package(), sys.platform != "win32"
        lock = self.apps / ".outbox.lock"
        for text, installing in ((b"kit_update.py " + b"0" * 32, posix), (b"kit_update.py 01", posix), (b"", False),
                                 (b"see kit_update.py here", False), (b"x" * 100_000, False)):
            with self.subTest(text=text[:20]):
                lock.write_bytes(text)
                said = self.refused(self.outbox("approve", folder, "--code", "0" * 12), str(lock)).stderr
                self.assertIn("a new version of the kit is being installed", said)
                self.assertEqual("kit_update.py --check first" in said, installing)
                self.assertEqual("another outbox command is running, or" in said and "if neither, delete" in said,
                                 not installing)
                self.assertEqual(lock.read_bytes(), text)
        lock.unlink()
        elsewhere = self.root / "a note"
        elsewhere.write_bytes(b"kit_update.py " + b"0" * 32)
        for make in (lambda: lock.symlink_to(elsewhere), lambda: os.mkfifo(lock)):     # nobody writes into the pipe
            try:
                make()
            except (OSError, AttributeError):         # Windows has no pipes of this kind, and may allow no links
                continue
            refusal = run(OUTBOX, "approve", folder, "--code", "0" * 12, cwd=self.root, timeout=60)
            self.refused(refusal, "another outbox command is running, or", str(lock))
            lock.unlink()
        box = load(OUTBOX, "outbox_for_its_words")
        box.Lock.by_id = False                        # as on Windows
        lock.write_bytes(b"kit_update.py " + b"0" * 32)
        with mock.patch.object(box, "read_marker", side_effect=AssertionError("the file was opened")):
            self.assertIn("another outbox command is running, or", box.Lock(self.apps).taken())

    def test_commands_leave_no_stray_files(self):
        """After a full send there is no lock, no temporary file and no bytecode."""
        folder = self.package()
        self.sending(folder)
        self.ok(self.finish(folder, "sent"))
        self.assertEqual(sorted(p.name for p in self.apps.iterdir()), [FOLDER])
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["application.json", "forbid.json", "message.md", "send-log.json"])
        self.assertEqual(sorted(p.name for p in self.seen_path.parent.iterdir()), ["seen.json"])

    # Until 2.11.0: mark_seen() used entry.setdefault("applied", today) and likewise for "pack". An
    # entry that had the key with an empty value ("applied": "" or null, the way a removed mark is
    # often written by hand) kept it empty after "recorded: sent".
    def test_sent_fills_an_empty_applied_and_pack(self):
        """sent writes today's date into "applied" and the folder into "pack" also when the entry has them empty."""
        empty = []
        for number, value in enumerate(("", None)):
            folder = self.other(number)
            key = read_json(folder / "application.json")["vacancy"]["key"]
            write_json(self.seen_path, {key: {"title": f"UX Researcher {number}", "company": f"Litware{number} Studio",
                                              "verdict": "recommended", "applied": value, "pack": value}})
            self.sent(folder)
            entry = self.seen()[key]
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(entry.get("applied"))) or entry.get("pack") != folder.name:
                empty.append(value)
        self.assertEqual(empty, [])

    # Until 2.11.0: seen.json may hold half of an emoji ("\ud83d", as a page or a feed cut by a
    # JavaScript tool leaves a title); json read it, but save() could not write it as UTF-8, so
    # finish printed "recorded: sent" and ended in a UnicodeEncodeError traceback, and "applied"
    # was never written.
    def test_half_an_emoji_in_seen_json_is_kept_and_applied_is_written(self):
        """sent writes "applied" into seen.json when another entry holds half an emoji, and keeps that entry as it was."""
        self.seen_path.write_bytes(b'{"djinni:7": {"title": "Rocket \\ud83d UX", "verdict": "excluded: below 55"}}')
        result = self.ok(self.finish(self.package(), "sent", "Application submitted"))
        self.assertNotIn("Traceback", result.stderr)
        seen = self.seen()
        self.assertIn("applied", seen[KEY])
        self.assertEqual(seen["djinni:7"], {"title": "Rocket \ud83d UX", "verdict": "excluded: below 55"})

    # Until 2.11.0: package_code() encoded the package as strict UTF-8, so a title with half an emoji
    # (copied from seen.json, where json.dump writes it as "\ud83d") made check print OK and then a
    # UnicodeEncodeError traceback instead of the code; approve and begin crashed the same way.
    def test_half_an_emoji_in_the_vacancy_title_gets_a_code_and_can_be_sent(self):
        """A vacancy title with half an emoji is checked, approved, sent and recorded without a traceback."""
        folder = self.package()
        app = read_json(folder / "application.json")
        app["vacancy"]["title"] = "Rocket \ud83d UX"
        (folder / "application.json").write_bytes(json.dumps(app).encode("ascii"))     # written as "\ud83d"
        self.sending(folder)
        self.ok(self.finish(folder, "sent", "the sent bubble"))
        self.assertEqual(self.seen()[KEY]["title"], "Rocket \ud83d UX")


class Repeats(OutboxCase):
    def test_the_same_key_sent_from_another_folder_is_a_repeat(self):
        """The send log alone is enough: the same vacancy key from another folder is refused."""
        self.sent(self.package())
        self.seen_path.unlink()
        second = self.package("2026-01-12_northwind_product-designer-again")
        self.refused(self.outbox("check", second), f"already applied to this job: {FOLDER} (sent)")

    def test_the_same_role_at_the_same_company_on_another_board_is_a_repeat(self):
        """Another key and link, the same title (a parenthesis aside) and the same company (a legal word aside)."""
        self.sent(self.package())
        self.seen_path.unlink()
        second = self.package("2026-01-12_northwind_product-designer-djinni", key="djinni:555123",
                              url="https://djinni.co/jobs/555123-product-designer/", title="Product Designer (Remote)",
                              company="Northwind Ltd.")
        self.refused(self.outbox("check", second), f"already applied to this job: {FOLDER} (sent)")

    def test_a_package_that_may_have_gone_out_counts(self):
        """sending and unconfirmed packages block a second application to the same job."""
        first = self.package()
        self.sending(first)
        second = self.package("2026-01-12_northwind_product-designer-djinni", key="djinni:555123",
                              url="https://djinni.co/jobs/555123-product-designer/")
        self.refused(self.outbox("check", second), f"already applied to this job: {FOLDER} (sending)")
        self.ok(self.finish(first, "unconfirmed", "no confirmation was shown"))
        self.refused(self.outbox("check", second), f"already applied to this job: {FOLDER} (unconfirmed)")

    def test_seen_json_alone_knows_a_repeat(self):
        """"applied" or "outcome" in seen.json for the same job is a repeat, also under another key."""
        for number, mark in enumerate(({"applied": "2026-01-03"}, {"outcome": "2026-01-03: the recruiter wrote first"})):
            with self.subTest(mark=mark):
                write_json(self.seen_path, {"indeed:0123abcd": {"title": "UX Researcher", "company": "Contoso",
                                                               "verdict": "recommended", **mark}})
                folder = self.other(number, title="UX Researcher", company="Contoso")
                self.refused(self.outbox("check", folder), "already applied to this job - seen.json indeed:0123abcd")

    def test_repeat_reason_turns_the_refusal_into_a_note(self):
        """When the user insists (repeat_reason), the repeat is a note; blank words are no reason."""
        self.sent(self.package())
        second = self.package("2026-01-12_northwind_product-designer-again", repeat_reason="the user: send it once more")
        notes = self.notes(self.ok(self.outbox("check", second)))
        self.assertTrue(any(f"already applied to this job: {FOLDER} (sent)" in note for note in notes), notes)
        self.edit(second, lambda app: app.update(repeat_reason="   "))
        self.refused(self.outbox("check", second), "already applied to this job")

    def test_a_follow_up_folder_goes_out_only_with_repeat_reason(self):
        """A <folder>_followup package with the same key goes out only with the user's words in repeat_reason."""
        self.sent(self.package())
        follow = self.package(FOLDER + "_followup", message="Hello Pat,\n\nA short question about my application "
                                                            "for the Product Designer role at Northwind.\n\nJane Roe\n")
        self.refused(self.outbox("check", follow), "already applied to this job")
        self.edit(follow, lambda app: app.update(repeat_reason="the user asked for a follow-up after 10 days"))
        self.sending(follow)
        self.ok(self.finish(follow, "sent", "the bubble in the same conversation"))

    def test_a_job_handed_off_to_the_user_is_a_note(self):
        """A handed-off job is not known to be sent: check asks about it and does not refuse."""
        self.ok(self.handoff(self.package(), "login wall"))
        second = self.package("2026-01-12_northwind_product-designer-djinni", key="djinni:555123",
                              url="https://djinni.co/jobs/555123-product-designer/")
        notes = self.notes(self.ok(self.outbox("check", second)))
        self.assertTrue(any("handed off to the user" in note and FOLDER in note for note in notes), notes)

    def test_prepared_and_failed_packages_are_no_repeat(self):
        """Only packages that went out or may have gone out count."""
        first = self.package()
        second = self.package("2026-01-12_northwind_product-designer-djinni", key="djinni:555123",
                              url="https://djinni.co/jobs/555123-product-designer/")
        self.assertNotIn("already applied", self.ok(self.outbox("check", second)).stdout)
        self.sending(first)
        self.ok(self.finish(first, "failed", "the form closed"))
        self.assertNotIn("already applied", self.ok(self.outbox("check", second)).stdout)

    def test_another_role_at_the_same_company_is_a_note(self):
        """Another role at a company the user applied to is allowed, with a note."""
        self.sent(self.package())
        second = self.package("2026-01-12_northwind_design-lead", key="djinni:555124", title="Design Lead",
                              url="https://djinni.co/jobs/555124-design-lead/")
        notes = self.notes(self.ok(self.outbox("check", second)))
        self.assertTrue(any(f"another application to the same company: {FOLDER} (sent)" in note for note in notes), notes)
        self.assertTrue(any(note.startswith("same company - seen.json") for note in notes), notes)

    def test_an_earlier_folder_without_a_send_log_is_a_note(self):
        """A folder for the same company that the kit did not send from: ask the user."""
        (self.apps / "2025-11-02_northwind_ux-designer").mkdir()
        notes = self.notes(self.ok(self.outbox("check", self.package())))
        self.assertTrue(any("earlier folder for this company without a send log: 2025-11-02_northwind_ux-designer" in n
                            for n in notes), notes)

    def test_what_cannot_be_read_blocks(self):
        """An unreadable package next door or an unreadable seen.json: a repeat cannot be ruled out."""
        broken = self.apps / "2026-01-05_contoso_product-designer"
        broken.mkdir()
        (broken / "application.json").write_bytes(b"{")
        self.refused(self.outbox("check", self.package()), "cannot tell whether this is a repeat")
        shutil.rmtree(broken)
        self.seen_path.write_bytes(b"")
        self.refused(self.outbox("check", self.apps / FOLDER), "seen.json cannot be read")

    def test_job_ids_from_keys_and_links(self):
        """One job, one identity per board: the key, or the board's ID taken from the link."""
        job_ids = load(OUTBOX).job_ids
        cases = {
            "linkedin:4000000001": ({"key": "LinkedIn:4000000001 "}, {"url": URL},
                                    {"url": "https://www.linkedin.com/jobs/view/product-designer-at-northwind-4000000001?trk=x"},
                                    {"url": "https://www.linkedin.com/jobs/search/?currentJobId=4000000001&keywords=design"}),
            "indeed:0123abcd": ({"url": "https://www.indeed.com/viewjob?jk=0123ABCD&from=serp"},
                                {"url": "https://uk.indeed.com/?vjk=0123abcd"}),
            "djinni:555123": ({"url": "https://djinni.co/jobs/555123-product-designer/"},),
            "dou:987654": ({"url": "https://jobs.dou.ua/companies/northwind/vacancies/987654/?from=list"},)}
        for identity, vacancies in cases.items():
            for vacancy in vacancies:
                with self.subTest(vacancy=vacancy):
                    self.assertEqual(job_ids(vacancy), {identity})
        for vacancy in ({"key": "linkedin:~northwind-product-designer"}, {"url": "https://northwind.example/jobs/1"},
                        {"url": "http://[::1"}, {}):
            with self.subTest(vacancy=vacancy):
                self.assertEqual(job_ids(vacancy), set())

    def test_company_names_as_boards_write_them(self):
        """Legal words (Cyrillic ones in front too), "The", case and slugs name one company; a hidden employer names none."""
        same_name = load(OUTBOX).same_name
        for a, b in (("Northwind", "Northwind Ltd."), ("Northwind, Inc.", "NORTHWIND"),
                     ("The Phone Company", "thephonecompany"), ("The Phone Company", "Phone Company"),
                     ("Northwind Ltd", "northwindltd"), ("Northwind", "Northwind Europe"),
                     ("Нортвінд", "ТОВ «НОРТВІНД»"), ("Нортвінд", "ПрАТ «Нортвінд»"), ("Нортвинд", "ООО «Нортвинд»"),
                     ("Café Contoso", "CAFÉ CONTOSO"), ("Stealth Technologies", "Stealth Technologies Ltd")):
            with self.subTest(a=a, b=b):
                self.assertTrue(same_name(a, b))
                self.assertTrue(same_name(b, a))
        for a, b in (("Northwind", "Contoso"), ("Confidential", "Confidential"), ("", ""), ("Stealth Startup", "Stealth"),
                     ("AB", "ABC"), ("Confidential Company", "Confidential Company"), ("Undisclosed Client", "Undisclosed"),
                     ("Stealth Mode Startup", "Stealth Mode")):
            with self.subTest(a=a, b=b):
                self.assertFalse(same_name(a, b))


class List(OutboxCase):
    def test_list_shows_every_folder(self):
        """One line per folder with status, vacancy, key, channel and evidence; unlogged and broken ones named."""
        self.assertIn("no applications yet", self.ok(self.outbox("list")).stdout)
        self.ok(self.handoff(self.package(), "login wall"))
        self.other(1)
        (self.apps / "2025-11-02_contoso_ux-designer").mkdir()
        broken = self.apps / "2025-12-01_adatum_ux"
        broken.mkdir()
        (broken / "application.json").write_bytes(b"{")
        lines = self.ok(self.outbox("list")).stdout.splitlines()
        self.assertEqual(len(lines), 4, lines)
        self.assertTrue(any(line.startswith(f"{FOLDER} | handed-off | Product Designer | Northwind | {KEY}")
                            and line.endswith("login wall") for line in lines), lines)
        self.assertTrue(any(line.startswith("2026-02-02_litware1_ux-researcher | prepared | UX Researcher 1")
                            for line in lines), lines)
        self.assertIn("2025-11-02_contoso_ux-designer | no send log - not sent through this kit; ask the user", lines)
        self.assertTrue(any(line.startswith("2025-12-01_adatum_ux | BROKEN:") for line in lines), lines)

    def test_list_takes_the_project_root(self):
        """list --project ROOT works from any folder; without career/ it is an error."""
        self.package()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        inside = self.ok(self.outbox("list", "--project", self.root, cwd=elsewhere))
        self.assertIn(f"{FOLDER} | prepared", inside.stdout)
        outside = self.outbox("list", cwd=elsewhere)
        self.assertEqual(outside.returncode, 1)
        self.assertIn("run from the project root or pass --project", outside.stderr)

    # Until 2.11.0: list_all() printed "no send log - not sent through this kit; ask the user" for every
    # folder without application.json, also when its send-log.json said sent, so a sent application
    # was listed as never sent (check and tracker.py read that log and treat it as sent).
    def test_list_shows_the_send_log_of_a_folder_without_application_json(self):
        """A folder whose application.json is gone is listed with the status its send log records."""
        folder = self.package()
        self.sent(folder)
        (folder / "application.json").rename(folder / "application.json.bak")
        line = self.ok(self.outbox("list")).stdout.splitlines()[0]
        self.assertNotIn("no send log", line)
        self.assertTrue(line.startswith(f"{FOLDER} | sent | application.json is missing |"), line)
        self.assertTrue(line.endswith("user reported"), line)


if __name__ == "__main__":
    unittest.main()

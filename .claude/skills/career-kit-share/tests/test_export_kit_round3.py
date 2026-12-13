"""export_kit.py, round 3 review: what the owner's profile links give to the leak check.

Each test builds a small project in a temp folder - a two-skill kit and a career/ folder for
the made-up "Jane Roe", whose portfolio lives at bloomwright.example - and runs the script
there as a subprocess with --out in the temp folder, so that a zip shows whether anything
was written."""
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from _kit import child_env, run, script

SCRIPT = script("career-kit-share", "export_kit.py")
CANDIDATE = """# Candidate profile

## Identity
- Name: Jane Roe

## Profiles
- LinkedIn: https://www.linkedin.com/in/jane-roe-fake/
- Other (GitHub, portfolio): {other}

## Applications
- Send e-mails from (address; never a work account): jane.roe@example.com

## Export check terms
- Tailspin Aerospace # confidential client
"""
MASTER = {"name": "Jane Roe", "contact": [{"text": "jane.roe@example.com", "link": "mailto:jane.roe@example.com"}],
          "experience": [{"title": "Florist", "company": "Contoso Ltd"}]}


class SiteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kit-export-r3-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.proj = self.tmp / "proj"
        share = self.proj / ".claude" / "skills" / "career-kit-share"
        self.demo = self.proj / ".claude" / "skills" / "career-demo"
        (share / "assets").mkdir(parents=True)
        (share / "SKILL.md").write_text("# Share the kit\n", encoding="utf-8")
        (share / "assets" / "README.md").write_text("# Demo kit\n", encoding="utf-8")
        (share / "kit.json").write_text(json.dumps({
            "name": "career-kit", "version": "9.9.9", "skills": ["career-demo", "career-kit-share"],
            "root_files": {"README.md": "career-kit-share/assets/README.md"}}), encoding="utf-8")
        self.demo.mkdir()
        (self.demo / "SKILL.md").write_text("# Demo skill\n", encoding="utf-8")
        self.out = self.tmp / "out" / "kit.zip"

    def career(self, other="https://github.com/janeroe-fake", contact=()):
        folder = self.proj / "career"
        folder.mkdir(exist_ok=True)
        (folder / "candidate.md").write_text(CANDIDATE.format(other=other), encoding="utf-8")
        master = dict(MASTER, contact=MASTER["contact"] + list(contact))
        (folder / "master-resume.json").write_text(json.dumps(master), encoding="utf-8")

    def export(self, note):
        if self.out.exists():
            self.out.unlink()
        (self.demo / "notes.md").write_text(note, encoding="utf-8")
        return run(SCRIPT, "--out", self.out, cwd=self.proj, env=child_env())

    @staticmethod
    def leaks(result):
        return {m.group(1) for m in re.finditer(r"^\s*LEAK\s{2}.+?\s{2}\[(.*?)\]\s{2}", result.stdout, re.M)}

    def assertBlocked(self, result):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("EXPORT BLOCKED - nothing was written", result.stdout)
        self.assertFalse(self.out.exists())

    def assertExported(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.out.is_file())


class PersonalSite(SiteCase):
    def test_a_personal_domain_given_alone_is_checked(self):
        """A personal domain among the profiles is a private term (documented: "profile URLs and domains")."""
        self.career(other="https://bloomwright.example")
        result = self.export("A layout like bloomwright.example works well.\n")
        self.assertBlocked(result)
        self.assertIn("bloomwright.example", self.leaks(result))

    def test_a_profile_page_is_checked_as_written(self):
        """The whole link of a page on the personal site is a private term."""
        self.career(other="https://bloomwright.example/work-samples")
        result = self.export("See bloomwright.example/work-samples for one.\n")
        self.assertBlocked(result)

    # Until 2.11.0: url_terms() added the site itself as a term only when the link had no path. The
    # owner's portfolio given as a page - "https://bloomwright.example/work-samples" among the
    # profiles, or as the link of a resume contact - gave only "bloomwright.example/work-samples"
    # (and "/work-samples"), so the personal domain written on its own in a kit file was exported.
    def test_a_personal_domain_given_with_a_page_is_checked(self):
        """The personal domain is a private term also when the profile link points to a page of it."""
        for label, kwargs in (("profiles", {"other": "https://bloomwright.example/work-samples"}),
                              ("resume contact", {"contact": [{"text": "Portfolio",
                                                               "link": "https://bloomwright.example/work-samples"}]})):
            with self.subTest(source=label):
                self.career(**kwargs)
                result = self.export("A layout like bloomwright.example works well.\n")
                self.assertBlocked(result)
                self.assertIn("bloomwright.example", self.leaks(result))

    # Until 2.11.0: for a link with one path segment url_terms() also added "/<segment>", meant for
    # the handle in github.com/<handle> or t.me/<handle>. On a personal site that segment is a
    # page name - /cv, /about, /portfolio - and the term then matched that ordinary word in every
    # kit file ("Attach the CV", "tell me about"), so the export of the kit was blocked until the
    # maintainer allowed it.
    def test_the_page_name_of_a_personal_site_is_not_a_term(self):
        """A file that holds nothing of the owner exports, whatever page of the site the profile names."""
        for page, note in (("cv", "Attach the CV as a PDF.\n"), ("about", "Tell me about the role.\n"),
                           ("portfolio", "Keep a portfolio of three cases.\n")):
            with self.subTest(page=page):
                self.career(other=f"https://bloomwright.example/{page}")
                self.assertExported(self.export(note))


class Services(SiteCase):
    def test_a_handle_on_a_known_service_is_checked_alone(self):
        """On a service that puts the handle first (linktr.ee/<handle>) the handle alone is a private term."""
        self.career(other="https://linktr.ee/bloomwright77")
        result = self.export("All my links: bloomwright77.\n")
        self.assertBlocked(result)
        self.assertIn("/bloomwright77", self.leaks(result))

    def test_the_domain_of_a_known_service_is_not_a_term(self):
        """A profile on a known service does not make the service's own name a private term."""
        self.career(other="https://dev.to/bloomwright77, https://about.me/bloomwright77, https://linktr.ee/bloomwright77")
        self.assertExported(self.export("Mockups go back from dev to design; tell me about me later; see linktr.ee.\n"))

    def test_the_indeed_profile_home_is_not_a_term(self):
        """https://profile.indeed.com/ names no one (the kit's own profile guide opens it): no term is made of it."""
        self.career(other="https://profile.indeed.com/")
        self.assertExported(self.export("Open https://profile.indeed.com/ and check the headline.\n"))

    # Until 2.11.0: a subdomain of a platform counted as the platform, so a writer's own site on Medium,
    # https://bloomwright77.medium.com, gave no term at all and was exported wherever it was written.
    def test_a_writers_own_medium_site_is_checked(self):
        """<name>.medium.com among the profiles is a private term, as any personal site."""
        self.career(other="https://bloomwright77.medium.com")
        result = self.export("Essays: bloomwright77.medium.com\n")
        self.assertBlocked(result)
        self.assertIn("bloomwright77.medium.com", self.leaks(result))


if __name__ == "__main__":
    unittest.main()

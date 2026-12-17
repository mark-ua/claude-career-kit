"""The zip a user downloads works on its own: the real kit is exported from a project with a
made-up person, unpacked into an empty folder, and the contract tests run inside that copy -
the instruction files, the entry points for every skill, the layout - with nothing of the
person in it."""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from _kit import SKILLS

EXPORT = SKILLS / "career-kit-share" / "scripts" / "export_kit.py"
KIT = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
LETTERS = "bdfgklmnprstvz"


def made_up(start):
    """A word that is in no file of the kit: the person's details are made at run time, because
    this test file ships with the kit and the export would find them in it."""
    return start + "".join(random.SystemRandom().choice(LETTERS) for _ in range(7))


SURNAME = made_up("Va").capitalize()
PERSON = f"Quillon {SURNAME}"
EMPLOYER = made_up("Zo").capitalize()
CLIENT = made_up("Bri").capitalize()
SCHOOL = made_up("Qui").capitalize()
SLUG = f"quillon-{SURNAME.lower()}-test"
MAIL = f"quillon.{SURNAME.lower()}@example.org"
CANDIDATE = f"""# Candidate profile

## Identity
- Name: {PERSON}
- Location / time zone: Lisbon, Portugal (Europe/Lisbon)

## Profiles
- LinkedIn: https://www.linkedin.com/in/{SLUG}/

## Applications
- Send e-mails from (address; never a work account): {MAIL}

## Disclosure rules
- Must not be named or described (clients, projects, domains, numbers): {CLIENT} Freight

## Export check terms
- {CLIENT} Freight # a client
"""
MASTER = {"name": PERSON, "contact": [{"text": MAIL}],
          "experience": [{"title": "Designer", "company": f"{EMPLOYER} Ltd", "dates": "2021 - Present", "bullets": []}],
          "education": [{"school": f"{SCHOOL} Institute, Lisbon", "degree": "BA", "dates": "2014 - 2018"}]}


def env():
    clean = {k: v for k, v in os.environ.items() if k != "KIT_SKILLS"}
    clean.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return clean


class CleanZip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kit-clean-zip-")).resolve()
        project = cls.tmp / "project"
        ignore = shutil.ignore_patterns("__pycache__", ".DS_Store", "*.pyc")
        for skill in KIT["skills"]:
            shutil.copytree(str(SKILLS / skill), str(project / ".claude" / "skills" / skill), ignore=ignore)
        career = project / "career"
        career.mkdir()
        (career / "candidate.md").write_text(CANDIDATE, encoding="utf-8")
        (career / "master-resume.json").write_text(json.dumps(MASTER), encoding="utf-8")
        cls.zip = cls.tmp / "kit.zip"
        cls.export = subprocess.run([sys.executable, "-B", str(EXPORT), "--out", str(cls.zip)], cwd=str(project),
                                    capture_output=True, text=True, encoding="utf-8", env=env())
        cls.copy = cls.tmp / "unpacked" / "career-kit"
        if cls.export.returncode == 0:
            with zipfile.ZipFile(str(cls.zip)) as z:
                z.extractall(str(cls.copy))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.tmp), ignore_errors=True)

    def setUp(self):
        self.assertEqual(self.export.returncode, 0, self.export.stdout + self.export.stderr)

    def run_in_copy(self, *args):
        return subprocess.run([sys.executable, "-B", *args], cwd=str(self.copy), capture_output=True,
                              text=True, encoding="utf-8", env=env())

    def test_the_zip_holds_the_instruction_files_and_every_entry_point(self):
        for name in ("AGENTS.md", "CLAUDE.md", "README.md", ".gitignore", "career/.gitkeep"):
            self.assertTrue((self.copy / name).is_file(), name)
        for skill in KIT["skills"]:
            self.assertTrue((self.copy / KIT["entry_points"] / skill / "SKILL.md").is_file(), skill)
        self.assertEqual(sorted(p.name for p in (self.copy / "career").iterdir()), [".gitkeep"])

    def test_nothing_of_the_person_is_in_the_copy(self):
        for path in self.copy.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".json", ".py", ".txt", ".yml"):
                text = path.read_text(encoding="utf-8")
                for term in (PERSON, SURNAME, EMPLOYER, CLIENT, SCHOOL, SLUG, MAIL):
                    self.assertNotIn(term, text, path.relative_to(self.copy).as_posix())

    def test_the_entry_points_of_the_copy_are_up_to_date(self):
        result = self.run_in_copy(".claude/skills/career-kit-share/scripts/export_kit.py", "--entry-points", "--check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_contract_tests_pass_inside_the_copy(self):
        for pattern in ("test_agent_entry_points.py", "test_kit_layout.py"):
            with self.subTest(tests=pattern):
                result = self.run_in_copy("-m", "unittest", "discover", "-s",
                                          ".claude/skills/career-kit-share/tests", "-p", pattern)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("skipped", result.stderr.splitlines()[-1] if result.stderr else "")


if __name__ == "__main__":
    unittest.main()

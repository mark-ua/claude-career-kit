"""Tests for career-kit-share/scripts/export_kit.py (standard library only).

The script is run as a subprocess against a small synthetic project built in a temp
folder: a two-skill kit (career-demo + career-kit-share) and a fake career/ folder for
"Jane Roe". The kit's own prose is not part of that project, so a change of wording in
the kit cannot break these tests; one test at the end exports the real kit.

The class Regressions pins down what a review of the leak check found missing; each
comment says how the script behaved before the fix.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from pathlib import Path

from _kit import SKILLS, load

SCRIPT = SKILLS / "career-kit-share" / "scripts" / "export_kit.py"

# Names inside a zip and keys of the read-through record always use "/" (that is the
# documented format), so these constants are data, not file-system paths.
Z_SKILLS = ".claude/skills/"
Z_DEMO = Z_SKILLS + "career-demo/"
KIT_ROOT_FILES = {"README.md": "career-kit-share/assets/README.md",
                  "CLAUDE.md": "career-kit-share/assets/CLAUDE.md",
                  "LICENSE": "career-kit-share/assets/LICENSE.txt"}
MINIMAL_ZIP = {"README.md", "CLAUDE.md", "LICENSE", ".gitignore", "career/.gitkeep",
               Z_DEMO + "SKILL.md",
               Z_SKILLS + "career-kit-share/SKILL.md",
               Z_SKILLS + "career-kit-share/kit.json",
               Z_SKILLS + "career-kit-share/assets/README.md",
               Z_SKILLS + "career-kit-share/assets/CLAUDE.md",
               Z_SKILLS + "career-kit-share/assets/LICENSE.txt"}
KIT_IGNORE_RULES = ["career/*", "!career/.gitkeep", "dist/", ".venv/", "__pycache__/", "*.pyc",
                    ".DS_Store", ".claude/settings.local.json"]

CANDIDATE = """# Candidate profile

## Identity
- Name: Jane Roe
- Location / time zone: Springfield (UTC+0)

## Profiles
- LinkedIn: https://www.linkedin.com/in/jane-roe-fake/
- Indeed:
- Other (GitHub, portfolio): github.com/janeroe-fake, https://janeroe-fake.dev

## Applications
- Send e-mails from (address; never a work account): jane.roe@example.com

## Disclosure rules
- Must not be named or described (clients, projects, domains, numbers): Tailspin Aerospace
- Allowed level of detail: industry only

## Export check terms
<!-- One bare term per line ("- term"); a note goes after " # ". -->
- Tailspin Aerospace # confidential client
- Жанна Роу # the name in Cyrillic

## Style preferences
-
"""
CYRILLIC_NAME = "Жанна Роу"

MASTER = {
    "meta": {"page_size": "a4", "updated": "2026-01-01", "notes": "synthetic"},
    "name": "Jane Roe",
    "headline": "Florist | Bouquets | Roses",
    "contact": [
        {"text": "Springfield (UTC+0)"},
        {"text": "Open to remote"},
        {"text": "+1 555 0100"},
        {"text": "jane.roe@example.com", "link": "mailto:jane.roe@example.com"},
        {"text": "linkedin.com/in/jane-roe-fake", "link": "https://www.linkedin.com/in/jane-roe-fake/"},
    ],
    "summary": "A synthetic person.",
    "skills": [{"label": "Flowers", "items": "Roses, Tulips"}],
    "experience": [
        {"title": "Florist", "company": "Contoso Ltd", "location": "Springfield (Remote)",
         "dates": "Mar 2021 - Present", "intro": "", "bullets": ["Made bouquets"], "include": True, "note": ""},
        {"title": "Junior Florist", "company": "Northwind Traders (via Fabrikam)", "location": "Springfield",
         "dates": "2018 - 2021", "intro": "", "bullets": ["Watered plants"], "include": True, "note": ""},
    ],
    "projects": [],
    "education": [{"degree": "BSc, Botany", "school": "Proseware University, Springfield", "dates": "2010 - 2015"}],
    "certifications": [],
    "languages": "English (C1)",
}


def tree(root):
    """Every file under root as {posix path: bytes}; None when root does not exist."""
    root = Path(root)
    if not root.exists():
        return None
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class KitCase(unittest.TestCase):
    """A temp project with a minimal kit and synthetic career data."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kit-export-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.proj = self.tmp / "proj"
        self.skills = self.proj / ".claude" / "skills"
        self.share = self.skills / "career-kit-share"
        self.demo = self.skills / "career-demo"
        self.career = self.proj / "career"
        self.out = self.tmp / "out" / "kit.zip"
        (self.share / "assets").mkdir(parents=True)
        (self.share / "SKILL.md").write_text("# Share the kit\n", encoding="utf-8")
        (self.share / "assets" / "README.md").write_text("# Demo kit\n\nNothing personal.\n", encoding="utf-8")
        (self.share / "assets" / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
        (self.share / "assets" / "LICENSE.txt").write_text("MIT License\n", encoding="utf-8")
        self.write_kit()
        self.demo.mkdir()
        (self.demo / "SKILL.md").write_text("# Demo skill\n\nNothing personal here.\n", encoding="utf-8")
        self.write_career()

    # -- building the project

    def write_kit(self, **changes):
        kit = {"name": "career-kit", "version": "9.9.9", "skills": ["career-demo", "career-kit-share"],
               "root_files": dict(KIT_ROOT_FILES)}
        kit.update(changes)
        kit = {k: v for k, v in kit.items() if v is not None}
        (self.share / "kit.json").write_text(json.dumps(kit, indent=2), encoding="utf-8")

    def write_career(self, candidate=CANDIDATE, master=None, **master_changes):
        self.career.mkdir(exist_ok=True)
        data = dict(MASTER if master is None else master)
        data.update(master_changes)
        (self.career / "candidate.md").write_text(candidate, encoding="utf-8")
        (self.career / "master-resume.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                                        encoding="utf-8")

    def put(self, name, content, skill=None):
        """Write a file into the demo skill; name may hold sub-folders as a tuple."""
        parts = name if isinstance(name, tuple) else (name,)
        path = (skill or self.demo).joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def symlink(self, target, link, is_dir=False):
        try:
            os.symlink(str(target), str(link), target_is_directory=is_dir)
        except (OSError, NotImplementedError, AttributeError) as exc:
            self.skipTest(f"symlinks are not available here: {exc}")

    # -- running the script

    def run_kit(self, *args, cwd=None, env=None):
        full_env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        full_env.update(env or {})
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *[str(a) for a in args]],
                              cwd=str(cwd or self.proj), text=True, encoding="utf-8",
                              capture_output=True, env=full_env)

    def export(self, *args, **kw):
        """Run with --out in the temp folder, so that a zip shows whether anything was written."""
        return self.run_kit("--out", self.out, *args, **kw)

    @staticmethod
    def leaks(result):
        """{(where, term)} from the LEAK lines."""
        return {(m.group(1), m.group(2))
                for m in re.finditer(r"^\s*LEAK\s{2}(.+?)\s{2}\[(.*?)\]\s{2}", result.stdout, re.M)}

    @staticmethod
    def stops(result):
        return [line.strip()[4:].strip() for line in result.stdout.splitlines() if line.strip().startswith("STOP")]

    @staticmethod
    def shown_terms(result):
        """The list printed by --show-terms."""
        lines = result.stdout.splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("private terms checked:"))
        terms = []
        for line in lines[start + 1:]:
            if not line.startswith("  "):
                break
            terms.append(line[2:])
        return terms

    @staticmethod
    def changed(result):
        """Files listed as changed since the last read-through; None when no read-through is recorded."""
        m = re.search(r"^changed since the last read-through \(read these before sending\): (.*)$",
                      result.stdout, re.M)
        if not m:
            return None
        return set() if m.group(1) == "nothing" else set(m.group(1).split(", "))

    def zip_names(self, path=None):
        with zipfile.ZipFile(str(path or self.out)) as z:
            return z.namelist()

    def assertExported(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def assertBlocked(self, result, nothing_written=True):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("EXPORT BLOCKED - nothing was written", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        if nothing_written:
            self.assertFalse(self.out.exists(), "a zip was written by a blocked export")
            self.assertFalse((self.proj / "dist").exists(), "dist/ was created by a blocked export")


# ---------------------------------------------------------------- the zip

class ZipExport(KitCase):

    def test_default_zip_goes_to_dist_with_documented_layout(self):
        """Without options the zip is dist/career-kit_<date>.zip: root files, .gitignore, skills, career/.gitkeep."""
        result = self.run_kit()
        self.assertExported(result)
        zips = sorted((self.proj / "dist").glob("career-kit_*.zip"))
        self.assertEqual(len(zips), 1, result.stdout)
        self.assertRegex(zips[0].name, r"^career-kit_\d{4}-\d{2}-\d{2}\.zip$")
        self.assertEqual(set(self.zip_names(zips[0])), MINIMAL_ZIP)

    def test_out_option_writes_the_zip_there(self):
        """--out chooses the zip path; dist/ is not created."""
        self.assertExported(self.export())
        self.assertEqual(set(self.zip_names()), MINIMAL_ZIP)
        self.assertFalse((self.proj / "dist").exists())

    def test_zip_names_are_relative_with_forward_slashes(self):
        """Zip entries are relative, use "/" and hold nothing from career/ except the empty .gitkeep."""
        self.put(("references", "deep", "notes.md"), "clean\n")
        self.assertExported(self.export())
        names = self.zip_names()
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertNotIn("\\", name)
            self.assertFalse(name.startswith("/") or ":" in name or ".." in name.split("/"), name)
        self.assertEqual([n for n in names if n.startswith("career/")], ["career/.gitkeep"])
        self.assertIn(Z_DEMO + "references/deep/notes.md", names)
        with zipfile.ZipFile(str(self.out)) as z:
            self.assertEqual(z.read("career/.gitkeep"), b"")
            self.assertIsNone(z.testzip())

    def test_root_files_are_copies_of_the_assets(self):
        """README.md, CLAUDE.md and LICENSE at the root are the files named in kit.json root_files."""
        self.assertExported(self.export())
        with zipfile.ZipFile(str(self.out)) as z:
            self.assertEqual(z.read("README.md"), (self.share / "assets" / "README.md").read_bytes())
            self.assertEqual(z.read("CLAUDE.md"), (self.share / "assets" / "CLAUDE.md").read_bytes())
            self.assertEqual(z.read("LICENSE"), (self.share / "assets" / "LICENSE.txt").read_bytes())

    def test_gitignore_in_the_zip_keeps_personal_data_out_of_git(self):
        """The exported .gitignore ignores career/ (but not career/.gitkeep) and dist/."""
        self.assertExported(self.export())
        with zipfile.ZipFile(str(self.out)) as z:
            rules = z.read(".gitignore").decode("utf-8").splitlines()
        for rule in KIT_IGNORE_RULES:
            self.assertIn(rule, rules)

    def test_report_names_kit_version_skills_and_zip(self):
        """The report gives the kit version, the skills included and the zip path."""
        result = self.export()
        self.assertExported(result)
        self.assertIn("kit: career-kit v9.9.9", result.stdout)
        self.assertIn("skills: career-demo, career-kit-share", result.stdout)
        self.assertIn("leak hits: 0", result.stdout)
        self.assertRegex(result.stdout, r"(?m)^zip: .*kit\.zip$")

    def test_skill_not_in_kit_json_is_not_exported(self):
        """Only the skills listed in kit.json are shipped - another skill in .claude/skills stays home, unscanned."""
        self.put("SKILL.md", "Jane Roe's own private skill\n", skill=self.skills / "my-private-skill")
        result = self.export()
        self.assertExported(result)
        self.assertEqual([n for n in self.zip_names() if "my-private-skill" in n], [])

    def test_junk_is_left_out_and_reported(self):
        """Editor and OS leftovers are not shipped (and not scanned); the report lists them."""
        for name in [".DS_Store", "Thumbs.db", "notes.bak", "notes.md~", "._notes.md",
                     ("__pycache__", "tool.cpython-313.pyc"), ("evals-workspace", "run.md")]:
            self.put(name, "Jane Roe\n")
        result = self.export()
        self.assertExported(result)
        self.assertEqual(set(self.zip_names()), MINIMAL_ZIP)
        junk = next(line for line in result.stdout.splitlines() if line.startswith("not shipped (junk):"))
        for name in (".DS_Store", "notes.bak", "__pycache__/tool.cpython-313.pyc", "evals-workspace/run.md"):
            self.assertIn("career-demo/" + name, junk)

    def test_binary_file_listed_in_kit_json_is_shipped(self):
        """A file named in kit.json binary_files is shipped although it cannot be scanned."""
        self.put(("assets", "font.ttf"), b"\x00\x01\x02\xff")
        self.write_kit(binary_files=["career-demo/assets/font.ttf"])
        self.assertExported(self.export())
        self.assertIn(Z_DEMO + "assets/font.ttf", self.zip_names())

    def test_utf8_bom_and_crlf_files_are_exported(self):
        """A clean text file with a BOM and CRLF line ends is a normal UTF-8 file."""
        self.put("notes.md", b"\xef\xbb\xbfclean\r\ntext\r\n")
        self.assertExported(self.export())
        self.assertIn(Z_DEMO + "notes.md", self.zip_names())

    def test_run_outside_a_project_fails_with_a_message(self):
        """Run from a folder without the kit: exit 1 and a hint to use the project root or --project."""
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        result = self.run_kit(cwd=elsewhere)
        self.assertEqual(result.returncode, 1)
        self.assertIn("kit.json not found", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_option_from_another_folder(self):
        """--project names the project root when the working directory is somewhere else."""
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        result = self.export("--project", self.proj, cwd=elsewhere)
        self.assertExported(result)
        self.assertEqual(set(self.zip_names()), MINIMAL_ZIP)

    def test_output_survives_a_cp1252_console(self):
        """Non-ASCII output (a Cyrillic term, the ellipsis) does not crash on a cp1252 console."""
        self.put("notes.md", "Пані " + CYRILLIC_NAME + " — тут\n")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "--out", str(self.out), "--show-terms"],
                              cwd=str(self.proj), capture_output=True, env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"Traceback", proc.stderr)
        text = proc.stdout.decode("utf-8")           # raises if the output is not UTF-8
        self.assertIn("EXPORT BLOCKED", text)
        self.assertIn("[" + CYRILLIC_NAME + "]", text)


# ---------------------------------------------------------------- what blocks an export

class Blocked(KitCase):

    def test_private_term_in_text_blocks_and_writes_nothing(self):
        """A private term in a file's text: exit 1, the file and term are named, nothing is written."""
        self.put("notes.md", "Written by Jane Roe.\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "Jane Roe"), self.leaks(result))

    def test_every_text_type_is_scanned(self):
        """.md .txt .json .py .yaml .yml .swift are scanned - also in sub-folders and with upper-case extensions."""
        files = {"a.md": "Jane Roe", "b.txt": "Jane Roe", "c.json": '{"a": "Jane Roe"}', "d.py": "# Jane Roe\n",
                 "e.yaml": "a: Jane Roe", "f.yml": "a: Jane Roe", "g.swift": "// Jane Roe", "H.MD": "Jane Roe",
                 ("references", "deep", "i.md"): "Jane Roe"}
        for name, text in files.items():
            self.put(name, text)
        result = self.export()
        self.assertBlocked(result)
        hit = {where for where, term in self.leaks(result) if term == "Jane Roe"}
        for name in files:
            with self.subTest(file=name):
                self.assertIn(Z_DEMO + "/".join(name if isinstance(name, tuple) else (name,)), hit)

    def test_private_term_in_a_file_name_blocks(self):
        """A private term in a file name blocks the export."""
        self.put("jane-roe-notes.md", "clean\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "jane-roe-notes.md (file name)", "Jane Roe"), self.leaks(result))

    def test_private_term_in_a_folder_name_blocks(self):
        """A private term in the name of a folder inside a skill blocks the export."""
        self.put(("CONTOSO", "notes.md"), "clean\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "CONTOSO/notes.md (file name)", "Contoso"), self.leaks(result))

    def test_file_name_is_compared_after_unicode_normalisation(self):
        """A decomposed (NFD) accented file name, as macOS writes it, still matches the plain term."""
        name = unicodedata.normalize("NFD", "Jané Roé.md")
        self.put(name, "clean\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn("Jane Roe", {term for where, term in self.leaks(result) if where.endswith("(file name)")})

    def test_unknown_file_types_block(self):
        """A file that is not a known text type and not in binary_files blocks the export."""
        for name in ["photo.png", "page.html", "data.csv", "Makefile", "notes.docx"]:
            with self.subTest(file=name):
                path = self.put(name, "x")
                result = self.export()
                self.assertBlocked(result)
                self.assertTrue(any("unknown file type" in s and "career-demo/" + name in s
                                    for s in self.stops(result)), result.stdout)
                path.unlink()

    def test_text_that_is_not_utf8_blocks(self):
        """A text file that is not valid UTF-8 cannot be scanned and blocks the export."""
        for label, data in [("latin-1", "Jané Roé café".encode("latin-1")),
                            ("cp1251", CYRILLIC_NAME.encode("cp1251")),
                            ("utf-16 with a BOM", "Jane Roe".encode("utf-16"))]:
            with self.subTest(encoding=label):
                self.put("notes.md", data)
                result = self.export()
                self.assertBlocked(result)
                self.assertTrue(any("not valid UTF-8" in s for s in self.stops(result)), result.stdout)

    def test_invalid_json_blocks(self):
        """A .json file that does not parse blocks the export (its escapes cannot be scanned)."""
        self.put("data.json", "{'a': 1}")
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("not valid JSON" in s for s in self.stops(result)), result.stdout)

    def test_json_unicode_escapes_are_decoded_before_the_check(self):
        """A term written with \\uXXXX escapes in a JSON file is found."""
        self.put("data.json", '{"a": "\\u004aane \\u0052oe", "b": "'
                 + json.dumps(CYRILLIC_NAME)[1:-1] + '"}')
        result = self.export()
        self.assertBlocked(result)
        terms = {term for where, term in self.leaks(result) if where == Z_DEMO + "data.json"}
        self.assertIn("Jane Roe", terms)
        self.assertIn(CYRILLIC_NAME, terms)

    def test_symlinked_file_blocks(self):
        """A symlink inside a skill (here to career/candidate.md) blocks the export."""
        self.symlink(self.career / "candidate.md", self.demo / "me.md")
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("symlink" in s and "career-demo/me.md" in s for s in self.stops(result)), result.stdout)

    def test_symlinked_folder_blocks(self):
        """A symlinked folder inside a skill blocks the export and is not followed."""
        self.symlink(self.career, self.demo / "data", is_dir=True)
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("symlink" in s and "career-demo/data" in s for s in self.stops(result)), result.stdout)

    def test_symlinked_skill_folder_blocks(self):
        """A skill folder that is itself a symlink blocks the export."""
        real = self.tmp / "elsewhere-skill"
        shutil.move(str(self.demo), str(real))
        self.symlink(real, self.demo, is_dir=True)
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("career-demo" in s and "symlink" in s for s in self.stops(result)), result.stdout)

    def test_skill_listed_but_missing_blocks(self):
        """A skill named in kit.json whose folder does not exist blocks the export."""
        self.write_kit(skills=["career-demo", "career-kit-share", "career-ghost"])
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("career-ghost" in s for s in self.stops(result)), result.stdout)

    def test_bad_skill_name_in_kit_json_blocks(self):
        """A kit.json entry that is not a plain skill folder name (a path, upper case) blocks the export."""
        for bad in ["../career", "Career-Demo", "career-demo/references"]:
            with self.subTest(skill=bad):
                self.write_kit(skills=["career-demo", "career-kit-share", bad])
                result = self.export()
                self.assertBlocked(result)
                self.assertTrue(any("is not a skill folder name" in s for s in self.stops(result)), result.stdout)

    def test_missing_root_file_blocks(self):
        """A root file named in kit.json that does not exist blocks the export."""
        (self.share / "assets" / "LICENSE.txt").unlink()
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("root file missing" in s for s in self.stops(result)), result.stdout)

    def test_binary_file_name_is_still_checked(self):
        """A listed binary file is not read, but a private term in its name blocks the export."""
        self.put(("assets", "jane-roe.ttf"), b"\x00\x01")
        self.write_kit(binary_files=["career-demo/assets/jane-roe.ttf"])
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "assets/jane-roe.ttf (file name)", "Jane Roe"), self.leaks(result))

    def test_text_file_listed_as_binary_is_still_scanned(self):
        """Listing a text file in binary_files does not exempt it from the scan."""
        self.put("notes.md", "Jane Roe\n")
        self.write_kit(binary_files=["career-demo/notes.md"])
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "Jane Roe"), self.leaks(result))

    def test_blocked_export_leaves_earlier_zip_folder_and_record_alone(self):
        """A blocked run changes nothing: the earlier zip, the exported folder and the read-through record stay."""
        folder = self.tmp / "checkout"
        self.assertExported(self.export("--to-dir", folder, "--mark-reviewed"))
        record = self.proj / "dist" / "last-export.json"
        before = (self.out.read_bytes(), tree(folder), record.read_bytes())
        self.put("SKILL.md", "# Demo skill\n\nBy Jane Roe.\n")
        self.put("new.md", "a new clean file\n")
        result = self.export("--to-dir", folder, "--mark-reviewed")
        self.assertBlocked(result, nothing_written=False)
        self.assertEqual((self.out.read_bytes(), tree(folder), record.read_bytes()), before)


# ---------------------------------------------------------------- career/ and the private terms

class Terms(KitCase):

    def test_no_career_folder_blocks_unless_allow_empty_terms(self):
        """With no private terms to check against the export is blocked; --allow-empty-terms lets it through."""
        shutil.rmtree(str(self.career))
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("no private terms found" in s for s in self.stops(result)), result.stdout)
        self.assertExported(self.export("--allow-empty-terms"))
        self.assertEqual(set(self.zip_names()), MINIMAL_ZIP)

    def test_career_with_only_candidate_md_blocks(self):
        """career/ set up halfway (no master-resume.json) blocks the export, also with --allow-empty-terms."""
        (self.career / "master-resume.json").unlink()
        for args in ([], ["--allow-empty-terms"]):
            result = self.export(*args)
            self.assertBlocked(result)
            self.assertTrue(any("master-resume.json is missing" in s for s in self.stops(result)), result.stdout)

    def test_career_with_only_master_resume_blocks(self):
        """career/ set up halfway (no candidate.md) blocks the export."""
        (self.career / "candidate.md").unlink()
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("candidate.md is missing" in s for s in self.stops(result)), result.stdout)

    def test_unreadable_master_resume_blocks(self):
        """A master-resume.json that is not valid JSON blocks the export."""
        (self.career / "master-resume.json").write_text("{oops", encoding="utf-8")
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("master-resume.json cannot be read" in s for s in self.stops(result)), result.stdout)

    def test_candidate_that_is_not_utf8_blocks(self):
        """A candidate.md that is not UTF-8 blocks the export."""
        (self.career / "candidate.md").write_bytes("- Name: Jané Roé\n".encode("latin-1"))
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("candidate.md is not UTF-8" in s for s in self.stops(result)), result.stdout)

    def test_candidate_without_export_check_terms_section_blocks(self):
        """candidate.md without the "Export check terms" section blocks the export."""
        self.write_career(candidate="## Identity\n- Name: Jane Roe\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertTrue(any("Export check terms" in s for s in self.stops(result)), result.stdout)

    def test_empty_export_check_terms_section_is_enough(self):
        """The section may be empty (the template's lone "-"): the export goes through."""
        self.write_career(candidate="## Identity\n- Name: Jane Roe\n\n## Export check terms\n-\n")
        self.assertExported(self.export())

    def test_show_terms_lists_every_documented_identifier(self):
        """Name, surname, e-mail, phone, profile URLs, employers, schools and the listed terms are all checked."""
        result = self.export("--show-terms")
        self.assertExported(result)
        terms = self.shown_terms(result)
        for term in ["Jane Roe", "Roe", "jane.roe@example.com", "jane.roe",
                     "linkedin.com/in/jane-roe-fake", "/in/jane-roe-fake",
                     "github.com/janeroe-fake", "/janeroe-fake", "janeroe-fake.dev",
                     "Contoso Ltd", "Contoso", "Northwind Traders (via Fabrikam)", "Northwind Traders", "Fabrikam",
                     "Proseware University", "Tailspin Aerospace", CYRILLIC_NAME]:
            with self.subTest(term=term):
                self.assertIn(term, terms)
        self.assertNotIn("Jane", terms)                       # a first name alone is not checked
        self.assertFalse([t for t in terms if "#" in t or "confidential" in t], terms)   # notes are cut off
        self.assertRegex(result.stdout, rf"private terms checked: {len(terms)} \+ [1-9]\d* phone pattern\(s\)")

    def test_name_suffix_is_dropped_and_middle_name_is_checked(self):
        """"Jane Quincy Roe, PhD" is checked as written, without the suffix, by surname and by a longer middle name."""
        self.write_career(name="Jane Quincy Roe, PhD")
        terms = self.shown_terms(self.export("--show-terms"))
        for term in ["Jane Quincy Roe, PhD", "Jane Quincy Roe", "Roe", "Quincy"]:
            with self.subTest(term=term):
                self.assertIn(term, terms)
        self.assertNotIn("PhD", terms)

    def test_company_is_also_checked_without_its_legal_form(self):
        """"Adatum, Inc." and "Litware GmbH" are also checked as "Adatum" and "Litware"."""
        jobs = [{"title": "Florist", "company": "Adatum, Inc."}, {"title": "Florist", "company": "Litware GmbH"}]
        self.write_career(experience=jobs)
        terms = self.shown_terms(self.export("--show-terms"))
        for term in ["Adatum, Inc.", "Adatum", "Litware GmbH", "Litware"]:
            with self.subTest(term=term):
                self.assertIn(term, terms)

    def test_export_check_term_is_also_checked_without_note_and_by_parts(self):
        """"Litware (NDA client)" and "Adatum, Wingtip" in the list also catch "Litware", "Adatum" and "Wingtip"."""
        self.write_career(candidate=CANDIDATE.replace(
            "- Tailspin Aerospace # confidential client",
            "- Litware (NDA client)\n- Adatum, Wingtip # two clients\n* `Quuxley`\n1. Zephyrine"))
        terms = self.shown_terms(self.export("--show-terms"))
        for term in ["Litware", "Adatum", "Wingtip", "Quuxley", "Zephyrine"]:
            with self.subTest(term=term):
                self.assertIn(term, terms)
        self.assertFalse([t for t in terms if "two clients" in t], terms)

    def test_terms_are_not_printed_without_show_terms(self):
        """Without --show-terms a clean run prints only how many terms were checked."""
        result = self.export()
        self.assertExported(result)
        self.assertIn("(--show-terms lists them)", result.stdout)
        for private in ("Jane Roe", "jane.roe", "Contoso", "Tailspin", CYRILLIC_NAME, "0100"):
            self.assertNotIn(private, result.stdout)

    def test_career_files_with_bom_and_crlf_give_the_same_terms(self):
        """candidate.md and master-resume.json saved with a BOM and CRLF line ends are read the same."""
        plain = self.shown_terms(self.export("--show-terms"))
        for name in ("candidate.md", "master-resume.json"):
            path = self.career / name
            path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        result = self.export("--show-terms")
        self.assertExported(result)
        self.assertEqual(self.shown_terms(result), plain)

    def test_reviewed_people_are_taken_from_the_reviews_folder(self):
        """Names of people reviewed with career-profile-review come from career/reviews/<date>_<first-last>/."""
        (self.career / "reviews" / "2026-01-05_john-stiles").mkdir(parents=True)
        self.put("plan.md", "The update plan for John Stiles.\n")
        self.put("other.md", "Mr Stiles asked for a resume.\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "plan.md", "john-stiles"), self.leaks(result))
        self.assertIn((Z_DEMO + "other.md", "stiles"), self.leaks(result))

    def test_extra_term_is_checked(self):
        """--extra-term adds a term for this run (repeatable)."""
        self.put("notes.md", "the Zyzzyva project\n")
        self.assertExported(self.export())
        result = self.export("--extra-term", "Quuxley", "--extra-term", "zyzzyva")
        self.assertEqual(result.returncode, 1)
        self.assertIn((Z_DEMO + "notes.md", "zyzzyva"), self.leaks(result))

    def test_spellings_that_are_still_caught(self):
        """Case, spacing, line breaks, hyphens, joined words, invisible characters and look-alikes do not hide a term."""
        variants = {
            "upper.md": ("JANE ROE", "Jane Roe"),
            "nbsp.md": ("Jane Roe", "Jane Roe"),
            "spaces.md": ("Jane   Roe", "Jane Roe"),
            "newline.md": ("Jane\nRoe", "Jane Roe"),
            "crlf.md": (b"Jane\r\nRoe", "Jane Roe"),
            "hyphen.md": ("jane-roe", "Jane Roe"),
            "underscore.md": ("jane_roe", "Jane Roe"),
            "joined.md": ("JaneRoe", "Jane Roe"),
            "zero-width.md": ("Ja​ne Ro​e", "Jane Roe"),
            "soft-hyphen.md": ("Jane Ro­e", "Jane Roe"),
            "fullwidth.md": ("Ｊａｎｅ Ｒｏｅ", "Jane Roe"),
            "accents.md": ("Jané Roé", "Jane Roe"),
            "lookalike.md": ("Jаnе Rое", "Jane Roe"),       # Cyrillic a, e, o
            "bold.md": ("**Jane** _Roe_", "Jane Roe"),
            "surname.md": ("Ms Roe said so", "Roe"),
            "email.md": ("write to JANE.ROE@EXAMPLE.COM", "jane.roe@example.com"),
            "email-wrapped.md": ("jane.roe@\nexample.com", "jane.roe@example.com"),
            "email-spelled.md": ("jane.roe [at] example [dot] com", "jane.roe"),
            "url.md": ("https://www.linkedin.com/in/jane-roe-fake/", "linkedin.com/in/jane-roe-fake"),
            "url-wrapped.md": ("linkedin.com/in/\njane-roe-fake", "linkedin.com/in/jane-roe-fake"),
            "handle.md": ("github: janeroe-fake", "/janeroe-fake"),
            "domain.md": ("JANEROE-FAKE.DEV", "janeroe-fake.dev"),
            "employer.md": ("worked at contoso", "Contoso"),
            "employer-suffix.md": ("CONTOSO LTD.", "Contoso Ltd"),
            "employer-wrapped.md": ("Northwind\nTraders", "Northwind Traders"),
            "employer-slug.md": ("northwind-traders-careers", "Northwind Traders"),
            "employer-joined.md": ("NorthwindTraders", "Northwind Traders"),
            "via.md": ("placed through Fabrikam", "Fabrikam"),
            "school.md": ("Proseware  University", "Proseware University"),
            "listed.md": ("the Tailspin-Aerospace account", "Tailspin Aerospace"),
            "cyrillic.md": (CYRILLIC_NAME.upper(), CYRILLIC_NAME),
            "cyrillic-nfd.md": (unicodedata.normalize("NFD", CYRILLIC_NAME), CYRILLIC_NAME),
            "phone.md": ("+1 555 0100", "phone number"),
            "phone-dashes.md": ("1-555-0100", "phone number"),
            "phone-brackets.md": ("+1 (555) 0100", "phone number"),
            "phone-dots.md": ("1.555.0100", "phone number"),
            "phone-tel.md": ("tel:+15550100", "phone number"),
        }
        for name, (text, _) in variants.items():
            self.put(name, text)
        result = self.export()
        self.assertBlocked(result)
        found = self.leaks(result)
        for name, (_, term) in variants.items():
            with self.subTest(file=name):
                self.assertIn((Z_DEMO + name, term), found)

    def test_first_name_alone_and_short_term_inside_a_word_are_not_hits(self):
        """Documented limits: a first name alone is not checked, and a short term must stand alone as a word."""
        self.put("first.md", "Jane said hello.\n")
        self.put("longer.md", "Roebuck and the heroes of Contosoland.\n")
        self.assertExported(self.export())

    def test_national_form_of_a_long_phone_number_is_caught(self):
        """A number given with its country code is also found in its national form ("+44 20..." as "020...")."""
        master = dict(MASTER, contact=[{"text": "+44 20 7946 0100"}])
        self.write_career(master=master)
        self.put("notes.md", "Call (020) 7946-0100 after six.\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "phone number"), self.leaks(result))


# ---------------------------------------------------------------- --allow

class Allow(KitCase):

    def test_allow_skips_one_term_and_prints_where_it_was_found(self):
        """--allow lets a confirmed false positive through and prints every place the term was found."""
        self.put("notes.md", "An example employer: Contoso.\n")
        self.put("more.md", "contoso again\n")
        self.assertBlocked(self.export())
        result = self.export("--allow", "Contoso")
        self.assertExported(result)
        self.assertIn("excluded from the check by --allow: Contoso", result.stdout)
        allowed = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("allowed")]
        self.assertEqual(len(allowed), 2, result.stdout)
        self.assertTrue(any(Z_DEMO + "notes.md" in line and "[Contoso]" in line for line in allowed))
        self.assertTrue(any(Z_DEMO + "more.md" in line for line in allowed))

    def test_allow_ignores_case(self):
        """--allow matches the term whatever its case."""
        self.put("notes.md", "An example employer: Contoso.\n")
        self.assertExported(self.export("--allow", "CONTOSO"))

    def test_allow_covers_only_that_term(self):
        """--allow "Contoso" does not allow the separate term "Contoso Ltd", nor any other term."""
        self.put("notes.md", "An example employer: Contoso Ltd.\n")
        result = self.export("--allow", "Contoso")
        self.assertBlocked(result)
        self.assertEqual({term for _, term in self.leaks(result)}, {"Contoso Ltd"})
        self.put("notes.md", "Jane Roe worked at Contoso.\n")
        result = self.export("--allow", "Contoso")
        self.assertBlocked(result)
        self.assertIn("Jane Roe", {term for _, term in self.leaks(result)})

    def test_allow_is_not_a_pattern_or_a_prefix(self):
        """--allow takes a whole term: a prefix or a wildcard allows nothing."""
        self.put("notes.md", "An example employer: Contoso.\n")
        for value in ("Conto", "Cont.*", "*"):
            with self.subTest(allow=value):
                self.assertBlocked(self.export("--allow", value))

    def test_allow_phone_turns_the_phone_check_off(self):
        """--allow phone disables the phone-number check (as --help says)."""
        self.put("notes.md", "Call +1 555 0100.\n")
        blocked = self.export()
        self.assertBlocked(blocked)
        self.assertIn((Z_DEMO + "notes.md", "phone number"), self.leaks(blocked))
        self.assertExported(self.export("--allow", "phone"))


# ---------------------------------------------------------------- --to-dir

class ToDir(KitCase):

    def setUp(self):
        super().setUp()
        self.folder = self.tmp / "checkout"

    def test_new_folder_gets_the_documented_layout_and_no_zip(self):
        """--to-dir into a new folder writes root files, .gitignore, skills and career/.gitkeep, and no zip."""
        result = self.run_kit("--to-dir", self.folder / "deeper")
        self.assertExported(result)
        self.assertEqual(set(tree(self.folder / "deeper")), MINIMAL_ZIP)
        self.assertFalse((self.proj / "dist").exists())
        self.assertRegex(result.stdout, r"(?m)^folder: .*deeper$")
        self.assertNotRegex(result.stdout, r"(?m)^zip: ")
        rules = (self.folder / "deeper" / ".gitignore").read_text(encoding="utf-8").splitlines()
        for rule in KIT_IGNORE_RULES:
            self.assertIn(rule, rules)

    def test_out_with_to_dir_gives_both(self):
        """--to-dir with --out writes the folder and a zip with the same files."""
        self.assertExported(self.export("--to-dir", self.folder))
        self.assertEqual(set(tree(self.folder)), set(self.zip_names()))

    def test_empty_folder_and_folder_with_only_git_are_accepted(self):
        """An empty folder, or one that holds only .git, is a valid target; .git is left alone."""
        self.folder.mkdir()
        self.assertExported(self.run_kit("--to-dir", self.folder))
        clone = self.tmp / "clone"
        (clone / ".git").mkdir(parents=True)
        (clone / ".git" / "HEAD").write_bytes(b"ref: refs/heads/main\n")      # as git writes it, on Windows too
        self.assertExported(self.run_kit("--to-dir", clone))
        files = tree(clone)
        self.assertEqual(set(files), MINIMAL_ZIP | {".git/HEAD"})
        self.assertEqual(files[".git/HEAD"], b"ref: refs/heads/main\n")

    def test_folder_with_other_files_is_refused_and_untouched(self):
        """A folder that is not empty and holds no copy of the kit is refused; nothing in it changes."""
        (self.folder / "Documents").mkdir(parents=True)
        (self.folder / "notes.txt").write_text("mine", encoding="utf-8")
        (self.folder / "README.md").write_text("my own readme", encoding="utf-8")
        before = tree(self.folder)
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertTrue(any("is not empty and holds no copy of the kit" in s for s in self.stops(result)))
        self.assertEqual(tree(self.folder), before)
        self.assertFalse((self.folder / ".claude").exists())

    def test_folder_with_other_skills_but_no_kit_is_refused(self):
        """A folder whose .claude/skills holds someone's skills but no career kit is refused."""
        (self.folder / ".claude" / "skills" / "my-skill").mkdir(parents=True)
        (self.folder / ".claude" / "skills" / "my-skill" / "SKILL.md").write_text("mine", encoding="utf-8")
        before = tree(self.folder)
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertTrue(any("does not hold a career kit" in s for s in self.stops(result)), result.stdout)
        self.assertEqual(tree(self.folder), before)

    def test_target_that_is_a_file_is_refused(self):
        """--to-dir pointing at a file is refused."""
        self.folder.write_text("x", encoding="utf-8")
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertTrue(any("is a file, not a folder" in s for s in self.stops(result)), result.stdout)

    def test_project_itself_and_its_parents_are_refused(self):
        """--to-dir must not be the project or a folder that contains it."""
        before = tree(self.proj)
        for target in (self.proj, ".", self.tmp):
            with self.subTest(target=str(target)):
                result = self.run_kit("--to-dir", target)
                self.assertBlocked(result)
                self.assertTrue(any("must not be the project itself or a folder that contains it" in s
                                    for s in self.stops(result)), result.stdout)
        self.assertEqual(tree(self.proj), before)

    def test_project_under_another_spelling_of_its_path_is_refused(self):
        """On a case-insensitive disk the project is recognised under a differently cased path."""
        other = self.proj.parent / self.proj.name.upper()
        if not other.exists():
            self.skipTest("this file system is case-sensitive")
        result = self.run_kit("--to-dir", other)
        self.assertBlocked(result)
        self.assertTrue(any("must not be the project itself" in s for s in self.stops(result)), result.stdout)

    def test_folders_inside_career_or_the_skills_are_refused(self):
        """--to-dir must not be career/, .claude/skills/ or anything inside them."""
        for target in (self.career, self.career / "kit", self.skills, self.skills / "export"):
            with self.subTest(target=target.relative_to(self.proj).as_posix()):
                result = self.run_kit("--to-dir", target)
                self.assertBlocked(result)
                self.assertTrue(any("must not be inside career/ or .claude/skills/" in s
                                    for s in self.stops(result)), result.stdout)
        self.assertFalse((self.career / "kit").exists())
        self.assertFalse((self.skills / "export").exists())

    def test_update_replaces_kit_files_and_leaves_everything_else(self):
        """An earlier copy is updated: kit skill folders are replaced; .git, other skills, career/ and other files stay."""
        self.put(("references", "old.md"), "will leave the kit\n")
        self.put("SKILL.md", "# Old skill\n", skill=self.skills / "career-old")
        self.write_kit(skills=["career-demo", "career-kit-share", "career-old"])
        self.assertExported(self.run_kit("--to-dir", self.folder))
        mine = {".git/config": b"[core]\n", "unrelated.txt": b"keep me",
                ".claude/skills/my-own-skill/SKILL.md": b"mine", "career/candidate.md": b"someone's data",
                ".claude/settings.local.json": b"{}"}
        for rel, data in mine.items():
            path = self.folder.joinpath(*rel.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.folder.joinpath(".claude", "skills", "career-demo", "by-hand.md").write_text("added by hand",
                                                                                         encoding="utf-8")
        # the kit moves on: one file and one skill are dropped, one file changes
        (self.demo / "references" / "old.md").unlink()
        shutil.rmtree(str(self.skills / "career-old"))
        self.write_kit()
        self.put("SKILL.md", "# Demo skill\n\nSecond edition.\n")
        (self.share / "assets" / "README.md").write_text("# Demo kit\n\nSecond edition.\n", encoding="utf-8")
        result = self.run_kit("--to-dir", self.folder)
        self.assertExported(result)
        files = tree(self.folder)
        self.assertEqual(set(files), MINIMAL_ZIP | set(mine))
        self.assertEqual(files["README.md"], (self.share / "assets" / "README.md").read_bytes())
        for rel, data in mine.items():
            self.assertEqual(files[rel], data, rel)
        self.assertEqual(files[Z_DEMO + "SKILL.md"], (self.demo / "SKILL.md").read_bytes())
        removed = next(line for line in result.stdout.splitlines() if line.startswith("removed from the folder"))
        for gone in (Z_DEMO + "references/old.md", Z_DEMO + "by-hand.md", Z_SKILLS + "career-old/SKILL.md"):
            self.assertIn(gone, removed)
        self.assertIn("other skills in the folder, left alone: my-own-skill", result.stdout)

    def test_gitignore_merge_keeps_user_rules_and_adds_kit_rules_once(self):
        """The kit's rules are added to an existing .gitignore; the user's lines stay; a rerun adds nothing."""
        self.assertExported(self.run_kit("--to-dir", self.folder))
        (self.folder / ".gitignore").write_text("# mine\nsecrets.env\ncareer/*\n", encoding="utf-8")
        self.assertExported(self.run_kit("--to-dir", self.folder))
        first = (self.folder / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertEqual(first[:3], ["# mine", "secrets.env", "career/*"])
        for rule in KIT_IGNORE_RULES:
            self.assertEqual(first.count(rule), 1, rule)
        self.assertExported(self.run_kit("--to-dir", self.folder))
        self.assertEqual((self.folder / ".gitignore").read_text(encoding="utf-8").splitlines(), first)

    def test_gitignore_with_crlf_keeps_its_rules(self):
        """A .gitignore with CRLF line ends is merged like any other: every user rule survives, none is doubled."""
        self.assertExported(self.run_kit("--to-dir", self.folder))
        (self.folder / ".gitignore").write_bytes(b"node_modules/\r\n*.log\r\n.venv/\r\n")
        self.assertExported(self.run_kit("--to-dir", self.folder))
        rules = (self.folder / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertEqual(rules[:3], ["node_modules/", "*.log", ".venv/"])
        for rule in KIT_IGNORE_RULES:
            self.assertEqual(rules.count(rule), 1, rule)

    def test_symlinked_skill_folder_in_the_target_is_refused(self):
        """A kit skill folder in the target that is a symlink is not followed or replaced."""
        self.assertExported(self.run_kit("--to-dir", self.folder))
        precious = self.tmp / "precious"
        precious.mkdir()
        (precious / "keep.txt").write_text("keep", encoding="utf-8")
        shutil.rmtree(str(self.folder / ".claude" / "skills" / "career-demo"))
        self.symlink(precious, self.folder / ".claude" / "skills" / "career-demo", is_dir=True)
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertTrue(any("is a symlink - not touching it" in s for s in self.stops(result)), result.stdout)
        self.assertEqual(tree(precious), {"keep.txt": b"keep"})

    def test_symlinked_root_file_in_the_target_is_refused(self):
        """A root file in the target that is a symlink is not written through."""
        self.assertExported(self.run_kit("--to-dir", self.folder))
        precious = self.tmp / "precious.txt"
        precious.write_text("keep", encoding="utf-8")
        (self.folder / "README.md").unlink()
        self.symlink(precious, self.folder / "README.md")
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertEqual(precious.read_text(encoding="utf-8"), "keep")

    def test_leak_blocks_before_the_folder_is_created(self):
        """A leak hit with --to-dir writes nothing: a new target folder is not even created."""
        self.put("notes.md", "Jane Roe\n")
        result = self.run_kit("--to-dir", self.folder)
        self.assertBlocked(result)
        self.assertFalse(self.folder.exists())


# ---------------------------------------------------------------- the read-through record

class ReadThrough(KitCase):

    def record(self):
        return self.proj / "dist" / "last-export.json"

    def test_first_run_says_every_file_is_new_and_records_nothing(self):
        """Before any read-through every file is reported as new; a run without --mark-reviewed records nothing."""
        for _ in range(2):
            result = self.export()
            self.assertExported(result)
            self.assertIn("no read-through recorded yet: every file is new", result.stdout)
            self.assertIn("after the read-through, rerun with --mark-reviewed", result.stdout)
            self.assertFalse(self.record().exists())

    def test_mark_reviewed_records_the_export(self):
        """--mark-reviewed stores the baseline in dist/last-export.json; the next run lists nothing as changed."""
        result = self.export("--mark-reviewed")
        self.assertExported(result)
        self.assertIn("recorded as read through", result.stdout)
        data = json.loads(self.record().read_text(encoding="utf-8"))
        self.assertEqual(data["kit"], "career-kit")
        self.assertEqual(data["version"], "9.9.9")
        self.assertEqual(set(data["files"]), MINIMAL_ZIP - {".gitignore", "career/.gitkeep"})
        self.assertEqual(self.changed(self.export()), set())

    def test_only_changed_and_new_files_are_listed(self):
        """After a read-through, a run lists the files that changed or were added, and those that left the kit."""
        self.put("gone.md", "will be removed\n")
        self.assertExported(self.export("--mark-reviewed"))
        self.put("SKILL.md", "# Demo skill\n\nChanged.\n")
        self.put("added.md", "added\n")
        (self.demo / "gone.md").unlink()
        result = self.export()
        self.assertExported(result)
        self.assertEqual(self.changed(result), {Z_DEMO + "SKILL.md", Z_DEMO + "added.md"})
        self.assertIn("no longer in the kit: " + Z_DEMO + "gone.md", result.stdout)

    def test_baseline_moves_only_with_the_flag(self):
        """Runs without --mark-reviewed keep listing a changed file; a run with the flag clears the list."""
        self.assertExported(self.export("--mark-reviewed"))
        before = self.record().read_bytes()
        self.put("SKILL.md", "# Demo skill\n\nChanged.\n")
        for _ in range(2):
            self.assertEqual(self.changed(self.export()), {Z_DEMO + "SKILL.md"})
            self.assertEqual(self.record().read_bytes(), before)
        self.assertEqual(self.changed(self.export("--mark-reviewed")), {Z_DEMO + "SKILL.md"})
        self.assertEqual(self.changed(self.export()), set())

    def test_blocked_run_with_the_flag_records_nothing(self):
        """A blocked export run with --mark-reviewed does not record or move the baseline."""
        self.put("notes.md", "Jane Roe\n")
        self.assertBlocked(self.export("--mark-reviewed"))
        self.assertFalse(self.record().exists())
        (self.demo / "notes.md").unlink()
        self.assertExported(self.export("--mark-reviewed"))
        before = self.record().read_bytes()
        self.put("notes.md", "Jane Roe\n")
        self.assertBlocked(self.export("--mark-reviewed"), nothing_written=False)
        self.assertEqual(self.record().read_bytes(), before)

    def test_record_stays_in_the_project_with_to_dir(self):
        """With --to-dir the read-through record is kept in the project's dist/, not in the exported folder."""
        folder = self.tmp / "checkout"
        self.assertExported(self.run_kit("--to-dir", folder, "--mark-reviewed"))
        self.assertTrue(self.record().is_file())
        self.assertFalse((folder / "dist").exists())

    def test_damaged_record_counts_as_no_read_through(self):
        """A record that cannot be parsed is treated as "no read-through yet", not as a clean one."""
        self.record().parent.mkdir()
        self.record().write_bytes(b"\xff\xfe not json")
        result = self.export()
        self.assertExported(result)
        self.assertIn("no read-through recorded yet", result.stdout)


# ---------------------------------------------------------------- found in review, fixed

class Regressions(KitCase):
    """What a review found missing in the leak check; each test states the fixed behaviour."""

    # Until 2.11.0: check() scans the raw text, and the JSON re-check dumps the parsed data again,
    # which writes a line break back as the two characters "\n". The "n" then sticks to the
    # next word, so a short term (under 8 letters, matched as a whole word) at the start of a
    # line in a JSON string is not found - nor is a two-word term broken by "\n".
    def test_term_after_an_escaped_line_break_in_json_is_found(self):
        """A private term in a JSON string is found when an escaped line break stands right before it."""
        self.put("plan.json", json.dumps({"text": "Employer:\nContoso\nFlorist"}))
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with 'Contoso' after \\n in a JSON string")

    # Until 2.11.0: text is never URL-decoded (nor HTML-unescaped), so "%20" between the words of a
    # term - the normal form of a copied search URL - hides it ("20Publishing" is one word).
    def test_percent_encoded_term_is_found(self):
        """A private term inside a URL is found when its space is written as %20."""
        self.put("notes.md", "https://www.linkedin.com/search/results/all/?keywords=Northwind%20Traders\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with 'Northwind%20Traders' in a URL")

    # Until 2.11.0: a profile URL with "@" in its path (medium.com/@name, youtube.com/@name,
    # mastodon) is skipped by the '"@" in token' test, and HANDLE refuses an "@" after "/",
    # so nothing of it becomes a term - in candidate.md "Profiles" and in the resume contacts.
    def test_profile_url_with_at_sign_gives_a_term(self):
        """A profile URL such as medium.com/@handle is a private term like any other profile URL."""
        self.write_career(candidate=CANDIDATE.replace(
            "github.com/janeroe-fake, https://janeroe-fake.dev", "https://medium.com/@bloomwright77"))
        result = self.export("--show-terms")
        self.assertTrue([t for t in self.shown_terms(result) if "bloomwright77" in t],
                        "no term was made from https://medium.com/@bloomwright77")

    # Until 2.11.0: the Profiles tokens are stripped of "()<>." only, so a URL in backticks, quotes,
    # bold or a Markdown link fails URLISH.fullmatch and is dropped without a word.
    def test_profile_url_in_backticks_gives_a_term(self):
        """A profile URL written in backticks in candidate.md is still collected."""
        self.write_career(candidate=CANDIDATE.replace(
            "github.com/janeroe-fake, https://janeroe-fake.dev", "`https://github.com/bloomwright77`"))
        result = self.export("--show-terms")
        self.assertTrue([t for t in self.shown_terms(result) if "bloomwright77" in t],
                        "no term was made from `https://github.com/bloomwright77`")

    # Until 2.11.0: for linkedin.com/in/<slug> the terms are the whole URL and "/in/<slug>", so the
    # word "in" must stand before the slug. The slug on its own - the owner's handle - passes
    # (a GitHub handle, by contrast, is caught alone).
    def test_linkedin_slug_alone_is_checked(self):
        """The LinkedIn handle is found without "linkedin.com/in/" in front of it."""
        slug_career = json.loads(json.dumps(MASTER).replace("jane-roe-fake", "bloomwright-77"))
        self.write_career(candidate=CANDIDATE.replace("jane-roe-fake", "bloomwright-77"), master=slug_career)
        self.put("notes.md", "Find me as bloomwright-77 on every site.\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the LinkedIn slug in a file")

    # Until 2.11.0: contact_terms() keeps "?query" and "#fragment" in both terms it makes from a
    # resume link, so a link such as "github.com/<name>?tab=repositories" or a LinkedIn share
    # link ("...?utm_source=share") only matches together with that tail: the plain profile
    # URL passes. (The Profiles parser cuts the query off for its short form.)
    def test_contact_link_with_a_query_matches_the_plain_url(self):
        """A profile link in the resume contacts is checked without its ?query or #fragment."""
        contact = [{"text": "GitHub", "link": "https://github.com/bloomwright77?tab=repositories"}]
        self.write_career(master=dict(MASTER, contact=contact))
        self.put("notes.md", "Code samples: github.com/bloomwright77\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the owner's GitHub URL in a file")

    # Until 2.11.0: only the Profiles section of candidate.md is read for e-mails. The address in
    # "Applications: Send e-mails from" (a field of the kit's own template) is not a term
    # unless the resume happens to carry the same address.
    def test_send_from_address_is_a_term(self):
        """The owner's e-mail address in candidate.md (Applications: send from) is checked."""
        self.write_career(candidate=CANDIDATE.replace("account): jane.roe@example.com",
                                                      "account): bloom.jobs@example.org"))
        self.put("notes.md", "Replies go to bloom.jobs@example.org\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the send-from address in a file")

    def test_an_address_with_an_ampersand_or_in_quotes_is_a_whole_term(self):
        """The end of it alone is nobody's address, and a quote in front of it would let the address itself pass."""
        module = load(SCRIPT, "kit_export_addresses")
        self.assertEqual(module.mail_terms("'jane&bloomwright@example.org'"), {"jane&bloomwright@example.org", "jane&bloomwright"})
        self.assertEqual(module.mail_terms("Mail: bloom.jobs@example.org,"), {"bloom.jobs@example.org", "bloom.jobs"})

    def test_a_contact_that_is_written_in_another_way_is_a_term_too(self):
        """The dash of a word processor in the telephone number, a messenger's link, a profile behind a label, a second address: such a kit
        could be exported, and the report said nothing."""
        for contact, line in (({"text": "+47 555\u201301\u2013234"}, "Call +47 555 01 234."), ({"text": "+47 555 01 234"}, "Call 555\u201301\u2013234 at home."),
                              ({"text": "+47\u2011555\u201101\u2011234"}, "Call 0047-555-01-234."), ({"text": "WhatsApp", "link": "https://wa.me/4755501234"}, "Call +47 555 01 234."),
                              ({"text": "Phone", "link": "TEL:+4755501234"}, "Call 555 01 234."), ({"text": "SMS", "link": "sms:+47 555 01 234"}, "Call +47 555 01 234."),
                              ({"text": "LinkedIn: linkedin.com/in/jane-bloomwright"}, "See linkedin.com/in/jane-bloomwright"),
                              ({"text": "Site: bloomwright.example"}, "See www.bloomwright.example"),
                              ({"text": "Telegram", "link": "tg://resolve?domain=jane_bloomwright"}, "Write to @jane_bloomwright"),
                              ({"text": "jane.bloomwright@example.org&bloom.jobs@example.org"}, "Write to bloom.jobs@example.org"),
                              ({"text": "jane.o\u2019bloom@example.org"}, "Write to jane.o'bloom@example.org")):
            with self.subTest(contact=contact, line=line):
                self.write_career(master=dict(MASTER, contact=[contact]))
                self.put("notes.md", line + "\n")
                self.assertEqual(self.export().returncode, 1)
        self.write_career(master=dict(MASTER, contact=[{"text": "Vue.js, Node.js"}]))         # no address
        self.put("notes.md", "Node.js and 4755501 lines\n")
        self.assertExported(self.export())

    # Until 2.11.0: contact_terms() drops the whole contact line from the phone search when it holds
    # an "@" (plain = "" if "@" in text), so "+1 555 0100 (Telegram @handle)" gives no phone.
    def test_phone_on_a_line_with_a_handle_is_collected(self):
        """A phone number is checked also when its contact line names a messenger handle."""
        self.write_career(master=dict(MASTER, contact=[{"text": "+1 555 0100 (Telegram @bloomwright77)"}]))
        self.put("notes.md", "Call +1 555 0100.\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the owner's phone number in a file")

    # Until 2.11.0: the national form is taken as the last 9 digits. Where the national number is
    # shorter (8 digits in Denmark, Norway, Singapore; 7 in Iceland) those 9 digits still
    # hold part of the country code, so the number written without it is not found.
    def test_national_form_of_a_short_number_is_caught(self):
        """A number given as "+45 01 23 45 67" is also found written without the country code."""
        self.write_career(master=dict(MASTER, contact=[{"text": "+45 01 23 45 67"}]))
        self.put("notes.md", "Call 01 23 45 67 after six.\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the national form of the phone number")

    # Until 2.11.0: company_terms() strips a legal form only from the END of the name and only from
    # a short list. A form in front (the usual place for the listed Cyrillic one, or
    # "LLC Contoso") or an unlisted one ("Contoso Sp. z o.o.", "Contoso LLP", "Contoso s.r.o.")
    # leaves a single term that needs the legal form too: the bare company name passes.
    def test_legal_form_in_front_of_the_company_name_is_dropped(self):
        """An employer written with its legal form first is also checked by its bare name."""
        company = "ТОВ Контосо"
        self.write_career(master=dict(MASTER, experience=[{"title": "Florist", "company": company}]))
        self.put("notes.md", "Працювала в "
                             "Контосо.\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the employer's bare name in a file")

    # Until 2.11.0 (the last check of the fixes): "/" split an employer's name also between two digits,
    # so "24/7 Adatum Support Ltd" made "24" a term and blocked the export on every "24 hours"; and a
    # name that ends in a number was checked only whole, without a word that the brand is not checked.
    def test_numbers_in_an_employer_name(self):
        """'24/7 ...' blocks nothing on '24'; 'Proseware 365' is named as checked only with its number."""
        self.write_career(master=dict(MASTER, experience=[{"title": "Florist", "company": "24/7 Adatum Support Ltd"},
                                                          {"title": "Florist", "company": "Proseware 365"}]))
        self.put("notes.md", "A yes counts for 24 hours, then for 7 more days.\n")
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stdout)
        note = [line for line in result.stdout.splitlines() if line.startswith("not checked on its own")]
        self.assertEqual(len(note), 1, result.stdout)
        self.assertTrue(note[0].endswith(": Proseware"), note)
        self.put("notes.md", "Worked at 24/7 Adatum Support.\n")
        self.assertEqual(self.export().returncode, 1, "exported with the employer's name")
        self.write_career(master=dict(MASTER, experience=[{"title": "Florist", "company": "Proseware 365"},
                                                          {"title": "Florist", "company": "Proseware Inc."}]))
        self.put("notes.md", "Nothing personal.\n")
        result = self.export()
        self.assertNotIn("not checked on its own", result.stdout, "the brand is a term of the other job")

    # Until 2.11.0 (the last check of the fixes, also so in 2.10.0): a line under "Export check terms" was split
    # at every comma, so "- Fabrikam, 7,300" made "300" a term and blocked every "300 days".
    def test_a_comma_inside_a_number_does_not_split_an_export_term(self):
        """'- Fabrikam, 7,300' checks 'Fabrikam' and '7,300', never '300' alone."""
        self.write_career(candidate=CANDIDATE.replace("- Tailspin Aerospace # confidential client", "- Fabrikam, 7,300"))
        self.put("notes.md", "A team of 7 for 300 days.\n")
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.put("notes.md", "Revenue grew to 7,300 a month.\n")
        self.assertEqual(self.export().returncode, 1, "exported with the private number")
        self.put("notes.md", "Worked at Fabrikam.\n")
        self.assertEqual(self.export().returncode, 1, "exported with the private name")

    # Until 2.11.0: the "Export check terms" section is cut at the next heading of level 1-3, so a
    # "### Clients" sub-heading inside the "##" section ends it: every term below is dropped
    # and the run still reports success.
    def test_sub_heading_stays_inside_the_export_check_terms_section(self):
        """Terms listed under a sub-heading of "## Export check terms" are still checked."""
        self.write_career(candidate=CANDIDATE.replace("- Tailspin Aerospace # confidential client",
                                                      "### Clients\n- Tailspin Aerospace # confidential client"))
        result = self.export("--show-terms")
        self.assertIn("Tailspin Aerospace", self.shown_terms(result))

    # Until 2.11.0: only bullet lines are read; a term on a plain line (or in a table) under the
    # heading is ignored without any notice, although the section exists to fail closed.
    def test_plain_line_under_export_check_terms_is_reported(self):
        """A line under "Export check terms" that is not a bullet is either checked or reported."""
        self.write_career(candidate=CANDIDATE.replace("- Tailspin Aerospace # confidential client",
                                                      "Tailspin Aerospace"))
        result = self.export("--show-terms")
        self.assertTrue("Tailspin Aerospace" in self.shown_terms(result) or result.returncode == 1,
                        "the line was neither used as a term nor reported")

    # Until 2.11.0: terms shorter than 2 characters are dropped without notice (a one-letter company,
    # a one-character CJK surname); the count of checked terms simply does not include them.
    def test_one_character_term_is_reported(self):
        """A term that is too short to check is reported, not silently left out."""
        with_term = self.export("--show-terms", "--extra-term", "李")
        self.assertTrue("李" in self.shown_terms(with_term) or with_term.returncode == 1
                        or "李" in with_term.stdout, "the term vanished without a word")

    # Until 2.11.0: only reviews/*_* folders are read. A review folder named without the underscore
    # ("2026-01-05-john-stiles", "john-stiles") gives no term and no warning.
    def test_review_folder_without_underscore_is_checked(self):
        """A folder in career/reviews/ that does not fit <date>_<first-last> is checked or reported."""
        (self.career / "reviews" / "2026-01-05-john-stiles").mkdir(parents=True)
        self.put("plan.md", "The update plan for John Stiles.\n")
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported with the reviewed person's name in a file")

    # Until 2.11.0: UTF-16 text without a BOM is "valid UTF-8" (every other byte is NUL), so it is
    # shipped; the NULs sit between the letters and no term can match.
    def test_utf16_without_bom_blocks(self):
        """A text file that is not really UTF-8 (UTF-16 without a BOM) blocks the export."""
        self.put("notes.md", "Written by Jane Roe.".encode("utf-16-le"))
        result = self.export()
        self.assertEqual(result.returncode, 1, "exported a UTF-16 file that holds the owner's name")

    # Until 2.11.0: --allow phone switches the phone check off for every file, but the "allowed"
    # report is built from the text terms only - it never says where a phone number was found,
    # which SKILL.md relies on ("the script prints where the term was found").
    def test_allow_phone_says_where(self):
        """With --allow phone the script prints the files in which a phone number was let through."""
        self.put("notes.md", "Call +1 555 0100.\n")
        result = self.export("--allow", "phone")
        allowed = [line for line in result.stdout.splitlines() if line.strip().startswith("allowed")]
        self.assertTrue(any("notes.md" in line for line in allowed), "no 'allowed' line names notes.md")

    # Until 2.11.0: write_dir() removes dropped skills and dropped files inside skills, but a root
    # file that left kit.json "root_files" stays in the folder for good and is not mentioned.
    def test_dropped_root_file_is_removed_from_the_folder(self):
        """A root file that is no longer part of the kit is removed from the exported folder (or reported)."""
        folder = self.tmp / "checkout"
        (self.share / "assets" / "NOTES.md").write_text("old notes\n", encoding="utf-8")
        self.write_kit(root_files=dict(KIT_ROOT_FILES, **{"NOTES.md": "career-kit-share/assets/NOTES.md"}))
        self.assertExported(self.run_kit("--to-dir", folder))
        self.assertTrue((folder / "NOTES.md").is_file())
        (self.share / "assets" / "NOTES.md").unlink()
        self.write_kit()
        result = self.run_kit("--to-dir", folder)
        self.assertExported(result)
        removed = [line.split(": ", 1)[1].split(", ") for line in result.stdout.splitlines()
                   if line.startswith("removed from the folder")]
        self.assertTrue(not (folder / "NOTES.md").exists() or "NOTES.md" in sum(removed, []),
                        "NOTES.md is still at the root of the folder and the report does not list it")

    # Until 2.11.0: the target's .gitignore is read (as UTF-8) at the very end of write_dir(). One
    # that is not UTF-8 - PowerShell's "echo x > .gitignore" writes UTF-16 - raises after the
    # kit's skill folders were already deleted and copied again: a traceback, exit 1, a
    # half-updated folder and no kit rules in .gitignore.
    def test_unreadable_gitignore_is_refused_before_any_change(self):
        """A target that cannot be updated completely is refused before anything in it is changed."""
        folder = self.tmp / "checkout"
        self.assertExported(self.run_kit("--to-dir", folder))
        (folder / ".gitignore").write_bytes("node_modules/\r\n".encode("utf-16"))
        self.put("SKILL.md", "# Demo skill\n\nSecond edition.\n")
        before = tree(folder)
        result = self.run_kit("--to-dir", folder)
        self.assertNotIn("Traceback", result.stderr)
        if result.returncode:
            self.assertEqual(tree(folder), before)

    # Until 2.11.0: kit.json is read with kit["name"] / kit["version"] only when the report is
    # printed - after the zip and the folder were written. A kit.json without "version"
    # ends in a KeyError traceback and exit 1 with the export already on disk.
    def test_kit_json_without_version_is_refused_before_writing(self):
        """A kit.json that cannot be used is reported before anything is written."""
        self.write_kit(version=None)
        result = self.export()
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(result.returncode and self.out.exists(), "exit 1, but the zip was written")


class MoreIdentifiers(KitCase):
    """Identifiers that the owner's files give only indirectly."""

    def test_handle_from_a_repository_link_is_checked(self):
        """A repository link among the profiles makes its owner's handle a private term."""
        self.write_career(candidate=CANDIDATE.replace(
            "github.com/janeroe-fake, https://janeroe-fake.dev", "https://github.com/bloomwright77/garden-kit"))
        self.put("notes.md", "More of my work: github.com/bloomwright77/herbarium\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "/bloomwright77"), self.leaks(result))

    def test_short_number_without_its_country_code_is_caught(self):
        """"+1 555 0100" is also found as "555-0100", as one phone-like run of digits."""
        self.put("notes.md", "Office: 555-0100, mornings.\n")
        result = self.export()
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "phone number"), self.leaks(result))

    def test_a_number_is_read_only_from_a_link_that_calls(self):
        """A date in the address of a talk or the ID of a profile stopped the export as a "phone number", and "tel:+47%20555..." was not read."""
        for link, line, found in (("tel:%2B47%20555%2001%20234", "Call +47 555 01 234.", True), ("https://wa.me/4755501234", "Call +47 555 01 234.", True),
                                  ("tel:4755501234", "Call +47 555 01 234.", True), ("sms:4755501234", "Call +47 555 01 234.", True), ("wa.me/4755501234?text=Hi: there", "Call +47 555 01 234.", True),
                                  ("https://viber.clicks.example/4755501234", "Call +47 555 01 234.", False),
                                  ("wa.me/4755501234", "Call +47 555 01 234.", True), ("https://janebloomq.example/talks/2026-12-25-keynote", "Released 2026-12-25.", False),
                                  ("https://www.linkedin.com/in/jane-bloomqwright-12345678", "A sample number: 1234567890", False)):
            with self.subTest(link=link):
                self.setUp()
                self.write_career(contact=[{"text": "Springfield (UTC+0)"}, {"text": "Link", "link": link}])
                self.put("notes.md", line + "\n")
                result = self.export()
                self.assertEqual((Z_DEMO + "notes.md", "phone number") in self.leaks(result) if result.returncode else False, found)

    def test_digits_that_only_add_up_to_a_short_number_are_not_a_hit(self):
        """A short national form is matched as one run, not across separate numbers in a file."""
        self.put("notes.md", "Room 555, extension 0100; 55 kg; step 5 of 01, 00 left.\n")
        self.assertExported(self.export())

    def test_one_character_name_in_a_script_without_spaces_is_checked(self):
        """A one-character surname in Chinese is a term, and it is found inside a full name."""
        self.put("notes.md", "联系人：李明\n")
        result = self.export("--extra-term", "李")
        self.assertBlocked(result)
        self.assertIn((Z_DEMO + "notes.md", "李"), self.leaks(result))

    def test_file_names_in_the_profiles_are_not_taken_for_domains(self):
        """A note such as "(see profiles/board/changelog.md)" under Profiles makes no term of the file
        name, so the kit's own file names do not block the export."""
        self.write_career(candidate=CANDIDATE.replace(
            "- Indeed:", "- Indeed: rewritten (see career/profiles/indeed/changelog.md, notes.md)"))
        self.put("notes.md", "Each change goes into changelog.md and notes.md.\n")
        result = self.export("--show-terms")
        self.assertExported(result)
        self.assertFalse([t for t in self.shown_terms(result) if t.endswith(".md")])

    def test_skill_folder_that_is_not_in_kit_json_is_named(self):
        """A skill next to the kit's own is left out and the report says so, so that a new
        skill that was not added to kit.json does not go missing unnoticed."""
        extra = self.skills / "career-extra"
        extra.mkdir()
        (extra / "SKILL.md").write_text("# Extra\n", encoding="utf-8")
        result = self.export()
        self.assertExported(result)
        self.assertIn("not in kit.json, not shipped: career-extra", result.stdout)
        self.assertFalse([n for n in self.zip_names() if "career-extra" in n])


# ---------------------------------------------------------------- the kit as shipped

class RealKit(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kit-export-real-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.kit = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))

    def test_kit_json_names_existing_skills_and_root_files(self):
        """Every skill in kit.json is a folder with a SKILL.md, and every root file source exists."""
        for skill in self.kit["skills"]:
            with self.subTest(skill=skill):
                self.assertTrue((SKILLS / skill / "SKILL.md").is_file())
        self.assertIn("career-kit-share", self.kit["skills"])
        for dest, src in self.kit["root_files"].items():
            with self.subTest(root_file=dest):
                self.assertTrue(SKILLS.joinpath(*src.split("/")).is_file())
        self.assertLessEqual({"README.md", "CLAUDE.md", "LICENSE"}, set(self.kit["root_files"]))

    def test_real_kit_exports_with_the_layout_the_readme_describes(self):
        """The kit as shipped passes its own export: all listed skills, root files, .gitignore, career/.gitkeep."""
        proj = self.tmp / "proj"
        ignore = shutil.ignore_patterns("__pycache__", ".DS_Store", "*.pyc")
        for skill in self.kit["skills"]:
            shutil.copytree(str(SKILLS / skill), str(proj / ".claude" / "skills" / skill), ignore=ignore)
        out = self.tmp / "kit.zip"
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--allow-empty-terms", "--out", str(out)],
                                cwd=str(proj), text=True, encoding="utf-8", capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"kit: {self.kit['name']} v{self.kit['version']}", result.stdout)
        with zipfile.ZipFile(str(out)) as z:
            names = set(z.namelist())
        for name in ["README.md", "CLAUDE.md", "LICENSE", ".gitignore", "career/.gitkeep"]:
            self.assertIn(name, names)
        entry = self.kit.get("entry_points")
        for skill in self.kit["skills"]:
            self.assertIn(Z_SKILLS + skill + "/SKILL.md", names)
            if entry:
                self.assertIn(f"{entry}/{skill}/SKILL.md", names)
        allowed_roots = set(self.kit["root_files"]) | {".gitignore", "career/.gitkeep"}
        for name in names:
            in_entry = bool(entry) and name.startswith(entry + "/")
            self.assertTrue(name in allowed_roots or name.startswith(Z_SKILLS) or in_entry, name)
            self.assertIn(name.split("/")[2] if name.startswith(Z_SKILLS) or in_entry else "career-kit-share",
                          self.kit["skills"])


if __name__ == "__main__":
    unittest.main()

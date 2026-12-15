"""The kit's files agree with each other: the manifest, the skills, and what the
documentation says about files, scripts and their options."""
import json
import re
import subprocess
import sys
import unittest

from _kit import SKILLS, child_env

KIT_JSON = SKILLS / "career-kit-share" / "kit.json"
KIT = json.loads(KIT_JSON.read_text(encoding="utf-8"))
ASSETS = SKILLS / "career-kit-share" / "assets"
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".yaml", ".yml", ".swift"}


def skill_files(*suffixes):
    """Every file of the listed skills with one of the suffixes, without caches."""
    for name in KIT["skills"]:
        for path in sorted((SKILLS / name).rglob("*")):
            if path.is_file() and path.suffix.lower() in suffixes and "__pycache__" not in path.parts:
                yield path


def front_matter(path):
    """(fields, number of lines) of a SKILL.md; fields are the one-line `key: value` pairs."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return None, len(lines)
    end = lines.index("---", 1)
    fields = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if sep and re.fullmatch(r"[a-z][a-z-]*", key):
            fields[key] = value.strip().strip('"')
    return fields, len(lines)


def code_runs(text):
    """The pieces of a Markdown text that are code: fenced lines and `inline spans`."""
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            yield line
        else:
            yield from re.findall(r"`([^`]+)`", line)


def script_options(path):
    """The --options a script accepts, read from its own --help (and its subcommands')."""
    def helped(*args):
        run = subprocess.run([sys.executable, "-B", str(path), *args, "--help"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", env=child_env(), timeout=120)
        return run.stdout if run.returncode == 0 else None

    top = helped()
    if top is None:
        return None                               # a package the script needs is not installed
    texts = [top]
    choices = re.search(r"\{([a-z0-9,_-]+)\}", top)
    for name in (choices.group(1).split(",") if choices else []):
        texts.append(helped(name) or "")
    return set(re.findall(r"(?<![\w-])--[a-z][a-z0-9-]*", "\n".join(texts)))


class Manifest(unittest.TestCase):
    def test_every_listed_skill_is_a_folder_with_skill_md(self):
        """kit.json lists only skills that exist, each once."""
        self.assertEqual(len(KIT["skills"]), len(set(KIT["skills"])))
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                self.assertTrue((SKILLS / name / "SKILL.md").is_file())

    def test_version_looks_like_a_version(self):
        """kit.json carries a three-part version, which the export prints and the changelog names."""
        self.assertRegex(KIT["version"], r"^\d+\.\d+\.\d+$")

    def test_root_files_exist(self):
        """Every file the export puts at the kit's root has its source in the kit."""
        for dest, src in KIT["root_files"].items():
            with self.subTest(root_file=dest):
                self.assertTrue((SKILLS / src).is_file(), src)

    def test_root_copies_match_the_assets(self):
        """A root file that exists next to the kit (README.md, CHANGELOG.md, ...) is byte-identical to its
        source under career-kit-share/assets: the two are kept in step by hand between exports."""
        root = SKILLS.parents[1]
        for dest, src in KIT["root_files"].items():
            if (root / dest).is_file() and (SKILLS / src).is_file():
                with self.subTest(root_file=dest):
                    self.assertEqual((root / dest).read_bytes(), (SKILLS / src).read_bytes())

    def test_line_ends_are_kept_as_lf_on_every_system(self):
        """The kit ships a .gitattributes that keeps LF line ends, so a Windows checkout passes the
        no-carriage-return test below (git on Windows converts to CRLF by default)."""
        source = KIT["root_files"].get(".gitattributes")
        self.assertIsNotNone(source, "kit.json root_files has no .gitattributes")
        lines = [line.split() for line in (SKILLS / source).read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")]
        self.assertIn(["*", "text=auto", "eol=lf"], lines)

    def test_readme_names_every_skill(self):
        """The README table presents every skill of the kit."""
        readme = (ASSETS / "README.md").read_text(encoding="utf-8")
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                self.assertIn(f"`{name}`", readme)

    def test_changelog_starts_with_the_kit_version(self):
        """The newest entry of the changelog is the version in kit.json."""
        changelog = ASSETS / "CHANGELOG.md"
        if not changelog.is_file():
            self.skipTest("no changelog in this copy")
        first = re.search(r"^## \[?(\d+\.\d+\.\d+)", changelog.read_text(encoding="utf-8"), re.M)
        self.assertIsNotNone(first)
        self.assertEqual(first.group(1), KIT["version"])


class Skills(unittest.TestCase):
    def test_front_matter_follows_the_skills_format(self):
        """name equals the folder; the description fits the 1,024 characters the skills
        format allows and has no angle-bracket tags; SKILL.md stays within 500 lines."""
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                fields, lines = front_matter(SKILLS / name / "SKILL.md")
                self.assertIsNotNone(fields, "SKILL.md must start with a --- front matter block")
                self.assertEqual(fields.get("name"), name)
                self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertLessEqual(len(name), 64)
                description = fields.get("description", "")
                self.assertTrue(description)
                self.assertLessEqual(len(description), 1024)
                self.assertNotRegex(description, r"<[A-Za-z/][^>]*>")
                self.assertLessEqual(lines, 500)

    def test_text_files_are_utf8_without_bom_or_carriage_returns(self):
        """Kit files are plain UTF-8 with LF line ends, so the export and every platform read them alike."""
        for path in skill_files(*TEXT_SUFFIXES):
            with self.subTest(file=path.relative_to(SKILLS).as_posix()):
                data = path.read_bytes()
                data.decode("utf-8")
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "byte-order mark")
                self.assertNotIn(b"\r", data)

    def test_json_files_parse(self):
        """Templates, examples and the manifest are valid JSON."""
        for path in skill_files(".json"):
            with self.subTest(file=path.relative_to(SKILLS).as_posix()):
                json.loads(path.read_text(encoding="utf-8"))

    def test_scripts_compile_with_this_python(self):
        """Every script parses with the interpreter that runs the tests (the kit promises 3.10+)."""
        for path in skill_files(".py"):
            with self.subTest(file=path.relative_to(SKILLS).as_posix()):
                compile(path.read_text(encoding="utf-8"), str(path), "exec")


class Documentation(unittest.TestCase):
    def test_paths_into_the_skills_folder_exist(self):
        """A `.claude/skills/<skill>/<file>` path named in any document is a real file or folder."""
        pattern = re.compile(r"\.claude/skills/([a-z0-9-]+)/([A-Za-z0-9_./-]+)")
        for path in skill_files(".md"):
            for skill, rest in pattern.findall(path.read_text(encoding="utf-8")):
                rest = rest.rstrip("./")
                with self.subTest(file=path.relative_to(SKILLS).as_posix(), names=f"{skill}/{rest}"):
                    self.assertTrue((SKILLS / skill / rest).exists())

    def test_relative_references_exist(self):
        """`references/x.md`, `assets/x` and `scripts/x` named in a skill's documents exist in that skill."""
        pattern = re.compile(r"^(?:references|assets|scripts)/[A-Za-z0-9_.-]+$")
        for name in KIT["skills"]:
            for path in sorted((SKILLS / name).rglob("*.md")):
                for run in code_runs(path.read_text(encoding="utf-8")):
                    if pattern.match(run.strip()):
                        with self.subTest(file=path.relative_to(SKILLS).as_posix(), names=run.strip()):
                            self.assertTrue((SKILLS / name / run.strip()).exists())

    def test_documented_options_exist(self):
        """Every --option written after a script's name in the documents is one the script accepts."""
        scripts = {p.name: p for p in skill_files(".py") if p.parent.name == "scripts"}
        options, missing_packages = {}, set()
        named = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, scripts)) + r")(?![\w.])(.*)")
        for path in skill_files(".md"):
            for run in code_runs(path.read_text(encoding="utf-8")):
                found = named.search(run)
                if not found:
                    continue
                script = found.group(1)
                if script not in options:
                    options[script] = script_options(scripts[script])
                if options[script] is None:
                    missing_packages.add(script)
                    continue
                for option in re.findall(r"(?<![\w-])--[a-z][a-z0-9-]*", found.group(2)):
                    with self.subTest(file=path.relative_to(SKILLS).as_posix(), script=script, option=option):
                        self.assertIn(option, options[script])
        if missing_packages and not options:
            self.skipTest("the scripts' packages are not installed")


if __name__ == "__main__":
    unittest.main()

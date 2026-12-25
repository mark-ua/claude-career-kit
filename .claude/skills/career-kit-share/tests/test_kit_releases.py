"""This version of the kit against the ones that are out: what an update from any of them rests on."""
import hashlib
import json
import os
import re
import subprocess
import unittest

from _kit import SKILLS

MANIFEST = ".claude/skills/career-kit-share/kit.json"
KIT = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
ASSETS = SKILLS / "career-kit-share" / "assets"


class Releases(unittest.TestCase):
    """This version against the ones that are out, by the tags of the clone. Skipped without them: a ZIP copy, a fork.
    On the kit's own CI, whose workflow fetches them, missing tags are an error."""

    @classmethod
    def git(cls, *args):
        done = subprocess.run(["git", "-C", str(SKILLS), *args], capture_output=True, timeout=60)
        return done.stdout.decode("utf-8") if done.returncode == 0 else ""

    @classmethod
    def setUpClass(cls):
        def number(tag):
            return tuple(map(int, tag[1:].split(".")))
        try:
            tags = re.findall(r"(?m)^v[0-9]+[.][0-9]+[.][0-9]+$", cls.git("tag", "--list", "v*"))
        except OSError:
            raise unittest.SkipTest("git is not installed") from None
        cls.tags = sorted((tag for tag in tags if number(tag) < number("v" + KIT["version"])
                           and cls.git("show", f"{tag}:{MANIFEST}")), key=number)     # not a tag of a repository around it
        if not cls.tags and os.environ.get("GITHUB_REPOSITORY") == "mark-ua/claude-career-kit":
            raise AssertionError("the tags of the earlier versions are not here: see fetch-depth in tests.yml")
        if not cls.tags:
            raise unittest.SkipTest("no tag of an earlier version here")

    def test_the_instruction_files_of_every_version_are_known(self):
        """An update that finds an unknown AGENTS.md or CLAUDE.md takes it for the user's own (export_kit.py). Each
        version also lists the ones before it, back to versions that have no tag."""
        for tag in self.tags:
            for name, listed in json.loads(self.git("show", f"{tag}:{MANIFEST}")).get("instruction_files", {}).items():
                with self.subTest(tag=tag, file=name):
                    shipped = hashlib.sha256(self.git("show", f"{tag}:{name}").encode("utf-8")).hexdigest()
                    self.assertLessEqual({shipped, *listed}, set(KIT["instruction_files"].get(name, [])),
                                         f"kit.json instruction_files.{name} has lost one of {tag}")

    def test_the_changelog_keeps_the_entry_of_every_version_word_for_word(self):
        now = (ASSETS / "CHANGELOG.md").read_text(encoding="utf-8")
        for tag in self.tags:
            entry = re.search(rf"(?ms)^## {re.escape(tag[1:])} .*?(?=^## |\Z)", self.git("show", f"{tag}:CHANGELOG.md"))
            with self.subTest(tag=tag):
                self.assertTrue(entry, "a version without an entry of its own")
                self.assertIn(entry[0], now, "a published entry stays as it is")

    def test_no_new_name_stops_the_installation_for_everybody(self):
        """kit_update.py takes what lies at the place of a new file for the user's own. So no file may differ from an
        earlier one only by case (macOS and Windows find the old one there), and none may take the place of a folder."""
        now = [name for name in self.git("ls-files", "--full-name", "-z", ":/").split("\0") if name]
        self.assertIn("README.md", now)
        for tag in self.tags:
            names = [name for name in self.git("ls-tree", "-r", "--full-tree", "--name-only", "-z", tag).split("\0") if name]
            old = {name.casefold(): name for name in names}
            folders = {name[:end.start()].casefold() for name in names for end in re.finditer("/", name)}
            with self.subTest(tag=tag):
                self.assertIn("readme.md", old)
                self.assertEqual([name for name in now if old.get(name.casefold(), name) != name
                                  or name.casefold() in folders], [])


if __name__ == "__main__":
    unittest.main()

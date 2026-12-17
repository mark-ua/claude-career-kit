"""export_kit.py with entry points (kit.json "entry_points") and instruction files
(kit.json "instruction_files"): generated entry points ship in the zip and the folder, a
folder the kit did not make stops the export before anything is written, and an
AGENTS.md or CLAUDE.md the kit never shipped is never overwritten."""
import contextlib
import hashlib
import io
import json
import shutil
import sys
import zipfile
from unittest import mock

from _kit import load
from test_export_kit import SCRIPT, KitCase, tree

AGENTS = "# Rules for agents\n\nNothing personal.\n"
CLAUDE = "@AGENTS.md\n\n## Claude Code\n"
OLD_CLAUDE = "# Rules\n"                              # a version an earlier kit shipped
SKILL = "---\nname: {name}\ndescription: Demo skill {name} for tests.\n---\n# Demo\n\nNothing personal.\n\nEnd of {name}.\n"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EntryCase(KitCase):
    def setUp(self):
        super().setUp()
        # Bytes, not write_text: on Windows that turns "\n" into "\r\n", and the kit compares these
        # files by their bytes (a checkout gets LF from the kit's .gitattributes).
        for skill in ("career-demo", "career-kit-share"):
            (self.skills / skill / "SKILL.md").write_bytes(SKILL.format(name=skill).encode("utf-8"))
        (self.share / "assets" / "AGENTS.md").write_bytes(AGENTS.encode("utf-8"))
        (self.share / "assets" / "CLAUDE.md").write_bytes(CLAUDE.encode("utf-8"))
        self.target = self.tmp / "target"
        self.write_kit()

    def write_kit(self, **changes):
        roots = {"README.md": "career-kit-share/assets/README.md", "AGENTS.md": "career-kit-share/assets/AGENTS.md",
                 "CLAUDE.md": "career-kit-share/assets/CLAUDE.md", "LICENSE": "career-kit-share/assets/LICENSE.txt"}
        known = {"AGENTS.md": [digest(AGENTS)], "CLAUDE.md": [digest(OLD_CLAUDE), digest(CLAUDE)]}
        base = {"root_files": roots, "entry_points": ".agents/skills", "instruction_files": known}
        base.update(changes)
        super().write_kit(**base)

    def to_dir(self, *args):
        return self.run_kit("--to-dir", self.target, *args)

    def stub(self, skill="career-demo", root=None):
        return (root or self.target) / ".agents" / "skills" / skill / "SKILL.md"

    def blocked(self, result, *words):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        stops = " ".join(self.stops(result))
        for word in words:
            self.assertIn(word, stops, result.stdout)


class Zip(EntryCase):
    def test_the_zip_holds_an_owned_entry_point_for_every_skill(self):
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(str(self.out)) as z:
            names = set(z.namelist())
            for skill in ("career-demo", "career-kit-share"):
                name = f".agents/skills/{skill}/SKILL.md"
                self.assertIn(name, names)
                text = z.read(name).decode("utf-8")
                self.assertIn(f"name: {skill}\n", text)
                self.assertIn(f"`.claude/skills/{skill}/SKILL.md`", text)
                self.assertRegex(text, r"<!-- career-kit generated: kit=9\.9\.9 sha256=[0-9a-f]{64} -->")
            self.assertEqual(z.read("AGENTS.md").decode("utf-8"), AGENTS)

    def test_a_skill_without_its_end_marker_stops_the_export(self):
        (self.demo / "SKILL.md").write_text("---\nname: career-demo\ndescription: Demo.\n---\n# Demo\n",
                                            encoding="utf-8")
        self.blocked(self.export(), "career-demo/SKILL.md cannot get an entry point")
        self.assertFalse(self.out.exists())

    def test_the_entry_points_are_scanned_like_every_other_file(self):
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace(
            "Demo skill career-demo for tests.", "Demo skill for Tailspin Aerospace."), encoding="utf-8")
        result = self.export()
        self.assertEqual(result.returncode, 1)
        self.assertIn((".agents/skills/career-demo/SKILL.md", "Tailspin Aerospace"), self.leaks(result))

    def test_entry_points_can_only_be_the_agents_skills_folder(self):
        """Anything else could write generated files into .claude/skills, career/ or .git."""
        for bad in (".claude/skills", "../elsewhere", "", "career", ".git/hooks", ".agents", "agents/skills"):
            with self.subTest(entry_points=bad):
                self.write_kit(entry_points=bad)
                result = self.export()
                self.assertEqual(result.returncode, 1)
                self.assertIn('"entry_points" can only be ".agents/skills"', result.stdout + result.stderr)
                self.assertFalse(self.out.exists())


class Folder(EntryCase):
    def test_a_new_folder_gets_the_entry_points_and_a_second_run_changes_nothing(self):
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertTrue(self.stub().is_file())
        before = tree(self.target)
        result = self.to_dir()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(tree(self.target), before)

    def test_an_import_copy_stops_the_export_before_anything_is_written(self):
        """A copy made by Codex's /import, or the user's own skill of the same name, has no marker."""
        self.assertEqual(self.to_dir().returncode, 0)
        self.stub().write_text("---\nname: career-demo\ndescription: Copied.\n---\n# My own text\n", encoding="utf-8")
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace("# Demo", "# Demo 2"),
                                            encoding="utf-8")
        before = tree(self.target)
        self.blocked(self.to_dir(), ".agents/skills/career-demo was not made by the kit")
        self.assertEqual(tree(self.target), before)

    def test_a_changed_entry_point_stops_the_export(self):
        self.assertEqual(self.to_dir().returncode, 0)
        self.stub().write_text(self.stub().read_text(encoding="utf-8") + "\nMy note.\n", encoding="utf-8")
        before = tree(self.target)
        self.blocked(self.to_dir(), "career-demo was not made by the kit or was changed")
        self.assertEqual(tree(self.target), before)

    def test_an_extra_file_in_an_entry_point_folder_stops_the_export(self):
        self.assertEqual(self.to_dir().returncode, 0)
        (self.stub().parent / "notes.md").write_text("mine\n", encoding="utf-8")
        before = tree(self.target)
        self.blocked(self.to_dir(), "career-demo was not made by the kit")
        self.assertEqual(tree(self.target), before)

    def test_an_entry_point_of_an_older_version_is_replaced(self):
        self.assertEqual(self.to_dir().returncode, 0)
        old = self.stub().read_text(encoding="utf-8")
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace("Demo skill", "A demo skill"),
                                            encoding="utf-8")
        self.assertEqual(self.to_dir().returncode, 0)
        new = self.stub().read_text(encoding="utf-8")
        self.assertNotEqual(old, new)
        self.assertIn("description: A demo skill career-demo", new)

    def test_another_skill_in_the_entry_points_folder_is_left_alone(self):
        self.assertEqual(self.to_dir().returncode, 0)
        mine = self.stub("my-own-skill")
        mine.parent.mkdir(parents=True)
        mine.write_text("---\nname: my-own-skill\ndescription: Mine.\n---\n", encoding="utf-8")
        result = self.to_dir()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(mine.is_file())
        self.assertIn(".agents/skills/my-own-skill", result.stdout)

    def test_a_skill_dropped_from_the_kit_loses_its_own_entry_point_only(self):
        self.assertEqual(self.to_dir().returncode, 0)
        self.write_kit(skills=["career-kit-share"])
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertFalse(self.stub().parent.exists())
        self.write_kit()
        self.assertEqual(self.to_dir().returncode, 0)
        self.stub().write_text("changed by the user\n", encoding="utf-8")
        self.write_kit(skills=["career-kit-share"])
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertEqual(self.stub().read_text(encoding="utf-8"), "changed by the user\n")

    def test_a_symlinked_entry_points_folder_stops_the_export(self):
        self.assertEqual(self.to_dir().returncode, 0)
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        agents = self.target / ".agents"
        for path in sorted(agents.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        agents.rmdir()
        self.symlink(elsewhere, agents, is_dir=True)
        self.blocked(self.to_dir(), "is a symlink")
        self.assertEqual(list(elsewhere.iterdir()), [])


class InstructionFiles(EntryCase):
    def test_a_claude_md_of_an_earlier_kit_is_replaced(self):
        self.assertEqual(self.to_dir().returncode, 0)
        (self.target / "CLAUDE.md").write_bytes(OLD_CLAUDE.encode("utf-8"))
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertEqual((self.target / "CLAUDE.md").read_text(encoding="utf-8"), CLAUDE)

    def test_a_claude_md_the_kit_never_shipped_stops_the_export(self):
        self.assertEqual(self.to_dir().returncode, 0)
        (self.target / "CLAUDE.md").write_text("# My own rules\n", encoding="utf-8")
        before = tree(self.target)
        self.blocked(self.to_dir(), "CLAUDE.md in", "is not a version the kit shipped")
        self.assertEqual(tree(self.target), before)

    def test_an_agents_md_of_someone_else_stops_the_export(self):
        """A folder that already holds a kit (here 2.14.x, before AGENTS.md) and the user's own AGENTS.md."""
        self.write_kit(entry_points=None, instruction_files=None,
                       root_files={"README.md": "career-kit-share/assets/README.md",
                                   "CLAUDE.md": "career-kit-share/assets/CLAUDE.md"})
        self.assertEqual(self.to_dir().returncode, 0)
        (self.target / "AGENTS.md").write_text("# My own agent rules\n", encoding="utf-8")
        self.write_kit()
        before = tree(self.target)
        self.blocked(self.to_dir(), "AGENTS.md in", "is not a version the kit shipped")
        self.assertEqual(tree(self.target), before)

    def test_instruction_files_must_name_root_files_and_hashes(self):
        for bad in ({"NOTES.md": [digest(AGENTS)]}, {"AGENTS.md": ["abc"]}, {"AGENTS.md": "x"}):
            with self.subTest(instruction_files=bad):
                self.write_kit(instruction_files=bad)
                result = self.export()
                self.assertEqual(result.returncode, 1)
                self.assertIn('"instruction_files" must map root files', result.stdout + result.stderr)


class WriteInPlace(EntryCase):
    def test_entry_points_writes_into_the_project_and_check_reports_the_state(self):
        result = self.run_kit("--entry-points", "--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn(".agents/skills/career-demo/SKILL.md (missing)", result.stdout)
        result = self.run_kit("--entry-points")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(self.stub(root=self.proj).is_file())
        self.assertFalse((self.proj / "dist").exists(), "nothing is zipped")
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0)
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace("# Demo", "# Demo 2"),
                                            encoding="utf-8")
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0, "the body does not change the stub")
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace("Demo skill", "New skill"),
                                            encoding="utf-8")
        result = self.run_kit("--entry-points", "--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("career-demo/SKILL.md (outdated)", result.stdout)

    def test_entry_points_refuses_a_folder_it_did_not_make(self):
        stub = self.stub(root=self.proj)
        stub.parent.mkdir(parents=True)
        stub.write_text("---\nname: career-demo\ndescription: Copied by /import.\n---\n", encoding="utf-8")
        result = self.run_kit("--entry-points")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ENTRY POINTS NOT WRITTEN", result.stdout)
        self.assertIn("Copied by /import", stub.read_text(encoding="utf-8"))
        self.assertFalse(self.stub("career-kit-share", root=self.proj).exists(), "nothing is written")

    def test_check_needs_entry_points(self):
        result = self.run_kit("--check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--check goes with --entry-points", result.stderr)

    def test_a_kit_without_entry_points_has_nothing_to_write(self):
        self.write_kit(entry_points=None)
        result = self.run_kit("--entry-points")
        self.assertEqual(result.returncode, 1)
        self.assertIn('kit.json has no "entry_points"', result.stdout)


class ReviewFindings(EntryCase):
    """Defects found in an independent review of the 2.15 preview, and their neighbours.
    Each one used to change the target folder or to report success when it should not."""

    def unchanged_and_blocked(self, *words):
        before = tree(self.target)
        result = self.to_dir()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(tree(self.target), before, "the checks must stop it before anything is written")
        self.assertNotIn("Traceback", result.stderr)
        for word in words:
            self.assertIn(word, " ".join(self.stops(result)))
        return result

    def test_retiring_a_skill_keeps_the_users_files(self):
        """Until the fix the whole folder went, with the user's file in it."""
        self.assertEqual(self.to_dir().returncode, 0)
        note = self.stub().parent / "user-notes.txt"
        note.write_bytes(b"keep me")
        self.write_kit(skills=["career-kit-share"])
        result = self.to_dir()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(note.read_bytes(), b"keep me")
        self.assertFalse(self.stub().exists(), "the kit's own entry point goes")
        self.assertIn(".agents/skills/career-demo", result.stdout)

    def test_retiring_a_skill_removes_its_empty_folder(self):
        self.assertEqual(self.to_dir().returncode, 0)
        (self.stub().parent / ".DS_Store").write_bytes(b"junk")
        self.write_kit(skills=["career-kit-share"])
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertFalse(self.stub().parent.exists())

    def test_a_file_where_the_agents_folder_goes_stops_before_writing(self):
        self.target.mkdir()
        (self.target / ".git").mkdir()
        self.assertEqual(self.to_dir().returncode, 0)
        (self.target / ".agents").rename(self.target / "backup")
        (self.target / ".agents").write_bytes(b"own file")
        (self.target / "README.md").write_bytes(b"old release")
        self.unchanged_and_blocked("is a file where the kit needs a folder")

    def test_a_file_where_the_skills_folder_or_an_entry_point_folder_goes_stops(self):
        self.assertEqual(self.to_dir().returncode, 0)
        for rel in (".agents/skills/career-demo", ".agents/skills"):
            with self.subTest(path=rel):
                path = self.target / rel
                moved = self.tmp / ("moved-" + path.name)
                path.rename(moved)
                path.write_bytes(b"own file")
                (self.target / "README.md").write_bytes(b"old release")
                self.unchanged_and_blocked("is a file where the kit needs a folder")
                path.unlink()
                moved.rename(path)

    def test_a_folder_where_agents_md_goes_stops_before_writing(self):
        self.assertEqual(self.to_dir().returncode, 0)
        rules = self.target / "AGENTS.md"
        rules.rename(self.target / "old-rules.md")
        rules.mkdir()
        (self.target / "README.md").write_bytes(b"old release")
        self.unchanged_and_blocked("AGENTS.md is a folder where the kit writes a file")

    def test_a_folder_where_another_root_file_goes_stops_before_writing(self):
        self.assertEqual(self.to_dir().returncode, 0)
        (self.target / "LICENSE").unlink()
        (self.target / "LICENSE").mkdir()
        (self.target / "README.md").write_bytes(b"old release")
        self.unchanged_and_blocked("LICENSE is a folder where the kit writes a file")

    def test_a_file_where_the_career_folder_goes_stops_before_writing(self):
        self.assertEqual(self.to_dir().returncode, 0)
        shutil.rmtree(str(self.target / "career"))
        (self.target / "career").write_bytes(b"not a folder")
        self.unchanged_and_blocked("career is a file where the kit needs a folder")

    def test_a_write_error_after_the_checks_ends_with_a_message(self):
        """The disk or another program can still refuse a file: one clear line, no traceback."""
        self.assertEqual(self.to_dir().returncode, 0)
        module = load(SCRIPT, "kit_export_write_error")

        def refuse(*_):
            raise PermissionError(13, "Permission denied", str(self.target / "README.md"))
        module.write_dir = refuse
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["export_kit.py", "--project", str(self.proj), "--to-dir",
                                             str(self.target), "--allow-empty-terms"]), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            module.main()
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("EXPORT FAILED while writing into", out.getvalue())
        self.assertIn("Permission denied", out.getvalue())

    def test_check_reports_a_retired_generated_entry_point(self):
        """Until the fix --check said "all up to date" with the old entry point still there."""
        self.assertEqual(self.run_kit("--entry-points").returncode, 0)
        self.write_kit(skills=["career-kit-share"])
        result = self.run_kit("--entry-points", "--check")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(".agents/skills/career-demo/SKILL.md (retired", result.stdout)

    def test_entry_points_retires_only_the_kits_own_file(self):
        self.assertEqual(self.run_kit("--entry-points").returncode, 0)
        note = self.stub(root=self.proj).parent / "notes.md"
        note.write_text("mine\n", encoding="utf-8")
        other = self.stub("my-own-skill", root=self.proj)
        other.parent.mkdir(parents=True)
        other.write_text("---\nname: my-own-skill\ndescription: Mine.\n---\n", encoding="utf-8")
        self.write_kit(skills=["career-kit-share"])
        result = self.run_kit("--entry-points")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(self.stub(root=self.proj).exists())
        self.assertEqual(note.read_text(encoding="utf-8"), "mine\n")
        self.assertTrue(other.is_file())
        self.assertIn("kept, with files that are not the kit's", result.stdout)
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0)

    def test_entry_points_stops_on_a_file_in_the_way(self):
        (self.proj / ".agents").write_bytes(b"own file")
        result = self.run_kit("--entry-points")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ENTRY POINTS NOT WRITTEN", result.stdout)
        self.assertIn("is a file where the kit needs a folder", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual((self.proj / ".agents").read_bytes(), b"own file")


if __name__ == "__main__":
    import unittest
    unittest.main()

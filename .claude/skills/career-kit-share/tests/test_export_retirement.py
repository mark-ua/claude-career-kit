"""export_kit.py after the independent reviews of the 2.15 preview: what the cleanup of a
retired entry-point folder may remove, and what a write that the disk refuses leaves behind.
Each comment says how the script behaved before the fix. Synthetic project, standard library
only."""
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from _kit import load
from test_export_entry_points import SKILL, EntryCase
from test_export_kit import SCRIPT, tree

NOTES = ("draft.bak", "saved-workspace/my-notes.md", "private/.venv/config.txt")   # names on the export's junk list


class Retirement(EntryCase):
    """A skill dropped from the kit: only the kit's own generated SKILL.md goes, from the folder the
    kit made for that skill."""

    def ways(self):
        """Both commands that write entry points: (name, run, the root they write into)."""
        return (("--to-dir", self.to_dir, self.target),
                ("--entry-points", lambda: self.run_kit("--entry-points"), self.proj))

    # Until the fix retire() walked the folder and removed every file whose name is on the export's
    # junk list - *.bak, anything under a -workspace or a .venv folder - so the user's notes went.
    def test_retiring_a_skill_keeps_every_other_file_whatever_its_name(self):
        for way, run, root in self.ways():
            with self.subTest(way=way):
                self.write_kit()
                self.assertEqual(run().returncode, 0)
                folder = self.stub(root=root).parent
                for rel in NOTES:
                    path = folder.joinpath(*rel.split("/"))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("keep", encoding="utf-8")
                self.write_kit(skills=["career-kit-share"])
                result = run()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(self.stub(root=root).exists(), "the kit's own entry point goes")
                for rel in NOTES:
                    self.assertEqual(folder.joinpath(*rel.split("/")).read_text(encoding="utf-8"), "keep", rel)

    def test_a_retired_folder_with_only_the_file_managers_caches_goes(self):
        self.assertEqual(self.to_dir().returncode, 0)
        folder = self.stub().parent
        for name in (".DS_Store", "Thumbs.db"):
            (folder / name).write_bytes(b"cache")
        self.write_kit(skills=["career-kit-share"])
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertFalse(folder.exists())

    # Until the fix the folder's name was compared with the kit's skill names as written. On a
    # case-insensitive disk (macOS, Windows) CAREER-DEMO is the career-demo folder itself: it was
    # taken for a retired one and the active entry point deleted, with exit code 0 - right after
    # --to-dir had written it, and in --entry-points in place of the write that "same" had skipped.
    def test_an_active_skills_folder_in_another_case_is_not_retired(self):
        for way, run, root in self.ways():
            with self.subTest(way=way):
                self.assertEqual(run().returncode, 0)
                stub = self.stub(root=root)
                original = stub.read_bytes()
                other = stub.parent.with_name("CAREER-DEMO")
                stub.parent.rename(other)
                result = run()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((other / "SKILL.md").read_bytes(), original, "the folder is not retired")
                # the same folder on a case-insensitive disk; written anew next to it on a case-sensitive one
                self.assertEqual(stub.read_bytes(), original)
                self.assertNotIn("CAREER-DEMO", result.stdout)
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0)

    # Until the fix a folder whose SKILL.md carried a valid marker was retired whatever its name:
    # the user's copy my-backup of an entry-point folder lost its SKILL.md on the next --to-dir.
    def test_a_renamed_copy_of_an_entry_point_folder_is_left_alone(self):
        for way, run, root in self.ways():
            with self.subTest(way=way):
                self.assertEqual(run().returncode, 0)
                stub = self.stub(root=root)
                backup = stub.parent.with_name("my-backup")
                shutil.copytree(str(stub.parent), str(backup))
                result = run()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((backup / "SKILL.md").read_bytes(), stub.read_bytes())
                self.assertNotIn("my-backup/SKILL.md", result.stdout, "not reported as removed or retired")
        self.assertIn("left alone: .agents/skills/my-backup", self.to_dir().stdout)
        check = self.run_kit("--entry-points", "--check")
        self.assertEqual(check.returncode, 0, check.stdout)

    def test_the_marker_alone_does_not_make_a_file_the_kits_at_another_place(self):
        module = load(SCRIPT, "kit_export_owned_name")
        text = module.entry_point_text("career-demo", SKILL.format(name="career-demo"), "9.9.9")
        path = self.tmp / "SKILL.md"
        path.write_bytes(text.encode("utf-8"))                   # as the export writes it
        self.assertTrue(module.entry_point_owned(path))
        self.assertTrue(module.entry_point_owned(path, "career-demo"))
        self.assertFalse(module.entry_point_owned(path, "my-backup"))
        self.assertFalse(module.entry_point_owned(path, "CAREER-DEMO"))


class Recovery(EntryCase):
    """A write the disk refuses after the checks: every file stays whole and the same command, run
    again, completes the update."""

    @staticmethod
    def refusing(module, call=None, into=None):
        """A shutil.copyfile that writes part of the file and fails once: at the call-th copy (from 1),
        or at the first copy into the folder into. copy.refused says whether it did."""
        real, calls = module.shutil.copyfile, []

        def copy(src, dst, *args, **kw):
            calls.append(dst)
            if len(calls) == call or (into is not None and Path(dst).parent == into and not copy.refused):
                copy.refused = True
                Path(dst).write_bytes(Path(src).read_bytes()[:32])
                raise OSError(28, "No space left on device", str(dst))
            return real(src, dst, *args, **kw)
        copy.refused = False
        return copy

    def refused_to_dir(self, target, call=None, into=None):
        """--to-dir into target in this process, with one copy refused (see refusing).
        Returns (exit code, output, whether the copy was refused)."""
        module = load(SCRIPT, "kit_export_refused")
        copy = self.refusing(module, call, into)
        argv = ["export_kit.py", "--project", str(self.proj), "--to-dir", str(target)]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch.object(module.shutil, "copyfile", copy), \
                contextlib.redirect_stdout(out):
            try:
                module.main()
                code = 0
            except SystemExit as stop:
                code = stop.code or 0
        return code, out.getvalue(), copy.refused

    def temporary_files(self, root):
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.tmp"))

    # Until the fix the entry point was copied straight onto the old file: a write error left a cut
    # file, which the next --entry-points took for someone else's and refused to touch.
    def test_an_entry_point_the_disk_refuses_stays_the_old_one_and_the_rerun_replaces_it(self):
        self.assertEqual(self.run_kit("--entry-points").returncode, 0)
        stub = self.stub(root=self.proj)
        before = stub.read_bytes()
        self.write_kit(version="9.9.10")
        module = load(SCRIPT, "kit_export_entry_refused")
        kit = json.loads((self.share / "kit.json").read_text(encoding="utf-8"))
        out, copy = io.StringIO(), self.refusing(module, 1)
        with mock.patch.object(module.shutil, "copyfile", copy), contextlib.redirect_stdout(out):
            code = module.write_entry_points(self.proj, self.skills, kit, False)
        self.assertTrue(copy.refused)
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("PARTLY WRITTEN", out.getvalue())
        self.assertIn("run --entry-points again", out.getvalue())
        self.assertEqual(stub.read_bytes(), before, "the old entry point stays whole")
        self.assertEqual(self.temporary_files(self.proj / ".agents"), [])
        retry = self.run_kit("--entry-points")
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertIn("kit=9.9.10", stub.read_text(encoding="utf-8"))
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0)

    # Until the fix write_dir() deleted the kit's skill folders first and copied the new files after:
    # a write error in between left a folder without career-kit-share/kit.json, which the next export
    # no longer recognised as a copy of the kit and refused to touch.
    def test_a_folder_update_the_disk_refuses_is_completed_by_the_same_export_run_again(self):
        self.assertEqual(self.to_dir().returncode, 0)
        self.write_kit(version="9.9.10")
        (self.demo / "SKILL.md").write_text(SKILL.format(name="career-demo").replace("Demo skill", "New skill"),
                                            encoding="utf-8")
        manifest = self.target / ".claude" / "skills" / "career-kit-share" / "kit.json"
        for call in (1, 4):                        # the first write, and one in the middle
            with self.subTest(failing_copy=call):
                old = manifest.read_bytes()
                module = load(SCRIPT, f"kit_export_dir_refused_{call}")
                argv = ["export_kit.py", "--project", str(self.proj), "--to-dir", str(self.target)]
                out = io.StringIO()
                with mock.patch.object(sys, "argv", argv), \
                        mock.patch.object(module.shutil, "copyfile", self.refusing(module, call)), \
                        contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
                    module.main()
                self.assertEqual(stop.exception.code, 1, out.getvalue())
                self.assertIn("EXPORT FAILED while writing into", out.getvalue())
                self.assertIn("run the same export again", out.getvalue())
                self.assertEqual(manifest.read_bytes(), old, "kit.json is written last, so the folder stays a kit")
                self.assertEqual(self.temporary_files(self.target), [])
                for path in self.target.rglob("*"):
                    if path.is_file() and path.suffix == ".md":
                        self.assertTrue(path.read_text(encoding="utf-8").endswith("\n"), f"{path} is cut")
                retry = self.to_dir()
                self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        fresh = self.tmp / "fresh"
        self.assertEqual(self.run_kit("--to-dir", fresh).returncode, 0)
        self.assertEqual(tree(self.target), tree(fresh), "the completed folder is a clean export")
        self.assertIn("kit=9.9.10", self.stub().read_text(encoding="utf-8"))

    # Until the fix kit.json was written last into a new folder too: a write the disk refused left
    # .claude/skills without it, and the same export, run again, refused the folder as someone else's.
    def test_a_first_export_the_disk_refuses_is_completed_by_the_same_export_run_again(self):
        code, out, refused = self.refused_to_dir(self.target, call=2)
        self.assertTrue(refused)
        self.assertEqual(code, 1, out)
        self.assertIn("run the same export again", out)
        self.assertTrue((self.target / ".claude" / "skills" / "career-kit-share" / "kit.json").is_file(),
                        "a new folder gets kit.json first, so the rerun knows it as a copy of the kit")
        self.assertEqual(self.temporary_files(self.target), [])
        retry = self.to_dir()
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        fresh = self.tmp / "fresh"
        self.assertEqual(self.run_kit("--to-dir", fresh).returncode, 0)
        self.assertEqual(tree(self.target), tree(fresh))

    # Until the fix the entry point's folder was made before its file was written: a refused write
    # left the folder empty, and the next run took the empty folder for someone else's and stopped.
    def test_a_new_entry_point_the_disk_refuses_leaves_no_folder_and_the_rerun_writes_it(self):
        module = load(SCRIPT, "kit_export_new_entry_refused")
        kit = json.loads((self.share / "kit.json").read_text(encoding="utf-8"))
        out, copy = io.StringIO(), self.refusing(module, 1)
        with mock.patch.object(module.shutil, "copyfile", copy), contextlib.redirect_stdout(out):
            code = module.write_entry_points(self.proj, self.skills, kit, False)
        self.assertTrue(copy.refused)
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("PARTLY WRITTEN", out.getvalue())
        self.assertFalse((self.proj / ".agents").exists(), "the folders this write made go with it")
        retry = self.run_kit("--entry-points")
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual(self.run_kit("--entry-points", "--check").returncode, 0)

    # The same in an update from a kit without entry points (2.14 and older): the first entry point
    # the disk refused left an empty folder, and the rerun stopped at it.
    def test_the_first_entry_point_of_an_update_the_disk_refuses_is_written_by_the_rerun(self):
        self.write_kit(entry_points=None)
        self.assertEqual(self.to_dir().returncode, 0)
        self.write_kit()
        code, out, refused = self.refused_to_dir(self.target, into=self.stub().parent)
        self.assertTrue(refused)
        self.assertEqual(code, 1, out)
        self.assertFalse(self.stub().parent.exists())
        retry = self.to_dir()
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertTrue(self.stub().is_file())

    # Until the fix place() removed a temporary file that it could not create because one with the
    # same name was already there - a file this run did not make.
    def test_a_temporary_file_this_run_did_not_create_is_left_alone(self):
        module = load(SCRIPT, "kit_export_other_tmp")
        src, dest = self.tmp / "new.txt", self.tmp / "dest.txt"
        src.write_bytes(b"new")
        dest.write_bytes(b"old")
        other = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
        other.write_bytes(b"not this run's")
        try:
            module.place(src, dest)
        except FileExistsError:
            self.assertEqual(dest.read_bytes(), b"old")
        self.assertEqual(other.read_bytes(), b"not this run's")

    def user_gitignore(self, notes=0):
        """A kit copy whose .gitignore lacks one of the kit's rules (so the export rewrites it) and
        ends with the user's own rule. Returns its path and its bytes."""
        self.assertEqual(self.to_dir().returncode, 0)
        path = self.target / ".gitignore"
        text = path.read_text(encoding="utf-8").replace("dist/\n", "")
        text += "".join(f"# my note {i:04d}\n" for i in range(notes)) + "secrets.env\n"
        path.write_text(text, encoding="utf-8")
        return path, path.read_bytes()

    # Found in the last review: until the fix merge_gitignore() wrote the
    # user's .gitignore in place, so a write the disk refused cut it - with the user's own rules at
    # its end - and the rerun, which succeeded, added the kit's rules but never the lost ones.
    def test_a_gitignore_merge_the_disk_refuses_keeps_the_users_rules(self):
        path, before = self.user_gitignore()
        module = load(SCRIPT, "kit_export_gitignore_refused")
        real = Path.write_text

        def refused(dest, data, *args, **kw):
            real(dest, data[:5], *args, **kw)
            raise OSError(28, "No space left on device", str(dest))
        with mock.patch.object(Path, "write_text", refused), self.assertRaises(OSError):
            module.merge_gitignore(path)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.temporary_files(self.target), [])
        module.merge_gitignore(path)
        rules = path.read_text(encoding="utf-8").splitlines()
        self.assertIn("secrets.env", rules)
        self.assertIn("dist/", rules)

    # The same with a real refusal: the export runs under a file size limit (RLIMIT_FSIZE) that the
    # kit's files fit in and the user's long .gitignore does not.
    @unittest.skipUnless(os.name == "posix", "RLIMIT_FSIZE is POSIX")
    def test_a_gitignore_a_file_size_limit_refuses_stays_whole_and_the_rerun_keeps_the_users_rules(self):
        path, before = self.user_gitignore(notes=1200)
        self.assertGreater(len(before), 16384)
        limited = ("import resource, runpy, signal, sys\n"
                   "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
                   "resource.setrlimit(resource.RLIMIT_FSIZE, (16384, 16384))\n"
                   "sys.argv.pop(0)\n"
                   "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        self.write_kit(version="9.9.10")
        result = subprocess.run([sys.executable, "-B", "-c", limited, str(SCRIPT), "--project", str(self.proj),
                                 "--to-dir", str(self.target)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("EXPORT FAILED while writing into", result.stdout)
        self.assertIn("kit=9.9.10", self.stub().read_text(encoding="utf-8"), "the refusal came at .gitignore")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.temporary_files(self.target), [])
        retry = self.to_dir()
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        rules = path.read_text(encoding="utf-8").splitlines()
        self.assertIn("secrets.env", rules)
        self.assertIn("dist/", rules)

    # Codex's sweep: the disk refuses one copy - each one in turn - in a new folder, in a copy of a
    # kit without entry points and in one with them. Until the fix 13 of 13 reruns stopped in a new
    # folder and 2 of 13 after an update from a kit without entry points.
    def test_a_refusal_at_any_copy_is_completed_by_the_same_export_run_again(self):
        self.write_kit(version="9.9.10")
        reference = self.tmp / "reference"
        self.assertEqual(self.run_kit("--to-dir", reference).returncode, 0)
        starts = {"a new folder": None, "a kit without entry points": {"entry_points": None},
                  "a kit with entry points": {}}
        for n, (start, old) in enumerate(starts.items()):
            refusals, finished = 0, False
            for call in range(1, 100):
                target = self.tmp / f"sweep-{n}-{call}"
                if old is not None:
                    self.write_kit(**old)
                    self.assertEqual(self.run_kit("--to-dir", target).returncode, 0)
                    self.write_kit(version="9.9.10")
                code, out, refused = self.refused_to_dir(target, call=call)
                if not refused:                      # fewer copies than call: every one was refused once
                    self.assertEqual(code, 0, out)
                    finished = True
                    break
                refusals += 1
                with self.subTest(start=start, refused_copy=call):
                    self.assertEqual(code, 1, out)
                    self.assertEqual(self.temporary_files(target), [])
                    retry = self.run_kit("--to-dir", target)
                    self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
                    self.assertEqual(tree(target), tree(reference))
            self.assertTrue(finished, f"{start}: the sweep reached the last copy")
            self.assertGreater(refusals, 10, f"{start}: every copy was refused once")

    # Until the fix a folder at the zip's path ended in a traceback (IsADirectoryError).
    def test_a_folder_where_the_zip_goes_is_reported_without_a_traceback(self):
        self.out.mkdir(parents=True)
        result = self.export()
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("EXPORT FAILED while writing the zip", result.stdout)
        self.assertIn("kit.zip", result.stdout)

    def test_a_replaced_file_keeps_its_mode(self):
        if os.name == "nt":
            self.skipTest("file modes are a POSIX matter")
        self.assertEqual(self.to_dir().returncode, 0)
        readme = self.target / "README.md"
        readme.chmod(0o755)
        (self.share / "assets" / "README.md").write_text("# Demo kit\n\nSecond edition.\n", encoding="utf-8")
        self.assertEqual(self.to_dir().returncode, 0)
        self.assertEqual(stat.S_IMODE(readme.stat().st_mode), 0o755)
        self.assertIn("Second edition", readme.read_text(encoding="utf-8"))
        reference = self.tmp / "reference"                 # a new file gets the mode any new file gets here
        reference.write_bytes(b"")
        self.assertEqual(stat.S_IMODE((self.target / "AGENTS.md").stat().st_mode),
                         stat.S_IMODE(reference.stat().st_mode))


if __name__ == "__main__":
    unittest.main()

"""build_resume.py, what it writes: a rebuild replaces the PDF and its DOCX copy together, dates come out
the way an ATS import reads them (the open range of a job still running included), what the PDF cannot
show is said in a warning, and a --font file that is not there is named. The fixtures are those of
test_build_resume.py."""
import os
import stat
import sys
import unittest
from unittest import mock

from _kit import has, load
from test_build_resume import BUILD, CHECK, DASH, NEEDS_PDF, Project, flat, resume

HEBREW = "שלום"                  # "shalom": four letters, written right to left


class Dates(unittest.TestCase):
    """The date rules of the builder and the checker, read straight from the modules."""

    @classmethod
    def setUpClass(cls):
        cls.build = load(BUILD, "kit_build_resume_output")
        cls.check = load(CHECK, "kit_check_resume_output")

    def test_a_closed_range_gets_a_plain_hyphen_and_an_old_one_is_warned_about(self):
        """"Mar 2021 – Present" is printed "Mar 2021 - Present"; a PDF that still has the long dash is warned about."""
        self.assertEqual(self.build.ascii_dates({"dates": f"Mar 2021 {DASH} Present"})["dates"], "Mar 2021 - Present")
        self.assertEqual(self.check.long_dash_dates(f"Northwind Traders | Springfield | Mar 2021 {DASH} Present"),
                         [f"Mar 2021 {DASH} Present"])

    # Until 2.11.0: an open range - the form of a job still running that career-apply/SKILL.md names next to
    # "Mar 2021 – Present" ("2021 –") - kept its long dash in the PDF, and the checker said nothing:
    # DATE_DASH and LONG_DASH_DATE both needed a date after the dash.
    def test_an_open_range_gets_a_plain_hyphen_and_an_old_one_is_warned_about(self):
        """An open range ("Mar 2021 –", "2021–") is printed with a plain hyphen, and the checker warns about the long one."""
        printed = {d: self.build.ascii_dates({"dates": d})["dates"] for d in (f"Mar 2021 {DASH}", f"2021{DASH}", f"2021 {DASH} ")}
        self.assertEqual(printed, {f"Mar 2021 {DASH}": "Mar 2021 -", f"2021{DASH}": "2021 -", f"2021 {DASH} ": "2021 -"})
        self.assertEqual(self.check.long_dash_dates(f"Northwind Traders | Springfield | Mar 2021 {DASH}\nFabrikam | 2016{DASH}"),
                         [f"Mar 2021 {DASH}", f"2016{DASH}"])
        self.assertEqual(self.check.long_dash_dates("Led the design team since 2020 \u2014\nnow it serves 300 customers"), [],
                         "a dash after a year at the end of a sentence's line is not a date")


class Fonts(unittest.TestCase):
    # Until 2.11.0: --font imported reportlab before it looked for the files, so where reportlab is not
    # installed (the kit's tests run there too, with the PDF tests skipped) a missing font file ended in
    # "ModuleNotFoundError" instead of naming the file.
    def test_a_missing_font_file_is_named_before_reportlab_is_needed(self):
        """--font with a file that does not exist stops with its name, also where reportlab is not installed."""
        module = load(BUILD, "kit_build_resume_fonts")
        without = dict.fromkeys(("reportlab", "reportlab.pdfbase", "reportlab.pdfbase.ttfonts"))   # None: cannot be imported
        with mock.patch.dict(sys.modules, without), self.assertRaises(SystemExit) as stop:
            module.find_fonts(["nowhere-regular.ttf", "nowhere-bold.ttf"])
        self.assertEqual(str(stop.exception), "error: font file not found: nowhere-regular.ttf")


@NEEDS_PDF
@unittest.skipUnless(has("docx"), "needs python-docx")
class Rebuild(Project):
    def setUp(self):
        super().setUp()
        self.pdf = self.folder / "Jane_Roe_Product-Designer_Contoso.pdf"
        self.docx = self.folder / "Jane_Roe_Product-Designer_Contoso.docx"

    def rebuild(self, summary):
        data = resume()
        data["summary"] = summary
        return self.build(data, "--docx", self.docx)[0]

    def test_a_rebuild_replaces_the_pdf_and_the_docx(self):
        """Building again with --docx writes the new text into both files."""
        self.assertEqual(self.rebuild("First version of the summary.").returncode, 0)
        done = self.rebuild("Second version of the summary.")
        self.assertEqual(done.returncode, 0, done.stderr)
        import docx
        self.assertIn("Second version of the summary.", flat(self.texts(self.pdf)[1]))
        self.assertIn("Second version of the summary.", [p.text for p in docx.Document(str(self.docx)).paragraphs])

    # Until 2.11.0: a DOCX open in Word (Windows locks it - and SKILL.md says to "open it and read it before
    # sending") or a PDF open in a PDF reader made a rebuild end in a PermissionError traceback; with the DOCX
    # locked the PDF had already been replaced, so the pack held a new PDF and an old DOCX that said different
    # things.
    def test_a_locked_output_is_named_and_neither_file_changes(self):
        """A PDF or DOCX that cannot be written is named in one "error:" line, and neither file changes."""
        self.assertEqual(self.rebuild("First version of the summary.").returncode, 0)
        before = {path: path.read_bytes() for path in (self.pdf, self.docx)}
        for locked in (self.docx, self.pdf):
            with self.subTest(locked=locked.name):
                os.chmod(locked, stat.S_IREAD)            # stands in for the lock Word or a PDF reader holds
                self.addCleanup(os.chmod, locked, stat.S_IREAD | stat.S_IWRITE)
                if os.access(locked, os.W_OK):
                    self.skipTest("a read-only file can still be written here (running as root)")
                done = self.rebuild("Second version of the summary.")
                os.chmod(locked, stat.S_IREAD | stat.S_IWRITE)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertNotIn("Traceback", done.stderr)
                self.assertTrue(done.stderr.startswith("error: ") and str(locked) in done.stderr, done.stderr)
                self.assertEqual({path: path.read_bytes() for path in before}, before)


@NEEDS_PDF
class Warnings(Project):
    def test_a_resume_in_a_left_to_right_language_builds_without_warnings(self):
        """Accented Latin text that the font draws gives no warning at all."""
        data = resume()
        data["summary"] += " Zürich, Córdoba, São Paulo."
        done, _ = self.build(data)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("warning", done.stdout)

    # Until 2.11.0: reportlab lays right-to-left text out left to right - a Hebrew word comes out with its letters
    # in reverse order (Arabic also unjoined), while the text layer an ATS reads stays in order, so
    # check_resume.py passes the file - and the builder said nothing.
    def test_right_to_left_text_gives_a_warning(self):
        """Hebrew or Arabic in a resume is named in a warning that the PDF shows it reversed; the build goes on."""
        data = resume()
        data["languages"] = f"English (C1), Hebrew {HEBREW} (B1)"
        done, pdf = self.build(data)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(pdf.is_file())
        lines = [line for line in done.stdout.splitlines() if line.startswith("warning: right-to-left text")]
        self.assertEqual(len(lines), 1, done.stdout)
        self.assertIn("(the DOCX is fine)", lines[0])


if __name__ == "__main__":
    unittest.main()

"""build_resume.py, what it writes: a rebuild replaces the PDF and its DOCX copy together, dates come out
the way an ATS import reads them (the open range of a job still running included), what the PDF cannot
show is said in a warning, and a --font file that is not there is named. The fixtures are those of
test_build_resume.py."""
import contextlib
import io
import os
import stat
import sys
import time
import unittest
import zipfile
from unittest import mock

from _kit import has, load
from test_build_resume import BUILD, CHECK, DASH, FONTS, NEEDS_PDF, Project, flat, resume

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

    def test_a_link_gets_its_scheme(self):
        """Without "https://" a viewer looks for a file next to the PDF, and the click opens nothing."""
        for written, whole in (("linkedin.com/in/jane-roe", "https://linkedin.com/in/jane-roe"), ("www.example.com", "https://www.example.com"),
                               ("example.com:8080/x?a=b#c", "https://example.com:8080/x?a=b#c"),
                               ("jane.roe@example.com", "mailto:jane.roe@example.com"), ("tel:+00 123", "tel:+00 123"),
                               ("tel: (202) 555-0142", "tel:(202) 555-0142"), ("+47 555 01 23", "tel:+47 555 01 23"),
                               ("mailto: jane@example.com", "mailto:jane@example.com"), ("tg://resolve?domain=janeroe", "tg://resolve?domain=janeroe"),
                               ("skype:jane.roe?chat", "skype:jane.roe?chat"),
                               ("HTTPS://EXAMPLE.COM/X", "HTTPS://EXAMPLE.COM/X"), ("mailto:jane@example.com", "mailto:jane@example.com")):
            with self.subTest(written=written):
                self.assertEqual(self.build.whole_link(written), whole)
        self.assertEqual(self.build.ascii_link("https://example.com/my profile"), "https://example.com/my%20profile")

    def test_a_target_that_is_no_address_is_refused(self):
        """"#top" ended in a traceback, and "javascript:" and "file:" went into the resume as they were."""
        for link in ("#top", "javascript:app.alert(1)", "file:///Users/jane/cv.pdf", "see below", "https://", "/in/jane"):
            with self.subTest(link=link):
                self.assertEqual(self.build.whole_link(link), "")
                with self.assertRaises(SystemExit) as stopped:
                    self.build.validate({**resume(), "contact": [{"text": "Jane", "link": link}]})
                self.assertIn('contact[1]: "link" must be a web address', str(stopped.exception))
        self.assertEqual(self.build.validate({**resume(), "contact": [{"text": "Lisbon", "link": " "}]})["contact"][0]["text"], "Lisbon")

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
@unittest.skipUnless(has("docx"), "needs python-docx")
class OldFile(Project):
    """A new PDF or DOCX is written over an old one only when every byte of that is as the builder wrote it. In the preview of 2.19.0
    equal dates and the words of the paragraphs were enough, and a correction in a table was gone without a copy."""

    @classmethod
    def setUpClass(cls):
        cls.module = load(BUILD, "kit_build_resume_old_file")

    def files(self):
        """A fresh DOCX and PDF of resume(), without a process of their own."""
        data = self.module.ascii_dates(self.module.validate(resume()))
        docx, pdf = self.folder / "Jane_Roe.docx", self.folder / "Jane_Roe.pdf"
        self.module.build_docx(data, docx, "a4")
        self.module.build_pdf(data, pdf, "a4", self.module.find_fonts(FONTS))
        return docx, pdf

    def there(self):
        return {path.name: path.read_bytes() for path in self.folder.iterdir() if path.is_file()}

    def commented(self, pdf):
        """The PDF with a comment on its page, as a reader leaves it."""
        from pypdf import PdfWriter
        from pypdf.annotations import FreeText
        writer = PdfWriter(clone_from=str(pdf))
        writer.add_annotation(0, FreeText(text="Litware, not Fabrikam!", rect=(50, 550, 300, 600)))
        writer.write(str(pdf))
        return pdf.read_bytes()

    def test_a_docx_in_which_somebody_has_worked_stops_the_build(self):
        """Also when nothing but a table, a header or a property is another one, and when a script saved it and left its dates."""
        import docx
        old, _ = self.files()
        fresh = old.read_bytes()

        def table(document):
            document.add_table(1, 1).cell(0, 0).text = "Manual correction."

        def header(document):
            document.sections[0].header.paragraphs[0].text = "Manual correction."

        def bold(document):
            document.paragraphs[4].runs[0].bold = not document.paragraphs[4].runs[0].bold

        def words(document):
            document.paragraphs[4].runs[0].text = "Manual correction."

        def a_property(document):
            document.core_properties.keywords = "for Contoso"

        self.assertEqual(self.module.state_of(old), "built")
        for change in (table, header, bold, words, a_property):
            with self.subTest(change=change.__name__):
                old.write_bytes(fresh)
                document = docx.Document(str(old))
                change(document)
                document.save(str(old))
                self.assertEqual(self.module.state_of(old), "changed")
        old.write_bytes(b"{\\rtf1 Mine.}")
        self.assertEqual(self.module.state_of(old), "changed")
        document = docx.Document(io.BytesIO(fresh))          # a file of another program that lost a byte in a part which nothing here reads
        document.core_properties.identifier = ""
        document.save(str(old))
        content = bytearray(old.read_bytes())
        content[content.index(b"word/styles.xml") + 60] ^= 255
        old.write_bytes(content)
        self.assertEqual(self.module.state_of(old), "damaged")
        document = docx.Document(io.BytesIO(fresh))          # 2.18.0 wrote no code; Word leaves another date of the last change
        document.core_properties.identifier = ""
        document.core_properties.modified = document.core_properties.created.replace(year=2030)
        document.save(str(old))
        self.assertEqual(self.module.state_of(old), "changed")
        old.write_bytes(fresh)
        document = docx.Document(str(old))
        table(document)
        document.save(str(old))
        before = self.there()
        done = self.build(resume(), "--docx", old)[0]
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"error: {old} was changed or saved in another program after the build", done.stderr)
        self.assertEqual({name: data for name, data in self.there().items() if name in before}, before)        # the PDF too

    def test_a_file_that_nobody_can_vouch_for_is_kept_beside_the_new_one(self):
        """Files of 2.18.0 have no code, a script that changed such a DOCX has left no other trace, and many programs make their PDFs
        with ReportLab, as the kit does: such a PDF was deleted without a word."""
        import docx
        from pypdf import PdfWriter
        from reportlab.pdfgen import canvas
        old, pdf = self.files()
        fresh = pdf.read_bytes()
        document = docx.Document(str(old))
        document.core_properties.identifier = ""
        document.save(str(old))
        mine = docx.Document()
        mine.add_paragraph("Mine.")
        producer = self.module.PDF_CODE.search(fresh)[0]
        plain = fresh.replace(producer, b"/Producer (ReportLab PDF Library - \\(opensource\\))".ljust(len(producer)))
        design = io.BytesIO()
        page = canvas.Canvas(design)
        page.setTitle("Jane Roe - Resume")
        page.drawString(72, 700, "My own layout, made by a script.")
        page.save()
        saved_again = io.BytesIO()
        PdfWriter(clone_from=io.BytesIO(fresh)).write(saved_again)
        at = fresh.index(b"/MediaBox") + 1
        for path, state, name, content in (
                (old, "unknown", "2.18.0", None), (old, "unknown", "a script", mine), (pdf, "unknown", "2.18.0", plain),
                (pdf, "unknown", "another script with ReportLab", design.getvalue()), (pdf, "unknown", "2.18.0, an update behind it", plain + b"\n%%EOF\n"),
                (pdf, "unknown", "an empty line in front", b"\n%PDF-1.4 of a web service"), (pdf, "changed", "one byte more", fresh + b"\n"),
                (pdf, "changed", "one byte another", fresh[:at] + b"m" + fresh[at + 1:]), (pdf, "changed", "saved by a script", saved_again.getvalue()),
                (pdf, "changed", "saved by PDFium", (fresh + b"\n").replace(b"/Producer (", b"/Producer("))):
            with self.subTest(file=path.suffix, name=name):
                for there in self.folder.glob("Jane_Roe_old*"):
                    there.unlink()
                if isinstance(content, bytes):
                    path.write_bytes(content)
                elif content:
                    content.save(str(path))
                content = path.read_bytes()
                self.assertEqual(self.module.state_of(path), state)
                kept = [self.folder / f"Jane_Roe_old{number}{path.suffix}" for number in ("", 2)]
                for one in kept:
                    path.write_bytes(content)
                    note = self.module.put_in_place(path, b"new")
                    self.assertIn(f"is {one} now", note)
                    self.assertIn("Show it to the user", note)
                self.assertEqual([one.read_bytes() for one in (path, *kept)], [b"new", content, content])

    def test_a_file_as_the_kit_wrote_it_gets_the_new_content(self):
        """Every new build of a resume; also a DOCX that a cloud has packed anew, and an empty file of a full disk. It stays the same file: a
        link that shares it, its rights and its tags go on. Where nothing can get another name, this still works."""
        old, pdf = self.files()
        with zipfile.ZipFile(old) as z:
            parts = {part.filename: z.read(part) for part in z.infolist()}
        with zipfile.ZipFile(old, "w", zipfile.ZIP_STORED) as z:
            for name in ("word/", "word/._document.xml", *reversed(parts)):          # and one that macOS has packed
                z.writestr(name, parts.get(name, b""))
        for path in (old, pdf):
            for content in (path.read_bytes(), b""):
                for new in (b"new", b"longer" * 100_000):
                    with self.subTest(file=path.suffix, size=len(content), new=len(new)), \
                            mock.patch.object(self.module, "step_aside", side_effect=PermissionError(1, "Operation not permitted")):
                        path.write_bytes(content)
                        same = path.stat().st_ino
                        self.assertEqual((self.module.state_of(path), self.module.put_in_place(path, new)), ("built", None))
                        self.assertEqual((path.read_bytes(), path.stat().st_ino), (new, same))
        self.assertEqual(sorted(self.there()), ["Jane_Roe.docx", "Jane_Roe.pdf"])

    def test_what_goes_wrong_in_the_middle_costs_nothing(self):
        """Another program saves its file at this moment, the disk is full, or the user presses Ctrl-C."""
        real, move, error = open, self.module.move, None

        def saved_meanwhile(path, new):
            if path.suffix == ".part":
                old.write_bytes(b"theirs")
            return move(path, new)

        def stopped_there(path, new):
            if path.suffix == ".part":
                raise error
            return move(path, new)

        class Failing(io.FileIO):                 # a disk with room for what is there and not for more, and with none at all after that
            failed = False

            def write(self, data):
                if not self.failed and bytes(data[:3]) == b"new":
                    super().write(b"n")
                    self.failed = True
                    raise error
                return super().write(data)

            def truncate(self, size=None):
                if self.failed and size > os.fstat(self.fileno()).st_size:
                    raise error
                return super().truncate(size)

        def failing(path, *mode, **how):
            return Failing(path, mode[0]) if mode and "+" in mode[0] else real(path, *mode, **how)

        full, stop = OSError(28, "No space left on device"), KeyboardInterrupt()
        for built, name, patch, error, ending in (
                ("built", "full", ("open", failing), full, SystemExit), ("built", "Ctrl-C", ("open", failing), stop, KeyboardInterrupt),
                ("built", "full, a longer one", ("open", failing), full, SystemExit),
                ("unknown", "full", ("move", stopped_there), full, SystemExit), ("unknown", "Ctrl-C", ("move", stopped_there), stop, KeyboardInterrupt),
                ("unknown", "saved", ("move", saved_meanwhile), None, SystemExit)):
            old = self.folder / f"Jane_Roe_{built}.pdf"
            mine = self.files()[1].read_bytes() if built == "built" else b"%PDF-1.4 mine"
            with self.subTest(file=built, name=name), mock.patch.object(self.module, patch[0], patch[1], create=True):
                old.write_bytes(mine)
                with self.assertRaises(ending) as stopped:
                    self.module.put_in_place(old, b"new" if "longer" not in name else mine + b"new")
                self.assertEqual(old.read_bytes(), b"theirs" if name == "saved" else mine)
                kept = list(self.folder.glob("*_old*"))
                self.assertEqual([path.read_bytes() for path in kept], [mine] if name == "saved" else [])
                if name == "saved":               # both are there, and the line names the one that has another name
                    self.assertIn(f"The file that was there is {kept[0].resolve()} now", str(stopped.exception))
                if "full" in name:
                    self.assertIn("No space left on device", str(stopped.exception))
                self.assertEqual(list(self.folder.glob(".*")), [])

    def test_a_save_in_the_same_moment_is_seen(self):
        """An editor puts its own new file under the name while the builder writes into the old one, which has no name any more."""
        old, _ = self.files()
        real = self.module.write_over

        def saved(path, data):
            answer = real(path, data)
            (self.folder / "theirs").write_bytes(b"theirs")
            os.replace(self.folder / "theirs", path)
            return answer

        with mock.patch.object(self.module, "write_over", saved), self.assertRaises(SystemExit) as stopped:
            self.module.put_in_place(old, b"new")
        self.assertIn("so it may hold a mixture - look what it holds", str(stopped.exception))
        self.assertEqual(old.read_bytes(), b"theirs")

    def test_a_save_while_the_script_looks_is_seen(self):
        """Two builds at once, or an editor: the file is looked at once more before it is written over."""
        old, pdf = self.files()
        another = pdf.read_bytes()
        for theirs, kept in ((b"%PDF-1.4 theirs", 1), (another, 0)):
            with self.subTest(kept=kept):
                old.write_bytes(b"")
                real, looks = self.module.state_of, []

                def saved(content):
                    looks.append(content)
                    if len(looks) == 1:
                        old.write_bytes(theirs)
                    return real(content)

                with mock.patch.object(self.module, "state_of", saved):
                    self.module.put_in_place(old, b"new")
                self.assertEqual((old.read_bytes(), [path.read_bytes() for path in self.folder.glob("*_old*")]), (b"new", [theirs] * kept))
                for path in self.folder.glob("*_old*"):
                    path.unlink()

    def test_the_line_about_an_old_file_comes_before_the_next_one_can_fail(self):
        """The new PDF was in place, the DOCX could not be written, and nothing named the PDF with the user's comments."""
        old, pdf = self.files()
        mine, said = self.commented(pdf), io.StringIO()
        with mock.patch.object(sys, "path", [str(BUILD.parent), *sys.path]), contextlib.redirect_stdout(said), \
                mock.patch.object(self.module, "write_over", lambda path, data: False if path.suffix == ".pdf" else self.fail_to_write()), \
                self.assertRaises(SystemExit) as stopped:
            self.module.put_both(pdf, io.BytesIO(b"new"), old, io.BytesIO(b"new"))
        kept = self.folder / "Jane_Roe_with_notes.pdf"
        self.assertEqual(kept.read_bytes(), mine)
        self.assertIn(f"it is {kept} now: read them", said.getvalue())
        self.assertIn(f"The PDF {pdf} is already the new one", str(stopped.exception))

    @staticmethod
    def fail_to_write():
        raise OSError(28, "No space left on device")

    def test_a_long_name_and_a_disk_without_rights_are_no_trouble(self):
        """A name of 250 signs has no room for "_old", which ended in a traceback; and where nobody can set rights every untouched file
        was called a possible correction."""
        for letter in "xя":
            with self.subTest(letter=letter):
                old = self.folder / ("Jane_Roe_" + letter * (242 if letter == "x" else 121) + ".pdf")
                try:
                    old.write_bytes(b"%PDF-1.4 mine")
                except OSError:
                    self.skipTest("this folder has no room for such a name")
                with mock.patch.object(self.module.shutil, "copymode", side_effect=PermissionError(1, "Operation not permitted")):
                    note = self.module.put_in_place(old, b"new")
                kept = [path for path in self.folder.iterdir() if path.name.endswith("_old.pdf")]
                self.assertEqual([path.read_bytes() for path in (old, *kept)], [b"new", b"%PDF-1.4 mine"])
                self.assertIn(kept[0].name, note)
                for path in (old, *kept):
                    path.unlink()

    def test_where_nothing_can_get_another_name_the_build_says_so(self):
        """Somebody's file is not written over, and it cannot be moved: a folder without the right to do so."""
        old = self.folder / "Jane_Roe.pdf"
        old.write_bytes(b"%PDF-1.4 mine")
        with mock.patch.object(self.module.os, "replace", side_effect=PermissionError(1, "Operation not permitted")), \
                self.assertRaises(SystemExit) as stopped:
            self.module.put_in_place(old, b"new")
        self.assertIn("it cannot get another name here (Operation not permitted) - give the new file another name", str(stopped.exception))
        self.assertEqual(self.there(), {"Jane_Roe.pdf": b"%PDF-1.4 mine"})

    def test_a_folder_in_which_nothing_can_be_deleted(self):
        """The new file was complete, and the script said that it could not be written; and a name that is all "suffix" never ended."""
        new = self.folder / "Jane_Roe.pdf"
        with mock.patch.object(self.module.os, "unlink", side_effect=PermissionError(13, "Permission denied")), \
                mock.patch.object(self.module.Path, "unlink", side_effect=PermissionError(13, "Permission denied")):
            self.assertIsNone(self.module.put_in_place(new, b"new"))
        self.assertEqual(new.read_bytes(), b"new")
        odd = self.folder / ("CV.Jane Roe " + "x" * 243)
        try:
            odd.write_bytes(b"mine")
        except OSError:
            self.skipTest("this folder has no room for such a name")
        with self.assertRaises(SystemExit) as stopped:
            self.module.put_in_place(odd, b"new")
        self.assertIn("give the new file another name", str(stopped.exception))
        self.assertEqual(odd.read_bytes(), b"mine")

    def test_behind_a_link_stands_the_file_itself(self):
        """The resume in the user's own notes, with a link to it in the package: the old one is kept where it is, not where the link is."""
        notes, link = (self.folder / "my notes").resolve(), self.folder / "Jane_Roe.pdf"
        notes.mkdir()
        (notes / "cv.pdf").write_bytes(b"%PDF-1.4 mine")
        try:
            link.symlink_to(notes / "cv.pdf")
        except OSError:
            self.skipTest("links need a privilege here")
        self.assertIn(f"is {notes / 'cv_old.pdf'} now", self.module.put_in_place(link, b"new"))
        self.assertEqual((link.is_symlink(), (notes / "cv.pdf").read_bytes(), (notes / "cv_old.pdf").read_bytes()), (True, b"new", b"%PDF-1.4 mine"))

    def test_an_empty_file_beside_it(self):
        """One that could not be removed is used again. A new one belongs to another build of the same moment: the user's file went into it, and the
        second build wrote its own over that."""
        old, empty = self.folder / "Jane_Roe.pdf", self.folder / "Jane_Roe_old.pdf"
        for age, name in ((0, "Jane_Roe_old2.pdf"), (3600, "Jane_Roe_old.pdf")):
            old.write_bytes(b"%PDF-1.4 mine")
            empty.write_bytes(b"")
            os.utime(empty, (time.time() - age, time.time() - age))
            with self.subTest(age=age):
                self.assertIn(f"{name} now", self.module.put_in_place(old, b"new"))
                self.assertEqual((self.folder / name).read_bytes(), b"%PDF-1.4 mine")
        for error, words in ((OSError(30, "Read-only file system"), "give another one"), (OSError(28, "No space left on device"), "make some space"), (OSError(5, "Input/output error"), "close it")):
            self.assertIn(words, self.module.refused(self.folder / "x.pdf", error))

    def test_a_name_that_is_taken_is_never_given_again(self):
        """On a disk with hard links and on one without them."""
        one, two = self.folder / "one.pdf", self.folder / "two.pdf"
        for links in (True, False):
            with self.subTest(links=links), (contextlib.nullcontext() if links else mock.patch.object(
                    self.module.os, "link", side_effect=OSError(45, "Operation not supported"))):
                one.write_bytes(b"one")
                two.write_bytes(b"two")
                with self.assertRaises(FileExistsError):
                    self.module.move(one, two)
                self.assertEqual(self.there(), {"one.pdf": b"one", "two.pdf": b"two"})
                two.unlink()
                self.module.move(one, two)
                self.assertEqual(self.there(), {"two.pdf": b"one"})
                two.unlink()

    def test_places_where_no_file_can_stand_are_named_before_the_build(self):
        """A folder, and one name for both files: the first was "another program saved it", the second left only a DOCX called .pdf."""
        (self.folder / "pack").mkdir()
        old, pdf = self.files()
        for pdf_path, docx_path, said in ((self.folder / "pack", None, "is a folder or no plain file"), (pdf, pdf, "need two names"),
                                          ("", None, "needs a name"), (pdf, pdf.with_name("JANE_ROE.pdf"), "need two names"),
                                          (pdf, self.folder / "pack", "is a folder or no plain file")):
            with self.subTest(said=said), self.assertRaises(SystemExit) as stopped:
                self.module.check_places(str(pdf_path), docx_path and str(docx_path), "the resume JSON")
            self.assertIn(said, str(stopped.exception))
        with mock.patch.object(self.module, "state_of", side_effect=PermissionError(13, "Permission denied")), \
                self.assertRaises(SystemExit) as stopped:
            self.module.check_places(str(pdf), str(old), "the resume JSON")
        self.assertIn(f"cannot write {old} (Permission denied)", str(stopped.exception))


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

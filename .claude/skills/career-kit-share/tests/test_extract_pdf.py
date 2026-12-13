"""extract_pdf.py: the text of a LinkedIn "Save to PDF" export or a resume becomes profile.md.

The PDFs are written by hand below (Helvetica text at fixed positions), so most tests need only
the package the script needs itself: pdfplumber. The ligature test draws its PDF with reportlab
and one of the fonts the kit embeds, and skips itself without them."""
import hashlib
import re
import struct
import tempfile
import unittest
from pathlib import Path

from _kit import has, load, run, script

SCRIPT = script("career-profile-review", "extract_pdf.py")
BUILD_RESUME = script("career-resume-tailor", "build_resume.py")

LETTER = (612, 792)
A4 = (595, 842)
SIDE_X, MAIN_X, TOP, PITCH = 22, 223, 730, 15       # a LinkedIn export: narrow left column, main column

SIDEBAR = ["Contact", "jane.roe@example.com", "www.linkedin.com/in/jane-roe-", "example (LinkedIn)",
           "Top Skills", "Design Systems", "Figma", "Prototyping", "Languages", "English (Native or Bilingual)",
           "Certifications", "Northwind UX Certificate", "Contoso Certified Usability"]
MAIN_1 = ["Jane Roe", "Senior Product Designer | Design Systems | Figma, Prototyping", "Lisbon, Portugal", "Summary",
          "Product designer with sixteen years in consumer and retail apps. I build",
          "design systems that teams use on every screen.", "Experience", "Northwind",
          "Senior Product Designer", "June 2019 - Present (7 years 7 months)",
          "Built the design system in Figma with two product teams."]
MAIN_2 = ["Contoso", "Product Designer", "October 2014 - May 2019 (4 years 8 months)",
          "Redesigned the product pages; ran usability studies with shoppers.", "Education", "Contoso University",
          "Bachelor's degree, Interaction Design (2006 - 2010)"]


# ---------------------------------------------------------------- a very small PDF writer

PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def rc4(key, data):
    box, j, out = list(range(256)), 0, bytearray()
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) % 256
        box[i], box[j] = box[j], box[i]
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + box[i]) % 256
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) % 256])
    return bytes(out)


def md5(data):
    return hashlib.md5(data, usedforsecurity=False).digest()


def column(x, lines, top=TOP):
    return [(x, top - PITCH * i, line) for i, line in enumerate(lines)]


def make_pdf(pages, size=LETTER, origin=(0, 0), user_password=None, image_only=False):
    """PDF bytes. pages: one list of (x, y, text) per page, drawn in 10 pt Helvetica; x and y are
    measured from the bottom left corner of the visible page. origin moves the MediaBox away from
    (0, 0); user_password encrypts the file (standard handler, 40-bit RC4)."""
    file_id = md5(repr(pages).encode("utf-8"))
    key = None
    if user_password is not None:
        def padded(password):
            return (password.encode("latin-1") + PAD)[:32]
        owner_entry = rc4(md5(padded("owner-" + user_password))[:5], padded(user_password))
        key = md5(padded(user_password) + owner_entry + struct.pack("<i", -64) + file_id)[:5]
        user_entry = rc4(key, PAD)

    objects = {1: None, 2: None,
               3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"}
    streams = {}

    def add(body, stream=None):
        number = len(objects) + 1
        objects[number] = body
        if stream is not None:
            streams[number] = stream
        return number

    image = add(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                b"/BitsPerComponent 8 /Length 1 >>", b"\x80") if image_only else None
    ox, oy = origin
    box = f"[{ox} {oy} {ox + size[0]} {oy + size[1]}]"
    kids = []
    for texts in pages:
        if image_only:
            content = f"q {size[0]} 0 0 {size[1]} {ox} {oy} cm /Im1 Do Q\n".encode("ascii")
        else:
            content = b""
            for x, y, text in texts:
                raw = text.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                content += f"BT /F1 10 Tf {x + ox} {y + oy} Td (".encode("ascii") + raw + b") Tj ET\n"
        stream = add(f"<< /Length {len(content)} >>".encode("ascii"), content)
        resources = "/Font << /F1 3 0 R >>" + (f" /XObject << /Im1 {image} 0 R >>" if image else "")
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox {box} /Resources << {resources} >> "
                        f"/Contents {stream} 0 R >>".encode("ascii")))
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = (f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
                  .encode("ascii"))
    encrypt = None
    if key:
        encrypt = add(f"<< /Filter /Standard /V 1 /R 2 /O <{owner_entry.hex()}> /U <{user_entry.hex()}> "
                      f"/P -64 >>".encode("ascii"))

    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode("ascii") + objects[number]
        if number in streams:
            data = streams[number]
            if key:
                data = rc4(md5(key + struct.pack("<I", number)[:3] + b"\x00\x00")[:10], data)
            out += b"\nstream\n" + data + b"\nendstream"
        out += b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    for number in sorted(objects):
        out += f"{offsets[number]:010d} 00000 n \n".encode("ascii")
    trailer = f"/Size {len(objects) + 1} /Root 1 0 R /ID [<{file_id.hex()}> <{file_id.hex()}>]"
    if encrypt:
        trailer += f" /Encrypt {encrypt} 0 R"
    out += f"trailer\n<< {trailer} >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    return bytes(out)


def linkedin_export(sidebar_on_page_2=(), **kw):
    """Two pages in the layout of a LinkedIn "Save to PDF" export."""
    def footer(n):
        return [(380, 30, f"Page {n} of 2")]
    return make_pdf([column(SIDE_X, SIDEBAR) + column(MAIN_X, MAIN_1) + footer(1),
                     column(SIDE_X, list(sidebar_on_page_2)) + column(MAIN_X, MAIN_2) + footer(2)], **kw)


def sections(markdown):
    """{"Page 1 - left column": [lines], ...} in the order of the file."""
    out, current = {}, None
    for line in markdown.splitlines():
        if line.startswith("## "):
            current = out.setdefault(line[3:], [])
        elif current is not None and line.strip():
            current.append(line)
    return out


def kit_font():
    """The regular font file the kit embeds on this machine, or None."""
    try:
        return load(BUILD_RESUME, "kit_build_resume_for_extract").find_fonts(None)[1]
    except SystemExit:
        return None


@unittest.skipUnless(has("pdfplumber"), "needs pdfplumber")
class ExtractPdf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        self.folder = self.project / "career" / "reviews" / "2026-01-15_jane-roe"
        (self.folder / "source").mkdir(parents=True)

    def source(self, data, name="Profile.pdf"):
        path = self.folder / "source" / name
        path.write_bytes(data)
        return path

    def run_script(self, *args):
        return run(SCRIPT, *args, cwd=self.project)

    def extract(self, data, *flags, name="Profile.pdf"):
        out = self.folder / "profile.md"
        result = self.run_script(self.source(data, name), out, *flags)
        return result, (out.read_text(encoding="utf-8") if out.is_file() else None)

    def assert_clean_error(self, result, *fragments):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(any(line.startswith("error: ") for line in result.stderr.splitlines()), result.stderr)
        for fragment in fragments:
            self.assertIn(fragment, result.stderr)
        self.assertFalse((self.folder / "profile.md").exists(), "a refused file must not leave profile.md")

    # ------------------------------------------------------------ the normal paths

    def test_linkedin_export_keeps_the_sidebar_apart_from_the_main_column(self):
        """A page with a narrow left column is split: sidebar first, then the main column, each in order."""
        result, md = self.extract(linkedin_export())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("warning", result.stdout)
        self.assertTrue(md.startswith("# Extracted from Profile.pdf\n"))
        parts = sections(md)
        self.assertEqual(list(parts), ["Page 1 - left column", "Page 1 - main column", "Page 2 - page"])
        self.assertEqual(parts["Page 1 - left column"], SIDEBAR)
        self.assertEqual(parts["Page 1 - main column"], MAIN_1 + ["Page 1 of 2"])

    def test_page_without_a_left_column_is_read_whole(self):
        """Pages without an empty strip with text on both sides are read whole."""
        _, md = self.extract(linkedin_export())
        self.assertEqual(sections(md)["Page 2 - page"], MAIN_2 + ["Page 2 of 2"])

    def test_left_column_that_runs_onto_the_next_page_is_kept_apart_there_too(self):
        """A sidebar that goes on over the page break is split from the main column on that page as well."""
        _, md = self.extract(linkedin_export(sidebar_on_page_2=["Contoso Certified Usability", "Analyst (CUA)"]))
        parts = sections(md)
        self.assertEqual(parts["Page 2 - left column"], ["Contoso Certified Usability", "Analyst (CUA)"])
        self.assertEqual(parts["Page 2 - main column"], MAIN_2 + ["Page 2 of 2"])

    # Until 2.11.0: a page was split only when both sides of the strip held three or more words, so one or
    # two words of the sidebar on the next page were glued to the main column's line at the same height -
    # "Analyst (CUA) Contoso", an employer line that is not in the profile.
    def test_one_or_two_words_left_in_the_sidebar_are_kept_apart(self):
        """The left column is kept apart on every page with text on both sides of the strip, even one word."""
        for leftover in (["Analyst (CUA)"], ["(CUA)"]):
            with self.subTest(leftover=leftover):
                result, md = self.extract(linkedin_export(sidebar_on_page_2=leftover))
                self.assertEqual(result.returncode, 0, result.stderr)
                parts = sections(md)
                self.assertEqual(list(parts), ["Page 1 - left column", "Page 1 - main column",
                                               "Page 2 - left column", "Page 2 - main column"])
                self.assertEqual(parts["Page 2 - left column"], leftover)
                self.assertEqual(parts["Page 2 - main column"], MAIN_2 + ["Page 2 of 2"])

    def test_column_gap_outside_the_left_half_does_not_split(self):
        """Only a strip between 15% and 50% of the width splits a page: a right-hand column is read with the page."""
        texts = column(60, ["Jane Roe", "Product designer with sixteen years in consumer and retail apps; I build",
                            "design systems that teams use on every screen and every release.",
                            "Northwind, 2019 - Present"])
        texts += column(430, ["Skills", "Figma Prototyping Research", "Languages", "English"])
        _, md = self.extract(make_pdf([texts]))
        self.assertEqual(list(sections(md)), ["Page 1 - page"])
        self.assertIn("Jane Roe Skills", md.splitlines())

    def test_summary_line_reports_characters_and_pages(self):
        """The script prints where the text went, how many characters and how many pages."""
        result, md = self.extract(linkedin_export())
        found = re.search(r"^text: .*profile\.md \((\d+) characters from 2 page\(s\)\)$", result.stdout, re.M)
        self.assertIsNotNone(found, result.stdout)
        self.assertEqual(int(found.group(1)), sum(len("\n".join(lines)) for lines in sections(md).values()))

    def test_no_split_reads_every_page_whole(self):
        """--no-split never cuts a page into columns."""
        result, md = self.extract(linkedin_export(), "--no-split")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(sections(md)), ["Page 1 - page", "Page 2 - page"])
        self.assertIn("Contact Jane Roe", md)               # the two columns interleave line by line

    def test_date_column_resume_default_and_no_split(self):
        """A resume with the dates in a left column: split by default, dates next to the jobs with --no-split."""
        jobs = [("2019 - Present", "Senior Product Designer, Northwind"), ("2014 - 2019", "Product Designer, Contoso"),
                ("2010 - 2014", "Junior Product Designer, Fabrikam")]
        texts = [(160, 780, "Jane Roe, Lisbon, Portugal")]
        for i, (dates, title) in enumerate(jobs):
            texts += [(50, 740 - 30 * i, dates), (160, 740 - 30 * i, title)]
        pdf = make_pdf([texts], size=A4)
        _, split = self.extract(pdf)
        self.assertEqual(sections(split)["Page 1 - left column"], [dates for dates, _ in jobs])
        _, whole = self.extract(pdf, "--no-split")
        for dates, title in jobs:
            self.assertIn(f"{dates} {title}", whole)

    def test_page_that_does_not_start_at_zero_is_split_too(self):
        """A MediaBox that does not start at (0, 0) gives the same columns."""
        _, md = self.extract(linkedin_export(origin=(300, 500)))
        parts = sections(md)
        self.assertEqual(parts["Page 1 - left column"], SIDEBAR)
        self.assertEqual(parts["Page 1 - main column"], MAIN_1 + ["Page 1 of 2"])

    def test_non_ascii_text_and_file_name_are_written_as_utf8(self):
        """Accented letters, dashes and a non-Latin file name come through; the output is UTF-8."""
        lines = (["Zoë Roe", "Café manager – naïve résumé · Señor", "Straße 5, Malmö"]
                 + ["More text to pass the size check."] * 9)
        result, md = self.extract(make_pdf([column(72, lines)]), name="Профіль Zoë.pdf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("# Extracted from Профіль Zoë.pdf", md)
        for line in lines[:3]:
            self.assertIn(line, md.splitlines())

    def test_output_folder_is_created(self):
        """The folder of the output file is created when it does not exist."""
        out = self.project / "career" / "reviews" / "new folder" / "deeper" / "profile.md"
        result = self.run_script(self.source(linkedin_export()), out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(out.is_file())

    def test_rerun_replaces_the_output(self):
        """A second run writes the new text over the old profile.md."""
        out = self.folder / "profile.md"
        out.write_text("old notes that must go\n" * 50, encoding="utf-8")
        result, md = self.extract(linkedin_export())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("old notes", md)

    @unittest.skipUnless(has("reportlab"), "needs reportlab")
    def test_ligatures_come_out_as_plain_letters(self):
        """The fi and fl ligatures of a typeset resume come out as the letters f-i and f-l."""
        font = kit_font()
        if font is None:
            self.skipTest("none of the fonts the kit embeds is installed")
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
        probe = TTFont("LigatureProbe", str(font))
        if not {0xFB01, 0xFB02} <= set(probe.face.charToGlyph):
            self.skipTest("the font found on this machine has no ligature glyphs")
        pdfmetrics.registerFont(probe)
        path = self.folder / "source" / "Typeset.pdf"
        page = canvas.Canvas(str(path))
        lines = ["Certi\ufb01ed of\ufb01ce work\ufb02ow at Northwind"] + ["Product Designer, design systems."] * 10
        for i, line in enumerate(lines):
            page.setFont("LigatureProbe", 10)
            page.drawString(72, 760 - 14 * i, line)
        page.showPage()
        page.save()
        out = self.folder / "profile.md"
        result = self.run_script(path, out)
        self.assertEqual(result.returncode, 0, result.stderr)
        md = out.read_text(encoding="utf-8")
        self.assertIn("Certified office workflow at Northwind", md.splitlines())
        self.assertNotRegex(md, "[\ufb00-\ufb06]")

    # ------------------------------------------------------------ files that cannot be used

    def test_page_without_text_gives_a_warning_not_an_error(self):
        """An empty page is written as "(no text)" and the scan warning is printed."""
        result, md = self.extract(make_pdf([[]]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("(no text)", md)
        self.assertIn("warning: almost no text", result.stdout)
        self.assertIn("0 characters from 1 page(s)", result.stdout)

    def test_image_only_pdf_gives_the_scan_warning(self):
        """A scan (pages that hold only an image) gives the warning that asks for another source."""
        result, md = self.extract(make_pdf([[], []], image_only=True))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(md.count("(no text)"), 2)
        self.assertIn("warning: almost no text - the PDF may be a scan", result.stdout)

    def test_password_protected_pdf_is_refused_with_a_message(self):
        """A file that needs a password ends with one clear line and writes nothing."""
        result, _ = self.extract(linkedin_export(user_password="secret"))
        self.assert_clean_error(result, "password-protected")

    def test_pdf_encrypted_without_an_open_password_is_read(self):
        """Encryption that only sets permissions (no password to open) does not stop the extraction."""
        result, md = self.extract(linkedin_export(user_password=""))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sections(md)["Page 1 - left column"], SIDEBAR)

    def test_file_that_is_not_a_pdf_is_refused_with_a_message(self):
        """A text, HTML or zip file with a .pdf name ends with one clear line, not a traceback."""
        for name, data in (("text", "Jane Roe\nSenior Product Designer\n".encode("utf-8")),
                           ("html", b"<!DOCTYPE html><html><body>Jane Roe</body></html>"),
                           ("zip", b"PK\x03\x04" + bytes(100))):
            with self.subTest(name):
                result, _ = self.extract(data)
                self.assert_clean_error(result, "cannot read Profile.pdf")

    def test_empty_file_is_refused_with_a_message(self):
        """A zero-byte file ends with one clear line."""
        result, _ = self.extract(b"")
        self.assert_clean_error(result, "cannot read Profile.pdf")

    def test_cut_off_pdf_is_refused_with_a_message(self):
        """A download that stopped half way ends with one clear line."""
        data = linkedin_export()
        result, _ = self.extract(data[:len(data) // 2])
        self.assert_clean_error(result, "damaged")

    def test_missing_file_is_refused_with_a_message(self):
        """A path that does not exist is reported as "file not found"."""
        result = self.run_script(self.folder / "source" / "nothing.pdf", self.folder / "profile.md")
        self.assert_clean_error(result, "file not found")

    # Until 2.11.0: only opening the file was guarded; damage that pdfminer meets while it reads a page -
    # here a broken font dictionary - ended in a PdfminerException traceback.
    def test_damage_found_while_reading_a_page_is_refused_with_a_message(self):
        """A damaged file ends with one clear line and writes nothing, wherever pdfminer finds the damage."""
        import pdfplumber
        good = make_pdf([column(72, MAIN_1 + MAIN_2)])
        needle = b"/Encoding /WinAnsiEncoding"
        bad = good.replace(needle, b"/Encoding".ljust(len(needle)))     # same length: the xref stays valid
        probe = self.source(bad, "probe.pdf")
        try:
            with pdfplumber.open(probe) as pdf:
                pdf.pages[0].extract_text()
        except Exception:
            pass
        else:
            self.skipTest("this pdfminer reads the damaged page without an error")
        for flags in ((), ("--no-split",)):
            with self.subTest(flags=flags):
                result, _ = self.extract(bad, *flags)
                self.assert_clean_error(result, "cannot read Profile.pdf", "damaged")


if __name__ == "__main__":
    unittest.main()

"""build_plan.py: plan.json becomes a PDF to read and a DOCX to copy from, and every paste text is
counted against its LinkedIn field.

Each test writes a plan for "Jane Roe" into a temporary project and runs the script there. Most
refusals need nothing but Python; the tests that build files skip themselves without reportlab
(and python-docx or pypdfium2 where they read the files back) or without one of the fonts the kit
embeds. PDF text is read back with pypdfium2 and the DOCX with python-docx, the packages the
script itself uses."""
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from _kit import SKILLS, child_env, has, load, run, script

SCRIPT = script("career-profile-review", "build_plan.py")
EXAMPLE = SKILLS / "career-profile-review" / "assets" / "plan.example.json"
BUILD_RESUME = script("career-resume-tailor", "build_resume.py")
HEBREW = "\u05e9\u05dc\u05d5\u05dd"                  # "shalom": four letters, written right to left
ARABIC = "\u0645\u0631\u062d\u0628\u0627"            # "marhaba": five letters, written right to left
ROCKET = "\U0001F680"                               # outside the BMP: two UTF-16 code units
MATH_BOLD_A = "\U0001D400"                          # a "fancy font" letter, also outside the BMP
# Runs build_plan.py with the font folders replaced by the ones in STUB_FONT_DIRS (none when empty).
FONT_DIRS_STAND_IN = r'''
import importlib.util, os, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("build_plan", sys.argv[1])
module = importlib.util.module_from_spec(spec)
sys.argv = sys.argv[1:]
spec.loader.exec_module(module)
import build_resume
build_resume.font_dirs = lambda: [Path(p) for p in os.environ.get("STUB_FONT_DIRS", "").split(os.pathsep) if p]
module.main()
'''


def kit_fonts():
    """(regular, bold): the font files build_plan.py embeds on this machine, or None if it has none."""
    try:
        found = load(BUILD_RESUME, "kit_build_resume_for_plan").find_fonts(None)
    except SystemExit:
        return None
    return found[1], found[2]


FONTS = kit_fonts()
CAN_PDF = FONTS is not None and has("reportlab")
needs_pdf = unittest.skipUnless(CAN_PDF, "needs reportlab and one of the fonts the kit embeds")
needs_pdf_text = unittest.skipUnless(CAN_PDF and has("pypdfium2"), "needs reportlab, a font and pypdfium2")
needs_docx = unittest.skipUnless(CAN_PDF and has("docx"), "needs reportlab, a font and python-docx")
needs_all = unittest.skipUnless(CAN_PDF and has("docx", "pypdfium2"),
                                "needs reportlab, a font, python-docx and pypdfium2")


def plan_with(*blocks, **top):
    plan = {"title": "LinkedIn: profile update plan", "person": "Jane Roe",
            "sections": [{"heading": "1. Top card", "blocks": list(blocks)}]}
    plan.update(top)
    return plan


def paste(text, limit=2600, label="Recommended"):
    return {"type": "paste", "label": label, "limit": limit, "text": text}


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def squash(text):
    return re.sub(r"\s+", "", text)


def pdf_pages(path):
    """[(width, height, text, [(character, left edge, right edge), ...]), ...]: one entry per page."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(path))
    out = []
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            textpage = page.get_textpage()
            chars = []
            for i in range(textpage.count_chars()):
                left, _, right, _ = textpage.get_charbox(i)
                if right > left:                      # line breaks and other generated characters have no box
                    chars.append((textpage.get_text_range(i, 1), left, right))
            out.append((page.get_width(), page.get_height(), textpage.get_text_bounded(), chars))
            textpage.close()
            page.close()
    finally:
        pdf.close()
    return out


def pdf_text(path):
    return "\n".join(page[2] for page in pdf_pages(path))


def docx_items(path):
    """The DOCX body in reading order: ("p", text) for a paragraph, ("cell", text) for a table cell."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(str(path))
    out = []
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            out.append(("p", Paragraph(child, doc).text))
        elif child.tag.endswith("}tbl"):
            for row in Table(child, doc).rows:
                for cell in row.cells:
                    out.append(("cell", "\n".join(p.text for p in cell.paragraphs)))
    return out


def docx_text(path):
    return "\n".join(text for _, text in docx_items(path))


class BuildPlanCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        self.folder = self.project / "career" / "reviews" / "2026-01-15_jane-roe"
        self.folder.mkdir(parents=True)
        self.pdf = self.folder / "Jane_Roe_LinkedIn_update_plan.pdf"
        self.docx = self.folder / "Jane_Roe_LinkedIn_update_plan.docx"
        self.preview = self.folder / "preview"

    def run_script(self, *args, **env):
        return run(SCRIPT, *args, cwd=self.project, env=child_env(**env))

    def run_with_font_dirs(self, font_dirs, *args):
        """Run build_plan.py as on a machine whose font folders are exactly font_dirs."""
        helper = self.project / "font_dirs_stand_in.py"
        helper.write_text(FONT_DIRS_STAND_IN, encoding="utf-8")
        return run(helper, SCRIPT, *args, cwd=self.project,
                   env=child_env(STUB_FONT_DIRS=os.pathsep.join(map(str, font_dirs))))

    def write_plan(self, plan, raw=None):
        path = self.folder / "plan.json"
        path.write_bytes(raw if raw is not None else json.dumps(plan, ensure_ascii=False, indent=1).encode("utf-8"))
        return path

    def build(self, plan, *extra, docx=False, preview=False, raw=None):
        args = [self.write_plan(plan, raw), self.pdf]
        if docx:
            args += ["--docx", self.docx]
        if preview:
            args += ["--preview", self.preview]
        return self.run_script(*args, *extra)

    def assert_built(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("error: ", result.stderr)
        self.assertEqual(self.pdf.read_bytes()[:5], b"%PDF-")

    def assert_refused(self, result, *fragments):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(any(line.startswith("error: ") for line in result.stderr.splitlines()), result.stderr)
        for fragment in fragments:
            self.assertIn(fragment, result.stderr)
        self.assertFalse(self.pdf.exists(), "a refused plan must not leave a PDF")
        self.assertFalse(self.docx.exists(), "a refused plan must not leave a DOCX")

    def summary(self, result, start):
        lines = [line for line in result.stdout.splitlines() if line.startswith(start)]
        self.assertEqual(len(lines), 1, result.stdout)
        return lines[0]


class NormalPaths(BuildPlanCase):
    @needs_all
    def test_example_plan_builds_pdf_docx_and_previews(self):
        """The documented command turns the example plan into a PDF, a DOCX and one PNG per page."""
        result = self.run_script(EXAMPLE, self.pdf.relative_to(self.project), "--docx",
                                 self.docx.relative_to(self.project), "--preview",
                                 self.preview.relative_to(self.project))
        self.assert_built(result)
        self.assertTrue(zipfile.is_zipfile(self.docx))
        pages = len(pdf_pages(self.pdf))
        previews = {p.name for p in self.preview.iterdir()}
        self.assertEqual(previews, {f"plan_page_{i}.png" for i in range(1, pages + 1)})
        for name in previews:
            self.assertEqual((self.preview / name).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertIn(f"({pages} page(s))", self.summary(result, "previews: "))
        self.summary(result, "pdf: ")
        self.summary(result, "docx: ")

    @needs_pdf
    def test_every_paste_block_is_printed_with_its_count(self):
        """After a build the script lists every paste block: section, label, characters / limit."""
        result = self.build(example())
        self.assert_built(result)
        expected = [f"  {s['heading']} | {b['label']} · {len(b['text']):,} / {b['limit']:,} characters"
                    for s in example()["sections"] for b in s["blocks"] if b["type"] == "paste"]
        self.assertTrue(expected)
        lines = result.stdout.splitlines()
        start = lines.index("paste blocks:")
        self.assertEqual(lines[start + 1:start + 1 + len(expected)], expected)

    @needs_all
    def test_every_block_type_builds_with_the_optional_fields_left_out(self):
        """All eight block types work without meta, subtitle, footer, intro, label and widths."""
        plan = plan_with(
            {"type": "text", "text": "Plain words here."},
            {"type": "subheading", "text": "Subheading words"},
            {"type": "where", "text": "Pencil in the top card"},
            {"type": "now", "text": "current headline"},
            {"type": "paste", "limit": 220, "text": "recommended headline"},
            {"type": "bullets", "items": ["first bullet", "second bullet"]},
            {"type": "table", "columns": ["#", "Change"], "rows": [["1", "first cell"], [2, None]]},
            {"type": "note", "text": "a muted remark"})
        self.assert_built(self.build(plan, docx=True))
        in_pdf, in_docx = squash(pdf_text(self.pdf)), squash(docx_text(self.docx))
        for piece in ("LinkedIn: profile update plan", "Jane Roe", "1. Top card", "Plain words here.",
                      "Subheading words", "Where: Pencil in the top card", "Now", "current headline",
                      "20 / 220 characters", "recommended headline", "first bullet", "second bullet", "Change",
                      "first cell", "a muted remark"):
            self.assertIn(squash(piece), in_pdf, piece)
            self.assertIn(squash(piece), in_docx, piece)
        self.assertIn(squash("LinkedIn: profile update plan · Jane Roe Page 1"), in_pdf)   # the default footer

    @needs_all
    def test_pdf_and_docx_hold_the_same_words(self):
        """The DOCX is the same plan as the PDF: the same words, line breaks in explanations included."""
        extra = plan_with({"type": "text", "text": "First line of a note\nsecond line, **bold** part"},
                          {"type": "bullets", "items": ["item with\na break"]},
                          {"type": "table", "columns": ["#", "Why"], "rows": [["1", "two\nlines"]]})
        for name, plan in (("example", example()), ("line breaks", extra)):
            with self.subTest(plan=name):
                self.assert_built(self.build(plan, docx=True))
                from docx import Document
                footer = Document(str(self.docx)).sections[0].footer.paragraphs[0].text
                pages = len(pdf_pages(self.pdf))
                skip = set(footer.split()) | {"Page", "•"} | {str(i) for i in range(1, pages + 1)}
                in_pdf = sorted(w for w in pdf_text(self.pdf).split() if w not in skip)
                in_docx = sorted(w for w in docx_text(self.docx).split() if w not in skip)
                self.assertEqual(in_pdf, in_docx)
        self.assertEqual(footer, f"{extra['title']} · {extra['person']}")

    @needs_docx
    def test_paste_text_is_verbatim_in_the_docx(self):
        """A paste text reaches the DOCX unchanged, in one box, and its count is the length of that text."""
        text = ("UX designer with 6 years.\n\nWHAT I DO\n• Figma and user research\n•  two  spaces inside\n"
                "    indented line\n\ttab line\n\n\nR&D <b>not bold</b> **stars** 5 > 3 [city]")
        result = self.build(plan_with(paste(text)), docx=True)
        self.assert_built(result)
        items = docx_items(self.docx)
        self.assertEqual([value for kind, value in items if kind == "cell"], [text])
        self.assertIn(("p", f"Recommended · {len(text):,} / 2,600 characters"), items)
        self.assertIn(f"Recommended · {len(text):,} / 2,600 characters", result.stdout)

    @needs_all
    def test_markup_characters_are_printed_literally(self):
        """& < > and tags in any text are text, not markup, in the PDF and in the DOCX."""
        sample = 'R&D <b>x</b> a<b & "q" <br/> &amp; &nbsp; <font color="red">r</font> 5 > 3'
        plan = plan_with(
            {"type": "text", "text": f"text {sample}"}, {"type": "where", "text": f"where {sample}"},
            {"type": "now", "text": f"now {sample}"}, paste(f"paste {sample}", label=f"label {sample}"),
            {"type": "bullets", "items": [f"item {sample}"]}, {"type": "subheading", "text": f"sub {sample}"},
            {"type": "table", "columns": [f"col {sample}"], "rows": [[f"cell {sample}"]]},
            {"type": "note", "text": f"note {sample}"},
            title="Title R&D <b>", person="Jane Roe &amp;", subtitle=f"st {sample}", intro=[f"intro {sample}"])
        plan["sections"][0]["heading"] = f"1. Heading {sample}"
        self.assert_built(self.build(plan, docx=True))
        in_pdf, in_docx = squash(pdf_text(self.pdf)), squash(docx_text(self.docx))
        for name in ("st", "intro", "1.Heading", "text", "where", "now", "label", "paste", "item", "sub", "col",
                     "cell", "note"):
            self.assertIn(name + squash(sample), in_pdf, name)
            self.assertIn(name + squash(sample), in_docx, name)
        for piece in ("TitleR&D<b>", "JaneRoe&amp;"):
            self.assertIn(piece, in_pdf)
            self.assertIn(piece, in_docx)

    @needs_all
    def test_bold_markup_works_in_texts_but_not_in_boxes(self):
        """**bold** is bold in a text block; "now" and "paste" boxes keep the asterisks."""
        plan = plan_with({"type": "text", "text": "Plain **strong words** here."},
                         {"type": "now", "text": "now **kept one**"}, paste("paste **kept two**"))
        self.assert_built(self.build(plan, docx=True))
        text = pdf_text(self.pdf)
        self.assertIn("Plain strong words here.", text)
        self.assertIn("now **kept one**", text)
        self.assertIn("paste **kept two**", text)
        from docx import Document
        paragraph = next(p for p in Document(str(self.docx)).paragraphs if p.text == "Plain strong words here.")
        self.assertEqual([(run.text, bool(run.bold)) for run in paragraph.runs],
                         [("Plain ", False), ("strong words", True), (" here.", False)])
        self.assertIn(("cell", "paste **kept two**"), docx_items(self.docx))

    @needs_pdf_text
    def test_cyrillic_explanations_and_translated_labels(self):
        """Explanations in the person's language and meta.labels are printed; no glyph warning."""
        plan = plan_with(
            {"type": "where", "text": "олівець у верхній картці, Заголовок"},
            {"type": "now", "text": "поточний текст: їдальня, ґанок, єдність"},
            paste("Senior UX Designer", limit=220, label="Рекомендовано"),
            {"type": "note", "text": "Чому: назва посади у стандартній формі."},
            title="LinkedIn: план оновлення профілю", intro=["Профіль уже має сильну основу."],
            meta={"labels": {"where": "Де", "now": "Зараз", "chars": "символів", "page": "Стор."}})
        result = self.build(plan)
        self.assert_built(result)
        self.assertNotIn("warning", result.stdout)
        text = squash(pdf_text(self.pdf))
        for piece in ("LinkedIn: план оновлення профілю", "Де: олівець у верхній картці, Заголовок", "Зараз",
                      "поточний текст: їдальня, ґанок, єдність", "Рекомендовано · 18 / 220 символів",
                      "Чому: назва посади у стандартній формі.", "Стор. 1"):
            self.assertIn(squash(piece), text, piece)

    @needs_pdf
    def test_character_the_font_lacks_gives_a_warning(self):
        """A character without a glyph in the embedded font is named in a warning; the build goes on."""
        result = self.build(plan_with({"type": "now", "text": "old headline 語"}))
        self.assert_built(result)
        self.assertIn("語", self.summary(result, "warning: the font has no glyph for"))

    @needs_pdf
    def test_placeholders_are_listed_once_sorted_and_only_from_paste_blocks(self):
        """The list of [placeholders] holds each one from the paste texts once; other blocks are left out."""
        plan = plan_with(
            {"type": "text", "text": "[Square brackets] are your data."},
            paste("Design system used by [N]+ people in [city]", limit=220),
            paste("Remote or hybrid in [city]; team of [N]; led [team size] designers"),
            {"type": "bullets", "items": ["Fill in [another one] or delete it."]},
            {"type": "now", "text": "[kept as it is]"})
        result = self.build(plan)
        self.assert_built(result)
        self.assertEqual(self.summary(result, "placeholders"),
                         "placeholders for the person to fill or delete: [N], [city], [team size]")

    @needs_pdf
    def test_no_placeholders_is_said_plainly(self):
        """Without placeholders in the paste texts the list reads "none"."""
        result = self.build(plan_with(paste("Senior UX Designer | Figma, user research")))
        self.assert_built(result)
        self.assertEqual(self.summary(result, "placeholders"), "placeholders for the person to fill or delete: none")

    @needs_pdf
    def test_text_exactly_at_the_limit_is_accepted(self):
        """A paste text as long as its limit builds, and the count shows limit / limit."""
        for limit in (100, 220, 2000, 2600):
            with self.subTest(limit=limit):
                result = self.build(plan_with(paste("a" * limit, limit=limit)))
                self.assert_built(result)
                self.assertIn(f"Recommended · {limit:,} / {limit:,} characters", result.stdout)

    @needs_pdf
    def test_plan_file_with_bom_and_crlf_is_read(self):
        """A plan saved by a Windows editor (UTF-8 with BOM, CRLF line ends) builds."""
        text = json.dumps(plan_with(paste("Senior UX Designer")), indent=1).replace("\n", "\r\n")
        self.assert_built(self.build(None, raw=b"\xef\xbb\xbf" + text.encode("utf-8")))

    @needs_all
    def test_paths_with_spaces_and_missing_folders(self):
        """Output paths with spaces work ("Quote paths with spaces"); missing folders are created."""
        base = self.project / "career" / "reviews" / "Jane Roe 2" / "new folder"
        pdf, docx, preview = base / "Jane Roe plan.pdf", base / "docx here" / "Jane Roe plan.docx", base / "pre view"
        result = self.run_script(self.write_plan(plan_with(paste("Senior UX Designer"))), pdf, "--docx", docx,
                                 "--preview", preview)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(pdf.is_file() and docx.is_file())
        self.assertEqual([p.name for p in preview.iterdir()], ["plan_page_1.png"])

    @needs_docx
    def test_folder_named_with_non_latin_letters(self):
        """A review folder named with the person's own letters takes the PDF and the DOCX."""
        base = self.project / "career" / "reviews" / "2026-01-15_жанна-ро"
        pdf, docx = base / "Жанна_Ро_LinkedIn_update_plan.pdf", base / "Жанна_Ро_LinkedIn_update_plan.docx"
        result = self.run_script(self.write_plan(plan_with(paste("Senior UX Designer"))), pdf, "--docx", docx)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pdf.read_bytes()[:5], b"%PDF-")
        self.assertTrue(zipfile.is_zipfile(docx))

    @needs_all
    def test_rebuild_replaces_the_files_and_removes_stale_previews(self):
        """A shorter rebuild overwrites the PDF and the DOCX and leaves no preview page of the longer one."""
        long_plan = plan_with(*[{"type": "text", "text": "word " * 700} for _ in range(4)], paste("first version"))
        self.assert_built(self.build(long_plan, docx=True, preview=True))
        self.assertGreater(len(list(self.preview.iterdir())), 1)
        (self.preview / "page_1.png").write_bytes(b"the resume checker's preview")
        self.assert_built(self.build(plan_with(paste("second version")), docx=True, preview=True))
        self.assertEqual(sorted(p.name for p in self.preview.iterdir()), ["page_1.png", "plan_page_1.png"])
        self.assertIn("second version", pdf_text(self.pdf))
        self.assertNotIn("first version", pdf_text(self.pdf))
        self.assertEqual([value for kind, value in docx_items(self.docx) if kind == "cell"], ["second version"])

    @needs_docx
    def test_a_plan_built_again_leaves_no_second_file(self):
        """Without its code every untouched PDF and DOCX would be kept beside the new one."""
        for text in ("First.", "Second."):
            done = self.build(plan_with(paste(text)), docx=True)
            self.assert_built(done)
            self.assertNotIn("note:", done.stdout)
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), sorted(["plan.json", self.pdf.name, self.docx.name]))

    @needs_docx
    def test_a_plan_that_somebody_has_corrected_is_not_written_over(self):
        """The DOCX is the one that the user opens and puts right before it goes to the other person."""
        import docx
        self.assert_built(self.build(plan_with(paste("First.")), docx=True))
        self.assert_built(self.build(plan_with(paste("Second.")), docx=True))
        document = docx.Document(str(self.docx))
        document.tables[0].cell(0, 0).text = "Put right by hand."
        document.save(str(self.docx))
        before = self.pdf.read_bytes(), self.docx.read_bytes()
        done = self.build(plan_with(paste("Third.")), docx=True)
        self.assertEqual((done.returncode, (self.pdf.read_bytes(), self.docx.read_bytes())), (1, before))
        self.assertIn("Bring the plan JSON in line with it", done.stderr)
        document.core_properties.identifier = ""            # as in one of 2.18.0: nothing tells what has been done to it
        document.save(str(self.docx))
        words = self.docx.read_bytes()
        done = self.build(plan_with(paste("Third.")), docx=True)
        self.assert_built(done)
        kept = self.docx.with_name(self.docx.stem + "_old.docx")
        self.assertIn(f"is {kept} now", done.stdout)
        self.assertEqual(kept.read_bytes(), words)
        self.assertIn("Third.", docx_text(self.docx))

    @needs_all
    def test_page_size_from_meta_and_from_the_flag(self):
        """meta.page_size chooses A4 or Letter for both files; --page-size wins over it."""
        from docx import Document
        plan = plan_with(paste("Senior UX Designer"), meta={"page_size": "letter"})
        self.assert_built(self.build(plan, docx=True))
        width, height = pdf_pages(self.pdf)[0][:2]
        self.assertEqual((round(width), round(height)), (612, 792))
        section = Document(str(self.docx)).sections[0]
        self.assertEqual((round(section.page_width.inches, 2), round(section.page_height.inches, 2)), (8.5, 11.0))
        result = self.build(plan, "--page-size", "A4")
        self.assert_built(result)
        width, height = pdf_pages(self.pdf)[0][:2]
        self.assertEqual((round(width), round(height)), (595, 842))
        self.assertIn("page: a4", self.summary(result, "pdf: "))

    @needs_pdf_text
    def test_long_url_and_long_word_stay_on_the_page(self):
        """Words longer than a line are broken in every kind of block; nothing runs past the margin."""
        # No hyphens in the URL: pdfium reports a hyphen at a line end as U+FFFE.
        url = "https://www.example.com/in/janeroe/" + "verylongpathsegment/" * 12 + "end"
        plan = plan_with({"type": "text", "text": f"See {url}"}, {"type": "now", "text": url}, paste(url),
                         {"type": "where", "text": url}, {"type": "subheading", "text": url},
                         {"type": "bullets", "items": [url]}, {"type": "note", "text": url},
                         {"type": "table", "columns": ["#", "Link"], "widths": [1, 3], "rows": [[url, url]]})
        self.assert_built(self.build(plan))
        for width, _, _, chars in pdf_pages(self.pdf):
            self.assertLessEqual(max(right for _, _, right in chars), width - 0.7 * 72 + 1)
        self.assertEqual(squash(pdf_text(self.pdf)).count(squash(url)), 9)

    @needs_pdf_text
    def test_long_table_continues_on_the_next_pages(self):
        """A table with many rows runs over several pages with every row in it and the header repeated."""
        rows = [[str(i), f"change{i:03d} " + "do this and that " * (1 + i % 5), "because " * (3 + i % 7)]
                for i in range(1, 121)]
        plan = plan_with({"type": "table", "columns": ["#", "What to do", "Why it matters"], "widths": [1, 6, 8],
                          "rows": rows})
        self.assert_built(self.build(plan))
        pages = pdf_pages(self.pdf)
        self.assertGreater(len(pages), 2)
        text = "\n".join(page[2] for page in pages)
        for i in range(1, 121):
            self.assertEqual(text.count(f"change{i:03d}"), 1)
        self.assertGreaterEqual(text.count("Why it matters"), len(pages) - 1)

    @needs_pdf_text
    def test_long_paste_box_continues_on_the_next_page(self):
        """A box that does not fit the rest of the page goes on overleaf; every line is printed once, in order."""
        lines = [f"• line{i:03d} of the text" for i in range(1, 91)]
        plan = plan_with({"type": "text", "text": "word " * 600}, paste("\n".join(lines)))
        self.assert_built(self.build(plan))
        pages = pdf_pages(self.pdf)
        self.assertGreater(len(pages), 1)
        found = re.findall(r"line(\d{3})", "\n".join(page[2] for page in pages))
        self.assertEqual(found, [f"{i:03d}" for i in range(1, 91)])

    @needs_pdf
    def test_fonts_are_found_in_a_linux_font_folder(self):
        """Liberation Sans or DejaVu Sans under /usr/share/fonts (any subfolder) is found and embedded."""
        for family, names in (("LiberationSans", ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf")),
                              ("DejaVuSans", ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"))):
            with self.subTest(family=family):
                fonts = self.project / family / "usr" / "share" / "fonts"
                folder = fonts / "truetype" / family.lower()
                folder.mkdir(parents=True)
                for source, name in zip(FONTS, names):
                    shutil.copyfile(source, folder / name)
                result = self.run_with_font_dirs([fonts], self.write_plan(plan_with(paste("Senior UX Designer"))),
                                                 self.pdf)
                self.assert_built(result)
                self.assertIn(f"(font: {family},", self.summary(result, "pdf: "))

    @needs_pdf
    def test_font_files_given_with_the_flag_are_embedded(self):
        """--font REGULAR BOLD is used instead of the fonts the script would look for."""
        result = self.build(plan_with(paste("Senior UX Designer")), "--font", *FONTS)
        self.assert_built(result)
        self.assertIn("(font: ResumeFont,", self.summary(result, "pdf: "))

    # Until 2.11.0: an emoji counted one character, so this text showed as "219 / 220".
    @needs_pdf
    def test_count_is_the_one_linkedin_shows(self):
        """A paste text is counted as LinkedIn's fields count it: an emoji is two characters."""
        result = self.build(plan_with(paste("a" * 218 + ROCKET, limit=220)))
        self.assert_built(result)
        self.assertIn("  1. Top card | Recommended · 220 / 220 characters", result.stdout.splitlines())

    # Until 2.11.0: a last line of spaces left a line break behind: it was counted, it was an empty
    # paragraph in the DOCX box, and 220 letters followed by "\n   " were refused as 221 characters.
    @needs_docx
    def test_blank_lines_around_a_paste_text_are_neither_counted_nor_copied(self):
        """Lines of spaces before and after a paste text are dropped: not counted, not in the DOCX box."""
        result = self.build(plan_with(paste("  \n \t\n" + "a" * 220 + "\n   \n  ", limit=220)), docx=True)
        self.assert_built(result)
        self.assertIn("Recommended · 220 / 220 characters", result.stdout)
        self.assertEqual([value for kind, value in docx_items(self.docx) if kind == "cell"], ["a" * 220])

    # Until 2.11.0: Hebrew and Arabic came out of the PDF with their letters in reverse order (Arabic also
    # unjoined), and nothing was said when the font had the glyphs.
    @needs_pdf
    def test_right_to_left_text_gives_a_warning(self):
        """Hebrew or Arabic, which the PDF draws left to right, is named in a warning; the build goes on."""
        for word in (HEBREW, ARABIC):
            with self.subTest(word=word):
                result = self.build(plan_with({"type": "text", "text": f"Why: {word}"},
                                              paste("Senior UX Designer")))
                self.assert_built(result)
                self.assertIn("(the DOCX is fine)", self.summary(result, "warning: right-to-left text"))
        result = self.build(plan_with({"type": "text", "text": "Why: plain words"}, paste("Senior UX Designer")))
        self.assert_built(result)
        self.assertNotIn("right-to-left", result.stdout)


class Refusals(BuildPlanCase):
    def test_text_one_over_the_limit_is_refused_and_nothing_is_written(self):
        """A paste text longer than its limit stops the build: section, label, length and limit are named."""
        plan = plan_with(paste("h" * 221, limit=220, label="Headline"), paste("a" * 2601, label=None),
                         paste("t" * 100, limit=100, label="Title"))
        result = self.run_script(self.write_plan(plan), self.pdf, "--docx", self.docx, "--preview", self.preview)
        self.assert_refused(result, "texts longer than their LinkedIn field",
                            '"Headline" in "1. Top card": 221 characters, limit 220',
                            '"paste" in "1. Top card": 2,601 characters, limit 2,600')
        self.assertNotIn("Title", result.stderr)
        self.assertFalse(self.preview.exists())

    def test_count_is_taken_after_line_ends_and_trailing_spaces_are_normalised(self):
        """CRLF and CR count as one character; spaces at line ends and line breaks at the end do not count."""
        for text in ("a" * 110 + "  \r\n" + "b" * 110 + " \t\r\n\r\n", "a" * 110 + "\r" + "b" * 110 + "\n\n"):
            with self.subTest(text=text[105:120]):
                self.assert_refused(self.build(plan_with(paste(text, limit=220))), "221 characters, limit 220")

    def test_plan_of_the_wrong_shape_is_refused_with_a_message(self):
        """Every mistake in the plan's shape ends with one "error:" line that names the place."""
        table = {"type": "table", "columns": ["a", "b"], "rows": [["1", "2"]]}
        cases = [
            ("top-level list", [1, 2], "must contain one JSON object"),
            ("no title", {"person": "Jane Roe", "sections": [{"heading": "h"}]}, '"title" must be non-empty text'),
            ("blank person", plan_with(person="  "), '"person" must be non-empty text'),
            ("meta as text", plan_with(meta="a4"), '"meta" must be an object'),
            ("unknown label", plan_with(meta={"labels": {"wher": "x"}}), '"meta.labels" may only contain'),
            ("empty label", plan_with(meta={"labels": {"where": " "}}), '"meta.labels" values must be non-empty'),
            ("page size", plan_with(meta={"page_size": "a5"}), 'page size must be "a4" or "letter", got "a5"'),
            ("subtitle number", plan_with(subtitle=5), '"subtitle" must be text'),
            ("intro object", plan_with(intro={"a": 1}), '"intro" must be a list of paragraphs'),
            ("no sections", plan_with(sections=[]), '"sections" must be a non-empty list'),
            ("section as text", plan_with(sections=["x"]), "sections[1] must be an object"),
            ("no heading", plan_with(sections=[{"blocks": []}]), "sections[1].heading must be non-empty text"),
            ("blocks as object", plan_with(sections=[{"heading": "h", "blocks": {"type": "text"}}]),
             "sections[1].blocks must be a list"),
            ("unknown type", plan_with({"type": "quote", "text": "x"}), 'sections[1].blocks[1]: "type" must be one of'),
            ("no type", plan_with({"text": "x"}), 'sections[1].blocks[1]: "type" must be one of'),
            ("type as number", plan_with({"type": 3, "text": "x"}), 'sections[1].blocks[1]: "type" must be one of'),
            ("block as text", plan_with("text"), 'sections[1].blocks[1]: "type" must be one of'),
            ("no text", plan_with({"type": "text", "text": "ok"}, {"type": "note"}),
             "sections[1].blocks[2].text must be non-empty text"),
            ("blank paste", plan_with({"type": "paste", "text": " \n "}), "blocks[1].text must be non-empty text"),
            ("bullets as text", plan_with({"type": "bullets", "items": "one"}), '"items" must be a non-empty list'),
            ("row length", plan_with({**table, "rows": [["1"]]}), "row 1 must be a list of 2 cells"),
            ("no columns", plan_with({"type": "table", "rows": [["1"]]}), '"columns" must be a non-empty list'),
            ("widths count", plan_with({**table, "widths": [1]}), '"widths" must be 2 positive numbers'),
            ("widths zero", plan_with({**table, "widths": [0, 1]}), '"widths" must be 2 positive numbers'),
            ("limit as text", plan_with({"type": "paste", "text": "x", "limit": "220"}),
             '"limit" must be a positive whole number'),
            ("limit zero", plan_with({"type": "paste", "text": "x", "limit": 0}),
             '"limit" must be a positive whole number'),
            ("label number", plan_with({"type": "paste", "text": "x", "limit": 5, "label": 5}), '"label" must be text'),
        ]
        for name, plan, message in cases:
            with self.subTest(name):
                self.assert_refused(self.build(plan, docx=True), message)

    def test_file_that_cannot_be_read_as_a_plan_is_refused_with_a_message(self):
        """A missing file, broken JSON and a non-UTF-8 file each end with one clear line."""
        self.assert_refused(self.run_script(self.folder / "nothing.json", self.pdf), "file not found")
        self.assert_refused(self.build(None, raw=b"{title: 1}"), "is not valid JSON")
        self.assert_refused(self.build(None, raw='{"title": "План"}'.encode("cp1251")), "is not UTF-8")

    def test_page_size_flag_is_checked(self):
        """--page-size accepts only a4 and letter."""
        self.assert_refused(self.build(plan_with(paste("x")), "--page-size", "legal"),
                            'page size must be "a4" or "letter", got "legal"')

    def test_machine_without_fonts_gets_a_clear_message(self):
        """With none of the fonts installed the script says which to install or to pass --font."""
        result = self.run_with_font_dirs([], self.write_plan(plan_with(paste("x"))), self.pdf, "--docx", self.docx)
        self.assert_refused(result, "no usable TrueType font found", "Liberation", "--font REGULAR.ttf BOLD.ttf")

    def test_font_file_that_does_not_exist_is_refused(self):
        """--font with a missing file ends with "font file not found"."""
        result = self.build(plan_with(paste("x")), "--font", self.folder / "no.ttf", self.folder / "no-bold.ttf")
        self.assert_refused(result, "font file not found")

    def test_resume_skill_must_be_next_to_this_one(self):
        """Without career-resume-tailor beside it the script says that it needs that skill."""
        alone = self.project / "alone" / ".claude" / "skills" / "career-profile-review"
        shutil.copytree(SKILLS / "career-profile-review", alone, ignore=shutil.ignore_patterns("__pycache__"))
        result = run(alone / "scripts" / "build_plan.py", EXAMPLE, self.pdf, cwd=self.project)
        self.assert_refused(result, "build_resume.py not found", "needs the career-resume-tailor skill next to it")

    @needs_pdf
    def test_block_taller_than_a_page_is_refused_with_a_message(self):
        """One table cell that cannot fit on a page ends with advice to split it, not a traceback."""
        plan = plan_with({"type": "table", "columns": ["#", "Why"], "widths": [1, 8],
                          "rows": [["1", "because of this " * 700]]})
        result = self.build(plan)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("error: a block does not fit on one page", result.stderr)

    # Until 2.11.0: the length was counted in code points, where an emoji or a "fancy font" letter is one;
    # 219 letters and an emoji showed as "220 / 220" and were built, though LinkedIn's fields count 221.
    def test_text_over_the_limit_by_linkedins_count_is_refused(self):
        """An emoji or another character outside the BMP counts two, as in LinkedIn's fields."""
        for name, extra in (("emoji", ROCKET), ("fancy font letter", MATH_BOLD_A)):
            with self.subTest(name):
                result = self.build(plan_with(paste("a" * 219 + extra, limit=220, label="Headline")))
                self.assert_refused(result, "texts longer than their LinkedIn field",
                                    '"Headline" in "1. Top card": 221 characters, limit 220')

    # Until 2.11.0: "limit" could be left out of a paste block; the text was then never checked, and a
    # 3,000-character About was built and listed as "3,000 characters".
    def test_paste_block_without_a_limit_is_refused(self):
        """Every paste block carries its field's limit; one without it (or with null) is refused."""
        for name, extra in (("left out", {}), ("null", {"limit": None})):
            with self.subTest(name):
                block = {"type": "paste", "label": "About", "text": "a" * 3000, **extra}
                self.assert_refused(self.build(plan_with(block), docx=True),
                                    'sections[1].blocks[1]: "limit" must be a positive whole number')

    # Until 2.11.0: a "type" given as a list or an object ended in a TypeError traceback (unhashable type).
    def test_type_given_as_a_list_or_an_object_is_refused(self):
        """A block whose "type" is a list or an object is refused like any other unknown type."""
        for kind in (["paste"], {"name": "paste"}):
            with self.subTest(type=kind):
                self.assert_refused(self.build(plan_with({"type": kind, "text": "x"})),
                                    'sections[1].blocks[1]: "type" must be one of')

    # Until 2.11.0: widths that leave a column narrower than its padding passed the check and ended in
    # reportlab's ValueError traceback ("flowable given negative availWidth").
    @needs_pdf
    def test_table_column_narrower_than_its_padding_is_refused(self):
        """Widths that leave a column narrower than its padding end with one "error:" line naming the column."""
        row = ["1", "New headline", "Recruiters search by title", "-"]
        for widths in ([1, 30, 30], [1, 20, 20, 20]):         # 7.9 pt on A4
            with self.subTest(widths=widths):
                plan = plan_with({"type": "table", "columns": ["#", "Change", "Why", "Note"][:len(widths)],
                                  "widths": widths, "rows": [row[:len(widths)]]})
                self.assert_refused(self.build(plan, docx=True), 'the table column "#" would be 7.9 pt wide',
                                    'give it a larger share in "widths"')
        self.assert_built(self.build(plan, "--page-size", "letter"))       # 8.2 pt on the wider page: enough

    # Until 2.11.0: --font was only checked for existence; a font with PostScript outlines (most .otf
    # files, the Noto CJK fonts) or a file that is no font ended in reportlab's TTFError traceback.
    @unittest.skipUnless(has("reportlab"), "needs reportlab")
    def test_font_that_cannot_be_embedded_is_refused_with_a_message(self):
        """--font with a file reportlab cannot embed ends with one "error:" line that names the file."""
        otf = self.folder / "NotoSans-Regular.otf"
        otf.write_bytes(b"OTTO" + bytes(600))            # the signature of a font with PostScript outlines
        text = self.folder / "Bold.ttf"
        text.write_text("not a font\n" * 50, encoding="utf-8")
        for font in (otf, text):            # build_resume.find_fonts refuses it first, build_plan would next
            with self.subTest(font=font.name):
                result = self.build(plan_with(paste("x")), "--font", font, font, docx=True)
                self.assert_refused(result, str(font), "TrueType", "--font")

    # Until 2.11.0: a rebuild whose DOCX could not be written (open in Word on Windows, read-only) replaced
    # the PDF first and then ended in a PermissionError traceback, leaving a PDF and a DOCX that differ.
    @needs_docx
    def test_output_that_cannot_be_written_stops_the_build_before_either_file_changes(self):
        """A PDF or DOCX that cannot be written (open in Word, read-only) is named; neither file changes."""
        self.assert_built(self.build(plan_with(paste("first version")), docx=True))
        before = {path: path.read_bytes() for path in (self.pdf, self.docx)}
        for locked in (self.docx, self.pdf):
            with self.subTest(locked=locked.name):
                os.chmod(locked, stat.S_IREAD)                 # stands in for the lock Word or a PDF reader holds
                self.addCleanup(os.chmod, locked, stat.S_IREAD | stat.S_IWRITE)
                if os.access(locked, os.W_OK):
                    self.skipTest("a read-only file can still be written here (running as root)")
                result = self.build(plan_with(paste("second version")), docx=True)
                os.chmod(locked, stat.S_IREAD | stat.S_IWRITE)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn(f"error: cannot write {locked} (", result.stderr)
                self.assertEqual({path: path.read_bytes() for path in before}, before)


if __name__ == "__main__":
    unittest.main()

"""outbox.py, extra_attachments: a file besides the resume (a portfolio, a work sample) in a message on
top of an application - a follow-up or a thank-you note.

The packages are built as in test_outbox.py (a LinkedIn message, which may go without the resume),
in folders named like a follow-up (<folder>_followup). The DOCX and PDF files are written by hand
with the standard library, so the DOCX tests run everywhere; reading a PDF needs pypdf, and those
tests skip themselves without it. The last test sends a thank-you e-mail with a real resume built by
build_resume.py and skips itself without reportlab, pypdf and pdfplumber.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tempfile
import textwrap
import unittest
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

import test_outbox as base
from _kit import has, load, run, script
from test_outbox import OUTBOX, read_json, write_json

TRACKER = script("career-apply", "tracker.py")
FOLLOWUP = "2026-01-10_northwind_product-designer_followup"
SAMPLE = "Northwind_Checkout_Redesign"
WORDS = ("The checkout redesign started with five usability sessions and a review of support tickets. "
         "The new flow cut the steps from seven to four, and the team shipped it in two releases. "
         "This overview shows the research notes, the flows before and after, and the final screens.")


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def make_docx(path, paragraphs=(WORDS,), core=None, app="<Application>Microsoft Office Word</Application>",
              links=(), comments=(), footer=None, embedded=False, body_xml="", parts=None, drop=(), stored=False):
    """A small DOCX written by hand: the body (paragraphs, then raw `body_xml`), an optional footer and comments,
    the document properties (core: element -> value; app: the inner XML of app.xml), external link targets, an
    embedded file, more parts (name -> text or bytes), parts left out (`drop`), and no compression (`stored`)."""
    w = W

    def paras(texts):
        return "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>' for t in texts)

    rels = ['<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'styles" Target="styles.xml"/>']
    rels += [f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
             f'hyperlink" Target="{escape(t)}" TargetMode="External"/>' for n, t in enumerate(links, 2)]
    core = {"dc:title": "Checkout redesign", "dc:creator": "Jane Roe", "cp:lastModifiedBy": "Jane Roe",
            **(core or {})}
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
                               'package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
                               '</Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                       'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                       'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document {w}><w:body>{paras(paragraphs)}'
                             f"{body_xml}</w:body></w:document>",
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
                                        f'openxmlformats.org/package/2006/relationships">{"".join(rels)}</Relationships>',
        "docProps/core.xml": '<?xml version="1.0" encoding="UTF-8"?><cp:coreProperties xmlns:cp="http://schemas.'
                             'openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/'
                             'elements/1.1/">' + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in core.items())
                             + "</cp:coreProperties>",
        "docProps/app.xml": '<?xml version="1.0" encoding="UTF-8"?><Properties xmlns="http://schemas.openxmlformats.'
                            f'org/officeDocument/2006/extended-properties">{app}</Properties>',
    }
    if comments:
        files["word/comments.xml"] = (f'<?xml version="1.0" encoding="UTF-8"?><w:comments {w}>'
                                      + "".join(f'<w:comment w:id="{n}" w:author="Jane Roe">{paras([c])}</w:comment>'
                                                for n, c in enumerate(comments)) + "</w:comments>")
    if footer:
        files["word/footer1.xml"] = f'<?xml version="1.0" encoding="UTF-8"?><w:ftr {w}>{paras([footer])}</w:ftr>'
    if embedded:
        files["word/embeddings/oleObject1.bin"] = "a spreadsheet"
    files.update(parts or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            if name not in drop:
                z.writestr(name, text)


def damage_docx(path, how, member="word/document.xml"):
    """A DOCX that zipfile cannot read as it is: one member marked as encrypted, packed with a compression method
    zipfile does not know, or with broken compressed data."""
    data, name = bytearray(Path(path).read_bytes()), member.encode()

    def header(signature, name_at, length_at):
        at = data.find(signature)
        while at >= 0 and data[at + name_at:at + name_at + int.from_bytes(data[at + length_at:at + length_at + 2],
                                                                         "little")] != name:
            at = data.find(signature, at + 4)
        return at
    local, central = header(b"PK\x03\x04", 30, 26), header(b"PK\x01\x02", 46, 28)
    if how == "encrypted":
        data[local + 6] |= 1
        data[central + 8] |= 1
    elif how == "method 9":
        data[local + 8:local + 10] = data[central + 10:central + 12] = (9).to_bytes(2, "little")
    else:                                         # garbage where the member's compressed data starts
        start = local + 30 + int.from_bytes(data[local + 26:local + 28], "little") + int.from_bytes(
            data[local + 28:local + 30], "little")
        data[start:start + 8] = b"\xff" * 8
    Path(path).write_bytes(bytes(data))


def pdf_text(text):
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def pdf_hex(text):
    """A PDF string written in hex: a reader decodes it, a look at the raw bytes does not see the words."""
    return "<" + text.encode("latin-1").hex().upper() + ">"


LINES = tuple(textwrap.wrap(WORDS, 90))


def make_pdf(path, lines=LINES, info=None, xmp=None, links=(), embedded=None, annots=(), catalog_extra="",
             resources="", update=None, packed=False):
    """A one-page PDF written by hand: lines of Helvetica text, the document information `info`, an XMP
    packet (compressed when `packed`), link targets, an embedded file (name, bytes), more annotations and catalog
    or resource entries (text,
    or a function of (add, stream) that returns it), and an update appended with the document information
    `update` - the earlier one stays in the file, as after an incremental save."""
    objects = []

    def add(body=b""):
        objects.append(body if isinstance(body, bytes) else body.encode("latin-1"))
        return len(objects)

    def stream(head, data):
        return f"<< {head} /Length {len(data)} >>\nstream\n".encode("latin-1") + data + b"\nendstream"

    catalog, pages = add(), add()
    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    content = add(stream("", ("BT /F1 10 Tf 12 TL 40 800 Td "
                              + " ".join(f"{pdf_text(line)} Tj T*" for line in lines) + " ET").encode("latin-1")))
    def text(part):
        return part(add, stream) if callable(part) else part

    notes = [add(f"<< /Type /Annot /Subtype /Link /Rect [40 {600 - 20 * n} 300 {612 - 20 * n}] /Border [0 0 0] "
                 f"/A << /S /URI /URI {pdf_text(target)} >> >>") for n, target in enumerate(links)]
    notes += [add(text(note)) for note in annots]
    page = add(f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font} 0 R "
               f">> {text(resources)} >> /Contents {content} 0 R" + (f" /Annots [{' '.join(f'{a} 0 R' for a in notes)}]"
                                                                    if notes else "") + " >>")
    objects[pages - 1] = f"<< /Type /Pages /Kids [{page} 0 R] /Count 1 >>".encode("latin-1")
    more = ""
    if xmp is not None:
        data = zlib.compress(xmp.encode("utf-8")) if packed else xmp.encode("utf-8")
        more += f" /Metadata {add(stream('/Type /Metadata /Subtype /XML' + (' /Filter /FlateDecode' if packed else ''), data))} 0 R"
    if embedded:
        name, data = embedded
        spec = add(f"<< /Type /Filespec /F {pdf_text(name)} /UF {pdf_text(name)} "
                   f"/EF << /F {add(stream('/Type /EmbeddedFile', data))} 0 R >> >>")
        more += f" /Names << /EmbeddedFiles << /Names [{pdf_text(name)} {spec} 0 R] >> >>"
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages} 0 R{more} {text(catalog_extra)} >>".encode("latin-1")
    info_ref = ""
    if info:                                      # a dict of texts, or the dictionary as raw text
        body = info if isinstance(info, str) else " ".join(f"/{k} {pdf_text(v)}" for k, v in info.items())
        info_ref = f" /Info {add('<< ' + body + ' >>')} 0 R"
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("latin-1") + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("latin-1")
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R{info_ref} >>\nstartxref\n{start}\n%%EOF\n"
            .encode("latin-1"))
    if update:
        number, offset = len(objects) + 1, len(out)
        out += (f"{number} 0 obj\n<< " + " ".join(f"/{k} {pdf_text(v)}" for k, v in update.items()) + " >>\nendobj\n"
                ).encode("latin-1")
        xref = len(out)
        out += (f"xref\n0 1\n0000000000 65535 f \n{number} 1\n{offset:010d} 00000 n \ntrailer\n<< /Size {number + 1} "
                f"/Root {catalog} 0 R /Info {number} 0 R /Prev {start} >>\nstartxref\n{xref}\n%%EOF\n").encode("latin-1")
    Path(path).write_bytes(bytes(out))


class ExtraCase(base.OutboxCase):
    def followup(self, extras, name=FOLLOWUP, make=None, **over):
        """A LinkedIn message on top of an application with the files `extras`; each one that is missing
        is made by `make(path)` (a clean DOCX or PDF by default)."""
        folder = self.package(name, extra_attachments=list(extras), repeat_reason="the user asked for it", **over)
        for file in extras:
            if isinstance(file, str) and Path(file).name == file and file.lower().endswith((".pdf", ".docx")):
                (make or (make_pdf if file.lower().endswith(".pdf") else make_docx))(folder / file)
        return folder


class Allowed(ExtraCase):
    def test_a_follow_up_may_carry_a_work_sample(self):
        """A message on top of an application with a clean DOCX besides it: OK, a code, and a note to list the file."""
        folder = self.followup([f"{SAMPLE}.docx"])
        result = self.ok(self.outbox("check", folder))
        self.assertRegex(result.stdout, r"(?m)^code: [0-9a-f]{12}$")
        self.assertTrue(any(re.fullmatch(rf"also attached: {SAMPLE}\.docx \(\d+ KB\) - list it in the package; the "
                                         "audit reads it whole", n) for n in self.notes(result)), result.stdout)

    def test_every_follow_up_folder_and_message_channel_takes_one(self):
        """_followup, _followup2 and _follow-up3 folders; gmail, linkedin-message and manual."""
        cases = (("2026-01-10_northwind_designer_followup2", "linkedin-message"),
                 ("2026-01-10_northwind_designer_follow-up3", "manual"),
                 ("2026-01-10_northwind_designer_followup", "gmail"))
        for name, channel in cases:
            with self.subTest(folder=name, channel=channel):
                over = {}
                if channel == "gmail":           # an e-mail carries the resume, which is missing here: its own problem
                    over = {"from": "jane.roe@example.com", "subject": "Re: Application: Product Designer - Jane Roe",
                            "recipient": {"name": "", "address": "jobs@northwind.example", "source": "the posting"}}
                result = self.outbox("check", self.followup([f"{SAMPLE}.docx"], name=name, channel=channel, **over))
                self.assertFalse([p for p in self.problems(result) if "extra" in p or SAMPLE in p], result.stdout)

    def test_the_follow_up_folder_is_found_as_the_tracker_finds_it(self):
        """outbox.py and tracker.py name a follow-up folder by the same pattern."""
        mine, theirs = load(OUTBOX).FOLLOWUP_FOLDER, load(TRACKER).FOLLOWUP_FOLDER
        self.assertEqual((mine.pattern, mine.flags), (theirs.pattern, theirs.flags))

    def test_a_case_study_is_a_work_sample_not_a_study_list(self):
        """"Checkout_case_study.docx" and "Case-Study_Northwind.docx" may go out; "case_study_notes" may not."""
        for number, name in enumerate(("Checkout_case_study.docx", "Case-Study_Northwind.docx")):
            with self.subTest(name=name):
                self.ok(self.outbox("check", self.followup([name], name=f"2026-01-1{number}_northwind_x_followup")))
        self.refused(self.outbox("check", self.followup(["case_study_notes.docx"])),
                     "case_study_notes.docx looks like a private note - it is never sent")


class Refused(ExtraCase):
    def test_an_application_itself_sends_no_extra_file(self):
        """In the application's own folder extra_attachments is refused: it sends the resume and the letter only."""
        folder = self.followup([f"{SAMPLE}.docx"], name=base.FOLDER)
        self.refused(self.outbox("check", folder), "extra_attachments: only a message on top of an application")

    def test_extra_files_go_only_with_a_message(self):
        """A form channel (company site, Easy Apply, Indeed, DOU, Djinni) takes no extra file, even in a follow-up folder."""
        for number, channel in enumerate(("company-site", "linkedin-easy-apply", "indeed", "dou", "djinni")):
            with self.subTest(channel=channel):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup", channel=channel)
                self.refused(self.outbox("check", folder), "extra_attachments go only with a message")

    def test_each_extra_file_is_a_pdf_or_docx_in_this_folder(self):
        """A missing file, another type, a path outside the folder or a non-text entry is refused."""
        folder = self.followup([f"{SAMPLE}.docx"])
        (folder / "overview.md").write_bytes(b"text")
        make_docx(self.apps / "stray.docx")
        for name in ("missing.pdf", "overview.md", str(Path("..") / "stray.docx"), str(self.apps / "stray.docx"), 7):
            with self.subTest(name=name):
                self.edit(folder, lambda app: app.update(extra_attachments=[name]))
                self.refused(self.outbox("check", folder), "extra attachment must be a .pdf or .docx in this folder")

    def test_extra_attachments_is_a_list(self):
        """A single name written as text is refused before anything is checked."""
        folder = self.followup([f"{SAMPLE}.docx"])
        self.edit(folder, lambda app: app.update(extra_attachments=f"{SAMPLE}.docx"))
        self.refused(self.outbox("check", folder), "attachments, extra_attachments and form_answers must be lists")

    def test_a_private_note_is_never_an_extra_file(self):
        """The prep file, the fit analysis, a letter draft or interview notes are refused by name, as in attachments."""
        for number, name in enumerate(("Northwind_Product-Designer_prep.pdf", "fit-analysis.docx", "cover-letter.pdf",
                                       "interview-notes-2026-01-15.docx", "Northwind_Designer_prep.en.docx")):
            with self.subTest(name=name):
                folder = self.followup([name], name=f"2026-01-1{number}_northwind_x_followup")
                self.refused(self.outbox("check", folder), f"{name} looks like a private note - it is never sent")

    def test_the_resume_is_never_an_extra_file(self):
        """A file listed twice, a copy of the attached resume under another name, or the resume in the other
        format (same name, .docx for .pdf) is refused."""
        folder = self.followup([f"{SAMPLE}.docx", f"{SAMPLE}.docx"])
        self.refused(self.outbox("check", folder), f"{SAMPLE}.docx is listed twice")
        resume = self.followup(["Overview.pdf"], name="2026-01-11_northwind_x_followup", attachments=["Jane_Roe_CV.pdf"],
                               make=lambda path: path.write_bytes(b"%PDF-1.4 the resume"))
        shutil.copyfile(resume / "Overview.pdf", resume / "Jane_Roe_CV.pdf")
        write_json(resume / "resume.json", base.MASTER)
        self.refused(self.outbox("check", resume), "Overview.pdf is the resume again - the resume goes in attachments")
        self.edit(resume, lambda app: app.update(extra_attachments=["Jane_Roe_CV.pdf"]))
        self.refused(self.outbox("check", resume), "Jane_Roe_CV.pdf is listed twice")
        make_docx(resume / "Jane_Roe_CV.docx")      # the same resume in the other format
        self.edit(resume, lambda app: app.update(extra_attachments=["Jane_Roe_CV.docx"]))
        self.refused(self.outbox("check", resume), "Jane_Roe_CV.docx is the resume again")


    def test_a_resume_from_elsewhere_gets_a_note(self):
        """The candidate's name with "Experience" and "Education" as headings looks like a resume, whatever the
        file's title: a note for the audit, not a refusal (a portfolio may have an About page like that); a work
        sample with only an "Experience" part gets none."""
        resume = ("Jane Roe", "Product Designer", "Experience", WORDS, "Education", "BA, Graphic Design")
        folder = self.followup(["Overview.docx"], make=lambda path: make_docx(path, paragraphs=resume))
        self.assertIn("Overview.docx looks like a resume or holds one (your name with Experience and Education "
                      "headings) - a resume goes in attachments; if it is a work sample with an About page, the audit "
                      "checks that page against the master resume", self.notes(self.ok(self.outbox("check", folder))))
        sample = ("Jane Roe", "Experience", WORDS)
        result = self.ok(self.outbox("check", self.followup(["Overview.docx"], name="2026-01-11_northwind_x_followup",
                                                            make=lambda path: make_docx(path, paragraphs=sample))))
        self.assertNotIn("looks like a resume", result.stdout)

    def test_a_name_listed_twice_in_another_case_is_one_file(self):
        """Clean.docx and Clean.DOCX are one file on macOS and Windows: listed twice."""
        folder = self.followup([f"{SAMPLE}.docx"])
        self.edit(folder, lambda app: app.update(extra_attachments=[f"{SAMPLE}.docx", f"{SAMPLE}.DOCX"]))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.DOCX is listed twice")


class Words(ExtraCase):
    def test_a_disclosure_term_in_the_body_a_footer_or_a_comment_is_refused(self):
        """forbid.json "disclosure" terms are found in the body, the footer and the comments of a DOCX."""
        docs = {"body": {"paragraphs": (WORDS, "Built for Woodgrove Bank in 2024.")},
                "footer": {"footer": "Woodgrove Bank - internal"},
                "comment": {"comments": ("Do not show the Woodgrove Bank logo",)}}
        for number, (where, parts) in enumerate(docs.items()):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, **parts))
                self.refused(self.outbox("check", folder),
                             f"extra attachment {SAMPLE}.docx: forbidden terms present: ['Woodgrove Bank']")

    def test_a_claim_term_is_a_note_and_code_or_brackets_are_no_placeholders(self):
        """A "claim" term in a work sample is a note, as in a message; <div> or {{ name }} block nothing."""
        text = (WORDS, "The prototype needs no Kubernetes; a template prints {{ name }} into <div> blocks [x].")
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, paragraphs=text))
        notes = self.notes(self.ok(self.outbox("check", folder)))
        self.assertTrue(any(n.startswith(f"extra attachment {SAMPLE}.docx: names ['Kubernetes']") for n in notes), notes)

    def test_a_disclosure_term_in_the_properties_or_a_link_is_refused(self):
        """A forbidden term in the document's title or in a link target goes out with the file too."""
        label = f"extra attachment {SAMPLE}.docx (properties and links): forbidden terms present: ['Woodgrove Bank']"
        titled = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, core={"dc:title": "Woodgrove Bank checkout"}))
        self.refused(self.outbox("check", titled), label)
        linked = self.followup([f"{SAMPLE}.docx"], name="2026-01-11_northwind_x_followup", make=lambda path: make_docx(
            path, links=("https://woodgrovebank.example/checkout",)))
        self.refused(self.outbox("check", linked), label)

    def test_a_local_path_in_the_text_is_a_note_and_a_web_address_is_none(self):
        """A path printed into the text is a note; example.com/home/... is a web address, not a local path."""
        text = (WORDS, "Printed from /Users/jane/Documents/portfolio.html", "Live: https://northwind.example/home/jobs")
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, paragraphs=text))
        notes = self.notes(self.ok(self.outbox("check", folder)))
        self.assertIn(f"{SAMPLE}.docx: its text shows a local path ['/Users/jane'] - a printed page header or footer "
                      "adds one; keep it only if it is meant to be there", notes)

    def test_a_file_with_little_text_gets_a_note(self):
        """Pictures with a caption: the check cannot see the words in them, so a note asks to look at every page."""
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, paragraphs=("Screens 1-12",)))
        self.assertIn(f"{SAMPLE}.docx: little text can be read in it - the check does not see words in pictures; look "
                      "at every page", self.notes(self.ok(self.outbox("check", folder))))


class Properties(ExtraCase):
    def test_an_e_mail_address_in_the_document_properties_is_refused(self):
        """"Last modified by" with an address (often the work account) is refused; a mailto: link in the text is not,
        also where app.xml lists it again (HLinks)."""
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, core={"cp:lastModifiedBy": "jane.roe@fabrikam.example"}))
        self.refused(self.outbox("check", folder), "an e-mail address in its properties or comments "
                                                   "['jane.roe@fabrikam.example']")
        linked = self.followup([f"{SAMPLE}.docx"], name="2026-01-11_northwind_x_followup", make=lambda path: make_docx(
            path, links=("mailto:jane.roe@fabrikam.example",),
            app="<HLinks><vt:lpwstr>mailto:jane.roe@fabrikam.example</vt:lpwstr></HLinks>"))
        self.ok(self.outbox("check", linked))

    def test_a_local_path_in_the_properties_or_a_link_is_refused(self):
        """A template path in the properties, a file: link or a linked picture on this computer is refused."""
        cases = (("template", {"app": r"<Template>C:\Users\jane\AppData\Roaming\Microsoft\Templates\Brand.dotm</Template>"},
                  "C:\\\\Users\\\\jane"),
                 ("file link", {"links": ("file:///Users/jane/Documents/case.html",)}, "file:///Users/jane/Documents/case.html"),
                 ("share", {"links": (r"\\fileserver\design\logo.png",)}, "\\\\\\\\fileserver\\\\design"))
        for number, (what, parts, shown) in enumerate(cases):
            with self.subTest(what=what):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, **parts))
                result = self.refused(self.outbox("check", folder), f"{SAMPLE}.docx: a local path in its properties or links")
                self.assertIn(shown, result.stdout)

    def test_a_web_address_is_no_local_path(self):
        """Links to the web, the document's own parts and relative names are fine."""
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, links=("https://northwind.example/home/case", "http://localhost/Users/demo")))
        self.ok(self.outbox("check", folder))

    def test_a_file_embedded_in_a_docx_is_refused(self):
        """A spreadsheet or another file embedded in the document goes out with it: refused."""
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, embedded=True))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.docx has files embedded in it ['word/embeddings/oleObject1.bin']")

    def test_the_authors_of_comments_and_changes_are_checked(self):
        """An address as the author of a comment or a tracked change, or as an account in people.xml, is refused."""
        mail = "jane.roe@fabrikam.example"
        cases = {
            "comment": {"parts": {"word/comments.xml": f'<w:comments {W}><w:comment w:id="0" w:author="{mail}">'
                                                       "<w:p><w:r><w:t>Fine</w:t></w:r></w:p></w:comment></w:comments>"}},
            "change": {"body_xml": f'<w:p><w:ins w:id="1" w:author="{mail}" w:date="2026-01-02T10:00:00Z"><w:r>'
                                   "<w:t>a new step</w:t></w:r></w:ins></w:p>"},
            "people.xml": {"parts": {"word/people.xml": '<w15:people xmlns:w15="http://schemas.microsoft.com/office/'
                                                        'word/2012/wordml"><w15:person w15:author="Jane Roe">'
                                                        f'<w15:presenceInfo w15:providerId="AD" w15:userId="S::{mail}::4d2c"/>'
                                                        "</w15:person></w15:people>"}}}
        for number, (where, parts) in enumerate(cases.items()):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, **parts))
                self.refused(self.outbox("check", folder), f"an e-mail address in its properties or comments ['{mail}']")

    def test_paths_hidden_in_pictures_and_field_codes_are_refused(self):
        """A picture's description, a HYPERLINK field or an INCLUDEPICTURE code that names a file on this computer is
        refused, not taken for a path printed on the page."""
        cases = {
            "picture": '<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
                       'wordprocessingDrawing"><wp:docPr id="1" name="Picture 1" descr="C:\\Users\\jane\\Pictures\\shot.png"/>'
                       "</wp:inline></w:drawing></w:r></w:p>",
            "simple field": '<w:p><w:fldSimple w:instr=" HYPERLINK &quot;file:///C:/Users/jane/case.html&quot; ">'
                            "<w:r><w:t>the case</w:t></w:r></w:fldSimple></w:p>",
            "field code": '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">'
                          ' INCLUDEPICTURE "/Users/jane/Desktop/flow.png" \\d </w:instrText></w:r><w:r>'
                          '<w:fldChar w:fldCharType="end"/></w:r></w:p>'}
        for number, (where, xml) in enumerate(cases.items()):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, body_xml=xml))
                result = self.refused(self.outbox("check", folder), f"{SAMPLE}.docx: a local path in its properties or links")
                self.assertNotIn("its text shows a local path", result.stdout)

    def test_document_variables_and_chart_text_are_checked(self):
        """A forbidden term in a document variable or in a chart's title is found."""
        variable = {"word/settings.xml": f'<w:settings {W}><w:docVars><w:docVar w:name="client" w:val="Woodgrove Bank"/>'
                                         "</w:docVars></w:settings>"}
        chart = {"word/charts/chart1.xml": '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                                           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:chart>'
                                           "<c:title><c:tx><c:rich><a:p><a:r><a:t>Woodgrove Bank checkout</a:t></a:r>"
                                           "</a:p></c:rich></c:tx></c:title></c:chart></c:chartSpace>"}
        for number, (where, parts, label) in enumerate((("variable", variable, " (properties and links)"),
                                                        ("chart", chart, ""))):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, parts=parts))
                self.refused(self.outbox("check", folder),
                             f"extra attachment {SAMPLE}.docx{label}: forbidden terms present: ['Woodgrove Bank']")

    def test_comments_and_tracked_changes_get_a_note(self):
        """Comments and tracked changes go along with the file: each gets a note, and the file may go."""
        deleted = ('<w:p><w:del w:id="2" w:author="Jane Roe" w:date="2026-01-02T10:00:00Z"><w:r><w:delText>the old '
                   "step</w:delText></w:r></w:del></w:p>")
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, comments=("Shorter?",), body_xml=deleted))
        notes = self.notes(self.ok(self.outbox("check", folder)))
        self.assertIn(f"{SAMPLE}.docx has comments in it - they go along with the file; delete the ones not meant for "
                      "the employer", notes)
        self.assertIn(f"{SAMPLE}.docx has tracked changes - deleted text stays inside the file; accept or reject them "
                      "first", notes)

    def test_a_placeholder_address_is_nobody_s(self):
        """An address at example.com in a picture's description names nobody: no refusal."""
        picture = ('<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
                   'wordprocessingDrawing"><wp:docPr id="1" name="Picture 1" descr="The sign-in form, user@example.com"/>'
                   "</wp:inline></w:drawing></w:r></w:p>")
        self.ok(self.outbox("check", self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, body_xml=picture))))

    def test_disks_home_shortcuts_drives_and_shares_are_local_paths(self):
        """/Volumes/..., ~/..., C:/... and smb:// in the properties are refused like /Users/..."""
        for number, place in enumerate(("/Volumes/Work/case.indd", "~/Desktop/case.fig", "C:/Projects/Northwind/case.docx",
                                        "smb://fileserver/design/case.docx")):
            with self.subTest(place=place):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, core={"dc:description": place}))
                self.refused(self.outbox("check", folder), f"{SAMPLE}.docx: a local path in its properties or links")

    def test_an_address_in_a_comment_is_refused(self):
        """An address typed in a comment goes along with the file, unseen in print: refused, as in a PDF note."""
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, comments=("Ask jane.roe@fabrikam.example for the final numbers",)))
        self.refused(self.outbox("check", folder), "an e-mail address in its properties or comments "
                                                   "['jane.roe@fabrikam.example']")

    def test_a_picture_file_name_is_no_address(self):
        """A picture named "Step 1@2x.png" (as a design tool exports it) is no e-mail address."""
        picture = ('<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
                   'wordprocessingDrawing"><wp:docPr id="1" name="Step 1@2x.png"/></wp:inline></w:drawing></w:r></w:p>')
        self.ok(self.outbox("check", self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(path, body_xml=picture))))

    def test_pictures_and_controls_are_read_too(self):
        """A VML picture's alt text, a content control's tag and a picture's own XMP packet in word/media are read."""
        xmp = (b"\x89PNG\r\n\x1a\n\x00\x00iTXtXML:com.adobe.xmp\x00\x00\x00\x00\x00"
               b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description xmlns:stRef="http://ns.adobe.com/xap/1.0/'
               b'sType/ResourceRef#" stRef:filePath="/Users/jane/Desktop/flow.psd"/></rdf:RDF></x:xmpmeta>\x00\xff')
        cases = {"vml": ({"body_xml": '<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml" '
                                      'alt="C:\\Users\\jane\\Pictures\\flow.png"/></w:pict></w:r></w:p>'},
                         f"{SAMPLE}.docx: a local path in its properties or links"),
                 "control": ({"body_xml": f'<w:sdt><w:sdtPr><w:tag w:val="Woodgrove Bank"/></w:sdtPr><w:sdtContent>'
                                          "<w:p><w:r><w:t>a field</w:t></w:r></w:p></w:sdtContent></w:sdt>"},
                             "(properties and links): forbidden terms present: ['Woodgrove Bank']"),
                 "media": ({"parts": {"word/media/image1.png": xmp}}, f"{SAMPLE}.docx: a local path in its properties or links")}
        for number, (where, (parts, problem)) in enumerate(cases.items()):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_docx(path, **parts))
                self.refused(self.outbox("check", folder), problem)

    def test_gmail_is_told_about_files_over_25_mb(self):
        """An e-mail whose files come to more than 25 MB gets a note: Gmail sends them as a Drive link."""
        big = {"word/media/blank.bin": b"\0" * 25_100_000}
        folder = self.followup([f"{SAMPLE}.docx"], channel="gmail", **{"from": "jane.roe@example.com"},
                               subject="Re: Product Designer", make=lambda path: make_docx(path, parts=big, stored=True),
                               recipient={"name": "", "address": "jobs@northwind.example", "source": "the posting"})
        self.assertIn("the files come to 25 MB - Gmail sends more than 25 MB as a Drive link, not as attachments; send "
                      "fewer or smaller files", self.notes(self.outbox("check", folder)))

    def test_the_names_of_the_tools_never_count(self):
        """A forbidden name inside what a program writes about itself ("Microsoft Office Word", a schema of Apple's)
        counts for nothing; the same name in a property the user sets (Company) is refused."""
        tools = {"disclosure": ["Adobe", "Microsoft", "Intel", "Apple", "Woodgrove Bank"]}
        custom = {"docProps/custom.xml": '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
                                         'custom-properties" xmlns:ns="http://schemas.apple.com/cocoa/2006/metadata"/>'}
        folder = self.followup([f"{SAMPLE}.docx"], forbid=tools, make=lambda path: make_docx(
            path, app="<Application>Microsoft Office Word</Application><AppVersion>16.0000</AppVersion>", parts=custom))
        self.ok(self.outbox("check", folder))
        folder = self.followup([f"{SAMPLE}.docx"], name="2026-01-11_northwind_x_followup", forbid=tools,
                               make=lambda path: make_docx(path, app="<Application>Microsoft Office Word</Application>"
                                                                     "<Company>Woodgrove Bank</Company>"))
        self.refused(self.outbox("check", folder), "(properties and links): forbidden terms present: ['Woodgrove Bank']")

    def test_package_versions_and_field_links_are_no_addresses(self):
        """"react@18.2.0" in a comment is a version, not an address; a mailto: link written as a HYPERLINK field (a
        simple one, or a code split over runs) is a link the reader sees."""
        fields = ('<w:p><w:fldSimple w:instr=" HYPERLINK &quot;mailto:jane.roe@fabrikam.example&quot; "><w:r><w:t>Email '
                  'me</w:t></w:r></w:fldSimple></w:p><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText '
                  'xml:space="preserve"> HYPERLINK "mailto:pat.lqe@</w:instrText></w:r><w:r><w:instrText>northwind.example" '
                  '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>Pat</w:t></w:r><w:r>'
                  '<w:fldChar w:fldCharType="end"/></w:r></w:p>')
        folder = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, comments=("Pinned to react@18.2.0 and typescript@5.4.2",), body_xml=fields))
        self.ok(self.outbox("check", folder))

    def test_a_resume_built_by_the_kit_is_never_an_extra_file(self):
        """A DOCX titled "<name> - Resume", as build_resume.py writes it, is refused even when no resume is attached."""
        folder = self.followup(["Overview.docx"], make=lambda path: make_docx(path, core={"dc:title": "Jane Roe - Resume"}))
        self.refused(self.outbox("check", folder), "Overview.docx is the resume again")

    def test_a_damaged_docx_is_refused(self):
        """Not a zip, no document inside, an encrypted member, an unknown compression or broken data: refused, and
        nothing crashes."""
        makers = {"not a zip": lambda path: path.write_bytes(b"not a zip"),
                  "no document": lambda path: make_docx(path, drop=("word/document.xml",)),
                  "encrypted": lambda path: (make_docx(path), damage_docx(path, "encrypted")),
                  "method 9": lambda path: (make_docx(path), damage_docx(path, "method 9")),
                  "broken data": lambda path: (make_docx(path), damage_docx(path, "broken data"))}
        for number, (damage, make) in enumerate(makers.items()):
            with self.subTest(damage=damage):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup", make=make)
                self.refused(self.outbox("check", folder), f"{SAMPLE}.docx cannot be read as DOCX")


class Package(ExtraCase):
    def test_a_changed_or_added_extra_file_after_the_yes_is_another_package(self):
        """One byte more in the extra file, or one more file listed, and begin refuses."""
        changes = {"bytes": lambda f: (f / f"{SAMPLE}.docx").write_bytes((f / f"{SAMPLE}.docx").read_bytes() + b"\0"),
                   "one more": lambda f: (make_docx(f / "Second_Sample.docx"), self.edit(
                       f, lambda app: app["extra_attachments"].append("Second_Sample.docx")))}
        for number, (what, change) in enumerate(changes.items()):
            with self.subTest(change=what):
                folder = self.followup([f"{SAMPLE}.docx"], name=f"2026-01-1{number}_northwind_x_followup")
                self.approve(folder)
                change(folder)
                self.refused(self.begin(folder), "refused:")
                self.assertEqual(self.status(folder), "approved")

    def test_a_follow_up_with_a_work_sample_is_sent_after_the_yes(self):
        """check, approve, begin and finish work for a follow-up with an extra file, as for any package."""
        folder = self.followup([f"{SAMPLE}.docx"])
        self.approve(folder)
        self.assertIn("OK - press the final button once", self.ok(self.begin(folder)).stdout)
        self.ok(self.finish(folder, "sent", "the sent bubble with both files"))
        self.assertEqual(self.status(folder), "sent")

    def test_a_yes_given_before_2_16_is_asked_again(self):
        """Since 2.16 the code stands for the package and its sources, so a yes to the code of 2.13-2.15 (the package
        alone) no longer matches: begin refuses and the package is shown again."""
        folder = self.package()
        app = read_json(folder / "application.json")
        digest = hashlib.sha256(json.dumps(app, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        for name in [app["message_file"], *app["attachments"]]:
            digest.update(f"|{name}|".encode("utf-8"))
            digest.update(hashlib.sha256((folder / name).read_bytes()).digest())
        old = digest.hexdigest()[:12]
        self.assertNotEqual(self.code(folder), old)
        stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        write_json(folder / "send-log.json", {"status": "approved", "approval": {
            "at": stamp[:19], "utc_offset": stamp[19:], "code": old}, "history": [{"at": stamp[:19], "status": "approved"}]})
        self.refused(self.begin(folder), "the package changed after the user's yes - show it again and ask again")
        self.assertEqual(self.status(folder), "approved")


@unittest.skipUnless(has("pypdf"), "needs pypdf")
class Pdf(ExtraCase):
    def test_a_clean_pdf_goes_with_its_page_count(self):
        """A PDF with a title, a web link and enough text: OK, and the note gives its pages and size."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, info={"Title": "Checkout redesign", "Producer": "Skia/PDF m131"},
            links=("https://northwind.example/home/case",)))
        notes = self.notes(self.ok(self.outbox("check", folder)))
        self.assertTrue(any(re.fullmatch(rf"also attached: {SAMPLE}\.pdf \(1 page, \d+ KB\) - list it in the package; "
                                         "the audit reads it whole", n) for n in notes), notes)

    def test_the_words_the_title_and_the_links_of_a_pdf_are_checked(self):
        """Disclosure terms in the text, the title or a link target of a PDF are refused."""
        cases = {"text": {"lines": (*LINES, "Built for Woodgrove Bank in 2024.")},
                 "title": {"info": {"Title": "Woodgrove Bank checkout"}},
                 "link": {"links": ("https://woodgrovebank.example/checkout",)},
                 "link with %20": {"links": ("https://northwind.example/Woodgrove%20Bank/case",)}}
        for number, (where, parts) in enumerate(cases.items()):
            with self.subTest(where=where):
                folder = self.followup([f"{SAMPLE}.pdf"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_pdf(path, **parts))
                self.refused(self.outbox("check", folder), "forbidden terms present: ['Woodgrove Bank']")

    def test_an_address_or_a_path_in_the_pdf_properties_or_links_is_refused(self):
        """An e-mail address as author, a path in the XMP packet or a file: link is refused."""
        xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               '<rdf:Description xmlns:stRef="http://ns.adobe.com/xap/1.0/sType/ResourceRef#" '
               'stRef:filePath="/Users/jane/Desktop/logo.ai"/></rdf:RDF></x:xmpmeta>')
        cases = (({"info": {"Author": "jane.roe@fabrikam.example"}}, "an e-mail address in its properties"),
                 ({"xmp": xmp, "packed": True}, "a local path in its properties or links ['/Users/jane']"),
                 ({"links": ("file:///C:/Users/jane/case.html",)}, "a local path in its properties or links"))
        for number, (parts, problem) in enumerate(cases):
            with self.subTest(parts=list(parts)):
                folder = self.followup([f"{SAMPLE}.pdf"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_pdf(path, **parts))
                self.refused(self.outbox("check", folder), problem)

    def test_a_file_embedded_in_a_pdf_is_refused(self):
        """A PDF that carries another file (a hybrid PDF with its source document) is refused."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, embedded=("source.odt", b"odt")))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.pdf has files embedded in it ['source.odt']")

    def test_a_page_footer_with_a_local_path_is_a_note(self):
        """A footer printed by the browser ("file:///Users/...") is a note: it is on the page for anyone to see."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, lines=(*LINES, "file:///Users/jane/Documents/portfolio.html 1/1")))
        self.assertTrue(any("its text shows a local path ['file:///Users/jane/Documents/portfolio.html']" in n
                            for n in self.notes(self.ok(self.outbox("check", folder)))))

    def test_a_resume_pdf_built_by_the_kit_is_never_an_extra_file(self):
        """A PDF titled "<name> - Resume - <role>", as build_resume.py writes it, is refused as an extra file."""
        folder = self.followup(["Overview.pdf"], make=lambda path: make_pdf(
            path, info={"Title": "Jane Roe - Resume - Product Designer", "Author": "Jane Roe"}))
        self.refused(self.outbox("check", folder), "Overview.pdf is the resume again")

    def test_comments_on_a_pdf_page_are_checked(self):
        """A sticky note goes along with the file: its author's address and a forbidden term in it are refused."""
        note = ("<< /Type /Annot /Subtype /Text /Rect [10 10 30 30] /T (jane.roe@fabrikam.example) "
                "/Contents (Remove the Woodgrove Bank logo) >>")
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, annots=(note,)))
        result = self.refused(self.outbox("check", folder),
                              "an e-mail address in its properties or comments ['jane.roe@fabrikam.example']",
                              "(properties and links): forbidden terms present: ['Woodgrove Bank']")
        self.assertIn(f"{SAMPLE}.pdf has comments in it - they go along with the file; delete the ones not meant for "
                      "the employer", self.notes(result))

    def test_a_form_that_is_filled_in(self):
        """What stands in a field is on the page, as an address typed there; a field that nobody sees hides it, as the name of a layer hides
        a client's."""
        field = "<< /Type /Annot /Subtype /Widget /FT /Tx /T (mail) /V (jane.roe@fabrikam.example) /Rect [{}] {}>>"
        for number, (box, more, refused) in enumerate((("40 40 300 60", "", False), ("40 40 300 60", "/F 4 ", False), ("40 40 300 60", "/F 2 ", True), ("40 40 300 60", "/F 32 ", True),
                                                       ("0 0 0 0", "", True), ("null", "", True)), 1):
            with self.subTest(box=box, more=more):
                folder = self.followup([f"{SAMPLE}.pdf"], name=f"2026-01-1{number}_northwind_x_followup", make=lambda path: make_pdf(path, annots=(field.format(box, more),)))
                result = self.outbox("check", folder)
                self.refused(result, "an e-mail address in its properties or comments ['jane.roe@fabrikam.example']") if refused else self.ok(result)
        layer = "/OCProperties << /OCGs [<< /Type /OCG /Name (Woodgrove Bank) >>] /D << >> >>"
        folder = self.followup([f"{SAMPLE}.pdf"], name="2026-01-20_northwind_x_followup", make=lambda path: make_pdf(path, catalog_extra=layer))
        self.refused(self.outbox("check", folder), "(properties and links): forbidden terms present: ['Woodgrove Bank']")

    def test_a_file_attached_to_a_pdf_page_is_refused(self):
        """A file attached through a page annotation goes out with the PDF: refused like an embedded file."""
        def note(add, stream):
            data = add(stream("/Type /EmbeddedFile", b"the source of the case"))
            spec = add(f"<< /Type /Filespec /F (case.ai) /UF (case.ai) /EF << /F {data} 0 R >> >>")
            return f"<< /Type /Annot /Subtype /FileAttachment /Rect [10 10 30 30] /FS {spec} 0 R /Contents (source) >>"
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, annots=(note,)))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.pdf has files embedded in it ['case.ai']")

    def test_actions_that_open_files_on_this_computer_are_refused(self):
        """A /GoToR or /Launch link and an /OpenAction to a file on this computer are refused (the targets are
        written in hex, so only reading the actions finds them)."""
        link = "<< /Type /Annot /Subtype /Link /Rect [40 600 300 612] /A << {} >> >>"
        cases = {"GoToR": {"annots": (link.format(f"/S /GoToR /F {pdf_hex('/Users/jane/Documents/case.pdf')} /D [0 /Fit]"),)},
                 "Launch": {"annots": (link.format(f"/S /Launch /F {pdf_hex('C:/Users/jane/case.html')}"),)},
                 "OpenAction": {"catalog_extra": f"/OpenAction << /S /URI /URI {pdf_hex('file:///Users/jane/case.html')} >>"}}
        for number, (action, parts) in enumerate(cases.items()):
            with self.subTest(action=action):
                folder = self.followup([f"{SAMPLE}.pdf"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_pdf(path, **parts))
                self.refused(self.outbox("check", folder), f"{SAMPLE}.pdf: a local path in its properties or links")

    def test_old_properties_left_by_an_update_are_found(self):
        """A PDF saved over itself keeps its earlier properties inside: an old author's address and an old title
        with a forbidden term are refused, although a reader shows only the new ones."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, info={"Author": "jane.roe@fabrikam.example", "Title": "Woodgrove Bank checkout"},
            update={"Author": "Jane Roe", "Title": "Checkout redesign"}))
        self.refused(self.outbox("check", folder), "an e-mail address in its properties or comments "
                                                   "['jane.roe@fabrikam.example']", "forbidden terms present: ['Woodgrove Bank']")

    def test_a_picture_s_xmp_and_the_bookmarks_are_checked(self):
        """The XMP packet of a picture (a path and an address) and a bookmark's title (a forbidden term, in hex) are
        read."""
        def picture(add, stream):
            xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                   '<rdf:Description xmlns:stRef="http://ns.adobe.com/xap/1.0/sType/ResourceRef#" '
                   'stRef:filePath="/Users/jane/Desktop/logo.psd" xmlns:dc="http://purl.org/dc/elements/1.1/" '
                   'dc:creator="jane.roe@fabrikam.example"/></rdf:RDF></x:xmpmeta>')
            meta = add(stream("/Type /Metadata /Subtype /XML", xmp.encode("utf-8")))
            image = add(stream("/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                               f"/BitsPerComponent 8 /Metadata {meta} 0 R", b"\x80"))
            return f"/XObject << /Im1 {image} 0 R >>"

        def bookmarks(add, stream):
            outlines = add()
            item = add(f"<< /Title {pdf_hex('Woodgrove Bank review')} /Parent {outlines} 0 R "
                       "/A << /S /URI /URI (https://northwind.example/case) >> >>")
            return f"/Outlines {add(f'<< /Type /Outlines /First {item} 0 R /Last {item} 0 R /Count 1 >>')} 0 R"
        pictured = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, resources=picture))
        self.refused(self.outbox("check", pictured), f"{SAMPLE}.pdf: a local path in its properties or links ['/Users/jane']",
                     "an e-mail address in its properties or comments ['jane.roe@fabrikam.example']")
        marked = self.followup([f"{SAMPLE}.pdf"], name="2026-01-11_northwind_x_followup",
                               make=lambda path: make_pdf(path, catalog_extra=bookmarks))
        self.refused(self.outbox("check", marked), "forbidden terms present: ['Woodgrove Bank']")

    def test_a_visible_address_a_mailto_link_and_picture_bytes_are_fine(self):
        """An address on the page and in a mailto: link is what the reader sees, and bytes in a picture that look
        like an address are none: no refusal."""
        def picture(add, stream):
            image = add(stream("/Type /XObject /Subtype /Image /Width 4 /Height 4 /ColorSpace /DeviceGray "
                               "/BitsPerComponent 8", b"ab@cd.ef gh@ij.kl\x00\x01"))
            return f"/XObject << /Im1 {image} 0 R >>"
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, lines=(*LINES, "Contact: jane.roe@fabrikam.example"), links=("mailto:jane.roe@fabrikam.example",),
            resources=picture))
        self.ok(self.outbox("check", folder))

    def test_a_photo_with_its_own_xmp_is_read_for_the_packet_only(self):
        """A JPEG keeps its XMP packet inside its bytes: the packet is read - a path in it is refused - and the bytes
        around it, which can look like paths, addresses or short words, are not."""
        def photo(packet):
            def picture(add, stream):
                data = (b"\xff\xd8\xff\xe1\x01\x00http://ns.adobe.com/xap/1.0/\x00" + packet.encode("utf-8")
                        + b"\xff\xdb\x00 E:/x9 ~\\Qz ab@cd.ef (SAP) \xff\xd9")
                image = add(stream("/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                                   "/BitsPerComponent 8 /Filter /DCTDecode", data))
                return f"/XObject << /Im1 {image} 0 R >>"
            return picture
        clean = '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description/></rdf:RDF></x:xmpmeta>'
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, resources=photo(clean)),
                               forbid={"claim": [], "disclosure": ["SAP", "Woodgrove Bank"]})
        self.ok(self.outbox("check", folder))
        pathed = clean.replace("<rdf:Description/>", '<rdf:Description xmlns:stRef="http://ns.adobe.com/xap/1.0/sType/'
                                                     'ResourceRef#" stRef:filePath="/Users/jane/Desktop/shot.psd"/>')
        folder = self.followup([f"{SAMPLE}.pdf"], name="2026-01-11_northwind_x_followup",
                               make=lambda path: make_pdf(path, resources=photo(pathed)))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.pdf: a local path in its properties or links ['/Users/jane']")

    def test_escaped_and_utf16_properties_of_an_earlier_version_are_found(self):
        """An update writes the old author with escapes (\\100 for "@") or a title in UTF-16 hex; the earlier version
        is read as a PDF of its own, so both are found."""
        old = ("/Author (jane.roe\\100fabrikam\\056example) "
               f"/Title <FEFF{'Woodgrove Bank checkout'.encode('utf-16-be').hex().upper()}>")
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, info=old, update={"Author": "Jane Roe", "Title": "Checkout redesign"}))
        self.refused(self.outbox("check", folder), "an e-mail address in its properties or comments "
                                                   "['jane.roe@fabrikam.example']", "forbidden terms present: ['Woodgrove Bank']")

    def test_an_entry_no_reader_shows_is_found_in_the_raw_file(self):
        """Any other entry of the file - here two of the catalog's own, one written with escapes - is read from the
        bytes outside the streams: the address and the forbidden term in them are refused."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(
            path, catalog_extra="/Owner (jane.roe\\100fabrikam\\056example) /Client (Woodgrove Bank)"))
        self.refused(self.outbox("check", folder), "an e-mail address in its properties or comments "
                                                   "['jane.roe@fabrikam.example']",
                     "(left in its bytes): forbidden terms present: ['Woodgrove Bank']")

    def test_a_null_note_and_a_mailto_note_are_fine(self):
        """A null entry among the page's notes is skipped, and a link whose text is its own mailto: address is fine."""
        mailto = ("<< /Type /Annot /Subtype /Link /Rect [40 600 300 612] /Contents (mailto:jane.roe@fabrikam.example) "
                  "/A << /S /URI /URI (mailto:jane.roe@fabrikam.example) >> >>")
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, annots=("null", mailto)))
        self.ok(self.outbox("check", folder))

    def test_the_names_of_the_tools_and_fonts_never_count_in_a_pdf(self):
        """Chrome's creator string ("Intel Mac OS X"), the XMP toolkit and creator tool ("Adobe ...") and a font's
        registry ("(Adobe)") are the tools': no refusal for an NDA client of that name. A forbidden title next to
        them is still refused."""
        def font(add, stream):
            return ("/Font2 << /Type /Font /Subtype /Type0 /BaseFont /ABCDEF+MicrosoftSansSerif /DescendantFonts [<< "
                    "/Type /Font /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> >>] >>")
        xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.6-c148"><rdf:RDF xmlns:rdf="http://www.w3.'
               'org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
               'xmp:CreatorTool="Adobe InDesign 18.0 (Macintosh)"/></rdf:RDF></x:xmpmeta>')
        folder = self.followup([f"{SAMPLE}.pdf"], forbid={"disclosure": ["Adobe", "Microsoft", "Intel", "Apple"]},
                               make=lambda path: make_pdf(path, xmp=xmp, resources=font, info={
                                   "Producer": "Skia/PDF m131", "Creator": "Mozilla/5.0 (Macintosh; Intel Mac OS X "
                                   "10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/131"}))
        self.ok(self.outbox("check", folder))
        titled = self.followup([f"{SAMPLE}.pdf"], name="2026-01-11_northwind_x_followup", make=lambda path: make_pdf(
            path, info={"Producer": "Skia/PDF m131", "Creator": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
                        "Title": "Woodgrove Bank checkout"}))
        self.refused(self.outbox("check", titled), "(properties and links): forbidden terms present: ['Woodgrove Bank']")

    def test_the_metadata_of_photos_and_sharepoint_never_counts(self):
        """Photoshop's and Lightroom's own fields in a photo's XMP (IDs, file type, camera make, raw profile, history)
        and SharePoint's schemas in a DOCX are the tools': no refusal for an NDA client named Adobe, Samsung or
        Microsoft."""
        vendors = {"claim": [], "disclosure": ["Adobe", "Samsung", "Microsoft"]}
        packet = ('<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 9.1"><rdf:RDF xmlns:rdf="http://www.w3.org/'
                  '1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/" '
                  'xmpMM:DocumentID="adobe:docid:photoshop:5a1b" xmpMM:InstanceID="xmp.iid:77c2" dc:format="application/'
                  'vnd.adobe.photoshop" tiff:Make="samsung" crs:CameraProfile="Adobe Standard"><xmpMM:History><rdf:Seq>'
                  '<rdf:li stEvt:action="converted" stEvt:parameters="from application/vnd.adobe.photoshop to image/jpeg"'
                  ' stEvt:softwareAgent="Adobe Photoshop 25.0 (Macintosh)"/></rdf:Seq></xmpMM:History>'
                  '<photoshop:DocumentAncestors><rdf:Bag><rdf:li>adobe:docid:photoshop:0c3d</rdf:li></rdf:Bag>'
                  '</photoshop:DocumentAncestors><xmpMM:Manifest><rdf:Seq><rdf:li stMfs:linkForm="application/vnd.'
                  'adobe.photoshop">adobe:docid:photoshop:9f2e</rdf:li></rdf:Seq></xmpMM:Manifest></rdf:Description>'
                  '</rdf:RDF></x:xmpmeta>')

        def photo(add, stream):
            image = add(stream("/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                               "/BitsPerComponent 8 /Filter /DCTDecode", b"\xff\xd8\xff\xe1" + packet.encode() + b"\xff\xd9"))
            return f"/XObject << /Im1 {image} 0 R >>"
        self.ok(self.outbox("check", self.followup([f"{SAMPLE}.pdf"], forbid=vendors,
                                                   make=lambda path: make_pdf(path, resources=photo))))
        sharepoint = {"customXml/item1.xml": '<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema" targetNamespace="'
                                             'http://schemas.microsoft.com/office/2006/metadata/properties"/>',
                      "customXml/itemProps1.xml": '<ds:datastoreItem ds:itemID="{4A1B}" xmlns:ds="http://schemas.'
                                                  'openxmlformats.org/officeDocument/2006/customXml"><ds:schemaRefs>'
                                                  '<ds:schemaRef ds:uri="http://schemas.microsoft.com/office/2006/'
                                                  'metadata/properties"/></ds:schemaRefs></ds:datastoreItem>'}
        self.ok(self.outbox("check", self.followup([f"{SAMPLE}.docx"], name="2026-01-11_northwind_x_followup",
                                                   forbid=vendors, make=lambda path: make_docx(path, parts=sharepoint))))

    def test_what_the_user_names_still_counts_and_is_shown_where(self):
        """A template's name, a font's name and a namespace on the client's own domain are the user's: a forbidden
        term there is refused, and the refusal shows the words around it."""
        branded = self.followup([f"{SAMPLE}.docx"], make=lambda path: make_docx(
            path, app="<Application>Microsoft Office Word</Application><Template>Woodgrove Bank Brand.dotx</Template>"))
        result = self.refused(self.outbox("check", branded),
                              "(properties and links): forbidden terms present: ['Woodgrove Bank'] - near \"")
        self.assertIn("Woodgrove Bank Brand.dotx", result.stdout)

        def font(add, stream):
            return "/Font2 << /Type /Font /Subtype /TrueType /BaseFont /ABCDEF+WoodgroveBankSans >>"
        xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               '<rdf:Description xmlns:wg="http://ns.woodgrovebank.example/1.0/" wg:id="7"/></rdf:RDF></x:xmpmeta>')
        for number, (parts, shown) in enumerate((({"resources": font}, "WoodgroveBankSans"),
                                                 ({"xmp": xmp, "packed": True}, "woodgrovebank.example")), 1):
            with self.subTest(parts=list(parts)):
                folder = self.followup([f"{SAMPLE}.pdf"], name=f"2026-01-1{number}_northwind_x_followup",
                                       make=lambda path: make_pdf(path, **parts))
                result = self.refused(self.outbox("check", folder), "forbidden terms present: ['Woodgrove Bank'] - near \"")
                self.assertIn(shown, result.stdout)

    def test_a_structure_too_large_to_read_gets_a_note(self):
        """A structure tree larger than the check reads in full gets a note to look at the descriptions."""
        def tree(add, stream):                    # pypdf reads an array of up to some 20,000 items per object
            parts = [add("[" + " ".join(str(n) for n in range(start, min(start + 20_000, 100_001))) + "]")
                     for start in range(0, 100_001, 20_000)]
            kids = " ".join(f"{part} 0 R" for part in parts)
            return f"/StructTreeRoot {add(f'<< /Type /StructTreeRoot /K [{kids}] >>')} 0 R"
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, catalog_extra=tree))
        self.assertIn(f"{SAMPLE}.pdf: its structure is too large to read every picture description - look at them "
                      "yourself", self.notes(self.ok(self.outbox("check", folder))))

    def test_a_tool_s_empty_tag_hides_nothing(self):
        """A tool's element written empty (<xmpMM:DocumentID/>) is no start of a block to cut: a forbidden title after
        it is still refused, and an unclosed tool element in one part never hides a comment in the next."""
        packet = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                  '<rdf:Description><xmpMM:DocumentID/><dc:title>Woodgrove Bank checkout</dc:title>'
                  '<xmpMM:DocumentID>xmp.did:1</xmpMM:DocumentID></rdf:Description></rdf:RDF></x:xmpmeta>')
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, xmp=packet, packed=True))
        self.refused(self.outbox("check", folder), "forbidden terms present: ['Woodgrove Bank']")
        unclosed = '<x:xmpmeta xmlns:x="adobe:ns:meta/"><xmp:CreatorTool>Adobe InDesign'
        note = "<< /Type /Annot /Subtype /Text /Rect [10 10 30 30] /Contents (Shown to Woodgrove Bank only) >>"

        def picture(add, stream):
            data = (b'\xff\xd8<x:xmpmeta xmlns:x="adobe:ns:meta/"><xmp:CreatorTool>Adobe Photoshop</xmp:CreatorTool>'
                    b"</x:xmpmeta>\xff\xd9")
            image = add(stream("/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                               "/BitsPerComponent 8 /Filter /DCTDecode", data))
            return f"/XObject << /Im1 {image} 0 R >>"
        folder = self.followup([f"{SAMPLE}.pdf"], name="2026-01-11_northwind_x_followup", make=lambda path: make_pdf(
            path, xmp=unclosed, packed=True, annots=(note,), resources=picture))
        self.refused(self.outbox("check", folder), "forbidden terms present: ['Woodgrove Bank']")

    def test_picture_descriptions_in_utf16_are_read(self):
        """A tagged PDF describes its pictures in its structure tree, in UTF-16 for any language (as Chrome writes
        it): a forbidden term and a path there are refused."""
        alt = "<FEFF" + "Woodgrove Bank logo, C:\\Users\\jane\\logo.png".encode("utf-16-be").hex().upper() + ">"

        def tree(add, stream):
            figure = add(f"<< /Type /StructElem /S /Figure /Alt {alt} >>")
            return f"/StructTreeRoot {add(f'<< /Type /StructTreeRoot /K [{figure} 0 R] >>')} 0 R /MarkInfo << /Marked true >>"
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: make_pdf(path, catalog_extra=tree))
        self.refused(self.outbox("check", folder), "forbidden terms present: ['Woodgrove Bank']",
                     f"{SAMPLE}.pdf: a local path in its properties or links ['C:\\\\Users\\\\jane']")

    def test_a_damaged_pdf_is_refused(self):
        """A file that is no PDF inside is refused with a message, nothing crashes."""
        folder = self.followup([f"{SAMPLE}.pdf"], make=lambda path: path.write_bytes(b"%PDF-1.4 not really"))
        self.refused(self.outbox("check", folder), f"{SAMPLE}.pdf cannot be read as a PDF")


@unittest.skipUnless(has("reportlab", "pypdf", "pdfplumber"), "needs reportlab, pypdf and pdfplumber")
class ThankYouEmail(unittest.TestCase):
    """The case that 2.13 could not carry: a thank-you e-mail with the resume and a work sample."""

    def setUp(self):
        import test_outbox_resume as resume
        self.resume = resume
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.career = self.root / "career"
        (self.career / "job-search").mkdir(parents=True)
        (self.career / "applications").mkdir()
        write_json(self.career / "master-resume.json", resume.MASTER)
        (self.career / "candidate.md").write_bytes(b"# Candidate profile\n\n- Name: Jane Roe\n")

    def test_a_thank_you_e_mail_carries_the_resume_and_a_work_sample(self):
        """gmail, a follow-up folder, the resume in attachments and a PDF work sample: check, approve and begin pass."""
        folder = self.career / "applications" / FOLLOWUP
        folder.mkdir()
        built = self.resume.build(self.resume.MASTER, folder)
        if built.returncode:
            self.skipTest("build_resume.py cannot build a PDF here: " + (built.stderr or built.stdout).strip())
        newer = (folder / "resume.json").stat().st_mtime + 5
        os.utime(folder / self.resume.PDF, (newer, newer))
        make_pdf(folder / f"{SAMPLE}.pdf", info={"Title": "Checkout redesign"})
        write_json(folder / "forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank"]})
        (folder / "message.md").write_bytes(b"Hello Pat,\n\nThank you for the conversation about the Product Designer "
                                            b"role at Northwind. As promised, the checkout case is attached.\n\nJane Roe\n")
        write_json(folder / "application.json", {
            "vacancy": {"key": "other:northwind-product-designer", "title": "Product Designer", "company": "Northwind",
                        "url": ""},
            "channel": "gmail", "from": "jane.roe@example.com",
            "recipient": {"name": "Pat Poster", "address": "pat@northwind.example", "source": "the interview invitation"},
            "subject": "Re: Product Designer interview", "message_file": "message.md",
            "attachments": [self.resume.PDF], "extra_attachments": [f"{SAMPLE}.pdf"], "form_answers": [],
            "repeat_reason": "the user asked for a thank-you note"})
        check = run(OUTBOX, "check", folder, cwd=self.root)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        code = check.stdout.rsplit("code: ", 1)[1].strip()
        for args in (("audit", folder, "--code", code, "--verdict", "GO"), ("approve", folder, "--code", code),
                     ("begin", folder)):
            result = run(OUTBOX, *args, cwd=self.root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

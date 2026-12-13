#!/usr/bin/env python3
"""Extract the text of a LinkedIn "Save to PDF" export (or any PDF profile/resume) to Markdown.

LinkedIn's export has a narrow left column (contact, top skills, languages,
certifications) next to the main column (name, headline, About, experience,
education). A plain text extraction interleaves the two line by line, so each page is
split at the widest empty vertical strip between 15% and 50% of the page width when
there is text on both sides of it. Pages without such a strip are read whole.
--no-split reads every page whole: use it for a resume whose left column holds the
dates of the jobs, so that each date stays next to its job.

Usage (run with the kit's venv interpreter):
    python extract_pdf.py profile.pdf out.md [--no-split]
"""
import argparse
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

MIN_GUTTER = 8                                    # points of empty space that count as a gutter


def split_columns(page):
    """Return [(name, cropped page), ...] - two columns when a gutter is found, else the page."""
    words = page.extract_words()
    x0, top, x1, bottom = page.bbox               # a page does not always start at (0, 0)
    width = int(x1 - x0)
    if not words or width <= 0:
        return [("page", page)]
    covered = [False] * (width + 1)
    for w in words:
        for x in range(max(0, int(w["x0"] - x0)), min(width, int(w["x1"] - x0)) + 1):
            covered[x] = True
    best, start = None, None
    for x in range(int(width * 0.15), int(width * 0.5) + 1):
        if covered[x]:
            start = None
            continue
        start = x if start is None else start
        if best is None or x - start > best[1] - best[0]:
            best = (start, x)
    if best and best[1] - best[0] >= MIN_GUTTER:
        cut = x0 + (best[0] + best[1]) / 2
        left = [w for w in words if w["x1"] <= cut]
        right = [w for w in words if w["x0"] >= cut]
        if left and right:                        # a sidebar may run onto the next page with one word
            return [("left column", page.crop((x0, top, cut, bottom))),
                    ("main column", page.crop((cut, top, x1, bottom)))]
    return [("page", page)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf")
    ap.add_argument("out_md")
    ap.add_argument("--no-split", action="store_true",
                    help="read every page whole (a resume with a date column)")
    args = ap.parse_args()

    import pdfplumber

    src = Path(args.pdf)
    if not src.is_file():
        sys.exit(f"error: file not found: {src}")
    parts, total = [f"# Extracted from {src.name}", ""], 0
    try:                                          # pdfminer raises its own types, also while it reads a page
        with pdfplumber.open(src) as pdf:
            pages = pdf.pages
            for number, page in enumerate(pages, 1):
                for name, region in ([("page", page)] if args.no_split else split_columns(page)):
                    text = (region.extract_text() or "").strip()
                    total += len(text)
                    parts += [f"## Page {number} - {name}", "", text or "(no text)", ""]
    except Exception as exc:
        sys.exit(f"error: cannot read {src.name} ({type(exc).__name__}) - if it is password-protected "
                 "or damaged, ask for a new LinkedIn export or a text resume")
    out = Path(args.out_md)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"text: {out} ({total} characters from {len(pages)} page(s))")
    if total < 300:
        print("warning: almost no text - the PDF may be a scan or an image; ask for the "
              "LinkedIn export or a text resume instead")


if __name__ == "__main__":
    main()

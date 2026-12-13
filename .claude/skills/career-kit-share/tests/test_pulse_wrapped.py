"""pulse.py reads a Pulse or Watch list entry whose text wraps onto indented lines, as an
editor that wraps Markdown leaves it."""
import unittest

from _kit import load, script

PULSE = script("career-job-hunt", "pulse.py")


class WrappedEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pulse = load(PULSE, "kit_pulse_wrapped")

    def config(self, text, tmp):
        path = tmp / "candidate.md"
        path.write_text(text, encoding="utf-8")
        return self.pulse.read_config(path)

    # Until 2.11.0 (the review of the merged kit): the lines of an entry were joined with line breaks,
    # and a word list stopped at the end of a line, so "Lead, Head, Principal" on the wrapped line was
    # dropped without a word; 2.10.0 read the whole list.
    def test_a_wrapped_skip_list_is_read_whole(self):
        """'Skip titles with:' continued on an indented line keeps every word."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            _, skip, *_ = self.config(
                "## Search preferences\n"
                "- Pulse: Feeds: `https://jobs.dou.ua/vacancies/feeds/?category=Design`. Skip titles with: Intern, Junior,\n"
                "  Lead, Head, Principal. Notify from score 80.\n", Path(tmp))
        for word in ("Intern Designer", "Junior Designer", "Lead Designer", "Head of Design", "Principal Designer"):
            with self.subTest(title=word):
                self.assertTrue(skip.search(word))
        self.assertIsNone(skip.search("Product Designer"))

    def test_sub_bullets_stay_apart_and_their_wrapped_lines_join_them(self):
        """A sub-bullet ends its list; a wrapped line without a bullet sign belongs to the sub-bullet above."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            feeds, skip, titles, boards, problems, _ = self.config(
                "## Search preferences\n"
                "- Watch list (design teams that hire remotely): Title words: Designer, UX,\n"
                "  UI. Key `web:<name>/<job id>`.\n"
                "  - northwind | Greenhouse `northwind` | hires in Lisbon and\n"
                "    Toronto\n"
                "  - contoso | Ashby `contoso-design` | remote\n", Path(tmp))
        self.assertEqual([b["name"] for b in boards], ["northwind", "contoso"])
        for title in ("Product Designer", "UX Researcher", "UI Engineer"):
            with self.subTest(title=title):
                self.assertTrue(titles.search(title))

    # Until 2.11.0 (the final check of the fixes): every indented line without a bullet sign was joined
    # to the line above, so a field on a line of its own ran into the skip list ("Junior Notify from
    # score 80") and a numbered Watch list read no board at all.
    def test_a_field_on_its_own_line_ends_the_list_above(self):
        """'Skip titles with:' and 'Notify from score' on lines of their own, without full stops."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            feeds, skip, *_ = self.config(
                "## Search preferences\n"
                "- Pulse: Feeds: `https://jobs.dou.ua/vacancies/feeds/?category=Design`\n"
                "  Skip titles with: Intern, Junior\n"
                "  Notify from score 80\n", Path(tmp))
        self.assertEqual(feeds, ["https://jobs.dou.ua/vacancies/feeds/?category=Design"])
        self.assertTrue(skip.search("Junior Designer"))
        self.assertIsNone(skip.search("Product Designer"))

    # Until 2.11.0 (the last check of the fixes): a label that wrapped before a capital word ("Skip titles
    # / With:") was taken for a field of its own, and a wrapped line that starts with "2. " for an item.
    def test_a_wrapped_label_and_a_wrapped_number_stay_in_their_line(self):
        """'Skip titles\\n  With:' is still the skip list; '...Support Line\\n  2. Notify' is no list item."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            _, skip, titles, boards, problems, _ = self.config(
                "## Search preferences\n"
                "- Pulse: Feeds: `https://feeds.example/jobs.rss`. Skip titles\n"
                "  With: Intern, Junior, Support Line\n"
                "  2. Notify from score 80.\n"
                "- Watch list (design teams): Title\n"
                "  Words: Designer, UX.\n"
                "  - northwind | Ashby `northwind` | x\n", Path(tmp))
        self.assertTrue(skip.search("Junior Designer"))
        self.assertTrue(skip.search("Support Line 2 Agent"))
        self.assertIsNone(skip.search("Support Line 3 Agent"))
        self.assertTrue(titles.search("UX Researcher"))
        self.assertEqual([b["name"] for b in boards], ["northwind"])

    # Until 2.11.0 (the closing check): only a list that started at "1." was read, so boards numbered from
    # 2, a dash item followed by "2.", and Pulse fields numbered from 2 were joined into the line above.
    def test_numbered_lists_that_start_elsewhere(self):
        """A list from 2, a dash item then '2.', and Pulse fields numbered from 2 are all read as items."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            feeds, skip, titles, boards, problems, _ = self.config(
                "## Search preferences\n"
                "- Pulse:\n"
                "  2. Feeds: `https://feeds.example/jobs.rss`\n"
                "  3. Skip titles with: Intern, Junior\n"
                "  4. Notify from score 80\n"
                "- Watch list (design teams): Title words: Designer.\n"
                "  2. northwind | Greenhouse `northwind`\n"
                "  3. contoso | Ashby `contoso-design`\n"
                "  - adatum | Lever `adatum` | remote\n"
                "  2. litware | Ashby `litware`\n", Path(tmp))
        self.assertEqual(feeds, ["https://feeds.example/jobs.rss"])
        self.assertTrue(skip.search("Junior Designer"))
        self.assertIsNone(skip.search("Product Designer"))
        self.assertEqual([b["name"] for b in boards], ["northwind", "contoso", "adatum", "litware"])

    # Until 2.11.0 (the final round): a number line had to follow the number above, so Pulse fields with a
    # gap ("1. 3. 4.") ran into the skip list, and a bold head ("- **Pulse:**") did not count as a line end.
    def test_numbered_fields_with_a_gap_a_bold_head_or_no_colon(self):
        """'1. 3. 4.' fields, fields from 2 under '- **Pulse:**', and '1.' fields under a bare '- Pulse' are read."""
        import tempfile
        from pathlib import Path
        heads_and_numbers = (("- Pulse:", (1, 3, 4)), ("- **Pulse:**", (2, 3, 4)), ("- Pulse", (1, 2, 3)))
        for head, (feeds_n, skip_n, notify_n) in heads_and_numbers:
            with self.subTest(head=head, numbers=(feeds_n, skip_n, notify_n)), tempfile.TemporaryDirectory() as tmp:
                feeds, skip, *_ = self.config(
                    "## Search preferences\n"
                    f"{head}\n"
                    f"  {feeds_n}. Feeds: `https://feeds.example/jobs.rss`\n"
                    f"  {skip_n}. Skip titles with: Intern, Junior\n"
                    f"  {notify_n}. Notify from score 80\n", Path(tmp))
                self.assertEqual(feeds, ["https://feeds.example/jobs.rss"])
                self.assertTrue(skip.search("Junior Designer"))
                self.assertIsNone(skip.search("Product Designer"))

    def test_a_numbered_watch_list_reads_every_board(self):
        """'1. name | System `slug`' items are boards like '- name | System `slug`' items."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            *_, boards, problems, _ = self.config(
                "## Search preferences\n"
                "- Watch list (design teams): Title words: Designer.\n"
                "  1. northwind | Greenhouse `northwind`\n"
                "  2) contoso | Ashby `contoso-design` | remote\n", Path(tmp))
        self.assertEqual([(b["name"], b["slug"]) for b in boards],
                         [("northwind", "northwind"), ("contoso", "contoso-design")])
        self.assertFalse([p for p in problems if "Watch list" in p], problems)


if __name__ == "__main__":
    unittest.main()

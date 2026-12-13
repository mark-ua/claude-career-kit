"""build_plan.py and the glyph check it shares with build_resume.py: every text the plan PDF prints is
checked against the embedded font, so a character the font cannot draw is named in a warning instead
of coming out as an empty box. The fixtures are those of test_build_plan.py."""
import unittest
from pathlib import Path

from _kit import has, load
from test_build_plan import SCRIPT, BuildPlanCase, paste, plan_with

BULLETS = {"type": "bullets", "items": ["Update the headline", "Pin the top five skills"]}


def font_without_a_bullet():
    """A TrueType font inside reportlab that has no "•" and no "·" (a test font of a few letters), or None."""
    if not has("reportlab"):
        return None
    import reportlab
    path = Path(reportlab.__file__).resolve().parent / "fonts" / "hb-test.ttf"
    return path if path.is_file() else None


class Glyphs(BuildPlanCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(SCRIPT, "kit_build_plan_glyphs")    # it imports build_resume.py from the skill next to it

    def texts(self, plan):
        return self.module.printed_texts(self.module.validate(plan))

    def test_every_field_and_label_is_among_the_printed_texts(self):
        """Title, person, intro, headings, block texts, labels, bullet items and table cells are all checked."""
        plan = plan_with({"type": "where", "text": "Edit intro"}, paste("Senior UX Designer", label="Headline"), BULLETS,
                         {"type": "table", "columns": ["#", "Change"], "rows": [["1", "New headline"]]},
                         subtitle="profile as of today", intro=["Strong history of user research."],
                         meta={"labels": {"where": "Wo", "now": "Jetzt", "chars": "Zeichen", "page": "Seite"}})
        texts = self.texts(plan)
        for text in ("LinkedIn: profile update plan", "Jane Roe", "profile as of today", "Strong history of user research.",
                     "1. Top card", "Edit intro", "Senior UX Designer", "Headline", "Update the headline", "Change",
                     "New headline", "Wo", "Jetzt", "Zeichen", "Seite"):
            self.assertIn(text, texts)

    # Until 2.11.0: the glyph check left out the "•" the plan draws before each bullet and the " · " of its
    # subtitle, default footer and paste counts: a Chinese plan built with --font Songti.ttc (which macOS ships
    # and which has no "•") showed empty boxes for every bullet, and the warning (if any) never named "•".
    def test_the_signs_the_plan_adds_are_glyph_checked(self):
        """The texts checked for missing glyphs include "•" when the plan has a bullets block and " · ", and the build names them."""
        self.assertNotIn("•", "".join(self.texts(plan_with(paste("Senior UX Designer")))), "no bullets block, no sign")
        texts = self.texts(plan_with(BULLETS, paste("Senior UX Designer"), subtitle="profile as of today"))
        self.assertIn("•", texts)
        for printed in ("Jane Roe · profile as of today", "LinkedIn: profile update plan · Jane Roe",
                        "Recommended · 18 / 2,600 characters"):
            self.assertIn(printed, texts)
        font = font_without_a_bullet()
        if font:                                          # the build the user runs, with a font that has neither sign
            result = self.build(plan_with(BULLETS, paste("Senior UX Designer")), "--font", font, font)
            self.assertEqual(result.returncode, 0, result.stderr)
            warning = self.summary(result, "warning: the font has no glyph for ")
            self.assertIn("•", warning)
            self.assertIn("·", warning)


if __name__ == "__main__":
    unittest.main()

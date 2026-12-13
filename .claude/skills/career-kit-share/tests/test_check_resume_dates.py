"""check_resume.py, --master: a translated job prints the years of the master resume, and a job that
ended does not become current in the translation."""
import unittest

from _kit import load, script

CHECK = load(script("career-resume-tailor", "check_resume.py"), "kit_check_resume_dates")
ENDED = {"title": "UX Designer", "company": "Tailspin Toys", "dates": "Jun 2016 – Feb 2021"}
RUNNING = {"title": "Product Designer", "company": "Fabrikam", "dates": "Mar 2021 – Present"}
MASTER = {"name": "Jane Roe", "experience": [RUNNING, ENDED]}


def resume(job, dates):
    """A resume whose only job is a translation of `job`, printed with `dates`."""
    return {"name": "Жанна Роу", "meta": {"original_name": "Jane Roe"},
            "experience": [{"title": "Дизайнер", "company": job["company"], "dates": dates, "original": dict(job)}]}


class TranslatedDates(unittest.TestCase):
    # Until 2.11.0 (the validation of the merged kit): only years the translation added were refused, so
    # "черв. 2016 – дотепер" ("to present") printed for a job that ended in 2021 passed the check.
    def test_a_translation_that_drops_a_year_or_makes_a_job_current_is_refused(self):
        """Dropping the end year, printing "present" for an ended job, or another year: refused."""
        for dates in ("черв. 2016 – дотепер", "2016", "черв. 2016 – лют. 2022", "Juni 2016 – heute"):
            with self.subTest(dates=dates):
                problems = CHECK.compare_with_master(resume(ENDED, dates), MASTER)
                self.assertTrue(problems)
                self.assertIn("translation keeps the years", problems[0])

    def test_a_faithful_translation_passes(self):
        """The same years in another language pass; so does "present" for a job that is current."""
        for job, dates in ((ENDED, "черв. 2016 – лют. 2021"), (ENDED, "Juni 2016 – Februar 2021"),
                           (RUNNING, "бер. 2021 – дотепер"), (RUNNING, "März 2021 – heute")):
            with self.subTest(dates=dates):
                self.assertEqual(CHECK.compare_with_master(resume(job, dates), MASTER), [])


if __name__ == "__main__":
    unittest.main()

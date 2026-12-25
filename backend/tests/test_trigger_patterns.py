import unittest

from app.triggers import matches


class PatternTests(unittest.TestCase):
    def test_star_stays_inside_its_folder(self):
        self.assertTrue(matches("implement/ads/CHANGE.md", "implement/ads/*.md"))
        self.assertFalse(matches("implement/ads/done/CHANGE.md", "implement/ads/*.md"))

    def test_double_star_crosses_folders(self):
        for path in ("src/a.py", "src/x/y/a.py"):
            self.assertTrue(matches(path, "src/**/*.py"), path)
        self.assertFalse(matches("lib/a.py", "src/**/*.py"))

    def test_name_pattern_matches_at_any_depth(self):
        for path in ("a.md", "x/y/a.md"):
            self.assertTrue(matches(path, "*.md"), path)

from datetime import date
from functools import partial
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from scripts.render_timeline import canvas, render


class TimelineStyleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def pdf(self, style=None, title='North Plant'):
        if isinstance(style, dict):
            path = self.base / 'style.json'
            path.write_text(json.dumps(style), encoding='utf-8')
            style = path
        output = self.base / 'timeline.pdf'
        rows = [('Design', date(2026, 12, 21), date(2027, 1, 15), 0)]
        # Inspect PDF drawing commands without adding a PDF library dependency.
        printer = partial(canvas.Canvas, invariant=1, pageCompression=0)
        with patch.object(canvas, 'Canvas', printer):
            render(rows, title, 2026, date(2026, 12, 1), output, style=style)
        return output.read_bytes()

    def test_original_style_is_the_default(self):
        original = self.pdf()
        self.assertIn(b'LANDSCAPE', original)
        self.assertEqual(original, self.pdf({}))
        self.assertNotEqual(original, self.pdf(Path(__file__).resolve().parents[1] / 'templates/muted.json'))

    def test_style_applies_colors_logo_proportions_and_stamp(self):
        Image.new('RGBA', (60, 30), '#117799').save(self.base / 'mark.png')
        pdf = self.pdf({
            'year_colors': [['#FF0000', '#FFFFFF']],
            'bar_colors': ['#00FF00', '#112233', '#445566'],
            'logo': 'mark.png',
            'exhibit': 'Exhibit A',
        })
        self.assertEqual(pdf.count(b'1 0 0 rg'), 2)
        self.assertIn(b'0 1 0 rg', pdf)
        self.assertIn(b'88 0 0 44 ', pdf)
        self.assertIn(b'Exhibit A', pdf)
        self.assertNotIn(b'LANDSCAPE', pdf)

    def test_reject_ambiguous_styles(self):
        for style in ({'year_colors': []}, {'year_colors': [['#fff', '#FFFFFF']]},
                      {'bar_colors': ['#FFFFFF']}, {'logo': '../mark.png'},
                      {'exhibit': 'A\nB'}, {'exhibit': 'W' * 100}, {'logos': []}):
            with self.subTest(style=style), self.assertRaises(ValueError):
                self.pdf(style)

    def test_logo_reserves_space_for_title(self):
        Image.new('RGB', (80, 50)).save(self.base / 'mark.jpg')
        title = 'W' * 34
        self.pdf(title=title)
        with self.assertRaisesRegex(ValueError, 'title'):
            self.pdf({'logo': 'mark.jpg'}, title)

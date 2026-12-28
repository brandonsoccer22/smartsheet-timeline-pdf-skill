from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from scripts import project_intake as intake, settings as cfg
from scripts.render_exhibit import read


DETAILS = ['--project', 'Blue Heron', '--owner', 'Utility District', '--location', 'Example County']
DATES = ['--start', 'assembly', '2027-05-06', '--start', 'design', '2027-02-01',
         '--start', 'site', '2027-07-12']


class IntakeTests(TestCase):
    def setUp(self):
        scratch = cfg.ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.starter = self.base / 'new-project-starter.json'
        self.jobs = self.base / 'profiles/jobs'
        self.blank = read(cfg.ROOT / 'templates/new-project.json')
        self.blank['name'] = ''
        job = self.blank['project']
        job.update(owner='', project='', location='', title='', exhibit='EXHIBIT B',
                   logo='mark.png', firm_lines=['Example engineering'])
        for item, key in zip(self.blank['starts'], ['design', 'site', 'assembly']):
            item.update(key=key, label=key.title() + ' date', date='')
        (self.base / 'layout.json').write_bytes((cfg.ROOT / 'templates/exhibit-layout.json').read_bytes())
        Image.new('RGB', (32, 12), 'blue').save(self.base / 'mark.png')
        for mock in (patch.object(cfg, 'ROOT', self.base),
                     patch.object(cfg, 'settings', return_value={'EXHIBIT_LAYOUT': 'layout.json'}),
                     patch('scripts.smartsheet_api._request', side_effect=AssertionError('Network access'))):
            mock.start()
            self.addCleanup(mock.stop)

    def intake(self, *args):
        self.starter.write_text(json.dumps(self.blank))
        self.out = StringIO()
        with redirect_stdout(self.out), redirect_stderr(self.out):
            return intake.main(list(args))

    def test_partial_answers_only_prompt_for_gaps_and_never_save(self):
        self.intake()
        self.assertIn('Project name', self.out.getvalue())
        self.assertIn('Assembly date', self.out.getvalue())
        self.intake('--project', 'Blue Heron', '--location', 'Example State', *DATES[:6], '--prepare')
        transcript = self.out.getvalue()
        self.assertIn('Owner', transcript)
        self.assertIn('Site date', transcript)
        for supplied in ('Project name', 'Location', 'Assembly date', 'Design date'):
            self.assertNotIn(supplied, transcript)
        self.assertFalse(self.jobs.exists())

    def test_unconfigured_destination_cannot_produce_a_live_request(self):
        self.blank['workspace_id'] = None
        with self.assertRaises(SystemExit):
            self.intake(*DETAILS, *DATES, '--prepare')
        self.assertIn('no destination', self.out.getvalue())
        self.assertFalse(self.jobs.exists())

    def test_named_dates_branding_and_isolated_local_draft(self):
        self.intake(*DETAILS, *DATES)
        self.assertFalse(self.jobs.exists())
        draft, pdf = self.intake(*DETAILS, *DATES, '--prepare')
        request = read(draft)
        self.assertEqual(request['workspace_id'], 1000)
        self.assertEqual([(s['row'], s['date']) for s in request['starts']],
                         [(3, '2027-02-01'), (6, '2027-07-12'), (13, '2027-05-06')])
        self.assertEqual(request['name'], 'Blue Heron')
        self.assertEqual(request['project']['project'], 'BLUE HERON')
        self.assertEqual(request['project']['exhibit'], 'EXHIBIT B')
        self.assertEqual(request['project']['firm_lines'], ['Example engineering'])
        self.assertEqual((draft.parent / 'logo.png').read_bytes(), (self.base / 'mark.png').read_bytes())
        self.assertEqual(read(self.starter), self.blank)
        self.assertFalse(pdf.exists())
        self.assertIn('scripts/create_project.py', self.out.getvalue())
        self.assertNotIn('--apply', self.out.getvalue())
        second, _ = self.intake(*DETAILS, *DATES, '--exhibit', 'Exhibit A', '--prepare')
        self.assertNotEqual(second, draft)
        self.assertEqual(read(second)['project']['exhibit'], 'EXHIBIT A')
        self.assertEqual(read(draft), request)

    def test_unclear_impossible_unknown_and_repeated_dates(self):
        for dates in (['--start', 'site', '4/5'], ['--start', 'site', '2027-02-29'],
                      ['--start', 'other', '2027-02-01'], DATES + DATES[:3]):
            with self.subTest(dates=dates), self.assertRaises(SystemExit):
                self.intake(*DETAILS, *dates, '--prepare')
        self.assertFalse(self.jobs.exists())

    def test_no_example_dates_or_existing_sheet_can_be_reused(self):
        for item, key, value in [(self.blank['starts'][0], 'date', '2027-01-01'),
                                 (self.blank['project'], 'sheet_id', 123),
                                 (self.blank['starts'][1], 'task', 'Another task')]:
            with self.subTest(key=key), patch.dict(item, {key: value}), self.assertRaises(SystemExit):
                self.intake(*DETAILS, *DATES, '--prepare')
        self.assertFalse(self.jobs.exists())

    def test_short_label_preserves_full_title_and_test_markers(self):
        name = 'The Blue Heron Water Reclamation Facility Expansion'
        args = ['--project', name, *DETAILS[2:], *DATES, '--sheet-name', 'Blue Heron', '--prepare']
        with self.assertRaises(SystemExit):
            self.intake(*args)
        self.assertFalse(self.jobs.exists())
        draft, _ = self.intake(*args, '--short-name', 'Blue Heron', '--test')
        request = read(draft)
        self.assertIn(name, request['project']['title'])
        self.assertEqual(request['project']['project'], 'BLUE HERON')
        self.assertTrue(request['name'].startswith('TEST ONLY'))
        self.assertEqual(request['project']['exhibit'], 'TEST ONLY')

    def test_logo_cannot_escape_the_starter_folder(self):
        self.blank['project']['logo'] = '../outside.png'
        with self.assertRaises(SystemExit):
            self.intake(*DETAILS, *DATES, '--prepare')
        self.assertFalse(self.jobs.exists())

from contextlib import redirect_stdout
import getpass
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import warnings

from scripts import settings as cfg, setup


LINK = 'https://app.smartsheet.com/sheets/Example1'
FAKE = 'dummy_test_value'
ITEM = {'id': 123, 'resourceType': 'template', 'permalink': LINK}


class SetupTests(TestCase):
    def setUp(self):
        scratch = cfg.ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        for mock in (patch.object(cfg, 'ENV', Path(tmp.name) / '.env'), patch.dict(os.environ, {}, clear=True)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_input_is_private_and_rerunning_preserves_settings(self):
        output = StringIO()
        with patch.object(setup, 'ask', side_effect=['123', FAKE]) as prompt, redirect_stdout(output):
            setup.configure()
            self.assertTrue(prompt.call_args.kwargs['secret'])
            before = cfg.ENV.read_bytes()
            self.assertEqual(cfg.settings()[cfg.TOKEN], FAKE)
            setup.save_changes({'EXHIBIT_LAYOUT': 'private path/layout.json'})
            setup.configure()
            setup.status()
            self.assertEqual(prompt.call_count, 2)
            self.assertNotIn(FAKE, output.getvalue())
            self.assertIn('123', output.getvalue())
            self.assertNotEqual(before, cfg.ENV.read_bytes())
        if os.name != 'nt':
            self.assertEqual(cfg.ENV.stat().st_mode & 0o777, 0o600)
        with patch.object(setup, 'ask', return_value='replacement'):
            setup.configure(rotate=True)
        self.assertEqual(cfg.settings()['EXHIBIT_LAYOUT'], 'private path/layout.json')
        self.assertEqual(cfg.settings()[cfg.TOKEN], 'replacement')
        self.assertNotIn(FAKE, cfg.ENV.read_text())

    def test_cancel_failure_and_bad_credentials_leave_original_intact(self):
        setup.save_changes({cfg.TEMPLATE: '123', cfg.TOKEN: FAKE})
        original = cfg.ENV.read_bytes()
        with patch.object(setup, 'ask', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            setup.configure(rotate=True)
        with patch.object(setup, 'ask', return_value='two\nlines'), self.assertRaises(ValueError):
            setup.configure(rotate=True)
        with patch.object(setup, 'ask', side_effect=[LINK, 'workspace:12']), \
                patch.object(setup, 'get_json', return_value={'data': []}), self.assertRaises(ValueError):
            setup.configure(change_template=True)
        with patch.object(setup.os, 'replace', side_effect=OSError), self.assertRaises(OSError):
            setup.save_changes({cfg.TOKEN: 'replaced'})
        self.assertEqual(cfg.ENV.read_bytes(), original)
        self.assertEqual(list(cfg.ENV.parent.iterdir()), [cfg.ENV])

    def test_process_token_is_not_saved_or_echoed(self):
        os.environ[cfg.TOKEN] = FAKE
        with patch.object(setup, 'ask', return_value='123'), redirect_stdout(StringIO()) as out:
            setup.configure()
            setup.status()
            self.assertNotIn(FAKE, out.getvalue())
            self.assertNotIn(FAKE, cfg.ENV.read_text())
            with self.assertRaises(ValueError):
                setup.configure(rotate=True)

    def test_terminal_never_permits_echo_or_redirected_input(self):
        with patch.object(sys.stdin, 'isatty', return_value=False), \
                patch.object(getpass, 'getpass') as get, self.assertRaises(setup.PromptUnavailable):
            setup.ask('Secret', secret=True, terminal=True)
        get.assert_not_called()

        def insecure(*args):
            warnings.warn('Unable to disable echo.', getpass.GetPassWarning)
            self.fail('Must stop before fallback to visible input')

        with patch.object(sys.stdin, 'isatty', return_value=True), \
                patch.object(sys.stderr, 'isatty', return_value=True), \
                patch.object(getpass, 'getpass', side_effect=insecure), self.assertRaises(setup.PromptUnavailable):
            setup.ask('Secret', secret=True, terminal=True)

    def test_unavailable_gui_supplies_the_same_operation_for_the_terminal(self):
        with patch.object(setup, 'ask', side_effect=setup.PromptUnavailable), \
                patch.object(sys, 'argv', ['setup.py', '--rotate-token']), \
                patch.object(sys, 'stderr', new_callable=StringIO) as stderr, self.assertRaises(SystemExit):
            setup.main()
        self.assertIn('uv run scripts/setup.py --terminal --rotate-token', stderr.getvalue())
        self.assertFalse(cfg.ENV.exists())

    def test_gui_masks_token_and_uses_base_interpreter_resources(self):
        base = cfg.ENV.parent
        for name in ('tcl', 'tk'):
            (base / 'lib' / (name + '8.6')).mkdir(parents=True)
        tk = Mock(TclVersion=8.6, TkVersion=8.6)
        tk.simpledialog.askstring.return_value = FAKE
        with patch.dict(sys.modules, {'tkinter': tk}), patch.object(sys, 'base_prefix', str(base)):
            self.assertEqual(setup.ask('Token', secret=True), FAKE)
        self.assertEqual(tk.simpledialog.askstring.call_args.kwargs['show'], '*')
        tk.Tk.return_value.destroy.assert_called_once()
        self.assertEqual(os.environ['TCL_LIBRARY'], str(base / 'lib' / 'tcl8.6'))
        self.assertEqual(os.environ['TK_LIBRARY'], str(base / 'lib' / 'tk8.6'))

    def test_link_resolves_to_template_only_and_is_never_requested_directly(self):
        pages = [{'data': [{**ITEM, 'resourceType': 'sheet'}], 'lastKey': 'a&b'}, {'data': [ITEM]}]
        with patch.object(setup, 'ask', side_effect=[LINK+'?view=gantt', 'folder:77', FAKE]), \
                patch.object(setup, 'get_json', side_effect=pages) as get:
            setup.configure()
        self.assertEqual(cfg.settings()[cfg.TEMPLATE], '123')
        self.assertEqual(cfg.settings()[cfg.PARENT], 'folder:77')
        self.assertNotIn(LINK, cfg.ENV.read_text())
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[1], '/folders/77/children?childrenResourceTypes=sheets%2Ctemplates&lastKey=a%26b')

    def test_rejects_ordinary_sheet_untrusted_link_and_repeated_page(self):
        with patch.object(setup, 'get_json') as get:
            for link in ('https://example.org/sheets/X', 'http://app.smartsheet.com/sheets/X',
                         'https://app.smartsheet.com' + '@' + 'other.invalid/templates/X', '0'):
                with self.assertRaises(ValueError):
                    setup.resolve_template(FAKE, link, 'workspace:10')
            get.assert_not_called()
            get.return_value = {'data': [{**ITEM, 'resourceType': 'sheet'}]}
            with self.assertRaises(ValueError):
                setup.resolve_template(FAKE, '123', 'workspace:10')
            get.return_value = {'data': [], 'lastKey': 'same'}
            with self.assertRaises(ValueError):
                setup.resolve_template(FAKE, LINK, 'workspace:10')
            self.assertEqual(get.call_count, 3)

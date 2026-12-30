import json
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/fixtures/ios-windows'
READ = '''
import { readFileSync } from 'node:fs';
const { closerOf, gapsOf, placed, regionOf, toScreen, windowOf } = await import(process.argv[1]);
const told = {};
for (const file of process.argv.slice(2)) {
  const { screen, size, top, isQuestion, elements, hits } = JSON.parse(readFileSync(file, 'utf8'));
  const view = placed(elements, hits.map(([x, y, key]) => ({ point: [x, y], key })), screen, { top, size });
  const { items, area, grants } = windowOf(view.elements, view.extent, isQuestion);
  told[file.split('/').pop().replace('.json', '')] = {
    items: items.map(({ kind, text, marks, value, role, x, y }) => ({ line: [kind, text, ...marks, ...(value ? [value] : []), ...(role ? [role] : [])].join(' | '), at: [x, y], touched: toScreen([x, y], screen, view.quarter) })),
    area, grants: grants?.text, closes: closerOf(items)?.text, gaps: gapsOf(view.elements, regionOf(view), []).length,
  };
}
console.log(JSON.stringify(told));
'''


class IosWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which('node')
        if not node:
            raise unittest.SkipTest('Requires installed Node')
        files = sorted(map(str, FIXTURES.glob('*.json')))
        read = subprocess.run([node, '--input-type=module', '-e', READ, str(ROOT / 'plugins/flutter-knowledge/mcp/ios-window.mjs'), *files], capture_output=True, text=True, timeout=60)
        if read.returncode:
            raise AssertionError(read.stderr)
        cls.told = json.loads(read.stdout)

    def lines(self, name):
        return [item['line'] for item in self.told[name]['items']]

    def place(self, name, text):
        return next(item for item in self.told[name]['items'] if text in item['line'])

    def near(self, place, wanted, most=6):
        self.assertTrue(all(abs(one - other) <= most for one, other in zip(place, wanted)), f'{place} is not at {wanted}')

    def test_a_question_lists_what_it_says_and_which_button_agrees(self):
        self.assertEqual(self.lines('question'), ['text | Allow \u201cProbe\u201d to use your location?', 'text | Probe', 'text | Allow Once | button', 'text | Allow While Using App | button | allow', 'text | Don\u2019t Allow | button | deny'])
        self.assertEqual((self.told['question']['grants'], self.told['question']['closes']), ('Allow While Using App', 'Don\u2019t Allow'))

    def test_parts_that_the_tree_leaves_out_are_listed_from_the_places_where_they_lie(self):
        self.assertEqual([line for line in self.lines('files') if 'button' in line], [
            'text | Back | button', 'text | Forward | button | disabled', 'text | Cancel | button', 'text | More | button', 'text | Recents | button | selected', 'text | Shared | button', 'text | Browse | button'])
        self.assertIn('field | Search', self.lines('files'))
        self.assertTrue(any(line.startswith('text | trip-') and '.txt, Text file, ' in line for line in self.lines('files')), self.lines('files'))
        self.assertEqual([line for line in self.lines('photos') if 'Photo |' not in line and line != 'text | Photo'], [
            'text | Cancel | button', 'text | Photos | button | selected', 'text | Collections | button', 'text | Sort and Filter | button', 'text | Search | button'])
        self.assertEqual(self.lines('photos').count('text | Photo'), 6)

    def test_a_page_is_read_without_its_double_texts(self):
        page = ['text | Welcome back', 'field | Email', 'field | Password | obscured | 0', 'switch | Keep me signed in | off', 'text | Cairo | button', 'text | Sign in | button', 'text | Nothing sent', 'text | Forgot it? | link', 'text | Back to the app | link']
        for name in ('page', 'sign-in-page'):
            with self.subTest(name):
                self.assertEqual([line for line in self.lines(name) if line in page], page)
                self.assertNotIn('text | Email', self.lines(name))

    def test_the_keys_of_the_keyboard_stay_out_and_end_what_scrolls(self):
        self.assertEqual(self.lines('page-with-keys')[-3:], ['text | Previous | button | disabled', 'text | Next | button', 'text | Done | button'])
        self.assertEqual(self.lines('alert'), ['text | Delete it?', 'text | This cannot be undone', 'field | Reason', 'text | Keep | button', 'text | Delete | button'])
        self.assertLess(self.told['page-with-keys']['area']['bottom'], 600)
        self.assertGreater(self.told['page']['area']['bottom'], 800)

    def test_a_touch_goes_where_the_part_is_drawn(self):
        for name, text, place in (('share-sheet', 'Copy', (70, 797)), ('sign-in-page', 'Sign in', (184, 569)), ('sign-in-page', 'Cancel', (38, 100)), ('page', 'Sign in', (184, 553)),
                                  ('share-sheet-ipad', 'Copy', (276, 381)), ('files-ipad', 'Cancel', (539, 108))):
            with self.subTest(f'{name}: {text}'):
                self.near(self.place(name, text)['touched'], place)

    def test_a_turned_phone_is_touched_in_its_own_upright_places(self):
        for name, text, at, touched in (('share-sheet-sideways', 'Copy', (168, 325), (325, 706)), ('photos-sideways', 'Search', (814, 356), (356, 60)), ('page-sideways', 'Close', (100, 25), (25, 774))):
            with self.subTest(name):
                part = self.place(name, text)
                self.near(part['at'], at)
                self.near(part['touched'], touched)

    def test_what_closes_a_window_is_its_topmost_way_out(self):
        self.assertEqual({name: told['closes'] for name, told in self.told.items() if name not in ('question', 'alert', 'share-sheet')}, {
            'files': 'Cancel', 'files-ipad': 'Cancel', 'photos': 'Cancel', 'photos-sideways': 'Cancel', 'page': 'Close', 'page-sideways': 'Close', 'page-with-keys': 'Close', 'sign-in-page': 'Cancel',
            'share-sheet-ipad': 'close', 'share-sheet-sideways': 'Close'})
        self.assertEqual([self.told[name].get('closes') for name in ('alert', 'share-sheet')], [None, None])


if __name__ == '__main__':
    unittest.main()

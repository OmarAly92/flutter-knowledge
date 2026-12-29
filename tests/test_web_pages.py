import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/fixtures/web-pages'
SERVER = ROOT / 'plugins/flutter-knowledge/mcp'
CHROME = os.environ.get('CHROME_EXECUTABLE') or next((str(path) for path in (
    Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
    Path(shutil.which('google-chrome') or '/missing'),
    Path(shutil.which('chromium') or '/missing'),
) if path.is_file()), None)


FILLED = [['type', 'Name', 'Mona $5'], ['type', 'Card number', '4242'], ['type', 'Expiry', '12/30/99'], ['type', 'PIN', '"1\\2"'], ['type', 'City', 'luxor'],
          ['type', 'Delivery', '2027-03-14'], ['press', 'I accept the terms'], ['press', 'Cash']]
WALKS = {
    'first look': [['list']],
    'sent by its button': [*FILLED, ['press', 'Pay now'], ['list']],
    'sent by the keyboard': [*FILLED, ['press', 'Name'], ['submit'], ['list']],
    **{f'tap {name}': [['press', name], ['list']] for name in ('Add a gift', 'Follow us', 'Help', 'Place order', 'Close')},
    'what does not fit': [['submit'], ['type', 'City', 'Aswan'], ['press', 'City'], ['type', 'Delivery', 'soon'], ['type', 'Coupon', 'x'], ['forget'], ['press', 'Close']],
    'scrolled': [['place', 'Place order'], ['scroll', 'down'], ['scroll', 'down'], ['list'], ['place', 'Place order'], ['scroll', 'up']],
}


class WebPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which('node')
        if not node or not CHROME:
            raise unittest.SkipTest('Requires installed Node and Chrome; no browser is downloaded')
        env = dict(os.environ)
        if shutil.which('npm'):
            modules = subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True, check=True).stdout.strip()
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), modules]))
        if subprocess.run([node, '-e', "require('playwright')"], env=env, capture_output=True).returncode:
            raise unittest.SkipTest('Requires installed Playwright Node package; no package is installed')
        result = subprocess.run([node, str(FIXTURES / 'page.mjs'), CHROME, str(SERVER), str(FIXTURES / 'checkout.html'), json.dumps(WALKS)],
                                env=env, capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise RuntimeError(result.stderr)
        cls.answers = json.loads(result.stdout)

    def test_a_page_is_listed_as_a_person_sees_it(self):
        self.assertEqual(self.answers['first look'][0], [
            'web page "Checkout"', '"Your order"', '"Total: EGP 120 for two books"', '"Nothing to pay on delivery"', 'field "Name", empty', 'field "Card number", empty', 'field "Expiry", empty',
            'field "PIN", 2 hidden characters', 'field "City", has "Cairo"', 'field "Delivery", empty', 'field "Coupon", empty, disabled', 'checkbox "I accept the terms", off', '"terms", link',
            'radio "Cash", off', '"Pay now", button', '"Add a gift", tappable', '"Close", button', 'image "Free delivery"', '"Follow us", button', '"Help", button', 'frame "bank.example.invalid"', '"Nothing yet"',
            'Hidden behind something else: "Old price"', 'It scrolls further down: `read` returns all of it.'])

    def test_a_form_is_filled_in_and_sent_as_by_hand(self):
        by_button, by_key = self.answers['sent by its button'], self.answers['sent by the keyboard']
        self.assertEqual(by_button[:-1], ['done'] * 9)
        for listed in (by_button[-1], by_key[-1]):
            self.assertIn('"Mona $5 12/30 "1\\2" Luxor 2027-03-14 on cash 4242"', listed)
            self.assertIn('checkbox "I accept the terms", on', listed)

    def test_a_tap_reaches_every_kind_of_button(self):
        for name, result in (('Add a gift', '"pointerdown mousedown pointerup mouseup click"'), ('Follow us', '"followed"'), ('Help', '"help"'), ('Place order', '"Placed", button')):
            with self.subTest(name):
                self.assertIn(result, self.answers[f'tap {name}'][-1])
        self.assertNotIn('"Close", button', self.answers['tap Close'][-1])

    def test_what_does_not_fit_is_answered(self):
        self.assertEqual(self.answers['what does not fit'], ['none', 'choose Cairo, Luxor', 'choose Cairo, Luxor', 'refused date', 'disabled', 'gone'])

    def test_it_scrolls_to_its_end_and_says_where_things_are(self):
        before, first, last, listed, after, up = self.answers['scrolled']
        self.assertEqual((before[2], first, last, after[2], up), ('off', 'done', 'end', '', 'done'))
        self.assertGreater(int(before[1]), 1000)
        self.assertLess(int(after[1]), 1000)
        self.assertNotIn('It scrolls further down: `read` returns all of it.', listed)


if __name__ == '__main__':
    unittest.main()

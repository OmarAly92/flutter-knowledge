import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/flutter-knowledge/skills/html-to-widget/scripts'))

import symbol_font


FIXTURES = ROOT / 'tests/fixtures/layout-tree'
SCRIPT = ROOT / 'plugins/flutter-knowledge/skills/html-to-widget/scripts/layout-tree.js'
CAPTURE = ROOT / 'plugins/flutter-knowledge/skills/html-to-widget/scripts/capture_html.py'
CHROME = os.environ.get('CHROME_EXECUTABLE') or next((str(path) for path in (
    Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
    Path(shutil.which('google-chrome') or '/missing'),
    Path(shutil.which('chromium') or '/missing'),
) if path.is_file()), None)


class LayoutTreeBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which('node')
        if not node or not CHROME:
            raise unittest.SkipTest('Requires installed Node and Chrome; no browser is downloaded')
        env = dict(os.environ)
        if shutil.which('npm'):
            modules = subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True, check=True).stdout.strip()
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), modules]))
        dependency = subprocess.run([node, '-e', "require('playwright')"], env=env, capture_output=True, text=True)
        if dependency.returncode:
            raise unittest.SkipTest('Requires installed Playwright Node package; no package is installed')
        result = subprocess.run([node, str(FIXTURES / 'browser.cjs'), CHROME,
                                 str(FIXTURES / 'composition.html'), str(SCRIPT)],
                                env=env, capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise RuntimeError(result.stderr)
        cls.facts = json.loads(result.stdout)

    def composition(self, name='shell'):
        value = self.facts[name]
        self.assertIsNotNone(value, 'captureComposition must return capture and outside-screen facts')
        return value

    def test_chat_subtree_retains_legacy_geometry_and_finds_shell_handle(self):
        legacy = self.facts['legacy']
        self.assertEqual((legacy['tag'], legacy['x'], legacy['y'], legacy['w'], legacy['h']),
                         ('main', 0, 0, 360, 600))
        facts = self.composition()
        self.assertEqual(facts['screen']['tree'], legacy)
        outside = {item['selector']: item for item in facts['outsideScreen']}
        self.assertIn('#drawer-handle', outside)
        self.assertTrue(outside['#drawer-handle']['control'])
        self.assertTrue(outside['#drawer-handle']['inCapture'])
        self.assertEqual(outside['#drawer-handle']['bounds'], {'x': 12, 'y': 8, 'w': 40, 'h': 24})
        self.assertIn('#nav', outside)
        self.assertEqual(facts['capture']['selector'], '.sa-appwrap')
        self.assertEqual(facts['capture']['bounds'], {'x': 0, 'y': 0, 'w': 360, 'h': 640})
        self.assertEqual(facts['viewport']['dpr'], 2)

    def test_narrow_capture_reports_pixels_lost_above_screen_and_outside_shell(self):
        facts = self.composition('narrow')
        self.assertIn('#drawer-handle', facts['capture']['omittedSelectors'])
        self.assertTrue(facts['capture']['hasOutsideScreenOmissions'])
        self.assertIn('#external', self.composition()['capture']['omittedSelectors'])
        self.assertFalse(self.composition('viewport')['capture']['hasOutsideScreenOmissions'])

    def test_overlay_and_visibility_follow_current_browser_state(self):
        facts = self.composition()
        visible = {item['selector']: item for item in facts['visible']}
        self.assertEqual(visible['#overlay']['role'], 'dialog')
        self.assertTrue(visible['#overlay-action']['control'])
        for selector in ('#display-none', '#offscreen', '#transparent-child', '#clipped', '#hidden'):
            with self.subTest(selector=selector):
                self.assertNotIn(selector, visible)
        self.assertIn('#visibility-override', visible)
        self.assertEqual(visible['#partial']['visibleBounds']['h'], 10)
        closed = {item['selector'] for item in self.composition('closed')['visible']}
        self.assertNotIn('#overlay', closed)
        self.assertNotIn('#overlay-action', closed)

    def test_generated_decoration_is_recorded_even_when_host_has_no_box(self):
        decoration = next((item for item in self.composition()['outsideScreen']
                           if item['selector'] == '#decoration::before'), None)
        self.assertIsNotNone(decoration)
        self.assertFalse(decoration['control'])
        self.assertEqual(decoration['bounds'], {'x': 404, 'y': 70, 'w': 8, 'h': 40})
        self.assertFalse(decoration['inCapture'])
        self.assertNotIn('#invisible-decoration::before',
                         {item['selector'] for item in self.composition()['visible']})

    def test_missing_capture_boundary_fails_instead_of_extracting_other_pixels(self):
        self.assertIn('nothing matches #missing', self.facts['invalid'] or '')

    def test_paint_containment_and_fixed_containing_blocks_clip_visible_composition(self):
        visible = {item['selector'] for item in self.composition()['visible']}
        self.assertNotIn('#paint-clipped', visible)
        self.assertNotIn('#fixed-clipped', visible)
        self.assertIn('#fixed-escape', visible)

    def test_nonfixed_decoration_is_reported_for_manual_geometry_inspection(self):
        unresolved = {item['selector']: item for item in self.composition()['unresolvedDecorations']}
        self.assertEqual(unresolved['#unresolved-decoration::after']['geometry'], 'unresolved')
        self.assertEqual(unresolved['#unresolved-decoration::after']['relation'], 'outside')


@unittest.skipUnless(CHROME, 'Requires installed Chrome; no browser is downloaded')
class ReferenceCaptureTests(unittest.TestCase):
    def capture(self, folder, *args):
        return subprocess.run([sys.executable, str(CAPTURE), *args], cwd=folder, env={**os.environ, 'CHROME': CHROME}, capture_output=True, text=True, timeout=120)

    def test_it_photographs_the_full_width_and_measures_the_texts(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'page.html').write_text(
                '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                '<body style="margin:0"><div style="height:100px;border-right:20px solid #f00">'
                '<p style="margin:0;padding:30px 0 0 40px;font:700 16px/20px Arial;color:#102030">Trips · 3 \u0631\u062d\u0644\u0627\u062a</p></div><p id="later" style="display:none">Later</p>', encoding='utf-8')
            done = self.capture(folder, 'page.html')
            self.assertEqual(done.returncode, 0, done.stderr)
            out = Path(folder) / 'design/reference'
            with Image.open(out / 'page.png') as image:
                self.assertEqual(image.size, (750, 1624))
                right_edge = image.convert('RGB').getpixel((749, 50))
            facts = json.loads((out / 'page.json').read_text())
            layout = (out / 'page.txt').read_text()
            state = self.capture(folder, 'page.html', '--run', "document.getElementById('later').style.display = 'block'", '--name', 'page_later')
            later = json.loads((out / 'page_later.json').read_text())
            self.assertEqual(state.returncode, 0, state.stderr)
            missing = self.capture(folder, 'nothing.html')
        self.assertEqual(right_edge, (255, 0, 0), 'the picture must reach the right edge of the page')
        self.assertEqual((facts['width'], facts['height'], facts['scale']), (375, 812, 2))
        (text,) = facts['texts']
        self.assertEqual((text['text'], text['x'], text['size'], text['weight'], text['color'], text['lines']), ('Trips · 3 \u0631\u062d\u0644\u0627\u062a', 40, 16, 700, '#102030ff', 1))
        self.assertAlmostEqual((text['y'] + text['bottom']) / 2, 40, delta=1)
        self.assertIn('"Trips · 3 \u0631\u062d\u0644\u0627\u062a" 16/700 #102030 lh:20', layout)
        self.assertIn(layout.split('\n## ')[1].strip(), done.stdout)
        self.assertIn('Hidden until a script or a rule shows it: p#later "Later"', layout)
        self.assertEqual([item['text'] for item in later['texts']][1:], ['Later'])
        self.assertIn('Not found: nothing.html', missing.stderr)

    def printed(self, body, **files):
        with tempfile.TemporaryDirectory() as folder:
            for name, content in files.items():
                (Path(folder) / name.replace('_', '.')).write_bytes(content)
            (Path(folder) / 'page.html').write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0;font:14px/20px Arial;color:#111827">{body}', encoding='utf-8')
            done = self.capture(folder, 'page.html', '--size', '390x844')
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            made = {str(path.relative_to(folder)): path.read_bytes() for path in Path(folder, 'design/reference').rglob('*') if path.is_file()}
        return done.stdout.split('\n## page')[1].splitlines()[1:], made

    def test_it_prints_the_layout_as_the_browser_laid_it_out(self):
        row = '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:12px 16px;border-bottom:1px solid #e2e8f0"><span>{}</span><b style="font-size:16px">{}</b></div>'
        lines, _ = self.printed(
            f'<section style="background:#f8fafc;border-radius:20px;box-shadow:0 4px 14px rgba(15,23,42,0.16)">{row.format("Cairo", "EGP 70")}{row.format("Luxor", "EGP 95")}</section>'
            '<div style="width:44px;height:44px;border:2px solid rgba(15,23,42,0.5);border-radius:23px"></div>'
            '<div style="font-size:16px;line-height:24px"><span style="font-size:12px;line-height:15px;letter-spacing:0.5px">Later</span></div>'
            '<div style="position:absolute;left:0;right:0;bottom:30px;height:56px;background:linear-gradient(rgba(248,250,252,0),#f8fafc)"></div><script>const open = 1;</script>')
        self.assertEqual(lines[:lines.index('')], [
            'box @0,0 390x162',
            '  box @0,0 390x90 bg:#f8fafc r:20 shadow:0,4,14,#0f172a29',
            '    row main:between cross:center gap:8 @0,0 390x45 pad:12,16 border-bottom:1,#e2e8f0',
            '      "Cairo" 14/400 #111827 lh:20 @16,12 33.5x20',
            '      "EGP 70" 16/700 #111827 lh:20 @318.3,12 55.7x20',
            '    like @0,0 @0,45: "Luxor", "EGP 95"',
            '  box @0,90 48x48 border:2,#0f172a80 r:23',
            '  "Later" 12/400 #111827 ls:0.5 lh:24 @0,138 390x24',
            '  box @0,758 390x56 over bottom:30 bg:linear-gradient(#f8fafc00, #f8fafc)',
            "What its script does: page.html, from line 1"])
        self.assertEqual(lines[lines.index('') + 1:][:5], [
            'Fonts: Arial x5', 'Text styles: 16/700 lh:20 x2, 14/400 lh:20 x2, 12/400 ls:0.5 lh:15', 'Text colors: #111827 x5', 'Backgrounds: #f8fafc, linear-gradient(#f8fafc00, #f8fafc)', 'Borders: 1,#e2e8f0 x2, 2,#0f172a80'])

    def test_several_screens_ask_for_the_list_of_cases_before_the_code(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('one', 'two'):
                (Path(folder) / f'{name}.html').write_text(f'<!doctype html><meta charset="utf-8"><body><p>{name}</p>', encoding='utf-8')
            for pages, is_asked in ((['one.html'], False), (['one.html', 'two.html'], True)):
                done = self.capture(folder, *pages)
                self.assertEqual((done.returncode, done.stderr), (0, ''))
                self.assertEqual('Before the code: the whole picture' in done.stdout.splitlines()[-1], is_asked, pages)

    def test_it_names_what_a_layout_of_plain_boxes_would_hide(self):
        lines, _ = self.printed(
            '<style>.switch{position:relative;width:44px;height:24px;background:#0f766e}.switch::after{content:"";position:absolute;top:2px;right:2px;width:20px;height:20px;border-radius:50%;background:#fff}'
            '.item::before{content:"-";color:#dc2626}</style>'
            '<h1 style="font:700 24px/30px Georgia;margin:0">Trips</h1>'
            '<div style="height:46px;border:2px dashed #94a3b8;border-bottom:2px solid transparent"></div>'
            '<div style="width:100px;height:20px;backdrop-filter:blur(12px);outline:2px solid #0ea5e9"></div>'
            '<div style="width:100px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">A name that is too long</div>'
            '<div style="font-variant-numeric:tabular-nums"><b>12:45</b></div>'
            '<div class="switch"></div><div class="item">Cairo</div>'
            f'<div style="height:20px;background:url(data:image/png;base64,{"A" * 900}) center/cover"></div>'
            '<input type="checkbox" checked style="display:block;margin:0;width:20px;height:20px">'
            '<select style="display:block;border:0;width:60px;height:20px;background:#fff"><option>One</option><option selected>Two</option></select>')
        self.assertEqual(lines[1:lines.index('')], [
            '  "Trips" 24/700 #111827 lh:30 font:Georgia @0,0 390x30',
            '  box @0,30 390x50 border-top:2,dashed,#94a3b8 border-right:2,dashed,#94a3b8 border-bottom:2,transparent border-left:2,dashed,#94a3b8',
            '  box @0,80 100x20 backdrop-filter:blur(12px) outline:2px #0ea5e9',
            '  box @0,100 100x20 clips text-overflow:ellipsis "A name that is too long" 14/400 #111827 lh:20',
            '  box @0,120 390x20 font-variant-numeric:tabular-nums "12:45" 14/700 #111827 lh:20',
            '  box @0,140 44x24 bg:#0f766e',
            '    after @22,142 20x20 bg:#ffffff r:50%',
            '  box @0,164 390x20',
            '    before "-" 14/400 #dc2626',
            '    "Cairo" 14/400 #111827 lh:20',
            '  box @0,184 390x20 bg:url("data:image/png…") background-size:cover background-position:50% 50%',
            '  checkbox on @0,204 20x20',
            '  field @0,224 60x20 bg:#ffffff "Two" 13.3/400 #000000'])
        self.assertEqual(lines[lines.index('') + 1], 'Fonts: Arial x4, Georgia')

    def test_it_writes_each_inline_svg_once_with_the_colors_it_is_drawn_in(self):
        back = '<svg width="{0}" height="{0}" viewBox="0 0 24 24" class="line" style="color:{1}"><path d="M15 6l-6 6 6 6"/></svg>'
        lines, made = self.printed(
            '<style>.line path{fill:none;stroke:currentColor;stroke-width:2}</style>'
            '<svg width="0" height="0"><symbol id="dot" viewBox="0 0 8 8"><circle cx="4" cy="4" r="4" fill="#ff0000"/></symbol><symbol id="bar" viewBox="0 0 10 10"><rect width="10" height="2"/></symbol></svg>'
            f'<button aria-label="Go back">{back.format(18, "#111827")}</button>{back.format(24, "#0f766e")}<svg width="8" height="8"><use href="#dot"/></svg>'
            '<svg width="30" height="30" viewBox="0 0 30 30" fill="#00ff00"><use href="#bar" x="5" y="5" width="20" height="20"/></svg>')
        shown = [line.strip().split(' @')[0] for line in lines if line.strip().startswith('svg')]
        self.assertEqual(shown, ['svg go_back.svg #111827', 'svg go_back.svg #0f766e', 'svg icon_1.svg #ff0000', 'svg icon_2.svg #00ff00'])
        self.assertEqual({name.rsplit('/', 1)[1]: made[name].decode().strip() for name in made if name.endswith('.svg')}, {
            'go_back.svg': '<svg width="18" height="18" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M15 6l-6 6 6 6" fill="none" stroke="#111827" stroke-width="2"/></svg>',
            'icon_1.svg': '<svg width="8" height="8" viewBox="0 0 8 8" xmlns="http://www.w3.org/2000/svg"><g><circle cx="4" cy="4" r="4" fill="#ff0000"/></g></svg>',
            'icon_2.svg': '<svg width="30" height="30" viewBox="0 0 30 30" fill="#00ff00" xmlns="http://www.w3.org/2000/svg"><g transform="translate(5 5) scale(2)"><rect width="10" height="2"/></g></svg>'})

    def test_a_dashed_line_is_cut_where_the_browser_cuts_it(self):
        _, made = self.printed(
            '<svg id="route" width="200" height="200" viewBox="0 0 200 200"><g stroke="#0f766e" stroke-dasharray="6 4" fill="none"><path d="M10 50H40"/></g>'
            '<path d="M100 0A100 100 0 0 1 200 100" stroke="#0f766e" stroke-dasharray="10" stroke-dashoffset="5" fill="none"/>'
            '<circle cx="50" cy="150" r="20" fill="#f0fdfa" stroke="#5eead4" stroke-dasharray="4 2"/><path d="M0 0H9" stroke="#111827"/></svg>')
        icon = made['design/reference/icons/route.svg'].decode()
        self.assertNotIn('dash', icon)
        self.assertIn('<g stroke="#0f766e" fill="none"><path d="M10 50L16 50M20 50L26 50M30 50L36 50" fill="none"/></g>', icon)
        self.assertIn('<circle cx="50" cy="150" r="20" fill="#f0fdfa" stroke="none"/><path stroke="#5eead4" d="M70 150L', icon)
        self.assertIn('<path d="M0 0H9" stroke="#111827"/>', icon)
        curve = next(re.findall(r'M([^M]+)', path) for path in re.findall(r' d="([^"]+)"', icon) if path.startswith('M100 0L'))
        ends = [[tuple(map(float, point.split())) for point in (dash.split('L')[0], dash.split('L')[-1])] for dash in curve]
        lengths = [[100 * math.atan2(x - 100, 100 - y) for x, y in pair] for pair in ends]
        self.assertEqual([[round(length) for length in pair] for pair in lengths], [[0, 5], [15, 25], [35, 45], [55, 65], [75, 85], [95, 105], [115, 125], [135, 145], [155, 157]])

    def test_symbols_the_font_lacks_come_as_a_font_with_the_same_widths(self):
        box = [[(0.1, 0), (0.1, 0.7), (0.5, 0.7), (0.5, 0)]]
        letters = {ord(letter): index for index, letter in enumerate('CairoLux ', 1)}
        plain = symbol_font.font_file('Plain', 400, 0.95, 0.25, [(0.6, box)] * (len(letters) + 1), letters)
        lines, made = self.printed('<style>@font-face{font-family:Plain;src:url(plain.ttf)}</style><p style="font:20px Plain,Arial">Cairo \u2192 Luxor \u2605</p>', plain_ttf=plain)
        font = TTFont(io.BytesIO(made['design/reference/symbols-400.ttf']))
        self.assertEqual({chr(code) for code in font.getBestCmap()}, {'\u2192', '\u2190', '\u2605'})
        self.assertEqual((font['hhea'].ascent, font['hhea'].descent), (950, -250))
        text = json.loads(made['design/reference/page.json'])['texts'][0]
        arrow = font['hmtx'][font.getBestCmap()[0x2192]][0] / 1000
        self.assertAlmostEqual(text['right'] - text['x'], 20 * (0.6 * 12 + arrow), delta=0.3)
        self.assertTrue(any(line.startswith('Plain has no \u2192 \u2605, so a phone takes them from another font') for line in lines))

    def test_it_names_the_lines_that_flutter_rounds(self):
        lines, _ = self.printed('<p style="font:14px/20.4px Arial">Shorter in Flutter</p><p style="font:13px/20.5px Arial">Taller</p><p style="font:15px/20px Arial">The same</p>')
        rounded = [line for line in lines if line.startswith('Flutter rounds')]
        self.assertEqual(rounded, ['Flutter rounds the height of a line of text to whole pixels, and that adds up. Lines that get lower, so give their row this minHeight: 14 px text 20.4. '
                                   'Lines that get taller, so take the difference off a space beside them: 13 px text 20.5.'])

    def test_it_tries_the_design_on_a_small_phone_with_large_text(self):
        page = """<!doctype html><meta charset="utf-8"><body style="margin:0;font:14px/20px Arial"><div style="position:relative;width:390px;height:844px;overflow:hidden;background:#fff">
            <h1 style="margin:0;padding:20px;font-size:24px;line-height:30px">Your next trip to the coast</h1>
            <div style="display:flex;justify-content:space-between;margin:0 20px;width:350px;font-size:20px;line-height:24px"><b>Seven thirty in the morning</b><b>EGP 85</b></div>
            <div style="margin:20px;width:60px;height:40px;border:1px solid #e2e8f0;text-align:center;white-space:nowrap">07:30 AM</div>
            <div style="height:200px;margin:0 20px;overflow:auto"><div>Cairo</div><div>Giza</div><div>Luxor</div><div>Aswan</div><div>Tanta</div><div>Minya</div><div>Sohag</div><div>Qena</div><div>Suez</div></div>
            <p style="margin:20px">Meeting at <b>Gate</b> 2</p><p style="margin:260px 20px 0">Cancel request</p>
            <div style="position:absolute;left:20px;right:20px;bottom:20px;height:56px;border-radius:28px;background:#0f766e;text-align:center;line-height:56px">Continue</div></div>"""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'trip.html').write_text(page, encoding='utf-8')
            (Path(folder) / 'fits.html').write_text('<!doctype html><body style="margin:0"><p>Cairo</p>', encoding='utf-8')
            done = self.capture(folder, 'trip.html', 'fits.html', '--size', '390x844')
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            (picture,) = Path(folder, 'design/reference/small_phone').iterdir()
            with Image.open(picture) as image:
                shown = (picture.name, image.size)
            wide = self.capture(folder, 'trip.html', '--size', '1440x900')
        told = done.stdout[done.stdout.index('The same pages on a 320x568 phone with the text 1.3 times as large, in design/reference/small_phone/'):].splitlines()
        self.assertEqual(told[1], '- trip: "EGP 85" breaks into two lines; "07:30 AM" runs out of its box; "Meeting at Gate 2" lies under "Continue"; "Cancel request" is cut off, and nothing scrolls there')
        self.assertFalse(told[2].startswith('- '), told[2])
        self.assertEqual(shown, ('trip.png', (640, 1136)), 'a page that fits leaves no picture behind')
        self.assertNotIn('The same pages', wide.stdout)

    def test_what_a_small_phone_shortens_on_purpose_or_scrolls_is_no_finding(self):
        head = '<!doctype html><html dir="{0}"><meta charset="utf-8"><body style="margin:0;font:14px/20px Arial"><div style="width:390px;{1};background:#fff">'
        card = '<div style="margin:0 20px 12px;padding:16px;background:#f8fafc;border-radius:16px">{}</div>'
        pages = {
            'right': head.format('rtl', 'height:844px;overflow:hidden') + '<h1 style="margin:0;padding:20px">Trips</h1><div style="display:flex;justify-content:space-between;margin:20px"><b>Cairo to Giza</b><span>EGP 85</span></div></div>',
            'grows': '<style>html{scroll-behavior:smooth}</style>' + head.format('ltr', 'min-height:844px') + ''.join(card.format(f'Trip {number}') for number in range(9)) + '<p>Prices include taxes</p></div>',
            'short': head.format('ltr', 'height:844px') + card.format('<div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">Bibliotheca Alexandrina, gate 2, beside the sea</div>')
                     + card.format('<div style="overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical">The guide waits five minutes at the meeting place, then the tour is cancelled.</div><div>Rules of the trip</div>') + '</div>',
            'cut': head.format('ltr', 'height:844px') + ('<div style="height:60px;overflow:hidden"><div>Cairo to Giza</div><div>Leaves at seven</div><div>{}</div></div>' * 2).format('Two seats left', 'One seat left') + '<p>Prices include taxes</p></div>',
            'button': '<!doctype html><body style="margin:0;font:14px/20px Arial">' + '<div style="height:80px;text-align:right">EGP 85</div>' * 8 + '<div style="text-align:right">EGP 90</div><button aria-label="New trip" style="position:fixed;right:0;bottom:0;width:56px;height:56px"></button>',
        }
        with tempfile.TemporaryDirectory() as folder:
            for name, text in pages.items():
                (Path(folder) / f'{name}.html').write_text(text, encoding='utf-8')
            told = self.capture(folder, *(f'{name}.html' for name in pages), '--size', '390x844').stdout
        found = [line for line in told[told.index('The same pages on a 320x568 phone'):].splitlines()[1:] if line.startswith('- ')]
        self.assertEqual(found, ['- cut: "Two seats left", "One seat left" are cut off, and nothing scrolls there', '- button: "EGP 90" lies under "New trip"'])

    def test_it_keeps_each_box_and_icon_for_the_comparison(self):
        _, made = self.printed(
            '<h1 style="margin:30px 0 0;font:20px/24px Arial">Trips</h1><div style="position:relative;z-index:2;margin:6px 20px 0;height:80px;background:#f0fdfa;border-radius:20px;border:1px solid #99f6e4;box-shadow:0 4px 14px rgba(15,23,42,0.16)">'
            '<svg aria-label="Bell" width="20" height="20" viewBox="0 0 20 20" style="position:absolute;left:10px;top:10px"><path d="M2 2h16v16H2z" fill="#0f766e"/></svg></div>'
            '<div style="width:200px;height:40px;overflow:hidden"><div style="width:300px;height:20px;border-bottom:2px dashed #94a3b8;background:linear-gradient(#fff,#000)"></div></div><div style="height:0;background:#ff0000"></div>')
        found = json.loads(made['design/reference/page.json'])['boxes']
        self.assertEqual(found, [
            {'kind': 'box', 'gradient': True, 'border': {'bottom': {'width': 2.0, 'style': 'dashed', 'color': '#94a3b8'}}, 'x': 0, 'y': 142, 'w': 300, 'h': 22, 'seen': [0, 142, 200, 164]},
            {'kind': 'box', 'fill': '#f0fdfa', 'border': {side: {'width': 1.0, 'style': 'solid', 'color': '#99f6e4'} for side in ('top', 'right', 'bottom', 'left')},
             'shadow': [{'x': 0.0, 'y': 4.0, 'blur': 14.0, 'spread': 0, 'color': '#0f172a29'}], 'x': 20, 'y': 60, 'w': 350, 'h': 82, 'radius': [20.0] * 4},
            {'kind': 'icon', 'name': 'bell.svg', 'color': '#0f766e', 'x': 31, 'y': 71, 'w': 20, 'h': 20}])

    def test_it_marks_what_lies_behind_a_sheet(self):
        page = '<!doctype html><body style="margin:0;height:844px;position:relative;font:14px/20px Arial;background:#f8fafc">{}</body>'
        rows = '<div style="position:relative;{}"><div style="height:80px;background:#ffffff">Cairo</div><p style="margin:400px 0 0">Luxor</p></div>'
        sheet = '<div style="position:absolute;left:0;right:0;bottom:0;height:300px;background:#ffffff{}"><b>Pay</b><span style="pointer-events:none">EGP 85</span></div>'
        shade = '<div style="position:absolute;inset:0;background:{};z-index:{}">{}</div>'
        photo = '<div style="position:absolute;inset:0;background:#334155"></div>'
        pages = {
            'beside': rows.format('') + shade.format('rgba(15,23,42,0.45)', 0, '') + sheet.format(''),
            'inside': rows.format('') + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('')),
            'first': shade.format('rgba(15,23,42,0.45)', 5, sheet.format('')) + rows.format('z-index:1'),
            'untouched': rows.format('pointer-events:none') + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('')),
            'photo': photo + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('')),
            'veil': rows.format('') + shade.format('rgba(15,23,42,0.05)', 0, sheet.format('')),
            'part': rows.format('') + shade.format('rgba(15,23,42,0.45);bottom:100px', 0, '') + sheet.format(''),
            'faded': rows.format('') + shade.format('#0f172a;opacity:0.45', 0, '') + sheet.format(''),
            'hidden': rows.format('') + shade.format('rgba(15,23,42,0.45);visibility:hidden', 0, '') + shade.format('#0f172a;opacity:0', 0, ''),
            'mixed': rows.format('') + shade.format('oklch(0% 0 0 / 0.45)', 0, sheet.format('')),
            'layers': rows.format('z-index:0').replace('height:80px;', 'height:80px;position:relative;z-index:10;') + shade.format('rgba(15,23,42,0.45)', 5, sheet.format('')),
            'isolated': rows.format('isolation:isolate').replace('height:80px;', 'height:80px;position:relative;z-index:10;') + shade.format('rgba(15,23,42,0.45)', 5, sheet.format('')),
            'closed': rows.format('') + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('') + sheet.format(';transform:translateY(100%)').replace('Pay', 'Later')),
            'clock': rows.format('') + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('')) + '<b style="position:absolute;left:30px;top:10px">9:41</b>',
            'cut': rows.format('') + shade.format('rgba(15,23,42,0.45)', 0, sheet.format('').replace('</div>', '<p style="width:60px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">A name that is too long for its place</p></div>')),
        }
        more = {'clock': {'9:41'}, 'cut': {'A name that is too long for its place'}}
        with tempfile.TemporaryDirectory() as folder:
            for name, body in pages.items():
                (Path(folder) / f'{name}.html').write_text(page.format(body), encoding='utf-8')
            self.capture(folder, *(f'{name}.html' for name in pages), '--size', '390x844')
            facts = {name: json.loads((Path(folder) / f'design/reference/{name}.json').read_text()) for name in pages}
        for name, found in facts.items():
            with self.subTest(name):
                is_over = name not in ('photo', 'veil', 'part', 'hidden')
                sheet, *beside = found.get('front', [None])
                self.assertEqual((sheet, found.get('sheet'), found.get('barrier')), ([0, 544, 390, 844], [0, 544, 390, 844], '#00000073' if name == 'mixed' else '#0f172a73') if is_over else (None, None, None))
                self.assertEqual([[round(edge / 10) for edge in one] for one in beside], [[3, 1, 6, 3]] if name == 'clock' else [])
                over, behind = ({text['text'] for text in found['texts'] if ('behind' in text) == is_behind} for is_behind in (False, True))
                self.assertEqual(behind - {'Later', 'EGP 85'}, {'Cairo', 'Luxor'} if is_over else set())
                if is_over:
                    self.assertEqual(over, {'Pay', 'EGP 85', *more.get(name, ())})
                self.assertEqual([box['h'] for box in found['boxes'] if box.get('behind')], [844, 80, 844] if is_over else [])

    def test_it_names_the_token_of_the_project_beside_each_value(self):
        theme = {
            'app_tokens': 'class AppTokens {}',
            'app_spacing': 'class AppSpacing {\n  double get md => 12;\n  double get step12 => 12;\n}',
            'app_radius': 'class AppRadius {\n  double get xlValue => 20;\n  BorderRadius get card => BorderRadius.circular(xlValue);\n}',
            'app_elevation': 'class AppElevation {\n  List<BoxShadow> get low => [\n    BoxShadow(color: skin.shadow, offset: const Offset(0, 4), blurRadius: cssBlur(14)),\n  ];\n}',
            'typography/app_typography': 'class AppTypography {\n  TextStyle get titleSm => _textStyle(\n    15,\n    FontWeightHelper.bold,\n    tracking: -0.02,\n  );\n  TextStyle get tall => _textStyle(15, FontWeightHelper.bold, height: 1.6, tracking: -.02);\n}',
            'skin/app_skin': 'abstract class AppSkin {\n  // Color get old => const Color(0xFF111827);\n  Color get shadow => ink.withValues(alpha: .16);\n  Color get ink => const Color(0xFF0F172A);\n  Color get chip => themeMode == ThemeMode.dark ? surface : const Color(0xFFF0FDFA);\n}',
            'skin/light_skin': 'class LightSkin extends AppSkin {\n  ThemeMode get themeMode => ThemeMode.light;\n  Color get surface => Palette.white;\n  Color get textPrimary => const Color(0xFF111827);\n  Color get buttonText => const Color(0xFFFFFFFF);\n}',
            'skin/dark_skin': 'class DarkSkin extends AppSkin {\n  ThemeMode get themeMode => ThemeMode.dark;\n  Color get surface => const Color(0xFF0B1210);\n  Color get textPrimary => Palette.white;\n}',
            'skin/json_skin': 'class JsonSkin extends AppSkin {\\n  Color get surface => base[\'surface\']!;\\n  Color get textPrimary => base[\'textPrimary\']!;\\n}',
            'skin/palette': 'abstract final class Palette {\n  static const white = Color(0xFFFFFFFF);\n}',
        }
        body = ('<div style="padding:12px 7px;border-radius:20px;background:{0};box-shadow:0 4px 14px rgba(15,23,42,0.16)"><b style="font:700 15px Arial;letter-spacing:-0.3px;color:{1}">Trips</b></div>'
                '<div style="background:{2};border:1px solid #dc2626"><b style="font:700 15px/24px Arial;letter-spacing:-0.3px;color:{1}">Cairo</b></div>')
        with tempfile.TemporaryDirectory() as folder:
            files = {'pubspec.yaml': 'name: trips', 'lib/trips.dart': 'final gap = context.tokens.space.md;', **{f'lib/core/theme/{name}.dart': text for name, text in theme.items()}}
            for name, text in {**files, 'light.html': body.format('#ffffff', '#111827', '#f0fdfa'), 'dark.html': body.format('#0b1210', '#ffffff', '#1f2937')}.items():
                path = Path(folder) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            light, dark = (self.capture(folder, f'{name}.html', '--size', '600x400').stdout.splitlines() for name in ('light', 'dark'))
            (Path(folder) / 'lib/more.dart').write_text('tokens.skin.textPrimary tokens.skin.textPrimary tokens.skin.chip tokens.space.md tokens.space.md tokens.radius.card tokens.radius.card tokens.text.tall tokens.text.tall')
            script = ROOT / 'plugins/flutter-knowledge/skills/flutter-app-theme/scripts/project_tokens.py'
            sheet = subprocess.run([sys.executable, str(script), '--least', '2'], cwd=folder, capture_output=True, text=True).stdout
            (Path(folder) / 'lib/core/theme/app_tokens.dart').unlink()
            none = subprocess.run([sys.executable, str(script)], cwd=folder, capture_output=True, text=True)
            older = self.capture(folder, 'light.html', '--size', '600x400').stdout
        self.assertTrue(light[[line.startswith('After = ') for line in light].index(True)].endswith('Colors are those of LightSkin.'))
        for line in ('Text styles: 15/700 ls:-0.3 = titleSm, 15/700 ls:-0.3 lh:24 = tall', 'Text colors: #111827 x2 = textPrimary', 'Backgrounds: #ffffff = surface / buttonText, #f0fdfa = chip',
                     'Borders: 1,#dc2626 = new', 'Radii: 20 = card', 'Shadows: 0,4,14,#0f172a29 = low', 'Gaps and padding: 7 = new, 12 = md / step12'):
            self.assertIn(line, light)
        self.assertIn('Text colors: #ffffff x2 = textPrimary', dark)
        self.assertIn('Backgrounds: #0b1210 = surface / chip, #1f2937 = new', dark)
        self.assertNotIn(' = ', older[older.index('Text styles'):])
        self.assertEqual(sheet.splitlines()[1:], [':root {', '  --textPrimary: #111827;', '}', '[data-skin="dark"] {', '  --textPrimary: #ffffff;', '}', ':root {', '  --fontFamily: sans-serif;', '  --space-md: 12px;', '  --radius-card: 20px;', '}',
                                                  '.text-tall { font: 700 15px/1.6 var(--fontFamily); letter-spacing: -0.02em; }'])
        self.assertEqual((none.returncode, none.stdout), (1, ''))

    def test_a_token_is_named_only_for_the_same_font_line_height_shadow_and_skin(self):
        theme = {
            'app_tokens': 'class AppTokens {}',
            'app_radius': 'class AppRadius {\n  double get lgValue => 16;\n  BorderRadius get card => BorderRadius.circular(lgValue);\n  BorderRadius get pill => BorderRadius.circular(999);\n  BorderRadius get sheet => const BorderRadius.vertical(top: Radius.circular(24));\n}',
            'app_elevation': 'class AppElevation {\n  List<BoxShadow> get low => [BoxShadow(color: skin.shade, offset: const Offset(0, 4), blurRadius: 14, spreadRadius: -4)];\n  List<BoxShadow> glow({Color? color}) => [BoxShadow(color: color ?? skin.primaryGlow, offset: const Offset(0, 8), blurRadius: 24)];\n}',
            'typography/app_fonts': "sealed class AppFonts {\n  static const text = 'Inter';\n  static const mono = 'JetBrains Mono';\n}",
            'typography/app_typography': 'class AppTypography {\n  TextStyle get codeMd => _textStyle(14, FontWeightHelper.regular, family: AppFonts.mono);\n  TextStyle get bodyLg => _textStyle(16, FontWeightHelper.regular, height: 1.5);\n  TextStyle get overline => _textStyle(11, FontWeightHelper.bold, tracking: 0.1);\n  static TextStyle _textStyle(double size, FontWeight weight, {String family = AppFonts.text, double? height}) => TextStyle(fontSize: size, fontWeight: weight, fontFamily: family, height: height);\n}',
            'skin/app_skin': 'abstract class AppSkin {\n  Color get shade => textPrimary.withValues(alpha: 0.16);\n  Color get primaryGlow => primary.withValues(alpha: 0.25);\n}',
            'skin/light_skin': 'class LightSkin extends AppSkin {\n  ThemeMode get themeMode => ThemeMode.light;\n  Color get surface => Colors.white;\n  Color get primary => const Color(0xFF0F766E);\n  Color get textFieldBorder => const Color(0xFF0F766E);\n  Color get inkButtonBackground => const Color(0xFF111827);\n  Color get textPrimary => const Color(0xFF111827);\n}',
            'skin/dark_skin': 'class DarkSkin extends AppSkin {\n  ThemeMode get themeMode => ThemeMode.dark;\n  Color get surface => const Color(0xFF16201E);\n  Color get primary => const Color(0xFF2DD4BF);\n  Color get textPrimary => const Color(0xFFF1F5F9);\n}',
        }
        text = '<p style="font:400 {size}px{line} {family};margin:0;color:{ink}">{words}</p>'
        light = ''.join(text.format(ink='#111827', **line) for line in ({'size': 14, 'line': '', 'family': 'Inter', 'words': 'Leaves at seven'}, {'size': 14, 'line': '', 'family': "'JetBrains Mono'", 'words': 'A-204'},
                                                                        {'size': 16, 'line': '', 'family': 'Inter', 'words': 'Cairo'}, {'size': 16, 'line': '/24px', 'family': 'Inter', 'words': 'Luxor'}))
        boxes = ('<div style="background:#ffffff;border-radius:9999px;box-shadow:0 4px 14px rgba(17,24,39,0.16)">One</div><div style="background:#0f766e;border-radius:16px;box-shadow:0 4px 14px -4px rgba(17,24,39,0.16)">Two</div>'
                 '<div style="border-radius:24px 24px 0 0;box-shadow:0 8px 24px rgba(15,118,110,0.25)">Three</div>')
        dark = '<div style="background:#16201e;color:#f1f5f9;box-shadow:0 8px 24px rgba(45,212,191,0.25)">Four</div>'
        light += '<p style="font:700 11px Inter;letter-spacing:1.1px;text-transform:uppercase;margin:0">Today</p><b style="display:block;background:#111827;color:#0f766e">Five</b>'
        with tempfile.TemporaryDirectory() as folder:
            files = {'pubspec.yaml': 'name: trips', **{f'lib/core/theme/{name}.dart': code for name, code in theme.items()}, 'light.html': f'<body style="margin:0;color:#111827;font-family:Inter">{light}{boxes}', 'dark.html': f'<body style="margin:0">{dark}'}
            for name, code in files.items():
                (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(folder) / name).write_text(code, encoding='utf-8')
            told = self.capture(folder, 'light.html', 'dark.html', '--size', '600x400').stdout.splitlines()
            (Path(folder) / 'lib/more.dart').write_text('text.codeMd text.bodyLg radius.sheet radius.pill')
            sheet = subprocess.run([sys.executable, str(ROOT / 'plugins/flutter-knowledge/skills/flutter-app-theme/scripts/project_tokens.py'), '--least', '1'], cwd=folder, capture_output=True, text=True).stdout.splitlines()
        styles = next(line for line in told if line.startswith('Text styles: '))
        for part in ('14/400 = new', '14/400 font:JetBrains Mono = codeMd', '16/400 lh:24 = bodyLg', '= bodyLg but for the line height', '11/700 ls:1.1 uppercase = overline'):
            self.assertIn(part, styles)
        self.assertIn('Radii: 16 = card, 24,24,0,0 = sheet, 9999 = pill', told)
        self.assertIn('Shadows: 0,4,14,#11182729 = new, 0,4,14,-4,#11182729 = low, 0,8,24,#0f766e40 = glow, 0,8,24,#2dd4bf40 = glow of DarkSkin', told)
        self.assertIn('Backgrounds: #111827 = inkButtonBackground / textPrimary, #ffffff = surface, #0f766e = primary / textFieldBorder, #16201e = surface of DarkSkin', told)
        self.assertIn('#0f766e = primary / textFieldBorder', next(line for line in told if line.startswith('Text colors: ')))
        self.assertEqual([line for line in sheet if line.startswith(('  --fontFamily', '  --radius', '.text'))],
                         ["  --fontFamily: 'Inter', sans-serif;", '  --radius-pill: 999px;', '  --radius-sheet: 24px 24px 0 0;', ".text-bodyLg { font: 400 16px/1.5 var(--fontFamily); }", ".text-codeMd { font: 400 14px/normal 'JetBrains Mono', var(--fontFamily); }"])

    def test_it_draws_the_boards_of_claude_design_and_their_states(self):
        card = ('<x-dc><div style="padding:16px;background:{{ full ? \'#fef3c7\' : \'#ffffff\' }}"><b>{{ city }}</b><sc-if value="{{ full }}"> Full</sc-if></div></x-dc>'
                '<script data-dc-script data-props=\'{"city":{"default":"Cairo"},"full":{"default":false}}\'>class Component extends DCLogic {}</script>')
        trips = ('<title>Trips</title><x-dc><helmet><style>h1{margin:0;font:700 24px/30px Arial}</style></helmet><div style="width:390px;height:844px;font:14px/20px Arial"><h1>{{ title }}</h1>'
                 '<sc-if value="{{ state === \'list\' }}"><sc-for list="{{ trips }}" as="trip"><dc-import name="Trip-Card" city="{{ trip.city }}" full="{{ trip.full }}"></dc-import></sc-for></sc-if>'
                 '<sc-if value="{{ state !== \'list\' }}"><p style="margin:0">No trips yet</p></sc-if><p>Meeting at Gate 2</p><p>Two seats are free</p><p>Pay when you arrive</p><a href="Trip.dc.html" onclick="{{ open }}">{{ label }}</a></div></x-dc>'
                 '<script data-dc-script data-props=\'{"$preview":{"width":390,"height":844},"state":{"editor":"enum","options":["list","empty"],"default":"list"},"label":{"default":"Open"}}\'>'
                 'class Component extends DCLogic { state = { opened: 0 }; renderVals() { return { title: `${this.state.opened} opened`, trips: [{ city: "Aswan" }, { city: "Luxor", full: true }], open: () => this.setState({ opened: 1 }) }; } }</script>')
        canvas = {'title': 'Tours', 'pages': [{'id': 'p1', 'name': 'Buyer'}], 'boards': {'Trips.dc.html': {'page': 'p1'}, 'Trip-Card.dc.html': {'w': 358, 'h': 80, 'title': 'One trip'}}}
        with tempfile.TemporaryDirectory() as folder:
            for name, text in {'Trips.dc.html': trips, 'Trip-Card.dc.html': card, 'canvas.json': json.dumps(canvas)}.items():
                (Path(folder) / name).write_text(f'<!doctype html>{text}' if name.endswith('html') else text, encoding='utf-8')
            listed = self.capture(folder, '.').stdout
            states = self.capture(folder, 'Trips.dc.html', '--states')
            clicked = self.capture(folder, 'Trips.dc.html', '--props', 'label=More', '--run', "document.querySelector('a').click()")
            names = {path.name for path in Path(folder, 'design/reference').glob('*.png')}
        self.assertEqual(listed.splitlines(), ['Tours: 2 boards', '', '## Buyer (p1, 1)', 'Trips.dc.html 390x844 | Trips | state: list, empty | goes to Trip', '', '## Not on a page (1)', 'Trip-Card.dc.html 358x80 | One trip | full: false, true'])
        self.assertEqual((states.returncode, states.stderr), (0, ''))
        first, second = re.split(r'\n## ', states.stdout)[1:3]
        self.assertEqual([re.search('"[^"]+"', line)[0] for line in first.splitlines() if '"' in line], ['"0 opened"', '"Aswan"', '"Luxor"', '"Meeting at Gate 2"', '"Two seats are free"', '"Pay when you arrive"', '"Open"'])
        self.assertIn('bg:#fef3c7', first)
        self.assertEqual(second.splitlines()[0], 'Trips-empty (design/reference/Trips-empty.png, 390x844 at 2x): as Trips, except')
        self.assertEqual([line[0] for line in second.splitlines()[1:4]], ['-', '-', '+'])
        self.assertIn('"No trips yet"', second.splitlines()[3])
        self.assertIn('"1 opened"', clicked.stdout)
        self.assertIn('"More"', clicked.stdout)
        self.assertEqual(names, {'Trips.png', 'Trips-empty.png', 'Trips-More.png'})

    def boards(self, folder, **boards):
        for name, (template, props, script) in boards.items():
            code = f"<x-dc>{template}</x-dc><script data-dc-script data-props='{json.dumps(props)}'>class Component extends DCLogic {{ {script} }}</script>"
            (Path(folder) / f"{name.replace('_', ' ')}.dc.html").write_text(f'<!doctype html><title>{name}</title>{code}', encoding='utf-8')

    def test_a_board_is_drawn_as_the_design_tool_itself_draws_it(self):
        phone = {'$preview': {'width': 390, 'height': 300}}
        with tempfile.TemporaryDirectory() as folder:
            self.boards(folder, Chip=('<b style="display:block;padding:4px;background:#f0fdfa">{{ userName }}<sc-if value="{{ late }}"> late</sc-if></b>', {}, ''),
                        Page=('<helmet><style>button{border:0;background:#f1f5f9}button[aria-pressed="true"]{background:#0f766e}.counted i:first-child{color:#ff0000}.wide{letter-spacing:2px}</style></helmet><div style="height:300px;font:14px/20px Arial">'
                              '<div style="display:flex;gap:10px"><dc-import name="Chip" user-name="Omar" late="false"></dc-import><dc-import name="Chip" userName="Mona" /></div>'
                              '<sc-for list="{{ trips }}" as="trip"><button aria-pressed="{{ trip.on }}">{{ $index }} {{ trip.city }}</button></sc-for>'
                              '<p style="display:flex;gap:6px;margin:0">{{ trips.length }} trips</p><p style="{{ look }}">Styled</p><p class="counted">{{ trips.length }}<i>tours</i></p><sc-if value="{{ open }}"><p>A sheet nobody opened</p></sc-if><canvas width="40" height="20"></canvas><p className="wide" style="fontSize:13px">Camel</p><button disabled style-disabled="background:#cbd5e1" style="background:#0f766e">Off</button><input value="4829" style="color:transparent;width:90px"><dc-import name="Gone" hint-size="100px,40px"></dc-import></div>',
                              phone, "state = { trips: [] }; componentDidMount() { this.setState({ trips: [{ city: 'Cairo', on: true }, { city: 'Giza', on: false }] }); } renderVals() { return { ...this.state, look: { margin: 0, paddingLeft: 30 } }; }"),
                        Broken=('<p style="margin:0">Total {{ total }}</p>', {'$preview': {'width': 200, 'height': 40}}, 'renderVals() { return { total: this.props.trip.price }; }'))
            drawn = self.capture(folder, 'Page.dc.html', 'Broken.dc.html').stdout
            self.assertIn('Omar late', [text['text'] for text in json.loads((Path(folder) / 'design/reference/Page.json').read_text())['texts']])
            with Image.open(Path(folder) / 'design/reference/Broken.png') as low:
                self.assertEqual((low.size, low.convert('RGB').getpixel((0, 79))), ((400, 80), (255, 255, 255)))
        lines = [line.strip() for line in drawn.splitlines()]
        self.assertRegex(drawn, r'(?m)^ *row gap:10 .*\n *box @0,0 [\d.]+x28 pad:4 bg:#f0fdfa "Omar late" 14/700 .*\n *like @0,0 @[\d.]+,0 [\d.]+x28: "Mona"$')
        self.assertRegex(drawn, r'bg:#0f766e "0 Cairo"')
        self.assertRegex(drawn, r'bg:#f1f5f9 "1 Giza"')
        self.assertRegex(drawn, r'(?s)gap:6.*"2" 14/400 .*"trips" 14/400 ')
        self.assertRegex(drawn, r'pad:0,0,0,30 "Styled"')
        self.assertRegex(drawn, r'100x40')
        self.assertNotIn('nobody opened', drawn)
        self.assertNotIn('#ff0000', drawn)
        self.assertRegex(drawn, r'"Camel" 13/400 #000000 ls:2')
        self.assertRegex(drawn, r'bg:#cbd5e1 .*"Off"')
        self.assertRegex(drawn, r'"4829" 13.3/400 #00000000')
        self.assertIn('Wrong in the design itself, so a part of it is missing here: Gone.dc.html is not here, so its place is empty', lines)
        self.assertRegex(drawn, r'Wrong in the design itself, so a part of it is missing here: Broken.renderVals\(\): Cannot read properties of undefined')

    def test_each_state_of_a_board_has_a_name_and_only_what_it_changes(self):
        kinds = {'editor': 'enum', 'options': ['full', 'empty'], 'default': 'full'}
        with tempfile.TemporaryDirectory() as folder:
            self.boards(folder, My_Trips=('<div style="position:relative;width:390px;min-height:500px;font:14px/20px Arial"><p style="margin:0">Trips</p><sc-if value="{{ error }}"><p style="margin:0">Could not load</p></sc-if><p style="margin:0">Cards {{ cards }}</p><p style="margin:0">Wallet {{ wallet }}</p>'
                                                   '<div style="position:absolute;left:{{ knob }}px;top:200px;width:24px;height:24px;background:#0f766e"></div><p style="margin:0">Meeting at Gate 2</p><p style="margin:0">Two seats are free</p><p style="margin:0">Pay when you arrive</p></div>',
                                                   {'cards': kinds, 'wallet': kinds, 'error': {'editor': 'boolean', 'default': False}}, "renderVals() { return { knob: this.props.wallet === 'empty' ? 44 : 20 }; }"))
            states = self.capture(folder, 'My Trips.dc.html', '--states').stdout
            given = self.capture(folder, 'My Trips.dc.html', '--props', 'error=FALSE', '--props', 'cards=Empty')
            wrong = [self.capture(folder, 'My Trips.dc.html', '--props', prop) for prop in ('card=empty', 'cards=none')]
        told = {part.split(' (', 1)[0]: part.splitlines() for part in re.split(r'\n## ', states)[1:]}
        self.assertEqual(list(told), ['My Trips', 'My Trips-cards_empty', 'My Trips-wallet_empty', 'My Trips-error'])
        self.assertIn('390x500 at 2x', told['My Trips'][0])
        self.assertEqual(told['My Trips-error'][:2], ['My Trips-error (design/reference/My Trips-error.png, 390x500 at 2x): as My Trips, except', '+   "Could not load" 14/400 #000000 lh:20 @0,20 390x20'])
        self.assertEqual(told['My Trips-wallet_empty'][1:4], ['- "Wallet full" 14/400 #000000 lh:20 @0,40 390x20', '+   "Wallet empty" 14/400 #000000 lh:20 @0,40 390x20', '> box @44,200 24x24 over bg:#0f766e (was @20,200)'])
        self.assertIn('## My Trips-cards_empty (', given.stdout)
        self.assertEqual([(one.returncode, one.stderr) for one in wrong], [(1, 'No property card here.\nMy Trips.dc.html has: cards (full, empty), wallet (full, empty), error (false, true)\n'), (1, 'cards of My Trips.dc.html is one of full, empty, not none.\n')])

    def test_a_state_from_right_to_left_names_only_what_is_not_mirrored(self):
        rows = '<sc-for list="{{ rows }}" as="row"><div style="display:flex;gap:10px;padding:10px"><i style="width:20px;height:20px;background:{{ row.color }}"></i><b>{{ row.city }}</b></div></sc-for>'
        script = "renderVals() { return { rows: [['Cairo', '#0f766e'], ['Giza', '#1d4ed8'], ['Luxor', '#b91c1c']].map(([city, color]) => ({ city, color })) }; }"
        with tempfile.TemporaryDirectory() as folder:
            self.boards(folder, Rows=(f'<div dir="{{{{ dir }}}}" style="position:relative;width:390px;height:500px;font:14px/20px Arial">{rows}<i style="position:absolute;left:183px;top:400px;width:24px;height:24px;background:#b91c1c"></i></div>',
                                      {'dir': {'editor': 'enum', 'options': ['ltr', 'rtl'], 'default': 'ltr'}}, script),
                        Knob=(f'<div dir="{{{{ dir }}}}" style="position:relative;width:390px;height:500px;font:14px/20px Arial">{rows}<i style="position:absolute;left:{{{{ dir === \'rtl\' ? 60 : 20 }}}}px;top:200px;width:24px;height:24px;background:#b91c1c"></i></div>',
                              {'dir': {'editor': 'enum', 'options': ['ltr', 'rtl'], 'default': 'ltr'}}, script))
            told = self.capture(folder, 'Rows.dc.html', 'Knob.dc.html', '--states').stdout
        parts = [part.splitlines() for part in re.split(r'\n## ', told)[1:]]
        self.assertEqual([line for line in parts[1] if line], ['Rows-rtl (design/reference/Rows-rtl.png, 390x500 at 2x): as Rows, from right to left'])
        self.assertEqual(parts[3][:2], ['Knob-rtl (design/reference/Knob-rtl.png, 390x500 at 2x): as Knob, from right to left, except', '> box @60,200 24x24 over bg:#b91c1c (was @20,200)'])

    def test_the_picture_and_the_layout_show_the_same_moment(self):
        body = '<!doctype html><meta charset="utf-8"><body style="margin:0;font:14px/20px Arial;background:#ffffff">'
        pages = {
            'splash': body + '<b>Rafiq</b><script>setTimeout(() => { document.body.innerHTML = \'<h1 style="margin:0;height:100px;background:#0f766e">Choose a trip</h1>\' + "<p>Gate</p>".repeat(6); }, 1500)</script>',
            'draws': body + '<style>@keyframes draw{from{stroke-dashoffset:46}}@keyframes grow{to{width:300px}}</style><svg width="24" height="24" fill="none" stroke="#0f766e" stroke-width="2"><path d="M6 12h4M14 12h4" stroke-dasharray="46" style="animation:draw 1s"/></svg>'
                     '<div style="width:10px;height:4px;animation:grow linear;animation-timeline:scroll()"></div>' + '<p>Stop</p>' * 5
                     + '<style>@keyframes pulse{from{width:40px}to{width:240px}}</style><div style="height:4px;background:#b91c1c;animation:pulse .5s linear infinite"></div>'
                     + '<div style="position:fixed;inset:0;opacity:0;background:#000000a0"><p style="background:#ffffff">Cancel the trip?</p></div>',
            'toast': body + '<p>Trip</p>' * 5 + '<div id="toast" style="display:none;position:fixed;left:0;top:200px;width:390px;height:60px;background:#111827;color:#ffffff">Saved</div>'
                     '<script>function show() { toast.style.display = "block"; setTimeout(() => toast.remove(), 1200); }</script>',
        }
        with tempfile.TemporaryDirectory() as folder:
            for name, text in pages.items():
                (Path(folder) / f'{name}.html').write_text(text, encoding='utf-8')
            both = self.capture(folder, 'splash.html', 'draws.html', '--size', '390x844')
            toast = self.capture(folder, 'toast.html', '--size', '390x844', '--run', 'show()').stdout
            reference = Path(folder) / 'design/reference'
            colors = {}
            for name, place in (('splash', (700, 20)), ('toast', (700, 420))):
                with Image.open(reference / f'{name}.png') as picture:
                    colors[name] = picture.convert('RGB').getpixel(place)
            draws = json.loads((reference / 'draws.json').read_text())
        self.assertEqual((both.returncode, both.stderr), (0, ''))
        self.assertIn('"Choose a trip"', both.stdout)
        self.assertIn('Before this the page showed "Rafiq" for a moment.', both.stdout)
        self.assertIn('"Saved"', toast)
        self.assertEqual(colors, {'splash': (15, 118, 110), 'toast': (17, 24, 39)})
        self.assertRegex(both.stdout, r'svg icon_1.svg #0f766e @')
        self.assertEqual({text['text'] for text in draws['texts']}, {'Stop'}, 'a closed dialog is not on the screen')
        self.assertEqual([box['kind'] for box in draws['boxes']], ['box', 'icon', 'box'])
        self.assertIn(40, [round(box['w'], 2) for box in draws['boxes']], 'an animation that never ends is shown at its start each time')

    def test_what_a_board_leaves_open_is_taken_as_the_design_tool_takes_it(self):
        header = '<div style="width:390px;height:56px;background:#0f766e">Trips</div>'
        with tempfile.TemporaryDirectory() as folder:
            self.boards(folder, Blood=('<p>{{ type }}</p>', {'type': {'editor': 'enum', 'options': ['A+', 'A-'], 'default': 'O'}, '$preview': {'width': 200, 'height': 130}}, ''),
                        Bar=(header, {}, ''), Trips=(f'{header}<p>Cairo</p>', {}, ''), Child=('<p class="big">Child</p>', {}, ''),
                        Parent=('<div style="width:390px;height:300px"><p class="big">Parent</p><dc-import name="Child"></dc-import></div>', {}, ''))
            child = Path(folder) / 'Child.dc.html'
            child.write_text(child.read_text().replace('<title>', '<style>.big{font-size:30px}</style><title>'))
            parent = Path(folder) / 'Parent.dc.html'
            parent.write_text(parent.read_text().replace('<!doctype html>', '<!doctype html><html dir="rtl"><style>p{margin:0;padding-inline-start:40px}</style>'))
            types = self.capture(folder, 'Blood.dc.html', '--states').stdout
            told = self.capture(folder, 'Bar.dc.html', 'Trips.dc.html', 'Parent.dc.html').stdout
        self.assertEqual(re.findall(r'^## (\S+)', types, re.M), ['Blood', 'Blood-A_', 'Blood-A__2'])
        self.assertEqual(re.findall(r'^## (\S+) \(\S+ (\d+x\d+)', told, re.M), [('Bar', '390x56'), ('Trips', '375x812'), ('Parent', '390x300')])
        self.assertIn('Trips.dc.html: no size is given in the file or on the canvas, so 375x812 is a guess. --size sets it.', told)
        self.assertRegex(told, r'pad:0,40,0,0 "Parent" 16/400')
        self.assertRegex(told, r'"Child" 16/400|like @\S+ @\S+: "Child"')

    def test_a_page_from_elsewhere_is_kept_in_the_project_with_what_it_uses(self):
        look = '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="look/main.css"><body style="margin:0"><p class="title">{0}</p><img src="pictures/dot.svg#a" width="10"><img src="other/dot.svg" width="10"><a href="next.html">Next</a><a href="#top">Up</a><img src="../private.png"><img src="gone.png"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA=">'
        dot = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="5" fill="{0}"/></svg>'
        with tempfile.TemporaryDirectory() as folder:
            drafts, project = Path(folder) / 'drafts/first', Path(folder) / 'app'
            for path, text in {drafts / 'mock.html': look.format('Trips'), drafts / 'next.html': 'next', drafts / 'look/main.css': '.title { color: #0f766e; background: url("../pictures/dot.svg") }', drafts / 'pictures/dot.svg': dot.format('#b91c1c'),
                               drafts / 'other/dot.svg': dot.format('#0f766e'), drafts.parent / 'private.png': 'private', project / 'pubspec.yaml': 'name: app', project / 'design/own.html': look.format('Own')}.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            first = self.capture(project, str(drafts / 'mock.html'), '--size', '390x844', '--name', 'trips')
            out = project / 'design/reference'
            kept, facts = (out / 'trips.html').read_text(encoding='utf-8'), json.loads((out / 'trips.json').read_text())
            files = {path.name: path.read_text() for path in (out / 'trips_files').iterdir()}
            for path in drafts.rglob('*'):
                if path.is_file() and path.name != 'mock.html':
                    path.unlink()
            again = self.capture(project, 'design/reference/trips.html', '--size', '390x844', '--out', 'build/again')
            same = Image.open(out / 'trips.png').tobytes() == Image.open(project / 'build/again/trips.png').tobytes()
            (drafts / 'mock.html').write_text('<!doctype html><p>Second</p>', encoding='utf-8')
            self.capture(project, str(drafts / 'mock.html'), '--size', '390x844', '--name', 'trips')
            second = (out / 'trips.html').read_text(encoding='utf-8'), (out / 'trips_files').exists()
            self.capture(project, str(drafts / 'mock.html'), '--size', '390x844')
            twice = self.capture(project, str(drafts / 'mock.html'), '--size', '390x844')
            own = self.capture(project, 'design/own.html', '--size', '390x844')
            elsewhere = self.capture(drafts, 'mock.html', '--size', '390x844')
            names = sorted(path.name for path in out.glob('*.html'))
            outside = sorted(path.name for path in (drafts / 'design/reference').glob('*.html'))
        self.assertEqual((first.returncode, first.stderr), (0, ''))
        self.assertIn('design/reference/trips.html: the page itself, which lay outside of the project, kept beside its picture with what it uses.', first.stdout)
        self.assertEqual((facts['page'], facts['from']), ('design/reference/trips.html', 'first/mock.html'))
        self.assertEqual(sorted(files), ['2_dot.svg', 'dot.svg', 'main.css'])
        self.assertIn('url("dot.svg")', files['main.css'])
        for reference in ('href="trips_files/main.css"', 'src="trips_files/dot.svg#a"', 'src="trips_files/2_dot.svg"', 'href="next.html"', 'href="#top"', 'src="../private.png"', 'src="gone.png"', 'src="data:image/gif;'):
            self.assertIn(reference, kept)
        self.assertEqual((again.returncode, same), (0, True), 'the kept page looks as the one it came from')
        self.assertEqual(second, ('<!doctype html><p>Second</p>', False), 'a later version takes its place')
        self.assertEqual(names, ['mock.html', 'trips.html'])
        self.assertIn('## mock (', twice.stdout, 'the same page keeps its name')
        self.assertNotIn('outside of the project', own.stdout + elsewhere.stdout + again.stdout)
        self.assertEqual(outside, [])

    def test_two_pages_never_share_a_name_and_a_margin_moves_nothing(self):
        page = '<!doctype html><body style="margin:{0};font:14px/20px Arial;background:{1}"><div style="padding:10px;background:#ffffff">{2}</div></body>'
        fixed = '<!doctype html><body style="margin:0;overflow:hidden"><div style="position:absolute;inset:0;background:#f8fafc;overflow:hidden auto"><div style="margin:20px;height:900px;background:#0f766e"></div></div><div style="height:0;overflow:hidden"><b style="position:fixed;left:0;bottom:0;width:50px;height:50px;background:#b91c1c"></b></div></body>'
        with tempfile.TemporaryDirectory() as folder:
            for name, text in {'home/code.html': page.format('16px', '#f8fafc', '<style>i{position:relative;display:block;height:30px}i::after{content:"";position:absolute;left:5px;top:5px;width:20px;height:20px;background:#0f766e}</style>Home<i></i>'), 'wallet/code.html': page.format('0', '#dcfce7', 'Wallet'), 'login.html': page.format('0', '#dcfce7', 'Usual'), 'login-small.html': page.format('0', '#fee2e2', 'Small'), 'fixed.html': fixed, 'long.html': page.format('0', '#ffffff', '<p>Trip <b><i>7</i></b> and <b><i>8</i></b></p>' * 500)}.items():
                (Path(folder) / name).parent.mkdir(exist_ok=True)
                (Path(folder) / name).write_text(text, encoding='utf-8')
            told = self.capture(folder, 'home/code.html', 'login.html', 'login-small.html', 'fixed.html', '--size', '390x844').stdout
            later = self.capture(folder, 'wallet/code.html', '--size', '390x844').stdout
            both = self.capture(folder, 'home/code.html', 'wallet/code.html', '--size', '390x844', '--out', 'both').stdout
            long = self.capture(folder, 'long.html', '--size', '600x300').stdout
            layout = (Path(folder) / 'design/reference/long.txt').read_text()
            facts = {name: json.loads((Path(folder) / f'design/reference/{name}.json').read_text()) for name in ('code', 'wallet_code', 'fixed')}
        self.assertEqual(re.findall(r'^## (\S+) ', told + later + both, re.M), ['code', 'login', 'login-small', 'fixed', 'wallet_code', 'home_code', 'wallet_code'])
        self.assertIn('## long (design/reference/long.png, 600x300 at 2x): read its layout in design/reference/long.txt', long)
        self.assertEqual((layout.count('"Trip " 14/400 #000000 lh:20 + "7" 14/700'), layout.count('like @10')), (1, 499))
        self.assertRegex(told, r'(?s)## login \(.*?"Usual".*?## login-small \(.*?"Small"')
        self.assertIn('  box @16,16 358x70 pad:10 bg:#ffffff', told)
        self.assertEqual([(box['x'], box['y'], box['w'], box['h']) for box in facts['code']['boxes']], [(16, 16, 358, 70), (16, 16, 358, 70), (31, 51, 20, 20)])
        self.assertEqual([(box['x'], box['y'], box['w'], box['h'], box.get('seen')) for box in facts['fixed']['boxes']], [(0, 0, 390, 844, None), (20, 20, 350, 900, [20, 20, 370, 844]), (0, 794, 50, 50, None)])


if __name__ == '__main__':
    unittest.main()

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


if __name__ == '__main__':
    unittest.main()

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'plugins/flutter-knowledge/skills/visual-verification/scripts'
SIZE, SCALE, FINER = (390, 500), 2, 4
DESIGN = [
    {'kind': 'box', 'x': 0, 'y': 0, 'w': 390, 'h': 500, 'fill': '#f8fafc'},
    {'kind': 'box', 'x': 20, 'y': 40, 'w': 350, 'h': 140, 'fill': '#ffffff', 'radius': [20] * 4, 'border': {side: {'width': 1, 'style': 'solid', 'color': '#e2e8f0'} for side in ('top', 'right', 'bottom', 'left')}},
    {'kind': 'icon', 'name': 'bell.svg', 'x': 330, 'y': 60, 'w': 20, 'h': 20, 'color': '#6b7280'},
    {'kind': 'box', 'x': 40, 'y': 120, 'w': 310, 'h': 1, 'fill': '#e2e8f0'},
    {'kind': 'box', 'x': 40, 'y': 140, 'w': 80, 'h': 24, 'fill': '#f0fdfa', 'radius': [8] * 4},
    {'kind': 'box', 'x': 150, 'y': 220, 'w': 90, 'h': 90, 'fill': '#f0fdfa', 'radius': [45] * 4, 'border': {side: {'width': 2, 'style': 'dashed', 'color': '#0d9488'} for side in ('top', 'right', 'bottom', 'left')}},
    {'kind': 'box', 'x': 20, 'y': 400, 'w': 350, 'h': 56, 'fill': '#0f766e', 'radius': [28] * 4, 'shadow': [{'x': 0, 'y': 8, 'blur': 20, 'spread': 0, 'color': '#0f766e66'}]},
]
TEXTS = [{'text': 'Your trip', 'x': 40, 'y': 60, 'right': 120, 'bottom': 80}, {'text': 'On time', 'x': 52, 'y': 144, 'right': 108, 'bottom': 160}, {'text': 'Continue', 'x': 160, 'y': 418, 'right': 230, 'bottom': 438}]


def drawn(down=0, card='#ffffff', corner=20, border='#e2e8f0', bell='#6b7280', cross=False, bell_down=0, divider='#e2e8f0', badge='#f0fdfa', dashes=6, ring='#0d9488', button=56, shadow=True, left=20):
    fine = SCALE * FINER
    picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), '#f8fafc')
    at = lambda *edges: [edge * fine for edge in edges]
    if shadow:
        glow = Image.new('L', (SIZE[0] * SCALE, SIZE[1] * SCALE), 0)
        ImageDraw.Draw(glow).rounded_rectangle([edge * SCALE for edge in (20, 408, 370, 408 + button)], radius=28 * SCALE, fill=0x66)
        glow = glow.filter(ImageFilter.GaussianBlur(10 * SCALE)).resize(picture.size, Image.BILINEAR)
        picture.paste(Image.new('RGB', picture.size, '#0f766e'), (0, 0), glow)
    pen = ImageDraw.Draw(picture)
    pen.rounded_rectangle(at(left, 40 + down, 370, 180 + down), radius=corner * fine, fill=border)
    pen.rounded_rectangle(at(left + 1, 41 + down, 369, 179 + down), radius=(corner - 1) * fine, fill=card)
    if cross:
        pen.line(at(332, 62 + down, 348, 78 + down), fill=bell, width=2 * fine)
        pen.line(at(348, 62 + down, 332, 78 + down), fill=bell, width=2 * fine)
    elif bell:
        lower = down + bell_down
        pen.ellipse(at(333, 61 + lower, 347, 75 + lower), fill=bell)
        pen.rectangle(at(331, 70 + lower, 349, 74 + lower), fill=bell)
        pen.ellipse(at(338, 75 + lower, 342, 79 + lower), fill=bell)
    pen.rectangle(at(40, 120 + down, 350, 121 + down), fill=divider)
    pen.rounded_rectangle(at(40, 140 + down, 120, 164 + down), radius=8 * fine, fill=badge)
    pen.ellipse(at(150, 220, 240, 310), fill='#f0fdfa')
    for start in range(0, 360, dashes * 2) if ring else ():
        pen.arc(at(150, 220, 240, 310), start, start + (dashes * 2 if dashes == 180 else dashes), fill=ring, width=2 * fine)
    pen.rounded_rectangle(at(20, 400, 370, 400 + button), radius=28 * fine, fill='#0f766e')
    for text in TEXTS:
        shift = down if text['y'] < 200 else 0
        pen.rectangle(at(text['x'], text['y'] + 5 + shift, text['right'], text['bottom'] - 5 + shift), fill='#ffffff' if text['text'] == 'Continue' else '#111827')
    return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)


class BoxCheckTests(unittest.TestCase):
    def told(self, **changes):
        with tempfile.TemporaryDirectory() as folder:
            design, expected, actual = (Path(folder) / name for name in ('trip.json', 'trip.png', 'app.png'))
            design.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, 'texts': TEXTS, 'boxes': DESIGN}))
            drawn().save(expected)
            drawn(**changes).save(actual)
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(design), '--expected', str(expected), '--actual', str(actual)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return [(box['name'] or box['near'] or f"{box['w']}x{box['h']}", box['off'], box['moved']) for box in json.loads(done.stdout)]

    def test_each_fault_is_named_at_its_own_box_and_nothing_else(self):
        still = [0, 0]
        for changes, expected in (
            ({}, []),
            ({'card': '#f8fafc'}, [('Your trip', ['fill #f8fafc instead of #ffffff'], still)]),
            ({'corner': 12}, [('Your trip', ['radius 12 instead of 20'], still)]),
            ({'border': '#ffffff'}, [('Your trip', ['border 1 px #e2e8f0 is missing'], still)]),
            ({'bell': ''}, [('bell.svg', ['is missing'], still)]),
            ({'bell': '#111827'}, [('bell.svg', ['color #111827 instead of #6b7280'], still)]),
            ({'cross': True}, [('bell.svg', ['is another icon'], still)]),
            ({'bell_down': 3}, [('bell.svg', [], [0, 3])]),
            ({'divider': '#ffffff'}, [('310x1', ['#e2e8f0 is missing'], still)]),
            ({'badge': '#ffffff'}, [('On time', ['fill #ffffff instead of #f0fdfa'], still)]),
            ({'ring': ''}, [('90x90', ['border dashed 2 px #0d9488 is missing'], still)]),
            ({'dashes': 180}, [('90x90', ['border dashed 2 px #0d9488 is solid'], still)]),
            ({'dashes': 12}, [('90x90', ['border dashed 2 px #0d9488 has 15 dashes instead of 30'], still)]),
            ({'button': 48}, [('Continue', ['height 48 instead of 56'], still)]),
            ({'left': 28}, [('Your trip', ['width 342 instead of 350'], still)]),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.told(**changes), expected)

    def test_a_missing_shadow_is_told_with_how_much_it_misses(self):
        ((name, (told,), moved),) = self.told(shadow=False)
        self.assertEqual((name, moved), ('Continue', [0, 0]))
        self.assertRegex(told, r"^its shadow is lighter than the design's, by \d+ of 255 below it$")

    def test_a_card_that_moved_with_all_that_lies_in_it_is_left_to_its_texts(self):
        self.assertEqual(self.told(down=3), [])
        self.assertEqual(self.told(down=3, bell='#111827'), [('bell.svg', ['color #111827 instead of #6b7280'], [0, 0])])


THIN = {side: {'width': 1, 'style': 'solid', 'color': '#0f172a1f'} for side in ('top', 'right', 'bottom', 'left')}
CARDS = [{'kind': 'box', 'x': 20, 'y': 60 + 86 * index, 'w': 350, 'h': 74, 'fill': '#ffffff', 'radius': [16] * 4, 'border': THIN} for index in range(3)]
BUTTON = {'kind': 'box', 'x': 20, 'y': 318, 'w': 350, 'h': 40, 'fill': '#0f766e', 'radius': [12] * 4}
BUBBLE = {'kind': 'box', 'x': 20, 'y': 380, 'w': 160, 'h': 90, 'fill': '#dbeafe', 'radius': [4, 16, 16, 16]}
DRAWING = {'kind': 'icon', 'name': 'empty.svg', 'x': 200, 'y': 380, 'w': 96, 'h': 96, 'color': '#0f766e'}
PHOTO = {'kind': 'picture', 'x': 310, 'y': 380, 'w': 60, 'h': 60}
ROWS = [*({'text': name, 'x': 40, 'y': 86 + 86 * index, 'right': 160, 'bottom': 106 + 86 * index} for index, name in enumerate(('Cairo', 'Luxor', 'Aswan'))),
         {'text': 'Book', 'x': 170, 'y': 328, 'right': 220, 'bottom': 348}]


class OtherShapesTests(unittest.TestCase):
    def page(self, down=0, tall=74, line='#dfe1e4', corner=4, drawing='#0f766e', photo=True):
        fine = SCALE * FINER
        picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), '#f8fafc')
        pen = ImageDraw.Draw(picture)
        at = lambda *edges: [edge * fine for edge in edges]
        for index in range(3):
            top = 60 + 86 * index + down
            pen.rounded_rectangle(at(20, top, 370, top + tall), radius=16 * fine, fill=line)
            pen.rounded_rectangle(at(21, top + 1, 369, top + tall - 1), radius=15 * fine, fill='#ffffff')
        pen.rounded_rectangle(at(20, 318 + down, 370, 358 + down), radius=12 * fine, fill='#0f766e')
        pen.rounded_rectangle(at(20, 380, 180, 470), radius=16 * fine, fill='#dbeafe')
        pen.rectangle(at(20, 380, 40, 400), fill='#f8fafc')
        pen.rounded_rectangle(at(20, 380, 60, 420), radius=corner * fine, fill='#dbeafe')
        if drawing:
            pen.ellipse(at(210, 390, 286, 466), outline=drawing, width=8 * fine)
            pen.rectangle(at(240, 400, 256, 456), fill=drawing)
        for step in range(0, 60, 4) if photo else ():
            pen.rectangle(at(310 + step, 380, 314 + step, 440), fill=(step * 4, 120, 200 - step * 3))
        for text in ROWS:
            pen.rectangle(at(text['x'], text['y'] + 5 + down, text['right'], text['bottom'] - 5 + down), fill='#111827')
        return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)

    def told(self, **changes):
        down = changes.get('down', 0)
        with tempfile.TemporaryDirectory() as folder:
            design, expected, actual = (Path(folder) / name for name in ('list.json', 'list.png', 'app.png'))
            background = {'kind': 'box', 'x': 0, 'y': 0, 'w': 390, 'h': 500, 'fill': '#f8fafc'}
            design.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, 'texts': ROWS, 'boxes': [background, *CARDS, BUTTON, BUBBLE, DRAWING, PHOTO]}))
            self.page().save(expected)
            self.page(**changes).save(actual)
            shifts = [{**{key: text[key] for key in ('x', 'y', 'right', 'bottom')}, 'across': 0, 'down': down} for text in ROWS]
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(design), '--expected', str(expected), '--actual', str(actual), '--shifts', json.dumps(shifts)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return [(box['name'] or box['near'] or f"{box['w']}x{box['h']}", box['off'], box['stands'][1]) for box in json.loads(done.stdout)]

    def test_boxes_that_moved_with_their_texts_are_looked_for_where_the_texts_went(self):
        for down in (-40, 0, 5, 8, 12, 14):
            with self.subTest(down=down):
                self.assertEqual(self.told(down=down), [])
        self.assertEqual(self.told(down=8, tall=66), [(name, ['height 66 instead of 74'], 4) for name in ('Cairo', 'Luxor', 'Aswan')])

    def test_a_box_that_stayed_is_not_looked_for_where_a_far_text_went(self):
        def bar(fill, radius):
            picture = Image.new('RGB', (SIZE[0] * SCALE, SIZE[1] * SCALE), '#fef7ff')
            ImageDraw.Draw(picture).rounded_rectangle([0, 400 * SCALE, SIZE[0] * SCALE - 1, SIZE[1] * SCALE - 1], radius=radius * SCALE, fill=fill)
            return picture

        text = {'x': 120, 'y': 300, 'right': 148, 'bottom': 316}
        with tempfile.TemporaryDirectory() as folder:
            design, expected, actual = (Path(folder) / name for name in ('bar.json', 'bar.png', 'app.png'))
            design.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, 'texts': [{'text': 'We go', **text}], 'boxes': [{'kind': 'box', 'x': 0, 'y': 400, 'w': 390, 'h': 100, 'fill': '#0f766e', 'radius': [50] * 4}]}))
            bar('#0f766e', 0).save(expected)
            bar('#6750a4', 50).save(actual)
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(design), '--expected', str(expected), '--actual', str(actual), '--shifts', json.dumps([{**text, 'across': 0, 'down': -228}])], capture_output=True, text=True)
        [box] = json.loads(done.stdout)
        self.assertEqual((box['off'], box['moved']), (['fill #6750a4 instead of #0f766e'], [0, 0]))

    def test_a_box_goes_where_its_own_text_went(self):
        def cards(first):
            picture = Image.new('RGB', (SIZE[0] * SCALE, SIZE[1] * SCALE), '#f5f6f8')
            for top, fill in ((60, first), (300, '#ffffff')):
                ImageDraw.Draw(picture).rounded_rectangle([20 * SCALE, top * SCALE, 370 * SCALE - 1, (top + 80) * SCALE - 1], radius=12 * SCALE, fill=fill, outline='#dfe1e4', width=SCALE)
            return picture

        border = {side: {'width': 1, 'style': 'solid', 'color': '#dfe1e4'} for side in ('top', 'right', 'bottom', 'left')}
        boxes = [{'kind': 'box', 'x': 20, 'y': top, 'w': 350, 'h': 80, 'fill': '#ffffff', 'radius': [12] * 4, 'border': border} for top in (60, 300)]
        first, second = ({'x': 40, 'y': top, 'right': 140, 'bottom': top + 20} for top in (90, 330))
        with tempfile.TemporaryDirectory() as folder:
            design, expected, actual = (Path(folder) / name for name in ('cards.json', 'cards.png', 'app.png'))
            design.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, 'texts': [{'text': 'First', **first}, {'text': 'Second', **second}], 'boxes': boxes}))
            cards('#ffffff').save(expected)
            cards('#ffd6d6').save(actual)
            told = {}
            for title, down in (('at their places', 0), ('swapped', 240)):
                shifts = [{**first, 'across': 0, 'down': down}, {**second, 'across': 0, 'down': -down}]
                done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(design), '--expected', str(expected), '--actual', str(actual), '--shifts', json.dumps(shifts)], capture_output=True, text=True)
                told[title] = [(box['near'], box['off']) for box in json.loads(done.stdout)]
        red = ['fill #ffd6d6 instead of #ffffff']
        self.assertEqual(told, {'at their places': [('First', red)], 'swapped': [('Second', red)]})

    def compared(self, design, expected, actual, *more):
        with tempfile.TemporaryDirectory() as folder:
            facts, *pictures = (Path(folder) / name for name in ('page.json', 'page.png', 'app.png'))
            facts.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, **design}))
            for picture, path in zip((expected, actual), pictures):
                picture.save(path)
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(facts), '--expected', str(pictures[0]), '--actual', str(pictures[1]), *more], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return [(box['name'] or box['near'] or f"{box['w']}x{box['h']}", box['off']) for box in json.loads(done.stdout)]

    def test_what_is_nearly_a_circle_and_a_text_that_moved_by_less_than_a_pixel_are_no_fault(self):
        def button(radius, size=44):
            fine = SCALE * FINER
            picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), '#f8fafc')
            for inset, fill in ((0, '#e2e8f0'), (1, '#ffffff')):
                ImageDraw.Draw(picture).rounded_rectangle([edge * fine for edge in (16 + inset, 56 + inset, 16 + size - inset, 100 - inset)], radius=(radius - inset) * fine, fill=fill)
            return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)

        border = {side: {'width': 1, 'style': 'solid', 'color': '#e2e8f0'} for side in ('top', 'right', 'bottom', 'left')}
        title = {'x': 150, 'y': 66, 'right': 210, 'bottom': 90}
        for size, radius, other, down in ((44, 21, 22, -.5), (120, 22, 20, 0), (120, 21, 22, .25), (120, 12, 12, .75), (120, 16, 16, -.75), (120, 12, 13, .25)):
            design = {'texts': [{'text': 'Trips', **title}], 'boxes': [{'kind': 'box', 'x': 16, 'y': 56, 'w': size, 'h': 44, 'fill': '#ffffff', 'radius': [radius] * 4, 'border': border}]}
            shifts = '--shifts', json.dumps([{**title, 'across': 0, 'down': down}])
            with self.subTest(size=size, radius=radius, down=down):
                self.assertEqual(self.compared(design, button(radius, size), button(other, size), *shifts), [])
                self.assertEqual(len(self.compared(design, button(radius, size), button(6, size), *shifts)), 1)

    def test_a_round_button_that_flutter_draws_is_as_round_as_the_one_of_the_page(self):
        border = {side: {'width': 1, 'style': 'solid', 'color': '#e2e8f0'} for side in ('top', 'right', 'bottom', 'left')}
        title = {'x': 72, 'y': 16, 'right': 134, 'bottom': 40}
        design = {'width': 68, 'height': 94, 'texts': [{'text': 'Wallet', **title}], 'boxes': [{'kind': 'box', 'x': 16, 'y': 20, 'w': 44, 'h': 44, 'fill': '#ffffff', 'radius': [21] * 4, 'border': border}]}
        drawn, shown = (Image.open(ROOT / f'tests/fixtures/round-button/{name}.png').convert('RGB') for name in ('design', 'app'))
        for down in (-.75, -.5, 0, .5):
            with self.subTest(down=down):
                self.assertEqual(self.compared(design, drawn, shown, '--shifts', json.dumps([{**title, 'across': 0, 'down': down}])), [])

    def test_a_card_that_moved_by_a_part_of_a_pixel_keeps_its_border(self):
        border = {side: {'width': 1, 'style': 'solid', 'color': '#e2e8f0'} for side in ('top', 'right', 'bottom', 'left')}

        def page(left, top, line='#e2e8f0'):
            fine = 4 * SCALE
            picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), '#f8fafc')
            for inset, fill in ((0, line), (1, '#ffffff')):
                ImageDraw.Draw(picture).rectangle([int(edge * fine) - at for at, edge in ((0, left + inset), (0, top + inset), (1, left + 259 - inset), (1, top + 81 - inset))], fill=fill)
            return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)

        design = {'boxes': [{'kind': 'box', 'x': 14, 'y': 52, 'w': 259, 'h': 81, 'fill': '#ffffff', 'border': border}]}
        for across, down in ((0, 0), (.25, -.25), (-.5, .25), (.5, .5)):
            with self.subTest(across=across, down=down):
                self.assertEqual(self.compared(design, page(14, 52), page(14 + across, 52 + down)), [])
                self.assertEqual(self.compared(design, page(14, 52), page(14 + across, 52 + down, '#ffffff')), [('259x81', ['border 1 px #e2e8f0 is missing'])])

    def test_what_lies_behind_a_sheet_is_left_alone_and_names_nothing(self):
        def page(card, sheet):
            picture = Image.new('RGB', (SIZE[0] * SCALE, SIZE[1] * SCALE), '#808080')
            pen = ImageDraw.Draw(picture)
            for box, fill in (((20, 40, 370, 140), card), ((0, 200, 390, 500), '#ffffff'), ((40, 240, 350, 300), sheet)):
                pen.rectangle([box[0] * SCALE, box[1] * SCALE, box[2] * SCALE - 1, box[3] * SCALE - 1], fill=fill)
            return picture

        boxes = [{'kind': 'box', 'x': 20, 'y': 40, 'w': 350, 'h': 100, 'fill': '#d0d0d0', 'behind': True}, {'kind': 'box', 'x': 40, 'y': 240, 'w': 310, 'h': 60, 'fill': '#0f766e'}]
        texts = [{'text': 'Under it', 'x': 60, 'y': 250, 'right': 120, 'bottom': 266, 'behind': True}, {'text': 'Save', 'x': 160, 'y': 260, 'right': 200, 'bottom': 280}]
        pictures = page('#d0d0d0', '#0f766e'), page('#b0b0b0', '#b91c1c')
        red = ['fill #b91c1c instead of #0f766e']
        self.assertEqual(self.compared({'boxes': boxes, 'texts': texts}, *pictures, '--front'), [('Save', red)])
        self.assertEqual(self.compared({'boxes': boxes, 'texts': texts}, *pictures), [('350x100', ['fill #b0b0b0 instead of #d0d0d0']), ('Under it', red)])

    def test_a_dialog_keeps_its_edges_and_corners_over_any_page(self):
        def page(look, scrolled, radius, wide=310, first=4):
            ground, row, dialog = look
            fine = SCALE * FINER
            picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), ground)
            pen = ImageDraw.Draw(picture)
            for index in range(6):
                pen.rounded_rectangle([edge * fine for edge in (16, first + 90 * index - scrolled, 374, first + 52 + 90 * index - scrolled)], radius=26 * fine, fill=row)
            pen.rounded_rectangle([edge * fine for edge in (40, 150, 40 + wide, 380)], radius=radius * fine, fill=dialog)
            return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)

        dim, dark, bright = ('#060912', '#636464', '#1e293b'), ('#070a13', '#727373', '#111827'), ('#808080', '#e8e8e8', '#ffffff')
        for look, radius, scrolled in ((dim, 16, 33), (dim, 28, 75), (dark, 24, 60), (bright, 24, 39)):
            design = {'boxes': [{'kind': 'box', 'x': 40, 'y': 150, 'w': 310, 'h': 230, 'fill': look[2], 'radius': [radius] * 4}]}
            right = page(look, 0, radius)
            with self.subTest(look=look, radius=radius, scrolled=scrolled):
                self.assertEqual(self.compared(design, right, page(look, scrolled, radius), '--front'), [])
                self.assertEqual([off for _, off in self.compared(design, right, page(look, 0, 8), '--front')], [[f'radius 8 instead of {radius}']])
                self.assertEqual([off for _, off in self.compared(design, right, page(look, 0, radius, 300), '--front')], [['width 300 instead of 310']])
                ((_, (told,)),) = self.compared(design, page(look, 0, radius, first=20), page(look, 0, 8, first=20), '--front')
                self.assertRegex(told, fr'^radius \d+ instead of {radius}$')

    def test_each_corner_a_thin_line_a_large_drawing_and_a_photo_are_looked_at_too(self):
        cards = ('Cairo', 'Luxor', 'Aswan')
        for changes, expected in (
            ({'corner': 16}, [('160x90', ['top left radius 16 instead of 4'], 0)]),
            ({'line': '#ffffff'}, [(name, ['border 1 px #0f172a1f is missing'], 0) for name in cards]),
            ({'line': '#1d4ed8'}, [(name, ['border 1 px #0f172a1f is missing'], 0) for name in cards]),
            ({'drawing': ''}, [('empty.svg', ['is missing'], 0)]),
            ({'drawing': '#b91c1c'}, [('empty.svg', ['color #b91c1c instead of #0f766e'], 0)]),
            ({'photo': False}, [('60x60', ['is missing'], 0)]),
        ):
            with self.subTest(changes=changes):
                self.assertEqual([found[:2] for found in self.told(**changes)], [found[:2] for found in expected])


def line(width, color, style='solid'):
    return {side: {'width': width, 'style': style, 'color': color} for side in ('top', 'right', 'bottom', 'left')}


WIDGETS = [
    {'kind': 'box', 'x': 0, 'y': 0, 'w': 390, 'h': 500, 'fill': '#f8fafc'},
    {'kind': 'box', 'x': 20, 'y': 40, 'w': 350, 'h': 8, 'fill': '#e2e8f0', 'radius': [4] * 4},
    {'kind': 'box', 'x': 20, 'y': 40, 'w': 200, 'h': 8, 'fill': '#0f766e', 'radius': [4] * 4},
    {'kind': 'box', 'x': 20, 'y': 63, 'w': 350, 'h': 1, 'fill': '#cbd5e1'},
    {'kind': 'box', 'x': 308, 'y': 80, 'w': 62, 'h': 24, 'fill': '#bbf7d0', 'radius': [12] * 4},
    {'kind': 'box', 'x': 200, 'y': 87, 'w': 10, 'h': 10, 'fill': '#ef4444', 'radius': [5] * 4},
    {'kind': 'box', 'x': 20, 'y': 120, 'w': 350, 'h': 40, 'fill': '#e2e8f0', 'radius': [10] * 4},
    {'kind': 'box', 'x': 24, 'y': 124, 'w': 171, 'h': 32, 'fill': '#ffffff', 'radius': [8] * 4},
    {'kind': 'box', 'x': 20, 'y': 180, 'w': 350, 'h': 64, 'radius': [16] * 4, 'border': line(2, '#64748b', 'dashed')},
    {'kind': 'box', 'x': 20, 'y': 260, 'w': 350, 'h': 48, 'fill': '#ffffff', 'radius': [12] * 4, 'border': line(1, '#94a3b8')},
    {'kind': 'picture', 'x': 20, 'y': 330, 'w': 72, 'h': 72, 'radius': [12] * 4},
    *({'kind': 'box', 'x': 110, 'y': 318 + 28 * index, 'w': 260, 'h': 20, 'fill': '#ffffff', 'radius': [6] * 4} for index in range(3)),
    {'kind': 'box', 'x': 0, 'y': 430, 'w': 390, 'h': 70, 'fill': '#ffffff', 'shadow': [{'x': 0, 'y': -6, 'blur': 24, 'spread': 0, 'color': '#0f172a33'}]},
    {'kind': 'box', 'x': 0, 'y': 0, 'w': 390, 'h': 500, 'gradient': True, 'sheer': True},
]
CHIP = [{'text': 'On time', 'x': 318, 'y': 84, 'right': 360, 'bottom': 100}]


class SmallPartsTests(unittest.TestCase):
    def page(self, track='#e2e8f0', chip=12, dot=5, holder=10, dashed=16, thick=1, photo=12, shadow=True, down=0, high=20):
        fine = SCALE * FINER
        picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), '#f8fafc')
        at = lambda left, top, right, bottom: [left * fine, top * fine, right * fine - 1, bottom * fine - 1]
        if shadow:
            glow = Image.new('L', (SIZE[0] * SCALE, SIZE[1] * SCALE), 0)
            ImageDraw.Draw(glow).rectangle([0, 424 * SCALE, 390 * SCALE, 494 * SCALE], fill=0x33)
            picture.paste(Image.new('RGB', picture.size, '#0f172a'), (0, 0), glow.filter(ImageFilter.GaussianBlur(12 * SCALE)).resize(picture.size, Image.BILINEAR))
        pen = ImageDraw.Draw(picture)
        pen.rounded_rectangle(at(20, 40, 370, 48), radius=4 * fine, fill=track)
        pen.rounded_rectangle(at(20, 40, 220, 48), radius=4 * fine, fill='#0f766e')
        pen.rectangle(at(20, 63, 370, 64), fill='#cbd5e1')
        pen.rounded_rectangle(at(308, 80, 370, 104), radius=chip * fine, fill='#bbf7d0')
        pen.rectangle(at(318, 89, 360, 95), fill='#166534')
        pen.rounded_rectangle(at(200, 87, 210, 97), radius=dot * fine, fill='#ef4444')
        pen.rounded_rectangle(at(20, 120, 370, 160), radius=holder * fine, fill='#e2e8f0')
        pen.rounded_rectangle(at(24, 124, 195, 156), radius=8 * fine, fill='#ffffff')
        pen.rounded_rectangle(at(20, 180, 370, 244), radius=dashed * fine, outline='#64748b', width=2 * fine)
        for start in range(30, 360, 12):
            pen.rectangle(at(start, 179, start + 5, 183), fill='#f8fafc')
            pen.rectangle(at(start, 241, start + 5, 245), fill='#f8fafc')
        pen.rounded_rectangle(at(20, 260, 370, 308), radius=12 * fine, fill='#94a3b8')
        pen.rounded_rectangle(at(20 + thick, 260 + thick, 370 - thick, 308 - thick), radius=(12 - thick) * fine, fill='#ffffff')
        if photo is not None:
            mask = Image.new('L', picture.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle(at(20, 330, 92, 402), radius=photo * fine, fill=255)
            stripes = Image.new('RGB', picture.size)
            for step in range(0, 72, 4):
                ImageDraw.Draw(stripes).rectangle(at(20 + step, 330, 24 + step, 402), fill=(step * 3, 120, 200 - step * 2))
            picture.paste(stripes, (0, 0), mask)
        for index in range(3):
            pen.rounded_rectangle(at(110, 318 + 28 * index + down, 370, 318 + 28 * index + down + high), radius=6 * fine, fill='#ffffff')
        pen.rectangle(at(0, 430, 390, 500), fill='#ffffff')
        return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)

    def told(self, **changes):
        with tempfile.TemporaryDirectory() as folder:
            design, expected, actual = (Path(folder) / name for name in ('parts.json', 'parts.png', 'app.png'))
            design.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, 'texts': CHIP, 'boxes': WIDGETS}))
            self.page().save(expected)
            self.page(**changes).save(actual)
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(design), '--expected', str(expected), '--actual', str(actual)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return [(box['near'] or f"{box['w']}x{box['h']}", box['off'], box['moved']) for box in json.loads(done.stdout)]

    def test_what_is_small_covered_or_under_a_sheer_layer_is_looked_at_too(self):
        still = [0, 0]
        for changes, expected in (
            ({}, []),
            ({'track': '#f1f5f9'}, [('350x8', ['fill #f1f5f9 instead of #e2e8f0'], still)]),
            ({'chip': 6}, [('On time', ['radius 6 instead of 12'], still)]),
            ({'dot': 0}, [('10x10', ['radius 0 instead of 5'], still)]),
            ({'holder': 20}, [('350x40', ['radius 19 instead of 10'], still)]),
            ({'dashed': 4}, [('350x64', ['radius 4 instead of 16'], still)]),
            ({'thick': 2}, [('350x48', ['border 1 px #94a3b8 is 2 px wide'], still)]),
            ({'photo': 0}, [('72x72', ['its corners are not as round as 12'], still)]),
            ({'photo': 36}, [('72x72', ['its corners are rounder than 12'], still)]),
            ({'photo': None}, [('72x72', ['is missing'], still)]),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.told(**changes), expected)

    def test_rows_without_a_text_are_never_mixed_up_with_their_neighbors(self):
        self.assertEqual(self.told(down=8), [('260x20', [], [0, 8])] * 3)
        self.assertEqual(self.told(high=14), [('260x20', ['height 14 instead of 20'], [0, 0])] * 3)

    def test_a_shadow_is_looked_for_on_the_side_where_the_design_has_it(self):
        ((name, (told,), _),) = self.told(shadow=False)
        self.assertEqual(name, '390x70')
        self.assertRegex(told, r"^its shadow is lighter than the design's, by \d+ of 255 above it$")


SHEET = {
    'texts': [{'text': 'Luxor', 'x': 160, 'y': 245, 'right': 220, 'bottom': 265, 'behind': True}, {'text': 'Free', 'x': 300, 'y': 243, 'right': 330, 'bottom': 261}, {'text': 'Save', 'x': 180, 'y': 380, 'right': 212, 'bottom': 400}],
    'boxes': [
        {'kind': 'box', 'x': 0, 'y': 0, 'w': 390, 'h': 500, 'fill': '#808080', 'behind': True},
        {'kind': 'box', 'x': 0, 'y': 200, 'w': 390, 'h': 300, 'fill': '#ffffff', 'radius': [24, 24, 0, 0], 'shadow': [{'x': 0, 'y': -4, 'blur': 24, 'spread': 0, 'color': '#00000080'}]},
        {'kind': 'box', 'x': 180, 'y': 250, 'w': 10, 'h': 10, 'fill': '#f59e0b', 'radius': [5] * 4},
        {'kind': 'box', 'x': 280, 'y': 240, 'w': 70, 'h': 24, 'fill': '#dcfce7', 'radius': [12] * 4},
        {'kind': 'box', 'x': 40, 'y': 328, 'w': 90, 'h': 24, 'fill': '#dbeafe', 'radius': [8] * 4},
        {'kind': 'box', 'x': 40, 'y': 366, 'w': 310, 'h': 48, 'fill': '#0f766e', 'radius': [12] * 4, 'shadow': [{'x': 0, 'y': 8, 'blur': 24, 'spread': 0, 'color': '#0f766e40'}]},
    ],
}


LOOKS = {'light': ('#808080', '#8c8c8c', '#ffffff'), 'bright': ('#808080', '#e8e8e8', '#ffffff'), 'dark': ('#060912', '#636464', '#1e293b')}


def sheet_page(look='light', scrolled=0, top=200, glow=0x80, round_by=24, dot='#f59e0b', pill=0, chip='#dbeafe'):
    fine = SCALE * FINER
    ground, row, sheet = LOOKS[look]
    picture = Image.new('RGB', (SIZE[0] * fine, SIZE[1] * fine), ground)
    at = lambda *edges: [edge * fine for edge in edges]

    def shadow(edges, strength, color):
        light = Image.new('L', (SIZE[0] * SCALE, SIZE[1] * SCALE), 0)
        ImageDraw.Draw(light).rectangle([edge * SCALE for edge in edges], fill=strength)
        light = light.filter(ImageFilter.GaussianBlur(12 * SCALE)).resize(picture.size, Image.BILINEAR)
        picture.paste(Image.new('RGB', picture.size, color), (0, 0), light)

    pen = ImageDraw.Draw(picture)
    for index in range(6):
        pen.rectangle(at(6, 20 + 90 * index - scrolled, 384, 90 + 90 * index - scrolled), fill=row)
        pen.rectangle(at(40, 40 + 90 * index - scrolled, 120, 48 + 90 * index - scrolled), fill='#101010')
    shadow((0, top - 4, 390, 500), glow, '#000000')
    pen.rounded_rectangle(at(0, top, 390, 540), radius=round_by * fine, fill=sheet)
    shadow((40, 374, 350, 422), 0x40, '#0f766e')
    pen.ellipse(at(180, 250, 190, 260), fill=dot)
    pen.rounded_rectangle(at(280, 240 + pill, 350, 264 + pill), radius=12 * fine, fill='#dcfce7')
    pen.rounded_rectangle(at(40, 328, 130, 352), radius=8 * fine, fill=chip)
    pen.rounded_rectangle(at(40, 366, 350, 414), radius=12 * fine, fill='#0f766e')
    for text, color in zip(SHEET['texts'][1:], ('#111827', '#ffffff')):
        pen.rectangle(at(text['x'], text['y'] + 5, text['right'], text['bottom'] - 5), fill=color)
    return picture.resize((SIZE[0] * SCALE, SIZE[1] * SCALE), Image.BOX)


class OverThePageTests(unittest.TestCase):
    def told(self, look='light', **changes):
        boxes = [{**box, 'fill': LOOKS[look][2]} if box['h'] == 300 else box for box in SHEET['boxes']]
        shifts = json.dumps([{**{edge: text[edge] for edge in ('x', 'y', 'right', 'bottom')}, 'across': 0, 'down': 0} for text in SHEET['texts'][1:]])
        with tempfile.TemporaryDirectory() as folder:
            facts, expected, actual = (Path(folder) / name for name in ('sheet.json', 'sheet.png', 'app.png'))
            facts.write_text(json.dumps({'width': SIZE[0], 'height': SIZE[1], 'scale': SCALE, **SHEET, 'boxes': boxes}))
            sheet_page(look).save(expected)
            sheet_page(look, **changes).save(actual)
            done = subprocess.run([sys.executable, str(SCRIPTS / 'box_check.py'), '--design', str(facts), '--expected', str(expected), '--actual', str(actual), '--shifts', shifts, '--front'], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return [(box['near'] or f"{box['w']}x{box['h']}", box['off'], box['moved']) for box in json.loads(done.stdout)]

    def test_a_right_sheet_is_right_wherever_the_page_behind_it_stands(self):
        for scrolled in (0, 7, 20, 33, 45, 60, 74):
            for look in LOOKS:
                with self.subTest(scrolled=scrolled, look=look):
                    self.assertEqual(self.told(look, scrolled=scrolled), [])

    def test_what_is_wrong_in_a_sheet_is_told_although_the_page_behind_it_has_scrolled(self):
        still = [0, 0]
        for changes, expected in (
            ({'top': 184}, [('Free', ['height 316 instead of 300'], still)]),
            ({'round_by': 12}, [('Free', ['top left radius 12 instead of 24', 'top right radius 12 instead of 24'], still)]),
            ({'dot': '#ef4444'}, [('10x10', ['fill #ef4444 instead of #f59e0b'], still)]),
            ({'pill': 4}, [('Free', [], [0, 4])]),
            ({'chip': '#fecaca'}, [('90x24', ['fill #fecaca instead of #dbeafe'], still)]),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.told(scrolled=33, **changes), expected)

    def test_the_shadow_of_a_sheet_is_compared_only_over_the_same_page(self):
        ((name, (told,), _),) = self.told(glow=0)
        self.assertEqual(name, 'Free')
        self.assertRegex(told, r"^its shadow is lighter than the design's, by \d+ of 255 above it$")
        self.assertEqual(self.told(glow=0, scrolled=33), [])


class SheetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.goldens = self.root / 'test/goldens'
        self.goldens.mkdir(parents=True)
        for name, color in (('trips_light', '#ffffff'), ('trips_dark', '#0b1210'), ('profile_light', '#ffffff')):
            Image.new('RGB', (780, 1688), color).save(self.goldens / f'{name}.png')
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base')

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)

    def sheet(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPTS / 'sheet.py'), *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout.splitlines()

    def test_the_changed_pictures_stand_beside_their_last_commit_with_the_place_marked(self):
        self.assertEqual(self.sheet('--changed'), ['No picture has changed.'])
        with Image.open(self.goldens / 'trips_light.png') as picture:
            now = picture.copy()
        ImageDraw.Draw(now).rectangle((300, 800, 480, 900), fill='#0000ff')
        now.save(self.goldens / 'trips_light.png')
        (self.goldens / 'failures').mkdir()
        now.save(self.goldens / 'failures/trips_light_testImage.png')
        Image.new('RGB', (780, 1688), '#00ff00').save(self.goldens / 'late new.png')
        for args in (['--changed'], ['--before', 'test/goldens']):
            with self.subTest(args=args):
                told, = self.sheet(*args, '--out', 'build/seen.png')
                self.assertTrue(told.startswith('3 pictures on build/seen.png: ' if args == ['--changed'] else '2 pictures on build/seen.png: '), told)
                self.assertIn('trips_light', told)
                self.assertNotIn('profile_light', told)
        with Image.open(self.root / 'build/seen.png') as sheet:
            colors = {color for _, color in sheet.convert('RGB').getcolors(1 << 24)}
            self.assertLessEqual(max(sheet.size), 1900)
        self.assertTrue({(0, 0, 255), (0, 255, 0), (255, 45, 85)} <= colors, 'the change, the new picture and the mark')

    def test_a_slight_change_of_color_is_a_change_and_another_screen_is_no_design(self):
        for name, color in (('trips_light', '#fafafa'), ('profile_light', '#ffffff'), ('trips_dark', '#0b1210')):
            Image.new('RGB', (780, 1688), color).save(self.goldens / f'{name}.png')
        self.assertEqual(self.sheet('--before', 'test/goldens'), ['1 picture on build/sheet.png: trips_light'])
        reference = self.root / 'design/reference'
        reference.mkdir(parents=True)
        Image.new('RGB', (780, 1688), '#ff0000').save(reference / 'wallet_light.png')
        Image.new('RGB', (780, 1688), '#ff0000').save(reference / 'trips-list.png')
        told = self.sheet('test/goldens', '--beside', 'design/reference')
        self.assertEqual(told, ['Without a picture of that name in design/reference: profile_light', '2 pictures on build/sheet.png: trips_dark, trips_light'])

    def test_the_design_stands_beside_the_app_under_its_own_name(self):
        reference = self.root / 'design/reference'
        reference.mkdir(parents=True)
        Image.new('RGB', (780, 1688), '#ff0000').save(reference / 'trips.png')
        self.assertEqual(self.sheet('test/goldens', '--beside', 'design/reference', '--crop', '0,0,100,50'),
                         ['Without a picture of that name in design/reference: profile_light', '2 pictures on build/sheet.png: trips_dark, trips_light'])
        with Image.open(self.root / 'build/sheet.png') as sheet:
            self.assertEqual(sheet.convert('RGB').getpixel((40, 60)), (255, 0, 0))
            self.assertLess(sheet.height, 400)

    def test_a_few_pictures_are_large_enough_to_read_their_small_texts(self):
        self.sheet('test/goldens')
        with Image.open(self.root / 'build/sheet.png') as sheet:
            self.assertEqual(sheet.width, 3 * (585 + 16) + 16)

    def test_many_pictures_come_on_several_sheets_that_can_be_read_at_once(self):
        for index in range(40):
            Image.new('RGB', (780, 1688), '#ffffff').save(self.goldens / f'more_{index}.png')
        told, = self.sheet('test/goldens')
        names = told.split(' on ')[1].split(': ')[0].split(', ')
        self.assertTrue(told.startswith('43 pictures on build/sheet-1.png, build/sheet-2.png'), told)
        for name in names:
            with Image.open(self.root / name) as sheet:
                self.assertLessEqual(max(sheet.size), 1900)


if __name__ == '__main__':
    unittest.main()

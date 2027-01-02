import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_running_app as app

INSPECTOR = {'package:flutter/src/widgets/widget_inspector.dart': 'libraries/inspector'}
NAVIGATOR = {'package:flutter/src/widgets/navigator.dart': 'libraries/navigator'}
DIO = {'package:get_it/get_it.dart': 'libraries/locator', **{f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}}
SPINS = ('progress indicator', '', '', '40', '74')
TRIED = '`trip_item.dart` changed, so this screen was also tried on a small phone, with large text and in `ar`. What breaks there:'
LAST = 'Fix what your change caused, and name what is older in one line instead.'
SMALL, LARGE = 'on a 320x568 phone with text at 1.3', 'with text at 2'


class AppTriesTests(app.RunningAppCase):
    SHOWS = "class TripItem extends StatelessWidget {\n  final text = 'One';\n}\n"

    def setUp(self):
        super().setUp()
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        self.write(app.CARD, self.SHOWS)
        self.write('.gitignore', '.dart_tool/\nbuild/\n')
        self.git('init', '-q')
        self.commit()
        self.load()
        self.home = app.screen(('text', 'Trips', '', '100', '40'), ('text', 'Pay now', 'button', '100', '80'))
        self.addCleanup(lambda: self.assertEqual(self.faults(), [], 'a try that fails says nothing'))

    def faults(self):
        log = self.project / '.flutter-knowledge/logs/feedback.jsonl'
        told = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        return [one['title'] for one in told if one.get('kind') == 'bug']

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=self.project, check=True, capture_output=True)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'step')

    def load(self):
        self.age_files()

    def change(self, text='Two', path=app.CARD):
        self.write(path, self.SHOWS.replace('One', text))
        self.load()
        self.sized = ''

    def shows(self, small=None, larger=None, arabic=None, wide=None, files=(app.CARD,), parts=(), **values):
        home = self.home
        self.update(screens=[home, small or home, larger or home, home, arabic or home, wide or home, arabic or home, home], languages='ar', libraries=INSPECTOR, files=[(self.project / file).as_uri() for file in files], answers={'parts(false)': '\x1e'.join('\x1f'.join(map(str, part)) for part in parts or [[0, 0, 1, 1, 0]])}, **values)

    def cut(self, *texts, marks='cut off'):
        return app.screen(('text', 'Trips', '', '100', '40'), *(('text', text, marks, '100', str(80 + 20 * index)) for index, text in enumerate(texts or ['Pay now'])))

    def looks(self, *steps):
        answer = self.ask('drive_app', {'steps': list(steps)})
        self.sizes = self.logged('fit')
        return answer

    def record(self, kind, key=None):
        return self.base / f"flutter-knowledge-{kind}-{hashlib.sha256((key or str(self.project)).encode()).hexdigest()}.json"

    def test_a_changed_screen_is_tried_once_and_what_breaks_is_told_with_its_line(self):
        self.shows()
        self.assertEqual(self.looks().splitlines()[-1], 'No new runtime errors.')
        self.assertEqual(self.sizes, [], 'nobody changed it')
        self.change()
        place = f'{app.CARD}:12'
        self.shows(self.cut(), self.cut(), wide=self.cut(), parts=[[0, 0, 400, 800, 0, 'lib/core/widgets/page.dart:3'], [60, 70, 80, 20, 0, 'lib/core/widgets/label.dart:9', place]])
        self.assertEqual(self.looks().splitlines()[-4:], ['No new runtime errors.', TRIED, f'- "Pay now", cut off ({place}), {SMALL} and 1 more of these', LAST])
        self.assertEqual([call[0] for call in self.sizes], ['small', 'larger', 'own size', 'libraries/app', 'speak', 'small', 'own size', 'own language'])
        self.shows()
        self.looks()
        self.assertEqual(self.sizes, [], 'it has been tried')

    def test_a_screen_that_holds_says_nothing(self):
        self.change()
        self.shows()
        self.assertEqual(self.looks().splitlines()[-1], 'No new runtime errors.')
        self.assertEqual(len(self.sizes), 8)

    def later(self, seconds, **given):
        facts = json.loads(self.record('tried').read_text())
        facts['files'][app.CARD].update({'at': facts['files'][app.CARD]['at'] - seconds * 1000, **given})
        self.record('tried').write_text(json.dumps(facts))

    def test_it_is_tried_again_at_once_while_something_is_broken_and_later_otherwise(self):
        broken = lambda: self.shows(self.cut(), self.cut())
        still = f'`trip_item.dart` changed, so this screen was tried again. Still there, as named before: "Pay now", cut off, {SMALL}.'
        for number, (title, is_tried, told) in enumerate((
            ('the first time', True, LAST), ('the same fault after another change', True, still), ('a change after a good try', False, 'No new runtime errors.'),
        )):
            with self.subTest(title):
                self.change(f'{number}')
                broken()
                answer = self.looks()
                self.assertEqual((bool(self.sizes), answer.splitlines()[-1]), (is_tried, told))
        for title, seconds, took, is_tried in (
            ('a try of half a second rests for a quarter of a minute', 8, 500, False), ('and no longer', 16, 500, True),
            ('a slow one for longer', 50, 2000, False), ('a minute', 61, 2000, True), ('but not for ever', 181, 60000, True),
        ):
            with self.subTest(title):
                self.change(title)
                self.shows()
                self.later(seconds, took=took, isClean=True)
                self.looks()
                self.assertEqual(len(self.sizes), 8 if is_tried else 0)
        self.change('back again')
        self.later(200)
        broken()
        self.assertIn(TRIED, self.looks(), 'what was mended and came back is told again')
        self.change('and more')
        self.shows(self.cut('Pay now', 'Row a'), self.cut('Pay now', 'Row a'))
        self.assertEqual(self.looks().splitlines()[-3:], [f'- "Row a", cut off, {SMALL}', LAST, still.split('again. ')[1]], 'what is new and what is still there')

    def hook(self, again=False, session='s1', **given):
        switches = {f'FLUTTER_KNOWLEDGE_{name}': '0' for name in ('HOT_RELOAD', 'OPEN_ANALYSIS', 'CONVENTION_SCAN')}
        told = self.run_hook(app.STOP_HOOK, env=switches, cwd=str(self.project), session_id=session, stop_hook_active=again, **given)
        return told['reason'] if told else ''

    def not_seen(self, *files, more=''):
        names = ', '.join(f'`{file}`' for file in files)
        return f'Not on the screen of the app since they changed, so never tried on a small phone, with large text or in another language: {names}{more}. Open where they show once with `drive_app`, which tries them by itself, or say in your report that they were not tried.'

    def test_the_end_of_a_turn_names_each_changed_screen_that_nobody_opened(self):
        drive = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {}}}

        def expect(told, reason, **given):
            self.assertEqual(self.hook(**given), told, reason)

        def before():
            self.shows(files=[app.SCREEN])
            expect('', 'nobody has used the app')

        def changed():
            expect('', 'that change is older than the session')
            self.write(app.CARD, self.SHOWS.replace('One', 'Two'))
            self.write('lib/core/theme/app_sizes.dart', 'const gap = 8;\n')
            self.write('lib/core/widgets/app_row.g.dart', self.SHOWS)
            expect('', 'an agent still works', background_tasks=[{'type': 'subagent', 'status': 'running'}])
            expect('', 'another session', session='s2')
            expect('', 'the hook has just spoken', again=True)
            expect(self.not_seen(app.CARD), 'nobody opened it')
            expect('', 'it is told once')
            self.write(app.CARD, self.SHOWS.replace('One', 'Three'))
            self.env['FLUTTER_KNOWLEDGE_TRY_SCREENS'] = '0'
            expect('', 'switched off')
            del self.env['FLUTTER_KNOWLEDGE_TRY_SCREENS']
            self.shows()

        def tried():
            expect('', 'it has been tried')
            self.write(app.CARD, self.SHOWS.replace('One', 'Four'))
            self.shows()

        def seen():
            self.assertEqual(len(self.logged('fit')), 8, 'only the first of both')
            expect('', 'it was on the screen, where a good try holds for some minutes')
            rows = [f'lib/feature/rows/row_{number}.dart' for number in range(8)]
            for row in rows:
                self.write(row, self.SHOWS)
            expect(self.not_seen(*rows[:6], more=' and 2 more'), 'many')
            self.commit()
            self.write('notes.md', 'x')
            expect('', 'all is committed')

        self.change('Before this session')
        os.utime(self.project / app.CARD, (1, 1))
        self.talk(before, drive, changed, drive, tried, drive, seen)

    def test_a_page_that_goes_on_loading_was_open_all_the_same(self):
        self.change()
        self.shows()
        self.update(screens=[app.screen(('text', 'Trips'), SPINS)] * 3)

        def checks():
            os.utime(self.project / app.CARD)
            self.assertEqual(self.hook(), '')
            self.write(app.CARD, self.SHOWS.replace('One', 'Three'))
            self.assertEqual(self.hook(), self.not_seen(app.CARD), 'what came after it was not')

        self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': []}}}, checks)
        self.assertEqual([call for call in self.logged('fit')], [])

    def test_what_is_no_change_of_what_a_person_sees_is_not_tried(self):
        self.change()
        self.shows()
        self.looks()
        facts = json.loads(self.record('tried').read_text())
        facts['files'][app.CARD].update(at=0)
        self.record('tried').write_text(json.dumps(facts))
        for title, change, files in (
            ('only the format', lambda: self.write(app.CARD, self.SHOWS.replace('One', 'Two').replace(' {\n', '\n{\n\n')), [app.CARD]),
            ('a file that is not on the screen', lambda: self.write('lib/other.dart', self.SHOWS), [app.SCREEN]),
            ('a generated file', lambda: self.write('lib/core/l10n/keys.g.dart', self.SHOWS), ['lib/core/l10n/keys.g.dart']),
            ('a test', lambda: self.write('test/trips_test.dart', 'void main() {}\n'), ['test/trips_test.dart']),
            ('a commit', self.commit, [app.CARD, 'lib/other.dart']),
        ):
            with self.subTest(title):
                change()
                self.load()
                self.shows(files=files)
                self.looks()
                self.assertEqual(self.sizes, [])

    def test_it_waits_for_the_right_moment(self):
        self.change()
        for title, screens, steps in (
            ('a page that still loads', [app.screen(('text', 'Trips'), ('progress indicator', ''))] * 2, []),
            ('a step that failed', [self.home] * 3, ['tap Nothing']),
        ):
            with self.subTest(title):
                self.shows()
                self.update(screens=screens, answers={'scroll(': 'end'})
                self.looks(*steps)
                self.assertEqual(self.sizes, [])
        self.env['FLUTTER_KNOWLEDGE_TRY_SCREENS'] = '0'
        self.shows()
        self.looks()
        self.assertEqual(self.sizes, [], 'switched off')
        del self.env['FLUTTER_KNOWLEDGE_TRY_SCREENS']
        self.shows()
        self.looks('look', 'fit')
        self.assertEqual(len(self.sizes), 8, 'the agent did it, so once is enough')
        self.shows()
        self.looks()
        self.assertEqual(self.sizes, [])

    def reads(self, *steps, sent=None, loads=False, **values):
        page = app.screen(('text', 'My trips'), ('text', 'Cairo'), ('text', 'Open'), *([SPINS] if loads else []))
        self.shows()
        self.update(**{'screens': [app.screen(('text', 'Home'), ('text', 'Open')), page, *[page] * 12], 'libraries': {**app.READ_EXACTLY, **INSPECTOR, **NAVIGATOR, **DIO}, 'stacks': ['1', '1,2'], 'requests': [], 'flavor': '', 'now': 100, 'clock': [],
                       'after requests': [self.trips_sent()] if sent is None else sent, **values})
        answer = self.ask('drive_app', {'steps': list(steps or ['tap Open'])})
        return [line for line in answer.splitlines() if 'loading, empty or failed' in line]

    def trips_sent(self, number=1, path='/v1/trips', method='GET', received=({'city': 'Cairo'},), **more):
        return app.request(number, method, path, more.pop('status', 200), received={'data': list(received)}, **more)

    SEEN = 'Nobody has seen this screen loading, empty or failed since `trip_item.dart` changed. {} all three in one call, unless a story of this flow does.'

    def test_the_step_that_shows_the_states_of_a_changed_screen_is_named(self):
        self.change()
        opened = self.SEEN.format('The steps `back` and `states /v1/trips: tap Open` show')
        me = self.trips_sent(3, '/v1/me', received=())
        for title, steps, given, told in (
            ('a screen that the step opened', ['tap Open'], {}, opened),
            ('after another step', ['tap Home', 'tap Open'], {'stacks': ['1', '1', '1,2']}, opened),
            ('with a look at the end', ['tap Open', 'look'], {}, opened),
            ('with more steps on it', ['tap Open', 'tap Cairo', 'tap Cairo'], {'stacks': ['1', '1,2'], 'clock': [100, 5000, 5000]}, opened),
            ('the list and not the rest', ['tap Open'], {'sent': [me, self.trips_sent()]}, opened),
            ('the rest when there is no list', ['tap Open'], {'sent': [me]}, self.SEEN.format('The steps `back` and `states /v1/me: tap Open` show')),
            ('a filter on the same screen', ['tap Open'], {'stacks': ['1,2']}, self.SEEN.format('The step `states /v1/trips: tap Open` shows')),
            ('a pull', ['swipe down'], {'stacks': ['1,2']}, self.SEEN.format('The step `states /v1/trips: swipe down` shows')),
            ('a screen of one of several people', ['as seller: tap Open'], {}, self.SEEN.format('The steps `as seller: back` and `states /v1/trips: tap Open` show')),
            ('the first screen of the app', ['reopen'], {'stacks': ['1', '7']}, self.SEEN.format('The step `states /v1/trips: reopen` shows')),
        ):
            with self.subTest(title):
                self.record('tried').unlink(missing_ok=True)
                self.assertEqual(self.reads(*steps, **given), [told])

    def test_it_is_named_once_a_day_and_only_when_it_fits(self):
        self.change()
        picture = app.request(3, 'GET', '/trip.png', 200)
        picture['response']['headers'] = {'content-type': ['image/png']}
        for title, steps, given in (
            ('it changed something', [], {'sent': [self.trips_sent(), self.trips_sent(2, '/v1/seen', 'POST')]}),
            ('it asked for nothing', [], {'sent': []}), ('it only got a picture', [], {'sent': [picture]}), ('what it asked for failed', [], {'sent': [self.trips_sent(status=500)]}),
            ('the step to it changed something', ['tap Open', 'tap Cairo'], {'clock': [100, 5000], 'sent': [self.trips_sent(), self.trips_sent(2, '/v1/seen', 'POST')]}), ('it asked only later', ['tap Open', 'tap Cairo'], {'clock': [100, 500]}),
            ('somebody went back from it', ['tap Open', 'tap Cairo'], {'stacks': ['1', '1,2', '1'], 'clock': [100, 5000]}), ('the screen took the place of another', [], {'stacks': ['1', '2']}), ('two screens were opened', [], {'stacks': ['1', '1,2,3']}), ('a flow was closed', [], {'stacks': ['1,2,3', '1']}),
            ('somebody has just seen it', ['fake /v1/trips: 500', 'tap Open'], {'told': [], 'clients': ['objects/1']}), ('the step goes back', ['back'], {}), ('it still loads', [], {'loads': True}), ('the app for production', [], {'flavor': 'production'}),
        ):
            with self.subTest(title):
                self.record('tried').unlink(missing_ok=True)
                self.assertEqual(self.reads(*steps, **given), [])
        self.record('tried').unlink(missing_ok=True)
        self.assertEqual(len(self.reads()), 1, 'without any of this it is')
        self.change('Three')
        self.assertEqual(self.reads(), [], 'once is enough for today')
        self.assertEqual(len(self.reads(sent=[self.trips_sent(path='/v1/stops')])), 1, 'another request is another screen')
        facts = json.loads(self.record('tried').read_text())
        self.record('tried').write_text(json.dumps({**facts, 'traits': {name: at - 25 * 3600000 for name, at in facts['traits'].items()}}))
        self.assertEqual(len(self.reads()), 1, 'another day')
        self.record('tried').unlink()
        self.git('commit', '-qam', 'done')
        self.assertEqual(self.reads(), [], 'nobody changed it')

    def test_a_screen_that_was_open_before_its_code_changed_is_named_too(self):
        call = lambda *steps: {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps)}}}
        for title, stacks, more, told in (('it is still open', ['1', '1,2'], [], True), ('another one is', ['1', '1,2', '1,2', '1,2,7'], ['tap Cairo'], False), ('somebody is looking at its states', ['1', '1,2'], ['fake /v1/trips: 500', 'tap Cairo'], False)):
            with self.subTest(title):
                self.git('commit', '-q', '--allow-empty', '-am', title)
                self.record('tried').unlink(missing_ok=True)
                self.reads('look')
                self.update(stacks=stacks, clock=[100, 5000], clients=['objects/1'], told=[], **{'after requests': [self.trips_sent()]})
                first, second = self.talk(call('tap Open'), lambda: self.write(app.CARD, self.SHOWS.replace('One', title)), call(*more, 'look'))
                self.assertEqual(['loading, empty or failed' in one['content'][0]['text'] for one in (first, second)], [False, told])

    TEXTS = ('Trips', 'Cairo', 'Luxor', 'Aswan', 'Pay now')

    def design(self, name='trips', texts=TEXTS, color='white'):
        folder = self.project / 'design/reference'
        folder.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (780, 1688), color).save(folder / f'{name}.png')
        rows = [{'text': text, 'x': 20, 'y': 60 + 40 * index, 'right': 60, 'bottom': 80 + 40 * index, 'lines': 1, 'size': 14, 'weight': 700, 'color': '#102030ff'} for index, text in enumerate(texts)]
        (folder / f'{name}.json').write_text(json.dumps({'width': 390, 'height': 844, 'scale': 2, 'texts': rows}))

    def measured(self, count=5, **changes):
        rows = [[20, 60 + 40 * index, 60, 80 + 40 * index, 1, 14, 700, '102030ff'] for index in range(count)]
        for index, change in changes.items():
            row = rows[int(index[1:])]
            for place, value in change.items():
                row[('left', 'top', 'right', 'bottom', 'lines', 'size', 'weight', 'color').index(place)] = value
        return rows

    def compares(self, measured, *steps, files=(app.CARD,), texts=TEXTS):
        if not self.sized:
            self.record('tried').unlink(missing_ok=True)
            self.shows()
            self.looks()
            self.sized = self.record('tried').read_text()
        facts = json.loads(self.sized)
        facts['files'][app.CARD]['states'] = {**facts['files'][app.CARD], 'states': None}
        self.record('tried').write_text(json.dumps(facts))
        self.shows(files=files)
        self.update(screens=[self.trips(texts)] * 8, png=self.white(), measured=measured)
        return self.ask('drive_app', {'steps': list(steps)}).splitlines()

    def trips(self, texts=TEXTS):
        return app.screen(*(('text', text, '', '100', str(40 + 20 * index)) for index, text in enumerate(texts)))

    def white(self):
        white = io.BytesIO()
        Image.new('RGB', (780, 1688), 'white').save(white, 'PNG')
        return base64.b64encode(white.getvalue()).decode()

    def test_a_changed_screen_is_compared_with_its_design_and_only_what_is_new_is_told(self):
        path = 'design/reference/trips.png'
        kept = self.project / '.flutter-knowledge/design/matches/design/reference/trips.json'
        at_all = f'This screen has a design, `{path}`, and differs from it in '
        new = f'Compared with its design `{path}` as well. Off there, and not before:'
        end = f'Mend what your change caused. When the user wants it this way, `match {path} as it is` keeps it so.'
        small, bold = {'size': 13}, {'weight': 800}
        still = lambda count: f'Compared with its design `{path}` as well: nothing new is off, and {"1 difference named before is" if count == 1 else f"{count} differences named before are"} still there.'
        self.design()
        self.commit()
        self.change()
        self.assertEqual(self.compares(self.measured())[-1], 'No new runtime errors.', 'all is as in the design')
        self.assertEqual(self.compares(self.measured(_1=small))[-3:], [new, '- "Cairo": size 13 instead of 14', end])
        self.assertEqual(self.compares(self.measured(_1=small))[-1], still(1), 'a mend that changed nothing does not look like one')
        self.assertEqual(self.compares(self.measured(_1={'size': 12}))[-2], '- "Cairo": size 12 instead of 14', 'worse than before')
        self.assertEqual(self.compares(self.measured())[-1], 'No new runtime errors.')
        self.assertEqual(self.compares(self.measured(_1=small))[-2], '- "Cairo": size 13 instead of 14', 'it was right in between')
        self.record('designs').unlink()
        self.assertEqual(self.compares(self.measured(_1=small, _2=bold))[-1], f'{at_all}2 places. `match {path}` names them.')
        self.assertEqual(self.compares(self.measured(_1=small))[-1], still(1))
        self.assertFalse(kept.exists(), 'nothing is written for a project without the folder of the plugin')

        self.write('.flutter-knowledge/config.yaml', 'version: 1\n')
        told = self.compares(self.measured(_1=small, _2=bold), f'match {path}')
        self.assertEqual(told[1:3], ['- "Cairo": size 13 instead of 14', '- "Luxor": weight 800 instead of 700'])
        self.assertEqual(json.loads(kept.read_text())['left'], [['text', 'Cairo', 'size 13 instead of 14'], ['text', 'Luxor', 'weight 800 instead of 700']])
        self.record('designs').unlink()
        self.assertEqual(self.compares(self.measured(_1=small, _2={**bold, 'left': 28, 'right': 68}))[-4:], [new, '- "Luxor": 8 px too far right', '- 2 differences named before are still there', end], 'another session knows it too')
        self.assertEqual(self.compares(self.measured(_1=small, _2={**bold, 'left': 29, 'right': 69}))[-1], still(3), 'nearly the same')
        self.assertEqual(self.compares(self.measured(_1=small))[-1], still(1))
        self.assertEqual(self.compares(self.measured(_1=small, _2=bold))[-4:], [new, '- "Luxor": weight 800 instead of 700', '- 1 difference named before is still there', end], 'mended and broken again')
        self.assertEqual(self.compares(self.measured(_1={'size': 12}, _2=bold))[-4:-2], [new, '- "Cairo": size 12 instead of 14'])
        self.assertEqual(self.compares(self.measured(_1=small, _2=bold))[-1], still(2), 'off in another way was no mend')

        told = self.compares(self.measured(_1=small, _2=bold), f'match {path} as it is')
        self.assertIn('- All of this is kept as meant, in .flutter-knowledge/design/matches/: `match` names it no more, until the picture of the design changes.', told)
        self.record('designs').unlink(missing_ok=True)
        self.assertEqual(self.compares(self.measured(_1=small, _2=bold))[-1], 'No new runtime errors.', 'what is meant is no news')
        told = self.compares(self.measured(_1=small, _2=bold, _3=small), f'match {path}')
        self.assertIn(', but 1 text is still to fix, ', told[0])
        self.assertEqual(told[1:3], ['- "Aswan": size 13 instead of 14', '- 2 more differences are meant, as decided before.'])
        told = self.compares(self.measured(_1=small, _2=bold), f'match {path}')
        self.assertIn(': matches, ', told[0])
        self.assertEqual(told[2], '- 2 more differences are meant, as decided before.')
        self.assertEqual(json.loads(kept.read_text())['left'], [])
        without = self.measured(_2=bold)
        without[1] = []
        told = self.compares(without, f'match {path}')
        self.assertEqual(told[1:3], ['- Not on the screen: "Cairo"', '- 1 more difference is meant, as decided before.'])
        told = self.compares(self.measured(_1=small, _2=bold), f'match {path}')
        self.assertEqual(told[2], '- 2 more differences are meant, as decided before.', 'a text that was away for once is decided all the same')
        told = self.compares(self.measured(_2=bold), f'match {path}')
        self.assertEqual(told[2], '- 1 more difference is meant, as decided before.')
        self.assertEqual(json.loads(kept.read_text())['meant'], [['text', 'Luxor', 'weight 800 instead of 700']], 'what is as in the design needs no decision')
        self.design(color='#fefefe')
        told = self.compares(self.measured(_2=bold), f'match {path}')
        self.assertEqual(told[1], '- "Luxor": weight 800 instead of 700', 'the design is another one')

    def test_what_is_meant_is_kept_wherever_the_user_works(self):
        small = {'size': 13}
        self.design()
        self.commit()
        self.change()
        told = self.compares(self.measured(_1=small), 'match design/reference/trips.png as it is')
        self.assertIn('- All of this is kept as meant, in .flutter-knowledge/design/matches/: `match` names it no more, until the picture of the design changes.', told)
        self.assertEqual(json.loads((self.project / '.flutter-knowledge/design/matches/design/reference/trips.json').read_text())['meant'], [['text', 'Cairo', 'size 13 instead of 14']])
        for kind in ('png', 'json'):
            (self.project / f'design/reference/trips.{kind}').rename(self.base / f'trips.{kind}')
        told = self.compares(self.measured(_1=small), f'match {self.base}/trips.png as it is')
        self.assertIn('- Nothing of this was kept as meant, since the picture lies outside of the project.', told)
        self.assertFalse(any('is kept as meant' in line for line in told))

    def test_only_the_design_of_this_very_screen_is_taken(self):
        self.change()
        wrong = self.measured(_1={'size': 13})
        for title, designs, options, found in (
            ('no design', {}, {}, None),
            ('of another screen', {'wallet': ('Wallet', 'Balance', 'Top up', 'Cairo')}, {}, None),
            ('in another language', {'trips': ('\u0627\u0644\u0631\u062d\u0644\u0627\u062a', '\u0627\u062f\u0641\u0639', '\u0631\u062c\u0648\u0639', '\u0625\u0644\u063a\u0627\u0621')}, {}, None),
            ('the state that fits best', {'trips_empty': ('Trips', 'Pay now', 'No trips yet', 'Add one'), 'trips_full': self.TEXTS}, {}, 'trips_full'),
            ('with other data, by the name of the screen', {'trips': ('Trips', 'Pay now', 'Giza', 'Siwa', 'Dahab')}, {'files': (app.CARD, 'lib/trips_screen.dart')}, 'trips'),
            ('with other data and another name', {'mock': ('Trips', 'Pay now', 'Giza', 'Siwa', 'Dahab')}, {'files': (app.CARD, 'lib/trips_screen.dart')}, None),
            ('not one of its other states', {'trips': ('Trips', 'Pay now', 'Giza', 'Siwa', 'Dahab'), 'trips_empty': ('Trips', 'Pay now', 'No trips yet'), 'trips_loading': ('Trips', 'Pay now')}, {'files': (app.CARD, 'lib/trips_screen.dart')}, 'trips'),
            ('a state that has no design of the full page', {'trips_empty': ('Trips', 'Pay now', 'No trips yet'), 'trips_loading': ('Trips', 'Pay now')}, {'files': (app.CARD, 'lib/trips_screen.dart')}, None),
            ('a page that shares its bars', {'offers_empty': ('Trips', 'Cairo', 'Luxor', 'Pay now', 'Offers', 'No offers yet')}, {}, None),
        ):
            with self.subTest(title):
                subprocess.run(['rm', '-rf', str(self.project / 'design')], check=True)
                self.record('designs').unlink(missing_ok=True)
                for name, texts in designs.items():
                    self.design(name, texts)
                answer = self.compares(wrong, **options)[-1]
                self.assertEqual(answer.split('`')[1] if found else answer, f'design/reference/{found}.png' if found else 'No new runtime errors.')
        self.design('trips_dark')
        self.design('trips_light')
        facts = self.project / 'design/reference/trips_dark.json'
        facts.write_text(facts.read_text().replace('#102030ff', '#ffffffff'))
        self.record('designs').unlink(missing_ok=True)
        self.assertEqual(self.compares(wrong)[-1].split('`')[1], 'design/reference/trips_light.png', 'of two skins the one that the app shows')
        subprocess.run(['rm', '-rf', str(self.project / 'design')], check=True)
        self.design()
        self.design('broken')
        (self.project / 'design/reference/broken.json').write_text('{')
        other = [[*row[:7], 'ffffffff'] for row in self.measured()]
        self.assertEqual(self.compares(other)[-1], 'No new runtime errors.', 'the other skin of the app has a design of its own')

    def test_a_screen_in_the_middle_of_a_walk_is_tried_where_the_walk_stops(self):
        self.change()
        paid = app.screen(('text', 'Paid'))
        self.shows(self.cut(), self.cut())
        overflow = self.error('A RenderFlex overflowed by 12 pixels on the right.', app.CARD)
        sent = app.request(3, 'GET', '/languages', 200)
        self.update(screens=[*self.state['apps'][self.address]['screens'], paid], **{'at a size': {'small': [overflow]}, 'requests at a size': {'small': [sent]}})
        answer = self.looks('look', 'tap Pay now')
        self.assertEqual(len(self.sizes), 8)
        before, after = answer.split('After `tap Pay now`')
        self.assertIn('- "Paid"', after)
        for told in (TRIED, '- "Pay now", cut off, on a 320x568 phone with text at 1.3', '- A RenderFlex overflowed by 12 pixels on the right.'):
            self.assertIn(told, after.split('No new runtime errors.')[1])
        for untold in ('It now reports', '/languages'):
            self.assertNotIn(untold, answer)
        for title, exact, steps, isTold in (
            ('a message on it that is gone soon', {'due': '3900'}, ['look', 'tap Pay now'], False),
            ('the agent tries it', {}, ['look', 'fit', 'tap Pay now'], True),
        ):
            with self.subTest(title):
                self.change(title)
                self.record('tried').unlink(missing_ok=True)
                self.shows(self.cut(), self.cut())
                home = app.screen(('text', 'Trips', '', '100', '40'), ('text', 'Pay now', 'button', '100', '80'), **exact) if exact else self.home
                self.update(screens=[home, app.screen(('text', 'Paid'), SPINS)] if exact else [*self.state['apps'][self.address]['screens'], paid], libraries={**app.READ_EXACTLY, **INSPECTOR} if exact else INSPECTOR)
                answer = self.looks(*steps)
                self.assertEqual(len(self.sizes), 8 if isTold else 0)
                self.assertNotIn('was also tried', answer)
                self.assertEqual('hash' in json.loads(self.record('tried').read_text())['files'][app.CARD], isTold, 'what the agent saw itself counts')

    def test_it_keeps_out_of_the_way_of_the_walk(self):
        self.design()
        self.commit()
        self.change()
        wrong = self.measured(_1={'size': 13})
        differs = 'This screen has a design, `design/reference/trips.png`'
        trips = lambda more='', **exact: app.screen(*(('text', text, '', '100', str(40 + 20 * index)) for index, text in enumerate([*self.TEXTS, *([more] if more else [])])), **exact)
        for title, screens, given, told in (
            ('nothing in the way', [trips()], {}, True),
            ('a message with a button', [trips('Undo')], {'message': 'Undo'}, False),
            ('a page that was scrolled', [trips(further='down and up')], {'libraries': {**app.READ_EXACTLY, **INSPECTOR}}, False),
        ):
            with self.subTest(title):
                self.record('designs').unlink(missing_ok=True)
                self.compares(wrong)
                self.record('designs').unlink(missing_ok=True)
                self.update(screens=screens * 8, **given)
                self.record('tried').write_text(self.sized.replace('"states"', '"none"'))
                answer = self.ask('drive_app', {'steps': []})
                self.assertEqual(differs in answer, told)

    def test_an_app_that_opens_anew_in_another_language_is_told_once(self):
        gone = 'This app opens anew with each language, so trying this screen in the others closed it. Take the steps to it again.'
        self.change()
        self.shows()
        self.update(libraries={**INSPECTOR, **NAVIGATOR}, stacks=['1,2', '3'])
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': []}}}

        def again():
            self.change('Two more')
            self.shows()
            self.update(libraries={**INSPECTOR, **NAVIGATOR}, stacks=['3', '3'])
            self.record('tried').write_text(json.dumps({'traits': json.loads(self.record('tried').read_text())['traits']}))
            (self.fake / 'calls.log').unlink()

        first, second = (answer['content'][0]['text'] for answer in self.talk(look, again, look))
        self.assertIn(gone, first)
        self.assertNotIn(gone, second)
        self.assertEqual([call[0] for call in self.logged('fit')], ['small', 'larger', 'own size'], 'from then on only in its own language')

    def test_a_page_that_a_language_closed_is_not_judged_by_the_one_after_it(self):
        self.design()
        self.commit()
        for title, stacks, is_judged in (('it stays open', ['1,2'], True), ('another one is open', ['1,2', '3'], False)):
            with self.subTest(title):
                for kind in ('tried', 'designs'):
                    self.record(kind).unlink(missing_ok=True)
                self.change(title)
                self.home = self.trips()
                self.shows(arabic=self.cut('Log in'))
                state = json.loads((self.fake / 'state.json').read_text())['apps'][self.address]
                self.update(screens=[*state['screens'], *[self.home] * 4], libraries={**INSPECTOR, **NAVIGATOR}, stacks=stacks, png=self.white(), measured=self.measured(_1={'size': 13}))
                answer = self.looks()
                self.assertEqual(['"Log in", cut off' in answer, 'This screen has a design' in answer, 'opens anew with each language' in answer], [is_judged, is_judged, not is_judged])

    def test_a_look_that_tries_nothing_hides_nothing(self):
        self.change()
        self.shows()
        self.looks()
        for steps in (['tap Pay now'], ['look', 'tap Pay now']):
            with self.subTest(steps):
                self.shows()
                self.update(**{'after Stdout': [self.printed('[ERROR] no seat is left')]})
                self.assertIn('no seat is left', self.looks(*steps))
                self.assertIn('no seat is left', self.ask('get_runtime_errors'))

    def test_an_error_on_the_small_phone_belongs_to_the_try(self):
        self.change()
        self.shows()
        overflow = self.error('A RenderFlex overflowed by 12 pixels on the right.', app.CARD)
        self.update(**{'at a size': {'small': [overflow]}})
        answer = self.looks()
        self.assertIn(f'No new runtime errors.\n{TRIED}\n- A RenderFlex overflowed by 12 pixels on the right.', answer)
        self.assertNotIn('It now reports', answer)

    def test_many_faults_are_cut_to_the_first(self):
        self.change()
        many = self.cut(*(f'Row {letter}' for letter in 'abcdefghijklmno'))
        self.shows(many, many)
        lines = self.looks().splitlines()
        self.assertEqual(lines[-2:], ['- …and 3 more', LAST])
        self.assertEqual(sum(line.startswith('- "Row ') for line in lines), 12)

    def test_an_app_that_goes_away_or_answers_wrongly_costs_no_answer(self):
        self.change()
        self.shows('gone')
        answer = self.looks()
        self.assertIn('- "Trips"', answer)
        self.assertEqual(self.faults(), ['the app went away'], 'the authors learn of it')
        self.change('Three')
        self.shows()
        self.update(libraries={})
        self.assertIn('- "Trips"', self.looks())
        self.assertEqual(self.sizes, [], 'a Flutter that does not tell where a widget is made')

    def test_a_project_without_git_goes_on_as_before(self):
        self.change()
        subprocess.run(['rm', '-rf', str(self.project / '.git')], check=True)
        self.shows()
        self.assertIn('- "Trips"', self.looks())
        self.assertEqual(self.sizes, [])


if __name__ == '__main__':
    unittest.main()

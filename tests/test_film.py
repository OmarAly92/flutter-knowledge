import json
import os
import random
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

NODE = shutil.which('node')
MODULE = Path(__file__).resolve().parents[1] / 'plugins/flutter-knowledge/mcp/film-cut.mjs'
LONGEST = 0.6 + 0.7 + 0.4
CODE = """
import { readFileSync } from 'node:fs';
const { filmPlan, sizeOf } = await import(process.argv[1]);
const { scenes, films } = JSON.parse(readFileSync(0, 'utf8'));
const size = (film) => { try { return sizeOf(Buffer.from(film, 'base64')); } catch ({ message }) { return message; } };
console.log(JSON.stringify(films ? films.map(size) : scenes.map((one) => filmPlan(one, '/out.mp4'))));
"""


def ask(**given):
    done = subprocess.run([NODE, '--input-type=module', '-e', CODE, MODULE.as_uri()], input=json.dumps(given), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def touch(at, x=0.5, y=0.5, pulled=False):
    return {'at': at, 'x': x, 'y': y, 'isPull': pulled}


def step(text, at, *touches):
    return {'text': text, 'at': at, 'touches': [touch(one) if isinstance(one, (int, float)) else one for one in touches]}


def scene(*steps, over, takes=None, size=(1206, 2622)):
    marks = [one for item in steps for one in item['touches']]
    return {'steps': list(steps), 'over': over, 'takes': [{'shownFrom': take['began'], **take} for take in takes or [{'file': '/1.mp4', 'began': 1000, 'size': list(size), 'touches': marks}]]}


def source(pane, time):
    shown = None
    for start, end, first, last in pane['spans']:
        if time < start - 0.0005:
            break
        shown = first + (min(time, end) - start) / (end - start) * (last - first)
    return shown


@unittest.skipUnless(NODE, 'node is required to run the cut')
class FilmCutTests(unittest.TestCase):
    def plan(self, *scenes):
        return ask(scenes=[list(scenes)])[0]

    def test_whatever_happens_the_film_goes_forward_and_shows_each_result(self):
        chance = random.Random(7)
        walks = []
        for _ in range(60):
            at, steps = 1000 + chance.randrange(0, 60), []
            for number in range(chance.randrange(1, 9)):
                pressed = at + chance.choice([0, 3, 40, 400, 2500]) if chance.random() < 0.8 else None
                pulls = [touch(pressed + 16 * pull, y=0.5 - pull / 100, pulled=True) for pull in range(1, chance.choice([1, 1, 12]))] if pressed else []
                steps.append(step(f'step {number}', at, *([touch(pressed), *pulls] if pressed else [])))
                at = max(at, *(one['at'] for one in steps[-1]['touches'])) + chance.choice([5, 90, 700, 1500, 30000]) if steps[-1]['touches'] else at + chance.choice([5, 90, 700, 1500, 30000])
            walks.append(scene(*steps, over=at))
        for walk, plan in zip(walks, ask(scenes=[[walk] for walk in walks])):
            pane, = plan['panes']
            spans, steps = pane['spans'], walk['steps']
            for (_, end, _, last), (start, _, first, _) in zip(spans, spans[1:]):
                self.assertAlmostEqual(end, start, delta=0.002)
                self.assertGreaterEqual(first, last - 0.0015)
            self.assertEqual(spans[0][0], 0)
            self.assertAlmostEqual(spans[-1][1], plan['length'], delta=0.02)
            self.assertAlmostEqual(spans[-1][3], (walk['over'] - 1000) / 1000, delta=0.002)
            marks = [one for item in steps for one in item['touches']]
            self.assertEqual(len(pane['touches']), len(marks))
            for (time, x, y, pulled), one in zip(pane['touches'], marks):
                self.assertEqual((x, y, bool(pulled)), (one['x'], one['y'], one['isPull']))
                self.assertAlmostEqual(source(pane, time), (one['at'] - 1000) / 1000, delta=0.04)
            starts = [start for start, _ in plan['captions'][0]['texts']]
            self.assertEqual([text for _, text in plan['captions'][0]['texts']], [item['text'] for item in steps])
            for number, (item, start) in enumerate(zip(steps, starts)):
                acts = (item['touches'][0]['at'] if item['touches'] else item['at']) / 1000 - 1
                self.assertLess(source(pane, start + 0.01), max(acts, 0.001))
                self.assertGreaterEqual(source(pane, start + 0.01), acts - 0.011)
                end = starts[number + 1] if number + 1 < len(starts) else plan['length']
                pulled = (item['touches'][-1]['at'] - item['touches'][0]['at']) / 1000 if item['touches'] else 0
                self.assertLess(end - start, 1 + 0.3 + pulled + max(1.6 + 1, LONGEST) + 1.61)
                self.assertGreater(end - start, 1.05)

    def test_a_long_wait_is_cut_and_a_short_one_plays(self):
        for waits, lasts in ((1.5, 1.5), (30, LONGEST)):
            with self.subTest(waits=waits):
                plan = self.plan(scene(step('tap Save', 2000, 2000), step('tap Done', 2000 + waits * 1000, 2000 + waits * 1000), over=2000 + waits * 1000))
                first, second = (start for start, _ in plan['captions'][0]['texts'])
                self.assertAlmostEqual(second - first, 1 + 0.3 + lasts + 0.6, delta=0.03)

    def test_a_finger_is_followed_as_fast_as_it_moved(self):
        pulls = [touch(2000 + 20 * pull, y=0.5 - pull / 400, pulled=True) for pull in range(1, 101)]
        pane, = self.plan(scene(step('scroll down', 2000, 2000, *pulls), step('tap Done', 40000, 40000), over=40000))['panes']
        times = [time for time, *_ in pane['touches']]
        self.assertAlmostEqual(times[-2] - times[1], 1.98, delta=0.03)

    def test_a_phone_that_comes_in_later_is_not_shown_before(self):
        takes = [{'file': f'/{number}.mp4', 'title': who, 'began': began, 'size': [1206, 2622], 'touches': []} for number, (who, began) in enumerate((('buyer', 1000), ('seller', 9000)))]
        plan = self.plan(scene(step('buyer: tap Order', 1500), step('seller: tap Pack', 9100), over=9500, takes=takes))
        buyer, seller = plan['panes']
        self.assertEqual(source(buyer, 0), 0.49)
        self.assertIsNone(source(seller, 1))
        self.assertAlmostEqual(source(seller, plan['captions'][0]['texts'][1][0] + 0.01), 0.09, delta=0.002)
        self.assertEqual([(title['text'], title['place'][0]) for title in plan['titles']], [('buyer', buyer['frame'][0]), ('seller', seller['frame'][0])])
        self.assertGreater(seller['frame'][0], buyer['frame'][0] + buyer['frame'][2])

    def test_a_phone_that_is_opened_anew_shows_nothing_of_before(self):
        takes = [{'file': f'/{number}.mp4', 'began': 1000, 'shownFrom': since, 'size': [1206, 2622], 'touches': []} for number, since in enumerate((1800, 5000))]
        seller, buyer = self.plan(scene(step('seller: tap Open', 1805), step('buyer: tap Order', 5100), over=6000, takes=takes))['panes']
        self.assertEqual(source(seller, 0), 0.8)
        self.assertIsNone(source(buyer, 1.5))
        self.assertGreaterEqual(min(span[2] for span in buyer['spans']), 4)

    def test_a_phone_that_begins_a_moment_after_its_step_is_shown_from_the_start(self):
        pane, = self.plan(scene(step('reopen', 1000), over=2000, takes=[{'file': '/1.mp4', 'began': 1200, 'size': [400, 800], 'touches': []}]))['panes']
        self.assertEqual(source(pane, 0), 0)

    def test_before_and_after_stand_still_together(self):
        before = scene(step('tap Save', 2000, 2000), step('tap Done', 3000, 3000), over=3200)
        after = scene(step('tap Save', 5000, 5000), step('tap Done', 9000, 9000), step('back', 9500), over=9900)
        plan = self.plan(before, after)
        left, right = plan['panes']
        second = plan['captions'][0]['texts'][1][0]
        for pane, act in ((left, 2.0), (right, 8.0)):
            self.assertAlmostEqual(source(pane, second - 0.02), act - 0.01, delta=0.002)
            self.assertAlmostEqual(source(pane, second + 0.1), act - 0.01, delta=0.002)
            self.assertTrue(all(end <= start + 0.002 for (_, end, *_), (start, *_) in zip(pane['spans'], pane['spans'][1:])))
        self.assertAlmostEqual(source(left, plan['length']), 2.2, delta=0.002)
        self.assertAlmostEqual(source(right, plan['length']), 8.9, delta=0.002)

    def test_each_side_has_its_own_captions_where_the_steps_differ(self):
        says = lambda *texts: scene(*(step(text, 2000 + 1000 * number) for number, text in enumerate(texts)), over=9000)
        captions = lambda *sides: self.plan(*(says(*side) for side in sides))['captions']
        same, = captions(['tap Edit', 'tap Save'], ['tap Edit', 'tap Save'])
        self.assertEqual([text for _, text in same['texts']], ['tap Edit', 'tap Save'])
        short, long, others = ['tap Edit', 'tap Save'], ['tap Edit', 'tap Save', 'back'], ['tap Edit', 'tap Photo', 'tap Submit']
        for one, other in ((short, others), (short, long), (long, short)):
            left, right = captions(one, other)
            for side, wanted in ((left, one), (right, other)):
                self.assertEqual([text for _, text in side['texts']], [*wanted, ''][:3])
            self.assertLess(left['place'][0] + left['place'][2], right['place'][0])

    def test_the_film_is_large_enough_to_read_and_no_larger(self):
        for size, wanted in (((1206, 2622), (604, 1312)), ((2622, 1206), (1312, 604)), ((1080, 2400), (590, 1312)), ((2064, 2752), (1050, 1400)), ((1000, 1000), (1400, 1400))):
            with self.subTest(size):
                plan = self.plan(scene(step('back', 1500), over=1600, size=size))
                pane, = plan['panes']
                self.assertEqual(tuple(pane['frame'][2:]), wanted)
                self.assertTrue(all(side % 2 == 0 for side in plan['size']), plan['size'])
                left, top, wide, high = pane['frame']
                self.assertTrue(left + wide < plan['size'][0] and top + high < plan['captions'][0]['place'][1] and sum(plan['captions'][0]['place'][1::2]) <= plan['size'][1])

    def test_no_film_is_wider_than_a_player_takes(self):
        for size, phones in (((2622, 1206), 2), ((2064, 2752), 2), ((1206, 2622), 3)):
            takes = [{'file': f'/{number}.mp4', 'began': 1000, 'size': list(size), 'touches': [touch(1500, 0.25, 0.5)]} for number in range(phones)]
            for sides in (1, 2):
                with self.subTest(size=size, phones=phones, sides=sides):
                    plan = self.plan(*[scene(step('back', 1500), over=1600, takes=takes)] * sides)
                    wide, high = plan['size']
                    self.assertTrue(wide <= 3848 and high <= 1600 and wide % 2 == 0, plan['size'])
                    frames = [pane['frame'] for pane in plan['panes']]
                    self.assertTrue(all(abs(frame[2] / frame[3] - size[0] / size[1]) < 0.01 for frame in frames))
                    self.assertTrue(all(left[0] + left[2] < right[0] for left, right in zip(frames, frames[1:])))
                    self.assertEqual(frames[-1][0] + frames[-1][2] + 20, wide)

    def test_the_size_of_a_film_is_read_as_it_is_seen(self):
        def head(wide, high, turn=0, version=0):
            return b'tkhd' + bytes([version]) + bytes(43 + 12 * version) + struct.pack('>i', turn) + bytes(28) + struct.pack('>II', wide << 16, high << 16)

        films = [b'moov' + head(1206, 2622), b'moov' + head(1206, 2622, turn=-65536), b'moov' + head(1206, 2622, version=1), b'tkhd' * 30 + b'moov' + head(0, 0) + head(1080, 2400), b'moov' + head(0, 0), b'']
        import base64
        self.assertEqual(ask(films=[base64.b64encode(film).decode() for film in films]),
                         [[1206, 2622], [2622, 1206], [1206, 2622], [1080, 2400], 'the phone recorded no picture', 'the phone recorded no picture'])


RECORDER = """import os, signal, sys, time
file, how = sys.argv[1:]
def end(*_):
    if how != 'hangs':
        open(file, 'w').write('film')
        os._exit(0)
signal.signal(signal.SIGINT, end)
print('begins', flush=True)
if how == 'fails':
    sys.exit(3)
if how == 'ends':
    open(file, 'w').write('film')
    sys.exit()
time.sleep(30)
"""


@unittest.skipUnless(NODE, 'node is required for the line that starts a recorder')
class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='recorder-')
        self.addCleanup(self.temp.cleanup)
        self.file, self.kills, as_on_android = (Path(self.temp.name) / name for name in ('a film.mp4', 'kills', 'ps'))
        (Path(self.temp.name) / 'recorder.py').write_text(RECORDER)
        as_on_android.write_text(f'#!/bin/sh\necho "     "\nexec {shutil.which("ps")} "$@"\n')
        as_on_android.chmod(0o755)

    def recorded(self, how, word, shell='sh'):
        self.file.unlink(missing_ok=True)
        self.kills.write_text('')
        code = "const { recorder } = await import(process.argv[1]); console.log(recorder(process.argv[2], '\"$1\"'));"
        command = f'"{sys.executable}" "{Path(self.temp.name) / "recorder.py"}" "$1" {how}'
        line = subprocess.run([NODE, '--input-type=module', '-e', code, (MODULE.parent / 'shell.mjs').as_uri(), command], capture_output=True, text=True, timeout=30, check=True).stdout.strip()
        self.assertEqual(line.count('-lt 20'), 1)
        line = 'kill() { echo "$1" >> "$KILLS"; command kill "$@"; }; ' + line.replace('-lt 20', '-lt 2')
        env = {**os.environ, 'PATH': f'{self.temp.name}:{os.environ["PATH"]}', 'KILLS': str(self.kills)}
        with subprocess.Popen([shutil.which(shell), '-c', line, '0', str(self.file)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True, env=env) as child:
            limit = threading.Timer(25, os.killpg, (child.pid, signal.SIGKILL))
            limit.start()
            self.addCleanup(limit.cancel)
            self.assertEqual(child.stdout.readline(), 'begins\n')
            if how in ('ends', 'fails'):
                self.assertIn('has ended', child.stdout.readline())
            if word is None:
                child.stdout.close()
            child.stdin.write(f'{word}\n' if word else '')
            child.stdin.close()
            child.wait()
            limit.cancel()
        return self.file.exists(), self.kills.read_text().split()

    def test_a_recording_is_kept_only_when_somebody_wants_it(self):
        for shell in filter(shutil.which, ('sh', 'dash', 'bash')):
            for how, word, wanted in (('runs', 'stop', (True, ['-INT'])), ('runs', '', (False, ['-INT'])), ('runs', None, (False, ['-INT'])), ('hangs', '', (False, ['-INT', '-9'])),
                                      ('ends', 'kept', (True, [])), ('ends', 'lost', (False, [])), ('ends', '', (False, [])), ('fails', 'lost', (False, []))):
                with self.subTest(shell=shell, how=how, word=word):
                    self.assertEqual(self.recorded(how, word, shell), wanted)

    def test_the_reason_is_found_in_what_a_program_said(self):
        cases = {
            'Invalid device: 0-0\n': 'Invalid device: 0-0',
            'An error was encountered processing the command:\nUnable to boot\n': 'An error was encountered processing the command: Unable to boot',
            "film.m:3:1: error: unknown type name 'X'\n  X y;\n  ^\n1 error generated.\n": "film.m:3:1: error: unknown type name 'X'",
            "*** Terminating app due to uncaught exception 'E', reason: 'no room'\n*** First throw call stack:\n(0x1)\nlibc++abi: terminating due to uncaught exception": "*** Terminating app due to uncaught exception 'E', reason: 'no room'",
            'Main display is 1080x2400\nConfiguring recorder\n': 'Configuring recorder',
            'WARNING: failed at 1080x2400, retrying at 720x1280\nERROR: unable to configure the codec\n': 'ERROR: unable to configure the codec',
            '': 'it said this',
        }
        code = "const { reasonOf } = await import(process.argv[1]); console.log(JSON.stringify([...process.argv.slice(2).map((stderr) => reasonOf({ stderr, message: 'it said this.' })), reasonOf({ killed: true, message: 'Command failed: x' })]));"
        done = subprocess.run([NODE, '--input-type=module', '-e', code, (MODULE.parent / 'shell.mjs').as_uri(), *cases], capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual(json.loads(done.stdout), [*cases.values(), 'it took too long'])


if __name__ == '__main__':
    unittest.main()

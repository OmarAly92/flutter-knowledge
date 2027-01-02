import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
HOOK = PLUGIN / 'hooks/turn-of-commands.mjs'
NODE = shutil.which('node')
TURNS = (PLUGIN / 'mcp/turns.mjs').as_uri()


@unittest.skipUnless(NODE, 'node is required')
class TurnTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='turns-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.env = {**os.environ, 'TMPDIR': str(self.base)}
        self.env.pop('FLUTTER_KNOWLEDGE_QUEUE', None)

    def node(self, code, **env):
        script = f"""
            import {{ mock }} from 'node:test';
            mock.timers.enable({{ apis: ['Date'], now: Date.now() }});
            const {{ askTurn, endTurn, told }} = await import('{TURNS}');
            const later = (minutes) => mock.timers.tick(minutes * 60000);
            const ask = (key, kind = 'tests', more = {{}}, load = 0.3) => askTurn({{ key, kind, what: `the ${{kind}} of ${{key}}`, ...more }}, load).may;
            const answers = [];
            {code}
            console.log(JSON.stringify(answers));
        """
        done = subprocess.run([NODE, '--no-warnings', '--input-type=module', '-e', script], capture_output=True, text=True, env={**self.env, **env}, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)

    def other(self, *args):
        child = subprocess.Popen([*(args or ['sleep', '60'])], stdout=subprocess.DEVNULL)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        return child

    def test_nobody_waits_while_there_is_room(self):
        self.assertEqual(self.node("""
            answers.push(ask('a'));
            endTurn('a');
            answers.push(ask('a'), ask('b'));
            endTurn('a');
            endTurn('b');
            answers.push(ask('c', 'build'), ask('a'));
        """), [True, True, True, True, True])
        self.assertEqual(self.node("answers.push(ask('first', 'tests', {}, 9));"), [True], 'others crowd the computer, but there is nothing of ours to wait for')

    def test_what_is_not_ours_crowds_the_computer_too(self):
        self.assertEqual(self.node("answers.push(ask('a'), ask('b', 'tests', {}, 2), ask('b', 'tests', {}, 0.5));"), [True, False, True])

    def test_one_decides_at_a_time_and_a_crash_in_the_middle_holds_nobody_up(self):
        place = self.base / 'fk-turns'
        place.mkdir()
        decides = f'''
            const {{ spawn }} = await import('node:child_process');
            const {{ utimesSync, writeFileSync }} = await import('node:fs');
            const lock = '{place}/lock';
            const within = (key) => {{
              const start = performance.now();
              return [ask(key), performance.now() - start];
            }};
            writeFileSync(lock, '1');
        '''
        may, waited = self.node(decides + '''
            const other = spawn('sh', ['-c', `sleep 0.4; rm ${lock}`]);
            answers.push(...within('a'));
        ''')
        self.assertTrue(may)
        self.assertGreater(waited, 300)
        may, waited = self.node(decides + '''
            utimesSync(lock, new Date(Date.now() - 10000), new Date(Date.now() - 10000));
            answers.push(...within('a'));
        ''')
        self.assertTrue(may)
        self.assertLess(waited, 300)
        self.assertFalse((place / 'lock').exists())

    def test_a_third_one_waits_and_they_go_in_the_order_in_which_they_came(self):
        self.assertEqual(self.node("""
            answers.push(ask('a'), ask('b'), ask('c'));
            later(0.1);
            answers.push(ask('d'), ask('c'));
            endTurn('b');
            answers.push(ask('d'), ask('c'), ask('d'));
            endTurn('a');
            answers.push(ask('d'));
        """), [True, True, False, False, False, False, True, False, True])
        self.assertEqual(self.node("answers.push(ask('a', 'build'), ask('b', 'build'), ask('c', 'tests', {}, 2)); endTurn('a'); answers.push(ask('b', 'build'));"), [True, False, False, True])

    def test_short_work_goes_beside_long_work(self):
        self.assertEqual(self.node("""
            const short = { lasts: 20000 };
            answers.push(ask('a'), ask('b'), ask('c'), ask('d', 'tests', short), ask('e', 'tests', short));
            endTurn('d');
            answers.push(ask('e', 'tests', short), ask('f', 'tests', { lasts: 70000 }));
        """), [True, True, False, True, False, True, False])

    def test_nobody_waits_for_what_is_dead_or_hangs(self):
        gone = self.other('true')
        gone.wait()
        living = self.other()
        self.assertEqual(self.node(f"""
            const [gone, living] = [{{ pid: {gone.pid} }}, {{ pid: {living.pid} }}];
            answers.push(ask('a', 'build', gone), ask('b', 'build', living), ask('c', 'build'));
            later(4.9);
            answers.push(ask('b', 'build', living), ask('c', 'build'));
            endTurn('c');
            later(30.1);
            answers.push(ask('d', 'build'));
        """), [True, True, False, True, False, True], 'a build of half an hour counts no more')
        self.assertEqual(self.node(f"""
            const command = {{ pid: {living.pid}, match: 'no such program runs here [{living.pid}]' }};
            answers.push(ask('a', 'build', command), ask('b', 'build'));
            later(0.2);
            answers.push(ask('b', 'build'));
        """), [True, False, True], 'the command has ended, although its session lives')
        self.assertEqual(self.node(f"""
            const command = {{ pid: {living.pid}, match: '(?:^|/)sleep 60$' }};
            answers.push(ask('a', 'build', command));
            later(0.2);
            answers.push(ask('b', 'build'));
        """), [True, False], 'it still runs')

    def test_who_asks_no_more_has_no_place_in_the_line(self):
        self.assertEqual(self.node("""
            answers.push(ask('a'), ask('b'), ask('c'));
            later(1);
            answers.push(ask('d'));
            later(2);
            endTurn('a');
            answers.push(ask('d'));
        """), [True, True, False, False, True])
        self.assertEqual(self.node("""
            answers.push(ask('a', 'build'), ask('b', 'build'), ask('c', 'build', { isHeld: true }));
            endTurn('a');
            later(0.1);
            answers.push(ask('d', 'build'), ask('c', 'build', { isHeld: true }));
            endTurn('c');
            answers.push(ask('d', 'build'));
        """), [True, False, False, False, True, True], 'one that only asks now and then holds nobody up once nothing runs')

    def test_five_minutes_are_the_longest_wait_and_a_word_of_the_user_ends_it(self):
        self.assertEqual(self.node("""
            answers.push(ask('a', 'build'), ask('b', 'build'), ask('c', 'build'));
            for (let minute = 1; minute < 5; minute += 1) {
              later(1);
              answers.push(ask('b', 'build'));
            }
            later(1);
            answers.push(ask('b', 'build'), ask('c', 'build', { isUrgent: true }));
        """), [True, False, False, False, False, False, False, True, True])
        self.assertEqual(self.node("answers.push(ask('a', 'build'), ask('b', 'build'), ask('c', 'build'));", FLUTTER_KNOWLEDGE_QUEUE='0'), [True, True, True])

    def test_it_says_what_it_waits_for_and_until_when(self):
        said, = self.node("""
            ask('a', 'build');
            later(3);
            ask('b');
            ask('c');
            later(0.5);
            answers.push(told(askTurn({ key: 'd', kind: 'build', what: 'mine' }, 0.3)));
        """)
        self.assertRegex(said, r'^This computer is busy with (?:the build of a \(for 4 min\), the tests of b \(for 30 s\)|the tests of b \(for 30 s\), the build of a \(for 4 min\)) and the tests of c, which came first, so this waits its turn\. It begins at \d\d:\d\d at the latest, whatever still runs then\.$')

    def test_many_at_once_never_run_together(self):
        script = f"""
            import {{ appendFileSync }} from 'node:fs';
            const {{ inTurn }} = await import('{TURNS}');
            const note = (what) => appendFileSync('{self.base}/seen', `${{what}}\\n`);
            const {{ end }} = await inTurn({{ key: `${{process.pid}}`, kind: 'build', what: 'a build' }});
            note('begins');
            await new Promise((done) => setTimeout(done, 300));
            note('ends');
            end();
        """
        started = time.monotonic()
        children = [subprocess.Popen([NODE, '--input-type=module', '-e', script], env=self.env) for _ in range(5)]
        self.assertEqual([child.wait(60) for child in children], [0] * 5)
        self.assertEqual((self.base / 'seen').read_text().split(), ['begins', 'ends'] * 5)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual([path.name for path in (self.base / 'fk-turns').iterdir()], [])

    def hook(self, command, session='s1', cwd='/work/api', **given):
        done = subprocess.run([NODE, str(HOOK)], input=json.dumps({'session_id': session, 'cwd': cwd, 'tool_input': {'command': command}, **given}), capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)['hookSpecificOutput']['permissionDecisionReason'] if done.stdout else ''

    def test_commands_that_are_written_by_hand_take_their_turn_too(self):
        for command in ('vendor/bin/pest', 'php artisan test', 'ls', 'grep pest composer.json', 'xcodebuild -version', './gradlew --version'):
            self.assertEqual(self.hook(command), '', command)
        self.node("ask('a', 'build'); ask('b');")
        two = self.other()
        place = self.base / 'fk-turns'
        for path in place.iterdir():
            path.write_text(json.dumps({**json.loads(path.read_text()), 'pid': two.pid}))
        for command in ('cd api && php artisan test --parallel', './gradlew assembleDebug', 'flutter build apk', 'xcodebuild -scheme Runner build'):
            with self.subTest(command):
                told = self.hook(command)
                self.assertIn('This computer is busy with ', told)
                self.assertIn('Send the same command again in a minute: it runs when its turn has come.', told)
                self.assertIn('When the user says to start now, put `FK_NOW=1 ` before it, never by yourself.', told)
                waiting = len(list(place.iterdir()))
                self.assertEqual(self.hook(f'FK_NOW=1 {command}'), '', 'the user has said so')
                self.assertEqual(len(list(place.iterdir())), waiting, 'it is the one that waited')
                for path in place.iterdir():
                    if json.loads(path.read_text())['pid'] != two.pid:
                        path.unlink()
        for command in ('php artisan test', 'vendor/bin/pest --filter=login --parallel', 'php vendor/bin/phpunit tests/Feature/LoginTest.php --parallel'):
            self.assertEqual(self.hook(command, session=f'small {command}'), '', f'{command} is small')
        two.kill()
        two.wait()
        for path in place.iterdir():
            if json.loads(path.read_text())['pid'] != two.pid:
                path.unlink()
        self.assertEqual(self.hook('xcodebuild -scheme Runner build'), '', 'what it waited for is gone')

    def test_a_typed_command_keeps_its_place_however_late_and_in_whatever_words_it_comes_again(self):
        other, place = self.other(), self.base / 'fk-turns'
        self.node("ask('a', 'build'); ask('b');")
        for path in place.iterdir():
            path.write_text(json.dumps({**json.loads(path.read_text()), 'pid': other.pid, 'begun': time.time() * 1000 + 3600000}))

        def later(minutes):
            for path in place.iterdir():
                turn = json.loads(path.read_text())
                if turn['pid'] != other.pid:
                    path.write_text(json.dumps({**turn, **{name: turn[name] - minutes * 60000 for name in ('at', 'seen')}}))

        command = 'DB_PASSWORD=hunter2 php artisan test --parallel --token=abc123'
        self.assertIn('waits its turn', self.hook(command))
        text = ''.join(path.read_text() for path in place.iterdir())
        self.assertFalse('hunter2' in text or 'abc123' in text, 'no word of a command is written down')
        later(4)
        self.assertIn('waits its turn', self.hook(f'sleep 60; {command} 2>&1 | tail -20'))
        self.assertIn('waits its turn', self.hook('php artisan test --parallel --testsuite=Feature'), 'another one has a place of its own')
        later(2)
        self.assertEqual(self.hook(f'cd /work/api && {command} > out.txt 2>&1'), '', 'the five minutes are over')
        later(16)
        self.assertIn('waits its turn', self.hook('php artisan test --parallel --testsuite=Feature'), 'who stays away for long begins anew')

    def test_what_is_not_known_holds_nobody_up_and_lets_nobody_in(self):
        other = self.other()
        command = f"{{ pid: {other.pid}, match: 'no such program runs here' }}"
        (self.base / 'ps').write_text('#!/bin/sh\nexit 1\n')
        (self.base / 'ps').chmod(0o755)
        answers = self.node(f"""
            const {{ delimiter }} = await import('node:path');
            answers.push(ask('a', 'build', {command}));
            later(0.2);
            process.env.PATH = '{self.base}' + delimiter + process.env.PATH;
            answers.push(ask('b', 'build'));
        """)
        self.assertEqual(answers, [True, False], 'without the list of programs the command may still run')
        place = self.base / 'fk-turns'
        place.chmod(0)
        self.addCleanup(place.chmod, 0o700)
        self.assertEqual(self.node("answers.push(ask('c', 'build')); endTurn('c');"), [True], 'a folder of somebody else')

    def test_a_hook_that_cannot_run_lets_the_command_go(self):
        for given in ('', '{', '[]', '{"tool_input": null}', json.dumps({'session_id': 's', 'tool_input': {'command': 7}})):
            done = subprocess.run([NODE, str(HOOK)], input=given, capture_output=True, text=True, env=self.env, timeout=30)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''), given)
        (self.base / 'fk-turns').write_text('no folder')
        self.assertEqual(self.hook('vendor/bin/pest'), '')


if __name__ == '__main__':
    unittest.main()

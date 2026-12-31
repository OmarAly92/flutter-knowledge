import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SCRIPT = PLUGIN / 'skills/flutter-knowledge/scripts/plugin_feedback.mjs'
HOOK = PLUGIN / 'hooks/log-script-failure.mjs'
FEEDBACK = (PLUGIN / 'mcp/feedback.mjs').as_uri()
LOGS = Path('.flutter-knowledge/logs')
TICKET = '''kind: improvement
- **part:** mcp__plugin_flutter-knowledge_flutter__package_source
weight: medium
title: package_source could take | several packages
happened: To choose between `dio` and `http` I called it twice,
  once for each.
better: `package: dio, http` in one call, عشان أوفر خطوة.
'''


class FeedbackCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name).resolve()
        self.app = self.project('app')
        self.env = {name: value for name, value in os.environ.items() if name not in ('CLAUDECODE', 'GEMINI_CLI', 'CURSOR_AGENT', 'FLUTTER_KNOWLEDGE_FEEDBACK')}

    def project(self, name, config='packages:\n  http_client: dio\n'):
        folder = self.top / name
        (folder / '.flutter-knowledge').mkdir(parents=True)
        (folder / 'pubspec.yaml').write_text('name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        if config is not None:
            (folder / '.flutter-knowledge/config.yaml').write_text(config)
        return folder

    def git(self, *args, folder=None):
        done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'protocol.file.allow=always', *args], cwd=folder or self.app, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def run_script(self, *args, text='', folder=None, code=0, env=None):
        done = subprocess.run(['node', str(SCRIPT), *map(str, args)], input=text, cwd=folder or self.app, env={**self.env, **(env or {})}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def ticket(self, folder=None, code=0, env=None, args=(), **fields):
        told = {'kind': 'bug', 'part': 'drive_app', 'weight': 'high', 'title': 'It broke', 'happened': 'x', 'better': 'y', **fields}
        return self.run_script(*args, text='\n'.join(f'{name}: {value}' for name, value in told.items()), folder=folder, code=code, env=env)

    def js(self, code, *args, env=None):
        done = subprocess.run(['node', '--input-type=module', '-e', f"import * as feedback from '{FEEDBACK}';const [root, ...args] = process.argv.slice(1);{code}", str(self.app), *map(str, args)],
                              cwd=self.top, env={**self.env, **(env or {})}, capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout

    def entries(self, folder=None):
        file = (folder or self.app) / LOGS / 'feedback.jsonl'
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def page(self, folder=None):
        return ((folder or self.app) / LOGS / 'feedback.md').read_text()


class TicketTests(FeedbackCase):
    def test_a_ticket_holds_what_somebody_who_was_not_there_needs(self):
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        nested = self.app / 'lib/feature'
        nested.mkdir(parents=True)
        self.assertEqual(self.run_script(text=TICKET, folder=nested, env={'CLAUDECODE': '1'}), 'Written to .flutter-knowledge/logs/feedback.md. Go on with the task.\n')
        entry, = self.entries()
        self.assertEqual({name: entry[name] for name in ('kind', 'part', 'weight', 'title', 'happened', 'better', 'plugin')}, {
            'kind': 'improvement', 'part': 'package_source', 'weight': 'medium', 'title': 'package_source could take | several packages',
            'happened': 'To choose between `dio` and `http` I called it twice,\n  once for each.', 'better': '`package: dio, http` in one call, عشان أوفر خطوة.',
            'plugin': json.loads((PLUGIN / '.claude-plugin/plugin.json').read_text())['version']})
        self.assertEqual(entry['on']['harness'], 'claude-code')
        self.assertTrue(entry['on']['system'] and entry['on']['node'])
        page = self.page()
        self.assertIn('| 1 | improvement | package_source | package_source could take \\| several packages | medium | 1 |', page)
        self.assertIn('## Improvements\n', page)
        self.assertIn('### 1. package_source: package_source could take | several packages\n', page)
        self.assertIn('- **Now:** To choose between `dio` and `http` I called it twice, once for each.\n- **Better:** `package: dio, http` in one call, عشان أوفر خطوة.\n- **Seen:** once, ', page)
        self.assertIn('`feedback` in `.flutter-knowledge/config.yaml`', page)
        self.assertEqual(self.git('status', '--short', '--untracked-files=all'), '')

    def test_formalities_never_stop_a_ticket(self):
        cases = {
            'happened: The loader covers the button. It stays there.': ('improvement', 'plugin', 'medium', 'The loader covers the button.'),
            'KIND: BUG\nWeight: urgent\ntitle: Only a title': ('bug', 'plugin', 'medium', 'Only a title'),
            '**kind:** Idea\n**weight:** High, it cost me ten minutes\n**title:** Take a class': ('idea', 'plugin', 'high', 'Take a class'),
            'kind: bug\npart: flutter-knowledge:flutter-testing\nweight: high\ntitle: Contradiction': ('bug', 'flutter-testing', 'high', 'Contradiction'),
        }
        for text, wanted in cases.items():
            with self.subTest(text):
                self.run_script(text=text)
                entry = self.entries()[-1]
                self.assertEqual((entry['kind'], entry['part'], entry['weight'], entry['title']), wanted)
        self.assertIn('needs a `title`', self.run_script(text='kind: bug\n', code=1))
        self.assertIn('node plugin_feedback.mjs report', self.run_script('--help'))
        self.assertEqual(len(self.entries()), 4)

    def test_a_ticket_may_quote_code_that_looks_like_its_own_fields(self):
        quoted = 'The skill had me write this:\n  AppBar(\n    title: Text(context.l10n.trips),\nand this in pubspec.yaml:\n- asset: fonts/Inter-SemiBold.ttf\n  weight: 700\nweight: 700\nThe file is a 600.'
        self.run_script(text=f'  kind: bug\n  part: flutter-screen-ui\n  weight: high\n  title: Two contradictions\n  happened: {quoted}\n  better: One of them.\n')
        entry, = self.entries()
        self.assertEqual([entry[name] for name in ('kind', 'weight', 'title', 'happened', 'better')], ['bug', 'high', 'Two contradictions', quoted, 'One of them.'])

    def test_the_level_decides_what_is_worth_a_ticket(self):
        weights = ('high', 'medium', 'low')
        cases = {
            'feedback: all': weights, 'feedback: balanced': weights[:2], 'feedback: "important" # less': weights[:1], 'feedback: IMPORTANT': weights[:1],
            'feedback: off': (), "feedback: 'none'": (), 'feedback: false': (), 'feedback: sometimes': weights[:2], '': weights[:2], None: weights[:2],
        }
        for number, (line, kept) in enumerate(cases.items()):
            with self.subTest(line=line):
                self.app = self.project(f'level{number}', None if line is None else f'schema_version: 1\n{line}\npackages: {{}}\n')
                for kind in ('idea', 'improvement', 'bug', 'correction'):
                    every = kind in ('bug', 'correction') and len(kept) > 1
                    for weight in weights:
                        said = self.ticket(kind=kind, weight=weight, title=f'{weight} one')
                        self.assertEqual(said.startswith('Written to'), every or weight in kept, said)
                    self.assertEqual([entry['weight'] for entry in self.entries() if entry['kind'] == kind], list(weights if every else kept))
                self.js("feedback.logFailure(root, 'drive_app', new TypeError('broken'));feedback.logRefused(root, 'drive_app', 'no such step');feedback.logRules(root, [{rule: 'raw_text', path: 'lib/a.dart', line: 3, message: 'x'}]);"
                        "const journal = new feedback.Journal(root, 'test');journal.add('drive_app', {}, [], 1200);journal.close();")
                counted = {'refused', 'rule', 'usage'} if line is not None and set(kept) >= {'high', 'medium'} else set()
                self.assertEqual({entry['kind'] for entry in self.entries()} & {'refused', 'rule', 'usage'}, counted)
                self.assertEqual(any(entry.get('itself') for entry in self.entries()), bool(kept))
        self.app = self.project('switched off')
        self.assertIn('keeps no tickets', self.ticket(env={'FLUTTER_KNOWLEDGE_FEEDBACK': '0'}))
        self.assertFalse((self.app / LOGS).exists())
        (self.app / '.flutter-knowledge/config.yaml').unlink()
        (self.app / 'flutter-knowledge.yaml').write_text('feedback: off\n')
        self.assertIn('keeps no tickets', self.ticket())

    def test_the_same_thing_again_counts_instead_of_repeating(self):
        self.ticket(title='The loader covers the button', happened='first')
        self.ticket(title='the loader covers the button', happened='second')
        self.ticket(title='The loader still covers the save button', weight='medium', better='Put it inside.')
        self.ticket(title='The loader has the wrong color')
        self.ticket(part='hot_reload', title='The loader covers the button')
        self.js("for (const [name, count] of [['Trips', 3], ['Hotels', 12]]) feedback.logFailure(root, 'drive_app', new Error(`No widget \"${name}\" after ${count} tries in /tmp/${name}.dart`), {stack: ['mcp/app-steps.mjs:12']});"
                "feedback.logFailure(root, 'drive_app', new Error('Another thing'), {stack: ['mcp/app-steps.mjs:12']});")
        page = self.page()
        self.assertIn('| drive_app | The loader covers the button | high | 3 |', page)
        self.assertIn('- **Now:** first\n- **Better:** y\n- **Also noted as:** second. Better: y.\n- **Also noted as:** The loader still covers the save button. x. Better: Put it inside.\n', page)
        self.assertIn('| drive_app | The loader has the wrong color | high | 1 |', page)
        self.assertIn('| hot_reload | The loader covers the button | high | 1 |', page)
        self.assertRegex(page, r'\| drive_app \| No widget "Trips" after 3 tries in [^|]+ \| high \| 2 \|')
        self.assertIn('| drive_app | Another thing | high | 1 |', page)
        self.assertEqual(page.count('\n### '), 5)

    def test_what_several_agents_say_in_their_own_words_becomes_one_ticket(self):
        same = [('drive_app on the test device', 'An app with easy_localization closes at start: shared_preferences cannot load on the test device'),
                ('drive_app / test device', 'On the Flutter test device a project on easy_localization and connectivity_plus closes at startup'),
                ('drive_app', 'On the test device the app dies at startup in shared_preferences (easy_localization)')]
        crash = [(place, 'review.py ends with KeyError touched before it checks anything') for place in ('flutter-review/review.py', 'plugins/flutter-knowledge/skills/flutter-review/scripts/review.py', 'flutter-review/scripts/review.py main()')]
        others = [('drive_app', 'It takes no landscape'), ('package_source', 'package_source could take several packages in one call'), ('package_source', 'package_source could take a class and a file in one call'),
                  ('flutter-testing stories, bad day', 'Trying again behind a confirm sheet sends nothing')]
        for part, title in same + others + crash:
            self.ticket(part=part, title=title)
        page = self.page()
        self.assertRegex(page, r'\| drive_app \| [^|]+easy_localization[^|]+ \| high \| 3 \|')
        self.assertIn('| flutter-review/review.py | review.py ends with KeyError touched before it checks anything | high | 3 |', page)
        self.assertEqual((page.count('- **Also noted as:** '), page.count('\n### ')), (2, 6))
        self.assertIn(': Trying again behind a confirm sheet sends nothing\n\n- **Where:** flutter-testing stories, bad day\n', page)

    def test_a_call_that_was_turned_down_is_counted_by_its_reason(self):
        after = ' The 3 steps after it did not run.'
        said = [f'Step 1, `submit`: no field has the focus.{after}', 'Step 4, `submit`: no field has the focus.',
                *(f'Step {number}, `tap {name}`: nothing on the screen has that text, and scrolling did not bring it up. The step after it did not run.' for number, name in ((1, 'Book'), (2, 'Leave without rating'), (7, 'Book'))),
                f'Step 1, `tap Save #2`: only one thing matches `Save`.{after}']
        self.js("const journal = new feedback.Journal(root, 'test'); for (const text of args) journal.refused('drive_app', text);", *said)
        page = self.page().split('## Calls the tools turned down')[1]
        self.assertEqual([re.search(rf'\| drive_app \| [^|]*{reason}[^|]*\| (\d+) \|', page)[1] for reason in ('no field has the focus', 'nothing on the screen', 'only one thing matches')], ['2', '3', '1'])

    def test_many_writers_at_once_lose_nothing(self):
        (self.app / LOGS).mkdir(parents=True)
        (self.app / LOGS / 'feedback.jsonl').write_text('{"id": "broken\n\n[]\nnull\n{"id": 7}\n{"id": "half')
        with ThreadPoolExecutor(20) as pool:
            list(pool.map(lambda number: self.ticket(part=f'part{number}', title=f'Ticket number {number}'), range(20)))
        found = [line for line in (self.app / LOGS / 'feedback.jsonl').read_text().splitlines() if '"title"' in line]
        self.assertEqual({json.loads(line)['title'] for line in found}, {f'Ticket number {number}' for number in range(20)})
        self.assertEqual(self.page().count('\n### '), 20)
        self.assertEqual({path.name for path in (self.app / LOGS).iterdir()}, {'.gitignore', 'feedback.jsonl', 'feedback.md'})

    def test_the_log_stays_small_and_keeps_the_newest(self):
        (self.app / LOGS).mkdir(parents=True)
        old = [{'id': f'{number:010}', 'at': f'2026-01-01T00:00:{number % 60:02}.{number:06}Z', 'plugin': '2.14.0', 'kind': 'bug', 'part': 'x', 'weight': 'high', 'title': f'Old {number}', 'happened': 'x' * 1000} for number in range(2100)]
        (self.app / LOGS / 'feedback.jsonl').write_text(''.join(json.dumps(entry) + '\n' for entry in old))
        self.ticket(title='The newest', happened='y' * 9000, better='z' * 50000)
        self.assertLess((self.app / LOGS / 'feedback.jsonl').stat().st_size, 1_000_001)
        newest, = [entry for entry in self.entries() if entry['title'] == 'The newest']
        self.assertLess(len(newest['happened']) + len(newest['better']), 2500)
        self.assertIn('The newest', self.page())


class PrivacyTests(FeedbackCase):
    def hidden(self, text):
        code = f"const {{withoutSecrets}} = await import('{(PLUGIN / 'mcp/secrets.mjs').as_uri()}');process.stdout.write(withoutSecrets(args[0], root))"
        return self.js(code, text)

    def test_nothing_private_reaches_the_log(self):
        home = Path.home()
        private = {
            'password: hunter2': 'hunter2', '{"passcode":"98 21"}': '98 21', "apiKey = 'abc-def'": 'abc-def', 'Authorization: Bearer abc.def-ghi123': 'abc.def', 'curl -H "Authorization: Basic dXNlcjpwYXNz"': 'dXNlcjpwYXNz',
            'access_token=a1b2c3d4e5f6g7h8i9': 'a1b2c3', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc': 'eyJ', 'sk-' + 'a1' * 12: 'sk-', 'ghp_' + 'a1' * 15: 'ghp_', '"idToken": "short"': 'short', 'audit.py --token=abc --api-key k9': 'k9',
            'AKIAABCDEFGHIJKLMNOP': 'AKIA', 'https://omar:pa55@example.com/x': 'pa55', 'flutter run --dart-define=MAPS=xyz123 -d x': 'xyz123', 'write to sara.a+b@mail.example.com': 'sara', 'call +20 100 123 4567': '4567',
            '12|' + 'aB3' * 14: 'aB3', '`states POST /login: enter Password: pa55 then tap Save` failed': 'pa55', '`type Nickname: pa55` failed': 'pa55', '`enter pa55` failed': 'pa55', '`states POST /verify: enter pa55 then tap Verify` failed': 'pa55', 'a ` alone and `tap Code, enter pa55`': 'pa55', 'After `look`, enter did nothing, so `enter Name: pa55`': 'pa55', '`as driver: enter pa55` failed': 'pa55', '{Authorization: Token 9944b09199c62bcf, accept: json}': '9944', 'Cookie: lang=ar; sessionid=38afes7a8cd9': '38af', 'SMTP_PASS=pa55 and DB_PASS=pa55': 'pa55', r'-d "{\"password\":\"pa55\"}"': 'pa55', 'curl -u sara:pa55 x': 'pa55',
            'https://example.com/reset?token=a1b2c3': 'a1b2', 'https://example.com/a.png?X-Amz-Signature=fe5f80f7': 'fe5f', 'https://a1b2c3d4@example.com/2': 'a1b2', 'x-auth-token: a1b2c3d4': 'a1b2', 'otpCode: 482913': '4829', 'phone 0100 123 4567': '4567',
            '<string name="maps_api_key">a1b2c3</string>': 'a1b2', 'card 4242 4242 4242 4242': '4242', '-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----': 'MIIE', 'cut off\n' + ('MIIEvQ' * 11 + '\n') * 3 + 'MIIE==': 'MIIE', f'{home}/work/other/x.dart': str(home), '/Users/sara/app/lib/x.dart': 'sara', 'file:///home/sara/app': 'sara', 'C:\\Users\\sara\\app': 'sara', str(self.app): str(self.app),
        }
        for text, secret in private.items():
            with self.subTest(text):
                self.assertNotIn(secret, self.hidden(text))
        self.ticket(title='A long log', happened='a line of the log that is fine\\n' * 200 + '-----BEGIN PRIVATE KEY-----\\n' + ('MIIEvQ' * 11 + '\\n') * 30)
        self.assertNotIn('MIIE', self.page())
        self.assertEqual(self.hidden(f'{self.app}/lib/main.dart:12 and {self.app}-other/x and {self.app}'), f'lib/main.dart:12 and {self.hidden(f"{self.app}-other/x")} and .')

    def test_what_we_need_to_understand_a_problem_stays(self):
        for text in ('context.tokens.space.x4 and `tokens.text.body`', '2026-12-27T10:41:00', 'version 2.13.0, Flutter 3.50.0', 'lib/a.dart:120:14 error: 3 > 2', '`tap Enter code` and `enter Name:` work', "`type 'Null' is not a subtype of type 'TripParams' in type cast`", '`Wrong code, enter the code again` stands there', '`int` type was given to `String`', 'EdgeInsets.fromLTRB(16, 0, 16, 24)', 'tap 120,300', '#FF3366AA', 'the token `AppTokens` is unknown',
                     'no such token: `context.tokens.space.x16Horizontal`', '{"tokens": "lib/core/theme/app_tokens_v2.dart"}', '--tokens lib/core/theme/app_tokens.dart', 'assets/images/logo@2x.png', 'obscurePassword: true', 'passwordController = TextEditingController()',
                     'Basic understanding of it', 'the footprint: 5 widgets', 'pin: the card stays', '550e8400-e29b-41d4-a716-446655440000', 'http://localhost:3000/trips?code=EG&page=2', 'expected 1,234.50 but got 1234.5', 'POST /trips/42 answered 422', '--flavor staging', 'secretary of state', 'sessions of 3 agents',
                     'lib/feature/home/presentation/home_screen/ui/home_screen.dart:3'):
            with self.subTest(text):
                self.assertEqual(self.hidden(text), text)

    def test_what_was_typed_into_the_app_is_left_out_of_the_calls(self):
        self.js("const journal = new feedback.Journal(root, 'claude-code 2.1');"
                "journal.add('hot_reload', {}, [{type: 'text', text: 'Reloaded.'}], 400);"
                "journal.add('drive_app', {steps: ['tap Sign in', 'enter Name: Sara Ali', 'enter Password: hunter2', 'enter 48 20', 'enter Note:', 'tap Enter code, enter 71 65 > tap Verify', 'tap Sort: type A', 'as driver: enter 38 27', 'type \"55 44\"', 'states /trips: enter pass:word1, tap Save', 'fake /trips: 400 {\"text\": \"Wrong, enter the code again\"}', 'states POST /login: enter Phone: 0100 then enter Code: 98 21, tap Sign in', 'fake /login: 200 {\"token\": \"abc\"}'], details: {apiKey: 'k1'}}, [{type: 'image', data: 'AAAA'}, {type: 'text', text: 'Shows 98 21, 55 44 and sara@example.com'}], 2500);"
                "journal.add('package_source', {package: 'dio'}, [{type: 'text', text: 'x'}], 100);"
                "process.stdout.write(journal.ticket({kind: 'bug', part: 'drive_app', weight: 'high', title: 'Wrong field', happened: 'It typed into the field below.', better: 'The named one.'}))")
        entry, = self.entries()
        self.assertEqual([call['tool'] for call in entry['calls']], ['drive_app'])
        self.assertEqual(json.loads(entry['calls'][0]['input']), {'steps': ['tap Sign in', 'enter Name: (8 characters)', 'enter Password: (7 characters)', 'enter (5 characters)', 'enter Note:', 'tap Enter code, enter (5 characters) > tap Verify', 'tap Sort: type A', 'as driver: enter (5 characters)', 'type (7 characters)', 'states /trips: enter (10 characters), tap Save', 'fake /trips: 400 {"text": "Wrong, enter the code again"}', 'states POST /login: enter Phone: (4 characters) then enter Code: (5 characters), tap Sign in', 'fake /login: 200 {"token": (hidden)}'], 'details': {'apiKey': '(hidden)'}})
        self.assertEqual((entry['calls'][0]['answer'], entry['calls'][0]['seconds'], entry['on']['harness']), ('Shows (typed), (typed) and (e-mail)', 2.5, 'claude-code 2.1'))
        self.assertIn('- **It answered:** Shows (typed), (typed) and (e-mail)\n', self.page())


class PlaceTests(FeedbackCase):
    def test_a_worktree_writes_to_the_main_checkout_and_the_log_outlives_it(self):
        for inside in ('', 'mobile'):
            with self.subTest(inside=inside):
                top = self.top / f'main{inside}'
                self.project(f'main{inside}/{inside}'.rstrip('/'))
                self.git('init', '-q', folder=top)
                self.git('add', '-A', folder=top)
                self.git('commit', '-qm', 'base', folder=top)
                tree = self.top / f'tree{inside}'
                self.git('worktree', 'add', '-q', str(tree), folder=top)
                self.assertIn(str(top / inside / LOGS / 'feedback.md'), self.ticket(folder=tree / inside))
                self.assertFalse((tree / inside / LOGS).exists())
                self.git('worktree', 'remove', str(tree), folder=top)
                self.assertEqual(len(self.entries(top / inside)), 1)
                self.assertEqual(self.git('status', '--short', folder=top), '')

    def test_a_submodule_a_bare_repository_and_a_locked_checkout_keep_it_with_the_app(self):
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        parent = self.top / 'parent'
        parent.mkdir()
        self.git('init', '-q', folder=parent)
        self.git('submodule', 'add', '-q', str(self.app), 'app', folder=parent)
        self.git('clone', '-q', '--bare', str(self.app), str(self.top / 'bare.git'))
        self.git('worktree', 'add', '-q', str(self.top / 'from-bare'), folder=self.top / 'bare.git')
        self.git('worktree', 'add', '-q', str(self.top / 'locked'))
        (self.app / '.flutter-knowledge').chmod(0o555)
        self.addCleanup((self.app / '.flutter-knowledge').chmod, 0o755)
        for folder in (parent / 'app', self.top / 'from-bare', self.top / 'locked'):
            with self.subTest(folder=folder.name):
                self.assertIn('Written to .flutter-knowledge/logs/feedback.md', self.ticket(folder=folder))
                self.assertEqual(len(self.entries(folder)), 1)

    def test_a_place_outside_of_a_project_is_refused_with_words(self):
        outside = self.top / 'outside'
        outside.mkdir()
        self.assertIn('is in no Flutter project', self.ticket(folder=self.top, code=1))
        self.assertIn('Written to', self.ticket(folder=self.top, args=('--project', self.app)))
        shutil.rmtree(self.app / LOGS)
        (self.app / LOGS).symlink_to(outside)
        self.assertIn('could not be written, so name this in your answer', self.ticket(code=1))
        self.assertEqual(list(outside.iterdir()), [])


class ReportTests(FeedbackCase):
    def test_the_logs_of_several_projects_read_as_one_page(self):
        other = self.project('other')
        self.ticket(title='The loader covers the button')
        self.ticket(folder=other, title='A loader covers the button there')
        self.ticket(folder=other, kind='idea', weight='medium', title='Take several packages')
        for folder, version in ((self.app, '2.14.0'), (other, '2.15.1')):
            file = folder / LOGS / 'feedback.jsonl'
            file.write_text(re.sub(r'"plugin":"[^"]+"', f'"plugin":"{version}"', file.read_text()))
        page = self.run_script('report', self.app, other / LOGS)
        self.assertIn('| 1 | bug | drive_app | ', page)
        self.assertIn('- **Projects:** app, other\n', page)
        self.assertIn('version 2.14.0, 2.15.1', page)
        self.assertNotIn('config.yaml', page)
        newer = self.run_script('report', self.app, other, '--from', '2.15.0')
        self.assertIn('- **Projects:** other\n', newer)
        self.assertNotIn('2.14.0', newer)
        self.assertEqual([self.run_script('report', self.app, other, '--from', version) for version in ('v2.15.0', '2.15')], [newer, newer])
        self.assertIn('No tickets so far.', self.run_script('report', self.app, '--from', '3.0.0'))
        for wrong in (('--from',), ('--from', 'soon')):
            self.assertIn('`--from` takes a version', self.run_script('report', self.app, *wrong, code=1))
        for name in ('shop/mobile', 'bank/mobile'):
            self.ticket(folder=self.project(name), title=f'Something about {name}')
        page = self.run_script('report', self.top / 'shop/mobile', self.top / 'bank/mobile', self.top / 'shop/mobile' / LOGS)
        self.assertIn('- **Projects:** shop/mobile, bank/mobile\n', page)
        self.assertIn('| high | 2 |', page)
        self.assertIn('No feedback in', self.run_script('report', self.top, code=1))
        self.assertFalse((self.top / LOGS).exists())

    def test_the_reference_says_the_same_as_the_tool(self):
        reference = (PLUGIN / 'skills/flutter-knowledge/references/project-folder.md').read_text().lower()
        for level in ('all', 'balanced', 'important'):
            (self.app / '.flutter-knowledge/config.yaml').write_text(f'feedback: {level}\n')
            worth = self.js('process.stdout.write(feedback.worthATicket(root))')
            self.assertRegex(reference, rf'\| `{level}`[^|]*\| {re.escape(worth.lower())} \|')
        self.assertEqual(set(json.loads(self.js('process.stdout.write(JSON.stringify(feedback.KINDS))'))), set(re.findall(r'^\| `(\w+)` \| (?!everything|nothing|only|what)', reference, re.M)))


class ScriptCrashTests(FeedbackCase):
    def setUp(self):
        super().setUp()
        self.scripts = self.top / 'cache/flutter-knowledge/2.14.0/skills/flutter-review/scripts'
        self.scripts.mkdir(parents=True)

    def script(self, name, text, folder=None):
        path = (folder or self.scripts) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def after(self, command, failure=False):
        done = subprocess.run(command, shell=True, cwd=self.app, capture_output=True, text=True)
        event = {'cwd': str(self.app), 'tool_name': 'Bash', 'tool_input': {'command': command}, 'duration_ms': 1300}
        event |= {'hook_event_name': 'PostToolUseFailure', 'error': f'Exit code {done.returncode}\n{done.stdout}{done.stderr}'} if failure else {'hook_event_name': 'PostToolUse', 'tool_response': {'stdout': done.stdout, 'stderr': done.stderr, 'interrupted': False}}
        hook = subprocess.run(['node', str(HOOK)], input=json.dumps(event), cwd=self.app, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual((hook.returncode, hook.stderr), (0, ''))
        if not hook.stdout:
            return ''
        output = json.loads(hook.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], event['hook_event_name'])
        return output['additionalContext']

    def test_a_crash_of_a_script_is_written_down_however_the_agent_ran_it(self):
        self.script('helper.py', "def read(path):\n    raise ValueError(f'no tokens in {path}')\n")
        python = self.script('audit.py', 'import helper\n\n\ndef main():\n    helper.read("lib/a.dart")\n\n\nmain()\n')
        broken = self.script('broken.py', 'def main(:\n    pass\n')
        cut = self.script('cut.py', "import struct\nstruct.unpack('>I', b'12')\n")
        older = self.script('older.mjs', 'const wrong = ;\n')
        node = self.script('tree.mjs', "function walk(node) {\n  return node.children.length;\n}\nwalk({});\n")
        cases = [
            (f'{sys.executable} "{python}" --token=abc123def', True, 'flutter-review/audit.py', 'ValueError: no tokens in lib/a.dart', ['flutter-review/helper.py:2 in read', 'flutter-review/audit.py:5 in main', 'flutter-review/audit.py:8 in <module>']),
            (f'{sys.executable} "{python}" 2>&1 | tail -4', False, 'flutter-review/audit.py', 'ValueError: no tokens in lib/a.dart', None),
            (f'{sys.executable} "{broken}"', True, 'flutter-review/broken.py', 'SyntaxError: invalid syntax', ['flutter-review/broken.py:1']),
            (f'{sys.executable} "{cut}"', True, 'flutter-review/cut.py', 'struct.error: unpack requires a buffer of 4 bytes', ['flutter-review/cut.py:2 in <module>']),
            (f'node "{older}"', True, 'flutter-review/older.mjs', "SyntaxError: Unexpected token ';'", ['flutter-review/older.mjs:1']),
            (f'node "{node}" 2>&1 || true', False, 'flutter-review/tree.mjs', "TypeError: Cannot read properties of undefined (reading 'length')", ['flutter-review/tree.mjs:2 in walk', 'flutter-review/tree.mjs:4']),
        ]
        for command, failure, part, title, stack in cases:
            with self.subTest(command):
                self.assertIn('is a problem of the plugin, and it is in its log already', self.after(command, failure))
                entry = self.entries()[-1]
                known = next(item for item in self.entries() if item['id'] == entry['id'] and 'title' in item)
                self.assertEqual((known['part'], known['title'], known['weight'], known['itself']), (part, title, 'high', True))
                if stack:
                    self.assertEqual(known['stack'][:len(stack)], stack)
        self.assertNotIn('abc123def', self.page())
        self.assertIn('`python', self.page().replace(sys.executable, 'python'))

    def test_a_script_called_wrongly_is_only_counted(self):
        self.script('review.py', "import argparse\nparser = argparse.ArgumentParser()\nparser.add_argument('--all', action='store_true')\nparser.parse_args()\n")
        self.assertEqual(self.after(f'{sys.executable} "{self.scripts}/review.py" --every', True), '')
        self.assertEqual(self.after(f'{sys.executable} "{self.scripts}/reviews.py"', True), '')
        self.assertEqual(self.after(f'node "{self.scripts}/nope.mjs"', True), '')
        self.assertEqual([(entry['kind'], entry['part'], entry['title']) for entry in self.entries()], [
            ('refused', 'flutter-review/review.py', 'unrecognized arguments: --every'),
            ('refused', 'flutter-review/reviews.py', 'There is no such script.'),
            ('refused', 'flutter-review/nope.mjs', 'There is no such script.')])

    def test_what_is_not_a_fault_of_the_plugin_stays_out(self):
        own = self.script('audit.py', 'raise ValueError("mine")\n', self.app / 'tool/skills/mine/scripts')
        fine = self.script('fine.py', 'print("lib/a.dart:3 ValueError: a word in a finding")\n')
        failing = self.script('findings.py', 'print("BLOCKING lib/a.dart:3 raw_text")\nraise SystemExit(1)\n')
        for command, failure in ((f'{sys.executable} "{own}"; echo flutter-knowledge', False), (f'{sys.executable} "{fine}"', False), (f'{sys.executable} "{failing}"', True), (f'{sys.executable} -c "raise ValueError(1)"', True)):
            with self.subTest(command):
                self.assertEqual(self.after(command, failure), '')
        for text in ('', 'no json', '{}', '[]', '{"tool_input": null, "tool_response": "x"}', json.dumps({'cwd': '/nowhere', 'error': 'Traceback'})):
            with self.subTest(text):
                done = subprocess.run(['node', str(HOOK)], input=text, cwd=self.top, env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''))
        self.assertEqual(self.entries(), [])


if __name__ == '__main__':
    unittest.main()

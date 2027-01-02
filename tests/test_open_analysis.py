import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_run_tests import NODE, PLUGIN, PROFILE, ProjectCase


ANALYZE = PLUGIN / 'mcp/analyze.mjs'
ANSWER = PLUGIN / 'hooks/answer-analyze.mjs'
STOP = PLUGIN / 'hooks/dart-stop-check.mjs'
MOVE = PLUGIN / 'mcp/move.mjs'
CARD, PAGE = 'lib/feature/trips/trip_card.dart', 'lib/feature/trips/trips_page.dart'
DART = '''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
from urllib.parse import unquote, urlparse
args = sys.argv[1:]
def note(*what):
    with open(LOG, 'a') as log:
        log.write(json.dumps(['dart', *what]) + chr(10))
opened = {}
inside = lambda uri: Path(os.path.relpath(unquote(urlparse(uri).path), Path('.').resolve()))
def faults(path):
    lines = (opened[str(path)] if str(path) in opened else path.read_text() if path.exists() else '').splitlines()
    broken = [(number, 'error', 'undefined_identifier', "Undefined name 'WRONG'.") for number, line in enumerate(lines) if 'WRONG' in line]
    card = Path('lib/feature/trips/trip_card.dart')
    uses = path.name == 'trips_page.dart' and card.exists() and 'town' in card.read_text()
    return broken + ([(2, 'error', 'missing_required_argument', "The named parameter 'town' is required.")] if uses else []) + [(number, 'info', 'todo_like', 'Old habit.') for number, line in enumerate(lines) if 'OLD' in line]
if args[0] == 'format':
    sys.exit(0)
if args[0] == 'analyze':
    note('analyze', *args[2:])
    for name in args[2:]:
        for path in [Path(name)] if name.endswith('.dart') else sorted(Path(name).rglob('*.dart')):
            for number, severity, rule, message in faults(path):
                print('|'.join([severity.upper(), 'X', rule.upper(), str(path.resolve()), str(number + 1), '1', '5', message]))
    sys.exit(0)
note('starts')
def say(message):
    data = json.dumps({'jsonrpc': '2.0', **message}).encode()
    sys.stdout.buffer.write(b'Content-Length: %d' % len(data) + b'\\r\\n\\r\\n' + data)
    sys.stdout.buffer.flush()
def analyze():
    say({'method': '$/analyzerStatus', 'params': {'isAnalyzing': True}})
    for path in sorted(Path('.').rglob('*.dart')) + [Path(name) for name in told]:
        found = [{'range': {'start': {'line': number, 'character': 0}}, 'severity': {'error': 1, 'info': 3}[severity], 'code': rule, 'message': message + chr(10) + 'Try another one.'} for number, severity, rule, message in faults(path)]
        if found or str(path) in told:
            told.add(str(path))
            say({'method': 'textDocument/publishDiagnostics', 'params': {'uri': path.resolve().as_uri(), 'diagnostics': found}})
    say({'method': '$/analyzerStatus', 'params': {'isAnalyzing': False}})
told = set()
while True:
    size = 0
    while (line := sys.stdin.buffer.readline().strip()):
        size = int(line.split(b':')[1])
    if not size:
        break
    message = {'method': '', **json.loads(sys.stdin.buffer.read(size))}
    if message['method'] == 'initialize':
        say({'id': message['id'], 'result': {'capabilities': {'experimental': {'workspaceAnalysisComplete': {}}} if not Path(OLD).exists() else {}}})
        say({'id': 'asks', 'method': 'client/registerCapability', 'params': {}})
    if message['method'] in ('textDocument/didOpen', 'textDocument/didClose'):
        about = message['params']['textDocument']
        if 'text' in about:
            opened[str(inside(about['uri']))] = about['text']
            note('changed', str(inside(about['uri'])))
            facts = Path('structure.json')
            shown = json.loads(facts.read_text())['outlines'].get(str(inside(about['uri']))) if facts.exists() else None
            if shown:
                say({'method': 'dart/textDocument/publishOutline', 'params': {'uri': about['uri'], 'outline': {'children': shown}}})
        else:
            del opened[str(inside(about['uri']))]
    if message['method'] in ('dart/workspace/analysis/complete', 'textDocument/foldingRange'):
        if message['method'].startswith('dart'):
            analyze()
        say({'id': message['id'], 'result': None})
        if message['method'].startswith('text'):
            time.sleep(0.2)
            analyze()
    if message['method'] == 'initialized':
        analyze()
    if message['method'] == 'textDocument/prepareTypeHierarchy':
        at = message['params']['position']
        line = opened[str(inside(message['params']['textDocument']['uri']))].splitlines()[at['line']]
        name = ''
        for letter in line[at['character']:]:
            if not letter.isalnum():
                break
            name += letter
        say({'id': message['id'], 'result': [{'name': name, 'uri': 'file:///x.dart'}] if name[:1].isupper() else None})
    if message['method'] == 'typeHierarchy/supertypes':
        above = json.loads(Path('structure.json').read_text())['above'].get(message['params']['item']['name'], [])
        say({'id': message['id'], 'result': [{'name': name, 'uri': 'file:///x.dart'} for name in above]})
    if message['method'] == 'textDocument/rename':
        given, changes = message['params'], {}
        line, start = Path(inside(given['textDocument']['uri'])).read_text().splitlines()[given['position']['line']], given['position']['character']
        word = line[start:].split(' ')[0]
        if not word[:1].isupper():
            say({'id': message['id'], 'error': {'code': -32602, 'message': 'This is no name.'}})
            continue
        for path in sorted(Path('.').rglob('*.dart')):
            edits = [{'range': {'start': {'line': number, 'character': at}, 'end': {'line': number, 'character': at + len(word)}}, 'newText': given['newName']}
                     for number, line in enumerate(path.read_text().splitlines()) for at in range(len(line)) if line.startswith(word, at)]
            if edits:
                changes[path.resolve().as_uri()] = edits
        say({'id': message['id'], 'result': {'changes': changes}})
'''


class AnalysisCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.install()
        dart = self.sdk / 'bin/cache/dart-sdk/bin/dart'
        self.older = self.base / 'an-older-dart'
        dart.write_text(DART.replace('LOG', repr(str(self.log))).replace('OLD)', f'{str(self.older)!r})'))
        dart.chmod(0o755)
        self.short = tempfile.TemporaryDirectory(prefix='fk-', dir='/tmp')
        self.addCleanup(self.short.cleanup)
        self.env['TMPDIR'] = self.short.name
        self.addCleanup(self.end)

    def end(self):
        for pid in self.open_ones():
            os.kill(pid, signal.SIGTERM)

    def open_ones(self):
        found = []
        for mark in Path(self.short.name, 'fk-engines').glob('analysis-*'):
            pid = int(mark.name.split('-')[1])
            try:
                os.kill(pid, 0)
                found.append(pid)
            except ProcessLookupError:
                pass
        return found

    def analyze(self, code=0):
        run = subprocess.run([NODE, str(ANALYZE)], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout


class KeeperTests(AnalysisCase):
    def test_it_opens_when_asked_again_and_then_takes_in_only_what_changed(self):
        self.tell(said='from flutter')
        self.assertIn('from flutter', self.analyze())
        self.assertEqual((self.calls('flutter'), self.open_ones()), ([['analyze', '--no-pub', '--fatal-infos']], []))
        self.assertRegex(self.analyze(), r'^No issues found! \(ran in [\d.]+s\)\n$')
        first, = self.open_ones()
        self.assertEqual(self.calls('flutter', 'dart'), [['dart', 'starts']])
        self.assertIn('No issues found!', self.analyze())
        self.change(CARD, 'icon', 'town')
        self.assertRegex(self.analyze(code=1), rf"^  error • The named parameter 'town' is required\. Try another one • {PAGE}:3:1 • missing_required_argument\n\n1 issue found\. ")
        self.write({'lib/new.dart': 'final x = WRONG; // OLD\n'})
        (self.project / 'lib/feature/profile/profile_page.dart').unlink()
        self.assertEqual(self.analyze(code=1).count(' • lib/new.dart:1:1 • '), 2)
        self.git('checkout', '-q', '.')
        (self.project / 'lib/new.dart').unlink()
        os.utime(self.project / PAGE)
        self.assertIn('No issues found!', self.analyze())
        profile = 'lib/feature/profile/profile_page.dart'
        self.assertEqual([one for [_, one] in self.calls('dart')], [CARD, 'lib/new.dart', profile, profile, CARD, 'lib/new.dart'])
        self.write({'analysis_options.yaml': 'linter:\n'})
        self.assertIn('No issues found!', self.analyze())
        self.assertEqual((self.calls('dart'), self.open_ones()), ([['starts']], [first]))
        language_server, = subprocess.run(['pgrep', '-P', str(first)], capture_output=True, text=True).stdout.split()
        os.kill(first, signal.SIGKILL)
        until = time.time() + 10
        while time.time() < until and subprocess.run(['ps', '-o', 'pid=', '-p', language_server], capture_output=True, text=True).stdout.strip():
            time.sleep(0.05)
        self.assertLess(time.time(), until)
        self.assertIn('No issues found!', self.analyze())
        self.assertNotEqual(self.open_ones(), [first])

    def test_it_hears_of_every_file_and_waits_for_an_older_dart_too(self):
        shared = self.base / 'shared'
        (shared / 'lib').mkdir(parents=True)
        (shared / 'pubspec.yaml').write_text('name: shared\n')
        (shared / 'lib/shared.dart').write_text('class Shared {}\n')
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], {'name': 'shared', 'rootUri': shared.as_uri(), 'packageUri': 'lib/'}]}))
        for title in ('it says when it is done', 'it only says that it begins and ends'):
            with self.subTest(title):
                self.analyze()
                self.assertIn('No issues found!', self.analyze())
                self.calls('dart')
                self.write({'scripts/new.dart': 'final a = WRONG;\n', 'ios/Pods/any.dart': 'final a = 1;\n'})
                self.assertIn('scripts/new.dart:1:1', self.analyze(code=1))
                (self.project / 'scripts/new.dart').write_text('final a = 1;\n')
                self.assertIn('No issues found!', self.analyze())
                self.assertEqual(self.calls('dart'), [['changed', 'scripts/new.dart']] * 2)
                (shared / 'lib/shared.dart').write_text(f'class Shared {{}} // {title}\n')
                self.analyze()
                self.assertEqual(self.calls('dart'), [['changed', '../shared/lib/shared.dart']])
                shutil.rmtree(self.project / 'scripts')
                self.end()
                time.sleep(0.5)
                self.older.write_text('')

    def test_it_begins_anew_when_its_options_or_the_whole_folder_did(self):
        self.write({'analysis_options.yaml': "include: 'options/base.yaml'\nanalyzer:\n", 'options/base.yaml': 'include:\n  - package:flutter_lints/flutter.yaml\n  - ../options/more.yaml\n', 'options/more.yaml': 'linter:\n',
                    'lib/made/analysis_options.yaml': 'linter:\n', 'web/worker.dart': 'final a = 1;\n', 'top.dart': 'final a = 1;\n'})
        self.commit()
        self.analyze()
        self.analyze()
        self.calls('dart')
        for name in ('options/more.yaml', 'lib/made/analysis_options.yaml'):
            with self.subTest(name):
                self.change(name, 'linter:', 'linter: {}')
                self.analyze()
                self.assertEqual(self.calls('dart'), [['starts']])
        with self.subTest('an asset that the pubspec names is there now'):
            self.change('pubspec.yaml', '    - assets/icons/\n', '    - assets/icons/\n    - assets/late.png\n')
            self.analyze()
            self.assertEqual(self.calls('dart'), [['changed', 'pubspec.yaml']])
            self.write({'assets/late.png': 'late'})
            self.analyze()
            self.assertEqual(self.calls('dart'), [['changed', 'pubspec.yaml']])
        for name in ('web/worker.dart', 'top.dart'):
            with self.subTest(name):
                self.write({name: 'final a = WRONG;\n'})
                self.assertIn(f'{name}:1:1', self.analyze(code=1))
                self.assertEqual(self.calls('dart'), [['changed', name]])
        kept = self.base / 'kept'
        self.project.rename(kept)
        shutil.copytree(kept, self.project)
        self.assertIn('top.dart:1:1', self.analyze(code=1))
        self.assertEqual((self.calls('dart'), len(self.open_ones())), ([['starts']], 1), 'the folder at this place is another one')

    def test_one_is_enough_for_all_who_ask_at_once_and_it_goes_with_the_project(self):
        self.analyze()
        asked = [subprocess.Popen([NODE, str(ANALYZE)], cwd=self.project, env=self.env, stdout=subprocess.PIPE, text=True) for _ in range(5)]
        self.assertEqual(['No issues found!' in one.communicate(timeout=60)[0] for one in asked], [True] * 5)
        until = time.time() + 20
        while len(self.open_ones()) > 1 and time.time() < until:
            time.sleep(0.05)
        self.assertEqual((self.calls('dart'), len(self.open_ones())), ([['starts']], 1))
        place, = Path(self.short.name, 'fk-engines').glob('*.s')
        (self.project / 'pubspec.yaml').unlink()
        ask = "const socket = require('net').connect(process.argv[1]); socket.on('connect', () => socket.write('{}\\n')); socket.on('data', (told) => process.stdout.write(told));"
        self.assertEqual(json.loads(subprocess.run([NODE, '-e', ask, str(place)], capture_output=True, text=True, timeout=30).stdout), {'answer': None})
        def leaves():
            until = time.time() + 40
            while (self.open_ones() or place.exists()) and time.time() < until:
                time.sleep(0.05)
            self.assertEqual((self.open_ones(), place.exists()), ([], False))
        leaves()
        late = subprocess.Popen([NODE, str(PLUGIN / 'mcp/analysis-keeper.mjs'), str(self.project), str(place)], cwd=self.project, env=self.env)
        until = time.time() + 20
        while not self.open_ones() and time.time() < until:
            time.sleep(0.05)
        self.assertEqual(self.open_ones(), [late.pid], 'five came at once, and the last may be late')
        self.assertEqual(late.wait(timeout=40), 0)
        leaves()

    def test_a_computer_without_room_or_short_of_memory_keeps_none_open(self):
        def on_a(platform, gigabytes, pressure):
            (self.base / 'other.mjs').write_text(f'''import {{ syncBuiltinESMExports }} from 'node:module';
import os from 'node:os';
Object.defineProperty(process, 'platform', {{ value: '{platform}' }});
os.totalmem = () => {gigabytes} * 1024 ** 3;
syncBuiltinESMExports();
''')
            (self.sdk / 'bin/sysctl').write_text(f'#!/bin/sh\necho {pressure}\n')
            self.env['NODE_OPTIONS'] = f"--import={(self.base / 'other.mjs').as_uri()}"

        for platform, gigabytes, pressure in (('linux', 8, 1), ('darwin', 64, 2)):
            with self.subTest(gigabytes=gigabytes):
                on_a(platform, gigabytes, pressure)
                for _ in range(3):
                    self.analyze()
                self.assertEqual((len(self.calls('flutter')), self.open_ones()), (3, []))
        on_a('darwin', 64, 1)
        self.analyze()
        time.sleep(1)
        first, = self.open_ones()
        (self.sdk / 'bin/sysctl').write_text('#!/bin/sh\necho 2\n')
        self.assertIn('No issues found!', self.analyze())
        until = time.time() + 10
        while first in self.open_ones() and time.time() < until:
            time.sleep(0.05)
        self.assertEqual(self.open_ones(), [])


class AnswerTests(AnalysisCase):
    def answer(self, command, cwd=None):
        given = {'session_id': 's1', 'cwd': str(cwd or self.project), 'tool_name': 'Bash', 'tool_input': {'command': command}}
        run = subprocess.run([NODE, str(ANSWER)], input=json.dumps(given), text=True, capture_output=True, env=self.env, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        return json.loads(run.stdout)['hookSpecificOutput']['permissionDecisionReason'].split('\n', 1)[1] if run.stdout else None

    def test_the_analysis_of_an_agent_is_answered_while_one_is_open(self):
        self.write({CARD: 'final a = WRONG;\n', PAGE: 'final b = WRONG;\n// OLD\n'})
        self.assertIsNone(self.answer('flutter analyze'))
        whole = self.answer('flutter analyze')
        self.assertEqual((whole.count(' • '), whole.splitlines()[-1][:15]), (9, '3 issues found.'))
        for command, expected in (
            (f'dart analyze {CARD}', '1 issue found.'), ('flutter analyze lib/core 2>&1', 'No issues found!'), (f'cd {self.project} && flutter analyze --no-pub --no-fatal-infos lib/feature', '3 issues found.'),
        ):
            with self.subTest(command):
                self.assertIn(expected, self.answer(command, cwd=self.base if command.startswith('cd') else None))
        self.assertEqual(self.answer('flutter analyze --no-pub 2>&1 | tail -1')[:15], '3 issues found.')
        self.assertEqual(self.answer('flutter analyze | head -n 2').count(' • lib/'), 2)

    def test_what_flutter_would_say_otherwise_is_left_to_it(self):
        self.analyze()
        self.assertIn('No issues found!', self.answer('flutter analyze'))
        (self.project / 'lib/nope').write_text('')
        for title, command, cwd in (
            ('the folder is not there, so the command would not run', 'cd lib/none && flutter analyze', None), ('a folder below names its files from there', 'cd lib && flutter analyze', None),
            ('the app is only a part of what lies here', 'dart analyze', self.base), ('a place in the project is no folder', 'cd lib/nope && flutter analyze', None),
        ):
            with self.subTest(title):
                self.assertIsNone(self.answer(command, cwd=cwd))
        later = time.time() + 5
        for name in ('pubspec.yaml', 'pubspec.lock'):
            with self.subTest(f'{name} is newer than the packages, which flutter fetches first'):
                os.utime(self.project / name, (later, later))
                self.assertIsNone(self.answer('flutter analyze'))
                self.assertIn('No issues found!', self.answer('flutter analyze --no-pub'))
                os.utime(self.project / name, (1, 1))
        for command in ('flutter analyze && flutter test', 'flutter analyze --watch', 'dart analyze | grep error', 'flutter analyze > out.txt', 'echo flutter analyze', f'cd {self.base} && flutter analyze', 'dart analyze lib/feature/*/*.dart', 'flutter analyze ../shared', 'flutter analyze lib/nowhere'):
            with self.subTest(command):
                self.assertIsNone(self.answer(command))

    def test_the_last_check_names_the_files_that_a_change_breaks_once(self):
        def stop(**more):
            run = subprocess.run([NODE, str(STOP)], input=json.dumps({'session_id': 's1', 'cwd': str(self.project), **more}), text=True, capture_output=True, env=self.env, timeout=60)
            self.assertEqual((run.returncode, run.stderr), (0, ''))
            return json.loads(run.stdout)['reason'] if run.stdout else ''

        self.write({PROFILE: 'final a = WRONG;\n'})
        self.commit()
        self.change(CARD, 'icon', 'town')
        broken = f"1 error(s) in files that use what this project changed. Bring them along, unless they are older than the change:\n- {PAGE}:3:1 error: The named parameter 'town' is required."
        self.assertEqual(stop(), broken)
        self.assertEqual(sorted(self.calls('dart')[0][1:]), sorted([CARD, PAGE]))
        self.assertEqual((stop(), len(self.open_ones())), ('', 1))
        self.change(CARD, 'town', 'WRONG')
        self.assertIn(f"- {CARD}:4:1 error: Undefined name 'WRONG'.", stop())


    def outline(self, text, *nodes):
        rows = text.splitlines()

        def node(kind, line, name, returns=None, children=(), first=None):
            at = rows[line].index(name)
            start = {'line': line if first is None else first, 'character': 0 if kind != 'CONSTRUCTOR_INVOCATION' else at}
            return {'element': {'kind': kind, 'name': name, 'returnType': returns, 'range': {'start': {'line': line, 'character': at}, 'end': {'line': line, 'character': at + len(name)}}},
                    'range': {'start': start, 'end': {'line': line, 'character': len(rows[line])}}, 'children': [node(*one) for one in children]}

        return [node(*one) for one in nodes]

    def test_the_open_analyzer_tells_what_no_pattern_can_see(self):
        row = 'lib/feature/trips/trip_row.dart'
        text = ('class TripRow extends AppBase {\n  TripCard _two() => const TripCard();\n  _three() => const TripCard();\n  @override\n  TripCard shown() => const TripCard();\n  String _four() => "Widget";\n'
                '  _opens() => show(builder: (_) => const TripCard());\n  List<shop.TripCard> get _five => [];\n}\n')
        made = lambda line: ('CONSTRUCTOR_INVOCATION', line, 'TripCard')
        nodes = self.outline(text, ('CLASS', 0, 'TripRow', None, [
            ('METHOD', 1, '_two', 'TripCard', [made(1)]), ('METHOD', 2, '_three', '', [made(2)]), ('METHOD', 4, 'shown', 'TripCard', [made(4)], 3), ('METHOD', 5, '_four', 'String'),
            ('METHOD', 6, '_opens', '', [made(6)]), ('GETTER', 7, '_five', 'List<shop.TripCard>')]))
        nodes[0]['children'][0]['children'][0]['range']['start']['character'] = text.splitlines()[1].rindex('TripCard')
        self.write({row: text, 'structure.json': json.dumps({'outlines': {row: nodes}, 'above': {'TripRow': ['AppBase'], 'AppBase': ['StatelessWidget'], 'TripCard': ['StatelessWidget'], 'StatelessWidget': ['Widget'], 'Widget': ['Object']}})})

        def facts():
            run = subprocess.run([NODE, str(ANALYZE), '--facts', row, 'lib/gone.dart'], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
            self.assertEqual((run.returncode, run.stderr), (0, ''))
            return json.loads(run.stdout)

        self.assertIsNone(facts(), 'it opens none only for this')
        self.analyze()
        self.analyze()
        told, = facts().values()
        self.assertEqual(told['classes'], [{'name': 'TripRow', 'line': 1, 'above': ['AppBase', 'StatelessWidget', 'Widget']}])
        self.assertEqual([(one['name'], 'Widget' in one['above'], one['isOverride'], one['line']) for one in told['members']],
                         [('_two', True, False, 2), ('_three', True, False, 3), ('shown', True, True, 5), ('_four', False, False, 6), ('_opens', False, False, 7), ('_five', True, False, 8)])
        self.write({'.flutter-knowledge/config.yaml': 'version: 1\n', row: text + '\n'})
        run = subprocess.run([NODE, str(STOP)], input=json.dumps({'session_id': 's1', 'cwd': str(self.project)}), text=True, capture_output=True, env=self.env, timeout=60)
        reason = json.loads(run.stdout)['reason']
        self.assertEqual([name for name in ('_two', '_three', 'shown', '_four', '_opens', '_five') if f'Extract {name} into' in reason], ['_two', '_three', '_five'], reason)


class MoveTests(AnalysisCase):
    def move(self, *args, code=0):
        run = subprocess.run([NODE, str(MOVE), *args], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return (run.stdout if code == 0 else run.stderr).strip().splitlines()

    def changed(self):
        return subprocess.run(['git', 'status', '--short'], cwd=self.project, capture_output=True, text=True).stdout.splitlines()

    def test_files_and_folders_take_their_imports_along(self):
        self.write({'lib/feature/trips/notes.txt': 'kept', 'lib/feature/trips/trip_card.g.dart': "part of 'trip_card.dart';\n"})
        self.assertEqual(self.move('lib/feature/trips', 'lib/feature/tours'), [
            f'Moved {len(list((self.project / "lib/feature/tours").rglob("*.dart"))) + 1} files and changed what imports them in {self.importers()}.', 'Generated files went along: run the generator once.', 'Dart finds no new error.'])
        self.assertFalse((self.project / 'lib/feature/trips').exists())
        self.assertEqual((self.project / 'lib/feature/tours/notes.txt').read_text(), 'kept')
        self.assertEqual([path for path in self.project.rglob('*.dart') if 'feature/trips/' in path.read_text()], [])
        self.assertTrue(any(line.startswith('R') and 'tours/trip_card.dart' in line for line in self.changed()), self.changed())
        first, = self.move('lib/feature/tours/trip_card.dart', 'lib/feature/tours/trips_page.dart', code=1)
        self.assertEqual(first, 'lib/feature/tours/trips_page.dart is there already.')

    def test_a_file_takes_what_was_made_from_it_along_and_none_is_lost(self):
        self.write({'lib/a.dart': "part 'a.g.dart';\n", 'lib/a.g.dart': "// Made\n\npart of 'a.dart';\n", 'lib/a.other.dart': '', 'lib/b.dart': "import 'package:shop/a.dart';\n"})
        self.move('lib/a.dart', 'lib/new', 'lib/b.dart', 'lib/new')
        self.assertEqual(sorted(path.name for path in (self.project / 'lib/new').iterdir()), ['a.dart', 'a.g.dart', 'b.dart'])
        self.assertEqual([(self.project / f'lib/new/{name}').read_text() for name in ('a.dart', 'b.dart')], ["part 'a.g.dart';\n", "import 'package:shop/new/a.dart';\n"])
        self.assertEqual(self.move('lib/new/a.dart', 'lib/c.dart')[0], 'Moved 2 files and changed what imports them in lib/new/b.dart.')
        self.assertEqual([(self.project / f'lib/c{end}.dart').read_text() for end in ('', '.g')], ["part 'c.g.dart';\n", "// Made\n\npart of 'c.dart';\n"])
        self.write({'lib/keys/words.g.dart': "import '../c.dart';\n", 'lib/keys/notes.dart': '', 'lib/shows.dart': "import 'keys/words.g.dart';\nimport 'package:shop/keys/words.g.dart';\n"})
        self.move('lib/keys', 'lib/core/l10n/keys')
        self.assertEqual([(self.project / name).read_text() for name in ('lib/core/l10n/keys/words.g.dart', 'lib/shows.dart')],
                         ["import '../../../c.dart';\n", "import 'core/l10n/keys/words.g.dart';\nimport 'package:shop/core/l10n/keys/words.g.dart';\n"])
        self.assertEqual(self.move('lib/core', 'lib/shared', 'lib/shows.dart', 'lib/x.dart', 'lib/core/l10n/keys/notes.dart', 'lib/notes.dart', code=1), ['lib/core/l10n/keys/notes.dart would go to two places. Nothing was changed.'])
        self.assertTrue((self.project / 'lib/shows.dart').exists())
        self.write({'lib/one/x.dart': '1', 'lib/two/x.dart': '2'})
        self.assertEqual(self.move('lib/one/x.dart', 'lib/both/', 'lib/two/x.dart', 'lib/both/', code=1), ['two files would become lib/both/x.dart. Nothing was changed.'])
        self.assertEqual([(self.project / f'lib/{name}/x.dart').read_text() for name in ('one', 'two')], ['1', '2'])

    def test_every_form_of_an_import_follows(self):
        self.write({
            'lib/net/net.dart': "export 'stub.dart'\n    if (dart.library.io) 'io.dart'\n    if (dart.library.js_interop) 'package:shop/net/web.dart';\n", 'lib/net/stub.dart': '', 'lib/net/io.dart': "import 'stub.dart' show kind;\r\n", 'lib/net/web.dart': '',
            'lib/order.dart': "import \"net/net.dart\";\npart 'order.g.dart';\n// import 'net/io.dart';\nfinal text = '''\n  see 'net/io.dart'\n''';\n", 'bin/run.dart': "import 'package:shop/net/io.dart' as io;\n",
        })
        told = self.move('lib/net/io.dart', 'lib/net/devices/io.dart', 'lib/order.dart', 'lib/orders/order.dart')
        self.assertEqual(told, ['Moved 2 files and changed what imports them in bin/run.dart, lib/net/net.dart.', 'Dart finds no new error.'])
        self.assertEqual([(self.project / name).read_bytes().decode() for name in ('lib/net/net.dart', 'lib/net/devices/io.dart', 'lib/orders/order.dart', 'bin/run.dart')], [
            "export 'stub.dart'\n    if (dart.library.io) 'devices/io.dart'\n    if (dart.library.js_interop) 'package:shop/net/web.dart';\n", "import '../stub.dart' show kind;\r\n",
            "import \"../net/net.dart\";\npart 'order.g.dart';\n// import 'net/io.dart';\nfinal text = '''\n  see 'net/io.dart'\n''';\n", "import 'package:shop/net/devices/io.dart' as io;\n"])

    def test_another_package_of_the_repository_is_brought_along(self):
        uses = "import 'package:shop/feature/trips/trip_card.dart';\n\nfinal card = TripCard();\n"
        self.write({'admin/pubspec.yaml': '', 'admin/lib/admin.dart': uses, 'admin/bin/run.dart': uses, 'site/pubspec.yaml': 'name: site\ndependencies:\n  shop: ^1.4.0\n', 'site/lib/site.dart': uses,
                    'older/pubspec.yaml': 'name: older\ndependencies:\n  shop:\n    path: ../shop_1\n', 'older/lib/older.dart': uses, 'shop_1/pubspec.yaml': 'name: shop\n',
                    'stale/pubspec.yaml': 'name: stale\ndependencies:\n  shop: any\n', 'stale/lib/stale.dart': uses,
                    'tools/pubspec.yaml': 'name: tools\ndependencies:\n  shop: any\n', 'tools/lib/tools.dart': uses})
        repository = self.base / 'repository'
        repository.mkdir()
        for name in ('admin', 'site', 'older', 'shop_1', 'stale', 'tools'):
            (self.project / name).rename(repository / name)
        for name, copy in (('tools', 'shop'), ('stale', 'shop_1')):
            (repository / name / '.dart_tool').mkdir()
            (repository / name / '.dart_tool/package_config.json').write_text(json.dumps({'configVersion': 2, 'packages': [{'name': 'shop', 'rootUri': f'../../{copy}', 'packageUri': 'lib/'}]}))
        self.project = self.project.rename(repository / 'shop')
        (self.project / '.git').rename(repository / '.git')
        (repository / 'admin/pubspec.yaml').write_text('name: admin\ndependencies:\n  shop:\n    path: ../shop\n')
        told = self.move(CARD, 'lib/core/widgets/trip_card.dart')
        self.assertIn('Another package imports it too and was changed, in ../admin/bin/run.dart, ../admin/lib/admin.dart, ../tools/lib/tools.dart. The check below is only for this one.', told)
        self.assertEqual((repository / 'admin/lib/admin.dart').read_text(), "import 'package:shop/core/widgets/trip_card.dart';\n\nfinal card = TripCard();\n")
        self.assertEqual([(repository / name).read_text() for name in ('site/lib/site.dart', 'older/lib/older.dart', 'stale/lib/stale.dart')], [uses] * 3, 'what uses another copy is left alone')
        self.assertIn('Another package still uses the old name, in ../admin/bin/run.dart, ../admin/lib/admin.dart, ../tools/lib/tools.dart. The check below is only for this one.', self.move('--name', 'TripCard', 'TripTile'))

    def importers(self):
        moved = self.project / 'lib/feature/tours'
        return ', '.join(sorted(str(path.relative_to(self.project)) for path in self.project.rglob('*.dart') if 'feature/tours/' in path.read_text() and moved not in path.parents))

    def test_a_class_gets_its_new_name_everywhere_and_new_errors_are_told(self):
        self.write({'lib/old.dart': 'final a = WRONG;\n', 'lib/uses.dart': 'TripCard one(TripCard other) => other;\nfinal all = <TripCard>[];\n'})
        told = self.move('--name', 'TripCard', 'TripTownCard')
        self.assertEqual((self.project / 'lib/uses.dart').read_text(), 'TripTownCard one(TripTownCard other) => other;\nfinal all = <TripTownCard>[];\n')
        self.assertEqual(told[0], f'TripCard is TripTownCard now, in {CARD}, lib/uses.dart.')
        self.assertEqual([path for path in self.project.rglob('*.dart') if 'TripCard' in path.read_text()], [])
        self.assertEqual(told[1], 'Dart finds no new error.')
        self.git('checkout', '-q', '.')
        told = self.move('--name', 'TripCard', 'Tripstown')
        self.assertEqual(told[1:], ['These errors are new:', f"- {PAGE}:3:1 The named parameter 'town' is required."])

    def test_what_cannot_be_done_changes_nothing(self):
        self.write({'lib/feature/trips/other.dart': 'class TripCard {}\n', 'lib/made.g.dart': ''})
        self.git('add', '-A')
        for args, problem in (
            (['lib/none.dart', 'lib/x.dart'], 'there is no lib/none.dart.'),
            ([CARD, PAGE], f'{PAGE} is there already.'),
            ([CARD, '../x.dart'], 'both places have to lie in '),
            (['lib/made.g.dart', 'lib/x.g.dart'], 'lib/made.g.dart is generated.'),
            ([CARD], 'Use it as'),
            (['--name', 'Nobody', 'Somebody'], 'no class, enum, mixin, extension or typedef is called Nobody.'),
            (['--name', 'TripCard', 'TripTile'], 'TripCard is declared in '),
            (['--name', f'{CARD}:1:1', 'TripTile'], 'This is no name. Nothing was changed.'),
        ):
            with self.subTest(args=args):
                before = self.changed()
                self.assertTrue(self.move(*args, code=1)[0].startswith(problem))
                self.assertEqual(self.changed(), before)


if __name__ == '__main__':
    unittest.main()

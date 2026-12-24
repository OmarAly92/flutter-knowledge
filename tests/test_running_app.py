import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SERVER = PLUGIN / 'mcp/server.mjs'
STOP_HOOK = PLUGIN / 'hooks/dart-stop-check.mjs'
NODE = shutil.which('node')
GIT = shutil.which('git')

FAKE_DART = r'''#!/usr/bin/env python3
import json, os, sys, time
folder = os.environ['FK_FAKE']

def load():
    with open(os.path.join(folder, 'state.json')) as file:
        return json.load(file)

def save(state):
    with open(os.path.join(folder, 'state.json'), 'w') as file:
        json.dump(state, file)

def log(*call):
    with open(os.path.join(folder, 'calls.log'), 'a') as file:
        file.write(json.dumps(call) + '\n')

args = sys.argv[1:]
if args[:1] == ['tooling-daemon']:
    log('daemons')
    print(load()['daemons'] if isinstance(load()['daemons'], str) else json.dumps(load()['daemons']))
elif args[:1] == ['analyze']:
    log(*args)
    sys.stdout.write(load().get('analyze', ''))
elif args != ['mcp-server']:
    log(*args)
else:
    def vm(app, method, given):
        if method == 'getVM':
            return {'isolates': [{'id': 'isolates/1'}]}
        if method == 'getIsolate':
            return {'rootLib': {'uri': app['main']}, 'startTime': app['started'], 'extensionRPCs': app.get('rpcs', ['ext.flutter.reassemble'])}
        if method == 'lookupResolvedPackageUris':
            return {'uris': [app['main'], None]}
        if method == 'getStreamHistory':
            return {'history': app.get(given['stream'], [])}
        if method.endswith('getRootWidgetTree'):
            return {'result': app['tree']}
        return {'result': app.get('selected')}

    def call(name, given):
        state = load()
        app = state['apps'].get(given.get('appUri'))
        if name == 'dtd':
            log(name, given['uri'])
            lines = [f"- name: Kind: Flutter - Device: {item['device']} - Package: app\n  uri: {uri}"
                     for uri, item in state['apps'].items() if item['daemon'] == given['uri']]
            return '\n'.join([f"Connection succeeded to {given['uri']}. Connected apps:", *lines, ''])
        if name in ('hot_reload', 'hot_restart'):
            log(name, given['appUri'])
            if app.get(name) == 'refuse':
                return 'Hot reload failed.'
            app['Extension'] = app.get('Extension', []) + app.pop('next', [])
            app['started'] = time.time() * 1000 if name == 'hot_restart' else app['started']
            save(state)
            return 'Hot reload succeeded.'
        if name == 'pub_dev_search':
            return state['pub']
        return json.dumps(vm(app, given['method'], given.get('arguments', {})))

    for line in sys.stdin:
        message = json.loads(line)
        if message.get('method') == 'initialize':
            answer = {'protocolVersion': '2025-06-18', 'capabilities': {}}
        elif message.get('method') == 'tools/call':
            params = message['params']
            answer = {'content': [{'type': 'text', 'text': call(params['name'], params['arguments'])}]}
        else:
            continue
        print(json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': answer}), flush=True)
'''

SCREEN = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trips_screen_body.dart'
CARD = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trip_item.dart'


@unittest.skipUnless(NODE and GIT, 'node and git are required to run the server and the Stop hook')
class RunningAppCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='running-app-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.project = self.base / 'app'
        self.fake = self.base / 'fake'
        self.fake.mkdir()
        self.write('pubspec.yaml', 'name: app\n')
        self.write('.dart_tool/package_config.json', '{"packages": []}')
        for path in ('lib/main.dart', SCREEN, CARD, 'lib/app_injection.dart', 'assets/translations/en.json'):
            self.write(path, '\n')
        self.age_files()
        tools = self.base / 'bin'
        tools.mkdir()
        (tools / 'dart').write_text(FAKE_DART)
        (tools / 'dart').chmod(0o755)
        self.env = {**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH'], 'FK_FAKE': str(self.fake), 'TMPDIR': str(self.base)}
        for name in ('CLAUDE_PROJECT_DIR', 'FLUTTER_KNOWLEDGE_STOP_HOOK', 'FLUTTER_KNOWLEDGE_HOT_RELOAD'):
            self.env.pop(name, None)
        self.state = {'daemons': [{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}], 'apps': {'ws://app': self.app()}}
        self.save()

    def app(self, **values):
        main = (self.project / 'lib/main.dart').as_uri()
        return {'daemon': 'ws://daemon', 'device': 'Test Phone', 'main': main, 'started': time.time() * 1000, **values}

    def write(self, relative, text):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def age_files(self):
        old = time.time() - 600
        for path in self.project.rglob('*'):
            os.utime(path, (old, old))

    def save(self):
        (self.fake / 'state.json').write_text(json.dumps(self.state))

    def update(self, **values):
        self.state = json.loads((self.fake / 'state.json').read_text())
        self.state['apps']['ws://app'].update(values)
        self.save()

    def calls(self, *names):
        log = self.fake / 'calls.log'
        found = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        return [call[0] for call in found if not names or call[0] in names]

    def error(self, summary, *frames, since=0, extra=()):
        self.clock = getattr(self, 'clock', 0) + 1
        stack = {'type': 'DiagnosticsStackTrace', 'description': 'When the exception was thrown, this was the stack:',
                 'children': [{'description': f'#{index} build (package:app/{path[4:]})'} for index, path in enumerate(frames)]}
        return {'extensionKind': 'Flutter.Error', 'timestamp': self.clock, 'extensionData': {
            'description': 'Exception caught by widgets library', 'errorsSinceReload': since,
            'properties': [{'type': 'ErrorSummary', 'description': summary}, *extra, stack]}}

    def talk(self, *messages, cwd=None, env=None):
        lines = [json.dumps({'jsonrpc': '2.0', 'id': index, **message}) for index, message in enumerate(messages)]
        process = subprocess.Popen([NODE, str(SERVER)], cwd=cwd or self.project, env={**self.env, **(env or {})}, text=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        answers = []
        try:
            for line in lines:
                process.stdin.write(line + '\n')
                process.stdin.flush()
                answers.append(json.loads(process.stdout.readline()))
            _, errors = process.communicate(timeout=20)
        finally:
            process.kill()
        self.assertEqual((process.returncode, errors), (0, ''))
        self.assertEqual([answer['id'] for answer in answers], list(range(len(lines))))
        return [answer.get('result', answer.get('error')) for answer in answers]

    def ask(self, tool, args=None, **options):
        meta = options.pop('meta', None)
        params = {'name': tool, 'arguments': args or {}, **({'_meta': meta} if meta else {})}
        answer, = self.talk({'method': 'tools/call', 'params': params}, **options)
        return answer['content'][0]['text']


class ServerTests(RunningAppCase):
    def test_offers_a_few_short_tools_and_none_outside_flutter(self):
        start, unknown, tools = self.talk({'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
                                          {'method': 'server/discover'}, {'method': 'tools/list'})
        self.assertEqual((start['protocolVersion'], start['capabilities']), ('2025-06-18', {'tools': {}}))
        self.assertEqual(unknown['code'], -32601)
        names = ['hot_reload', 'hot_restart', 'get_runtime_errors', 'widget_inspector', 'package_source', 'pub_dev_search']
        self.assertEqual([tool['name'] for tool in tools['tools']], names)
        self.assertTrue(all(tool['_meta'] == {'anthropic/alwaysLoad': True} for tool in tools['tools']))
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations']['readOnlyHint']], names[2:])
        self.assertLess(len(json.dumps(tools)), 4000)
        plain = self.base / 'plain'
        plain.mkdir()
        self.assertEqual(self.talk({'method': 'tools/list'}, cwd=plain), [{'tools': []}])
        listed, = self.talk({'method': 'tools/list'}, cwd=plain, env={'CLAUDE_PROJECT_DIR': str(self.project / 'lib')})
        self.assertEqual(len(listed['tools']), 6)

    def test_says_when_no_app_runs_or_the_sdk_is_too_old(self):
        self.state['daemons'] = []
        self.save()
        for tool in ('hot_reload', 'get_runtime_errors', 'widget_inspector'):
            with self.subTest(tool=tool):
                self.assertIn('Do not start one yourself', self.ask(tool))
        self.state['daemons'] = 'Usage: dart tooling-daemon [arguments]'
        self.save()
        self.assertIn('needs the Dart SDK 3.13 or newer', self.ask('get_runtime_errors'))

    def test_codex_names_the_project_in_each_call(self):
        meta = {'x-codex-turn-metadata': {'workspaces': {str(self.project): {}}}}
        listed, = self.talk({'method': 'tools/list'}, cwd=PLUGIN)
        self.assertEqual(len(listed['tools']), 6)
        self.assertIn('No runtime errors', self.ask('get_runtime_errors', cwd=PLUGIN, meta=meta))
        self.assertIn('No pubspec.yaml was found', self.ask('get_runtime_errors', cwd=PLUGIN))

    def test_a_reload_names_the_new_errors_once_each_with_file_and_line(self):
        overflow = 'A RenderFlex overflowed by 40 pixels on the right.'
        creator = {'type': 'DiagnosticsBlock', 'description': 'The relevant error-causing widget was',
                   'children': [{'type': 'ErrorDescription', 'description': f'Row Row:{(self.project / CARD).as_uri()}:12:7'}]}
        self.update(Extension=[self.error('An old error', SCREEN + ':3:4')],
                    next=[self.error(overflow, since=0, extra=[creator]), self.error('RenderBox was not laid out: RenderFlex#1', since=1),
                          self.error('Null check operator used on a null value', SCREEN + ':8:9', since=2)])
        self.write(SCREEN, 'changed\n')
        self.assertEqual(self.ask('hot_reload').splitlines(), [
            'Hot reloaded the app. It now reports:', f'- {overflow} ({CARD}:12:7)', f'- Null check operator used on a null value ({SCREEN}:8:9)'])
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_reload'])
        details = self.ask('get_runtime_errors', {'details': True})
        self.assertIn(f'called at {SCREEN}:8:9', details)
        self.assertNotIn('An old error', details)

    def test_code_that_does_not_compile_leaves_the_app_alone(self):
        self.update(hot_reload='refuse')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / SCREEN}|4|2|3|Undefined name 'trip'.\nWARNING|A|B|{self.project / CARD}|1|1|1|Unused.\n"
        self.save()
        answer = self.ask('hot_reload')
        self.assertEqual(answer.splitlines(), ['The app still runs the old code, because the project does not compile:',
                                               f"- Undefined name 'trip'. ({SCREEN}:4:2)"])
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_reload'])

    def test_restarts_when_a_reload_does_not_apply_the_change(self):
        for path in ('assets/translations/en.json', 'lib/app_injection.dart'):
            with self.subTest(path=path):
                self.write(path, 'changed\n')
                self.assertIn('this restarted the app. No runtime errors.', self.ask('hot_reload'))
                self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_restart'])
                self.age_files()

    def test_leaves_the_apps_of_other_projects_alone(self):
        other = self.base / 'other'
        (other / 'lib').mkdir(parents=True)
        self.state['daemons'] = [{'wsUri': 'ws://ide', 'workspaceRoot': str(self.base)}, {'wsUri': 'ws://other', 'workspaceRoot': str(other)}]
        self.state['apps'] = {
            'ws://ours': self.app(daemon='ws://ide', device='Our Phone'),
            'ws://theirs': self.app(daemon='ws://ide', device='Their Phone', main=(other / 'lib/main.dart').as_uri()),
            'ws://tool': self.app(daemon='ws://ide', rpcs=[]),
            'ws://far': self.app(daemon='ws://other', device='Far Phone'),
        }
        self.save()
        self.assertEqual(self.ask('hot_reload'), 'Hot reloaded the app. No runtime errors.')
        log = [json.loads(line) for line in (self.fake / 'calls.log').read_text().splitlines()]
        self.assertEqual([call for call in log if call[0] in ('dtd', 'hot_reload')], [['dtd', 'ws://ide'], ['hot_reload', 'ws://ours']])

    def test_reports_the_errors_the_app_logged_itself(self):
        lines = ['\u250c\u2500\u2500\u2500', '\u2502 [error] | 9:40 | Trips request failed', '\u2502 FormatException: bad date',
                 f'\u2502 #0 TripsRepository.load (package:app/{CARD[4:]}:31:5)', '\u2514\u2500\u2500\u2500', 'flutter: [info] Build']
        self.update(Stdout=[{'timestamp': 5, 'bytes': base64.b64encode('\n'.join(lines).encode()).decode()}])
        answer = self.ask('get_runtime_errors')
        self.assertIn('An uncaught error in async code shows only in the console', answer)
        self.assertIn(f'- [error] | 9:40 | Trips request failed FormatException: bad date ({CARD}:31:5)', answer)
        self.assertNotIn('Build', answer)

    def test_the_screen_lists_widgets_with_the_line_that_creates_them(self):
        def widget(name, path, line, *children, **more):
            file = (self.project / path).as_uri() if path else 'file:///sdk/packages/flutter/lib/src/widgets/basic.dart'
            return {'description': name, 'creationLocation': {'file': file, 'line': line, 'column': 1}, 'children': list(children), **more}

        text = widget('Text', None, 9, textPreview='Cairo trip')
        self.update(tree=widget('[root]', None, 1, widget('MaterialApp', 'lib/main.dart', 5, widget('TripsBody', SCREEN, 14,
                    widget('AppText-[<key>]', CARD, 22, text), widget('SizedBox', CARD, 23), widget('Icon', CARD, 24)))),
                    selected=widget('Icon', CARD, 24))
        self.assertEqual(self.ask('widget_inspector').splitlines(), [
            f'TripsBody {SCREEN}:14', f' AppText "Cairo trip" {CARD}:22', ' Icon :24', f'Selected in the inspector: Icon {CARD}:24'])
        self.assertEqual(self.ask('widget_inspector', {'find': 'cairo'}).splitlines()[0], f'AppText "Cairo trip" {CARD}:22')
        self.assertIn('Nothing on the current screen matches "Luxor"', self.ask('widget_inspector', {'find': 'Luxor'}))

    def test_package_source_shows_the_resolved_api(self):
        package = self.base / 'cache/parcel-2.1.0'
        (package / 'lib/src').mkdir(parents=True)
        (package / 'pubspec.yaml').write_text('name: parcel\nversion: 2.1.0\n')
        (package / 'lib/src/box.dart').write_text(
            "/// Holds {braces} and parcels.\nclass Box<T> extends Crate {\n  Box(this.size, {this.label = 'a;b{'});\n\n  final int size;\n  final String? label;\n  int _secret = 0;\n\n"
            '  /// Adds one.\n  ///\n  /// Throws when full.\n  @useResult\n  bool add(T item, {bool force = false}) {\n    return size > 0;\n  }\n\n'
            '  @override\n  String toString() => label!;\n}\n')
        self.write('.dart_tool/package_config.json', json.dumps({'packages': [{'name': 'parcel', 'rootUri': package.as_uri(), 'packageUri': 'lib/'}]}))
        answer = self.ask('package_source', {'package': 'parcel', 'find': 'Box'}).splitlines()
        self.assertTrue(answer[0].startswith('parcel 2.1.0, in '))
        self.assertEqual(answer[1:], ['lib/src/box.dart:2', 'Holds {braces} and parcels.', 'class Box<T> extends Crate {',
                                      "  Box(this.size, {this.label = 'a;b{'});", '  final int size;', '  final String? label;', '  int _secret = 0;',
                                      '  @useResult', '  bool add(T item, {bool force = false}) {', '    return size > 0;', '  }',
                                      '  @override', '  String toString() => label!;', '}'])
        source = (package / 'lib/src/box.dart').read_text()
        (package / 'lib/src/box.dart').write_text(source.replace('return size > 0;', 'return size > 0;\n' + '    print(size);\n' * 300))
        answer = self.ask('package_source', {'package': 'parcel', 'find': 'Box'}).splitlines()
        self.assertEqual(answer[1:], ['lib/src/box.dart:2', 'Holds {braces} and parcels.', 'class Box<T> extends Crate',
                                      "  Box(this.size, {this.label = 'a;b{'})", '  final int size', '  final String? label',
                                      '  @useResult bool add(T item, {bool force = false})'])
        member = self.ask('package_source', {'package': 'parcel', 'find': 'Box.add'})
        self.assertIn('/// Throws when full.', member)
        self.assertIn('return size > 0;', member)
        weight = self.ask('package_source', {'package': 'parcel', 'find': 'Box.weight'})
        self.assertTrue(weight.endswith('Box declares no weight itself. It may come from a supertype: lib/src/box.dart:2 class Box<T> extends Crate'))
        self.assertIn('lib/src/box.dart:11 /// Throws when full.', self.ask('package_source', {'package': 'parcel', 'find': 'Throws when'}))
        (package / 'lib/src/send.dart').write_text(
            "// Copyright.\n\n/// Sends a box.\nFuture<bool> send(Box box, {int tries = 3}) async {\n  if (tries == 0) return false;\n  return true;\n}\n\n"
            "final sent = send(Box(1));\nconst limit$ = {'a': 1};\n" + ''.join(f'  // {line}\n' for line in range(900)) + 'void long() {\n' + '  print(1);\n' * 900 + '}\n')
        function = 'lib/src/send.dart:3\n/// Sends a box.\nFuture<bool> send(Box box, {int tries = 3}) async {\n  if (tries == 0) return false;\n  return true;\n}'
        self.assertEqual(self.ask('package_source', {'package': 'parcel', 'find': 'send'}).split('\n', 1)[1], function)
        several = self.ask('package_source', {'package': 'parcel', 'find': 'send, limit$,Box.toString , Bag'})
        self.assertEqual(several.split('\n', 1)[1], f'{function}\n\nlib/src/send.dart:10\nconst limit$ = {{\'a\': 1}};\n\n'
                                                    'lib/src/box.dart:2\n@override\n  String toString() => label!;\n\nNothing in it contains "Bag".')
        long = self.ask('package_source', {'package': 'parcel', 'find': 'long'})
        self.assertLess(len(long), 6300)
        self.assertTrue(long.endswith('  print(1);\n…cut here. The rest is in that file.'))
        (package / 'lib/src/more.dart').write_text(''.join(f'void more{index}() {{\n' + '  print(1);\n' * 450 + '}\n' for index in range(4)))
        more = self.ask('package_source', {'package': 'parcel', 'find': 'more0, more1, more2, more3'})
        self.assertLess(len(more), 12300)
        self.assertTrue(more.endswith('}\n\nToo long to add here, so ask for these next: more2, more3.'))
        self.assertEqual(self.calls(), [])

    def test_package_source_before_pub_get_picks_the_version_the_project_asks_for(self):
        picks = {'^1.1.0': '1.10.0', '^0.3.0': '0.3.1', '">=1.0.0 <2.0.0"': '1.10.0', "'>1.9.0 <=2.0.0'": '2.0.0', '1.9.0 # pinned': '1.9.0',
                 '>=2.1.0-dev.1 <3.0.0': '2.1.0-dev.2', 'any': '2.0.0', '\n    hosted: https://example.invalid\n    version: ^0.4.0': '0.4.0'}
        asked = [*picks, '^3.0.0']
        for name in (*(f'crate{index}' for index in range(len(asked))), 'other'):
            for version in ('0.3.1', '0.4.0', '1.9.0', '1.10.0', '2.0.0', '2.1.0-dev.2'):
                copy = self.base / f'pub/hosted/pub.dev/{name}-{version}'
                (copy / 'lib').mkdir(parents=True)
                (copy / 'pubspec.yaml').write_text(f'name: {name}\nversion: {version}\n')
                (copy / 'lib/crate.dart').write_text('class Crate {}\n')
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  parcel:\n    path: ../parcel\n    other: 9.9.9\n'
                   + ''.join(f'  crate{index}: {constraint}\n' for index, constraint in enumerate(asked)) + 'flutter:\n  assets: []\n')

        def chosen(*names):
            calls = [{'method': 'tools/call', 'params': {'name': 'package_source', 'arguments': {'package': name, 'find': 'Crate'}}} for name in names]
            answers = self.talk(*calls, env={'PUB_CACHE': str(self.base / 'pub')})
            return [answer['content'][0]['text'].split(', in /')[0].split(' ', 1)[1] for answer in answers]

        self.assertEqual(chosen('crate0', 'other'), ['1.10.0 (the newest in the pub cache that ^1.1.0 allows; `flutter pub get` has not fetched it yet)',
                                                     '2.0.0 (the newest in the pub cache; not a dependency of this project yet)'])
        (self.project / '.dart_tool/package_config.json').unlink()
        *allowed, refused, other = chosen(*(f'crate{index}' for index in range(len(asked))), 'other')
        self.assertEqual([answer.split(' (the newest in the pub cache that ')[0] for answer in allowed], list(picks.values()))
        self.assertEqual(refused, '2.0.0 (the newest in the pub cache, which ^3.0.0 in pubspec.yaml does not allow; this project has not run `flutter pub get`)')
        self.assertEqual(other, '2.0.0 (the newest in the pub cache; this project has not run `flutter pub get`)')
        self.write('pubspec.lock', 'packages:\n' + ''.join(
            f'  {name}:\n    dependency: "direct main"\n    description:\n      name: {name}\n      url: "https://pub.dev"\n    source: hosted\n    version: "1.9.0"\n'
            for name in ('crate0', 'crate1', 'other')))
        locked = '1.9.0 (the version in pubspec.lock; this project has not run `flutter pub get`)'
        self.assertEqual(chosen('crate0', 'other'), [locked, locked])
        self.assertEqual(chosen('crate1')[0].split(' that ')[0], '0.3.1 (the newest in the pub cache')

    def test_pub_dev_results_become_one_line_each(self):
        found = {'packageName': 'parcel', 'latestVersion': '2.1.0', 'description': 'Sends boxes. ' * 40, 'homepage': 'https://example.invalid',
                 'scores': {'pubPoints': 150, 'maxPubPoints': 160, 'likes': 12, 'downloadCount': 900}, 'publisher': 'publisher:example.invalid'}
        self.state['pub'] = '\n'.join([json.dumps(found)] * 12)
        self.save()
        lines = self.ask('pub_dev_search', {'query': 'boxes'}).splitlines()
        self.assertEqual(len(lines), 9)
        self.assertIn('`package_source` shows how to use it', lines[-1])
        self.assertTrue(lines[0].startswith('parcel 2.1.0 (12 likes, 900 downloads, 150/160 points, example.invalid): Sends boxes.'))
        self.assertLess(len(lines[0]), 260)


class ReloadHookTests(RunningAppCase):
    def setUp(self):
        super().setUp()
        for command in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base']):
            subprocess.run([GIT, '-C', str(self.project), *command], check=True, capture_output=True)

    def finish_turn(self, again=False, env=None):
        result = subprocess.run([NODE, str(STOP_HOOK)], input=json.dumps({'cwd': str(self.project), 'stop_hook_active': again}),
                                text=True, capture_output=True, env={**self.env, **(env or {})}, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        return json.loads(result.stdout) if result.stdout.strip() else None

    def test_a_clean_change_reaches_the_app_without_a_word(self):
        (self.project / 'lib/gone.dart').symlink_to('moved.dart')
        self.write(SCREEN, 'changed\n')
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls(), ['format', 'analyze', 'daemons', 'dtd', 'hot_reload'])
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls(), ['format', 'analyze'])

    def test_a_new_runtime_error_comes_back_twice_at_most_and_an_old_one_only_when_it_returns(self):
        overflow = 'A RenderFlex overflowed by {} pixels on the right.'
        self.update(Extension=[self.error('An old error', CARD + ':1:1')])
        for count, told in enumerate((True, True, False)):
            with self.subTest(turn=count):
                self.write(SCREEN, f'changed {count}\n')
                self.update(next=[self.error(overflow.format(30 + count), SCREEN + ':5:6'), self.error('An old error', CARD + ':1:1', since=1)])
                output = self.finish_turn(again=count > 0)
                if told:
                    self.assertEqual(output['decision'], 'block')
                    self.assertIn(f'- {overflow.format(30 + count)} ({SCREEN}:5:6)', output['reason'])
                    self.assertIn('reports 1 runtime error(s)', output['reason'])
                    self.assertNotIn('An old error', output['reason'])
                else:
                    self.assertIsNone(output)
                self.assertEqual(self.calls('hot_reload'), ['hot_reload'])

    def test_code_with_analysis_errors_is_not_loaded(self):
        self.write(SCREEN, 'broken\n')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / SCREEN}|4|2|3|Undefined name 'trip'.\n"
        self.save()
        output = self.finish_turn()
        self.assertIn(f"{SCREEN}:4:2 error: Undefined name 'trip'.", output['reason'])
        self.assertEqual(self.calls('daemons', 'hot_reload'), [])
        self.update(hot_reload='refuse')
        self.assertIn('still has the old code, because the project does not compile', self.finish_turn(again=True)['reason'])

    def test_a_restart_is_told_to_the_user_and_not_to_the_agent(self):
        self.write('assets/translations/en.json', '{"a": "b"}\n')
        self.assertEqual(self.finish_turn(), {'systemMessage': 'Hot restarted the running app, because a hot reload does not apply this change.'})
        self.assertEqual(self.calls(), ['daemons', 'dtd', 'analyze', 'hot_restart'])

    def test_an_error_the_app_always_starts_with_is_not_news_after_a_restart(self):
        always = self.error('MissingPluginException(No implementation found)')
        broken = self.error('GetIt: Object/factory with type TripsCubit is not registered', SCREEN + ':7:8', since=1)
        later = self.error('Bad state: No element', CARD + ':3:3')
        later['timestamp'] = time.time() * 1000 + 60000
        again = {**later, 'timestamp': later['timestamp'] + 2}
        self.update(Extension=[always, later], next=[{**always, 'timestamp': again['timestamp'] - 1}, again, {**broken, 'timestamp': again['timestamp'] + 1}])
        self.write('lib/app_injection.dart', 'changed\n')
        reason = self.finish_turn()['reason']
        self.assertIn('TripsCubit is not registered', reason)
        self.assertNotIn('MissingPluginException', reason)

    def test_an_old_error_the_agent_saw_after_its_own_reload_is_not_repeated(self):
        def both():
            return [self.error('An old error', CARD + ':1:1'), self.error('A new error', SCREEN + ':2:2', since=1)]

        self.update(Extension=[self.error('An old error', CARD + ':1:1')])
        self.write(SCREEN, 'changed\n')
        self.update(next=both())
        answer = self.ask('hot_reload')
        self.assertIn('An old error', answer)
        self.assertIn('A new error', answer)
        self.write(SCREEN, 'changed again\n')
        self.update(next=both())
        reason = self.finish_turn()['reason']
        self.assertIn('A new error', reason)
        self.assertNotIn('An old error', reason)

    def test_silent_without_an_app_with_an_old_sdk_or_when_switched_off(self):
        self.write(SCREEN, 'changed\n')
        for switch in ('FLUTTER_KNOWLEDGE_HOT_RELOAD', 'FLUTTER_KNOWLEDGE_STOP_HOOK'):
            self.assertIsNone(self.finish_turn(env={switch: '0'}))
        self.assertEqual(self.calls('daemons', 'dtd', 'hot_reload'), [])
        for daemons in ('Usage: dart tooling-daemon [arguments]', []):
            with self.subTest(daemons=daemons):
                self.state['daemons'] = daemons
                self.save()
                self.write(SCREEN, f'changed {daemons}\n')
                self.assertIsNone(self.finish_turn())
                self.assertEqual(self.calls('daemons', 'dtd', 'hot_reload'), ['daemons'])


if __name__ == '__main__':
    unittest.main()

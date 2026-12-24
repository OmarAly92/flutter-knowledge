import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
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
import base64, json, os, sys, time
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
            libraries = {'package:flutter/src/widgets/editable_text.dart': 'libraries/text', **app.get('libraries', {})}
            return {'rootLib': {'uri': app['main']}, 'startTime': app['started'], 'extensionRPCs': app.get('rpcs', ['ext.flutter.reassemble', 'ext.dart.io.getHttpProfile']),
                    'libraries': [{'uri': uri, 'id': name} for uri, name in libraries.items()]}
        if method == 'lookupResolvedPackageUris':
            return {'uris': [app['main'], None]}
        if method == 'getStreamHistory':
            return {'history': app.get(given['stream'], [])}
        if method.endswith('getRootWidgetTree'):
            return {'result': app['tree']}
        if method == 'evaluate':
            return evaluate(app, given)
        if method == 'getObject':
            picture = {'elements': [{'kind': 'PlainInstance', 'id': 'objects/bytes'}]}
            drawn = base64.b64encode(app['screens'][0].encode()).decode() if 'screens' in app else ''
            return {'objects/picture': picture, 'objects/bytes': {'bytes': drawn}, 'libraries/dio': {'classes': [{'name': 'BaseOptions', 'id': 'classes/1'}, {'name': 'Dio', 'id': 'classes/2'}]}}[given['objectId']]
        if method == 'getInstances':
            assert given == {'objectId': 'classes/2', 'limit': 20, 'includeSubclasses': True, 'includeImplementers': True}
            return {'instances': [{'id': client} for client in app['clients']]}
        if method == 'ext.dart.io.httpEnableTimelineLogging':
            enabled = app.get('recording', False)
            app['recording'] = enabled or given.get('enabled') == 'true'
            return {'enabled': enabled}
        if method == 'ext.dart.io.getHttpProfile':
            return {'timestamp': 100, 'requests': app.get('requests', [])}
        if method == 'ext.dart.io.getHttpProfileRequest':
            return next(item for item in app['requests'] if item['id'] == given['id'])
        if method.endswith('trackRebuildDirtyWidgets'):
            log(method, given['enabled'])
            return {'enabled': given['enabled']}
        if method.endswith('widgetLocationIdMap'):
            return {'result': app['widgets']}
        return {'result': app.get('selected')}

    def evaluate(app, given):
        code = given['expression']
        assert given['disableBreakpoints'] is True
        answer = {'type': '@Instance', 'kind': 'String', 'valueAsString': ''}
        if given['targetId'] == 'libraries/adapter':
            return {'type': '@Instance', 'id': 'objects/offline'}
        if given['targetId'] == 'libraries/client':
            log('fake', given['scope'], '' if 'InterceptorsWrapper' in code else code)
            if 'InterceptorsWrapper' in code:
                return {'type': '@Instance', 'id': 'objects/state'}
            answer['valueAsString'] = json.dumps(app.get('told', [])) if "state['told']" in code else ''
            if "state['set']" in code and len(app['screens']) > 1:
                app['screens'].pop(0)
            return answer
        assert given['targetId'] == 'libraries/text'
        if 'toByteData' in code:
            return {'type': '@Instance', 'id': 'objects/picture'}
        if "return 'busy'" in code:
            answer['valueAsString'] = app['screens'][0]
        elif 'clearSnackBars' in code:
            shown = app.get('message', 'none') in app['screens'][0]
            answer['valueAsString'] = '' if shown else 'none'
            if shown:
                app['screens'].pop(0)
        elif 'popUntil' in code:
            answer['valueAsString'] = str(app.get('home', '') in app['screens'][0])
        elif 'getBoxesForSelection' in code:
            answer['valueAsString'] = app.get('point', '')
        else:
            log('step', code)
            answer['valueAsString'] = app.get('answers', {}).get(next((key for key in app.get('answers', {}) if key in code), ''), '')
            if len(app['screens']) > 1 and not answer['valueAsString']:
                app['screens'].pop(0)
            for stream in ('Extension', 'requests'):
                app[stream] = app.get(stream, []) + app.pop('after ' + stream, [])
        return answer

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
        answer = json.dumps(vm(app, given['method'], given.get('arguments', {})))
        save(state)
        return answer

    def reply(message, answer):
        sys.stdout.buffer.write((json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': answer}, ensure_ascii=False) + '\n').encode())
        sys.stdout.flush()

    def met(moment, message):
        state = load()
        text, times = state.get(moment, ['', 0])
        if times == 0 or text not in json.dumps(message):
            return False
        state[moment] = [text, times - 1]
        save(state)
        return times == 1

    mute, held = False, []
    for line in sys.stdin:
        message = json.loads(line)
        mute = mute or met('mute', message)
        if mute:
            continue
        if message.get('method') == 'initialize':
            time.sleep(load().get('slow start', 0))
            reply(message, {'protocolVersion': '2025-06-18', 'capabilities': {}})
        elif message.get('method') == 'ping':
            reply(message, {})
            if held and met('release', message):
                reply(*held.pop())
        elif message.get('method') == 'tools/call':
            params = message['params']
            answer = {'content': [{'type': 'text', 'text': call(params['name'], params['arguments'])}]}
            if met('hold', message):
                held.append((message, answer))
            else:
                reply(message, answer)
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
        self.clock = getattr(self, 'clock', time.time() * 1000) + 1
        stack = {'type': 'DiagnosticsStackTrace', 'description': 'When the exception was thrown, this was the stack:',
                 'children': [{'description': f'#{index} build (package:app/{path[4:]})'} for index, path in enumerate(frames)]}
        return {'extensionKind': 'Flutter.Error', 'timestamp': self.clock, 'extensionData': {
            'description': 'Exception caught by widgets library', 'errorsSinceReload': since,
            'properties': [{'type': 'ErrorSummary', 'description': summary}, *extra, stack]}}

    def printed(self, *lines):
        return {'timestamp': time.time() * 1000 + 1, 'bytes': base64.b64encode('\n'.join([*lines, '']).encode()).decode()}

    def talk(self, *messages, cwd=None, env=None):
        lines = [json.dumps({'jsonrpc': '2.0', 'id': index, **message}, ensure_ascii=False) for index, message in enumerate(messages)]
        process = subprocess.Popen([NODE, str(SERVER)], cwd=cwd or self.project, env={**self.env, **(env or {})}, encoding='utf-8',
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        answers = []
        limit = threading.Timer(60, process.kill)
        limit.start()
        try:
            for line in lines:
                process.stdin.write(line + '\n')
                process.stdin.flush()
                answers.append(json.loads(process.stdout.readline()))
            _, errors = process.communicate(timeout=20)
        finally:
            limit.cancel()
            process.kill()
        self.assertEqual((process.returncode, errors), (0, ''))
        self.assertEqual([answer['id'] for answer in answers], list(range(len(lines))))
        return [answer.get('result', answer.get('error')) for answer in answers]

    def ask(self, tool, args=None, **options):
        meta = options.pop('meta', None)
        params = {'name': tool, 'arguments': args or {}, **({'_meta': meta} if meta else {})}
        answer, = self.talk({'method': 'tools/call', 'params': params}, **options)
        return answer['content'][0]['text']


    def logged(self, kind):
        log = self.fake / 'calls.log'
        found = [json.loads(line) for line in log.read_text().splitlines()]
        log.unlink()
        return [call[1:] for call in found if call[0] == kind]

    def steps(self):
        return [code for code, in self.logged('step')]


def screen(*items, busy='', further=''):
    parts = [[busy, '400.0', '800.0', further]]
    for kind, text, *more in items:
        marks, x, y, place, value = [*more, *['', '10', '20', '', ''][len(more):]]
        parts.append([kind, text, marks, x, y, place, value])
    return '\x1e'.join('\x1f'.join(part) for part in parts)


def drawing(shown):
    return base64.b64encode(shown.encode()).decode()


def request(number, method, path, status, sent=None, received=None, **more):
    def body(value):
        return list(json.dumps(value).encode()) if value is not None else []

    start = number * 1000
    kind = {'content-type': ['application/json']}
    return {'id': str(number), 'method': method, 'uri': f'https://api.example.invalid{path}', 'startTime': start, 'endTime': start + 1,
            'request': {'headers': {**kind, 'authorization': ['Bearer header-secret']}}, 'requestBody': body(sent),
            'response': {'statusCode': status, 'endTime': start + 42000, 'headers': kind}, 'responseBody': body(received), **more}


class ServerTests(RunningAppCase):
    def test_offers_a_few_short_tools_and_none_outside_flutter(self):
        start, unknown, tools = self.talk({'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
                                          {'method': 'server/discover'}, {'method': 'tools/list'})
        self.assertEqual((start['protocolVersion'], start['capabilities']), ('2025-06-18', {'tools': {}}))
        self.assertEqual(unknown['code'], -32601)
        names = ['hot_reload', 'hot_restart', 'drive_app', 'get_runtime_errors', 'http_requests', 'widget_inspector', 'package_source', 'pub_dev_search']
        self.assertEqual([tool['name'] for tool in tools['tools']], names)
        self.assertTrue(all(tool['_meta'] == {'anthropic/alwaysLoad': True} for tool in tools['tools']))
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations']['readOnlyHint']], names[3:])
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations'].get('destructiveHint')], ['drive_app'])
        self.assertLess(len(json.dumps(tools)), 5400)
        plain = self.base / 'plain'
        plain.mkdir()
        self.assertEqual(self.talk({'method': 'tools/list'}, cwd=plain), [{'tools': []}])
        listed, = self.talk({'method': 'tools/list'}, cwd=plain, env={'CLAUDE_PROJECT_DIR': str(self.project / 'lib')})
        self.assertEqual(len(listed['tools']), 8)

    def test_says_when_no_app_runs_or_the_sdk_is_too_old(self):
        self.state['daemons'] = []
        self.save()
        for tool in ('hot_reload', 'get_runtime_errors', 'widget_inspector', 'drive_app', 'http_requests'):
            with self.subTest(tool=tool):
                self.assertIn('Do not start one yourself', self.ask(tool))
        self.state['daemons'] = 'Usage: dart tooling-daemon [arguments]'
        self.save()
        self.assertIn('needs the Dart SDK 3.13 or newer', self.ask('get_runtime_errors'))

    def test_codex_names_the_project_in_each_call(self):
        meta = {'x-codex-turn-metadata': {'workspaces': {str(self.project): {}}}}
        listed, = self.talk({'method': 'tools/list'}, cwd=PLUGIN)
        self.assertEqual(len(listed['tools']), 8)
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
        self.update(Stdout=[self.printed(*lines)])
        answer = self.ask('get_runtime_errors')
        self.assertIn('An uncaught error in async code shows only in the console', answer)
        self.assertIn(f'- [error] | 9:40 | Trips request failed FormatException: bad date ({CARD}:31:5)', answer)
        self.assertNotIn('Build', answer)

    def test_what_went_wrong_before_the_last_restart_is_over(self):
        before = time.time() * 1000 - 60000
        self.update(Extension=[{**self.error('An old error', SCREEN + ':3:4'), 'timestamp': before}],
                    Stdout=[{**self.printed('[error] An old request failed'), 'timestamp': before}, self.printed('[error] A new request failed')])
        answer = self.ask('get_runtime_errors')
        self.assertIn('No runtime errors since the last reload.', answer)
        self.assertIn('- [error] A new request failed', answer)
        self.assertNotIn('old', answer)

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

    def test_drives_the_app_by_the_texts_on_the_screen(self):
        form = screen(('text', 'New trip'), ('field', 'Name', 'focused'), ('field', 'Password', 'obscured', '10', '60', '', '7'),
                      ('text', 'Notify'), ('switch', 'Notify me', 'on'), ('text', 'Save', 'button,disabled', '40', '90'),
                      ('text', 'Old', '', '1', '1', 'covered'), ('text', 'Far', '', '1', '900', 'off'), further='down')
        saved = screen(('text', 'Saved trip'), ('icon', '', 'button', '7', '8'), ('read aloud', 'Close'))
        self.update(screens=[screen(('text', 'Trips'), ('text', 'Archive', 'button', '30', '40'), ('text', 'Archive', 'button', '30', '80')), form, form, saved])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Archive #2', 'enter name: Cairo $5 "x"', 'tap save']}).splitlines(), [
            'On the screen now:', '- "Saved trip"', '- icon at 7,8, button', 'No new runtime errors.'])
        tap, enter, save = self.steps()
        self.assertIn('position: Offset(30, 80)', tap)
        self.assertIn('"Cairo \\$5 \\"x\\""', enter)
        self.assertIn('position: Offset(40, 90)', save)
        self.update(screens=[form])
        self.assertEqual(self.ask('drive_app').splitlines(), [
            'On the screen now:', '- "New trip"', '- field "Name", empty, focused', '- field "Password", 7 hidden characters', '- "Notify"', '- switch "Notify me", on',
            '- "Save", button, disabled', '- Covered, clipped or not taking touches: "Old"', '- It scrolls further down.', 'No new runtime errors.'])
        self.update(screens=[screen(('text', 'Read the terms first'), ('text', 'Archive'), ('text', 'Archive'))], point='55,66')
        answer = self.ask('drive_app', {'steps': ['tap terms', 'tap Archive']})
        self.assertEqual(answer.splitlines()[:3], ['`tap terms` used "Read the terms first".', '2 things match `tap Archive`; it used the first. Add #2 for the next.',
                                                   'The screen looks the same as before the steps:'])
        self.assertIn('position: Offset(55, 66)', self.steps()[0])

    def test_a_step_that_fails_stops_the_rest_and_says_why(self):
        listed = screen(('text', 'Not saved'), ('field', 'Password', 'obscured'), ('field', 'Date', 'read-only'), further='down')
        self.update(screens=[listed], answers={'handlePopRoute': 'none', 'performAction': 'none'})
        reasons = {
            'tap Save': 'nothing on the screen has that text. The screen scrolls further down, so try `scroll to Save` before it. The step after it did not run.',
            'enter Password: x': 'this field hides what is typed, so it is for the user to fill in.', 'enter Date: x': 'this field is read-only. Tap it instead.',
            'back': 'there is no screen, sheet or dialog to go back from.', 'submit': 'no field has the focus.',
            'press Save': 'it is not a step this tool knows. The steps are `tap <text>`'}
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step, 'tap Not saved']}}} for step in reasons))
        for (step, why), answer in zip(reasons.items(), answers):
            with self.subTest(step=step):
                text = answer['content'][0]['text']
                self.assertTrue(text.startswith(f'Step 1, `{step}`: {why}'), text)
                self.assertIn('- "Not saved"', text)

    def test_driving_reports_the_errors_requests_rebuilds_and_a_picture(self):
        old = self.error('An old error', CARD + ':1:1')
        error = self.error('Null check operator used on a null value', SCREEN + ':8:9')
        rebuilt = {'extensionKind': 'Flutter.RebuiltWidgets', 'timestamp': error['timestamp'], 'extensionData': {'events': [1, 3, 2, 1, 9, 40]}}
        sent = request(1, 'POST', '/trips', 500)
        self.update(Extension=[old], **{'after Extension': [rebuilt, error], 'after requests': [sent]},
                    screens=[screen(('text', 'Send')), screen(('text', 'Failed'))],
                    widgets={(self.project / CARD).as_uri(): {'ids': [1, 2], 'lines': [22, 24], 'names': ['AppText', 'Icon']},
                             'file:///sdk/packages/flutter/lib/src/widgets/basic.dart': {'ids': [9], 'lines': [1], 'names': ['Row']}})
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Send'], 'rebuilds': True, 'picture': True}}})
        text, picture = answer['content']
        self.assertEqual(picture, {'type': 'image', 'data': drawing(screen(('text', 'Failed'))), 'mimeType': 'image/png'})
        self.assertEqual(text['text'].splitlines(), [
            'On the screen now:', '- "Failed"', 'It now reports:', f'- Null check operator used on a null value ({SCREEN}:8:9)', 'Requests sent meanwhile:',
            '- POST api.example.invalid/trips 500, 42 ms', 'Widgets rebuilt meanwhile:', f'- AppText, 3 times ({CARD}:22)', f'- Icon, 1 time ({CARD}:24)'])

    def with_dio(self, *screens, **values):
        libraries = {f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}
        self.update(**{'libraries': libraries, 'clients': ['objects/1', 'objects/2'], 'screens': list(screens), **values})

    def fakes(self):
        found = self.logged('fake')
        scopes = [scope for scope, _ in found]
        self.assertEqual(scopes, [{'client0': 'objects/1', 'client1': 'objects/2', 'offline': 'objects/offline'}] + [{'state': 'objects/state'}] * (len(found) - 1))
        *given, told, stopped = [code for _, code in found[1:]]
        self.assertIn("state['told']", told)
        self.assertIn("state['stop']()", stopped)
        calls = [json.loads('[' + code.split("state['set'](")[1].split('); return')[0].replace('\\$', '$') + ']') for code in given if "state['told']" not in code]
        return [(request, json.loads(fake or '{}')) for request, fake in calls]

    def test_one_step_shows_a_screen_in_every_state(self):
        home, loading, empty, failed, offline, loaded = [screen(*items) for items in (
            [('text', 'Home'), ('text', 'Open')], [('text', 'My trips'), ('progress indicator', '', '', '40', '74')], [('text', 'My trips'), ('text', 'No trips')],
            [('text', 'My trips'), ('text', 'Try later'), *[('text', f'Row {number}') for number in range(5)]],
            [('text', 'My trips'), ('text', 'No network'), *[('text', f'Row {number}') for number in range(5)]], [('text', 'My trips'), ('text', 'Cairo')])]
        uri = 'https://api.example.invalid/v1/trips'
        self.with_dio(home, home, loading, empty, empty, home, failed, failed, home, offline, offline, home, loaded, home='Home', told=[[number, 'GET', uri, number % 2] for number in range(4)])
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['states /trips: tap Open'], 'picture': True}}})
        texts, pictures = answer['content'][::2], answer['content'][1::2]
        self.assertEqual([picture['data'] for picture in pictures], [drawing(shown) for shown in (loading, empty, failed, offline, loaded)])
        self.assertEqual('\n'.join(text['text'] for text in texts).splitlines(), [
            '`/trips`, loading:', '- "My trips"', '- progress indicator at 40,74', '`/trips`, empty:', '- "My trips"', '- "No trips"',
            '`/trips`, failed with a 500:', '- "My trips"', '- "Try later"', *[f'- "Row {number}"' for number in range(5)],
            '`/trips`, offline, as before except:', '- new: "No network"', '- gone: "Try later"', '`/trips`, without a fake:', '- "My trips"', '- "Cairo"',
            'Answered with made-up replies, which show the UI and not what the server sends:', '- GET api.example.invalid/v1/trips: loading, its list emptied, 500 without a body, offline', 'No new runtime errors.'])
        self.assertEqual([(request, fake.get('kind'), fake.get('status')) for request, fake in self.fakes()],
                         [(' /trips', 'loading', None), (' /trips', 'empty', None), (' /trips', 'reply', 500), (' /trips', 'offline', None), (' /trips', None, None)])

    def test_the_way_to_a_screen_can_have_several_steps(self):
        kinds = {'handlePopRoute': 'back', 'attachRootWidget': 'reopen', 'PointerDownEvent': 'tap'}
        for way, taken in {'back then tap Go back': ['back', 'tap'], 'reopen; tap Home, then tap Go back': ['reopen', 'tap', 'tap']}.items():
            with self.subTest(way=way):
                self.with_dio(screen(('text', 'Home'), ('text', 'Go back')), told=[[number, 'GET', 'https://api.example.invalid/trips', 1] for number in range(4)])
                self.calls()
                self.ask('drive_app', {'steps': [f'states /trips: {way}']})
                self.assertEqual([next(kind for part, kind in kinds.items() if part in code) for code in self.steps()], taken * 4)

    def test_the_states_of_a_change_leave_out_the_empty_one_and_the_server(self):
        form, saving, failed, offline = [screen(('text', 'Save'), ('text', status)) for status in ('New trip', 'Saving', 'Try later', 'No network')]
        uri = 'https://api.example.invalid/trips'
        self.with_dio(form, form, saving, failed, form, offline, told=[[number, 'POST', uri, 0] for number in range(3)])
        self.assertEqual(self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines(), [
            '`POST /trips`, loading:', '- "Save"', '- "Saving"', '`POST /trips`, failed with a 500:', '- "Save"', '- "Try later"', '`POST /trips`, offline:', '- "Save"', '- "No network"',
            'Answered with made-up replies, which show the UI and not what the server sends:', '- POST api.example.invalid/trips: loading, 500 without a body, offline', 'No new runtime errors.'])
        self.assertEqual([fake['kind'] for _, fake in self.fakes()], ['loading', 'reply', 'offline'])

    def test_names_a_state_that_never_leaves_the_loading_one(self):
        form, saving, offline = [screen(('text', 'Save'), ('text', status)) for status in ('New trip', 'Saving', 'No network')]
        self.with_dio(form, form, saving, saving, saving, offline, told=[[number, 'POST', 'https://api.example.invalid/trips', 0] for number in range(3)])
        answer = self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines()
        self.assertEqual(answer[0], '`POST /trips`, failed with a 500: the screen still shows its loading state after 10 seconds.')
        self.assertIn('`POST /trips`, failed with a 500: the screen looks the same as before.', answer)

    def test_says_which_states_it_could_not_show_and_why(self):
        home, loading, details = [screen(('text', shown)) for shown in ('Home', 'One moment', 'Details')]
        form = 'write it as `states /trips: tap Trips`, with the step that makes the app send that request, or `reopen` for the first screen.'
        kept = 'the app sent no request that matches `/trips` after `tap Home`. It may keep what it loaded. Try `states /trips: reopen then tap Home`.'
        late = 'the app sent that request with a client it made later, or without `dio`, and no fake can answer that.'
        sent = [request(1, 'GET', '/trips', 200)]
        for step, why, after in (('states /trips', form, []), ('states /trips: ', form, []), ('states /trips: tap Home', kept, []), ('states /trips: tap Home', late, sent)):
            with self.subTest(step=step, why=why):
                self.with_dio(home, home='Home', requests=[], **{'after requests': after})
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[:3], [f'Step 1, `{step.strip()}`: {why}', 'On the screen now:', '- "Home"'])
        uri = 'https://api.example.invalid/trips/1'
        self.with_dio(home, home, loading, home='Home', requests=[], answers={'handlePopRoute': 'none'}, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 0]])
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips/1: tap Home']}).splitlines()[0],
                         'Step 1, `states /trips/1: tap Home`: it could not send the request again: nothing on the screen has that text. Try `states /trips/1: reopen then tap Home`.')
        self.calls()
        for told, why in (([0, 2, 3], 'The server did not answer `/trips/*`, so its empty state is not shown.'), ([0, 1, 2, 3], "The server's reply to `/trips/*` has no list, so it has no empty state.")):
            with self.subTest(told=told):
                self.with_dio(home, home, loading, details, home='', answers={}, told=[[number, 'GET', uri, 0] for number in told])
                answer = self.ask('drive_app', {'steps': ['states /trips/*: swipe down']}).splitlines()
                self.assertEqual(answer[0], why)
                self.assertFalse([line for line in answer if line.startswith('`/trips/*`, empty')])

    def test_answers_the_requests_of_the_app_until_the_next_fake(self):
        home, loading, empty, failed = [screen(('text', 'My trips'), *more) for more in (
            [('text', 'Open')], [('progress indicator', '', '', '40', '74')], [('text', 'No trips')], [('text', 'Try later')])]
        uri = 'https://api.example.invalid/v1/trips?page=1&token=query-secret'
        self.with_dio(home, home, loading, empty, empty, failed, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 2], [2, 'GET', uri, 0], [2, 'GET', uri, 0], [2, 'GET', uri, -1]])
        steps = ['fake /trips: loading', 'tap Open', 'fake /trips: Empty', 'fake /trips: 503 {"message": "Costs $5"}', 'tap My trips', 'fake POST /trips: 500']
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps, 'picture': True}}})
        texts, pictures = answer['content'][::2], answer['content'][1::2]
        self.assertEqual([picture['data'] for picture in pictures], [drawing(shown) for shown in (loading, empty, failed)])
        address = 'GET api.example.invalid/v1/trips?page=1&token=(hidden)'
        self.assertEqual('\n'.join(text['text'] for text in texts).splitlines(), [
            '`fake POST /trips: 500` answered nothing: no matching request followed it.',
            'After `fake /trips: loading`, `tap Open`:', '- "My trips"', '- progress indicator at 40,74',
            'After `fake /trips: Empty`:', '- "My trips"', '- "No trips"',
            'After `fake /trips: 503 {"message": "Costs $5"}`, `tap My trips`:', '- "My trips"', '- "Try later"',
            'After `fake POST /trips: 500`: the screen looks the same as before.',
            'Answered with made-up replies, which show the UI and not what the server sends:', f'- {address}: loading, its 2 lists emptied, 503 (2 times), left to the server after 5 answers',
            'No new runtime errors.'])
        (_, loading), (_, empty), (request, failed), (other, _) = self.fakes()
        self.assertEqual((loading['kind'], empty['kind'], request, other), ('loading', 'empty', ' /trips', 'POST /trips'))
        self.assertEqual({key: failed[key] for key in ('kind', 'status', 'reason', 'type', 'body')}, {
            'kind': 'reply', 'status': 503, 'reason': 'Service Unavailable', 'type': 'application/json', 'body': '{"message": "Costs $5"}'})

    def test_a_fake_clears_the_message_of_an_earlier_reply(self):
        home, old, new = [screen(('text', 'My trips'), *more) for more in ((), [('text', 'Down')], [('text', 'Full')])]
        self.with_dio(old, old, home, new, message='Down')
        answer = self.ask('drive_app', {'steps': ['fake POST /trips: 422 {"message": "Full"}', 'tap My trips']})
        self.assertIn('On the screen now:\n- "My trips"\n- "Full"\n', answer)

    def test_a_fake_names_a_request_by_method_path_and_query(self):
        targets = {
            '/trips': (['/trips', '/v1/trips/', '/trips/1/trips'], ['/trips/1', '/mytrips']),
            'https://api.example.invalid/v1/trips/:id/book': (['/v1/trips/7/book'], ['/v1/trips/book', '/v1/trips/7/8/book', '/trips/7/book']),
            'trips/{id}': (['/trips/7'], ['/trips']), '/trips/*/a.b': (['/x/trips/7/a.b'], ['/trips/7/a-b']), '/': (['/', '/trips/'], ['/trips']),
        }
        self.with_dio(screen(('text', 'My trips')))
        self.ask('drive_app', {'steps': [f'fake {target}: 204' for target in targets] + ['FAKE post /trips?page=2&sort=a%20b: 422 Not now', 'fake /trips: [1]']})
        *found, (request, posted), (_, listed) = self.fakes()
        for (target, (right, wrong)), (_, fake) in zip(targets.items(), found):
            with self.subTest(target=target):
                self.assertEqual([path for path in right + wrong if re.search(fake['path'], path)], right)
                self.assertEqual((fake['method'], fake['query'], fake['status'], fake['body']), ('', {}, 204, ''))
        self.assertEqual((request, posted['method'], posted['query']), ('POST /trips?page=2&sort=a%20b', 'POST', {'page': '2', 'sort': 'a b'}))
        self.assertEqual((posted['status'], posted['type'], posted['body']), (422, 'text/plain', 'Not now'))
        self.assertEqual((listed['status'], listed['type'], listed['body']), (200, 'application/json', '[1]'))

    def test_a_fake_that_cannot_be_used_says_why_and_leaves_nothing_behind(self):
        shown = screen(('text', 'My trips'))
        form = 'write it as `fake /trips: <reply>`, with `loading`, `empty`, `offline`, a status such as `500`'
        reasons = {'fake /trips': form, 'fake /trips:': form, 'fake /trips: 5000': form, 'fake /trips: broken': form, 'fake /trips: 500 {"message"': 'its body is not valid JSON: '}
        self.with_dio(shown)
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step, 'tap My trips']}}} for step in reasons))
        for (step, why), answer in zip(reasons.items(), answers):
            with self.subTest(step=step):
                text = answer['content'][0]['text']
                self.assertTrue(text.startswith(f'Step 1, `{step}`: {why}'), text)
                self.assertIn(' The step after it did not run.\nOn the screen now:\n- "My trips"', text)
        self.assertEqual(self.calls('fake', 'step'), [])
        self.with_dio(shown, clients=[])
        self.assertIn('the app has made no `dio` client yet. Open a screen that sends a request first.', self.ask('drive_app', {'steps': ['fake /trips: 500']}))
        self.with_dio(shown, libraries={})
        self.assertIn('only requests sent with `dio` can be answered this way, and this app does not use it.', self.ask('drive_app', {'steps': ['fake /trips: 500']}))
        self.with_dio(shown, answers={'handlePopRoute': 'none'})
        self.calls()
        answer = self.ask('drive_app', {'steps': ['fake /trips: loading', 'back']})
        self.assertEqual(answer.splitlines(), ['Step 2, `back`: there is no screen, sheet or dialog to go back from.', 'On the screen now:', '- "My trips"', 'No new runtime errors.'])
        self.assertEqual(len(self.fakes()), 1)

    def test_a_line_separator_in_a_text_does_not_cut_a_message(self):
        self.update(screens=[screen(('text', 'Main gate\u2028Door 4')), screen(('text', 'Done'))])
        answer = self.ask('drive_app', {'steps': ['tap Main gate\u2028Door 4']})
        self.assertIn('- "Done"', answer)

    def module(self, code):
        lines = '''
            const [{ DartServer }, { LiveApp }, { AppFakes }] = await Promise.all(['dart-server', 'live-app', 'app-fakes'].map((name) => import(`${process.argv[1]}/${name}.mjs`)));
            const failure = ({ message }) => message;
        ''' + code
        done = subprocess.run([NODE, '--input-type=module', '-e', lines, SERVER.parent.as_uri()], cwd=self.project, env=self.env, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.stderr, '')
        return done.stdout.splitlines()

    def test_finds_the_app_again_when_the_dart_server_stops_answering(self):
        self.state['mute'] = ['connect', 2]
        self.save()
        self.assertEqual(self.module('''
            const live = new LiveApp(process.cwd(), { patience: 100 });
            for (const count of [1, 2, 3]) console.log(count, (await live.find()).map(({ device }) => device).join());
            live.close();
        '''), ['1 Test Phone', '2 Test Phone', '3 Test Phone'])
        self.assertEqual(self.calls('dtd'), ['dtd'] * 3)

    def test_waits_for_a_slow_answer_while_the_dart_server_is_alive(self):
        self.state.update(hold=['connect', 1], release=['ping', 3])
        self.save()
        self.assertEqual(self.module('''
            const live = new LiveApp(process.cwd(), { patience: 100 });
            console.log((await live.find()).length);
            live.close();
        '''), ['1'])
        self.assertEqual(self.calls('dtd'), ['dtd'])

    def test_says_when_the_app_itself_does_not_answer(self):
        self.state['hold'] = ['getVM', 1]
        self.save()
        self.assertEqual(self.module('''
            const live = new LiveApp(process.cwd(), { find: 300 });
            console.log(await live.find().catch(failure));
            console.log((await live.find()).length);
            live.close();
        '''), ['the app on Test Phone does not answer. It may be in the background or on a locked device, so ask the user to open it.', '1'])

    def test_a_call_without_an_answer_leaves_a_live_dart_server_running(self):
        self.state['hold'] = ['connect', 1]
        self.save()
        self.assertEqual(self.module('''
            const server = new DartServer(process.cwd(), { patience: 100 });
            console.log(await server.call('dtd', { command: 'connect', uri: 'ws://daemon' }, 500).catch(failure), server.closed);
            server.close();
        '''), ['the Dart MCP server did not answer in 0.5 seconds false'])

    def test_a_slow_first_start_goes_on_after_a_call_gave_up(self):
        self.state['slow start'] = 1
        self.save()
        self.assertEqual(self.module('''
            const server = new DartServer(process.cwd(), { limit: 200 });
            const connect = () => server.call('dtd', { command: 'connect', uri: 'ws://daemon' }).then((lines) => lines[0].split('.')[0], failure);
            console.log(await connect());
            await new Promise((done) => setTimeout(done, 1500));
            console.log(await connect());
            server.close();
        '''), ['the Dart MCP server is still starting, which takes longer the first time. Call again in a minute', 'Connection succeeded to ws://daemon'])

    def test_takes_made_up_replies_out_of_the_app_after_a_lost_connection(self):
        self.update(libraries={'package:dio/src/dio.dart': 'libraries/dio', 'package:dio/src/dio_mixin.dart': 'libraries/client', 'package:dio/src/adapters/io_adapter.dart': 'libraries/adapter'}, clients=['objects/dio'])
        self.state['mute'] = ['nothing comes back', 1]
        self.save()
        self.assertEqual(self.module('''
            const live = new LiveApp(process.cwd(), { patience: 100 });
            const [app] = await live.find();
            const fakes = new AppFakes(live, app);
            await fakes.start();
            console.log(await live.evaluate(app, 'nothing comes back').catch(failure));
            await fakes.stop();
            live.close();
        '''), ['the Dart MCP server stopped answering. The next call starts it again'])
        self.assertIn("state['stop']()", self.logged('fake')[-1][1])

    def test_drives_one_app_when_it_runs_on_several_devices(self):
        self.state['apps']['ws://tablet'] = self.app(device='Big Tablet', screens=[screen(('text', 'Two panes'))])
        self.state['apps']['ws://app']['screens'] = [screen(('text', 'One pane'))]
        self.save()
        answer = self.ask('drive_app')
        self.assertIn('This is Test Phone. The app runs on Test Phone, Big Tablet: pass `device` for another.', answer)
        self.assertIn('- "One pane"', answer)
        self.assertEqual(self.ask('drive_app', {'device': 'tablet'}).splitlines()[1], '- "Two panes"')
        self.assertEqual(self.ask('drive_app', {'device': 'watch'}), 'The app does not run on "watch". It runs on Test Phone, Big Tablet.')

    def test_requests_show_their_bodies_and_no_secrets(self):
        self.assertIn('from now on. Repeat what sends the request', self.ask('http_requests'))
        self.assertIn('has sent no request since', self.ask('http_requests'))
        trips = [{'id': number, 'note': None if number else 'x', 'cardNumber': '4111'} for number in range(4)]
        self.update(requests=[
            request(1, 'GET', '/trips?page=1&api_key=query-secret', 200, received={'data': trips}),
            request(2, 'POST', '/login', 422, sent={'phone': '0100', 'password': 'body-secret'}, received={'message': 'Wrong phone', 'accessToken': 'answer-secret'}),
            request(3, 'GET', '/slow', None, response={}), request(4, 'GET', '/lost', None, response={}, request={'error': 'Connection refused'})])
        lines = self.ask('http_requests').splitlines()
        self.assertEqual(lines, ['- GET api.example.invalid/trips?page=1&api_key=(hidden) 200, 42 ms', '- POST api.example.invalid/login 422, 42 ms',
                                 '- GET api.example.invalid/slow no answer yet', '- GET api.example.invalid/lost failed: Connection refused', 'Pass `find` for the bodies.'])
        self.assertEqual(self.ask('http_requests', {'find': '422'}).splitlines(), [
            'POST api.example.invalid/login 422, 42 ms', 'Sent: {"phone":"0100","password":"(hidden, 11 characters)"}',
            'Received: {"message":"Wrong phone","accessToken":"(hidden, 13 characters)"}'])
        listed = self.ask('http_requests', {'find': '/trips'})
        self.assertIn('…2 more. Null or missing in some of the 4: note', listed)
        self.assertNotIn('4111', listed)
        self.assertIn('No recorded request matches "/users". The recorded ones are:', self.ask('http_requests', {'find': '/users'}))
        self.update(rpcs=['ext.flutter.reassemble'], screens=[screen(('text', 'Trips'))])
        self.assertIn('cannot be recorded', self.ask('http_requests'))
        self.assertIn('- "Trips"', self.ask('drive_app'))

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
        self.assertEqual(answer[0], f'parcel 2.1.0, in {package}')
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
                                                    'lib/src/box.dart:318\n@override\n  String toString() => label!;\n\nNothing in it contains "Bag".')
        long = self.ask('package_source', {'package': 'parcel', 'find': 'long'})
        self.assertLess(len(long), 6300)
        *shown, last = long.split('\n')[1:]
        following = 911 + len(shown) - 1
        self.assertEqual((shown[0], shown[-1], last), ('lib/src/send.dart:911', '  print(1);', f'…cut here. Go on with lib/src/send.dart:{following}.'))
        after = self.ask('package_source', {'package': 'parcel', 'find': f'lib/src/send.dart:{following}'})
        self.assertEqual(after.split('\n')[1:3], [f'lib/src/send.dart:{following}-1812', '  print(1);'])
        self.assertTrue(after.rstrip().endswith('}'))
        (package / 'lib/src/more.dart').write_text(''.join(f'void more{index}() {{\n' + '  print(1);\n' * 450 + '}\n' for index in range(4)))
        more = self.ask('package_source', {'package': 'parcel', 'find': 'more0, more1, more2, more3'})
        self.assertLess(len(more), 12300)
        self.assertTrue(more.endswith('}\n\nToo long to add here, so ask for these next: more2, more3.'))
        self.assertEqual(self.calls(), [])

    def cached(self, name, version, needs='sdk: ^3.0.0', **files):
        copy = self.base / f'pub/hosted/pub.dev/{name}-{version}'
        (copy / 'lib').mkdir(parents=True)
        (copy / 'pubspec.yaml').write_text(f'name: {name}\ndescription: >-\n  Sends boxes\n  anywhere.\nversion: {version}\n\nenvironment:\n  {needs}\n\ndependencies:\n  sdk: any\n')
        for path, source in files.items():
            file = copy / path.replace('__', '/').replace('_md', '.md').replace('_dart', '.dart')
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(source)
        return copy

    def test_package_source_without_find_tells_what_a_package_is(self):
        self.cached('parcel', '1.9.0')
        self.cached('parcel', '2.0.0')
        self.cached('parcel', '3.0.0-dev.1', needs='sdk: ^3.20.0\n  flutter: ">=3.60.0"')
        package = self.cached(
            'parcel', '2.1.0', lib__parcel_dart="library;\nexport 'src/box.dart' hide Size;\nexport 'src/send.dart' show Sending, Done, send;\n",
            lib__src__box_dart="part 'lid.dart';\n/// class Fake {}\nsealed class Box {}\nclass _Hidden {}\nenum Size { small }\n",
            lib__src__lid_dart="part of 'box.dart';\nmixin Lid {}\n", lib__src__inner_dart="export '../parcel.dart';\nclass Inner {}\n",
            lib__src__send_dart='export "../parcel.dart" show Lid;\nextension Sending on Box {}\ntypedef Done = void Function();\nFuture<bool> send(Box box) async => true;\nconst tries = 3;\n',
            CHANGELOG_md='# Changelog\n\n## 2.1.0\n\n- Adds `send`.\n\n## 2.0.0\n\n- Old news.\n', README_md='Wrap the app in `Post`.\n',
            example__lib__main_dart='void main() => send(Box());\n')
        self.write('.dart_tool/package_config.json', json.dumps({
            'generatorVersion': '3.14.0', 'flutterVersion': '3.50.0',
            'packages': [{'name': 'parcel', 'rootUri': package.as_uri(), 'packageUri': 'lib/'}]}))
        env = {'PUB_CACHE': str(self.base / 'pub')}
        self.assertEqual(self.ask('package_source', {'package': 'parcel'}, env=env).splitlines(), [
            'parcel 2.1.0', 'Sends boxes anywhere.', 'Needs Dart ^3.0.0. This project has Dart 3.14.0, Flutter 3.50.0.',
            'Also in the pub cache: 3.0.0-dev.1 (needs Dart ^3.20.0, Flutter >=3.60.0); 2.0.0, 1.9.0 (same needs).',
            'Declares Box, Lid, Sending, Done, send.', 'Newest changes: 2.1.0 - Adds `send`.',
            '`find` also reads a file, such as README.md, CHANGELOG.md, example/lib/main.dart or lib/parcel.dart.'])
        readme = self.ask('package_source', {'package': 'parcel', 'find': 'README.md, lib/src/lid.dart:2-2, Size'}, env=env)
        self.assertEqual(readme, "parcel 2.1.0\nREADME.md\nWrap the app in `Post`.\n\nlib/src/lid.dart:2-2\nmixin Lid {}\n\nlib/src/box.dart:5\nenum Size { small }")
        self.assertEqual(self.ask('package_source', {'package': 'parcel', 'find': 'send.dart'}, env=env).splitlines()[1], 'lib/src/send.dart')
        self.assertIn('It has no file lib/src/none.dart. Its files under lib/ are lib/parcel.dart', self.ask('package_source', {'package': 'parcel', 'find': 'lib/src/none.dart'}, env=env))
        self.assertIn('It has no file ../parcel-2.0.0/pubspec.yaml.', self.ask('package_source', {'package': 'parcel', 'find': '../parcel-2.0.0/pubspec.yaml'}, env=env))
        self.assertEqual(self.ask('package_source', {'package': 'parcel', 'find': 'the app in'}, env=env).splitlines()[1:], ['README.md:1 Wrap the app in `Post`.'])
        self.assertEqual(self.ask('package_source', {'package': 'parcel', 'find': 'Old news'}, env=env).splitlines()[1:], ['CHANGELOG.md:9 - Old news.'])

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
            return [answer['content'][0]['text'].split('\n')[0].split(' ', 1)[1] for answer in answers]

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

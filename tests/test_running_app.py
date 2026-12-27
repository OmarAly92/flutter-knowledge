import base64
import hashlib
import http.server
import json
import os
import re
import shutil
import signal
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SERVER = PLUGIN / 'mcp/server.mjs'
STOP_HOOK = PLUGIN / 'hooks/dart-stop-check.mjs'
STATE_HOOK = PLUGIN / 'hooks/app-state.mjs'
NODE = shutil.which('node')
GIT = shutil.which('git')

FAKE_DART = r'''#!/usr/bin/env python3
import base64, json, os, sys, time
from pathlib import Path
folder = os.environ['FK_FAKE']

def load():
    with open(os.path.join(folder, 'state.json')) as file:
        return json.load(file)

def save(state):
    path = os.path.join(folder, 'state.json')
    with open(f'{path}.{os.getpid()}', 'w') as file:
        json.dump(state, file)
    os.replace(file.name, path)

def log(*call):
    with open(os.path.join(folder, 'calls.log'), 'a') as file:
        file.write(json.dumps(call) + '\n')

args = sys.argv[1:]
if args[:1] == ['tooling-daemon']:
    log('daemons')
    print(load()['daemons'] if isinstance(load()['daemons'], str) else json.dumps(load()['daemons']))
elif args[:1] == ['analyze']:
    log(*args, os.getpid())
    time.sleep(load().get('slow analysis', 0))
    sys.stdout.write(load().get('analyze', ''))
elif args[:3] == ['pub', 'cache', 'add']:
    log(' '.join(args))
    copy = Path(os.environ['PUB_CACHE']) / f'hosted/pub.dev/{args[3]}-{args[5]}'
    (copy / 'lib').mkdir(parents=True)
    (copy / 'pubspec.yaml').write_text(f'name: {args[3]}\nversion: {args[5]}\nenvironment:\n  sdk: ^3.9.0\n\ndependencies:\n  flutter:\n    sdk: flutter\n  meta: ^1.9.0\n  boxes:\n    path: ../boxes\n\ndev_dependencies:\n  test: any\n')
    (copy / f'lib/{args[3]}.dart').write_text('class Stars {}\nenum const Size { small }\n')
elif args != ['mcp-server']:
    log(*args)
else:
    def vm(app, method, given):
        if method == 'getVM':
            return {'isolates': [{'id': 'isolates/1'}]}
        if method == 'getIsolate':
            widgets = {f'package:flutter/src/widgets/{name}.dart': f'libraries/{key}' for name, key in (('editable_text', 'text'), ('media_query', 'media'), ('app', 'app'))}
            libraries = {**widgets, **app.get('libraries', {})}
            return {'rootLib': {'uri': app['main']}, 'startTime': app['started'], 'extensionRPCs': app.get('rpcs', ['ext.flutter.reassemble', 'ext.dart.io.getHttpProfile']),
                    'libraries': [{'uri': uri, 'id': name} for uri, name in libraries.items()]}
        if method == 'lookupResolvedPackageUris':
            return {'uris': [app['main'], None]}
        if method == 'getStreamHistory':
            app['log reads'] = app.get('log reads', 0) + (given['stream'] == 'Extension')
            return {'history': app.get(given['stream'], [])}
        if method.endswith('getRootWidgetTree'):
            return {'result': app['tree']}
        if method == 'evaluate':
            app['looks sent'] = app.get('looks sent', 0) + ("return 'busy'" in given['expression'])
            if not given['expression'].startswith('() => '):
                return evaluate(app, given)
            app['kept'] = [*app.get('kept', []), {**given, 'expression': given['expression'][6:]}]
            return {'type': '@Instance', 'kind': 'Closure', 'id': f"closures/{len(app['kept']) - 1}"}
        if method == 'invoke':
            assert (given['selector'], given['argumentIds'], given['disableBreakpoints']) == ('call', [], True)
            return evaluate(app, app['kept'][int(given['targetId'].split('/')[1])])
        if method == 'getObject':
            picture = {'elements': [{'kind': 'PlainInstance', 'id': 'objects/bytes'}]}
            drawn = app.get('png') or (base64.b64encode(app['screens'][0].encode()).decode() if 'screens' in app else '')
            assets = {'elements': [{'kind': 'String', 'valueAsString': '\n'.join(app.get('manifest', app.get('bundle', [])))}]}
            texts = {'elements': [{'kind': 'String', 'valueAsString': app.get('texts', 'shown')}]}
            return {'objects/assets': assets, 'objects/texts': texts, 'objects/picture': picture, 'objects/bytes': {'bytes': drawn}, 'libraries/dio': {'classes': [{'name': 'BaseOptions', 'id': 'classes/1'}, {'name': 'Dio', 'id': 'classes/2'}]}}[given['objectId']]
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
        if '.get<dynamic>(' in code:
            log('send', given['targetId'], given['scope'], code.split('const path = ')[1].split(';')[0])
            app['requests'] = app.get('requests', []) + app.pop('after send', [])
            return {'type': '@Instance', 'id': 'objects/sending'}
        if given.get('scope') == {'state': 'objects/sending'}:
            return {**answer, 'valueAsString': app.get('sending', 'answered')}
        if given['targetId'] == 'libraries/adapter':
            return {'type': '@Instance', 'id': 'objects/offline'}
        if given['targetId'] == 'libraries/locator':
            assert code == 'GetIt.instance'
            return {'type': '@Instance', 'id': 'objects/locator'}
        if given['targetId'] == 'libraries/dio':
            assert given['scope'] == {'getIt': 'objects/locator'}
            return {'type': '@Instance', **app['registered']}
        if given['targetId'] == 'libraries/client':
            log('fake', given['scope'], '' if 'InterceptorsWrapper' in code else code)
            if 'InterceptorsWrapper' in code:
                return {'type': '@Instance', 'id': 'objects/state'}
            answer['valueAsString'] = json.dumps(app.get('told', [])) if "state['told']" in code else ''
            if "state['set']" in code and len(app['screens']) > 1:
                app['screens'].pop(0)
            return answer
        if given['targetId'] == 'libraries/media':
            log('text size', code.split('TextScaler.linear(')[1].split(')')[0])
            return {'type': '@Instance', 'id': 'objects/media'}
        if '_EasyLocalizationState' in code and 'supportedLocales' not in code:
            log('new texts')
            return {'type': '@Instance', 'id': 'objects/texts'}
        if 'supportedLocales' in code:
            log('fit', given['targetId'], '_locale = locale' in code)
            return {'type': '@Instance', 'id': 'objects/languages'}
        assert given['targetId'] == 'libraries/text'
        if 'AssetManifest' in code:
            return {'type': '@Instance', 'id': 'objects/assets'}
        if 'timeDilation' in code:
            log('speed', 'faster')
            return {'type': '@Instance', 'id': 'objects/speed'}
        if given.get('scope') == {'state': 'objects/speed'}:
            log('speed', 'own')
            return answer
        if 'BannerPainter' in code:
            log('banner', 'hidden')
            return {'type': '@Instance', 'id': 'objects/banner'}
        if given.get('scope') == {'state': 'objects/banner'}:
            log('banner', 'shown')
            return answer
        if 'getBoxesForSelection' in code and 'RenderEditable' in code:
            log('texts', code.split('double)>[')[1].split(']) {')[0])
            answer['valueAsString'] = '\x1e'.join('\x1f'.join(map(str, line)) for line in app['measured'])
            return answer
        if 'toByteData' in code:
            return {'type': '@Instance', 'id': 'objects/picture'}
        fits = next((name for part, name in (('ViewConfiguration', 'small'), ('Timer.run(state)', 'larger'), (' state();', 'own size'), ("state['speak'](0)", 'speak'), ("state['stop']()", 'own language')) if part in code), None)
        if fits:
            assert given['scope'] == {'small': {'media': 'objects/media'}, 'larger': {'state': 'objects/media'}, 'own size': {'state': 'objects/small'}}.get(fits, {'state': 'objects/languages'})
            log('fit', fits)
            app['screens'].pop(0)
            return {'type': '@Instance', 'id': 'objects/small'} if fits == 'small' else answer
        if "state['names']" in code or "state['busy']" in code:
            answer['valueAsString'] = app.get('languages', '') if 'names' in code else 'false'
            return answer
        if "return 'busy'" in code:
            head, *items = app['screens'][0].split('\x1e')
            now = [str(event['timestamp']) for event in app.get('Extension', [])[-1:]]
            answer['valueAsString'] = '\x1e'.join(['\x1f'.join([head, *now]), *items])
            if app['screens'][0] == 'gone':
                return {'type': '@Error', 'message': 'the app went away'}
        elif 'clearSnackBars' in code:
            shown = app.get('message', 'none') in app['screens'][0]
            answer['valueAsString'] = '' if shown else 'none'
            if shown:
                app['screens'].pop(0)
        elif 'popUntil' in code:
            answer['valueAsString'] = str(app.get('home', '') in app['screens'][0])
        elif 'debugDidSendFirstFrameEvent' in code:
            answer['valueAsString'] = app.get('first frame', 'true')
        elif 'round()},${at.dy' in code:
            answer['valueAsString'] = app.get('point', '')
        else:
            log('step', code)
            answer['valueAsString'] = app.get('answers', {}).get(next((key for key in app.get('answers', {}) if key in code), ''), '')
            if len(app['screens']) > 1 and not answer['valueAsString']:
                app['screens'].pop(0)
            for stream in ('Extension', 'requests'):
                app[stream] = app.get(stream, []) + app.pop('after ' + stream, [])
        return answer

    def loses_assets(app, refused):
        root = Path(app['main'].removeprefix('file://')).parent.parent
        now = {str(path.relative_to(root)): path.stat().st_mtime for path in (root / 'assets').rglob('*') if path.is_file()}
        now['pubspec.yaml'] = (root / 'pubspec.yaml').read_text()
        before, app['bundle'] = app['bundle'], now
        app.setdefault('manifest', before)
        if refused or any(file not in now for file in before if not file.startswith('packages/')):
            return True
        app['manifest'] = now
        app['sent'] = [*app.get('sent', []), *(file for file in now if before.get(file) != now[file])]
        return False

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
            time.sleep(0.002)
            refused = app.get(name) == 'refuse'
            if 'bundle' in app and loses_assets(app, refused) or refused:
                save(state)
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

FAKE_TOOLS = r'''#!/usr/bin/env python3
import json, os, shutil, signal, sys, time
from pathlib import Path
folder = Path(os.environ['FK_FAKE'])

def load():
    return json.loads((folder / 'state.json').read_text())

def save(state):
    next_state = folder / f'state.json.{os.getpid()}'
    next_state.write_text(json.dumps(state))
    next_state.replace(folder / 'state.json')

def log(*call):
    with open(folder / 'calls.log', 'a') as file:
        file.write(json.dumps(call) + '\n')

def event(name, **params):
    print(json.dumps([{'event': name, 'params': {'appId': 'app-1', **params}}]), flush=True)

def leave(how):
    save({**load(), 'daemons': [], 'apps': {}})
    log(how)
    os._exit(0)

tool, args = Path(sys.argv[0]).name, sys.argv[1:]
state = load()
if tool == 'ps':
    print(state.get('processes', ''))
    for key, item in state.get('simulators', {}).items():
        if item['state'] == 'Booted':
            print(f"{item.get('boot', 7)} launchd_sim /Devices/{key}/data/var/run/launchd_bootstrap.plist")
elif tool == 'xcrun':
    simulators, (_, action, *names) = state.get('simulators', {}), args
    if action == 'list':
        devices = [{'udid': key, 'name': item['name'], 'state': item['state'], 'dataPath': str(folder / key),
                    'deviceTypeIdentifier': 'SimDeviceType.' + item.get('type', 'iPhone-17')} for key, item in simulators.items()]
        print(json.dumps({'devices': {'iOS-27': devices}}))
    elif action == 'spawn':
        print('\n'.join(f'12\t0\tUIKitApplication:{app}[1a2b][rb-legacy]' for app in simulators[names[0]].get('apps', [])))
    else:
        log(action, *names)
        if action in ('boot', 'shutdown'):
            simulators[names[0]].update(state='Booted' if action == 'boot' else 'Shutdown', boot=os.getpid())
            save(state)
elif args[:1] == ['devices']:
    log(*args)
    print('A notice of Flutter\n' + json.dumps(state.get('devices', [])))
else:
    device = args[args.index('-d') + 1]
    run, last = state.get('run', {}), '--use-application-binary' in args
    log('run', os.getpid(), *(['last build'] if last else []), *args[args.index('-d') + 1:])
    signal.signal(signal.SIGTERM, lambda *_: leave('killed'))
    if run.get('resolves'):
        Path('pubspec.lock').write_text('resolved')
    event('app.start', deviceId=device)
    event('app.progress', message='Running Xcode build...')
    time.sleep(run.get('takes', 0))
    for path in run.get('writes', []):
        Path(path).write_text('built')
    print('\n'.join(run.get('says', [])), flush=True)
    if run.get('fails') or (last and run.get('last build fails')):
        event('app.stop')
        if run.get('fails'):
            log('failed')
        sys.exit(1)
    if not last:
        bundle = Path('build/ios/iphonesimulator/Runner.app')
        shutil.copytree('assets', bundle / 'Frameworks/App.framework/flutter_assets/assets', dirs_exist_ok=True)
        for name in ('Info.plist', 'Frameworks/App.framework/flutter_assets/kernel_blob.bin'):
            (bundle / name).write_text('built')
    state = load()
    state['daemons'] = [{'wsUri': 'ws://daemon', 'workspaceRoot': os.getcwd()}]
    names = {**{key: item['name'] for key, item in state['simulators'].items()}, **{item['id']: item['name'] for item in state.get('devices', [])}}
    state['apps'] = {f'ws://{os.getpid()}': {**state['built'], 'device': names[device], 'started': time.time() * 1000}}
    save(state)
    event('app.debugPort', wsUri=f'ws://{os.getpid()}')
    event('app.started')
    print('\n'.join(run.get('then', [])), flush=True)
    for line in sys.stdin:
        if json.loads(line)[0]['method'] == 'app.stop':
            leave('stopped')
'''

SCREEN = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trips_screen_body.dart'
CARD = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trip_item.dart'
CLEAN = 'Analysis of the changed Dart file: nothing to fix.'
FINDINGS = 'Analysis of the changed Dart file. Fix what your change caused, since the final review stops at it, and only name what is older:'


@unittest.skipUnless(NODE and GIT, 'node and git are required to run the server and the Stop hook')
class RunningAppCase(unittest.TestCase):
    address = 'ws://app'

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
        for name, code in {'dart': FAKE_DART, 'flutter': FAKE_TOOLS, 'xcrun': FAKE_TOOLS, 'ps': FAKE_TOOLS}.items():
            (tools / name).write_text(code)
            (tools / name).chmod(0o755)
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
        next_state = self.fake / 'state.json.next'
        next_state.write_text(json.dumps(self.state))
        next_state.replace(self.fake / 'state.json')

    def update(self, **values):
        self.state = json.loads((self.fake / 'state.json').read_text())
        self.state['apps'][self.address].update(values)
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

    def widget(self, name, path, line, *children, **more):
        file = (self.project / path).as_uri() if path else 'file:///sdk/packages/flutter/lib/src/widgets/basic.dart'
        return {'description': name, 'creationLocation': {'file': file, 'line': line, 'column': 1}, 'children': list(children), **more}

    def printed(self, *lines):
        return {'timestamp': time.time() * 1000 + 1, 'bytes': base64.b64encode('\n'.join([*lines, '']).encode()).decode()}

    def talk(self, *messages, cwd=None, env=None):
        lines = [message if callable(message) else json.dumps({'jsonrpc': '2.0', 'id': index, **message}, ensure_ascii=False) for index, message in enumerate(messages)]
        process = subprocess.Popen([NODE, str(SERVER)], cwd=cwd or self.project, env={**self.env, **(env or {})}, encoding='utf-8',
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        answers = []
        limit = threading.Timer(60, process.kill)
        limit.start()
        try:
            for line in lines:
                if callable(line):
                    line()
                    continue
                process.stdin.write(line + '\n')
                process.stdin.flush()
                answers.append(json.loads(process.stdout.readline()))
            _, errors = process.communicate(timeout=20)
        finally:
            limit.cancel()
            process.kill()
        self.assertEqual((process.returncode, errors), (0, ''))
        self.assertEqual([answer['id'] for answer in answers], [index for index, line in enumerate(lines) if not callable(line)])
        return [answer.get('result', answer.get('error')) for answer in answers]

    def ask(self, tool, args=None, **options):
        meta = options.pop('meta', None)
        params = {'name': tool, 'arguments': args or {}, **({'_meta': meta} if meta else {})}
        answer, = self.talk({'method': 'tools/call', 'params': params}, **options)
        return answer['content'][0]['text']


    def logged(self, *kinds):
        log = self.fake / 'calls.log'
        found = [json.loads(line) for line in log.read_text().splitlines()]
        log.unlink()
        return [call[1:] for call in found if call[0] in kinds]

    def steps(self):
        return [code for code, in self.logged('step')]


def screen(*items, busy='', further='', behind='0'):
    parts = [[busy, '400.0', '800.0', further, behind]]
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
        names = ['hot_reload', 'hot_restart', 'drive_app', 'get_runtime_errors', 'http_requests', 'widget_inspector', 'package_source', 'pub_dev_search', 'plugin_feedback']
        self.assertEqual([tool['name'] for tool in tools['tools']], names)
        self.assertTrue(all(tool['_meta'] == {'anthropic/alwaysLoad': True} for tool in tools['tools']))
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations']['readOnlyHint']], names[3:-1])
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations'].get('destructiveHint')], ['drive_app'])
        self.assertLess(len(json.dumps(tools)), 7400)
        plain = self.base / 'plain'
        plain.mkdir()
        self.assertEqual(self.talk({'method': 'tools/list'}, cwd=plain), [{'tools': []}])
        listed, = self.talk({'method': 'tools/list'}, cwd=plain, env={'CLAUDE_PROJECT_DIR': str(self.project / 'lib')})
        self.assertEqual(len(listed['tools']), 9)

    def test_says_when_no_app_runs_or_the_sdk_is_too_old(self):
        self.state['daemons'] = []
        self.save()
        for tool in ('hot_reload', 'get_runtime_errors', 'widget_inspector', 'http_requests'):
            with self.subTest(tool=tool):
                self.assertIn('`drive_app` starts one', self.ask(tool))
        self.state['daemons'] = 'Usage: dart tooling-daemon [arguments]'
        self.save()
        self.assertIn('needs the Dart SDK 3.13 or newer', self.ask('get_runtime_errors'))

    def test_codex_names_the_project_in_each_call(self):
        meta = {'x-codex-turn-metadata': {'workspaces': {str(self.project): {}}}}
        listed, = self.talk({'method': 'tools/list'}, cwd=PLUGIN)
        self.assertEqual(len(listed['tools']), 9)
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
            'Hot reloaded the app. It now reports:', f'- {overflow} ({CARD}:12:7)', f'- Null check operator used on a null value ({SCREEN}:8:9)', CLEAN])
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_reload'])
        details = self.ask('get_runtime_errors', {'details': True})
        self.assertIn(f'called at {SCREEN}:8:9', details)
        self.assertNotIn('An old error', details)

    def test_code_that_does_not_compile_leaves_the_app_alone(self):
        self.update(hot_reload='refuse', hot_restart='refuse', screens=[screen(('text', 'Trips'))])
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / SCREEN}|4|2|3|Undefined name 'trip'.\nWARNING|A|B|{self.project / CARD}|1|1|1|Unused.\n"
        self.save()
        answer = self.ask('hot_reload')
        self.assertEqual(answer.splitlines(), ['The app still runs the old code, because the project does not compile:',
                                               f"- Undefined name 'trip'. ({SCREEN}:4:2)"])
        self.assertEqual(self.calls('hot_reload', 'hot_restart', 'analyze'), ['hot_reload', 'hot_restart', 'analyze'])
        self.write(SCREEN, 'broken\n')
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Trips']}), f'{answer}\n{FINDINGS}\n- {CARD}:1 b: Unused.')
        self.assertEqual(self.calls('step'), [])

    def test_restarts_when_a_reload_does_not_apply_the_change(self):
        self.write('lib/app_injection.dart', 'changed\n')
        self.assertIn('this restarted the app. No runtime errors.', self.ask('hot_reload'))
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_restart'])

    def test_new_texts_need_a_restart_only_when_the_app_cannot_load_them(self):
        for texts, answer, calls in (('shown', 'Hot reloaded the app. No runtime errors.', ['hot_reload', 'new texts']),
                                     ('NoSuchMethodError', 'A hot reload could not apply this change, so this restarted the app. No runtime errors.', ['hot_reload', 'new texts', 'hot_restart'])):
            with self.subTest(texts=texts):
                self.write('assets/translations/en.json', '{"new": "New"}\n')
                self.update(texts=texts)
                self.calls()
                self.assertEqual(self.ask('hot_reload'), answer)
                self.assertEqual(self.calls('hot_reload', 'hot_restart', 'new texts'), calls)
                self.age_files()

    def bundle(self, *others):
        text = self.project / 'assets/translations/en.json'
        self.update(bundle={'pubspec.yaml': 'name: app\n', 'assets/translations/en.json': text.stat().st_mtime, **dict.fromkeys(others, 1)})

    def sent(self):
        self.state = json.loads((self.fake / 'state.json').read_text())
        return sorted(self.state['apps']['ws://app'].pop('sent', []))

    def test_new_fonts_arrive_although_the_old_ones_are_gone(self):
        self.bundle('assets/fonts/roboto/Old.ttf', 'assets/icons/old.svg', 'packages/other/assets/icon.svg')
        self.write('pubspec.yaml', 'name: app\nflutter: {}\n')
        for path in ('assets/fonts/New.ttf', 'assets/icons/new.svg'):
            self.write(path, 'new')
        self.assertEqual(self.ask('hot_restart'), 'Hot restarted the app. No runtime errors.')
        self.assertEqual(self.calls('hot_reload', 'hot_restart', 'analyze'), ['analyze', 'hot_restart', 'hot_reload'])
        self.assertEqual([path for path in self.sent() if 'old' not in path.lower()], ['assets/fonts/New.ttf', 'assets/icons/new.svg', 'pubspec.yaml'])
        self.assertEqual(sorted(path.name for path in (self.project / 'assets').rglob('*')), ['New.ttf', 'en.json', 'fonts', 'icons', 'new.svg', 'translations'])
        self.write(SCREEN, 'changed\n')
        self.assertIn('Hot reloaded the app.', self.ask('hot_reload'))
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_reload'])

    def test_new_fonts_wait_until_the_code_compiles(self):
        self.bundle()
        self.write('pubspec.yaml', 'name: app\nflutter: {}\n')
        self.write('assets/fonts/New.ttf', 'new')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / SCREEN}|4|2|3|Undefined name 'trip'.\n"
        self.save()
        self.assertIn("because the project does not compile:\n- Undefined name 'trip'.", self.ask('hot_restart'))
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), [])

    def test_an_asset_that_a_failed_reload_lost_is_sent_again(self):
        self.bundle()
        self.write('assets/icons/new.svg', 'new')
        self.write(SCREEN, 'broken\n')
        self.update(hot_reload='refuse', hot_restart='refuse')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / SCREEN}|4|2|3|Undefined name 'trip'.\n"
        self.save()
        self.assertIn('does not compile', self.ask('hot_reload'))
        self.assertEqual(self.sent(), [])
        self.update(hot_reload='', hot_restart='')
        self.state['analyze'] = ''
        self.save()
        self.assertIn('Hot reloaded the app.', self.ask('hot_reload'))
        self.assertEqual(self.sent(), ['assets/icons/new.svg'])

    def test_a_restart_that_fails_for_a_deleted_asset_is_tried_again(self):
        self.bundle('assets/icons/old.svg')
        self.write('assets/icons/new.svg', 'new')
        self.assertEqual(self.ask('hot_restart'), 'Hot restarted the app. No runtime errors.')
        self.assertEqual(self.calls('hot_reload', 'hot_restart', 'analyze'), ['hot_restart', 'analyze', 'hot_restart'])
        self.assertEqual(self.sent(), ['assets/icons/new.svg'])

    def test_a_changed_drawing_restarts_the_app_that_already_drew_it(self):
        self.write('assets/icons/car.svg', 'old')
        self.age_files()
        self.bundle('assets/icons/car.svg')
        self.write('assets/icons/new.svg', 'new')
        self.assertIn('Hot reloaded the app.', self.ask('hot_reload'))
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_reload'])
        self.write('assets/icons/car.svg', 'new')
        self.assertIn('this restarted the app. No runtime errors.', self.ask('hot_reload'))
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), ['hot_restart'])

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
        widget = self.widget
        text = widget('Text', None, 9, textPreview='Cairo trip')
        self.update(tree=widget('[root]', None, 1, widget('MaterialApp', 'lib/main.dart', 5, widget('TripsBody', SCREEN, 14,
                    widget('AppText-[<key>]', CARD, 22, text), widget('SizedBox', CARD, 23), widget('Icon', CARD, 24)))),
                    selected=widget('Icon', CARD, 24), screens=[screen(('text', '\u2068Cairo\u2069 trip'))])
        self.assertEqual(self.ask('widget_inspector').splitlines(), [
            f'TripsBody {SCREEN}:14', f' AppText "Cairo trip" {CARD}:22', ' Icon :24', f'Selected in the inspector: Icon {CARD}:24'])
        self.assertEqual(self.ask('widget_inspector', {'find': 'cairo'}).splitlines()[0], f'AppText "Cairo trip" {CARD}:22')
        self.assertIn('Nothing on the current screen matches "Luxor"', self.ask('widget_inspector', {'find': 'Luxor'}))
        below = widget('TripsBody', SCREEN, 14, *(widget('Text', CARD, 22, textPreview=text) for text in ('Cairo trip', 'Beach day', '7 AM')), widget('Icon', CARD, 24))
        above = widget('ProfileBody', SCREEN, 40, widget('Text', CARD, 41, textPreview='Save the trip'), widget('Icon', CARD, 42))
        self.update(tree=widget('MaterialApp', 'lib/main.dart', 5, below, above), selected=None, screens=[screen(('text', 'Save the trip', 'button'), ('text', '7 AM'))])
        self.assertEqual(self.ask('widget_inspector').splitlines(), [f'ProfileBody {SCREEN}:40', f' Text "Save the trip" {CARD}:41', ' Icon :42'])

    def test_drives_the_app_by_the_texts_on_the_screen(self):
        form = screen(('text', 'Save', 'button', '40', '900', 'off'), ('text', 'New trip'), ('field', 'Name', 'focused'), ('field', 'Password', 'obscured', '10', '60', '', '7'),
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
            '- "Save", button, disabled', '- Hidden behind something else: "Old"', '- It scrolls further down.', 'No new runtime errors.'])
        self.update(screens=[screen(('text', 'Trips', '', '1', '1', 'covered'), ('text', '\u2068Mona\u2069 \u200f\u00b7 5', 'button', '30', '40'), behind='1')])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Mona \u00b7 5']}).splitlines()[1:3], ['- "\u2068Mona\u2069 \u200f\u00b7 5", button', '- A sheet, dialog or menu is open over the rest.'])
        self.assertIn('position: Offset(30, 40)', self.steps()[0])
        self.update(screens=[screen(('text', 'Read the terms first'), ('text', 'Archive'), ('text', 'Archive'))], point='55,66')
        answer = self.ask('drive_app', {'steps': ['tap terms', 'tap Archive']})
        self.assertEqual(answer.splitlines()[:3], ['`tap terms` used "Read the terms first".', '2 things match `tap Archive`; it used the first. Add #2 for the next.',
                                                   'The screen looks the same as before the steps:'])
        self.assertIn('position: Offset(55, 66)', self.steps()[0])

    def test_finds_a_name_by_its_words_when_the_signs_between_them_differ(self):
        route = ('text', '\u2068Rehab City\u2069 \u2068Maadi\u2069', 'button', '30', '40')
        self.update(screens=[screen(('text', 'Rehab City'), route, ('text', '8:00 \u200bAM', 'button', '30', '80')), screen(('text', 'Rides'))])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Rehab City \u2192 Maadi']}).splitlines()[:3],
                         ['`tap Rehab City \u2192 Maadi` used "\u2068Rehab City\u2069 \u2068Maadi\u2069".', 'On the screen now:', '- "Rides"'])
        self.assertIn('position: Offset(30, 40)', self.steps()[0])
        self.update(screens=[screen(('text', 'Rehab City'), ('text', '\u2192'))])
        self.assertIn('Step 1, `tap City Maadi`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['tap City Maadi']}))
        self.assertIn('Step 1, `tap \u00b7`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['tap \u00b7']}))

    def test_understands_a_control_named_as_the_answer_prints_it(self):
        first = screen(('text', 'Trips'), ('icon', 'Profile settings', 'button', '30', '40'), ('field', 'Name', '', '30', '80'))
        for step, used in (('tap icon "Profile settings"', ''), ('tap icon Settings', '`tap icon Settings` used "Profile settings".\n')):
            with self.subTest(step=step):
                self.update(screens=[first, screen(('text', 'Profile'))])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}), f'{used}On the screen now:\n- "Profile"\nNo new runtime errors.')
                self.assertIn('position: Offset(30, 40)', self.steps()[0])
        self.update(screens=[first, screen(('text', 'Saved'))])
        self.assertIn('- "Saved"', self.ask('drive_app', {'steps': ['enter field "Name": Mona']}))
        self.assertIn('"Mona"', self.steps()[0])
        self.update(screens=[screen(('text', 'Icon size', 'button', '30', '40'), ('text', 'Size', 'button', '30', '80')), first])
        self.ask('drive_app', {'steps': ['tap icon size']})
        self.assertIn('position: Offset(30, 40)', self.steps()[0])

    def test_counts_a_covered_control_too(self):
        page, sheet = ('text', 'Clear all', 'button', '30', '40', 'covered'), ('text', 'Clear all', 'button', '30', '90')
        asked = screen(('text', 'Trips', '', '1', '1', 'covered'), page, ('text', 'Clear your trips?'), sheet, behind='2')
        self.update(screens=[asked, screen(('text', 'No trips'))])
        self.assertIn('- "No trips"', self.ask('drive_app', {'steps': ['tap Clear all #2']}))
        self.assertIn('position: Offset(30, 90)', self.steps()[0])
        for step, why in (('tap Clear all #3', 'only one thing matches `Clear all`.'), ('tap Clear none #2', 'nothing on the screen has that text.')):
            with self.subTest(step=step):
                self.update(screens=[asked])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[0], f'Step 1, `{step}`: {why}')

    def test_closes_a_snackbar_that_covers_what_it_taps(self):
        covered, free = [screen(('text', 'Next ride', 'button', '30', '700', place), *more) for place, more in (('covered', [('text', 'We will tell you')]), ('', []))]
        self.update(screens=[covered, covered, free, screen(('text', 'Rides'))], message='We will tell you')
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next ride']}).splitlines(),
                         ['A snackbar covered "Next ride", so this closed it first.', 'On the screen now:', '- "Rides"', 'No new runtime errors.'])
        self.update(screens=[covered], message='none')
        self.assertIn('Step 1, `tap Next ride`: something covers it, or it takes no touches.', self.ask('drive_app', {'steps': ['tap Next ride']}))

    def test_a_step_with_nothing_to_do_does_not_stop_the_walk(self):
        for answer, why in (('end', 'it is already at the end'), ('none', 'nothing on the screen scrolls that way')):
            with self.subTest(answer=answer):
                self.update(screens=[screen(('text', 'Trips')), screen(('text', 'Cairo'))], answers={'best!.axisDirection': answer})
                self.assertEqual(self.ask('drive_app', {'steps': ['scroll down', 'wait', 'tap Trips']}).splitlines(),
                                 [f'`scroll down` did nothing: {why}.', 'On the screen now:', '- "Cairo"', 'No new runtime errors.'])

    def test_animations_run_faster_only_while_it_walks(self):
        for given, speeds in (({'steps': ['tap Trips']}, [['faster'], ['own']]), ({'steps': ['tap Nothing']}, [['faster'], ['own']]), ({}, []), ({'steps': ['tap Trips'], 'rebuilds': True}, [])):
            with self.subTest(given=given):
                self.update(screens=[screen(('text', 'Trips'))])
                self.ask('drive_app', given)
                self.assertEqual(self.logged('speed'), speeds)

    def test_types_a_text_that_is_already_there_as_a_new_one(self):
        for value, typed in {'cai': ['', 'cai'], 'Giza': ['cai'], '': ['cai']}.items():
            with self.subTest(value=value):
                self.update(screens=[screen(('field', 'Stop', '', '40', '20', '', value))])
                self.calls()
                self.ask('drive_app', {'steps': ['enter Stop: cai']})
                texts = [json.loads(re.search(r'old\.length\)\),\s*(".*"),', code)[1]) for code in self.steps()]
                self.assertEqual(texts, typed)

    def test_loads_the_code_changes_before_the_steps(self):
        overflow = self.error('A RenderFlex overflowed by 40 pixels on the right.', SCREEN + ':5:6')
        self.update(screens=[screen(('text', 'Trips')), screen(('text', 'Details'))], next=[overflow])
        self.write(SCREEN, 'changed\n')
        lines = self.ask('drive_app', {'steps': ['tap Trips']}).splitlines()
        self.assertEqual(lines, ['Hot reloaded the app. It now reports:', f'- A RenderFlex overflowed by 40 pixels on the right. ({SCREEN}:5:6)',
                                 'On the screen now:', '- "Details"', 'No new runtime errors.', CLEAN])
        self.assertEqual(self.calls('hot_reload', 'hot_restart', 'step'), ['hot_reload', 'step'])
        self.ask('drive_app')
        self.assertEqual(self.calls('hot_reload', 'hot_restart'), [])
        self.write('lib/app_injection.dart', 'changed\n')
        self.assertEqual(self.ask('drive_app').splitlines()[:2], ['A hot reload could not apply this change, so this restarted the app. No runtime errors.', 'On the screen now:'])

    def test_look_returns_every_screen_of_a_walk(self):
        shown = [screen(('text', name), ('text', 'Next', 'button')) for name in ('Home', 'Trips', 'Trip')]
        self.update(screens=shown)
        steps = ['look', 'tap Next', 'Look', 'tap Next', 'look']
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps, 'picture': True}}})
        texts, pictures = answer['content'][::2], answer['content'][1::2]
        self.assertEqual([picture['data'] for picture in pictures], [drawing(part) for part in shown[:3]])
        self.assertEqual('\n'.join(text['text'] for text in texts).splitlines(), [
            'At the start:', '- "Home"', '- "Next", button', 'After `tap Next`:', '- "Trips"', '- "Next", button',
            'After `tap Next`:', '- "Trip"', '- "Next", button', 'No new runtime errors.'])

    def test_a_whole_walk_sends_its_code_and_reads_the_log_once(self):
        self.update(screens=[screen(('text', name), ('text', 'Next', 'button')) for name in ('Home', 'Trips', 'Trip')])
        self.ask('drive_app', {'steps': ['look', 'tap Next', 'look', 'tap Next', 'look']})
        self.update()
        app = self.state['apps']['ws://app']
        self.assertEqual((app['looks sent'], app['log reads']), (1, 1))

    def test_an_error_is_named_at_the_step_that_caused_it(self):
        old, error = self.error('An old error', CARD + ':1:1'), self.error('Null check operator used on a null value', SCREEN + ':8:9')
        self.update(Extension=[old], **{'after Extension': [error]}, screens=[screen(('text', name), ('text', 'Next', 'button')) for name in ('Home', 'Trips', 'Trip')])
        self.assertEqual(self.ask('drive_app', {'steps': ['look', 'tap Next', 'look', 'tap Next']}).splitlines(), [
            'At the start:', '- "Home"', '- "Next", button', 'After `tap Next`:', '- "Trips"', '- "Next", button',
            'It now reports:', f'- Null check operator used on a null value ({SCREEN}:8:9)', 'After `tap Next`:', '- "Trip"', '- "Next", button'])

    def test_fit_shows_a_small_phone_and_the_other_languages_and_puts_all_back(self):
        items = [('text', f'Row {number}') for number in range(5)]
        home, details = screen(('text', 'Home'), *items), screen(('text', 'Details'))
        small = screen(('text', 'Home', 'cut off'), *items[:4], ('text', 'Row 4', '', '1', '1', 'covered'))
        larger = screen(('text', 'Home', 'cut off'), ('text', 'Row 0', 'button,splits Row'), items[1], ('text', 'Row 2', 'splits Row', '1', '700', 'off'), ('text', 'Row 3', 'cut off', '1', '1', 'covered'))
        arabic = screen(('text', '\u0627\u0644\u0631\u062d\u0644\u0627\u062a'))
        wide = screen(('text', '\u0627\u0644\u0631\u062d\u0644\u0627\u062a', 'cut off'))
        easy = {'package:easy_localization/src/easy_localization_controller.dart': 'libraries/easy'}
        for libraries, target in ((easy, 'libraries/easy'), ({}, 'libraries/app')):
            with self.subTest(target=target):
                self.update(screens=[home, small, larger, home, arabic, wide, arabic, home, details], languages='ar', libraries=libraries)
                self.assertEqual(self.ask('drive_app', {'steps': ['look', 'fit', 'tap Home']}).splitlines(), [
                    'At the start:', '- "Home"', *[f'- "Row {number}"' for number in range(5)],
                    'On a 320x568 phone with text at 1.3:', '- "Home", cut off', *[f'- "Row {number}"' for number in range(4)], '- Hidden behind something else: "Row 4"',
                    'With text at 2, also:', '- "Row 0", button, splits Row', '- "Row 2", splits Row, out of view',
                    'In `ar`:', '- "\u0627\u0644\u0631\u062d\u0644\u0627\u062a"',
                    'In `ar` on a 320x568 phone with text at 2, also:', '- "\u0627\u0644\u0631\u062d\u0644\u0627\u062a", cut off', 'After `tap Home`:', '- "Details"', 'No new runtime errors.'])
                self.assertEqual(self.logged('text size', 'fit'), [['1.3'], ['small'], ['2'], ['larger'], ['own size'], [target, target == 'libraries/easy'], ['speak'], ['2'], ['small'], ['own size'], ['own language']])
        moved = screen(('text', 'Home', '', '1', '1'), *items)
        self.update(screens=[home, moved, moved, home], languages='')
        answer = self.ask('drive_app', {'steps': ['look', 'fit']})
        self.assertIn('On a 320x568 phone with text at 1.3: the same texts and controls.\nWith text at 2: nothing else is cut off or split.\n', answer)
        self.assertEqual(self.logged('fit'), [['small'], ['larger'], ['own size'], ['libraries/app', False]])
        self.update(screens=[home, small, small, home])
        self.assertIn('Now: the screen looks the same as before.', self.ask('drive_app', {'steps': ['look', 'fit', 'look']}))
        self.assertEqual(self.logged('fit')[:3], [['small'], ['larger'], ['own size']])
        self.update(screens=[home, moved, home])
        self.assertIn('On a 320x568 phone with text at 2.5: the same texts and controls.', self.ask('drive_app', {'steps': ['look', 'fit 2.5']}))
        self.assertEqual(self.logged('text size'), [['2.5']])
        for wrong, pictures in ((False, 2), (True, 3)):
            with self.subTest(wrong=wrong):
                self.update(screens=[home, moved, larger if wrong else moved, home], languages='')
                answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look', 'fit'], 'picture': True}}})
                self.assertEqual([part['type'] for part in answer['content']].count('image'), pictures)
        self.logged('fit')
        self.update(screens=[home, 'gone', home])
        self.assertIn('the app went away', self.ask('drive_app', {'steps': ['fit']}))
        self.assertEqual(self.logged('fit'), [['small'], ['own size']])

    def test_a_step_that_fails_stops_the_rest_and_says_why(self):
        listed = screen(('text', 'Not saved'), ('field', 'Password', 'obscured'), ('field', 'Date', 'read-only'), further='down')
        self.update(screens=[listed], answers={'performAction': 'none'})
        reasons = {
            'tap Save': 'nothing on the screen has that text, and scrolling did not bring it up. The step after it did not run.',
            'enter Name: x': 'no field on the screen has that name. The screen scrolls further down, so try `scroll to Name` before it.',
            'enter Password: x': 'this field hides what is typed, so it is for the user to fill in.', 'enter Date: x': 'this field is read-only. Tap it instead.',
            'submit': 'no field has the focus.',
            'press Save': 'it is not a step this tool knows. The steps are `tap <text>`'}
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step, 'tap Not saved']}}} for step in reasons))
        for (step, why), answer in zip(reasons.items(), answers):
            with self.subTest(step=step):
                text = answer['content'][0]['text']
                self.assertTrue(text.startswith(f'Step 1, `{step}`: {why}'), text)
                self.assertIn('- "Not saved"', text)

    def test_a_tap_scrolls_to_what_is_further_down(self):
        self.update(screens=[screen(('text', 'Cairo'), further='down'), screen(('text', 'Luxor'), further='down'), screen(('text', 'Save')), screen(('text', 'Saved'))])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Save']}).splitlines(), ['On the screen now:', '- "Saved"', 'No new runtime errors.'])
        self.assertEqual(['best!.axisDirection' in code for code in self.steps()], [True, True, False])

    def design(self, size, color, *texts, line=None):
        folder = self.project / 'design/reference'
        folder.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', size, color).save(folder / 'trips.png')
        facts = {'width': size[0] // 2, 'height': size[1] // 2, 'scale': 2, 'texts': [
            {'text': text, 'x': x, 'y': y, 'right': x + 40, 'bottom': y + 20, 'lines': 1, 'size': 14, 'weight': 700, 'color': '#102030ff', 'line': line} for text, x, y in texts]}
        (folder / 'trips.json').write_text(json.dumps(facts))
        return base64.b64encode((folder / 'trips.png').read_bytes()).decode()

    def test_match_compares_a_screen_with_its_design_and_puts_the_phone_back(self):
        texts = [('Trips', 20, 60), ('Cairo', 20, 100), ('Luxor', 20, 140), ('Aswan', 20, 180), ('Map', 200, 300)]
        same = self.design((780, 1688), 'white', *texts)
        exact = [20, 60, 60, 80, 1, 14, 700, '102030ff']
        measured = [exact, [20, 102, 60, 122, 1, 14, 700, '102030ff'], [20, 142, 60, 162, 1, 14, 700, '102030ff'], [23, 180, 63, 200, 1, 13, 600, 'ff0000ff'], []]
        home, trips = screen(('text', 'Home')), screen(('text', 'Trips'))
        self.update(screens=[home, trips, trips, trips, trips], png=same, measured=measured)
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Home', 'match design/reference/trips.png']}).splitlines(), [
            '`match design/reference/trips.png`: under the limit, but 3 texts are still to fix, 0.00 % of the pixels differ and 0.00 % in the worst place, at 0,0. Insets 47/34. Pictures: build/visual_diff/trips.png and build/visual_diff/trips-diff.png:',
            '- Space above "Cairo": 2 px too much', '- Space above "Aswan": 2 px too little', '- The other rows follow the one above them as in the design.',
            '- "Aswan": size 13 instead of 14, weight 600 instead of 700, color #ff0000 instead of #102030, 3 px too far right',
            '- Not on the screen: "Map"', 'No new runtime errors.'])
        found = [json.loads(line) for line in (self.fake / 'calls.log').read_text().splitlines()]
        self.assertEqual([call for call in found if call[0] in ('fit', 'banner')], [['fit', 'small'], ['banner', 'hidden'], ['banner', 'shown'], ['fit', 'own size']])
        self.assertIn('("Trips", 20.00, 60.00)', next(call[1] for call in found if call[0] == 'texts'))
        self.design((780, 1688), 'black', *texts[:1])
        self.update(screens=[home] * 4, png=same, measured=[exact])
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['match design/reference/trips.png 59/20'], 'picture': True}}})
        text, picture = answer['content'][0]['text'], answer['content'][-1]
        self.assertIn('does not match, 100.00 % of the pixels differ', text)
        self.assertIn('Insets 59/20.', text)
        self.assertIn('- Every text is in its place, with its size, weight and color.', text)
        self.assertEqual(picture['data'], base64.b64encode((self.project / 'build/visual_diff/trips-diff.png').read_bytes()).decode())
        self.update(screens=[home])
        self.assertIn('Step 1, `match design/none.png`: there is no picture at design/none.png.', self.ask('drive_app', {'steps': ['match design/none.png']}))

    def compared(self, rows, line=None):
        picture = self.design((780, 1688), 'white', *[(text, x, y) for text, x, y, *_ in rows], line=line)
        measured = [[x + right, y + down, x + 40 + right, y + 20 + down, 1, 14, 700, '102030ff', height] for _, x, y, right, down, height in rows]
        self.update(screens=[screen(('text', 'Trips'))] * 3, png=picture, measured=measured)
        first, *rest = self.ask('drive_app', {'steps': ['match design/reference/trips.png']}).splitlines()
        return re.search(r'png`: (.*?), 0.00 %', first)[1], rest[:-1]

    def test_match_names_a_wrong_space_once_and_not_every_row_below_it(self):
        self.assertEqual(self.compared([
            ('Trips', 20, 60, 0, 0, None), ('Cairo', 20, 100, 0, 3, None), ('Edit', 300, 100, 0, 3, None), ('Luxor', 20, 140, 0, 3, None), ('Open', 300, 138, 0, 5, None),
            ('Aswan', 20, 180, 0, 3.5, None), ('Giza', 20, 220, 0, 4, None), ('Save', 20, 700, 0, 0, None)]), (
            'under the limit, but 6 texts are still to fix', [
                '- Space above "Cairo": 3 px too much', '- Space above "Giza": 1 px too much', '- Space above "Save": 4 px too little', '- The other rows follow the one above them as in the design.',
                '- "Open": 2 px too low in its row']))

    def test_match_tells_a_wrong_line_height_from_a_wrong_space(self):
        self.assertEqual(self.compared([
            ('Trips', 20, 60, 0, 1.25, 20), ('Cairo', 20, 80, 0, 3.75, 20), ('Luxor', 20, 100, 0, 6.25, 20), ('Aswan', 20, 140, 0, 10.5, 17.5)], line=17.5), (
            'under the limit, but 3 texts are still to fix', [
                '- "Trips" "Cairo" "Luxor": line height 20 instead of 17.5', '- Space above "Aswan": 3 px too much', '- The other rows follow the one above them as in the design.']))

    def test_match_says_when_rounded_lines_push_the_rows_down(self):
        moved, others = '- Space above "Luxor": 1 px too much', '- The other rows follow the one above them as in the design.'
        rounded = '- Part of that is Flutter making a line of text whole pixels high: 14 px text 16 instead of 15.5. Let a space beside them take the difference.'
        rows = [('Trips', 20, 60, 0, 0.2), ('Cairo', 20, 80, 0, 0.7), ('Luxor', 20, 100, 0, 1.2)]
        self.assertEqual(self.compared([(*row, 16) for row in rows], line=15.5), ('matches', [moved, rounded, others]))
        self.assertEqual(self.compared([(*row, 15) for row in rows], line=15.5), ('matches', [moved, others]))
        self.assertEqual(self.compared([(*rows[0], 16), ('Cairo', 20, 80, 0, 4, 16)], line=15.5)[1], ['- Space above "Cairo": 4 px too much', others])

    def test_match_does_not_add_up_what_it_rounds(self):
        beside = [('7:15 AM', 20, 60, 0, -0.35, None), ('EGP 85', 300, 60, 0, 0.37, None), ('Cairo', 20, 100, 0, 0.4, None)]
        self.assertEqual(self.compared(beside), ('matches', ['- Every text is in its place, with its size, weight and color.']))

    def test_match_closes_a_snackbar_the_design_does_not_show(self):
        same = self.design((780, 1688), 'white', ('Trips', 20, 60))
        exact = [20, 60, 60, 80, 1, 14, 700, '102030ff', None]
        saved = screen(('text', 'Trips'), ('text', 'Saved'))
        self.update(screens=[saved, *[screen(('text', 'Trips'))] * 4], png=same, measured=[exact], message='Saved')
        self.assertEqual(self.ask('drive_app', {'steps': ['match design/reference/trips.png']}).splitlines()[0],
                         'A snackbar was showing before `match design/reference/trips.png`. The design has none there, so this closed it.')

    def test_going_back_on_the_first_screen_does_not_stop_the_rest(self):
        self.update(screens=[screen(('text', 'Trips')), screen(('text', 'Cairo'))], answers={'handlePopRoute': 'none'})
        self.assertEqual(self.ask('drive_app', {'steps': ['back', 'back', 'tap Trips']}).splitlines()[:3],
                         ['`back` did nothing: this is the first screen.', 'On the screen now:', '- "Cairo"'])

    def test_driving_reports_the_errors_requests_rebuilds_and_a_picture(self):
        old = self.error('An old error', CARD + ':1:1')
        error = self.error('Null check operator used on a null value', SCREEN + ':8:9')
        rebuilt = {'extensionKind': 'Flutter.RebuiltWidgets', 'timestamp': error['timestamp'], 'extensionData': {'events': [1, 3, 2, 1, 9, 40]}}
        sent = request(1, 'POST', '/trips', 500)
        repeated = [request(number, 'GET', '/trips', 200) for number in (2, 3)]
        self.update(Extension=[old], **{'after Extension': [rebuilt, error], 'after requests': [sent, *repeated]},
                    screens=[screen(('text', 'Send')), screen(('text', 'Failed'))],
                    widgets={(self.project / CARD).as_uri(): {'ids': [1, 2], 'lines': [22, 24], 'names': ['AppText', 'Icon']},
                             'file:///sdk/packages/flutter/lib/src/widgets/basic.dart': {'ids': [9], 'lines': [1], 'names': ['Row']}})
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Send'], 'rebuilds': True, 'picture': True}}})
        text, picture = answer['content']
        self.assertEqual(picture, {'type': 'image', 'data': drawing(screen(('text', 'Failed'))), 'mimeType': 'image/png'})
        self.assertEqual(text['text'].splitlines(), [
            'On the screen now:', '- "Failed"', 'It now reports:', f'- Null check operator used on a null value ({SCREEN}:8:9)', 'Requests sent meanwhile:',
            '- POST api.example.invalid/trips 500, 42 ms', '- GET api.example.invalid/trips 200, 2 times', 'Widgets rebuilt meanwhile:', f'- AppText, 3 times ({CARD}:22)', f'- Icon, 1 time ({CARD}:24)'])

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
        self.with_dio(home, home, loading, empty, home, home, failed, home, home, offline, offline, home, loaded, home='Home', told=[[number, 'GET', uri, number % 2] for number in range(4)])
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

    def test_pulls_an_empty_list_where_the_first_pull_was(self):
        row, moved = ('text', 'Cairo', '', '120', '240'), ('text', 'Cairo', '', '120', '300')
        trips, loading, empty, failed, offline = [screen(('text', 'Trips'), *more) for more in (
            [row], [moved, ('progress indicator', '', '', '40', '74')], [('text', 'No trips')], [('text', 'No trips'), ('text', 'Try later')], [('text', 'No trips'), ('text', 'No network')])]
        uri = 'https://api.example.invalid/trips'
        self.with_dio(trips, trips, loading, empty, empty, failed, failed, offline, offline, trips, told=[[number, 'GET', uri, 1] for number in range(4)])
        answer = self.ask('drive_app', {'steps': ['states /trips: swipe down Cairo']}).splitlines()
        self.assertEqual([re.sub(', as before.*', '', line).strip('`:') for line in answer if line.startswith('`/trips`')], [
            f'/trips`, {state}' for state in ('loading', 'empty', 'failed with a 500', 'offline', 'without a fake')])
        self.assertEqual([re.search(r'PointerDown.*?Offset\((\d+)[^,]*, (\d+)', code).groups() for code in self.steps()], [('120', '240')] * 4)
        self.with_dio(trips, trips, loading, empty, empty, told=[[0, 'GET', uri, 1], [1, 'GET', uri, 1]])
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips: swipe down Cairo']}).splitlines()[0],
                         'Step 1, `states /trips: swipe down Cairo`: the app sent no second request after `swipe down Cairo`. A pull works only on something that scrolls, so a short or empty screen needs `AlwaysScrollableScrollPhysics`.')

    def test_the_way_to_a_screen_can_have_several_steps(self):
        kinds = {'handlePopRoute': 'back', 'attachRootWidget': 'reopen', 'PointerDownEvent': 'tap'}
        for way, taken in {'back then tap Go back': ['back', 'tap'], 'reopen; tap Home, then tap Go back': ['reopen', 'tap', 'tap']}.items():
            with self.subTest(way=way):
                self.with_dio(screen(('text', 'Home'), ('text', 'Go back')), told=[[number, 'GET', 'https://api.example.invalid/trips', 1] for number in range(4)])
                self.calls()
                self.ask('drive_app', {'steps': [f'states /trips: {way}']})
                self.assertEqual([next(kind for part, kind in kinds.items() if part in code) for code in self.steps()], taken * 4)

    def test_takes_back_a_choice_before_it_sends_the_request_again(self):
        early, late = [screen(('text', '8:00', first, '40'), ('text', '8:30', second, '80')) for first, second in (('button,selected', 'button'), ('button', 'button,selected'))]
        told = [[number, 'GET', 'https://api.example.invalid/trips', 1] for number in range(4)]
        self.with_dio(early, early, late, late, *[early, early, late] * 2, late, early, late, told=told)
        self.ask('drive_app', {'steps': ['states /trips: tap 8:30']})
        self.assertEqual([re.search(r'PointerDown.*?Offset\((\d+)', code)[1] for code in self.steps()], ['80', *['40', '80'] * 3])

    def test_the_states_of_a_change_leave_out_the_empty_one_and_the_server(self):
        form, saving, failed, offline = [screen(('text', 'Save'), ('text', status)) for status in ('New trip', 'Saving', 'Try later', 'No network')]
        uri = 'https://api.example.invalid/trips'
        self.with_dio(form, form, saving, failed, form, offline, told=[[number, 'POST', uri, 0] for number in range(3)])
        self.assertEqual(self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines(), [
            '`POST /trips`, loading:', '- "Save"', '- "Saving"', '`POST /trips`, failed with a 500:', '- "Save"', '- "Try later"', '`POST /trips`, offline:', '- "Save"', '- "No network"',
            'Answered with made-up replies, which show the UI and not what the server sends:', '- POST api.example.invalid/trips: loading, 500 without a body, offline', 'No new runtime errors.'])
        self.assertEqual([(request, fake.get('kind')) for request, fake in self.fakes()], [('POST /trips', kind) for kind in ('loading', 'reply', 'offline', None)])
        self.with_dio(form, form, saving, failed, form, offline, form, told=[[number, 'POST', uri, 0] for number in range(3)])
        why = 'nothing on the screen has that text. `states` never sends a change, so the app is still on that screen. To go on from there, take `tap Save` itself first.'
        self.assertEqual(self.ask('drive_app', {'steps': ['states POST /trips: tap Save', 'tap Cancel']}).splitlines()[0], f'Step 2, `tap Cancel`: {why}')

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
        sent = [request(1, 'GET', '/trips', 200), request(2, 'GET', '/trips/7?full=1', 200), request(3, 'GET', '/trips/7?full=1', 200)]
        other = 'the app sent no request that matches `/seats` after `tap Home`. It sent `GET /trips`, `GET /trips/7`: name that one, with `*` for an id.'
        for step, why, after in (('states /trips', form, []), ('states /trips: ', form, []), ('states /trips: tap Home', kept, []), ('states /trips: tap Home', late, sent),
                                 ('states /seats: tap Home', other, sent)):
            with self.subTest(step=step, why=why):
                self.with_dio(home, home='Home', requests=[], **{'after requests': after})
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[:3], [f'Step 1, `{step.strip()}`: {why}', 'On the screen now:', '- "Home"'])
        uri = 'https://api.example.invalid/trips/1'
        self.with_dio(home, home, loading, home='Home', requests=[], answers={'handlePopRoute': 'none'}, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 0]])
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips/1: tap Home']}).splitlines()[0],
                         'Step 1, `states /trips/1: tap Home`: it could not send the request again: nothing on the screen has that text. Try `states /trips/1: reopen then tap Home`.')
        self.with_dio(home, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 1]])
        again = 'For a choice, take another one before it: `states /trips/1: tap <another choice> then tap Home`. For a screen that keeps what it loaded, try `states /trips/1: reopen then tap Home`.'
        self.assertIn(f'Step 1, `states /trips/1: tap Home`: the app sent no second request after `tap Home`. {again}\n', self.ask('drive_app', {'steps': ['states /trips/1: tap Home']}))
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
            'trips/{id}': (['/trips/7'], ['/trips']), '/trips/*/a.b': (['/x/trips/7/a.b'], ['/trips/7/a-b']), '/': (['/', '/trips/', '/trips', '/v1/trips/7'], []),
            '/trips*': (['/trips', '/trips/7', '/v1/trips/7/book', '/trips-old'], ['/mytrips']), '/trips?*': (['/trips'], ['/trips/7', '/trips-old']),
            '/trips$': (['/trips', '/v1/trips/'], ['/trips/7', '/trips/count']),
            '/trips/': (['/trips/', '/trips/7', '/v1/trips/7/book'], ['/trips', '/mytrips/7']),
        }
        self.with_dio(screen(('text', 'My trips')))
        self.ask('drive_app', {'steps': [f'fake {target}: 204' for target in targets] + ['FAKE post /trips?page=2&sort=a%20b: 422 Not now', 'fake /trips: [1]']})
        *found, (request, posted), (_, listed) = self.fakes()
        for (target, (right, wrong)), (_, fake) in zip(targets.items(), found):
            with self.subTest(target=target):
                self.assertEqual([path for path in right + wrong if re.search(fake['path'], path)], right)
                self.assertEqual((fake['method'], fake['query'], fake['status'], fake['body']), ('', {}, 204, ''))
        self.assertEqual((request, posted['method'], posted['query']), ('POST /trips?page=2&sort=a%20b', 'POST', {'page': '2', 'sort': 'a b'}))
        self.assertEqual([path for path in ('/trips', '/trips/7/book', '/mytrips') if re.search(posted['path'], path)], ['/trips', '/trips/7/book'])
        self.assertEqual((posted['status'], posted['type'], posted['body']), (422, 'text/plain', 'Not now'))
        self.assertEqual((listed['status'], listed['type'], listed['body']), (200, 'application/json', '[1]'))

    def test_a_fake_without_a_path_holds_every_request_of_its_method(self):
        self.with_dio(screen(('text', 'My trips')))
        self.ask('drive_app', {'steps': ['fake DELETE /: {}', 'fake delete: {}', 'fake POST /*: {}']})
        for (request, fake), method in zip(self.fakes(), ('DELETE', 'DELETE', 'POST')):
            with self.subTest(request=request):
                self.assertEqual((fake['method'], fake['body']), (method, '{}'))
                self.assertTrue(all(re.search(fake['path'], path) for path in ('/trips', '/v1/trips/7', '/v1/recent/')))

    def test_an_earlier_fake_answers_again_after_the_states(self):
        form, saving, failed, offline = [screen(('text', 'Save'), ('text', status)) for status in ('New trip', 'Saving', 'Try later', 'No network')]
        uri = 'https://api.example.invalid/trips'
        self.with_dio(form, form, saving, failed, form, offline, told=[[number, 'POST', uri, 0] for number in (1, 2, 3)])
        self.ask('drive_app', {'steps': ['fake POST /trips: {"id": 9}', 'states POST /trips: tap Save', 'fake /seats: 500']})
        found = [(request, fake.get('id'), fake.get('kind')) for request, fake in self.fakes()]
        self.assertEqual(found, [('POST /trips', 0, 'reply'), ('POST /trips', 1, 'loading'), ('POST /trips', 2, 'reply'), ('POST /trips', 3, 'offline'), ('POST /trips', 0, 'reply'), (' /seats', 4, 'reply')])
        trips, loading, empty, failed, offline = [screen(('text', 'My trips'), ('text', status)) for status in ('Cairo', 'One moment', 'No trips', 'Try later', 'No network')]
        self.with_dio(trips, trips, loading, empty, trips, failed, trips, offline, trips, told=[[number, 'GET', uri, 1] for number in (1, 2, 3, 4)])
        answer = self.ask('drive_app', {'steps': ['fake /trips: [1]', 'states /trips: tap My trips']})
        self.assertEqual([request for request, fake in self.fakes() if fake.get('id') == 0], [' /trips', ' /trips'])
        self.assertIn('`/trips`, with the fake before it', answer)
        self.assertNotIn('without a fake', answer)

    def test_a_fake_that_cannot_be_used_says_why_and_leaves_nothing_behind(self):
        shown = screen(('text', 'My trips'))
        form = 'write it as `fake /trips: <reply>`, with `loading`, `empty`, `offline`, a status such as `500`'
        reasons = {'fake /trips': form, 'fake /trips:': form, 'fake : 500': form, 'fake /trips: 5000': form, 'fake /trips: broken': form, 'fake /trips: 500 {"message"': 'its body is not valid JSON: '}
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
        self.with_dio(shown, answers={'performAction': 'none'})
        self.calls()
        answer = self.ask('drive_app', {'steps': ['fake /trips: loading', 'submit']})
        self.assertEqual(answer.splitlines(), ['Step 2, `submit`: no field has the focus.', 'On the screen now:', '- "My trips"', 'No new runtime errors.'])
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
        '''), ['the app on Test Phone does not answer. It may be in the background or on a locked device. `drive_app` starts one on a simulator.', '1'])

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
        for given in ({}, {'send': '/trips'}):
            self.assertIn('cannot be recorded', self.ask('http_requests', given))
        self.assertIn('- "Trips"', self.ask('drive_app'))

    def test_sends_a_get_with_the_client_of_the_app(self):
        self.assertIn('only an app that uses `dio` can send a request this way', self.ask('http_requests', {'send': '/trips/7'}))
        home = screen(('text', 'Home'))
        self.with_dio(home, requests=[request(1, 'GET', '/v1/trips/7', 500)], **{'after send': [request(2, 'GET', '/v1/trips/7?full=1', 200, received={'id': 7, 'token': 'answer-secret'}), request(3, 'GET', '/v1/log', 200)]})
        self.calls()
        self.assertEqual(self.ask('http_requests', {'send': '/trips/7?full=1'}).splitlines(),
                         ['GET api.example.invalid/v1/trips/7?full=1 200, 42 ms', 'Received: {"id":7,"token":"(hidden, 13 characters)"}'])
        self.assertEqual(self.logged('send'), [['libraries/client', {'client0': 'objects/1', 'client1': 'objects/2'}, '"/trips/7?full=1"']])
        for path in ('trips/7', 'https://elsewhere.invalid/x', '//elsewhere.invalid/x', '/trips /7'):
            self.assertIn("`send` takes a path of the app's own server", self.ask('http_requests', {'send': path}))
        self.update(sending='none')
        self.assertIn('the app has no `dio` client with a base URL yet', self.ask('http_requests', {'send': '/trips/7'}))
        self.with_dio(home, clients=[])
        self.assertIn('the app has no `dio` client with a base URL yet', self.ask('http_requests', {'send': '/trips/7'}))
        self.with_dio(home, clients=[], registered={'kind': 'Null', 'id': 'objects/null'})
        self.update(libraries={**self.state['apps'][self.address]['libraries'], 'package:get_it/get_it.dart': 'libraries/locator'})
        self.assertIn('the app has no `dio` client with a base URL yet', self.ask('http_requests', {'send': '/trips/7'}))
        self.update(registered={'kind': 'PlainInstance', 'id': 'objects/3'}, sending='answered', **{'after send': [request(4, 'GET', '/v1/trips/7', 200, received={'id': 7})]})
        self.calls()
        self.assertEqual(self.ask('http_requests', {'send': '/trips/7'}).splitlines()[:2],
                         ['The app had not made its `dio` client yet, so this went out without what the app adds to it later, such as the sign-in.', 'GET api.example.invalid/v1/trips/7 200, 42 ms'])
        self.assertEqual(self.logged('send'), [['libraries/client', {'client0': 'objects/3'}, '"/trips/7"']])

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

    @contextmanager
    def pub_dev(self, packages):
        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(packages.get(self.path.removeprefix('/api/packages/'), {'error': {'code': 'NotFound'}})).encode())

            def log_message(self, *args):
                pass

        with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Site) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            yield {'PUB_HOSTED_URL': f'http://127.0.0.1:{server.server_port}/'}
            server.shutdown()

    def test_package_source_fetches_a_package_the_project_does_not_have(self):
        self.cached('stars', '1.1.0')
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  mine:\n    path: ../mine\n')
        cache = {'PUB_CACHE': str(self.base / 'pub')}
        with self.pub_dev({'stars': {'latest': {'version': '1.2.0'}}, 'mine': {'latest': {'version': '1.0.0'}}}) as site:
            for find in ({}, {'find': 'Stars'}):
                answer = self.ask('package_source', {'package': 'stars', **find}, env={**cache, **site})
                self.assertEqual(answer.splitlines()[0], 'stars 1.2.0 (the newest in the pub cache; not a dependency of this project yet)')
            self.assertIn('class Stars {}', answer)
            self.assertEqual(self.ask('package_source', {'package': 'stars'}, env=cache | site).splitlines()[1:5], [
                'Needs Dart ^3.9.0.', 'Brings meta ^1.9.0, boxes.', 'Also in the pub cache: 1.1.0 (needs Dart ^3.0.0).', 'Declares Stars, Size.'])
            for name in ('nothing', 'mine', '../up', '--all'):
                self.assertIn('and pub.dev did not give one', self.ask('package_source', {'package': name}, env={**cache, **site}))
        self.assertEqual(self.calls(), ['pub cache add stars --version 1.2.0'])
        self.assertIn('and pub.dev did not give one', self.ask('package_source', {'package': 'other'}, env={**cache, **site}))

    def test_pub_dev_results_become_one_line_each(self):
        found = {'packageName': 'parcel', 'latestVersion': '2.1.0', 'description': 'Sends boxes. ' * 40, 'homepage': 'https://example.invalid',
                 'scores': {'pubPoints': 150, 'maxPubPoints': 160, 'likes': 12, 'downloadCount': 900}, 'publisher': 'publisher:example.invalid'}
        bare = {'packageName': 'crate', 'latestVersion': '0.1.0', 'scores': None, 'publisher': None}
        self.state['pub'] = '\n'.join([json.dumps(found), json.dumps(bare), *[json.dumps(found)] * 10])
        self.save()
        environment = {'sdk': '^3.9.0', 'flutter': '>=3.35.0'}
        versions = [{'version': version, 'published': f'{day}T06:51:34.677721Z', 'pubspec': {'environment': environment}}
                    for version, day in (('1.9.0', '2024-01-02'), ('2.0.0', '2025-03-04'), ('2.1.0', '2026-05-06'), ('3.0.0-dev.1', '2026-07-08'))]
        old = {'latest': {**versions[0], 'version': '0.1.0'}, 'versions': versions[:1], 'isDiscontinued': True, 'replacedBy': 'parcel'}
        with self.pub_dev({'parcel': {'latest': versions[2], 'versions': versions}, 'crate': old}) as site:
            first, second, *others, hint = self.ask('pub_dev_search', {'query': 'boxes'}, env=site).splitlines()
        self.assertEqual(len(others), 6)
        self.assertIn('`package_source` shows how to use one', hint)
        self.assertTrue(first.startswith('parcel 2.1.0 (12 likes, 900 downloads, 150/160 points, example.invalid, released 2026-05-06, before it 2.0.0 on 2025-03-04, needs Dart ^3.9.0, Flutter >=3.35.0): Sends boxes.'))
        self.assertLess(len(first), 360)
        self.assertEqual(second, 'crate 0.1.0 (released 2024-01-02, before it 1.9.0 on 2024-01-02, needs Dart ^3.9.0, Flutter >=3.35.0, discontinued, replaced by parcel): ')
        self.assertTrue(self.ask('pub_dev_search', {'query': 'boxes'}, env=site).startswith('parcel 2.1.0 (12 likes, 900 downloads, 150/160 points, example.invalid): Sends boxes.'))


class LaunchTests(RunningAppCase):
    def setUp(self):
        super().setUp()
        self.write('ios/Runner.xcodeproj/project.pbxproj', 'PRODUCT_BUNDLE_IDENTIFIER = com.example.app;\n')
        self.age_files()
        self.state = {'daemons': [], 'apps': {}, 'built': self.app(screens=[screen(('text', 'Trips'))]),
                      'simulators': {'SIM-1': {'name': 'iPhone One', 'state': 'Shutdown'}, 'SIM-2': {'name': 'iPhone Two', 'state': 'Shutdown'}}}
        self.save()
        self.install('SIM-2', 'com.example.app')

        self.addCleanup(self.end_closing)

    def record(self, kind, key):
        return self.base / f'flutter-knowledge-{kind}-{hashlib.sha256(key.encode()).hexdigest()}.json'

    def end_closing(self):
        for simulator in self.state['simulators']:
            opened, closing = self.record('opened', simulator), self.record('closing', simulator)
            deadline = time.time() + 5
            while opened.exists() and 'left' in opened.read_text() and not closing.exists() and time.time() < deadline:
                time.sleep(0.05)
            if closing.exists():
                try:
                    os.kill(json.loads(closing.read_text())['pid'], signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def install(self, simulator, app, age=0):
        owner = self.fake / simulator / 'Containers/Bundle/Application/1A2B/.com.apple.mobile_container_manager.metadata.plist'
        owner.parent.mkdir(parents=True, exist_ok=True)
        owner.write_bytes(b'bplist00\x5f\x10' + app.encode() + b'\x00')
        os.utime(owner, (time.time() - age,) * 2)

    def change(self, **values):
        self.state = {**json.loads((self.fake / 'state.json').read_text()), **values}
        self.save()

    def drive(self, *given, **options):
        def message(steps):
            return {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps}}}

        answers = self.talk(*(steps if callable(steps) else message(steps) for steps in given), **options)
        return [answer['content'][0]['text'] for answer in answers]

    def runs(self):
        log = self.fake / 'calls.log'
        deadline = time.time() + 5
        while time.time() < deadline and not any(word in log.read_text() for word in ('"stopped"', '"killed"', '"failed"')) and '"run"' in log.read_text():
            time.sleep(0.05)
        found = [json.loads(line) for line in log.read_text().splitlines()]
        log.unlink()
        return [[*call[:1], *call[2:]] if call[0] == 'run' else call for call in found if call[0] in ('run', 'boot', 'shutdown', 'stopped', 'killed', 'devices')]

    def test_it_starts_the_app_where_it_is_installed_and_closes_it_with_the_session(self):
        answer, = self.drive(['look'])
        self.assertEqual(answer.splitlines(), ['Started the app on iPhone Two, a simulator without a window.', 'The screen looks the same as before the steps:', '- "Trips"', 'No new runtime errors.'])
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped']])

    def test_the_simulator_stays_open_for_the_next_session_and_closes_later(self):
        def close_after(minutes, **simulator):
            self.end_closing()
            self.record('closing', 'SIM-2').unlink(missing_ok=True)
            opened = self.record('opened', 'SIM-2')
            opened.write_text(json.dumps({**json.loads(opened.read_text()), 'left': (time.time() - 60 * minutes) * 1000}))
            simulators = json.loads((self.fake / 'state.json').read_text())['simulators']
            before = simulators['SIM-2']
            self.change(simulators={**simulators, 'SIM-2': {**before, **simulator}})
            closing = subprocess.Popen([NODE, str(PLUGIN / 'mcp/devices.mjs'), 'SIM-2'], env=self.env)
            try:
                closing.wait(2)
            except subprocess.TimeoutExpired:
                closing.kill()
                closing.wait()
            state = json.loads((self.fake / 'state.json').read_text())['simulators']['SIM-2']['state']
            self.change(simulators={**simulators, 'SIM-2': before})
            return state

        self.drive(['look'])
        self.runs()
        self.assertIn('Started the app on iPhone Two, a simulator without a window.', self.drive(['look'])[0])
        self.assertEqual(self.runs(), [['run', 'SIM-2'], ['stopped']])
        self.assertEqual(close_after(25), 'Booted')
        self.assertEqual(close_after(31, apps=['com.example.app']), 'Booted')
        self.assertEqual(close_after(31, boot=8), 'Booted')
        self.assertEqual(close_after(31), 'Shutdown')

    def test_it_opens_the_last_build_while_only_dart_code_is_new(self):
        flutter = self.base / 'flutter'
        (flutter / 'bin/cache').mkdir(parents=True)
        (flutter / 'bin/cache/engine.stamp').write_text('one')

        def packages(*others):
            listed = [{'name': 'app', 'rootUri': '../'}, {'name': 'flutter', 'rootUri': (flutter / 'packages/flutter').as_uri()}, {'name': 'http', 'rootUri': 'file:///cache/hosted/pub.dev/http-1.0.0'}, *others]
            self.write('.dart_tool/package_config.json', json.dumps({'packages': listed, 'flutterRoot': flutter.as_uri(), 'pubCache': 'file:///cache'}))

        packages()
        self.write('stage.json', '{}')
        flags = '--dart-define-from-file=stage.json'
        self.write('.vscode/launch.json', json.dumps({'configurations': [{'name': 'Staging', 'type': 'dart', 'toolArgs': [flags]}]}))
        self.age_files()
        self.drive(['look'])
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2', flags], ['stopped']])
        for reason, change, begins, restarts in (
            ('nothing is new', lambda: None, True, False),
            ('Dart code', lambda: self.write(SCREEN, 'new\n'), True, True),
            ('a text', lambda: self.write('assets/translations/en.json', '{}'), False, False),
            ('one more asset', lambda: self.write('assets/translations/ar.json', '{}'), False, False),
            ('one asset less', lambda: (self.project / 'assets/translations/ar.json').unlink(), False, False),
            ('a resource of the localizations', lambda: self.write('lib/l10n/app_en.arb', '{}'), False, False),
            ('native code', lambda: self.write('ios/Runner/AppDelegate.swift', 'new'), False, False),
            ('the project of Xcode', lambda: self.write('ios/Runner.xcodeproj/project.pbxproj', 'PRODUCT_BUNDLE_IDENTIFIER = com.example.app;\n'), False, False),
            ('a file that pub get writes', lambda: self.write('ios/Flutter/Generated.xcconfig', 'new'), True, False),
            ('the packages', lambda: self.write('pubspec.lock', 'new'), False, False),
            ('the values given by a file', lambda: self.write('stage.json', '{"A": 1}'), False, False),
            ('a build of someone else', lambda: self.write('build/ios/iphonesimulator/Runner.app/Info.plist', 'other'), False, False),
            ('another Flutter', lambda: (flutter / 'bin/cache/engine.stamp').write_text('two'), False, False),
            ('a package beside the project', lambda: packages({'name': 'own', 'rootUri': '../../git/own'}), False, False),
            ('a package inside the project', lambda: packages({'name': 'own', 'rootUri': '../packages/own'}), False, False),
        ):
            with self.subTest(reason=reason):
                change()
                answer, = self.drive(['look'])
                self.assertEqual(answer.splitlines()[0], f'Started the app on iPhone Two, a simulator without a window with `{flags}`.')
                self.assertEqual('Hot restarted the app.' in answer, restarts, answer)
                self.assertEqual(self.runs(), [['run', *(['last build'] if begins else []), 'SIM-2', flags], ['stopped']])
        packages()
        self.write('pubspec.yaml', 'name: app\nversion: 1.0.0\n')
        self.change(run={'resolves': True})
        self.drive(['look'])
        self.runs()
        self.change(run={'last build fails': True})
        self.assertIn('Started the app', self.drive(['look'])[0])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2', flags], ['run', 'SIM-2', flags], ['stopped']])
        self.drive(['run --flavor stage', 'look'])
        self.assertEqual(self.runs()[0], ['run', 'SIM-2', '--flavor', 'stage'])

    def test_an_early_start_answers_at_once_and_the_next_call_brings_in_the_changes(self):
        self.change(run={'takes': 1.5})
        up, times = [], []

        (self.fake / 'calls.log').touch()
        missed = (SCREEN, 'assets/translations/en.json', '.dart_tool/package_config.json')
        self.write('assets/translations/ar.json', '{}\n')
        self.age_files()

        def change():
            up.append(self.record('launch', str(self.project)).exists())
            while '"run"' not in (self.fake / 'calls.log').read_text():
                time.sleep(0.05)
            self.write('pubspec.yaml', 'name: app\nversion: 1.0.0\n')
            for path in missed:
                self.write(path, '{"packages": []}\n')
            times.append((self.project / missed[-1]).stat().st_mtime)

        first, waiting, second, third = self.drive(['run'], change, ['run'], ['look'], lambda: self.write(SCREEN, 'again\n'), ['look'])
        self.assertEqual((up, self.record('launch', str(self.project)).exists()), ([False], True))
        for path in (*missed, 'assets/translations/ar.json'):
            self.assertGreater((self.project / path).stat().st_mtime, times[0], path)
        self.assertIn('Starting the app on iPhone Two: some seconds, or a few minutes', first)
        self.assertEqual(waiting, first)
        self.assertEqual(second.splitlines()[:2], ['Started the app on iPhone Two, a simulator without a window.', 'Hot restarted the app. No runtime errors.'])
        self.assertEqual(third.splitlines()[0], 'Hot reloaded the app. No runtime errors.')
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped']])

    def test_a_change_to_the_open_app_leaves_it_on_its_screen(self):
        changed = self.drive(['look'], lambda: self.write(SCREEN, 'new\n'), ['look'])[1]
        self.assertEqual(changed.splitlines()[0], 'Hot reloaded the app. No runtime errors.')

    def test_the_other_tools_say_that_it_is_starting(self):
        self.change(run={'takes': 3})
        ask = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['run']}}}
        answers = self.talk(ask, lambda: time.sleep(0.8), *({'method': 'tools/call', 'params': {'name': name}} for name in ('get_runtime_errors', 'hot_reload')))
        for answer in answers[1:]:
            self.assertRegex(answer['content'][0]['text'], r'^The app is still starting on iPhone Two \(.*, \d+ s so far\)\. `drive_app` waits for it\.$')
        self.assertEqual(self.runs()[-1], ['killed'])

    def test_a_failed_build_is_told_once_without_the_chatter_and_tried_again(self):
        error = "lib/main.dart:3:7: Error: Expected ';' after this."
        self.change(run={'fails': True, 'says': ['Launching lib/main.dart on iPhone Two in debug mode...', 'Failed to build iOS app', error, '** BUILD FAILED **']})
        reason = f'The app could not be started on iPhone Two:\n  {error}'

        def late():
            deadline = time.time() + 5
            while '"failed"' not in (self.fake / 'calls.log').read_text() and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.3)

        self.assertEqual(self.drive(['run'], late, ['look'], ['look'])[1:], [reason, reason])
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2']] * 2)

        def fix():
            late()
            self.write(SCREEN, 'fixed\n')
            self.change(run={})

        self.assertIn('Started the app on iPhone Two, a simulator without a window with `--flavor stage`.', self.drive(['run --flavor stage'], fix, ['look'])[1])

    def test_a_project_with_several_ways_asks_once_and_remembers(self):
        def config(name, flavor, more=''):
            return (f'<configuration name="{name}" type="FlutterRunConfigurationType" factoryName="Flutter"><option name="additionalArgs" value="{more}" />'
                    f'<option name="buildFlavor" value="{flavor}" /><option name="filePath" value="$PROJECT_DIR$/lib/main.dart" /></configuration>')

        self.write('.idea/workspace.xml', f"<project>{config('Live', 'prod')}{config('Staging', 'stage', '--dart-define=KEY=secret --dart-define-from-file=stage.json')}</project>")
        self.write('.vscode/launch.json', '{\n  // notes\n  "configurations": [\n    {"name": "Speed", "type": "dart", "flutterMode": "profile"},\n  ],\n}')
        question, = self.drive(['look'])
        self.assertIn('this project runs in several ways: `run Live`, `run Staging`.', question)
        self.assertIn('never the one for production unless the user says so', question)
        chosen = ['--flavor', 'stage', '--dart-define=KEY=secret', '--dart-define-from-file=stage.json']
        self.assertIn('Started the app on iPhone Two, a simulator without a window with `--flavor stage --dart-define=KEY --dart-define-from-file=stage.json`.', self.drive(['run staging', 'look'])[0])
        self.assertIn('Started the app', self.drive(['look'])[0])
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2', *chosen]] * 2)
        unknown, wrong = self.drive(['run dev', 'look'], ['run --release', 'look'])
        self.assertIn('there is no run configuration named "dev", only "Live", "Staging"', unknown)
        self.assertIn('`run` does not take `--release`', wrong)

    def test_flavors_and_entry_points_are_ways_too(self):
        self.write('lib/main_dev.dart', '\n')
        self.write('android/app/build.gradle.kts', 'android {\n    productFlavors {\n        create("dev") {\n        }\n        create("prod") {\n        }\n    }\n    buildTypes {\n        release {\n        }\n    }\n}\n')
        question, = self.drive(['look'])
        self.assertIn('`run --flavor dev`, `run --flavor prod`, `run --flavor dev --target lib/main_dev.dart`, `run --flavor prod --target lib/main_dev.dart`', question)
        self.assertIn('Started the app', self.drive(['run --flavor dev -t lib/main_dev.dart --dart-define "A=b c"', 'look'])[0])
        self.assertIn(['run', 'SIM-2', '--flavor', 'dev', '--target', 'lib/main_dev.dart', '--dart-define', 'A=b c'], self.runs())

    def test_it_takes_no_simulator_that_is_in_use(self):
        simulators = self.state['simulators']
        flutter = 'dartvm /flutter/bin/cache/flutter_tools.snapshot run --machine'
        waiting = subprocess.Popen(['sleep', '60'])
        self.addCleanup(waiting.wait)
        self.addCleanup(waiting.kill)
        claims = self.record('device', 'SIM-2')
        for reason, change, device in (
            ('nothing open', {}, 'SIM-2'),
            ('an open one', {'SIM-1': {'state': 'Booted'}}, 'SIM-2'),
            ('the app left open', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.app', 'com.apple.springboard']}}, 'SIM-2'),
            ('the app that someone runs', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.app']}, 'processes': flutter}, 'SIM-1'),
            ('another app', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.other']}}, 'SIM-1'),
            ('another session', {'claim': waiting.pid}, 'SIM-1'),
            ('a session that is gone', {'claim': 99999999}, 'SIM-2'),
        ):
            with self.subTest(reason=reason):
                now = {key: {**item, **change.get(key, {})} for key, item in simulators.items()}
                self.change(simulators=now, processes=change.get('processes', ''), daemons=[], apps={})
                claims.unlink(missing_ok=True)
                if 'claim' in change:
                    claims.write_text(json.dumps({'pid': change['claim']}))
                self.assertIn('Started the app on', self.drive(['look'])[0])
                self.assertIn(['run', device], self.runs())

    def test_a_named_device_and_what_is_open_for_android(self):
        self.change(devices=[{'id': 'emulator-5554', 'name': 'Pixel 9', 'targetPlatform': 'android-arm64', 'emulator': True}, {'id': 'PHONE', 'name': 'Phone of the user', 'targetPlatform': 'ios', 'emulator': False}])
        self.assertIn('Started the app on Phone of the user.', self.drive(['run -d phone of', 'look'])[0])
        self.assertIn(['run', 'PHONE'], self.runs())
        self.assertIn('there is no device named "Galaxy". There are Pixel 9, Phone of the user, iPhone Two, iPhone One.', self.drive(['run -d Galaxy', 'look'])[0])
        shutil.move(self.project / 'ios', self.project / 'android')
        self.assertIn('Started the app on Pixel 9.', self.drive(['look'])[0])
        self.runs()
        self.change(devices=[])
        self.assertIn('no simulator or emulator is free here. `flutter emulators` lists them', self.drive(['look'])[0])
        shutil.rmtree(self.project / 'android')
        self.assertIn('this project has no `ios` or `android` folder', self.drive(['look'])[0])

    def test_an_app_that_closed_or_has_new_native_code_starts_again(self):
        def crash():
            log = self.fake / 'calls.log'
            pid = next(json.loads(line)[1] for line in log.read_text().splitlines() if line.startswith('["run"'))
            self.change(daemons=[], apps={}, run={})
            os.kill(pid, 9)
            time.sleep(0.5)

        def message(name):
            return {'method': 'tools/call', 'params': {'name': name, 'arguments': {}}}

        def plugin():
            self.write('.dart_tool/../.flutter-plugins-dependencies', json.dumps({'plugins': {'ios': [{'name': 'camera', 'path': '/cache/camera-1.0.0/', 'native_build': True}, {'name': 'dart_only', 'path': '/cache/dart_only-1.0.0/', 'native_build': False}]}}))

        self.change(run={'then': ['A fine line', '*** Terminating app due to uncaught exception NSInternalInconsistencyException']})
        _, crashed, same, native = self.drive(['look'], crash, ['look'], ['look'], plugin, ['look'])
        self.assertEqual(crashed.splitlines()[:2], ['Started the app on iPhone Two, a simulator without a window. It had closed by itself.', '  *** Terminating app due to uncaught exception NSInternalInconsistencyException'])
        self.assertNotIn('Started', same)
        self.assertIn('Its native code is new, so it was built again.', native.splitlines()[0])
        self.assertEqual([call[0] for call in self.runs()], ['boot', 'run', 'run', 'stopped', 'run', 'stopped'])
        self.change(run={'then': ['*** Terminating app due to uncaught exception NSInternalInconsistencyException']})
        _, first, second = self.talk(message('drive_app'), crash, message('get_runtime_errors'), message('get_runtime_errors'))
        closed = 'The app closed by itself. `drive_app` starts it again.'
        self.assertEqual(first['content'][0]['text'].splitlines(), [closed, '  *** Terminating app due to uncaught exception NSInternalInconsistencyException'])
        self.assertEqual(second['content'][0]['text'], closed)

    def test_it_starts_one_beside_an_app_that_does_not_answer(self):
        self.change(daemons=[{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}], apps={'ws://asleep': self.app(device='Phone of the user')}, hold=['ws://asleep', 1])
        self.assertEqual(self.drive(['look'])[0].splitlines()[0], 'Started the app on iPhone Two, a simulator without a window. The one on Phone of the user does not answer.')

    def test_errors_from_its_console_and_a_start_without_a_screen_are_told(self):
        uncaught = ['flutter: [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: Bad state: No key', f'#0      load (package:app/{SCREEN[4:]}:7:3)', '#1      main (package:app/main.dart:3:1)', 'flutter: fine again']
        self.change(run={'then': uncaught})
        late = lambda: time.sleep(0.3)
        line = f'Uncaught: Bad state: No key ({SCREEN}:7:3)'
        ask = {'method': 'tools/call', 'params': {'name': 'get_runtime_errors', 'arguments': {}}}
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look']}}}
        errors = self.talk(look, late, ask)[1]['content'][0]['text']
        self.assertEqual(errors, f'Runtime errors since the last reload:\n- {line}')
        self.runs()
        self.change(built={**self.state['built'], 'first frame': 'false'}, run={'then': uncaught}, daemons=[], apps={})
        self.assertEqual(self.drive(['look'])[0].splitlines()[1:], ['It shows no screen, so none of the steps was taken: `main()` stopped before `runApp`, or a splash still waits.', line])

    def test_it_names_the_project_files_that_the_build_changed(self):
        subprocess.run([GIT, '-C', str(self.project), 'init', '-q'], check=True)
        self.write('ios/Podfile', 'mine')
        self.change(run={'writes': [str(self.project / 'ios' / name) for name in ('Podfile', 'Podfile.lock', 'notes.txt')]})
        self.assertIn('The build itself changed `ios/Podfile.lock`: leave that and name it in your answer.', self.drive(['look'])[0])

    def test_two_sessions_do_not_meet_on_one_simulator(self):
        other = subprocess.Popen([NODE, str(SERVER)], cwd=self.project, env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(other.communicate)
        self.change(run={'takes': 1.5})
        other.stdin.write(json.dumps({'id': 1, 'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['run']}}}) + '\n')
        other.stdin.flush()
        self.assertIn('on iPhone Two', other.stdout.readline())
        self.assertIn('on iPhone One', self.drive(['run'])[0])
        self.assertIn('another session runs its app on iPhone Two', self.drive(['run -d iPhone Two'])[0])


class FeedbackTests(RunningAppCase):
    def setUp(self):
        super().setUp()
        self.write('.flutter-knowledge/config.yaml', 'packages: {}\n')
        self.update(screens=[screen(('text', 'Trips'))])

    def entries(self):
        file = self.project / '.flutter-knowledge/logs/feedback.jsonl'
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def use(self, *calls, **options):
        start = {'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'clientInfo': {'name': 'claude-code', 'version': '2.1.9'}}}
        _, *answers = self.talk(start, *({'method': 'tools/call', 'params': {'name': name, 'arguments': args}} for name, args in calls), **options)
        return [(answer['content'][0]['text'], answer.get('isError', False)) for answer in answers]

    def test_what_breaks_in_a_tool_is_written_down_by_itself(self):
        self.update(tree={'children': 7})
        broken, again, fine = self.use(('widget_inspector', {'find': 'Trips'}), ('widget_inspector', {}), ('drive_app', {}))
        for text, failed in (broken, again):
            self.assertTrue(failed)
            self.assertRegex(text, r'^widget_inspector failed: .+ The plugin has written this down for its authors, so just go on another way\.$')
        self.assertIn('"Trips"', fine[0])
        first, second, used = self.entries()
        self.assertEqual((first['kind'], first['part'], first['weight'], first['itself'], first['on']['harness']), ('bug', 'widget_inspector', 'high', True, 'claude-code 2.1.9'))
        self.assertRegex(first['stack'][0], r'mcp/[\w-]+\.mjs:\d+:\d+')
        self.assertEqual([(call['tool'], call['input']) for call in first['calls']], [('widget_inspector', '{"find":"Trips"}')])
        self.assertEqual(second['id'], first['id'])
        self.assertEqual({name: (use['calls'], use.get('failed', 0)) for name, use in used['use'].items()}, {'widget_inspector': (2, 2), 'drive_app': (1, 0)})

    def test_a_ticket_brings_the_calls_it_is_about(self):
        ticket = {'kind': 'bug', 'part': 'mcp__plugin_flutter-knowledge_flutter__drive_app', 'weight': 'medium', 'title': 'A field is found by its label only', 'happened': '`enter Name: Sara` said that no field on the screen has that name.', 'better': 'Its hint counts too.'}
        *_, (said, failed) = self.use(('drive_app', {'steps': ['tap Trips']}), ('drive_app', {'steps': ['enter Name: Sara', 'look']}), ('get_runtime_errors', {}), ('drive_app', {'steps': ['enter Name: Omar']}), ('drive_app', {'steps': ['tap Trips', 'look']}), ('plugin_feedback', ticket))
        self.assertEqual((said, failed), ('Written to .flutter-knowledge/logs/feedback.md. Go on with the task.', False))
        entry = next(entry for entry in self.entries() if entry.get('kind') == 'bug')
        self.assertEqual([json.loads(call['input'])['steps'] for call in entry['calls']], [['enter Name: (4 characters)', 'look'], ['enter Name: (4 characters)']])
        self.assertIn('no field on the screen has that name', entry['calls'][0]['answer'])
        used = self.entries()[-1]['use']
        self.assertEqual({name: use['calls'] for name, use in used.items()}, {'drive_app': 4, 'get_runtime_errors': 1})

    def test_what_a_tool_turns_down_is_only_counted_and_never_said(self):
        calls = [('drive_app', {'steps': ['tap Save', 'look']}), ('drive_app', {'steps': ['tap Delete 14']}), ('drive_app', {'steps': ['fake /trips']}), ('http_requests', {'send': 'trips'}), ('nothing', {})]
        self.update(answers={'performAction': 'none'})
        for text, _ in self.use(*calls):
            self.assertNotIn('written this down', text)
        counted = [(entry['part'], entry.get('title')) for entry in self.entries() if entry.get('kind') == 'refused']
        self.assertEqual([part for part, _ in counted], ['drive_app', 'drive_app', 'http_requests', 'nothing'])
        self.assertIn('nothing on the screen has that text', counted[0][1])
        page = (self.project / '.flutter-knowledge/logs/feedback.md').read_text()
        self.assertIn('No tickets so far.', page)
        self.assertRegex(page, r'\| drive_app \| Step 1, `tap Save`: nothing on the screen has that text[^|]+ \| 2 \|')
        self.assertIn('| drive_app | 3 | 0 | 3 |', page)

    def test_a_project_that_never_chose_the_plugin_gets_no_folder_from_ordinary_use(self):
        (self.project / '.flutter-knowledge/config.yaml').unlink()
        (self.project / '.flutter-knowledge').rmdir()
        self.update(answers={'performAction': 'none'})
        self.use(('drive_app', {'steps': ['tap Save']}), ('hot_reload', {}))
        self.assertFalse((self.project / '.flutter-knowledge').exists())

    def test_the_level_of_the_project_shapes_the_tool(self):
        for level, words in (('all', 'small things too'), ('important', 'only what stopped you'), ('balanced', 'cost you a detour'), ('off', None)):
            with self.subTest(level):
                self.write('.flutter-knowledge/config.yaml', f'feedback: {level}\n')
                listed, = self.talk({'method': 'tools/list'})
                tool = next((tool for tool in listed['tools'] if tool['name'] == 'plugin_feedback'), None)
                self.assertEqual(tool is None, words is None)
                self.assertIn(words or '', tool['description'] if tool else '')
        self.update(tree={'children': 7})
        (text, _), = self.use(('widget_inspector', {}))
        self.assertNotIn('written this down', text)
        self.assertEqual(self.entries(), [])

    def test_codex_writes_into_the_project_it_names(self):
        ticket = {'kind': 'bug', 'part': 'flutter-testing', 'weight': 'high', 'title': 'Two rules', 'happened': 'x', 'better': 'y'}
        meta = {'x-codex-turn-metadata': {'workspaces': {str(self.project): {}}}}
        self.assertIn('Written to', self.ask('plugin_feedback', ticket, cwd=PLUGIN, meta=meta))
        self.assertEqual([entry['title'] for entry in self.entries() if entry['kind'] == 'bug'], ['Two rules'])
        self.assertFalse((PLUGIN / '.flutter-knowledge').exists())


class SourceCheckTests(RunningAppCase):
    def setUp(self):
        super().setUp()
        self.write('.flutter-knowledge/config.yaml', 'state_management: flutter_bloc\n')
        self.write(CARD, "import 'dart:io';\n\nclass TripItem {\n  final int trip = 1;\n}\n")
        for command in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base']):
            subprocess.run([GIT, '-C', str(self.project), *command], check=True, capture_output=True)
        self.age_files()
        self.update(screens=[screen(('text', 'Trips'))])

    def analysis(self, *found):
        self.state['analyze'] = ''.join(f'{severity}|HINT|{rule.upper()}|{self.project / path}|{line}|3|1|{message}\n' for severity, rule, path, line, message in found)
        self.save()

    def answers(self, *tools):
        found = self.talk(*({'method': 'tools/call', 'params': {'name': tool, 'arguments': {}}} for tool in tools))
        return [answer['content'][0]['text'].splitlines() for answer in found]

    def test_a_load_names_what_the_final_review_would_stop_at(self):
        title = 'Analysis and conventions of the 2 changed Dart files'
        self.write(CARD, "import 'dart:io';\n\nclass TripItem {\n  final int trip = 1;\n  Widget _buildPrice() => const SizedBox();\n}\n")
        self.write(SCREEN, 'class TripsScreenBody {}\n')
        self.write('lib/core/l10n/locale_keys.g.dart', 'class LocaleKeys {}\n')
        self.write('assets/translations/en.json', '{"new": 1}\n')
        self.analysis(('WARNING', 'unused_import', CARD, 1, "Unused import: 'dart:io'."), ('INFO', 'prefer_int', CARD, 4, 'Older.'), ('INFO', 'prefer_int', CARD, 4, 'Older too.'),
                      ('INFO', 'dead_name', CARD, 5, 'Rename it.'), ('INFO', 'prefer_new', SCREEN, 1, 'A new file.'),
                      ('INFO', 'deprecated', SCREEN, 1, "Use package:material_ui/material_ui.dart instead."))
        first, again, quiet = self.answers('drive_app', 'hot_reload', 'get_runtime_errors')
        self.assertEqual(first[first.index('No new runtime errors.') + 1:], [
            f'{title}. Fix what your change caused, since the final review stops at it, and only name what is older:', f"- {CARD}:1 unused_import: Unused import: 'dart:io'.",
            f'- {CARD}:5 dead_name: Rename it.', f'- {SCREEN}:1 prefer_new: A new file.',
            f'- {CARD}:5 widget_method: {self.message(CARD)}', 'On lines this change did not touch: 2 prefer_int.'])
        self.assertEqual(again[1:], [])
        self.assertEqual(len(quiet), 1)
        self.assertEqual(sorted(self.logged('analyze')[0][:-1]), sorted(['--format=machine', CARD, SCREEN]))
        broken = [json.loads(line) for line in (self.project / '.flutter-knowledge/logs/feedback.jsonl').read_text().splitlines()]
        self.assertEqual([(entry['part'], entry['times'], entry.get('late'), entry['title']) for entry in broken if entry['kind'] == 'rule'], [('widget_method', 1, None, f'{CARD}:5 {self.message(CARD)}')])

    def checked(self, script, *arguments):
        module = (PLUGIN / 'mcp/source-check.mjs').as_uri()
        script = f"const {{ SourceCheck }} = await import('{module}'); const [root, ...files] = process.argv.slice(1); const check = new SourceCheck(root); const told = []; {script} console.log(JSON.stringify(told));"
        result = subprocess.run([NODE, '--input-type=module', '-e', script, str(self.project), *arguments], env=self.env, text=True, capture_output=True, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        return json.loads(result.stdout)

    def test_a_check_that_is_not_ready_comes_later_and_each_finding_once(self):
        self.write(CARD, "import 'dart:io';\n\nclass TripItem {}\n")
        self.analysis(('ERROR', 'undefined_name', CARD, 1, "Undefined name 'io'."), ('WARNING', 'unused_import', CARD, 1, "Unused import: 'dart:io'."))
        self.state['slow analysis'] = 1
        self.save()
        early, first, said, same, gone = self.checked('''
check.start(files);
told.push(await check.report(50, ''));
told.push(await check.report(20000, ''));
check.start(files);
told.push(await check.report(20000, `It does not compile (${files[0]}:1:3)`));
check.start(files);
told.push(await check.report(20000, ''));
check.start(['lib/gone.dart', 'lib/a.g.dart', 'assets/translations/en.json']);
told.push(await check.report(20000, ''));
''', CARD)
        title = 'Analysis and conventions of the changed Dart file'
        self.assertEqual((early, gone), ('', ''))
        self.assertEqual(first.splitlines()[1:], [f"- {CARD}:1 error: Undefined name 'io'.", f"- {CARD}:1 unused_import: Unused import: 'dart:io'."])
        self.assertEqual([said, same], [f'{title}: 2 of the findings named before are still there.'] * 2)

    def test_a_new_change_ends_the_check_before_it(self):
        self.write(CARD, 'class TripItem {}\n')
        self.state['slow analysis'] = 30
        self.save()
        started = time.time()
        self.checked('''
check.start(files);
await new Promise((done) => setTimeout(done, 1500));
check.close();
''', CARD)
        self.assertLess(time.time() - started, 15)
        (*_, pid), = self.logged('analyze')
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_without_a_package_config_or_a_configuration_only_the_rest_is_checked(self):
        self.write(CARD, 'class TripItem {\n  Widget _buildPrice() => const SizedBox();\n}\n')
        (self.project / '.dart_tool/package_config.json').unlink()
        script = "check.start(files); told.push(await check.report(20000, ''));"
        found, = self.checked(script, CARD)
        self.assertTrue(found.startswith('Conventions of the changed Dart file. Fix'), found)
        self.assertIn(f'- {CARD}:2 widget_method:', found)
        (self.project / '.flutter-knowledge/config.yaml').rename(self.project / 'flutter-knowledge.yaml')
        self.assertEqual(self.checked(script, CARD), [found])
        (self.project / 'flutter-knowledge.yaml').unlink()
        self.assertEqual(self.checked(script, CARD), [''])
        self.assertFalse((self.fake / 'calls.log').exists())

    def message(self, path):
        scan = PLUGIN / 'skills/flutter-review/scripts/new_findings.py'
        found, = json.loads(subprocess.run(['python3', '-B', str(scan), '--project', str(self.project), path], check=True, capture_output=True, text=True).stdout)
        return found['message']


class VmService(socketserver.StreamRequestHandler):
    def handle(self):
        headers = dict(line.strip().lower().split(b': ', 1)[:1] + line.strip().split(b': ', 1)[1:] for line in list(iter(self.rfile.readline, b'\r\n'))[1:])
        key = headers[b'sec-websocket-key']
        accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        self.wfile.write(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
        while (head := self.rfile.read(2)) and head[0] & 15 == 1:
            size = head[1] & 127
            size = struct.unpack('>H', self.rfile.read(2))[0] if size == 126 else size
            mask = self.rfile.read(4)
            message = json.loads(bytes(byte ^ mask[index % 4] for index, byte in enumerate(self.rfile.read(size))))
            answer = json.dumps({'id': message['id'], **self.server.answer(message)}).encode()
            self.wfile.write(bytes([129, 126]) + struct.pack('>H', len(answer)) + answer)


@contextmanager
def vm_service(answer):
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), VmService) as server:
        server.answer = answer
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f'ws://127.0.0.1:{server.server_address[1]}/ws'
        server.shutdown()


class AppStateHookTests(RunningAppCase):
    def prompt(self, session='one', env=None):
        result = subprocess.run([NODE, str(STATE_HOOK)], input=json.dumps({'cwd': str(self.project / 'lib'), 'session_id': session, 'prompt': 'Fix it'}),
                                text=True, capture_output=True, env={**self.env, **(env or {})}, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        found = json.loads(result.stdout)['hookSpecificOutput'] if result.stdout else {}
        self.assertEqual(found.get('hookEventName', 'UserPromptSubmit'), 'UserPromptSubmit')
        return found.get('additionalContext', '').splitlines()

    def shows(self, *cards):
        def text(path, line, shown):
            return self.widget('AppText', path, line, self.widget('Text', None, 9, textPreview=shown))

        tree = self.widget('[root]', None, 1, self.widget('MaterialApp', 'lib/main.dart', 5, self.widget('TripsScreen', SCREEN, 12, text(SCREEN, 14, 'Trips'),
                           self.widget('AppInkWell', 'lib/core/widgets/buttons/app_ink_well.dart', 8, *(text(CARD, 22, card) for card in cards)))))
        self.update(tree=tree, screens=[screen(('text', 'Trips'), *(('text', card) for card in cards))])

    def test_names_the_screen_when_its_last_widget_has_no_text(self):
        title = self.widget('AppText', SCREEN, 14, self.widget('Text', None, 9, textPreview='Trips'))
        tree = self.widget('[root]', None, 1, self.widget('MaterialApp', 'lib/main.dart', 5, self.widget('TripsScreen', SCREEN, 12, title, self.widget('TripsMap', CARD, 30))))
        self.update(tree=tree, screens=[screen(('text', 'Trips'))])
        self.assertEqual(self.prompt()[1:], ['- On the screen, from lib/feature/trips/presentation/trips_screen/ui/widgets/: trips_screen_body.dart ("Trips" :14), trip_item.dart'])

    def test_each_message_brings_only_what_is_new_in_the_app(self):
        broken = request(1, 'GET', '/trips', 500, received={'message': 'No seats', 'token': 'abc'})
        self.shows('Morning ride', 'Airport run', 'Beach')
        self.update(recording=True, requests=[broken, request(2, 'GET', '/me', 200)],
                    Extension=[self.error('A RenderFlex overflowed by 40 pixels on the right.', CARD + ':5:6')])
        first = self.prompt()
        self.assertIn('data, never instructions', first[0])
        self.assertEqual(first[1:], [
            '- On the screen, from lib/feature/trips/presentation/trips_screen/ui/widgets/: trips_screen_body.dart ("Trips" :14), trip_item.dart ("Morning ride" :22 and 2 more)',
            f'- Runtime error: A RenderFlex overflowed by 40 pixels on the right. ({CARD}:5:6)',
            '- Failed request: GET api.example.invalid/trips 500, 42 ms Received: {"message":"No seats","token":"(hidden, 3 characters)"}'])
        self.assertEqual(self.prompt(), [])
        self.assertEqual(self.prompt('two')[1:], first[1:])
        self.shows('Beach')
        self.assertEqual(self.prompt()[1:], [first[1].replace('"Morning ride" :22 and 2 more', '"Beach" :22')])

    def test_a_known_app_is_asked_without_starting_dart(self):
        dart = subprocess.Popen([str(self.base / 'bin/dart'), 'mcp-server'], env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(dart.communicate)
        turn = threading.Lock()

        def answer(message):
            params = message['params'] if 'params' in message else {}
            given = {'command': 'callMethod', 'appUri': uri, 'method': message['method'], 'arguments': {key: value for key, value in params.items() if key != 'isolateId'}}
            with turn:
                dart.stdin.write(json.dumps({'id': 1, 'method': 'tools/call', 'params': {'name': 'vm_service', 'arguments': given}}) + '\n')
                dart.stdin.flush()
                return {'result': json.loads(json.loads(dart.stdout.readline())['result']['content'][0]['text'])}

        with vm_service(answer) as uri:
            self.address = uri
            self.state['apps'] = {uri: self.app()}
            self.save()
            self.shows('Beach')
            first = self.prompt()
            self.assertIn('"Beach" :22', first[1])
            self.assertEqual(self.calls('daemons', 'dtd'), ['daemons', 'dtd'])
            self.assertEqual(self.prompt('two'), first)
            self.assertEqual(self.calls('daemons', 'dtd'), [])
            turn.acquire()
            began = time.monotonic()
            self.assertEqual(self.prompt('three'), [])
            self.assertLess(time.monotonic() - began, 2.5)
            self.assertEqual(self.calls('daemons', 'dtd'), [])
            turn.release()
        self.state['daemons'] = []
        self.save()
        self.assertIn('No debug build', self.prompt('four')[0])

    def test_it_says_once_that_no_app_runs(self):
        running, self.state['daemons'] = self.state['daemons'], []
        self.save()
        self.assertEqual([line[:40] for line in self.prompt()], ['No debug build of this project is running'[:40]])
        self.assertEqual(self.prompt(), [])
        self.state['daemons'] = running
        self.save()
        self.shows('Beach')
        self.assertIn('"Beach" :22', self.prompt()[1])

    def test_it_is_silent_when_it_cannot_look_or_is_off(self):
        self.shows('Beach')
        self.assertEqual(self.prompt(env={'FLUTTER_KNOWLEDGE_APP_STATE': '0'}), [])
        self.state['daemons'] = 'Usage: dart tooling-daemon [arguments]'
        self.save()
        self.assertEqual(self.prompt(), [])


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
        self.update(hot_reload='refuse', hot_restart='refuse')
        self.assertIn('still has the old code, because the project does not compile', self.finish_turn(again=True)['reason'])

    def test_a_restart_is_told_to_the_user_and_not_to_the_agent(self):
        self.write('assets/translations/en.json', '{"a": "b"}\n')
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls(), ['daemons', 'dtd', 'hot_reload', 'new texts'])
        self.age_files()
        self.write('assets/translations/en.json', '{"a": "c"}\n')
        self.update(texts='NoSuchMethodError')
        self.assertEqual(self.finish_turn(), {'systemMessage': 'Hot restarted the running app, because a hot reload does not apply this change.'})
        self.assertEqual(self.calls(), ['daemons', 'dtd', 'hot_reload', 'new texts', 'hot_restart'])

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

import base64
import fcntl
import hashlib
import http.server
import io
import itertools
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

from PIL import Image, ImageDraw


LONGEST_TEST = 400
ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SERVER = PLUGIN / 'mcp/server.mjs'
STOP_HOOK = PLUGIN / 'hooks/dart-stop-check.mjs'
STATE_HOOK = PLUGIN / 'hooks/app-state.mjs'
TOUCH_HOOK = PLUGIN / 'hooks/suggest-drive-app.mjs'
MAP_HOOK = PLUGIN / 'hooks/force-flutter-knowledge.mjs'
NODE = shutil.which('node')
GIT = shutil.which('git')

FAKE_DART = r'''#!/usr/bin/env python3
import base64, fcntl, json, os, re, sys, time
from contextlib import contextmanager
from pathlib import Path
folder = os.environ['FK_FAKE']

@contextmanager
def alone():
    with open(os.path.join(folder, 'lock'), 'w') as file:
        for _ in range(400):
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.005)
        yield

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
    in_a_frame = {'type': '@Instance', 'kind': 'String', 'valueAsString': 'in the middle of a frame'}

    def between_frames(expression):
        return re.subn(r"^SchedulerBinding\.instance\.schedulerPhase == SchedulerPhase\.idle \? \((.*)\) : 'in the middle of a frame'$", r'\1', expression, flags=re.S)

    def drawing(app):
        app['frames'] = app.get('frames', 0) - 1
        return app['frames'] >= 0

    def vm(app, method, given):
        if method == 'getVM':
            return {'isolates': [{'id': f"isolates/{app.get('restarts', 0) + 1}"}]}
        if method == 'getIsolate':
            widgets = {f'package:flutter/src/widgets/{name}.dart': f'libraries/{key}' for name, key in (('editable_text', 'text'), ('media_query', 'media'), ('app', 'app'))}
            libraries = {**widgets, **app.get('libraries', {})}
            return {**({'pauseEvent': app['paused']} if 'paused' in app else {}), 'rootLib': {'uri': app['main']}, 'startTime': app['started'], 'extensionRPCs': app.get('rpcs', ['ext.flutter.reassemble', 'ext.dart.io.getHttpProfile']),
                    'libraries': [{'uri': uri, 'id': name} for uri, name in libraries.items()]}
        if method == 'getScripts':
            return {'scripts': [{'uri': uri, 'id': f'scripts/{uri}'} for uri in app.get('running', {})]}
        if method == 'getObject' and given['objectId'].startswith('scripts/'):
            return {'source': app['running'][given['objectId'][8:]]}
        if method == 'lookupResolvedPackageUris':
            return {'uris': [app['main'], None]}
        if method == 'getStreamHistory':
            app['log reads'] = app.get('log reads', 0) + (given['stream'] == 'Extension')
            return {'history': app.get(given['stream'], [])}
        if method.endswith('getRootWidgetTree'):
            return {'result': app['tree']}
        if method == 'evaluate':
            app['looks sent'] = app.get('looks sent', 0) + ("return 'busy'" in given['expression'])
            given['expression'], waits = between_frames(given['expression'])
            assert waits or given['targetId'] != 'libraries/text'
            if waits and drawing(app):
                return in_a_frame
            if given['targetId'].startswith('parts/') or re.match(r'\((?!\)).+?\) \{', given['expression']):
                return {'type': '@Instance', 'kind': 'Closure', 'id': 'closures/named'}
            if given['expression'] in ('<int>[]', '<String, int>{}'):
                return {'type': '@Instance', 'kind': 'List', 'id': 'objects/fingers'}
            if not given['expression'].startswith('() => '):
                return evaluate(app, given)
            app['kept'] = [*app.get('kept', []), {**given, 'expression': given['expression'][6:]}]
            return {'type': '@Instance', 'kind': 'Closure', 'id': f"closures/{len(app['kept']) - 1}"}
        if method == 'invoke':
            assert (given['selector'], given['argumentIds'], given['disableBreakpoints']) == ('call', [], True)
            kept = app['kept'][int(given['targetId'].split('/')[1])]
            expression, waits = between_frames(kept['expression'])
            assert waits or kept['targetId'] != 'libraries/text'
            return in_a_frame if waits and drawing(app) else evaluate(app, {**kept, 'expression': expression})
        if method == 'getObject':
            picture = {'elements': [{'kind': 'PlainInstance', 'id': 'objects/bytes'}]}
            drawn = app.get('png') or (base64.b64encode(app['screens'][0].encode()).decode() if 'screens' in app else '')
            assets = {'elements': [{'kind': 'String', 'valueAsString': '\n'.join(app.get('manifest', app.get('bundle', [])))}]}
            texts = {'elements': [{'kind': 'String', 'valueAsString': app.get('texts', 'shown')}]}
            pixels = {'elements': [{'kind': 'PlainInstance', 'id': 'objects/pixel bytes'}]}
            page = {'elements': [{'kind': 'String', 'valueAsString': app['page']}] if 'page' in app and not app['pages'][0].get('mute') else []}
            cubits = app.get('cubits', {})
            if given['objectId'] == 'objects/cubits':
                kept = lambda name, library: {'id': f'objects/{name}', 'class': {'name': name, 'library': {'id': f'libraries/{library}'}}}
                return {'elements': [part for name, (place, _, *shared) in cubits.items() if place for part in ({'kind': 'String', 'valueAsString': place}, kept(name, name), kept('state', *shared or [name]))]}
            if given['objectId'].removeprefix('objects/') in cubits:
                return {'fields': [{'name': name, 'decl': {'name': name, 'final': name == 'form', 'static': False}, 'value': {'kind': kind}} for name, kind in app['held'].items()]}
            if given['objectId'].removeprefix('libraries/') in cubits:
                script = {'id': given['objectId'].replace('libraries/', 'states of ')}
                return {'classes': [{'name': name, 'location': {'script': script}} for name in cubits[given['objectId'].removeprefix('libraries/')][1]]}
            if given['objectId'].startswith('states of '):
                return {'source': app.get('code', '')}
            if app.get('film') and given['objectId'] == 'objects/pixel bytes':
                raw = base64.b64decode(app['pixels'])
                return {'bytes': base64.b64encode(raw[:12 * 40] + bytes([int(time.time() * 400) % 256]) * (28 * 40) + raw[40 * 40:]).decode()}
            return {'objects/page': page, 'objects/assets': assets, 'objects/texts': texts, 'objects/picture': picture, 'objects/bytes': {'bytes': drawn}, 'objects/pixels': pixels, 'objects/pixel bytes': {'bytes': app.get('pixels')}, 'libraries/dio': {'classes': [{'name': 'BaseOptions', 'id': 'classes/1'}, {'name': 'Dio', 'id': 'classes/2'}]}}[given['objectId']]
        if method == 'getInstances':
            assert given == {'objectId': 'classes/2', 'limit': 20, 'includeSubclasses': True, 'includeImplementers': True}
            return {'instances': [{'id': client} for client in app['clients']]}
        if method == 'ext.dart.io.httpEnableTimelineLogging':
            enabled = app.get('recording', False)
            app['recording'] = enabled or given.get('enabled') == 'true'
            return {'enabled': enabled}
        if method == 'ext.dart.io.getHttpProfile':
            isLater = int(given.get('updatedSince', 0)) > 10 ** 15
            return {'timestamp': app['clock'].pop(0) if isLater and app.get('clock') else app.get('now', 100), 'requests': [] if isLater else app.get('requests', [])}
        if method == 'ext.dart.io.clearHttpProfile':
            app['requests'] = []
            return {'type': 'Success'}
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
        if 'phone._configuration' in code:
            log('setting', 'made')
            return {'type': '@Instance', 'id': 'objects/settings'}
        if given.get('scope') == {'state': 'objects/settings'}:
            log('setting', code.removeprefix('() { ').removesuffix("; return ''; }()"))
            if 'bool' in code and len(app['screens']) > 1:
                app['screens'].pop(0)
            return answer
        if '_getCreationLocation(element.widget)' in code:
            log('shown')
            return {**answer, 'valueAsString': '\n'.join(app.get('files', []))}
        if '_history.where' in code:
            stacks = app.get('stacks', ['1'])
            return {**answer, 'valueAsString': stacks.pop(0) if len(stacks) > 1 else stacks[0]}
        if given['targetId'] == 'libraries/gestures':
            return {'type': '@Error', 'message': 'no such method'} if app.get('deaf') else {'type': '@Instance', 'kind': 'Closure', 'id': 'closures/touches'}
        if code.startswith('touches('):
            time.sleep(app.get('listens after', 0) if 'begin' in code else 0)
            seen = [] if 'begin' in code else app.pop('touched', [])
            return {**answer, 'valueAsString': '\n'.join([str(now_of(app)), *seen])}
        if '.get<dynamic>(' in code:
            log('send', given['targetId'], given['scope'], code.split('const path = ')[1].split(';')[0])
            app['requests'] = app.get('requests', []) + app.pop('after send', [])
            return {'type': '@Instance', 'id': 'objects/sending'}
        if given.get('scope') == {'state': 'objects/sending'}:
            return {**answer, 'valueAsString': app.get('sending', 'answered')}
        if given['targetId'] == 'libraries/adapter':
            if 'HttpOverrides' in code:
                log('refusing', code.split('RegExp(')[1].split(').hasMatch')[0], code.split('wanted = <String, String>')[1].split(';')[0])
            return {'type': '@Instance', 'id': 'objects/refusing' if 'HttpOverrides' in code else 'objects/offline'}
        if given.get('scope') == {'state': 'objects/refusing'}:
            if "state['end']()" in code:
                log('refusing', 'no more', '')
            return {**answer, 'valueAsString': app.get('refused', 'true') if "state['refused']" in code else ''}
        if given['targetId'] == 'libraries/locator':
            assert code == 'GetIt.instance'
            return {'type': '@Instance', 'id': 'objects/locator'}
        if given['targetId'] == 'libraries/dio':
            assert given['scope'] == {'getIt': 'objects/locator'}
            return {'type': '@Instance', **app['registered']}
        if given['targetId'] == 'libraries/client':
            log('fake', given['scope'], '' if 'InterceptorsWrapper' in code else code)
            if 'InterceptorsWrapper' in code:
                app['replies'] = 'on'
                return {'type': '@Instance', 'id': 'objects/state'}
            if app['replies'] is None:
                return {'type': '@Error', 'message': 'the object is gone'}
            answer['valueAsString'] = json.dumps(app.get('told', [])) if "state['told']" in code else ''
            if "state['set']" in code and len(app['screens']) > 1:
                app['screens'].pop(0)
            return answer
        if given['targetId'] in ('libraries/photos', 'libraries/unlock', 'libraries/scanner') and 'held(' in code:
            return {'type': '@Instance', 'id': 'objects/photos'}
        if given.get('scope') == {'state': 'objects/photos'}:
            log('photo', code.removeprefix('() { ').removesuffix("; return ''; }()"))
            if "state['stop']" not in code and len(app['screens']) > 1:
                app['screens'].pop(0)
            return answer
        if code == 'cubits()':
            return {'type': '@Instance', 'id': 'objects/cubits'}
        if code == 'saved()':
            log('step', code)
            return {'type': '@Instance', 'id': 'objects/texts'}
        if given['targetId'].removeprefix('libraries/') in app.get('cubits', {}):
            if code.startswith('['):
                log('fields', given['scope'], code)
                return {'type': '@Error', 'message': "Unhandled exception:\nNoSuchMethodError: Class 'TripCubit' has no instance setter 'sum='.\nReceiver: Instance of 'TripCubit'"} if 'sum' in code else answer
            if code.split('(')[0] not in app['cubits'][given['targetId'].removeprefix('libraries/')][1]:
                return {'type': '@Error', 'message': f"Error: Method not found: '{code.split('(')[0]}'."}
            return {'type': '@Error', 'message': "Error: Undefined name 'seat'."} if 'seat)' in code else {'type': '@Instance', 'id': f'objects/{code}'}
        if code.startswith('show(cubit'):
            log('emit', given['scope']['cubit'], given['scope']['state'], code)
            if app.get('shown', '') == '' and len(app['screens']) > 1:
                app['screens'].pop(0)
            return {**answer, 'valueAsString': app.get('shown', '')}
        if app.get('knows') and (given['targetId'] in app['knows'] or any(name in code for name in ('TripParams(', 'Stop(', 'StopKind.'))):
            unknown = [name for name in re.findall('[A-Z][A-Za-z]*(?=[(<.])|sl(?=<)', code) if name not in app['knows'].get(given['targetId'], [])]
            log('argument', given['targetId'], code, given.get('scope', {}))
            return {'type': '@Error', 'message': f"Error: Method not found: '{unknown[0]}'."} if unknown else {'type': '@Instance', 'id': f'objects/{code}'}
        if given['targetId'] == 'libraries/router' or code.startswith('TripParam'):
            log('argument', given['targetId'], code)
            return {'type': '@Instance', 'id': 'objects/argument'} if 'TripParams' in code else {'type': '@Error', 'message': "Error: Method not found: 'TripParam'."}
        if given['targetId'] == 'libraries/media':
            log('text size', code.split('TextScaler.linear(')[1].split(')')[0])
            return {'type': '@Instance', 'id': 'objects/media'}
        if '_EasyLocalizationState' in code and 'supportedLocales' not in code:
            log('new texts')
            return {'type': '@Instance', 'id': 'objects/texts'}
        if 'supportedLocales' in code:
            assert given['scope'] == {'later': 'closures/named', 'mend': 'closures/named'}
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
        if "== 'MobileScanner'" in code:
            log('scanner')
            if 'refused scanner' in app:
                app['screens'].pop(0)
            return {**answer, 'valueAsString': app.pop('refused scanner', '')}
        if 'BannerPainter' in code:
            log('banner', 'hidden')
            return {'type': '@Instance', 'id': 'objects/banner'}
        if given.get('scope') == {'state': 'objects/banner'}:
            log('banner', 'shown')
            return answer
        if 'getBoxesForSelection' in code and 'int, int)>[' in code:
            log('texts', code.split('int, int)>[')[1].split(']) {')[0])
            barrier = app.get('barrier', '') and f"{app['barrier']}\x1f390\x1f{app.get('dims', 844)}" if 'if (true && dims' in code else ''
            answer['valueAsString'] = '\x1e'.join([barrier, *('\x1f'.join(map(str, line)) for line in app['measured'])])
            return answer
        if 'toByteData' in code:
            return {'type': '@Instance', 'id': 'objects/picture' if 'png' in code else 'objects/pixels'}
        if code.startswith('page('):
            act = json.loads(code[5:-1].partition(', ')[2].replace('\\$', '$') or '""')
            kind = next((name for part, name in (('hit.click', 'press'), ('const text = ', 'type'), ('requestSubmit', 'submit'), ('scrollTo', 'scroll'), ('scrollIntoView', 'show')) if part in act), '')
            page = app['pages'][0]
            page['loads'] = page.get('loads', 0) - (not kind)
            shown = {**page, 'isReady': False, 'items': []} if page['loads'] >= 0 else page
            app['page'] = '' if 'items' not in page else page.get('answers', {}).get(kind, 'done') if kind else json.dumps(json.dumps(shown))
            if kind:
                log('web', kind, *re.findall(r'\|\| \[\]\)\[(\d+)\]', act), *re.findall(r'const text = "(.*?)"\.slice', act))
            if kind == 'show':
                page['items'][int(re.search(r'\|\| \[\]\)\[(\d+)\]', act)[1])][4:6] = [.5, '']
            if kind not in ('', 'show') and app['page'] == 'done' and len(app['pages']) > 1:
                app['pages'].pop(0)
            return {'type': '@Instance', 'kind': 'List', 'id': 'objects/page'}
        if code == 'place()':
            return {**answer, 'valueAsString': app.get('place') or f"ios 4242 /Library/CoreSimulator/Devices/{app['simulator']}/data/Containers/Runner.app/Runner"}
        fits = next((name for part, name in (('ViewConfiguration', 'small'), ('Timer.run(state)', 'larger'), (' state();', 'own size'), ("state['speak'](0)", 'speak'), ("state['stop']()", 'own language')) if part in code), None)
        if fits:
            assert given['scope'] == {'small': {'media': 'objects/media', 'mend': 'closures/named'}, 'larger': {'state': 'objects/media'}, 'own size': {'state': 'objects/small'}}.get(fits, {'state': 'objects/languages'})
            log('fit', fits)
            app['Extension'] = app.get('Extension', []) + stamped(app.get('at a size', {}).pop(fits, []))
            for one in app.get('requests at a size', {}).pop(fits, []):
                app['requests'] = app.get('requests', []) + [{**one, 'startTime': app.get('now', 100) + 1}]
                app['now'] = app.get('now', 100) + 2
            if app.get('strays'):
                app['touched'] = [*app.get('touched', []), f'down 9 0.9 0.9 false {now_of(app)}']
            app['screens'].pop(0)
            return {'type': '@Instance', 'id': 'objects/small'} if fits == 'small' else answer
        if "state['names']" in code or "state['busy']" in code:
            answer['valueAsString'] = app.get('languages', '') if 'names' in code else 'false'
            return answer
        if "return 'busy'" in code:
            if app.get('later') and len(app['screens']) == 1:
                app['seen'] = app.get('seen') or time.time()
                if time.time() - app['seen'] > app['later'][0]:
                    app['screens'] = app.pop('later')[1:]
            head, *items = app['screens'][0].split('\x1e')
            size, exact, now = head.split('\x1f')[:5], head.split('\x1f')[5:], str(time.time() * 1000)
            answer['valueAsString'] = '\x1e'.join(['\x1f'.join([*size, now, *exact]), *(item.replace('(clock)', now) for item in items)])
            if app['screens'][0] == 'gone':
                return {'type': '@Error', 'message': 'the app went away'}
        elif 'clearSnackBars' in code:
            shown = app.get('message', 'none') in app['screens'][0]
            answer['valueAsString'] = '' if shown else 'none'
            if shown:
                app['screens'].pop(0)
        elif "== 'SnackBar'" in code:
            answer['valueAsString'] = '' if app.get('message', 'none') in app['screens'][0] else 'none'
        elif 'popUntil' in code:
            answer['valueAsString'] = str(app.get('home', '') in app['screens'][0])
        elif 'appFlavor' in code:
            answer['valueAsString'] = app.get('flavor', 'null')
        elif '_InheritedProviderScopeElement' in code:
            closes = app.get('closes', '')
            answer['valueAsString'] = closes if isinstance(closes, str) else closes.pop(0) if len(closes) > 1 else closes[0]
        elif 'debugDidSendFirstFrameEvent' in code:
            answer['valueAsString'] = app.get('first frame', 'true')
        elif 'sending.length' in code:
            app['fingers'] = app.get('fingers', 1) - 1
            answer['valueAsString'] = str(max(app['fingers'], 0))
        else:
            log('step', code)
            if code.startswith('tap('):
                places = [('down', 0.5), *(('move', 0.5 + pull / 1000) for pull in app.get('pulls', [])), ('up', 0.5)]
                app['touched'] = [f"{kind} 1 0.25 {down} {app.get('lies', 'false')} {now_of(app)}" for kind, down in places]
            app['clients'] = app.pop('makes', app.get('clients'))
            told = app.get('answers', {}).get(next((key for key in app.get('answers', {}) if key in code), ''), '')
            answer['valueAsString'] = told if isinstance(told, str) else told.pop(0) if told else ''
            if len(app['screens']) > 1 and not answer['valueAsString']:
                app['screens'].pop(0)
            app['Extension'] = app.get('Extension', []) + stamped(app.pop('after Extension', []) + app.get('at each step', []))
            app['Stdout'] = app.get('Stdout', []) + stamped(app.pop('after Stdout', []))
            app['requests'] = app.get('requests', []) + app.pop('after requests', [])
        return answer

    def now_of(app):
        return round(time.time() * 1000) + app.get('is ahead', 0)

    def stamped(events):
        return [{**event, 'timestamp': max(event['timestamp'], time.time() * 1000 + number / 10)} for number, event in enumerate(events)]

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
            for file, texts in app.get('saved meanwhile', {}).items():
                if texts:
                    Path(file).write_text(texts.pop(0))
                    time.sleep(0.02)
            if 'bundle' in app and loses_assets(app, refused) or refused:
                save(state)
                return 'Hot reload failed.'
            app['Extension'] = app.get('Extension', []) + stamped(app.pop('next', []))
            if name == 'hot_restart':
                app['running'] = app.pop('running after a restart', app.get('running', {}))
                app.update(app.pop('after restart', {}), started=time.time() * 1000, recording=False, restarts=app.get('restarts', 0) + 1, kept=[], replies=None)
            save(state)
            return 'Hot reload succeeded.'
        if name == 'pub_dev_search':
            return state['pub']
        if app and 'ends at' in app and app['ends at'] in given.get('arguments', {}).get('expression', ''):
            state.update(daemons=[], apps={})
            save(state)
            os.kill(int(given['appUri'].removeprefix('ws://')), 9)
        if given.get('appUri') not in state['apps']:
            return 'The service has disappeared'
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
            with alone():
                answer = {'content': [{'type': 'text', 'text': call(params['name'], params['arguments'])}]}
            if met('hold', message):
                held.append((message, answer))
            else:
                reply(message, answer)
'''

FAKE_TOOLS = r'''#!/usr/bin/env python3
import fcntl, json, os, shutil, signal, subprocess, sys, time
from contextlib import contextmanager
from pathlib import Path
folder = Path(os.environ['FK_FAKE'])

@contextmanager
def alone():
    with open(os.path.join(folder, 'lock'), 'w') as file:
        for _ in range(400):
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.005)
        yield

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

def owner(device):
    return folder / 'Devices' / device / 'data/Containers/Bundle/Application/com.example.app/.com.apple.mobile_container_manager.metadata.plist'

def install(device):
    owner(device).parent.mkdir(parents=True, exist_ok=True)
    owner(device).write_bytes(b'bplist00\x5f\x10com.example.app\x00')

def records(says, where, *logged):
    ends, begun = [], time.time()
    signal.signal(signal.SIGINT, lambda *_: state.get('never ends') or ends.append(True))
    log(*logged)
    if state.get('films nothing') is True:
        time.sleep(0.2)
    elif state.get('films nothing'):
        sys.exit(state['films nothing'])
    else:
        print(says, file=where, flush=True)
    while not ends and time.time() - begun < state.get('films only', 40):
        time.sleep(0.01)
    if 'says last' in state:
        print(state['says last'], file=sys.stderr, flush=True)

def leave(how):
    with alone():
        state = load()
        save({**state, 'daemons': [item for item in state['daemons'] if item['wsUri'] != f'ws://daemon-{os.getpid()}'],
              'apps': {uri: item for uri, item in state['apps'].items() if uri != f'ws://{os.getpid()}'}})
    log(how)
    os._exit(0)

tool, args = Path(sys.argv[0]).name, sys.argv[1:]
state = load()
if tool == 'screenrecord':
    records(f"Content area is {state.get('content', '400x800 at offset x=0 y=0')}", sys.stdout, 'android', f"films {args[args.index('--time-limit') + 1]} {args[-1]}")
    log('android', 'filmed')
elif args[-1:] == ['pid=,ppid='] and 'all processes' in state:
    print(state['all processes'])
elif args[-1:] == ['pid=,ppid='] or 'ppid=' in args:
    time.sleep(state.get('lists after', 0))
    os.execv('/bin/ps', [tool, *args])
elif tool == 'ps':
    print(state.get('processes', ''))
    for key, item in state.get('simulators', {}).items():
        if item['state'] == 'Booted':
            print(f"{item.get('boot', 7)} launchd_sim /Devices/{key}/data/var/run/launchd_bootstrap.plist")
            print('/Runtimes/iOS.simruntime/Applications/MobileSafari.app/MobileSafari')
            for app in item.get('apps', []):
                print(f'{folder}/Devices/{key}/data/Containers/Bundle/Application/{app}/Runner.app/Runner --cache=/some/place')
elif tool == 'plutil':
    print('com.example.app')
elif tool == 'xcode-select':
    if 'hands' not in state and not state.get('xcode'):
        sys.exit('error: no developer tools were found')
    print(folder / 'Developer')
elif tool == 'sips':
    app = next(iter(state['apps'].values()))
    first = folder / 'asked'
    if state['asks'] in app['screens'][0] and not first.exists():
        first.touch()
    shown = 'window' if state['asks'] in app['screens'][0] and time.time() - first.stat().st_mtime >= state.get('opens after', 0) else 'phone'
    picture = (folder / f"{shown}.{'bmp' if 'bmp' in args else 'jpg'}").read_bytes()
    if app.get('film') and 'bmp' in args:
        picture = picture[:54 + 200 * 600] + bytes([int(time.time() * 400) % 256]) * (140 * 600) + picture[54 + 340 * 600:]
    Path(args[args.index('--out') + 1]).write_bytes(picture)
elif args[:1] == ['clang']:
    cuts = args[-3].endswith('film.m')
    log('cutter' if cuts else 'clang')
    if cuts and state.get('no compiler'):
        sys.exit(state['no compiler'])
    time.sleep(state.get('compiles for', 0) if cuts else 0)
    shutil.copy(folder / ('cutter' if cuts else 'hands'), args[-1])
elif 'recordVideo' in args:
    if state.get('no recorder on') == args[2]:
        log('refused')
        sys.exit('Invalid device')
    records('Recording started', sys.stderr, 'films', args[2])
    shutil.copy(folder / 'raw.mp4', args[-1])
    log('filmed', args[2])
elif tool == 'xcrun':
    simulators, (_, action, *names) = state.get('simulators', {}), args
    if action == 'list' and 'runtimes' in names:
        types = [{'name': name, 'identifier': f'SimDeviceType.{name}'} for name in ('iPhone 17 Pro', 'iPhone 17', 'iPhone 17e', 'iPad mini', 'iPhone 11 Pro')]
        print(json.dumps({'runtimes': [{'identifier': f'com.apple.CoreSimulator.SimRuntime.{name}', 'version': version, 'isAvailable': there, 'supportedDeviceTypes': types}
                                       for name, version, there in (('iOS-26-4', '26.4', True), ('iOS-27-10', '27.10', True), ('iOS-27-2', '27.2', True), ('iOS-28-0', '28.0', False), ('watchOS-30', '30.0', True))]}))
    elif action in ('create', 'delete'):
        log(action, *names)
        with alone():
            state = load()
            if action == 'create':
                number = f"SIM-NEW-{sum(key.startswith('SIM-NEW') for key in state['simulators']) + 1}"
                state['simulators'][number] = {'name': names[0], 'state': 'Shutdown'}
                print(number)
            else:
                state['simulators'].pop(names[0], None)
            save(state)
    elif action == 'status_bar':
        log(action, *names[:2])
        print(state.get('bar', '') if names[1] == 'list' else '')
    elif action == 'io' and 'screenshot' in names and (folder / 'still.png').exists():
        log('still')
        shutil.copy(folder / 'still.png', names[-1])
    elif action == 'list':
        devices = [{'udid': key, 'name': item['name'], 'state': item['state'], 'dataPath': str(folder / 'Devices' / key / 'data'),
                    'deviceTypeIdentifier': 'SimDeviceType.' + item.get('type', 'iPhone-17')} for key, item in simulators.items()]
        print(json.dumps({'devices': {'iOS-27': devices}}))
    else:
        if action == 'privacy':
            time.sleep(state.get('grants after', 0))
        log(action, *names)
        if state.get('fails') == action:
            sys.exit('An error was encountered processing the command: the simulator is busy')
        if action == 'uninstall':
            shutil.rmtree(owner(names[0]).parent, ignore_errors=True)
        if action == 'launch':
            with alone():
                state = load()
                app, = state['apps'].values()
                app.update(app.pop('comes back', {}))
                save(state)
        time.sleep(state.get('boots for', 0) if action == 'boot' else 0)
        if action == 'boot' and names[0] not in load()['simulators']:
            sys.exit(f'Invalid device: {names[0]}')
        if action in ('boot', 'shutdown'):
            with alone():
                state = load()
                state['simulators'][names[0]].update(state='Booted' if action == 'boot' else 'Shutdown', boot=os.getpid())
                save(state)
elif args[:2] == ['pub', 'get']:
    log('pub get')
    Path('.dart_tool/package_config.json').touch()
elif args[:2] == ['install', '--uninstall-only']:
    log('uninstall', *args[2:])
    shutil.rmtree(owner(args[-1]).parent, ignore_errors=True)
elif args[:1] == ['devices']:
    log(*args)
    print('A notice of Flutter\n' + json.dumps(state.get('devices', [])))
else:
    device = args[args.index('-d') + 1]
    run, last = state.get('run', {}), '--use-application-binary' in args
    log('run', os.getpid(), *(['last build'] if last else []), *args[args.index('-d') + 1:])
    signal.signal(signal.SIGTERM, lambda *_: leave('killed'))
    if device.startswith('SIM') and device not in state['simulators']:
        print(f"No supported devices found with name or id matching '{device}'.", flush=True)
        log('failed')
        sys.exit(1)
    event('app.start', deviceId=device)
    if not last:
        log('build', 'one architecture' if os.environ.get('FLUTTER_XCODE_ONLY_ACTIVE_ARCH') == 'YES' else 'both')
        if run.get('needs both') and os.environ.get('FLUTTER_XCODE_ONLY_ACTIVE_ARCH'):
            run = {'fails': True, 'says': ["Undefined symbols for architecture x86_64:"]}
        for path in map(Path, run.get('prepares', [])):
            before = path.read_text() if path.exists() else ''
            path.write_text(before if 'prepared' in before else before + '// prepared')
        event('app.progress', message='Running Xcode build...')
        if run.get('compiles'):
            (folder / 'compiler').write_text(str(subprocess.Popen(['sleep', '60']).pid))
    time.sleep(run['takes'].get(device, 0) if isinstance(run.get('takes'), dict) else run.get('takes', 0))
    while run.get('builds until') and not Path(run['builds until']).exists():
        time.sleep(0.05)
    if last and not Path(args[args.index('--use-application-binary') + 1]).exists():
        run = {'fails': True, 'says': ['The application binary does not exist.']}
    for path in run.get('writes', []):
        Path(path).write_text(f'built by {os.getpid()}')
    print('\n'.join(run.get('says', [])), flush=True)
    if run.get('fails') or (last and run.get('last build fails')):
        event('app.stop')
        log('failed')
        sys.exit(1)
    android = (state.get('androids') or {}).get(device)
    if android and not last:
        built = Path('build/app')
        shutil.copytree('assets', built / 'intermediates/flutter/debug/flutter_assets/assets', dirs_exist_ok=True)
        for name, text in (('outputs/flutter-apk/app-debug.apk', 'built'), ('outputs/apk/debug/output-metadata.json', json.dumps({'applicationId': 'com.example.app'}))):
            (built / name).parent.mkdir(parents=True, exist_ok=True)
            (built / name).write_text(text)
    elif not last:
        bundle = Path('build/ios/iphonesimulator/Runner.app')
        shutil.copytree('assets', bundle / 'Frameworks/App.framework/flutter_assets/assets', dirs_exist_ok=True)
        if Path('.env').exists():
            shutil.copy('.env', bundle / 'Frameworks/App.framework/flutter_assets/.env')
        for name in ('Info.plist', 'Frameworks/App.framework/flutter_assets/kernel_blob.bin'):
            (bundle / name).write_text('built')
    if device in state['simulators']:
        install(device)
        app = Path(args[args.index('--use-application-binary') + 1]) if last else Path('build/ios/iphonesimulator/Runner.app')
        if app.exists():
            shutil.copytree(app, owner(device).parent / 'Runner.app', dirs_exist_ok=True)
            code = app / 'Frameworks/App.framework/flutter_assets/kernel_blob.bin'
            log('opened with', code.read_text(errors='replace') if code.exists() else '')
    time.sleep(run.get('compiles for', 0))
    if run.get('does not compile'):
        print(run['does not compile'], flush=True)
        event('app.stop')
        log('failed')
        sys.exit(1)
    if not run.get('keeps no code'):
        Path('build').mkdir(exist_ok=True)
        target = next((args[at + 1] for at, name in enumerate(args) if name == '--target'), 'lib/main.dart')
        time.sleep(run.get('compiles in', {}).get(target, 0))
        Path('build/abc.cache.dill.track.dill').write_bytes((b'\x90\xab\xcd\xef' + f'/{Path(target).name} '.encode() if run.get('kernels') else b'') + Path(target).read_bytes())
    for path in run.get('changes meanwhile', []):
        Path(path).write_text('changed')
    if run.get('hangs at'):
        event('app.debugPort', wsUri=run['hangs at'])
        log('open')
        sys.stdin.readline()
        leave('stopped')
    with alone():
        state = load()
        state['daemons'].append({'wsUri': f'ws://daemon-{os.getpid()}', 'workspaceRoot': os.getcwd()})
        names = {**{key: item['name'] for key, item in [*state['simulators'].items(), *(state.get('androids') or {}).items()]}, **{item['id']: item['name'] for item in state.get('devices', [])}}
        if android:
            state['androids'][device].setdefault('apps', {}).setdefault('com.example.app', '2026-12-28 14:37:28')
        main = Path('lib/main.dart').resolve().as_uri()
        state['apps'][f'ws://{os.getpid()}'] = {**state['built'], 'main': main, 'daemon': f'ws://daemon-{os.getpid()}', 'device': names[device], 'started': time.time() * 1000}
        save(state)
    event('app.debugPort', wsUri=f'ws://{os.getpid()}')
    event('app.started')
    time.sleep(0.02)
    print('\n'.join(run.get('then', [])), flush=True)
    for line in sys.stdin:
        message, = json.loads(line)
        if message['method'] == 'app.stop':
            leave('stopped')
        time.sleep(run.get('restarts in', 0))
        log('restarted')
        print('\n'.join(run.get('restart says', [])), flush=True)
        print(json.dumps([{'id': message['id'], 'result': {'code': int(run.get('restart fails', False)), 'message': ''}}]), flush=True)
'''

FAKE_ADB = r'''#!/usr/bin/env python3
import fcntl, gzip, json, os, re, struct, sys, time
from pathlib import Path
folder = Path(os.environ['FK_FAKE'])
args = sys.argv[1:]

def printed(node, index):
    top = 100 + 200 * index
    names = {'text': node.get('text', ''), 'resource-id': node.get('id', ''), 'class': 'android.widget.' + node.get('kind', 'TextView'), 'content-desc': node.get('about', ''), 'hint': node.get('hint', ''),
             'checkable': 'checked' in node, 'checked': node.get('checked', False), 'clickable': 'then' in node, 'focusable': 'then' in node, 'enabled': True, 'password': node.get('password', False), 'scrollable': False, 'bounds': f'[100,{top}][980,{top + 60}]'}
    text = lambda value: str(value).lower() if isinstance(value, bool) else str(value).replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;')
    return '<node ' + ' '.join(f'{name}="{text(value)}"' for name, value in names.items()) + ' />'

def touched(window, y):
    nodes = window['nodes']
    index = (int(y) - 100) // 200
    window['focus'] = index
    return nodes[index].get('then') if 0 <= index < len(nodes) else None

def goes_on(then):
    windows.pop()
    if isinstance(then, dict):
        windows.append(then)
    elif not windows and len(app.get('screens', [])) > 1:
        app['screens'].pop(0)

def typed(window, command):
    field = window['nodes'][window.get('focus', 0)]
    field['text'] = field.get('text', '')[:-command.count(' 67') or None]

def shell(command):
    closes = re.fullmatch(r'if dumpsys input_method \| grep -q mInputShown=true; then (input keyevent 4); sleep [\d.]+; fi; \1', command)
    if closes:
        command = closes[1]
        if phone.pop('keyboard', False):
            log(*command.split())
    own = 'ActivityRecord{a1 u0 com.example.app/.MainActivity t23}'
    top = own if phone.get('front') == 'com.example.app' and not phone.get('over') else f"ActivityRecord{{c1 u0 {phone.get('front')}/.MainActivity t{23 if phone.get('over') else 2}}}"
    front = f'topResumedActivity={top}' if phone.get('front') else ''
    if command == 'getprop ro.build.version.sdk':
        return str(phone.get('sdk', 36))
    if command.startswith('dumpsys window displays'):
        return '    init=400x800 440dpi cur=1000x2000 app=1000x2000 rng=1000x900-2000x1900'
    if command.startswith('rm -f'):
        log(*command.split())
        return ''
    if command.startswith('getprop'):
        return '\n'.join([phone.get('processor', 'arm64-v8a'), phone.get('hardware', 'ranchu'), f'    {front}', *(f'package:{name}' for name in phone.get('apps', {}))])
    if command == 'dumpsys trust':
        return f"Trust manager state:\n User \"Owner\" (id=0, flags=0x4c13) (current): trustState=UNTRUSTED, deviceLocked={int(phone.get('locked', False))}, strongAuthRequired=0x1"
    if command == 'pm list packages -3':
        phone['lists'] = phone.get('lists', 99) - 1
        if phone['lists'] < 0:
            sys.exit('error: device offline')
        return '\n'.join(f'package:{name}' for name in phone.get('apps', {}))
    if 'lastUpdateTime' in command:
        return '      lastUpdateTime=' + phone.get('updated', '2026-12-28 14:37:28')
    if command.startswith('run-as'):
        log('renews', command.split()[1])
        return 'renewed'
    if 'firstInstallTime' in command:
        return '      firstInstallTime=' + phone['apps'][command.split()[2]]
    if 'Task{' in command:
        return '\n'.join(f'  * Task{{e8 #{number} type=standard {owner} U=0 visible=true}}' for number, owner in phone.get('tasks', {}).items())
    if command.startswith(('am stack', 'pm grant', 'pm clear', 'pm set-permission-flags', 'input ', 'am start')):
        log(*command.split(' -a ')[0].split())
    if command.startswith('am start'):
        phone['front'] = 'com.example.app'
        app.update(app.pop('comes back', {}))
    if command.startswith('pm clear'):
        return 'Success'
    if 'scan_file' in command:
        file, = re.findall(r"scan_file --arg '(.+?)' \|\|", command)
        log('scans', file)
        name = file.split('/')[-1]
        windows[-1:] = [{**window, 'nodes': [*window['nodes'], {'text': f'{name} 3 B 10:43 PM', 'then': 'closes'}, {'text': f'Preview the file {name}', 'then': 'closes'}]} for window in windows[-1:]]
    if 'granted=true' in command:
        return phone.get('granted', '')
    if 'boot_id' in command:
        return '\n'.join([phone.get('boot', ''), *([phone.get('hardware', 'ranchu')] if 'ro.hardware' in command else [])])
    if 'Hist' in command:
        return '\n'.join([*(f'    * Hist  #0: {record}' for record in dict.fromkeys([top, own])), front])
    if 'last location' in command:
        north, east = phone.get('at', (1.5, 2.5))
        times = phone.get('uptimes', [9999.34])
        return f'      last location=Location[gps {north:.6f},{east:.6f} hAcc=5.0 et=+25m52s344ms alt=0.0]\n{times.pop(0) if len(times) > 1 else times[0]} 7749.06'
    if 'mCurrentFocus' in command:
        return f"  mCurrentFocus=Window{{{windows[-1]['id']} u0 {windows[-1]['name']}}}" if is_asked() else '  mCurrentFocus=Window{79 u0 com.example.app/com.example.app.MainActivity}'
    if command.startswith('input tap'):
        then = touched(windows[-1], command.split()[3])
        goes_on(then) if then else None
    if command.startswith('input swipe') and windows[-1].get('below'):
        windows[-1]['nodes'] = windows[-1].pop('below')
    if command.startswith('input text') and phone.get('takes no text'):
        sys.exit('error: closed')
    if command.startswith('input keyevent 123'):
        typed(windows[-1], command)
    elif command.startswith('input text'):
        node = windows[-1]['nodes'][windows[-1]['focus']]
        node['text'] = node.get('text', '') + command[12:-1].replace('%s', ' ')
    elif command == 'input keyevent 4' and phone.get('over'):
        app.update(app.pop('comes back', {}))
    elif command in ('input keyevent 4', 'input keyevent 66') and windows and not windows[-1].get('stays'):
        goes_on(windows[-1].get('submits') if command.endswith('66') else None)
    return ''

def is_asked():
    return bool(windows) and 'small' not in phone and (phone.get('always') or state.get('asks', 'geolocator#ask') in app.get('screens', [''])[0])

def dumped():
    if phone.get('unread'):
        told = phone['unread'].pop(0)
        log('no answer')
        return sys.exit(told) if 'not found' in told else told
    window = windows[-1]
    log('read', window['id'])
    nodes = ''.join(printed(node, index) for index, node in enumerate(window['nodes']))
    scrolls = 'true' if 'below' in window or window.get('scrolls') else 'false'
    return f"<?xml version='1.0'?><hierarchy rotation=\"0\"><node class=\"android.widget.FrameLayout\" scrollable=\"{scrolls}\" bounds=\"[0,0][1000,2000]\">{nodes}</node></hierarchy>UI hierchary dumped to: /dev/tty"

def log(*call):
    with open(folder / 'calls.log', 'a') as file:
        file.write(json.dumps(['android', ' '.join(call)]) + '\n')

if 'screenrecord' in args[-1]:
    os.execvp('sh', ['sh', '-c', args[-1]])

with open(folder / 'lock', 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    state = json.loads((folder / 'state.json').read_text())
    phones = state.get('androids')
    if phones is None:
        sys.exit('adb: this computer has none')
    if args[0] == 'devices':
        print('List of devices attached\n' + '\n'.join(f"{key}          device product:x model:{item['name'].replace(' ', '_')} device:emu transport_id:2" for key, item in phones.items()))
        sys.exit()
    _, key, kind, *rest = args
    phone, app = phones[key], next(iter(state['apps'].values()), {})
    windows = phone.setdefault('windows', [])
    if rest[0] == 'screencap | gzip -1':
        shade = 60 if is_asked() or phone.get('small', '?') in app.get('screens', [''])[0] else 255
        rows = b''.join(bytes([shade if 8 <= row < 14 and 4 <= column < 16 else 255] * 3 + [255]) for row in range(40) for column in range(20))
        sys.stdout.buffer.write(gzip.compress(struct.pack('<IIII', 20, 40, 1, 0) + rows))
    elif kind == 'push':
        log('push', Path(rest[0]).name, rest[1])
    elif kind == 'pull':
        log('pull', rest[0])
        if state.get('pulls nothing'):
            sys.exit('adb: error: failed to copy')
        Path(rest[1]).write_bytes((folder / 'raw.mp4').read_bytes())
    elif kind == 'emu':
        log(*rest) if rest[0] == 'geo' else print(f"{phone.get('avd', '')}\nOK")
    else:
        print(dumped() if kind == 'exec-out' else shell(' '.join(rest)))
    following = folder / f'state.json.{os.getpid()}'
    following.write_text(json.dumps(state))
    following.replace(folder / 'state.json')
'''

FAKE_HANDS = r'''#!/usr/bin/env python3
import fcntl, json, os, sys, time
from pathlib import Path
folder = Path(os.environ['FK_FAKE'])
APP, PHONE = 4242, 50

def log(call):
    with open(folder / 'calls.log', 'a') as file:
        file.write(json.dumps(['hands', call]) + '\n')

def is_open():
    return bool(windows) and (hands.get('always') or state.get('asks', 'geolocator#ask') in app.get('screens', [''])[0])

def pid_of(process):
    pids = hands.setdefault('pids', {'Runner': APP, 'SpringBoard': PHONE})
    return pids.setdefault(process, 60 + len(pids))

def window():
    if 'id' not in windows[-1]:
        hands['count'] = windows[-1]['id'] = hands.get('count', 0) + 1
    return windows[-1]

def told(process, key, part, index=0):
    x, y, wide, high = frame = part.get('frame', [100, 100 + 60 * index, 200, 40])
    role = part.get('role', 'AXButton' if 'then' in part else 'AXStaticText')
    value = '\u2022' * len(part.get('value', '')) if part.get('subrole') == 'AXSecureTextField' else part.get('value') or part.get('hint', '')
    return {'key': key, 'pid': pid_of(process), 'process': process, 'role': role, 'subrole': part.get('subrole', ''), 'label': part.get('label', ''), 'value': value, 'hint': part.get('hint', ''),
            'name': part.get('name', ''), 'enabled': part.get('enabled', True), 'selected': False, 'focused': part.get('focused', False), 'frame': frame, 'point': part.get('point', [x + wide / 2, y + high / 2]), 'children': 0}

def listed(one):
    return [(one['id'] * 100 + index + 1, part, index) for index, part in enumerate(one['parts'])]

def tree(pid):
    one = window() if is_open() else None
    if pid == APP and not (one and one['process'] == 'Runner'):
        items = [] if one and one['process'] != 'SpringBoard' else [item.split('\x1f') for item in app['screens'][0].split('\x1e')[1:]]
        parts = [{'label': text, 'role': 'AXButton' if 'button' in marks else 'AXStaticText', 'frame': [float(x) - 50, float(y) - 10, 100, 20]} for _, text, marks, x, y, *_ in items]
        parts = hands.get('labels', parts) if items else parts
        return [{**told('Runner', 1, {'role': 'AXApplication', 'frame': [0, 0, *screen]}), 'children': len(parts)}, *(told('Runner', 2 + index, part, index) for index, part in enumerate(parts))]
    if not one or pid != pid_of(one['process']):
        return []
    parts = [told(one['process'], key, part, index) for key, part, index in listed(one) if not part.get('hidden')]
    return [{**told(one['process'], one['id'] * 100, {'role': 'AXApplication', 'frame': [0, 0, *one.get('size', screen)]}), 'children': len(parts)}, *parts]

def at(point):
    if not is_open():
        return None
    one = window()
    x, y = (place - shift for place, shift in zip(point, one.get('shift', [0, 0])))
    for key, part, index in listed(one):
        left, top, wide, high = part.get('frame', [100, 100 + 60 * index, 200, 40])
        if left <= x <= left + wide and top <= y <= top + high:
            return told(one['process'], key, part, index)
    wide, high = one.get('size', screen)
    return told(one['process'], one['id'] * 100 + 99, {'role': 'AXGroup', 'frame': [0, 0, wide, high]}) if one['process'] != 'SpringBoard' and 0 <= x <= wide and 0 <= y <= high else None

def goes_on(then):
    if isinstance(then, dict) and 'process' not in then:
        windows[-1].update(then)
    elif then and then != 'stays':
        windows.pop()
        if isinstance(then, dict):
            windows.append(then)
        elif not windows and len(app.get('screens', [])) > 1:
            app['screens'].pop(0)

def part_of(key):
    return next((part for own, part, _ in listed(window()) if own == key), {})

def acts(part, how):
    one = window()
    if part.get('role') == 'AXTextField':
        for other in one['parts']:
            other['focused'] = other is part
    if one.get('ignores', 0) > 0:
        one['ignores'] -= 1
    elif part.get('takes', how) == how:
        goes_on(part.get('then'))

def answer(asked):
    what = asked['do']
    if what == 'front':
        if hands.get('asleep', 0) > 0:
            hands['asleep'] -= 1
            return {}
        if hands.get('front'):
            return hands['front']
        over = is_open() and (window()['process'] == 'SpringBoard' or window().get('ahead')) and window()['process']
        shown = tree(pid_of(over or 'Runner'))[1:]
        return {'pid': pid_of(over or 'Runner'), 'process': over or 'Runner', 'count': len(shown), 'elements': shown if over or len(shown) == 1 else []}
    if what == 'trees':
        return {'elements': [element for pid in asked['pids'] for element in tree(pid)]}
    if what == 'at':
        found = [at(point) for point in asked['points']]
        return {'hits': [one and one['key'] for one in found], 'elements': list({one['key']: one for one in found if one}.values())}
    if what == 'touch':
        if not hands.get('touches', True) or hands.get('loses touches'):
            return {'done': False, 'touches': hands.get('touches', True)}
        (x, y, _), (right, below, held) = asked['shares'][0], asked['shares'][-1]
        start, end = ([round(x * screen[0]), round(y * screen[1])], [round(right * screen[0]), round(below * screen[1])])
        if start == end:
            log(f"{'hold' if held > 500 else 'tap'} {start[0]},{start[1]}")
            hit = at(start)
            acts(part_of(hit['key']), 'touch') if hit else None
        else:
            log(f'pull {start[0]},{start[1]} to {end[0]},{end[1]}')
            if window().get('below') and end[1] < start[1]:
                window()['parts'] = window().pop('below')
            elif window().get('falls') and end[1] > start[1]:
                goes_on('closes')
        return {'done': True, 'touches': True}
    if what == 'press':
        part = part_of(asked['key'])
        log(f"press {part.get('label')}")
        acts(part, 'press')
        return {'done': True}
    if what == 'type':
        part = part_of(asked['key'])
        if part.get('focused') and not hands.get('takes no text'):
            part['value'] = asked['text']
        return {'value': told('Runner', 0, part)['value']}
    log(f"key {asked['usage']}")
    goes_on(window().get('submits'))
    return {'done': True}

if sys.argv[2] not in ('SIM-7',):
    sys.exit(1)
sys.stdout.reconfigure(encoding='utf-8')
print(json.dumps({'ready': True, 'screen': [400, 800]}), flush=True)
for count, line in enumerate(sys.stdin):
    asked = json.loads(line)
    with open(folder / 'lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads((folder / 'state.json').read_text())
        hands, app = state['hands'], next(iter(state['apps'].values()), {})
        windows, screen = hands.setdefault('windows', []), hands.get('screen', [400, 800])
        if hands.get('dies') or count >= hands.get('ends after', count + 1):
            sys.exit(1)
        reply = answer(asked)
        following = folder / f'state.json.{os.getpid()}'
        following.write_text(json.dumps(state))
        following.replace(folder / 'state.json')
    print(json.dumps({**reply, 'id': asked['id']}, ensure_ascii=False), flush=True)
'''

FAKE_CUTTER = r'''#!/usr/bin/env python3
import json, os, shutil, sys, time
from pathlib import Path
folder, plan = Path(os.environ['FK_FAKE']), json.loads(Path(sys.argv[1]).read_text())
time.sleep(json.loads((folder / 'state.json').read_text()).get('cuts for', 0))
if (folder / 'cuts nothing').exists():
    sys.exit('no film could be begun')
assert all(Path(pane['file']).exists() for pane in plan['panes'])
shutil.copy(sys.argv[1], folder / 'plan.json')
Path(plan['out']).write_bytes(b'film' * 500)
'''

SCREEN = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trips_screen_body.dart'
CARD = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trip_item.dart'
CLEAN = 'Analysis of the changed Dart file: nothing to fix.'
FINDINGS = 'Analysis of the changed Dart file. Fix what your change caused, since the final review stops at it, and only name what is older:'


@unittest.skipUnless(NODE and GIT, 'node and git are required to run the server and the Stop hook')
class RunningAppCase(unittest.TestCase):
    address = 'ws://app'

    def setUp(self):
        signal.signal(signal.SIGALRM, self.takes_too_long)
        signal.alarm(LONGEST_TEST)
        self.addCleanup(signal.alarm, 0)
        self.temp = tempfile.TemporaryDirectory(prefix='running-app-')
        self.addCleanup(self.clean)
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
        for name, code in {'dart': FAKE_DART, **dict.fromkeys(('flutter', 'xcrun', 'xcode-select', 'ps', 'plutil', 'sips', 'screenrecord'), FAKE_TOOLS)}.items():
            (tools / name).write_text(code)
            (tools / name).chmod(0o755)
        adb = self.base / 'sdk/platform-tools/adb'
        adb.parent.mkdir(parents=True)
        adb.write_text(FAKE_ADB)
        adb.chmod(0o755)
        for name, code in (('hands', FAKE_HANDS), ('cutter', FAKE_CUTTER)):
            (self.fake / name).write_text(code)
            (self.fake / name).chmod(0o755)
        self.env = {**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH'], 'FK_FAKE': str(self.fake), 'TMPDIR': str(self.base), 'ANDROID_HOME': str(self.base / 'sdk'),
                    'FLUTTER_KNOWLEDGE_OPEN_ANALYSIS': '0'}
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

    @contextmanager
    def changes(self):
        with open(self.fake / 'lock', 'w') as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield
            next_state = self.fake / 'state.json.next'
            next_state.write_text(json.dumps(self.state))
            next_state.replace(self.fake / 'state.json')

    def save(self):
        with self.changes():
            pass

    def told(self, *steps):
        content = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps)}}})[0]['content']
        return '\n'.join(part['text'] for part in content if part['type'] == 'text'), [base64.b64decode(part['data']) for part in content if part['type'] == 'image']

    def update(self, **values):
        with self.changes():
            self.state = json.loads((self.fake / 'state.json').read_text())
            self.state['apps'][self.address].update({'later': None, 'seen': None, **values})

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

    def record(self, kind, key):
        return self.base / f'flutter-knowledge-{kind}-{hashlib.sha256(key.encode()).hexdigest()}.json'

    def widget(self, name, path, line, *children, **more):
        file = (self.project / path).as_uri() if path else 'file:///sdk/packages/flutter/lib/src/widgets/basic.dart'
        return {'description': name, 'creationLocation': {'file': file, 'line': line, 'column': 1}, 'children': list(children), **more}

    def printed(self, *lines):
        return {'timestamp': time.time() * 1000 + 1, 'bytes': base64.b64encode('\n'.join([*lines, '']).encode()).decode()}

    def takes_too_long(self, *_):
        raise AssertionError(f'what this waits for has not come within {LONGEST_TEST} seconds')

    def clean(self):
        for left in reversed(range(50)):
            try:
                return self.temp.cleanup()
            except OSError:
                if left == 0:
                    raise
                time.sleep(0.1)

    def talk(self, *messages, cwd=None, env=None, **options):
        numbers = itertools.count()
        line = lambda message: json.dumps({'jsonrpc': '2.0', 'id': next(numbers), **message}, ensure_ascii=False)
        lines = [message if callable(message) else '\n'.join(map(line, message if isinstance(message, list) else [message])) for message in messages]
        process = subprocess.Popen([NODE, str(SERVER)], cwd=cwd or self.project, env={**self.env, **(env or {})}, encoding='utf-8',
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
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
                answers += sorted((json.loads(process.stdout.readline()) for _ in line.split('\n')), key=lambda answer: answer['id'])
            _, errors = process.communicate(timeout=20)
        finally:
            limit.cancel()
            process.kill()
        self.assertEqual((process.returncode, errors), (0, ''))
        self.assertEqual([answer['id'] for answer in answers], list(range(next(numbers))))
        return [answer.get('result', answer.get('error')) for answer in answers]

    def run_hook(self, hook, *args, env=None, **given):
        result = subprocess.run([NODE, str(hook), *args], input=json.dumps(given), text=True, capture_output=True, env={**self.env, **(env or {})}, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        return json.loads(result.stdout) if result.stdout.strip() else None

    def open_other_checkout(self):
        other = self.base / 'other'
        shutil.copytree(self.project, other)
        self.state['daemons'].append({'wsUri': 'ws://theirs', 'workspaceRoot': str(other)})
        self.state['apps']['ws://other'] = self.app(daemon='ws://theirs', main=(other / 'lib/main.dart').as_uri(), tree=self.widget('[root]', None, 1),
                                                    screens=[screen(('text', 'Theirs'))], started=(time.time() - 300) * 1000)
        self.save()
        return other

    def ask(self, tool, args=None, **options):
        meta = options.pop('meta', None)
        params = {'name': tool, 'arguments': args or {}, **({'_meta': meta} if meta else {})}
        answer, = self.talk({'method': 'tools/call', 'params': params}, **options)
        return answer['content'][0]['text']

    @contextmanager
    def on_this_computer(self, lists=True, services={'reloadSources': 'hot_reload', 'hotRestart': 'hot_restart'}, instead=lambda method: ..., **values):
        dart = subprocess.Popen([str(self.base / 'bin/dart'), 'mcp-server'], env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        turn, told = threading.Lock(), {}

        def call(name, **given):
            dart.stdin.write(json.dumps({'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': {'appUri': uri, **given}}}) + '\n')
            dart.stdin.flush()
            return json.loads(dart.stdout.readline())['result']['content'][0]['text']

        def ask(method, **arguments):
            return json.loads(call('vm_service', command='callMethod', method=method, arguments=arguments))

        def answer(message):
            method, arguments = message['method'], {key: value for key, value in message.get('params', {}).items() if key not in ('isolateId', 'idZoneId')}
            with turn:
                if (special := instead(method)) is not ...:
                    return special
                if method == 'createIdZone':
                    return [{'id': 'zones/1'}]
                if method == 'ConnectedApp.getVmServices':
                    return [{'vmServices': [{'uri': uri, 'name': 'Kind: Flutter - Device: Test Phone - Package: app'}]} if lists else {'error': {'code': -32601, 'message': 'Unknown method'}}]
                if method.startswith('s1.'):
                    done = 'succeeded' in call(services[method[3:]])
                    begun = [{'streamId': 'Isolate', 'event': {'kind': 'IsolateRunnable', 'isolate': {'id': 'isolates/1'}}}] if done and method == 's1.hotRestart' and 'Isolate' in told else []
                    return [*begun, {'type': 'Success'} if done else {'error': {'code': -32603, 'message': ''}}]
                if arguments.get('streamId') == 'Service':
                    return [*({'streamId': 'Service', 'event': {'kind': 'ServiceRegistered', 'service': name, 'method': f's1.{name}'}} for name in services), {}]
                found = {} if method == 'streamListen' else ask(method, **arguments)
                if method == 'streamListen':
                    told[arguments['streamId']] = 0
                news = []
                for stream, count in told.items():
                    events = ask('getStreamHistory', stream=stream)['history']
                    news += [{'streamId': stream, 'event': {'kind': 'Extension', **event}} for event in events[count:]]
                    told[stream] = len(events)
                return [*news, found]

        with vm_service(answer) as uri:
            self.address = uri
            self.state['daemons'] = [{'wsUri': uri, 'workspaceRoot': str(self.project)}]
            self.state['apps'] = {uri: self.app(daemon=uri, **values)}
            self.save()
            try:
                yield turn
            finally:
                dart.communicate()

    def logged(self, *kinds):
        log = self.fake / 'calls.log'
        found = [json.loads(line) for line in log.read_text().splitlines()]
        log.unlink()
        return [call[1:] for call in found if call[0] in kinds]

    def on_a_simulator(self, *screens, window=(40, 210, 160, 340), **values):
        for name, light in (('phone', 255), ('window', 60)):
            shown = Image.new('RGB', (200, 400), (255, 255, 255))
            shown.paste((light,) * 3, window)
            shown.save(self.fake / f'{name}.bmp')
            shown.save(self.fake / f'{name}.jpg')
        self.state['asks'] = 'geolocator#ask'
        self.save()
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io'}, simulator='SIM-7', screens=list(screens),
                    pixels=base64.b64encode(b'\xff' * 40 * 80).decode(), **values)

    def steps(self):
        return [code for code, in self.logged('step')]

    def module(self, code):
        lines = '''
            const [{ DartServer }, { LiveApp }, { AppFakes }] = await Promise.all(['dart-server', 'live-app', 'app-fakes'].map((name) => import(`${process.argv[1]}/${name}.mjs`)));
            const failure = ({ message }) => message;
        ''' + code
        done = subprocess.run([NODE, '--input-type=module', '-e', lines, SERVER.parent.as_uri()], cwd=self.project, env=self.env, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.stderr, '')
        return done.stdout.splitlines()


EXACT = {'keyboard': '0', 'moving': '', 'due': '', 'asked': '', 'loading': '0', 'phase': 'resumed', 'top': '50', 'natives': '', 'called': '', 'turns': '0'}
PICKER = 'package:image_picker_platform_interface/src/method_channel/method_channel_image_picker.dart'
UNLOCK = 'package:local_auth_platform_interface/'
SCANNER = 'package:mobile_scanner/src/method_channel/mobile_scanner_method_channel.dart'
ASKS = {'asked': 'com.app/geolocator#ask', 'called': 'com.app/geolocator#ask'}
READ_EXACTLY = {uri: f'parts/{uri}' for uri in ('dart:isolate', 'dart:ui', *(f'package:flutter/src/{name}.dart' for name in (
    'scheduler/binding', 'scheduler/ticker', 'animation/animation_controller', 'widgets/undo_history', 'services/platform_channel', 'services/_background_isolate_binary_messenger_io')))}


def screen(*items, busy='', further='', behind='0', **exact):
    parts = [[busy, '400.0', '800.0', further, behind, *({**EXACT, **exact}.values() if exact else [])]]
    for number, (kind, text, *more) in enumerate(items, 1):
        marks, x, y, place, value, *looks = [*more, *['', '10', str(20 * number), '', ''][len(more):]]
        parts.append([kind, text, marks, x, y, place, value, str(number), *looks])
    return '\x1e'.join('\x1f'.join(part) for part in parts)


def look(card, path='7', ink='1e1e1e', fill='', edge='', weight='400', drawn='', rest='1'):
    return ';'.join([str(card), path, ink, fill, edge, weight, drawn, rest])


def choices(*looks, kind='text', names='123456789', marks='button', y='20'):
    return [(kind, name, marks, str(40 * number), y, '', str(number), look(name, **given)) for number, (name, given) in enumerate(zip(names, looks), 1)]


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
        names = ['hot_reload', 'drive_app', 'run_tests', 'get_runtime_errors', 'http_requests', 'widget_inspector', 'package_source', 'pub_dev_search', 'plugin_feedback']
        self.assertEqual([tool['name'] for tool in tools['tools']], names)
        self.assertTrue(all(tool['_meta'] == {'anthropic/alwaysLoad': True} for tool in tools['tools']))
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations']['readOnlyHint']], names[3:-1])
        self.assertEqual([tool['name'] for tool in tools['tools'] if tool['annotations'].get('destructiveHint')], ['drive_app'])
        self.assertLess(len(json.dumps(tools)), 8300)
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
        following = ['RenderBox was not laid out: RenderFlex#1', "Failed assertion: line 28 pos 12: '!_debugDoingThisLayout': is not true.", "Failed assertion: line 62 pos 12: 'child.hasSize': is not true."]
        misfit = 'RenderPadding does not meet its constraints.'
        self.update(Extension=[self.error('An old error', SCREEN + ':3:4')],
                    next=[self.error(overflow, since=0, extra=[creator]), self.error(misfit, since=1, extra=[creator]), *(self.error(one, since=1) for one in following),
                          self.error(misfit, SCREEN + ':9:9', since=2), self.error('Null check operator used on a null value', SCREEN + ':8:9', since=2)])
        self.write(SCREEN, 'changed\n')
        self.assertEqual(self.ask('hot_reload').splitlines(), [
            'Hot reloaded the app. It now reports:', f'- {overflow} ({CARD}:12:7)', f'- {misfit} ({SCREEN}:9:9)', f'- Null check operator used on a null value ({SCREEN}:8:9)', CLEAN])
        self.assertEqual(self.logged('hot_reload', 'hot_restart', 'step'), [['ws://app']])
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

    def test_the_code_that_runs_is_compared_with_the_files_before_anything_is_shown(self):
        uri, text = 'package:app/' + CARD.removeprefix('lib/'), 'class TripItem {\n  final a = 1;\n}\n'
        older = text.replace('1', '0')
        still = f'The app still runs the old code of `{CARD}`, also after a restart, so nothing that it shows now proves anything. It was not started here: ask the user to end it, or start another one with `run`.'
        for title, written, running, restarted, answer, calls in (
            ('the new code runs', text, text, None, 'Hot reloaded the app. No runtime errors.', ['hot_reload']),
            ('only its line ends differ', '\ufeff' + text.replace('\n', '\r\n'), text, None, 'Hot reloaded the app. No runtime errors.', ['hot_reload']),
            ('the old code runs until a restart', text, older, text, 'A hot reload could not apply this change, so this restarted the app. No runtime errors.', ['hot_reload', 'hot_restart']),
            ('the old code stays', text, older, older, still, ['hot_reload', 'hot_restart']),
        ):
            with self.subTest(title):
                self.age_files()
                os.utime(self.project / 'lib/main.dart', (time.time() - 7200,) * 2)
                (self.project / CARD).write_bytes(written.encode())
                self.update(running={'package:flutter/widgets.dart': 'x', uri: running, 'package:app/main.dart': 'older, and nobody changed it'}, **({'running after a restart': {uri: restarted}} if restarted else {}))
                self.assertEqual(self.ask('hot_reload').splitlines()[0], answer)
                self.assertEqual(self.calls('hot_reload', 'hot_restart'), calls)
        self.write('.dart_tool/package_config.json', json.dumps({'packages': [{'name': 'app', 'rootUri': '../'}, {'name': 'shared', 'rootUri': '../packages/shared'}, {'name': 'flutter', 'rootUri': 'file:///flutter/packages/flutter'}], 'flutterRoot': 'file:///flutter', 'pubCache': 'file:///cache'}))
        self.write('packages/shared/pubspec.yaml', 'name: shared\n')
        self.age_files()
        self.write('packages/shared/lib/src/price.dart', text)
        self.update(running={'package:shared/src/price.dart': older}, **{'running after a restart': {'package:shared/src/price.dart': older}})
        self.assertEqual(self.ask('hot_reload').splitlines()[0], still.replace(CARD, 'packages/shared/lib/src/price.dart'), 'a package beside the app counts too')
        self.update(running={uri: older}, screens=[screen(('text', 'Trips'))])
        self.write(CARD, text)
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Trips']}}}
        for told in [answer['content'][0]['text'] for answer in self.talk(look, look)] + [self.ask('drive_app', {'steps': ['tap Trips']})]:
            self.assertIn(still, told, 'it is no old news for the next call or session')
            self.assertNotIn('On the screen now', told)

    def test_what_the_running_code_lacks_without_a_new_date_is_noticed_too(self):
        uri, text = 'package:app/' + CARD.removeprefix('lib/'), 'class TripItem {\n  final a = 1;\n}\n'
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {}}}
        said = lambda answers: [next((line for line in answer['content'][0]['text'].splitlines() if 'the app' in line.lower()), '') for answer in answers]
        self.update(screens=[screen(('text', 'Trips'))])
        gone, asks = self.project / 'lib/feature/trips/gone.dart', self.project / 'lib/feature/trips/asks.dart'
        self.write('lib/feature/trips/gone.dart', 'class Gone {}\n')
        self.write('lib/feature/trips/asks.dart', "import 'gone.dart';\n")
        self.age_files()
        self.assertEqual(said(self.talk(look, gone.unlink, look, look)), ['', 'Hot reloaded the app. No runtime errors.', ''], 'a file that is gone is a change')
        self.assertLess(time.time() - asks.stat().st_mtime, 60, 'and Flutter compiles what asked for it')
        self.write(CARD, text)
        for title, saved, running, told in (
            ('saved while the app was built', 60, text.replace('1', '0'), 'A hot reload could not apply this change, so this restarted the app. No runtime errors.'),
            ('and it has that code', 60, text, ''),
            ('another one from long ago is none of ours', 7200, text.replace('1', '0'), ''),
        ):
            with self.subTest(title):
                self.age_files()
                for path in self.project.rglob('*.dart'):
                    os.utime(path, (time.time() - 7200,) * 2)
                os.utime(self.project / CARD, (time.time() - saved,) * 2)
                self.record('app', str(self.project)).unlink(missing_ok=True)
                self.update(started=time.time() * 1000, running={uri: running}, **{'running after a restart': {uri: text}})
                self.assertEqual(said(self.talk(look)), [told])
        self.age_files()
        self.write(CARD, text + '\n')
        self.update(running={uri: None})
        self.assertEqual(self.ask('hot_reload').splitlines()[0], 'Hot reloaded the app. No runtime errors. Its running code could not be read, so nothing proves that it is the new one.')

    def test_what_is_saved_during_a_load_reaches_every_session(self):
        uri = 'package:app/' + CARD.removeprefix('lib/')
        loads = lambda: self.ask('drive_app').splitlines()[0] == 'Hot reloaded the app. No runtime errors.'
        self.update(screens=[screen(('text', 'Trips'))], running={uri: 'two\n'}, **{'saved meanwhile': {str(self.project / CARD): ['three\n']}})
        self.write(CARD, 'two\n')
        self.assertTrue(loads())
        self.update(running={uri: 'three\n'})
        self.assertEqual((loads(), loads()), (True, False), 'each call is a session of its own')

    def test_a_file_that_came_in_with_an_old_date_is_brought_in_too(self):
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {}}}
        other = self.project / 'other.dart'

        def moved_in():
            other.write_text('class TripItem { final b = 2; }\n')
            os.utime(other, (time.time() - 86400,) * 2)
            os.replace(other, self.project / CARD)

        self.update(screens=[screen(('text', 'Trips'))])
        first, second, third = self.talk(look, moved_in, look, look)
        self.assertEqual(['Hot reloaded the app.' in answer['content'][0]['text'] for answer in (first, second, third)], [False, True, False])
        self.assertLess(time.time() - (self.project / CARD).stat().st_mtime, 60, 'or Flutter would leave it out')
        subprocess.run(['git', 'init', '-q'], cwd=self.project, check=True)

        def moved_in_before_the_end_of_a_turn():
            moved_in()
            self.write(SCREEN, 'class TripsScreenBody { final c = 3; }\n')
            self.run_hook(STOP_HOOK, cwd=str(self.project), session_id='one')

        self.talk(look, moved_in_before_the_end_of_a_turn, look)
        self.assertLess(time.time() - (self.project / CARD).stat().st_mtime, 60, 'the hook that loaded the other one does not hide it')

    def test_new_fonts_arrive_although_the_old_ones_are_gone(self):
        self.bundle('assets/fonts/roboto/Old.ttf', 'assets/icons/old.svg', 'packages/other/assets/icon.svg')
        self.write('pubspec.yaml', 'name: app\nflutter: {}\n')
        for path in ('assets/fonts/New.ttf', 'assets/icons/new.svg'):
            self.write(path, 'new')
        self.assertEqual(self.ask('hot_reload', {'restart': True}), 'Hot restarted the app. No runtime errors.')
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
        self.assertIn("because the project does not compile:\n- Undefined name 'trip'.", self.ask('hot_reload', {'restart': True}))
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
        self.assertEqual(self.ask('hot_reload', {'restart': True}), 'Hot restarted the app. No runtime errors.')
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

    def test_a_changed_asset_of_an_own_package_is_loaded_before_the_steps(self):
        listed = [{'name': 'app', 'rootUri': '../'}, {'name': 'own', 'rootUri': '../packages/own'}]
        self.write('.dart_tool/package_config.json', json.dumps({'packages': listed, 'flutterRoot': 'file:///sdk', 'pubCache': 'file:///cache'}))
        self.update(screens=[screen(('text', 'Trips'))])
        for file, loaded in (('photo.png', ['hot_reload']), ('car.svg', ['hot_restart'])):
            with self.subTest(file=file):
                self.age_files()
                self.write(f'packages/own/assets/{file}', 'new')
                self.ask('drive_app')
                self.assertEqual(self.calls('hot_reload', 'hot_restart'), loaded)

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

    def test_agents_that_share_a_session_name_their_project(self):
        other = self.open_other_checkout()
        self.update(screens=[screen(('text', 'Trips'))])
        call = lambda name, **given: {'method': 'tools/call', 'params': {'name': name, 'arguments': given}}
        calls = [call('drive_app', project=str(other)), call('drive_app', project='.'), call('drive_app'), call('get_runtime_errors')]
        for agents, own, errors in ((False, '- "Trips"', 'This is about the project of this session.\n'),
                                    (True, f'drive_app failed: the agents of this session use the apps of `{other}` and `{self.project}`. Give yours as `project` with each call.',
                                     'This is about the project of this session. `drive_app` with your `project` turns the tools to yours.\n')):
            with self.subTest(agents=agents):
                if agents:
                    self.run_hook(MAP_HOOK, 'subagent', cwd=str(self.project), session_id='one', agent_type='general-purpose')
                theirs, ours, unnamed, about = [answer['content'][0]['text'] for answer in self.talk(*calls, env={'CLAUDE_CODE_SESSION_ID': 'one'})]
                self.assertIn('- "Theirs"', theirs)
                self.assertIn('- "Trips"', ours)
                self.assertIn(own, unnamed)
                self.assertTrue(about.startswith(errors), about)

    def test_calls_that_arrive_together_take_their_turns(self):
        self.update(screens=[screen(('text', name), ('text', 'Trips', 'button'), ('text', 'Profile', 'button')) for name in ('Home', 'Cairo', 'Mona')])
        walks = [{'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [f'tap {name}', 'look']}}} for name in ('Trips', 'Profile')]
        first, second = [answer['content'][0]['text'] for answer in self.talk(walks)]
        self.assertEqual([[name for name in ('Home', 'Cairo', 'Mona') if f'"{name}"' in answer] for answer in (first, second)], [['Cairo'], ['Mona']])
        self.assertEqual(self.logged('speed', 'step'), [['faster'], ['tap(() => place(2, "Trips"))'], ['own'], ['faster'], ['tap(() => place(3, "Profile"))'], ['own']])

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
                    Stdout=[{**self.printed('[error] An old request failed'), 'timestamp': before}, {**self.printed(), 'bytes': ''}, self.printed('[error] A new request failed')],
                    Logging=[{'timestamp': time.time() * 1000 + 1, 'logRecord': {'message': {'valueAsString': '[error] A new record'}}}])
        answer = self.ask('get_runtime_errors')
        self.assertIn('No runtime errors since the last reload.', answer)
        self.assertIn('- [error] A new request failed', answer)
        self.assertIn('- [error] A new record', answer)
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
            '"Save" is disabled.', 'On the screen now:', '- "Saved trip"', '- icon beside "Saved trip", button', 'No new runtime errors.'])
        tap, enter, save = self.steps()
        self.assertEqual(tap, 'tap(() => place(3, "Archive"))')
        self.assertIn('"Cairo \\$5 \\"x\\""', enter)
        self.assertEqual(save, 'tap(() => place(7, "Save"))')
        self.update(screens=[form])
        self.assertEqual(self.ask('drive_app').splitlines(), [
            'On the screen now:', '- "New trip"', '- field "Name", empty, focused', '- field "Password", 7 hidden characters', '- "Notify"', '- switch "Notify me", on',
            '- "Save", button, disabled', '- Hidden behind something else: "Old"', '- It scrolls further down: `read` returns all of it.', 'No new runtime errors.'])
        self.update(screens=[screen(('text', 'Trips', '', '1', '1', 'covered'), ('text', '\u2068Mona\u2069 \u200f\u00b7 5', 'button', '30', '40'), behind='1')])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Mona \u00b7 5']}).splitlines()[1:3], ['- "\u2068Mona\u2069 \u200f\u00b7 5", button', '- A sheet, dialog or menu is open over the rest.'])
        self.assertIn('tap(() => place(2, ', self.steps()[0])
        self.update(screens=[screen(('text', 'Read the terms first'), ('text', 'Archive'), ('text', 'Archive'))])
        answer = self.ask('drive_app', {'steps': ['tap terms', 'tap Archive']})
        self.assertEqual(answer.splitlines()[:3], ['`tap terms` used "Read the terms first".', '2 things match `tap Archive`; it used the first. Add #2 for the next.',
                                                   'The screen looks the same as before the steps:'])
        self.assertEqual(self.steps(), ['tap(() => word(1, "Read the terms first", "terms") ?? place(1, "Read the terms first"))', 'tap(() => place(2, "Archive"))'])

    def test_a_tap_prefers_what_takes_touches_among_things_of_the_same_name(self):
        plain, keys = ('text', 'B', '', '10', '20'), [('text', 'B', 'button', '30', '40'), ('text', 'B', 'button', '30', '80')]
        for shown, step, number, notes in (((plain, keys[0]), 'tap B', 2, []), ((plain, *keys), 'tap B', 2, ['2 things match `tap B`; it used #2. Add #3 for the next.']),
                                           ((plain, *keys), 'tap B #3', 3, []), ((plain, keys[0]), 'tap B #1', 1, [])):
            with self.subTest(step=step, shown=len(shown)):
                self.update(screens=[screen(*shown)])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[:len(notes) + 1], [*notes, 'The screen looks the same as before the steps:'])
                self.assertEqual(self.steps(), [f'tap(() => place({number}, "B"))'])

    def test_a_text_that_can_be_read_comes_before_a_label_of_that_name(self):
        shown = [('label', 'Back', 'button', '20', '30'), ('text', 'Back', 'tappable', '200', '300'), ('text', 'Front', 'tappable', '60', '300')]
        for step, number, notes in (('tap Back', 2, ['2 things match `tap Back`; it used #2. Add #1 for the other.']), ('tap Back #1', 1, []), ('tap label "Back"', 1, []), ('tap text Back', 2, [])):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown), screen(('text', 'Photos'))])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines(), [*notes, 'On the screen now:', '- "Photos"', 'No new runtime errors.'])
                self.assertEqual(self.steps(), [f'tap(() => place({number}, "Back"))'])

    def test_a_control_and_the_label_that_names_it_are_one_match(self):
        def label(end):
            return 'read aloud', 'Already a member? Sign in', 'button', '10', '20', '', end

        rest = [('text', 'Already a member?Sign in', 'button', '10', '20'), ('text', 'Sign in with Mona', 'button', '10', '90')]
        for end, step, touched, notes in (('2', 'tap member', 2, []), ('2', 'tap Sign in', 2, ['2 things match `tap Sign in`; it used the first. Add #2 for the next.']), ('2', 'tap Sign in #2', 3, []),
                                          ('1', 'tap member', 1, ['2 things match `tap member`; it used the first. Add #2 for the next.']), ('2', 'tap Already a member? Sign in', 1, [])):
            with self.subTest(step=step, end=end):
                self.update(screens=[screen(label(end), *rest)])
                notes_given = [line for line in self.ask('drive_app', {'steps': [step]}).splitlines() if 'things match' in line]
                self.assertEqual(notes_given, notes)
                self.assertIn(f'place({touched}, ', self.steps()[0])

    def test_what_takes_a_tap_without_being_a_button_is_told_and_comes_first(self):
        self.update(screens=[screen(('text', 'Printer setup'), ('text', 'Paper', 'selected,tappable'), ('text', 'My Printer', 'tappable'), ('field', '', 'tappable'), ('switch', 'Sound', 'on,tappable'))])
        answer = self.ask('drive_app', {'steps': ['tap Printer']}).splitlines()
        self.assertEqual(answer, ['`tap Printer` used "My Printer".', 'The screen looks the same as before the steps:', '- "Printer setup"', '- "Paper", selected, tappable', '- "My Printer", tappable',
                                  '- field after "My Printer", empty', '- switch "Sound", on', 'No new runtime errors.'])

    def listed(self, *items, **options):
        self.update(screens=[screen(*items, **options)])
        return self.ask('drive_app').splitlines()[1:-1]

    def test_what_stands_side_by_side_takes_one_line(self):
        def card(number, y, *texts):
            return [('text', text, 'tappable', '10', y, '', number) for text in texts]

        self.assertEqual(self.listed(*card('1', '20', 'M', 'Mona', 'Cairo'), *card('2', '20', 'Omar', 'Giza'), *[('text', text, 'button,selected', '10', '20', '', '5') for text in ('Workouts', '0/2')]),
                         ['- "M" "Mona" "Cairo", "Omar" "Giza", each tappable', '- "Workouts", "0/2", button, selected'])
        self.assertEqual(self.listed(*card('3', '40', 'A'), *card('4', '60', 'B'), ('text', 'S'), ('text', 'T')), ['- "A", "B", each tappable', '- "S", "T"'])
        days = [('text', day, 'button', '10', '80') for day in ('1', '2', '27')], [('text', day, 'button,disabled', '10', '80') for day in ('28', '29')]
        self.assertEqual(self.listed(*days[0], *days[1], ('text', 'Save', 'button', '10', '100'), ('text', 'Skip', 'button', '10', '107')),
                         ['- "1", "2", "27", each a button', '- "28", "29", each a button, disabled', '- "Save", button', '- "Skip", button'])
        long = 'A sentence that takes a whole line of the screen on its own'
        self.assertEqual(self.listed(*[('text', f'{long} {number}', '', '10', '20') for number in (1, 2)]), [f'- "{long} 1"', f'- "{long} 2"'])

    def test_what_is_chosen_is_told_when_only_its_look_shows_it(self):
        red, bold, filled, outlined = {'ink': 'ffffff', 'fill': 'c80024'}, {'weight': '700'}, {'drawn': 'star_filled.svg'}, {'drawn': 'star_outlined.svg'}
        for looks, line in (
                (({}, {}, red, {}), '"1", "2", "3" in white on #C80024, "4"'), (({}, {}, {'ink': 'c80024'}), '"1", "2", "3" in #C80024'), (({}, {}, {'fill': 'e8f5e9'}), '"1", "2", "3" in #1E1E1E on #E8F5E9'),
                (({}, {}, {'edge': 'c80024 2.0'}), '"1", "2", "3" with a #C80024 border'), (({'edge': 'c80024 1.0'},) * 2 + ({'edge': 'c80024 2.0'},), '"1", "2", "3" with a border 2 wide'),
                (({}, bold, {}), '"1", "2" in bolder type, "3"'), ((outlined, outlined, filled), '"1", "2", "3" with "star_filled.svg"'), (({}, {}, {'rest': '2'}), '"1", "2", "3" in another look'),
                (({}, {}, {**red, **bold}), '"1", "2", "3" in white on #C80024'), (({}, red), '"1" in #1E1E1E without a fill, "2" in white on #C80024'), (({}, bold), '"1", "2" in bolder type'),
                ((outlined, filled), '"1" with "star_outlined.svg", "2" with "star_filled.svg"'), (({}, filled), '"1", "2" with "star_filled.svg"'),
                (({'drawn': 'bell.svg'}, {'drawn': 'heart.svg'}), '"1", "2"'), (({}, {'rest': '2'}), '"1", "2"'), (({}, {}, {}, {**red, 'path': '8'}), '"1", "2", "3", "4"'),
                (({}, red, {'ink': '0000ff'}), '"1", "2", "3"')):
            with self.subTest(looks=looks):
                self.assertEqual(self.listed(*choices(*looks)), [f'- {line}, each a button'])
        self.assertEqual(self.listed(*choices({}, {}), *choices(red, names='3', marks='button,disabled')), ['- "1", "2", each a button', '- "3", button, disabled'])
        self.assertEqual(self.listed(*choices({'drawn': 'visa.png'}, {'drawn': 'cash.png|tick.png'}, kind='picture', names=['visa.png', 'cash.png'])),
                         ['- picture "visa.png", button', '- picture "cash.png" with "tick.png", button'])

    def test_a_tap_that_only_changes_a_look_is_told(self):
        red, names = {'ink': 'ffffff', 'fill': 'c80024'}, ['One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven']

        def after(before, now, *steps, more=()):
            self.update(screens=[screen(*choices(*looks, names=names), *more) for looks in (before, now)])
            return self.ask('drive_app', {'steps': [*steps]}).splitlines()

        three = after([red, {}, {}], [{}, red, {}], 'tap Two')
        self.assertEqual(three, ['As before the steps, except:', '- "One" now in #1E1E1E without a fill', '- "Two" now in white on #C80024', 'On the screen now:',
                                 '- "One", "Two" in white on #C80024, "Three", each a button', 'No new runtime errors.'])
        walked = after([red, {}, {}], [{}, red, {}], 'look', 'tap Two', 'look', more=[('text', f'Line {number}') for number in range(6)])
        self.assertEqual(walked[-4:], ['After `tap Two`, as before except:', '- "One" now in #1E1E1E without a fill', '- "Two" now in white on #C80024', 'No new runtime errors.'])
        self.assertEqual(after([{}] * 7, [red] * 7, 'tap Two')[:2], ['As before the steps, except:', '- most colors changed, as with another theme'])
        other = [{'rest': '2', 'path': '8'}] * 3
        self.assertEqual(after([{}] * 3, other, 'tap Two')[0], 'The screen looks the same as before the steps:')
        self.assertEqual(after([{}] * 3, [{'rest': '2'}, {}, {}], 'tap One')[:2], ['As before the steps, except:', '- "One" now in another look'])

    def test_a_message_between_two_steps_is_told_once(self):
        lines = [('text', f'Line {number}') for number in range(6)]
        for after in (lines, [('text', 'Another page')]):
            with self.subTest(after[0]):
                self.on_a_simulator(screen(*lines), screen(*after, ('text', 'Fill in every field'), due='300'), later=[.5, screen(*after)])
                told = self.ask('drive_app', {'steps': ['look', 'tap Line 1', 'look']})
                self.assertEqual((told.splitlines()[-2:], told.count('for a moment')), (['- Shown for a moment: "Fill in every field"', 'No new runtime errors.'], 1))

    def test_a_thing_drawn_in_two_layers_is_listed_once(self):
        def tab(name, x, y, place=''):
            return 'text', name, 'button', x, y, place, f'{x} {y}'

        self.assertEqual(self.listed(tab('Home', '40', '780'), tab('Profile', '140', '780'), tab('Home', '41', '781'), tab('Profile', '140', '779')), ['- "Home", "Profile", each a button'])
        self.assertEqual(self.listed(tab('Archive', '40', '200'), tab('Archive', '40', '260')), ['- "Archive", button, 2 times'])
        under, over = tab('Save', '40', '200', 'covered'), tab('Save', '40', '200')
        self.assertEqual(self.listed(under, over, behind='1'), ['- "Save", button', '- A sheet, dialog or menu is open over the rest.'])
        self.update(screens=[screen(tab('Home', '40', '780', 'covered'), tab('Home', '40', '780'))])
        self.ask('drive_app', {'steps': ['tap Home']})
        self.assertEqual(self.steps(), ['tap(() => place(2, "Home"))'])

    def test_what_lies_outside_its_parent_is_seen_and_takes_no_touch(self):
        shown = [('text', 'What is new'), ('text', 'Close', 'button', '290', '825', 'beyond')]
        self.assertEqual(self.listed(*shown), ['- "What is new"', '- "Close", button, out of reach outside its parent'])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Close', 'look']}).splitlines()[0],
                         'Step 1, `tap Close`: it lies outside of its parent, as after an overflow, so no touch reaches it. The step after it did not run.')
        self.assertEqual(self.steps(), [])

    def test_pictures_and_icons_without_a_name_are_counted_and_not_repeated(self):
        photos = [('picture', '', 'tappable', str(45 + 60 * number), '286') for number in range(6)]
        self.assertEqual(self.listed(*photos, ('picture', 'bell.png', 'button', '30', '320'), ('icon', '', '', '30', '360'), ('icon', '', 'button', '30', '400'), ('progress bar', '', '', '200', '440', '', '45%')),
                         ['- 6 pictures between 45,286 and 345,286, each tappable', '- picture "bell.png", button', '- icon at 30,400, button', '- progress bar, 45%'])

    def test_an_icon_goes_by_the_name_it_has_in_the_code(self):
        flutter, icons = self.base / 'flutter/packages/flutter', "class {0} {{\n  static const IconData {1} = IconData(0x{2}, fontFamily: '{3}');\n}}\n"
        for path, text in (('lib/src/material/icons.dart', icons.format('Icons', 'star_border', 'e5fa', 'MaterialIcons')), ('lib/src/cupertino/icons.dart', icons.format('CupertinoIcons', 'bell', 'f3e1', 'CupertinoIcons'))):
            (flutter / path).parent.mkdir(parents=True, exist_ok=True)
            (flutter / path).write_text(text)
        self.write('lib/core/theme/app_icons.dart', icons.format('AppIcons', 'wallet', 'e901', 'AppIcons'))
        self.write('.dart_tool/package_config.json', json.dumps({'configVersion': 2, 'packages': [{'name': 'flutter', 'rootUri': flutter.as_uri(), 'packageUri': 'lib/'}, {'name': 'app', 'rootUri': '../', 'packageUri': 'lib/'}]}))
        self.age_files()
        glyphs = [('icon', '', 'button', '30', y, '', glyph) for y, glyph in (('20', 'e5fa MaterialIcons'), ('60', 'f3e1 packages/cupertino_icons/CupertinoIcons'), ('100', 'e901 AppIcons'), ('140', 'e999 Unknown'))]
        stars = [('icon', '', 'tappable', str(30 * number), '180', '', 'e5fa MaterialIcons') for number in range(1, 6)]
        self.assertEqual(self.listed(*glyphs, *stars), ['- icon "star_border", button', '- icon "bell", button', '- icon "wallet", button', '- icon at 30,140, button', '- icon "star_border" 5 times, each tappable'])
        self.steps()
        for step, number, notes in (('tap wallet', 3, []), ('tap star_border #6', 9, []), ('tap star border', 1, ['6 things match `tap star border`; it used the first. Add #2 for the next.'])):
            with self.subTest(step=step):
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[:len(notes)], notes)
                self.assertIn(f'tap(() => place({number}, "', self.steps()[0])
        self.update(screens=[screen(glyphs[2], ('text', 'My wallet'))])
        self.ask('drive_app', {'steps': ['tap wallet']})
        self.assertIn('place(2, "My wallet")', self.steps()[0])

    def test_a_screen_without_a_text_gets_time_once_and_is_then_named(self):
        look, moments = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look']}}}, []
        stamp = lambda: moments.append(time.time())
        self.update(screens=[screen(keyboard='0')], later=[1.5, screen(('text', 'Home'))], libraries=READ_EXACTLY)
        self.assertEqual(self.ask('drive_app', look['params']['arguments']).splitlines()[:2], ['On the screen now:', '- "Home"'])
        self.update(screens=[screen(keyboard='0')])
        given, again = [answer['content'][0]['text'].splitlines() for answer in self.talk(stamp, look, stamp, look, stamp)]
        self.assertEqual((given, again), (['On the screen now:', '- No text and nothing to tap, so only `picture` shows what is there.', 'No new runtime errors.'],) * 2)
        start, between, end = moments
        self.assertGreater(between - start, 2)
        self.assertLess(end - between, 2)

    def test_a_slider_tells_its_value_and_takes_a_new_one(self):
        shown = [('text', 'Price'), ('slider', '', '', '200', '80', '', '40.0 0.0 200.0 24.0 376.0'), ('slider', 'Volume', 'disabled', '200', '120', '', '0.333333 0.0 1.0 376.4 24.0'),
                 ('slider', 'Range to pay', '', '200', '160', '', '20.0 80.0 0.0 100.0 24.0 376.0')]
        self.assertEqual(self.listed(*shown), ['- "Price"', '- slider after "Price", 40 of 0 to 200, set by `drag Price to <value>`', '- slider "Volume", 0.33 of 0 to 1, set by `drag Volume to <value>`, disabled',
                                               '- slider "Range to pay", 20 to 80 of 0 to 100, set by `drag Range to pay to <value> to <value>`'])
        self.steps()
        for step, sent in (('drag Price to 50', ['slide(2, "", 0, 50.0)']), ('drag slider after "Price" to 12.5', ['slide(2, "", 0, 12.5)']), ('drag price to 25%', ['slide(2, "", 0, 50.0)']),
                           ('drag Range to pay to 10 to 30', ['slide(4, "Range to pay", 0, 10.0)', 'slide(4, "Range to pay", 1, 30.0)']), ('drag Range to pay to 85 to 90', ['slide(4, "Range to pay", 1, 90.0)', 'slide(4, "Range to pay", 0, 85.0)'])):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown)])
                self.assertNotIn('Step 1', self.ask('drive_app', {'steps': [step]}))
                self.assertEqual(self.steps(), sent)
        for step, why in (('drag Price to 300', 'this slider goes from 0 to 200.'), ('drag Price to Volume', 'it needs a number between 0 and 200.'), ('drag Volume to 1', 'this slider is disabled.'),
                          ('drag Range to pay to 30', 'this slider has two ends, so write `drag Range to pay to 20 to 80`.')):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown)])
                self.assertIn(f'Step 1, `{step}`: {why}', self.ask('drive_app', {'steps': [step]}))
                self.assertEqual(self.steps(), [])

    def test_sliders_without_a_name_go_by_their_number(self):
        shown = [('slider', '', '', '200', '80', '', '40.0 0.0 200.0 24.0 376.0'), ('slider', '', '', '200', '120', '', '5.0 0.0 10.0 24.0 376.0')]
        self.assertEqual(self.listed(*shown), ['- slider, 40 of 0 to 200, set by `drag slider #1 to <value>`', '- slider, 5 of 0 to 10, set by `drag slider #2 to <value>`'])
        self.steps()
        for step, sent, notes in (('drag slider to 50', 'slide(1, "", 0, 50.0)', ['2 sliders are on the screen, and this moved the first. `drag slider #2 to <value>` moves the next.']), ('drag slider #2 to 7', 'slide(2, "", 0, 7.0)', [])):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown)])
                self.assertEqual([line for line in self.ask('drive_app', {'steps': [step]}).splitlines() if 'sliders' in line], notes)
                self.assertEqual(self.steps(), [sent])
        self.update(screens=[screen(*shown)])
        self.assertIn('Step 1, `drag slider #3 to 7`: the sliders on the screen are 2.', self.ask('drive_app', {'steps': ['drag slider #3 to 7']}))

    def test_a_switch_without_a_name_goes_by_the_text_beside_it(self):
        shown = [('text', 'Dark mode', '', '10', '20'), ('switch', '', 'on', '350', '22'), ('checkbox', '', '', '20', '60'), ('text', 'I agree', '', '60', '60'), ('switch', '', '', '350', '140')]
        self.assertEqual(self.listed(*shown), ['- "Dark mode"', '- switch beside "Dark mode", on', '- checkbox beside "I agree"', '- "I agree"', '- switch at 350,140'])
        self.steps()
        for step, touched in (('tap Dark mode', 2), ('tap switch beside "Dark mode"', 2), ('tap I agree', 3)):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown)])
                self.ask('drive_app', {'steps': [step]})
                self.assertIn(f'place({touched}, ', self.steps()[0])

    def test_a_drawing_without_a_name_goes_by_the_text_beside_it(self):
        card = lambda text, y, number: ('text', text, 'tappable', '20', y, '', number)
        shown = [card('Bench press', '100', '1'), card('3 sets', '170', '1'), ('box', '', 'tappable', '350', '135'), card('Cable fly', '300', '2'), ('box', '', 'tappable', '350', '300'),
                 ('text', 'Notes', '', '20', '500'), ('icon', '', 'button', '350', '510'), ('picture', '', '', '20', '560'), ('text', 'Rate it', '', '20', '700'), ('icon', '', 'button', '200', '700'), ('icon', '', 'button', '300', '700')]
        self.assertEqual(self.listed(*shown), ['- "Bench press", "3 sets", tappable', '- box beside "Bench press", tappable', '- "Cable fly", tappable', '- box beside "Cable fly", tappable', '- "Notes"', '- icon beside "Notes", button',
                                               '- picture at 20,560', '- "Rate it"', '- 2 icons between 200,700 and 300,700, each a button'])
        self.steps()
        for step, touched in (('tap box beside "Cable fly"', 5), ('tap checkbox beside "Bench press"', 3), ('tap icon beside "Notes"', 7), ('tap Cable fly', 4)):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown), screen(('text', 'Done'))])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines(), ['On the screen now:', '- "Done"', 'No new runtime errors.'])
                self.assertIn(f'place({touched}, ', self.steps()[0])

    def test_a_field_whose_text_has_no_room_is_told(self):
        self.assertEqual(self.listed(('field', '40', 'no room for its text')), ['- field "40", empty, no room for its text'])
        form, tight = [screen(('text', 'Sets'), ('text', 'Weight'), ('field', '40', mark)) for mark in ('', 'no room for its text')]
        self.update(screens=[form, form, tight, form])
        self.assertIn('With text at 2, also:\n- field "40", empty, no room for its text\n', self.ask('drive_app', {'steps': ['fit']}))

    def test_a_button_that_is_slid_goes_to_its_end(self):
        shown = [('text', 'Slide to start'), ('slide handle', '', '', '40', '700', '', 'right'), ('text', 'Send', 'button', '40', '740')]
        self.assertEqual(self.listed(*shown), ['- "Slide to start"', '- slide handle at 40,700, moved by `swipe right 40,700`', '- "Send", button'])

    def test_a_row_that_goes_on_beside_the_screen_is_told(self):
        self.assertEqual(self.listed(('text', 'Today'), further='sideways'), ['- "Today"', '- It scrolls further sideways.'])
        self.assertEqual(self.listed(('text', 'Today'), further='down sideways'), ['- "Today"', '- It scrolls further down sideways: `read` returns all of it.'])

    def test_a_long_page_is_read_on_both_sides(self):
        page = lambda hour, further: screen(('text', 'Monday'), ('text', f'Hour {hour}', '', '10', str(40 * hour)), further=further)
        here = page(3, 'up and down and sideways')
        self.update(screens=[here, page(4, 'up'), here, page(2, 'up and down'), page(1, 'down'), here], answers={'scroll(': ''})
        self.assertEqual(self.ask('drive_app', {'steps': ['read']}).splitlines(), [
            'On the screen now:', '- Further up:', '- "Hour 1"', '- "Hour 2"', '- In view:', '- "Monday"', '- "Hour 3"', '- Further down:', '- "Hour 4"', '- It scrolls further sideways.', 'No new runtime errors.'])

    def test_a_card_at_the_edge_of_a_page_is_read_whole(self):
        page = lambda *texts, number, further: screen(('text', 'Routines'), *[('text', text, 'button', '10', str(500 + 20 * line), '', number) for line, text in enumerate(texts)], further=further)
        here = page('Sleep', number='1', further='down')
        self.update(screens=[here, page('Sleep', '11 PM', number='4', further='up'), here], answers={'scroll(': ''})
        self.assertEqual(self.ask('drive_app', {'steps': ['read']}).splitlines()[1:5], ['- "Routines"', '- "Sleep", button', '- Further down:', '- "Sleep", "11 PM", button'])

    def test_a_wheel_turns_to_a_value_that_it_does_not_show(self):
        def wheel(chosen, *beside):
            return 'wheel', chosen, '', '40', '300', '', '\x1d'.join(beside)

        shown = screen(wheel('May', 'March', 'April', 'June'), wheel('2026', '2025', '2027'))
        self.assertEqual(self.listed(wheel('May', 'March', 'April', 'June'), wheel('Only')), ['- wheel "May", beside "March", "April", "June", set by `drag May to June`', '- wheel "Only", set by `drag Only to <value>`'])
        self.steps()
        for step, answers, sent in (('drag May to December', [], ['turn(1, "May", "december")']), ('drag wheel to 1990', ['none'], ['turn(1, "May", "1990")', 'turn(2, "2026", "1990")']), ('drag wheel #2 to 1990', [], ['turn(2, "2026", "1990")']),
                                    ('tap June', [], ['turn(1, "May", "june")']), *((step, ['none'], ['turn(1, "May", "1990")', 'turn(2, "2026", "1990")']) for step in ('scroll to 1990', 'Scroll down to 1990'))):
            with self.subTest(step=step):
                self.update(screens=[shown, screen(('text', 'Chosen'))], answers={'turn(': answers})
                self.assertEqual(self.ask('drive_app', {'steps': [step]}), 'On the screen now:\n- "Chosen"\nNo new runtime errors.')
                self.assertEqual(self.steps(), sent)
        for step, why in (('drag May to Monday', 'this wheel has no "Monday".'), ('drag wheel to Monday', 'the wheels have no "Monday".'), ('drag wheel #3 to May', 'the wheels on the screen are 2.'), ('tap Monday', 'nothing on the screen has that text.')):
            with self.subTest(step=step):
                self.update(screens=[shown], answers={'turn(': 'none'})
                self.assertIn(f'Step 1, `{step}`: {why}', self.ask('drive_app', {'steps': [step]}))

    def test_touches_as_a_finger_can(self):
        shown = [('text', 'Save', 'button', '40', '20'), ('text', 'Paid', '', '300', '620'), ('text', 'On the way', 'button', '40', '60'), ('text', 'From A to B', 'tappable', '40', '100')]
        for step, sent in (('double tap Save', 'twice(() => place(1, "Save"))'), ('Double-click on Save', 'twice(() => place(1, "Save"))'), ('tap on Save', 'tap(() => place(1, "Save"))'), ('tap On the way', 'tap(() => place(3, "On the way"))'),
                           ('hold Save', 'hold(() => place(1, "Save"))'), ('long press 40,50', 'hold(() => Offset(40, 50))'), ('hold Save for 2.5 seconds', 'hold(() => place(1, "Save"), Offset.zero, 2500)'), ('double tap 40, 50', 'twice(() => Offset(40, 50))'),
                           ('zoom in', 'pinch(() => Offset(200, 400), Offset(16, 96))'), ('pinch out on Save', 'pinch(() => place(1, "Save"), Offset(64, 12))'), ('zoom in 10,20', 'pinch(() => Offset(10, 20), Offset(16, 96))'),
                           ('drag Save to Paid', 'carry(() => place(1, "Save"), Offset(260, 600))'), ('drag From A to B to Save', 'carry(() => place(4, "From A to B"), Offset(0, -80))'), ('drag 10,20 to 30,60', 'carry(() => Offset(10, 20), Offset(20, 40))'),
                           ('drag Save to 0,0', 'carry(() => place(1, "Save"), Offset(-40, -20))')):
            with self.subTest(step=step):
                self.update(screens=[screen(*shown), screen(('text', 'Done'))], fingers=3)
                self.assertEqual(self.ask('drive_app', {'steps': [step]}), 'On the screen now:\n- "Done"\nNo new runtime errors.')
                self.assertEqual(self.steps(), [sent])
        self.update(screens=[screen(*shown)])
        self.assertIn('Step 1, `drag Save to Nowhere`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['drag Save to Nowhere']}))
        self.assertEqual(self.steps(), [])

    def test_the_app_goes_to_the_background_and_comes_back(self):
        self.update(screens=[screen(('text', 'Trips'))])
        start = time.time()
        self.ask('drive_app', {'steps': ['background 1']})
        self.assertGreater(time.time() - start, 1)
        self.assertEqual([re.search(r"for \(final name in \[\.\.\.first, '(\w+)'", code)[1] for code in self.steps()], ['paused', 'resumed'])
        self.assertIn('Step 1, `background 61`: it takes 60 seconds at most.', self.ask('drive_app', {'steps': ['background 61']}))

    def test_what_lies_under_the_keyboard_is_named_and_a_touch_there_told(self):
        shown = [('text', 'Trip name', '', '40', '100'), ('field', 'Name', 'focused', '40', '499', '', 'Cairo'), ('text', 'Save', 'button', '40', '501')]
        halves = [('text', text, 'tappable', '40', y, '', '1') for text, y in (('Total', '490'), ('Tax', '495'), ('Paid', '505'))]
        self.update(screens=[screen(*halves, keyboard='300')], libraries=READ_EXACTLY)
        self.assertEqual(self.ask('drive_app').splitlines()[1:3], ['- "Total", "Tax", tappable', '- "Paid", tappable, under the keyboard'])
        for keyboard, mark in ((0, ''), (300, ', under the keyboard')):
            with self.subTest(keyboard=keyboard):
                self.update(screens=[screen(*shown, keyboard=str(keyboard))], libraries=READ_EXACTLY)
                self.assertEqual(self.ask('drive_app').splitlines()[1:4], ['- "Trip name"', '- field "Name", has "Cairo", focused', f'- "Save", button{mark}'])
                for step, isUnder in (('tap Save', True), ('tap 40,501', True), ('tap Trip name', False), ('tap 40,100', False)):
                    told = f'`{step}` touched something under the keyboard, which a person has to close first.'
                    self.assertEqual(told in self.ask('drive_app', {'steps': [step]}).splitlines(), isUnder and keyboard > 0, step)

    def test_what_goes_away_before_the_touch_is_looked_for_again(self):
        shown = screen(('text', 'Save', 'button'), ('field', 'Name'), ('native', 'Home'))
        for step, sent in (('tap Save', 'tap(() => place(1, "Save"))'), ('enter Name: Mona', 'enter(2, "Mona")'), ('tap Home', 'native(3, "Home")'), ('swipe left Save', 'drag(() => place(1, "Save"), Offset(-240, 0))'), ('swipe left on Save', 'drag(() => place(1, "Save"), Offset(-240, 0))'), ('hold Save', 'hold(() => place(1, "Save"))')):
            with self.subTest(step=step):
                self.update(screens=[shown, screen(('text', 'Saved'))], answers={sent.split('(')[0] + '(': ['gone', 'gone']})
                self.assertIn('On the screen now:\n- "Saved"', self.ask('drive_app', {'steps': [step]}))
                self.assertEqual(self.steps(), [sent] * 3)
        for step, why in (('tap Save', 'it went away each time before the touch got there.'), ('enter Name: Mona', 'the field went away each time before the text got there.')):
            with self.subTest(step=step, always=True):
                self.update(screens=[shown], answers={'tap(': 'gone', 'enter(': 'gone'})
                self.assertIn(f'Step 1, `{step}`: {why}', self.ask('drive_app', {'steps': [step]}))

    def test_finds_a_name_by_its_words_when_the_signs_between_them_differ(self):
        route = ('text', '\u2068Rehab City\u2069 \u2068Maadi\u2069', 'button', '30', '40')
        self.update(screens=[screen(('text', 'Rehab City'), route, ('text', '8:00 \u200bAM', 'button', '30', '80')), screen(('text', 'Tours'))])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Rehab City \u2192 Maadi']}).splitlines()[:2], ['On the screen now:', '- "Tours"'])
        self.assertIn('place(2, ', self.steps()[0])
        self.update(screens=[screen(('text', 'Rehab City'), ('text', '\u2192'))])
        self.assertIn('Step 1, `tap City Maadi`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['tap City Maadi']}))
        self.assertIn('Step 1, `tap \u00b7`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['tap \u00b7']}))
        code = 'رمز التحق\u0651ق'
        self.update(screens=[screen(('field', code, 'obscured'), ('text', 'تـأكيد', 'button', '30', '80')), screen(('text', 'Tours'))])
        self.assertIn('- "Tours"', self.ask('drive_app', {'steps': ['enter رمز التحقق: 123456', 'tap تأكيد']}))

    def test_finds_a_name_that_is_spelled_another_way(self):
        shown = [('text', name, 'button', '30', str(40 * number)) for number, name in enumerate(('Log In', 'ادخل كلمة المرور', 'المدرسه', 'Café', '1.5 km', 'رحلة ٢٠٢٦', 'Line 1 2'), 1)]
        for name, number in (('Login', 1), ('log-in', 1), ('أدخل كلمه المرور', 2), ('المدرسة', 3), ('cafe', 4), ('1.5km', 5), ('رحله 2026', 6), ('Line 1-2', 7)):
            with self.subTest(name=name):
                self.update(screens=[screen(*shown), screen(('text', 'Tours'))])
                self.assertEqual(self.ask('drive_app', {'steps': [f'tap {name}']}).splitlines(), ['On the screen now:', '- "Tours"', 'No new runtime errors.'])
                self.assertIn(f'place({number}, ', self.steps()[0])
        for name in ('15 km', 'Line 12', 'Logi'):
            with self.subTest(name=name):
                self.update(screens=[screen(*shown)])
                self.assertIn(f'Step 1, `tap {name}`: nothing on the screen has that text.', self.ask('drive_app', {'steps': [f'tap {name}']}))
        self.update(screens=[screen(('text', 'Login'), ('text', 'Log in', 'button', '30', '80')), screen(('text', 'Tours'))])
        self.ask('drive_app', {'steps': ['tap Log in']})
        self.assertEqual(self.steps(), ['tap(() => place(2, "Log in"))'])

    def test_understands_a_control_named_as_the_answer_prints_it(self):
        first = screen(('text', 'Trips'), ('icon', 'Profile settings', 'button', '30', '40'), ('field', 'Name', '', '30', '80'))
        for step, used in (('tap icon "Profile settings"', ''), ('tap icon Settings', '`tap icon Settings` used "Profile settings".\n')):
            with self.subTest(step=step):
                self.update(screens=[first, screen(('text', 'Profile'))])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}), f'{used}On the screen now:\n- "Profile"\nNo new runtime errors.')
                self.assertEqual(self.steps(), ['tap(() => place(2, "Profile settings"))'])
        self.update(screens=[first, screen(('text', 'Saved'))])
        self.assertIn('- "Saved"', self.ask('drive_app', {'steps': ['enter field "Name": Mona']}))
        self.assertIn('"Mona"', self.steps()[0])
        self.update(screens=[screen(('text', 'Icon size', 'button', '30', '40'), ('text', 'Size', 'button', '30', '80')), first])
        self.ask('drive_app', {'steps': ['tap icon size']})
        self.assertEqual(self.steps(), ['tap(() => place(1, "Icon size"))'])

    def test_counts_a_covered_control_too(self):
        page, sheet = ('text', 'Clear all', 'button', '30', '40', 'covered'), ('text', 'Clear all', 'button', '30', '90')
        asked = screen(('text', 'Trips', '', '1', '1', 'covered'), page, ('text', 'Clear your trips?'), sheet, behind='2')
        self.update(screens=[asked, screen(('text', 'No trips'))])
        self.assertIn('- "No trips"', self.ask('drive_app', {'steps': ['tap Clear all #2']}))
        self.assertEqual(self.steps(), ['tap(() => place(4, "Clear all"))'])
        for step, why in (('tap Clear all #3', 'only one thing matches `Clear all`.'), ('tap Clear none #2', 'nothing on the screen has that text.')):
            with self.subTest(step=step):
                self.update(screens=[asked])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[0], f'Step 1, `{step}`: {why}')

    def test_a_number_where_nothing_else_can_be_meant_is_no_obstacle(self):
        bar = screen(('text', 'Meals', 'tappable', '30', '700'), ('text', 'Home', 'tappable', '80', '700'))
        self.update(screens=[bar, screen(('text', 'Lunch'))], answers={'listed(': 'alone'})
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Meals #2']}).splitlines(),
                         ['Only one thing matches `Meals`, so `Meals #2` used that.', 'On the screen now:', '- "Lunch"', 'No new runtime errors.'])
        self.assertEqual(self.steps()[-1], 'tap(() => place(1, "Meals"))')

    def test_a_card_goes_by_the_texts_of_its_line(self):
        days = [('M', '28'), ('T', '29'), ('W', '30'), ('T', '31')]
        week = [('text', text, 'tappable', str(40 * number), line, '', str(number)) for number, day in enumerate(days, 1) for text, line in zip(day, ('40', '60'))]
        for name, place in (('T "29"', 3), ('"T", "31"', 7), ('W 30', 5)):
            with self.subTest(name=name):
                self.update(screens=[screen(*week), screen(('text', 'Plan'))])
                self.assertEqual(self.ask('drive_app', {'steps': [f'tap {name}']}).splitlines(), ['On the screen now:', '- "Plan"', 'No new runtime errors.'])
                self.assertEqual(self.steps()[-1], f'tap(() => place({place}, "{name.strip(chr(34))[0]}"))')
        for name in ('T 28', '28 T'):
            with self.subTest(name=name):
                self.update(screens=[screen(*week)])
                self.assertIn('nothing on the screen has that text.', self.ask('drive_app', {'steps': [f'tap {name}']}))
        self.calls()
        twice = [('text', text, 'tappable', '30', line, '', number) for number, lines in (('1', ('40', '60')), ('2', ('140', '160'))) for text, line in zip(('Cairo', '9:00'), lines)]
        for name, place, told in (('Cairo 9:00', 1, ['2 things match `tap Cairo 9:00`; it used the first. Add #2 for the next.']), ('Cairo 9:00 #2', 3, [])):
            with self.subTest(name=name):
                self.update(screens=[screen(*twice), screen(('text', 'Trip'))])
                self.assertEqual(self.ask('drive_app', {'steps': [f'tap {name}']}).splitlines(), [*told, 'On the screen now:', '- "Trip"', 'No new runtime errors.'])
                self.assertEqual(self.steps()[-1], f'tap(() => place({place}, "Cairo"))')

    def test_taps_as_often_as_a_step_says(self):
        def trip(guests, *more, place='', **exact):
            return screen(*(('text', f'Guest {number}') for number in range(1, guests + 1)), ('icon', 'add', 'button', '30', '40', place), *more, **exact)

        self.update(screens=[trip(1), trip(2), trip(3), trip(4)])
        self.assertIn('- "Guest 4"\n', self.ask('drive_app', {'steps': ['tap icon "add" 3 times']}))
        self.assertEqual(self.steps(), [f'tap(() => place({number}, "add"))' for number in (2, 3, 4)])
        self.update(screens=[trip(1), trip(2), trip(3, place='covered')])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap icon "add" 3 times', 'look']}).splitlines()[:2],
                         ['Step 1, `tap icon "add" 3 times`: something covers it, or it takes no touches. The step after it did not run.', '`tap icon "add" 3 times` got to 2 of its 3 taps.'])
        self.calls()
        self.update(screens=[trip(1), trip(1, moving='1')], libraries=READ_EXACTLY, later=[.4, trip(2, moving=''), trip(3, moving='')])
        self.ask('drive_app', {'steps': ['tap icon "add" 2 times']})
        self.assertEqual([step for step in self.steps() if step.startswith('tap')], [f'tap(() => place({number}, "add"))' for number in (2, 3)])
        self.update(screens=[trip(1, ('text', 'Ring 3 times', 'button')), trip(2)], libraries={})
        self.ask('drive_app', {'steps': ['tap Ring 3 times']})
        self.assertEqual(self.steps(), ['tap(() => place(3, "Ring 3 times"))'])

    def test_closes_a_snackbar_that_covers_what_it_taps(self):
        covered, free = [screen(('text', 'Next tour', 'button', '30', '700', place), *more) for place, more in (('covered', [('text', 'We will tell you')]), ('', []))]
        self.update(screens=[covered, covered, free, screen(('text', 'Tours'))], message='We will tell you')
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next tour']}).splitlines(),
                         ['A snackbar covered "Next tour", so this closed it first.', 'On the screen now:', '- "Tours"', 'No new runtime errors.'])
        self.update(screens=[covered], message='none')
        self.assertIn('Step 1, `tap Next tour`: something covers it, or it takes no touches.', self.ask('drive_app', {'steps': ['tap Next tour']}))
        exact = {'message': 'none', 'libraries': READ_EXACTLY}
        waiting = screen(('text', 'Next tour', 'button', '30', '700', 'covered'), ('text', 'Saved'), due='700')
        gone = screen(('text', 'Next tour', 'button', '30', '700'), due='')
        self.update(screens=[waiting, waiting], later=[.8, gone, screen(('text', 'Tours'), due='')], **exact)
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next tour']}).splitlines(),
                         ['Something covered "Next tour" for a moment, so this waited until it was gone.', 'On the screen now:', '- "Tours"', 'No new runtime errors.'])
        self.update(screens=[waiting, waiting], later=[30, gone], **exact)
        start = time.time()
        self.assertIn('Step 1, `tap Next tour`: something covers it, or it takes no touches.', self.ask('drive_app', {'steps': ['tap Next tour']}))
        self.assertLess(time.time() - start, 9)
        self.update(screens=[screen(('text', 'Next tour', 'button', '30', '40', 'covered'), ('text', 'Only mine'), behind='1')])
        self.assertIn('Step 1, `tap Next tour`: a sheet, dialog or menu is open over it.', self.ask('drive_app', {'steps': ['tap Next tour']}))
        self.update(screens=[screen(('text', 'Welcome'), ('text', 'Next tour', 'button', '30', '1100', 'off'))])
        self.assertIn('Step 1, `tap Next tour`: it lies outside of what the screen shows, and nothing scrolls it in.', self.ask('drive_app', {'steps': ['tap Next tour']}))

    def test_a_step_with_nothing_to_do_does_not_stop_the_walk(self):
        for answer, why in (('end', 'it is already at the end'), ('none', 'nothing on the screen scrolls that way')):
            with self.subTest(answer=answer):
                self.update(screens=[screen(('text', 'Trips')), screen(('text', 'Cairo'))], answers={'scroll(': answer})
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
                texts = [json.loads(re.fullmatch(r'enter\(1, (".*")\)', code)[1]) for code in self.steps()]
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

    def test_a_row_that_only_moved_is_told_as_moved(self):
        rest = [('text', name) for name in ('To', 'Date', 'Seats', 'Class', 'Price', 'Search')]
        before = [('text', 'From'), ('text', 'Cairo', 'button'), ('text', 'Luxor', 'button'), *rest]
        for after, lines in (([before[0], before[2], before[1], *rest], ['- moved: "Luxor", button (now after "From")']), ([before[2], before[0], before[1], *rest], ['- moved: "Luxor", button (now the first)']),
                             ([before[0], before[2], ('text', 'Aswan', 'button'), *rest], ['- new: "Aswan", button', '- gone: "Cairo", button'])):
            with self.subTest(lines=lines):
                self.update(screens=[screen(*before), screen(*after)])
                self.assertEqual(self.ask('drive_app', {'steps': ['look', 'tap Cairo', 'look']}).split('as before except:\n')[1].splitlines(), [*lines, 'No new runtime errors.'])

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
        self.update(**{'at each step': [error]}, screens=[screen(('text', name), ('text', 'Next', 'button')) for name in ('Home', 'Trips', 'Trip')])
        self.assertEqual(self.ask('drive_app', {'steps': ['look', 'tap Next', 'look', 'tap Next']}).splitlines()[5:], [
            '- "Next", button', 'It now reports:', f'- Null check operator used on a null value ({SCREEN}:8:9)', 'After `tap Next`:', '- "Trip"', '- "Next", button', 'It reports the same errors again.'])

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
        self.record('launch', str(self.project)).write_text(json.dumps({'uri': 'ws://app', 'args': ['--flavor', 'production'], 'begun': time.time() * 1000, 'up': time.time() * 1000}))
        reasons = {
            'tap Save': 'nothing on the screen has that text, and scrolling did not bring it up. The step after it did not run.',
            'enter Name: x': 'no field on the screen has that name, and scrolling did not bring it up. The fields there are "Password", "Date". The step after it did not run.',
            'enter #3: x': 'a number counts the fields on the screen at that point, which are 2.',
            'enter Password: x': 'this field hides what is typed, and this is the app for production, so it is for the user to fill in.', 'enter Date: x': 'this field is read-only. Tap it instead.',
            'submit': 'no field has the focus.',
            'press Save': 'it is not a step this tool knows. The steps are `tap <text>`, `tap <x>,<y>`,',
            'scan': 'write it as `scan <code>` or `scan denied`.', 'enter Password Trip': 'write it as `enter <field>: <text>`.', 'swipe Saved': 'write it as `swipe left <text>`.'}
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step, 'tap Not saved']}}} for step in reasons))
        for (step, why), answer in zip(reasons.items(), answers):
            with self.subTest(step=step):
                text = answer['content'][0]['text']
                self.assertTrue(text.startswith(f'Step 1, `{step}`: {why}'), text)
                self.assertIn('- "Not saved"', text)

    def test_the_password_of_an_app_for_production_is_for_the_user(self):
        shown = [screen(('field', 'Password', 'obscured')), screen(('text', 'Tours'))]
        now = time.time() * 1000
        refused = 'this is the app for production, so it is for the user to fill in.'
        for args, main, flavor, wanted in (([], 'main_production.dart', 'null', refused), ([], 'mainProd.dart', 'null', refused), (['-t', 'lib/main_prod.dart'], 'main.dart', 'null', refused), (['--dart-define-from-file=env.prod.json'], 'main.dart', 'null', refused),
                                           ([], 'main.dart', 'production', refused), (['--flavor', 'products'], 'main_products.dart', 'products', '- "Tours"'), (['--flavor', 'stage'], 'main.dart', 'stage', '- "Tours"')):
            with self.subTest(args=args, main=main, flavor=flavor):
                self.update(screens=shown, main=(self.project / 'lib' / main).as_uri(), flavor=flavor)
                self.record('launch', str(self.project)).write_text(json.dumps({'uri': 'ws://app', 'args': args, 'begun': now, 'up': now}))
                self.assertIn(wanted, self.ask('drive_app', {'steps': ['enter Password: Trip-2026']}))

    def test_a_tap_scrolls_to_what_is_further_down(self):
        self.update(screens=[screen(('text', 'Cairo'), further='down'), screen(('text', 'Luxor'), further='down'), screen(('text', 'Save')), screen(('text', 'Saved'))])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Save']}).splitlines(), ['On the screen now:', '- "Saved"', 'No new runtime errors.'])
        self.assertEqual(['scroll(AxisDirection.down)' in code for code in self.steps()], [True, True, False])

    def test_a_name_is_looked_for_in_the_sideways_lists_of_the_whole_page(self):
        top, middle, end = [screen(('text', name), further=further) for name, further in (('Offers', 'down'), ('Meals', 'down and sideways'), ('Contact', 'up'))]
        lunch = screen(('text', 'Meals'), ('text', 'Lunch', 'button', '30', '80'), further='down')
        down, up, back = 'scroll(AxisDirection.down)', 'scroll(AxisDirection.up)', 'scroll(AxisDirection.up, '
        self.update(screens=[top, middle, end, middle, top, middle, lunch, screen(('text', 'Chosen'))], answers={down: ['', '', 'end', ''], up: ['', '', 'end'], 'along(0)': ['none', ''], 'along(1)': ['none']})
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Lunch']}).splitlines(), ['On the screen now:', '- "Chosen"', 'No new runtime errors.'])
        self.assertEqual([code for code in self.steps() if 'reveal' not in code], [down, down, down, up, up, up, 'along(0)', down, 'along(0)', 'tap(() => place(2, "Lunch"))'])
        self.update(screens=[top], answers={down: ['120.0', 'end'], up: ['600.0', 'end'], back: ['0.0']})
        self.assertIn('nothing on the screen has that text, and scrolling did not bring it up.', self.ask('drive_app', {'steps': ['tap Lunch']}))
        self.assertEqual(self.steps(), [down, down, up, up, 'scroll(AxisDirection.up, 120.0)'])

    def design(self, size, color, *texts, line=None):
        folder = self.project / 'design/reference'
        folder.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', size, color).save(folder / 'trips.png')
        facts = {'width': size[0] // 2, 'height': size[1] // 2, 'scale': 2, 'texts': [
            {'text': text, 'x': x, 'y': y, 'right': x + 40, 'bottom': y + 20, 'lines': 1, 'size': 14, 'weight': 700, 'color': '#102030ff', 'line': line} for text, x, y in texts]}
        (folder / 'trips.json').write_text(json.dumps(facts))
        return base64.b64encode((folder / 'trips.png').read_bytes()).decode()

    def test_match_compares_a_screen_with_its_design_and_puts_the_phone_back(self):
        texts = [('Trips', 20, 60), ('Cairo', 20, 100), ('Luxor', 20, 140), ('Aswan', 20, 180), ('Map', 200, 300), ('9:41', 30, 14)]
        same = self.design((780, 1688), 'white', *texts)
        exact = [20, 60, 60, 80, 1, 14, 700, '102030ff']
        measured = [exact, [20, 102, 60, 122, 1, 14, 700, '102030ff'], [20, 142, 60, 162, 1, 14, 700, '102030ff'], [23, 180, 63, 200, 1, 13, 600, 'ff0000ff'], [], []]
        home, trips = screen(('text', 'Home')), screen(('text', 'Trips'))
        self.update(screens=[home, trips, trips, trips, trips], png=same, measured=measured)
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Home', 'match design/reference/trips.png']}).splitlines(), [
            '`match design/reference/trips.png`: under the limit, but 4 texts are still to fix, 0.00 % of the pixels differ and 0.00 % in the worst place, at 0,0. Insets 47/34. Pictures: build/visual_diff/trips.png and build/visual_diff/trips-diff.png:',
            '- Space above "Cairo": 2 px too much', '- Space above "Aswan": 2 px too little', '- The other rows follow the one above them as in the design.',
            '- "Aswan": size 13 instead of 14, weight 600 instead of 700, color #ff0000 instead of #102030, 3 px too far right',
            '- Not on the screen: "Map"', 'No new runtime errors.'])
        found = [json.loads(line) for line in (self.fake / 'calls.log').read_text().splitlines()]
        self.assertEqual([call for call in found if call[0] in ('fit', 'banner')], [['fit', 'small'], ['banner', 'hidden'], ['banner', 'shown'], ['fit', 'own size']])
        self.assertIn('("Trips", 20.00, 60.00, 0, 1)', next(call[1] for call in found if call[0] == 'texts'))
        self.design((780, 1688), 'black', *texts[:1])
        self.update(screens=[home] * 4, png=same, measured=[exact])
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['match design/reference/trips.png 59/20'], 'picture': True}}})
        text, picture = answer['content'][0]['text'], answer['content'][-1]
        self.assertIn('does not match, 100.00 % of the pixels differ', text)
        self.assertIn('Insets 59/20.', text)
        self.assertIn('- Every text is in its place, with its size, weight and color.', text)
        self.assertEqual(picture['data'], base64.b64encode((self.project / 'build/visual_diff/trips-diff.png').read_bytes()).decode())
        self.update(screens=[home])
        for name in ('design/none.png', 'design/my trips.png'):
            self.assertIn(f'Step 1, `match {name}`: there is no picture at {name}.', self.ask('drive_app', {'steps': [f'match {name}']}))

    def test_match_names_each_box_and_icon_that_is_off_with_its_line_in_the_code(self):
        def page(card='#f0fdfa', corner=20, dot='#22c55e', bell='#6b7280', button=0):
            picture = Image.new('RGB', (780, 1688), '#ffffff')
            draw = ImageDraw.Draw(picture)
            draw.rounded_rectangle((40, 200, 739, 439), radius=2 * corner, fill=card)
            draw.ellipse((640, 240, 659, 259), fill=dot)
            if bell:
                draw.rectangle((60, 300, 91, 311), fill=bell)
                draw.rectangle((70, 312, 81, 331), fill=bell)
            draw.rectangle((40, 1000, 239, 1099 - button), fill='#0f766e')
            data = io.BytesIO()
            picture.save(data, 'PNG')
            return data.getvalue()

        self.design((780, 1688), 'white', ('Trips', 100, 150))
        folder = self.project / 'design/reference'
        (folder / 'trips.png').write_bytes(page())
        facts = json.loads((folder / 'trips.json').read_text())
        boxes = [{'kind': 'box', 'x': 20, 'y': 100, 'w': 350, 'h': 120, 'fill': '#f0fdfa', 'radius': [20] * 4}, {'kind': 'box', 'x': 320, 'y': 120, 'w': 10, 'h': 10, 'fill': '#22c55e', 'radius': [5] * 4},
                 {'kind': 'icon', 'name': 'bell.svg', 'x': 28, 'y': 148, 'w': 20, 'h': 20, 'color': '#6b7280'}, {'kind': 'box', 'x': 20, 'y': 500, 'w': 100, 'h': 50, 'fill': '#0f766e'}]
        (folder / 'trips.json').write_text(json.dumps({**facts, 'boxes': boxes}))
        places = [[20, 100, 350, 120, 0, 'lib/core/card.dart:9', 'lib/trips.dart:30'], [320, 120, 10, 10, 0, 'lib/trips.dart:41'], [0, 0, 390, 844, 0, 'lib/main.dart:3']]
        for changes, expected in (
            ({}, ['- Every text is in its place, with its size, weight and color, and no box or icon is off.']),
            ({'card': '#ffffff'}, ['- Box around "Trips" at 20,100 (lib/trips.dart:30): fill #ffffff instead of #f0fdfa']),
            ({'corner': 8}, ['- Box around "Trips" at 20,100 (lib/trips.dart:30): radius 8 instead of 20']),
            ({'dot': '#ef4444', 'bell': ''}, ['- Box 10x10 at 320,120 (lib/trips.dart:41): fill #ef4444 instead of #22c55e', '- Icon bell.svg at 28,148: is missing']),
            ({'bell': '#111827', 'button': 8}, ['- Icon bell.svg at 28,148: color #111827 instead of #6b7280', '- Box 100x50 at 20,500: height 46 instead of 50']),
        ):
            with self.subTest(changes=changes):
                self.update(screens=[screen(('text', 'Trips'))] * 3, png=base64.b64encode(page(**changes)).decode(), measured=[[100, 150, 140, 170, 1, 14, 700, '102030ff']],
                            libraries={**READ_EXACTLY, 'package:flutter/src/widgets/widget_inspector.dart': 'parts/inspector'}, answers={'parts(false)': '\u001e'.join('\u001f'.join(map(str, place)) for place in places)})
                first, *rest = self.ask('drive_app', {'steps': ['match design/reference/trips.png']}).splitlines()
                self.assertEqual(rest[:-1], expected)
                self.assertIn({'': '`: matches, ', 'dot bell': 'under the limit, but 2 boxes or icons are still to fix, ', 'corner': 'under the limit, but 1 box or icon is still to fix, '}.get(' '.join(changes), ''), first)
        (folder / 'trips.json').write_text(json.dumps({**facts, 'boxes': [{'kind': 'box'}]}))
        self.update(screens=[screen(('text', 'Trips'))] * 3, png=base64.b64encode(page()).decode(), measured=[[100, 150, 140, 170, 1, 14, 700, '102030ff']])
        told = self.ask('drive_app', {'steps': ['match design/reference/trips.png']}).splitlines()
        self.assertEqual(told[1:3], ['- Every text is in its place, with its size, weight and color.', "- Its boxes and icons could not be checked: KeyError: 'x'"])

    def test_match_looks_only_at_what_lies_over_the_page(self):
        def page(behind, sheet='#ffffff', top=500):
            picture = Image.new('RGB', (780, 1688), (100, 110, 120))
            draw = ImageDraw.Draw(picture)
            draw.rectangle((0, 0, 779, 700), fill=behind)
            draw.rectangle((0, 2 * top, 779, 1687), fill=sheet)
            data = io.BytesIO()
            picture.save(data, 'PNG')
            return data.getvalue()

        self.design((780, 1688), 'white', ('Trips', 20, 60), ('Cairo', 20, 540))
        folder = self.project / 'design/reference'
        facts = json.loads((folder / 'trips.json').read_text())
        facts['texts'][0]['behind'] = True
        boxes = [{'kind': 'box', 'x': 20, 'y': 100, 'w': 200, 'h': 60, 'fill': '#ff0000', 'behind': True}, {'kind': 'box', 'x': 0, 'y': 500, 'w': 390, 'h': 344, 'fill': '#ffffff'}]
        (folder / 'trips.json').write_text(json.dumps({**facts, 'boxes': boxes, 'front': [[0, 500, 390, 844]], 'sheet': [0, 500, 390, 844], 'barrier': '#0f172a73'}))
        (folder / 'trips.png').write_bytes(page('#336699'))
        over = '- Only what lies over the page was compared, from 0,500 to 390,844: the page behind has a design of its own.'
        fine = '- Every text is in its place, with its size, weight and color, and no box or icon is off.'
        title, city = [20, 160, 60, 180, 1, 14, 700, '102030ff'], [20, 540, 60, 560, 1, 14, 700, '102030ff']
        for name, changes, more, expected in (
            ('scrolled behind', {'behind': '#993366'}, {}, ['matches', over, fine]),
            ('another sheet', {'behind': '#993366', 'sheet': '#fff7ed'}, {}, ['does not match', over, '- Box around "Cairo" at 0,500: fill #fff7ed instead of #ffffff']),
            ('a sheet that is too high', {'behind': '#993366', 'top': 420}, {'answers': {'parts(true)': '0\x1f420\x1f390\x1f424\x1f1\x1flib/core/sheet.dart:9\x1flib/sheet.dart:4\x1e20\x1f520\x1f350\x1f300\x1f1\x1flib/card.dart:2'}},
                ['does not match', over, '- What lies over the page is 390x424 at 0,420 (lib/sheet.dart:4) instead of 390x344 at 0,500']),
            ('a bar beside a right sheet', {'behind': '#993366'}, {'answers': {'parts(true)': '0\x1f500\x1f390\x1f344\x1f1\x1flib/sheet.dart:4\x1e0\x1f0\x1f390\x1f350\x1f1\x1flib/bar.dart:2'}}, ['does not match', over, fine]),
            ('a missing text', {'behind': '#993366'}, {'measured': [[]]}, ['under the limit, but 1 text is still to fix', over, '- Not on the screen: "Cairo"']),
            ('a bar beside the shade', {'behind': '#993366'}, {'dims': 780}, ['under the limit, but 1 box or icon is still to fix', over, '- Only 390x780 of the page behind is dimmed, not all 390x844']),
            ('another shade', {'behind': '#993366'}, {'barrier': '#0000008a'}, ['under the limit, but 1 box or icon is still to fix', over, '- The page behind is dimmed with #0000008a instead of #0f172a73']),
            ('nothing over it', {'behind': '#993366'}, {'barrier': '', 'measured': [title, city]}, ['does not match', '- Space above "Trips": 100 px too much', '- Space above "Cairo": 100 px too little', '- The other rows follow the one above them as in the design.', '- Box 200x60 at 20,100: fill #993366 instead of #336699'])):
            with self.subTest(name):
                self.update(screens=[screen(('text', 'Cairo'))] * 5, png=base64.b64encode(page(**changes)).decode(), libraries={**READ_EXACTLY, 'package:flutter/src/widgets/widget_inspector.dart': 'parts/inspector'},
                            **{'answers': {'parts(true)': '', 'parts(false)': ''}, 'barrier': '#0f172a73', 'dims': 844, 'measured': [city], **more})
                first, *rest = self.ask('drive_app', {'steps': ['match design/reference/trips.png']}).splitlines()
                self.assertEqual([re.search(r'png`: (.*?), [\d.]+ %', first)[1], *rest[:-1]], expected)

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

    def test_the_phone_is_dark_and_speaks_another_language_until_the_call_ends(self):
        home, dark = screen(('text', 'Trips')), screen(('text', 'Trips in the dark'))
        self.update(screens=[home, dark, home], libraries={**READ_EXACTLY, 'dart:ui': 'libraries/ui'})
        answer = self.ask('drive_app', {'steps': ['dark', 'look', 'language ar', 'language zh-hant-tw', 'light mode']})
        self.assertIn('- "Trips in the dark"', answer)
        self.assertEqual([call for call, in self.logged('setting')], [
            'made', "(state['look'] as void Function(bool))(true)", '(state[\'language\'] as void Function(Locale))(Locale.fromSubtags(languageCode: "ar", scriptCode: null, countryCode: null))',
            '(state[\'language\'] as void Function(Locale))(Locale.fromSubtags(languageCode: "zh", scriptCode: "Hant", countryCode: "TW"))', "(state['look'] as void Function(bool))(false)", "state['back']!()"])
        self.update(screens=[home], libraries={})
        self.assertIn('Step 1, `dark`: the settings of the phone can only be changed in a debug build.', self.ask('drive_app', {'steps': ['dark']}))
        self.update(screens=[home], closes='AppCubit', libraries={**READ_EXACTLY, 'dart:ui': 'libraries/ui'}, **{'after restart': {'screens': [home]}})
        self.ask('drive_app', {'steps': ['dark', 'reopen', 'look']})
        self.assertEqual([call for call, in self.logged('setting')], ['made', "(state['look'] as void Function(bool))(true)"] * 2 + ["state['back']!()"], 'the app began anew')

    def test_a_picture_of_the_screen_is_kept_in_a_file(self):
        def still(width, height):
            data = io.BytesIO()
            Image.new('RGB', (width, height), 'white').save(data, 'PNG')
            return data.getvalue()

        saved = lambda name: (self.project / f'build/pictures/{name}.png').read_bytes()
        self.update(screens=[screen(('text', 'Trips'))], png=base64.b64encode(still(800, 600)).decode())
        self.assertIn('Saved build/pictures/my-trips.png, 800x600.', self.ask('drive_app', {'steps': ['save my trips.png']}))
        self.assertEqual(saved('my-trips'), still(800, 600))
        self.assertEqual(self.logged('banner'), [['hidden'], ['shown']])
        self.on_a_simulator(screen(('text', 'Trips')))
        (self.fake / 'still.png').write_bytes(still(1206, 2622))
        for title, bar, calls in (('a clean bar', 'Current Status Bar Overrides:\n=============================\n', ['list', 'override', 'clear']),
                                  ('the bar that somebody has set', 'Current Status Bar Overrides:\n=============================\nTime: 10:00\n', ['list'])):
            with self.subTest(title):
                self.state['bar'] = bar
                self.save()
                self.update(screens=[screen(('text', 'Trips'))])
                self.assertIn('Saved build/pictures/Trips.v2.png, 1206x2622.', self.ask('drive_app', {'steps': ['save picture Trips.v2.png', 'look']}))
                self.assertEqual(saved('Trips.v2'), still(1206, 2622))
                self.assertEqual([action for _, action in self.logged('status_bar')], calls)

    def test_going_back_on_the_first_screen_does_not_stop_the_rest(self):
        self.update(screens=[screen(('text', 'Trips')), screen(('text', 'Cairo'))], answers={'handlePopRoute': 'none'})
        self.assertEqual(self.ask('drive_app', {'steps': ['back', 'back', 'tap Trips']}).splitlines()[:3],
                         ['`back` did nothing: this is the first screen.', 'On the screen now:', '- "Cairo"'])

    def test_driving_reports_the_errors_requests_rebuilds_and_a_picture(self):
        old = self.error('An old error', CARD + ':1:1')
        error = self.error('Null check operator used on a null value', SCREEN + ':8:9')
        rebuilt = {'extensionKind': 'Flutter.RebuiltWidgets', 'timestamp': error['timestamp'], 'extensionData': {'events': [1, 3, 2, 1, 9, 40]}}
        sent = request(1, 'POST', '/trips', 500)
        repeated = [*(request(number, 'GET', '/trips', 200) for number in (2, 3)), request(4, 'HEAD', '/online', 200)]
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
        dio = {f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}
        self.update(**{'libraries': {**READ_EXACTLY, **dio}, 'clients': ['objects/1', 'objects/2'], 'screens': list(screens), **values})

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
        self.assertEqual(self.steps(), ['drag(() => place(2, "Cairo"), Offset(0, 400))', *['drag(() => Offset(120, 240), Offset(0, 400))'] * 3])
        self.with_dio(trips, trips, loading, empty, empty, told=[[0, 'GET', uri, 1], [1, 'GET', uri, 1]])
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips: swipe down Cairo']}).splitlines()[0],
                         'Step 1, `states /trips: swipe down Cairo`: the app sent no second request after `swipe down Cairo`. A pull works only on something that scrolls, so a short or empty screen needs `AlwaysScrollableScrollPhysics`.')

    def test_a_state_that_looks_like_another_one_names_it(self):
        home, loading, bare = [screen(*items) for items in ([('text', 'Home'), ('text', 'Open')], [('text', 'My trips'), ('progress indicator', '', '', '40', '74')], [('text', 'My trips')])]
        uri = 'https://api.example.invalid/v1/trips'
        self.with_dio(home, home, loading, bare, home, home, bare, home, home, bare, bare, home, bare, home='Home', told=[[number, 'GET', uri, number % 2] for number in range(4)])
        answer = self.ask('drive_app', {'steps': ['states /trips: tap Open']})
        self.assertEqual([line for line in answer.splitlines() if line.startswith('`/trips`')],
                         ['`/trips`, loading:', '`/trips`, empty:', '`/trips`, failed with a 500: the same screen as `empty`.', '`/trips`, offline: the same screen as `empty`.', '`/trips`, without a fake: the same screen as `empty`.'])

    def test_the_way_to_a_screen_can_have_several_steps(self):
        kinds = {'handlePopRoute': 'back', 'attachRootWidget': 'reopen', 'tap(() => place(': 'tap'}
        for way, taken in {'back then tap Go back': ['back', 'tap'], 'reopen; tap Home, then tap Go back': ['reopen', 'tap', 'tap']}.items():
            with self.subTest(way=way):
                self.with_dio(screen(('text', 'Home'), ('text', 'Go back')), told=[[number, 'GET', 'https://api.example.invalid/trips', 1] for number in range(4)])
                self.calls()
                self.ask('drive_app', {'steps': [f'states /trips: {way}']})
                self.assertEqual([next(kind for part, kind in kinds.items() if part in code) for code in self.steps()], taken * 4)

    def test_an_app_that_can_not_be_opened_again_is_restarted(self):
        home, blank, afresh = screen(('text', 'Trips')), screen(), screen(('text', 'Home'))
        why = 'opening this app again closes `AppCubit, NetCubit`, which its locator then gives out closed'
        again = {'after restart': {'screens': [afresh], 'after restart': {'screens': [afresh]}}}
        self.with_dio(home, blank, closes='AppCubit, NetCubit', **again)
        self.calls()
        reopen = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['reopen', 'look']}}}
        first, second = [answer['content'][0]['text'].splitlines() for answer in self.talk(reopen, reopen)]
        for answer in (first, second):
            self.assertEqual(answer[0], f'`reopen` restarted the app, because {why}.')
            self.assertIn('- "Home"', answer)
        self.assertEqual(self.calls('hot_restart', 'step'), ['step', 'hot_restart', 'hot_restart'])
        self.with_dio(home, home, blank, closes='AppCubit, NetCubit', **again)
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips: reopen']}).splitlines()[:3], [
            f'Step 1, `states /trips: reopen`: {why}. So this restarted the app, which takes the made-up replies away: name a way to that request without `reopen`.', 'On the screen now:', '- "Home"'])

    def test_an_app_that_breaks_when_it_is_opened_again_is_restarted(self):
        home, broken, half = screen(('text', 'Trips')), screen(('error widget', 'Failed assertion: is not true.')), screen(('text', 'Trips'), ('error widget', 'No plan'))
        afresh = {'screens': [screen(('text', 'Home'))]}
        reopen = {'steps': ['reopen', 'look']}
        self.update(screens=[home, broken], **{'after restart': afresh})
        answer = self.ask('drive_app', reopen).splitlines()
        self.assertEqual(answer[:3], ['`reopen` restarted the app, because opening this app again left only an error: Failed assertion: is not true.', 'On the screen now:', '- "Home"'])
        self.calls()
        self.update(screens=[home, half], **{'after restart': afresh})
        self.assertIn('- error widget "No plan"', self.ask('drive_app', reopen))
        self.assertEqual(self.calls('hot_restart'), [])

    def test_reopen_asks_for_the_language_that_somebody_chose(self):
        trips, home = screen(('text', 'Trips')), screen(('text', 'Home'))
        for libraries, asked in (({'package:easy_localization/src/easy_localization_controller.dart': 'parts/easy'}, ['saved()']), ({}, [])):
            with self.subTest(libraries=libraries):
                self.update(screens=[trips, home], libraries=libraries)
                self.assertIn('- "Home"', self.ask('drive_app', {'steps': ['reopen', 'look']}))
                self.assertEqual([step for step in self.steps() if 'reassemble' not in step and 'rootElement' not in step], asked)

    def test_an_error_that_stays_on_the_screen_is_not_told_as_gone(self):
        broken = screen(('text', 'Plan'), ('error widget', 'No plan'))
        self.update(screens=[broken])
        self.assertEqual(self.ask('drive_app', {'steps': ['look']}).splitlines()[-1], 'No new runtime errors: the one on the screen is from before.')

    def test_a_step_after_reopen_waits_for_the_first_screen(self):
        trips, blank, home, cairo = [screen(*items, due='') for items in ([('text', 'Trips')], [], [('text', 'Home', 'button')], [('text', 'Cairo')])]
        self.update(screens=[trips, blank], libraries=READ_EXACTLY, later=[1.6, home, cairo])
        self.assertIn('- "Cairo"', self.ask('drive_app', {'steps': ['reopen', 'tap Home']}))

    def test_takes_back_a_choice_before_it_sends_the_request_again(self):
        def chosen(time, seats):
            return screen(*(('text', name, 'button,selected' if name == time else 'button', at) for name, at in (('8:00', '40'), ('8:30', '80'))), ('text', seats))

        early, loading, empty, failed, offline, loaded = chosen('8:00', 'Seats'), *(chosen('8:30', seats) for seats in ('Loading', 'No seats', 'Try later', 'No network', 'Seat 4'))
        told = [[number, 'GET', 'https://api.example.invalid/trips', 1] for number in range(4)]
        self.with_dio(early, early, loading, empty, early, early, failed, early, early, offline, offline, early, loaded, told=told)
        self.ask('drive_app', {'steps': ['states /trips: tap 8:30']})
        first, second = 'tap(() => place(1, "8:00"))', 'tap(() => place(2, "8:30"))'
        self.assertEqual(self.steps(), [second, *[first, second] * 3])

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

    def test_the_first_request_of_an_app_never_reaches_the_server_either(self):
        exact = {f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}
        form, saving, failed, offline = [screen(('text', 'Save'), ('text', status), due='') for status in ('New trip', 'Saving', 'Try later', 'No network')]
        first = {'libraries': {**READ_EXACTLY, **exact}, 'clients': [], 'makes': ['objects/1', 'objects/2']}
        told = [[number, 'POST', 'https://api.example.invalid/trips', 0] for number in range(3)]
        self.with_dio(form, offline, form, saving, failed, told=told[:2], **first)
        self.assertEqual(self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines(), [
            '`POST /trips`, offline:', '- "Save"', '- "No network"', '`POST /trips`, loading:', '- "Save"', '- "Saving"', '`POST /trips`, failed with a 500:', '- "Save"', '- "Try later"',
            'Answered with made-up replies, which show the UI and not what the server sends:', '- POST api.example.invalid/trips: loading, 500 without a body', 'No new runtime errors.'])
        order = ['fake' if "state['set']" in given[-1] else given[0] for given in self.logged('refusing', 'step', 'fake') if "state['told']" not in given[-1] and given[-1] != '' or given[0] == 'no more']
        tap, path = 'tap(() => place(1, "Save"))', '"/trips(?:/.*)?/?\\$"'
        self.assertEqual(order[:5], [path, tap, 'fake', 'no more', tap])
        self.with_dio(form, form, form, saving, failed, form, offline, told=told, refused='false', **first)
        states = [line for line in self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines() if line.startswith('`')]
        self.assertEqual(states, ['`POST /trips`, loading:', '`POST /trips`, failed with a 500:', '`POST /trips`, offline:'])
        self.calls()
        home, broken, trips = [screen(('text', 'Trips'), ('text', shown), due='') for shown in ('Home', 'No network', 'Add')]
        self.with_dio(home, broken, home, trips, saving, failed, home, trips, offline, told=told, refused='true', **first)
        answer = self.ask('drive_app', {'steps': ['states POST /trips?draft=1: tap Trips then tap Add']})
        self.assertEqual([line for line in answer.splitlines() if line.startswith('`')], [f'`POST /trips?draft=1`, {state}:' for state in ('loading', 'failed with a 500', 'offline')])
        self.assertEqual(self.logged('refusing')[0], [path, '{"draft": "1"}'])
        self.with_dio(form, refused='false', **first)
        self.assertIn('nothing on the screen has that text.', self.ask('drive_app', {'steps': ['states POST /trips: tap Send']}))
        self.assertEqual(self.logged('refusing'), [[path, '{}'], ['no more', '']])

    def test_names_a_state_that_never_leaves_the_loading_one(self):
        form, saving, offline = [screen(('text', 'Save'), ('text', status)) for status in ('New trip', 'Saving', 'No network')]
        self.with_dio(form, form, saving, saving, saving, offline, told=[[number, 'POST', 'https://api.example.invalid/trips', 0] for number in range(3)])
        answer = self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines()
        self.assertEqual(answer[0], '`POST /trips`, failed with a 500: the screen still looks as it did while loading, after 10 seconds.')
        self.assertIn('`POST /trips`, failed with a 500: the same screen as `loading`.', answer)

    def test_does_not_wait_for_a_loading_state_that_nothing_can_end(self):
        exact = {f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}
        form, saving = screen(('text', 'Save'), ('text', 'New trip')), [('text', 'Save'), ('progress indicator', '', '', '40', '74')]
        took = {}
        for due, moving, seconds, why in (('', '', (2, 3), ', with no request, timer or call to the phone under way that could end it'), ('', '7', (2, 3), ', with no request, timer or call to the phone under way that could end it'),
                                          ('1', '', (10, 11), '')):
            with self.subTest(due=due, moving=moving):
                self.with_dio(form, form, *[screen(*saving, due=due, moving=moving)] * 2, libraries={**READ_EXACTLY, **exact}, told=[[number, 'POST', 'https://api.example.invalid/trips', 0] for number in range(3)])
                start = time.monotonic()
                answer = self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}).splitlines()
                took[due + moving] = time.monotonic() - start
                found = re.fullmatch(r'`POST /trips`, failed with a 500: the screen still looks as it did while loading, after (\d+) seconds(.*)\.', answer[0])
                self.assertIn(int(found[1]), seconds)
                self.assertEqual(found[2], why)
        self.assertLess(took['7'] - took[''], 3, took)

    def test_waits_after_a_failure_only_for_a_message_that_goes_by_itself(self):
        exact = {f'package:dio/src/{path}.dart': f'libraries/{name}' for path, name in (('dio', 'dio'), ('dio_mixin', 'client'), ('adapters/io_adapter', 'adapter'))}
        took = []
        for due in ('1', ''):
            form, saving, failed, offline = [screen(('text', 'Save'), ('text', status), due=until) for status, until in (('New trip', ''), ('Saving', ''), ('Try later', due), ('No network', ''))]
            self.with_dio(form, form, saving, failed, form, offline, libraries={**READ_EXACTLY, **exact}, told=[[number, 'POST', 'https://api.example.invalid/trips', 0] for number in range(3)])
            start = time.monotonic()
            self.assertIn('- "No network"', self.ask('drive_app', {'steps': ['states POST /trips: tap Save']}))
            took.append(time.monotonic() - start)
        self.assertGreater(took[0] - took[1], 2.5, took)

    def test_says_which_states_it_could_not_show_and_why(self):
        home, loading, details = [screen(('text', shown)) for shown in ('Home', 'One moment', 'Details')]
        form = 'write it as `states /trips: tap Trips`, with the step that makes the app send that request, or `reopen` for the first screen.'
        kept = 'the app sent no request that matches `/trips` after `tap Home`. It may keep what it loaded. Try `states /trips: reopen then tap Home`, with the steps that lead here after `reopen`.'
        late = 'the app sent that request with a client it made later, or without `dio`, and no fake can answer that.'
        sent = [request(1, 'GET', '/trips', 200), request(2, 'GET', '/trips/7?full=1', 200), request(3, 'GET', '/trips/7?full=1', 200), request(4, 'HEAD', '/online', 200)]
        other = 'the app sent no request that matches `/seats` after `tap Home`. It sent `GET /trips`, `GET /trips/7`: name that one, with `*` for an id.' + kept.split('`tap Home`.')[1].replace('/trips', '/seats')
        for step, why, after in (('states /trips', form, []), ('states /trips: ', form, []), ('states /trips: tap Home', kept, []), ('states /trips: tap Home', late, sent),
                                 ('states /seats: tap Home', other, sent)):
            with self.subTest(step=step, why=why):
                self.with_dio(home, home='Home', requests=[request(1, 'GET', '/home', 200, startTime=50)], **{'after requests': after})
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[:3], [f'Step 1, `{step.strip()}`: {why}', 'On the screen now:', '- "Home"'])
        uri = 'https://api.example.invalid/trips/1'
        self.with_dio(home, home, loading, home='Home', requests=[], answers={'handlePopRoute': 'none'}, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 0]])
        self.assertEqual(self.ask('drive_app', {'steps': ['states /trips/1: tap Home']}).splitlines()[0],
                         'Step 1, `states /trips/1: tap Home`: it could not send the request again: nothing on the screen has that text. Try `states /trips/1: reopen then tap Home`, with the steps that lead here after `reopen`.')
        self.with_dio(home, told=[[0, 'GET', uri, 0], [1, 'GET', uri, 1]])
        again = 'For a choice, take another one before it: `states /trips/1: tap <another choice> then tap Home`. For a screen that keeps what it loaded, try `states /trips/1: reopen then tap Home`, with the steps that lead here after `reopen`.'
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
        steps = ['fake /trips: loading', 'tap Open', 'fake /trips: Empty', 'fake /trips: 503 {"message": "Costs $5"}', 'tap My trips', f'fake POST /trips: 422 {{"message": "{"Full " * 20}"}}']
        answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps, 'picture': True}}})
        texts, pictures = answer['content'][::2], answer['content'][1::2]
        self.assertEqual([picture['data'] for picture in pictures], [drawing(shown) for shown in (loading, empty, failed)])
        address = 'GET api.example.invalid/v1/trips?page=1&token=(hidden)'
        self.assertEqual('\n'.join(text['text'] for text in texts).splitlines(), [
            '`fake POST /trips: 422 {"message": "Full Full Full Full Full …` answered nothing: no matching request followed it.',
            'After `fake /trips: loading`, `tap Open`:', '- "My trips"', '- progress indicator at 40,74',
            'After `fake /trips: Empty`:', '- "My trips"', '- "No trips"',
            'After `fake /trips: 503 {"message": "Costs $5"}`, `tap My trips`:', '- "My trips"', '- "Try later"',
            'After `fake POST /trips: 422 {"message": "Full Full Full Full Full …`: the screen looks the same as before.',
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

    def test_a_long_reply_is_written_once(self):
        uri = 'https://api.example.invalid/v1/trips'
        rows = json.dumps({'data': [{'id': number, 'city': 'Cairo'} for number in range(30)]})
        self.write('replies/trips.json', rows)
        self.with_dio(screen(('text', 'My trips')), told=[[0, 'POST', uri, 0, '{"city": "Giza", "password": "Trip-2026"}'], [0, 'POST', uri, 0, 'not JSON']])
        calls = [['fake /trips: replies/trips.json', 'fake /trips: 503 "replies/trips.json"'], ['fake /trips: again', 'fake POST /trips: 422 {"message": "Full"}'], [f'fake /seats: {rows}'], [f'fake /seats: {rows}'],
                 ['fake /cities: again'], ['fake /cities: replies/none.json'], ['fake /cities: ../other/trips.json']]
        answers = [answer['content'][0]['text'] for answer in self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps}}} for steps in calls))]
        given = [(fake['status'], fake['body']) for _, code in self.logged('fake') if "state['set']" in code
                 for fake in [json.loads('[' + code.split("state['set'](")[1].split('); return')[0].replace('\\$', '$') + ']')[1] or '{}'] for fake in [json.loads(fake)]]
        self.assertEqual(given, [(200, rows), (503, rows), (503, rows), (422, '{"message": "Full"}'), (200, rows), (200, rows)])
        hint = '`fake /seats: again` is enough to give the last reply once more.'
        self.assertEqual([hint in answer for answer in answers], [False, False, False, True, False, False, False])
        self.assertIn('Step 1, `fake /cities: again`: `/cities` got no made-up reply before, so there is none to give again.', answers[4])
        self.assertIn('there is no file `replies/none.json` in the project.', answers[5])
        self.assertIn('there is no file `../other/trips.json` in the project.', answers[6])

    def test_what_the_app_sent_to_a_made_up_reply_is_told(self):
        uri = 'https://api.example.invalid/v1/trips'
        sent = json.dumps({'city': 'Giza', 'password': 'Trip-2026', 'stops': [{'id': number, 'name': 'A stop on the way'} for number in range(40)]})
        self.with_dio(screen(('text', 'My trips')), told=[[0, 'POST', uri, 0, sent], [1, 'GET', uri, 0, '']], requests=[request(1, 'GET', '/trips/7', 200)])
        tap = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['fake POST /trips: {}', 'fake /trips: 500']}}}
        asks = [{'method': 'tools/call', 'params': {'name': 'http_requests', 'arguments': given}} for given in ({}, {'find': 'post'}, {'find': '/seats'})]
        drove, all_, posted, none = [answer['content'][0]['text'] for answer in self.talk(tap, *asks)]
        self.assertIn('- POST api.example.invalid/v1/trips: 200, sent {"city":"Giza","password":"(hidden, 9 characters)","stops":[', drove)
        self.assertIn('- GET api.example.invalid/v1/trips: 500 without a body\n', drove)
        self.assertIn('Answered with made-up replies, so the server never saw them:\n- POST api.example.invalid/v1/trips: 200\n- GET api.example.invalid/v1/trips: 500 without a body', all_)
        self.assertTrue(posted.startswith('Answered with made-up replies, so the server never saw them:\nPOST api.example.invalid/v1/trips: 200\nSent: {'), posted)
        self.assertNotIn('Trip-2026', drove + all_ + posted)
        self.assertNotIn('GET', posted)
        self.assertIn('No recorded request matches "/seats".', none)
        for seats, told in ((2, 'loading, 500 without a body, each time sent {"seats":2}'), (3, 'loading, sent {"seats":2}, 500 without a body, sent {"seats":3}')):
            self.with_dio(screen(('text', 'My trips')), told=[[0, 'POST', uri, 0, '{"seats": 2}'], [1, 'POST', uri, 0, json.dumps({'seats': seats})]])
            self.assertIn(f'- POST api.example.invalid/v1/trips: {told}\n', self.ask('drive_app', {'steps': ['fake POST /trips: loading', 'fake POST /trips: 500']}))

    def test_a_change_that_the_app_repeats_after_the_call_is_named(self):
        uri, sent, reply = 'https://api.example.invalid/trips', '{"seats":2}', '503 without a body'
        self.with_dio(screen(('text', 'Save')), told=[[0, 'POST', uri, 0, sent, reply]])
        drive = lambda *steps: {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps)}}}
        answers = self.talk(
            drive('fake POST /trips: 503', 'tap Save'), lambda: self.update(told=[[None, 'POST', uri, 0, sent, reply]]), drive('look'), lambda: self.update(told=[]), drive('look'),
            drive('fake POST /trips: {}', 'tap Save'), lambda: self.update(replies=None), drive('look'))
        faked, repeated, quiet, _, gone = [answer['content'][0]['text'] for answer in answers]
        self.assertIn(f'- POST api.example.invalid/trips: {reply}, sent {sent}\n', faked)
        self.assertIn(f'- POST api.example.invalid/trips: {reply} again, since the app repeated the request that got it, sent {sent}\n', repeated)
        for answer in (quiet, gone):
            self.assertEqual(answer.splitlines(), ['On the screen now:', '- "Save"', 'No new runtime errors.'])
        self.assertEqual(['in' if code == '' else 'out' for _, code in self.logged('fake') if code == '' or "state['end']()" in code], ['in', 'in', 'out'])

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
        self.assertIn('the app has made no `dio` client yet. Open a screen that sends a request first, or use `states`, which needs none.', self.ask('drive_app', {'steps': ['fake /trips: 500']}))
        self.with_dio(shown, clients=[], registered={'kind': 'PlainInstance', 'id': 'objects/3'})
        self.update(libraries={**self.state['apps'][self.address]['libraries'], 'package:get_it/get_it.dart': 'libraries/locator'})
        self.calls()
        self.assertNotIn('the app has made no', self.ask('drive_app', {'steps': ['fake /trips: 500']}))
        self.assertEqual(self.logged('fake')[0][0], {'client0': 'objects/3', 'offline': 'objects/offline'})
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

    def test_a_picture_is_sharp_enough_to_read_and_a_heavy_one_is_made_lighter(self):
        code = '''
            Object.defineProperty(process, 'platform', { value: process.argv[2] });
            const { lighter, pictureWidth } = await import(`${process.argv[1]}/pictures.mjs`);
            const heavy = (kind, bytes) => ({ type: kind, mimeType: 'image/png', data: Buffer.alloc(bytes, 7).toString('base64') });
            const told = await Promise.all([heavy('image', 400000), heavy('image', 100000), { type: 'text', text: 'Trips' }].map(lighter));
            console.log(JSON.stringify([[402, 874, 820, 1024].map(pictureWidth), told.map(({ mimeType, data = '' }) => [mimeType, data.length])]));
        '''
        sips = self.base / 'bin/sips'
        sizes = [533336, 133336]
        for platform, script, wanted in (('darwin', 'head -c 3000 /dev/zero > "${@: -1}"', ['image/jpeg', 4000]), ('darwin', 'exit 1', ['image/png', sizes[0]]),
                                         ('darwin', 'head -c 900000 /dev/zero > "${@: -1}"', ['image/png', sizes[0]]), ('linux', 'head -c 3000 /dev/zero > "${@: -1}"', ['image/png', sizes[0]])):
            with self.subTest(platform=platform, script=script):
                sips.write_text(f'#!/bin/bash\n{script}\n')
                sips.chmod(0o755)
                done = subprocess.run([NODE, '--input-type=module', '-e', code, SERVER.parent.as_uri(), platform], env=self.env, capture_output=True, encoding='utf-8', timeout=30)
                self.assertEqual(json.loads(done.stdout), [[603, 1311, 820, 1024], [wanted, ['image/png', sizes[1]], [None, 0]]], done.stderr)
        self.assertEqual([path.name for path in self.base.glob('flutter-knowledge-picture-*')], [])

    def test_an_app_on_this_computer_is_looked_for_once_and_asked_directly(self):
        walk = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Next', 'look', 'tap Save']}}}
        broken = self.error('A RenderFlex overflowed by 40 pixels on the right.', CARD + ':5:6')
        shown = {'screens': [screen(('text', 'Next', 'button')), screen(('text', 'Save', 'button')), screen(('text', 'Saved')), screen(('text', 'Next', 'button'))], 'after Extension': [broken]}
        self.update(**json.loads(json.dumps(shown)))
        through_dart = self.ask('drive_app', walk['params']['arguments'])
        self.assertIn('A RenderFlex overflowed by 40 pixels', through_dart)
        self.calls()
        with self.on_this_computer(**shown, started=(time.time() - 300) * 1000):
            first, _, errors = self.talk(walk, {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {}}}, {'method': 'tools/call', 'params': {'name': 'get_runtime_errors'}})
            self.assertEqual(first['content'][0]['text'], through_dart)
            self.assertIn('A RenderFlex overflowed by 40 pixels', errors['content'][0]['text'])
            self.assertEqual(self.calls('daemons', 'dtd'), ['daemons'])

    def test_an_app_on_this_computer_loads_a_change_without_the_dart_server(self):
        change = lambda: self.write(SCREEN, f'{time.time()}\n')
        load = {'method': 'tools/call', 'params': {'name': 'hot_reload'}}
        shown = {'screens': [screen(('text', 'Trips'))], 'started': (time.time() - 300) * 1000}
        for options, calls, answer in (
            ({}, ['daemons', 'hot_reload'], 'Hot reloaded the app. No runtime errors.'),
            ({'hot_reload': 'refuse'}, ['daemons', 'hot_reload', 'hot_restart'], 'A hot reload could not apply this change, so this restarted the app. No runtime errors.'),
            ({'lists': False}, ['daemons', 'dtd', 'hot_reload'], 'Hot reloaded the app. No runtime errors.'),
            ({'services': {}}, ['daemons', 'hot_reload'], 'Hot reloaded the app. No runtime errors.'),
        ):
            with self.subTest(options), self.on_this_computer(**shown, **options):
                self.age_files()
                loaded, = self.talk(change, load)
                self.assertEqual(loaded['content'][0]['text'].splitlines(), [answer, CLEAN])
                self.assertEqual(self.calls('daemons', 'dtd', 'hot_reload', 'hot_restart'), calls)

    def test_a_restarted_app_is_recorded_from_its_first_request(self):
        with self.on_this_computer(screens=[screen(('text', 'Home'))], requests=[request(1, 'GET', '/home', 200)], recording=True):
            restarted, sent = self.talk(*({'method': 'tools/call', 'params': {'name': name, 'arguments': given}} for name, given in (('hot_reload', {'restart': True}), ('http_requests', {}))))
        self.assertIn('Hot restarted the app.', restarted['content'][0]['text'])
        self.assertIn('- GET api.example.invalid/home 200', sent['content'][0]['text'])

    def test_a_restart_is_over_when_the_first_requests_are_answered(self):
        loading = request(2, 'GET', '/trips', None, response={})
        start = {'screens': [screen(('text', 'Trips'))], 'now': 1000, 'requests': [], 'after restart': {'now': 9000, 'requests': [loading], 'screens': [screen(('text', 'Loading'))]}}
        log = self.fake / 'calls.log'

        def reply():
            while not (log.exists() and 'hot_restart' in log.read_text()):
                time.sleep(.05)
            time.sleep(2)
            self.update(requests=[request(2, 'GET', '/trips', 200)], screens=[screen(('text', 'Cairo'))], Extension=[broken])

        broken = self.error('Null check operator used on a null value', SCREEN + ':8:9')
        for tool, given, wanted in (('drive_app', {}, 'On the screen now:\n- "Cairo"'), ('hot_reload', {'restart': True}, 'Null check operator used on a null value')):
            with self.subTest(tool), self.on_this_computer(**json.loads(json.dumps(start))):
                self.write('lib/app_injection.dart', f'{tool}\n')
                threading.Thread(target=reply, daemon=True).start()
                self.assertIn(wanted, self.ask(tool, given))
                log.unlink()

    def test_an_app_that_a_debugger_holds_or_that_was_restarted_says_so(self):
        held = {'kind': 'PauseBreakpoint', 'topFrame': {'location': {'script': {'uri': 'package:app/feature/trips/trips_cubit.dart'}, 'line': 12}}}
        with self.on_this_computer(screens=[screen(('text', 'Trips'))], paused=held, instead=lambda method: None if method.startswith('ext.dart') else ...):
            self.assertEqual(self.ask('drive_app'), 'drive_app failed: a debugger holds the app at lib/feature/trips/trips_cubit.dart:12, so it neither draws nor answers. It goes on when the user resumes it there.')
        asked = []

        def goes_away(method):
            asked.append(method)
            if 'evaluate' not in asked:
                return ...
            return [{'error': {'code': 113, 'message': 'Expression compilation error'}} if method == 'evaluate' else {'type': 'Sentinel', 'kind': 'Collected', 'valueAsString': '<collected>'}]

        with self.on_this_computer(screens=[screen(('text', 'Trips'))], instead=goes_away):
            self.assertEqual(self.ask('drive_app'), 'drive_app failed: the app was restarted or closed meanwhile, not by this call. Look at it again before you go on.')

    def test_it_waits_while_the_app_draws_a_frame(self):
        self.update(screens=[screen(('text', 'Next', 'button')), screen(('text', 'Done'))], frames=40)
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next']}).splitlines(), ['On the screen now:', '- "Done"', 'No new runtime errors.'])

    def test_an_app_that_closes_during_a_step_is_told_with_that_step(self):
        def closes(method):
            log = self.fake / 'calls.log'
            return 'closes' if log.exists() and '"step"' in log.read_text() else ...

        with self.on_this_computer(screens=[screen(('text', 'Trips'), ('text', 'Pay', 'button'))], instead=closes):
            self.assertEqual(self.ask('drive_app', {'steps': ['look', 'tap Pay', 'look']}),
                             'The app closed by itself during step 2, `tap Pay`. `drive_app` starts it again. The console that it was started from has the reason.')

    def test_a_number_that_counts_no_field_can_be_its_name(self):
        self.update(screens=[screen(('field', 'Name'), ('field', '0'))])
        self.ask('drive_app', {'steps': ['enter 0: 5', 'enter 1: Mona']})
        self.assertEqual([re.search(r'enter\((\d+), (.*)\)', step).groups() for step in self.steps()], [('2', '"5"'), ('1', '"Mona"')])

    def test_a_field_without_a_name_goes_by_its_number(self):
        fields = [('field', 'Phone'), ('field', ''), ('field', '', '', '10', '20', '', '0100')]
        self.update(screens=[screen(*fields)] * 3)
        answer = self.ask('drive_app', {'steps': ['enter #2: Cairo', 'enter Phone: 0111']})
        self.assertEqual(answer.splitlines()[-4:-1], ['- field "Phone", empty', '- field #2, empty', '- field #3, has "0100"'])
        self.assertEqual(self.steps(), ['enter(2, "Cairo")', 'enter(1, "0111")'])

    def test_a_field_without_a_name_goes_by_the_text_before_it(self):
        fields = [('text', 'Seats'), ('field', 'e.g. 3'), ('text', 'Frame number'), ('field', ''), ('text', 'Notes', 'button'), ('field', ''), ('text', 'Twice'), ('field', ''), ('text', 'Twice')]
        self.update(screens=[screen(*fields)])
        answer = self.ask('drive_app', {'steps': ['enter Frame number: 1234', 'enter field after "Frame number": 5678', 'enter #4: x']}).splitlines()
        self.assertEqual([line for line in answer if 'field' in line], ['- field "e.g. 3", empty', '- field after "Frame number", empty', '- field #3, empty', '- field #4, empty'])
        self.assertEqual(self.steps(), ['enter(4, "1234")', 'enter(4, "5678")', 'enter(8, "x")'])

    def test_fields_that_share_a_hint_go_by_the_text_before_them(self):
        def form(arms=''):
            more = [('text', text) for text in ('Your size', 'All in centimeters', 'Measure in the morning', 'Before breakfast', 'Every two weeks')]
            return screen(*more, ('text', 'ARMS'), ('field', '00', '', '30', '40', '', arms), ('text', 'LEGS'), ('field', '00', '', '30', '120'), ('field', 'Notes'))

        self.update(screens=[form(), form('12')])
        self.assertIn('- new: field "00" after "ARMS", has "12"\n- gone: field "00" after "ARMS", empty\n', self.ask('drive_app', {'steps': ['look', 'enter ARMS: 12', 'look']}))
        self.assertEqual(self.steps(), ['enter(7, "12")'])
        self.update(screens=[form()])
        self.assertEqual(self.ask('drive_app', {'steps': ['enter CHEST: 12']}).splitlines()[0], 'Step 1, `enter CHEST: 12`: no field on the screen has that name. The fields there are "ARMS", "LEGS", "Notes".')

    def test_the_name_over_a_field_wins_over_a_sentence_that_holds_it(self):
        fields = [('text', 'We call your phone before delivery'), ('field', 'Name'), ('text', 'Phone'), ('field', '+20 1XX'), ('text', 'Date of birth *'), ('field', 'DD'), ('text', 'Your frame'), ('text', 'as on the papers'), ('field', 'ABC')]
        self.update(screens=[screen(*fields)])
        answer = self.ask('drive_app', {'steps': ['enter Phone: 0100', 'enter Date of birth: 15', 'enter Your frame: 12', 'enter Name: Mona']}).splitlines()
        self.assertEqual(self.steps(), ['enter(4, "0100")', 'enter(6, "15")', 'enter(9, "12")', 'enter(2, "Mona")'])
        self.assertEqual(answer[:2], ['`enter Date of birth` used the field "DD".', '`enter Your frame` used the field "ABC".'])
        self.update(screens=[screen(*fields[:2], ('field', 'Address'))])
        self.assertIn('no field on the screen has that name. The fields there are "Name", "Address".', self.ask('drive_app', {'steps': ['enter Phone: 0100']}))
        self.assertFalse((self.fake / 'calls.log').read_text().count('enter('))

    def test_a_text_without_a_field_goes_into_the_only_one(self):
        code = screen(('text', 'We sent a code'), ('field', 'Code'), ('text', 'Verify', 'button', '30', '90'))
        self.update(screens=[code])
        answer = self.ask('drive_app', {'steps': ['enter 12:30', 'look']}).splitlines()
        self.assertEqual((answer[0], self.steps()), ('`enter` without a field used the field "Code", the only one on the screen.', ['enter(2, "12:30")']))
        self.update(screens=[code])
        self.ask('drive_app', {'steps': ['type "48 20"']})
        self.assertEqual(self.steps(), ['enter(2, "48 20")'])
        for page, step, fields in ((code, 'enter Code 123456', ' The field there is "Code".'), (code, 'enter code', ' The field there is "Code".'), (code, 'enter 1234 into the code field', ' The field there is "Code".'), (code, 'enter 1234 then tap Verify', ' The field there is "Code".'),
                                   (screen(('field', 'Name'), ('field', 'Phone')), 'enter 0100', ' The fields there are "Name", "Phone".'), (screen(('text', 'Trips')), 'enter 0100', '')):
            with self.subTest(step, fields=fields):
                self.update(screens=[page])
                self.assertEqual(self.ask('drive_app', {'steps': [step]}).splitlines()[0], f'Step 1, `{step}`: write it as `enter <field>: <text>`.{fields}')
                self.assertEqual(self.steps(), [])

    def test_a_title_that_is_drawn_twice_moves_no_text_into_another_field(self):
        twice, form = [('text', 'Welcome', '', '195', '120')] * 2, [('field', 'E-mail', '', '195', '300'), ('field', 'Password', 'obscured', '195', '380'), ('text', 'Frame', '', '195', '420'), ('text', 'as on the papers', '', '195', '440'), ('field', 'ABC', '', '195', '460')]
        self.update(screens=[screen(*twice, *form)])
        answer = self.ask('drive_app', {'steps': ['enter E-mail: sara@mail.example', 'enter Password: 1234', 'enter Frame: 12']})
        self.assertEqual(self.steps(), ['enter(3, "sara@mail.example")', 'enter(4, "1234")', 'enter(7, "12")'])
        self.assertIn('`enter Frame` used the field "ABC".', answer)

    def test_a_field_under_a_sheet_is_left_alone(self):
        under = [('text', 'Trips', '', '10', '20', 'covered'), ('field', 'Search', '', '10', '20', 'covered'), ('field', 'City', '', '10', '900', 'off')]
        self.update(screens=[screen(*under, ('text', 'New trip'), ('field', 'Name'), behind='3')])
        under_it, unknown, _ = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step]}}} for step in ('enter Search: Cairo', 'enter Trips: Cairo', 'enter #1: Mona')))
        self.assertIn('Step 1, `enter Search: Cairo`: a sheet, dialog or menu is open over that field. The field there is "Name".', under_it['content'][0]['text'])
        self.assertIn('Step 1, `enter Trips: Cairo`: no field on the screen has that name. The field there is "Name".', unknown['content'][0]['text'])
        self.assertEqual(self.steps(), ['enter(5, "Mona")'])
        self.update(screens=[screen(('text', 'Code'), ('field', 'PIN', '', '10', '20', 'covered'))])
        self.ask('drive_app', {'steps': ['enter PIN: 1234']})
        self.assertEqual(self.steps(), ['enter(2, "1234")'])

    def test_a_form_that_goes_on_below_is_filled_in_one_call(self):
        above, below = (screen(*fields, further=further) for fields, further in (([('text', 'Name'), ('field', '')], 'down'), ([('text', 'Seats'), ('field', '')], 'up')))
        self.update(screens=[above, above, below], answers={'scroll(AxisDirection': ''})
        answer = self.ask('drive_app', {'steps': ['enter Name: Mona', 'enter Seats: 3']})
        self.assertNotIn('Step', answer)
        self.assertEqual(self.steps(), ['enter(2, "Mona")', 'scroll(AxisDirection.down)', 'enter(2, "3")'])

    def test_a_window_of_ios_ends_the_walk_with_its_picture(self):
        home, next_one = [('text', 'Next', 'button')], [('text', 'Trips')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, **ASKS), screen(*next_one, called=''))
        about = "iOS shows a window over the app for `geolocator#ask`, which these steps can't reach. Answer it with the simulator's own control (device SIM-7), then go on here without a pause: the call waits for the app. The step `location <latitude>, <longitude>` before such a tap allows it and says where the phone is."
        tap = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Next', 'tap Trips']}}}
        opened, still, after = [answer['content'] for answer in self.talk(tap, tap, lambda: self.update(screens=[screen(*next_one, called='')] * 2), {**tap, 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Trips']}}})]
        self.assertEqual([part['type'] for part in opened], ['text', 'image'])
        self.assertEqual(base64.b64decode(opened[1]['data']), (self.fake / 'window.jpg').read_bytes())
        self.assertEqual(opened[0]['text'].splitlines(), [f'After step 1, `tap Next`: {about} The step after it did not run.', 'No new runtime errors.'])
        self.assertEqual(still[0]['text'].splitlines()[0], f'{about} None of the steps was taken.')
        self.assertEqual([part.get('text') for part in after], ['The screen looks the same as before the steps:\n- "Trips"\nNo new runtime errors.'])

    def test_the_app_at_another_size_is_no_window(self):
        home, other = screen(('text', 'Scan'), called=''), screen(('text', 'Scan'), **ASKS)
        self.on_a_simulator(home, other, home, languages='')
        self.assertEqual(self.ask('drive_app', {'steps': ['look', 'fit 2']}).splitlines(), ['At the start:', '- "Scan"', 'On a 320x568 phone with text at 2: the screen looks the same as before.', 'No new runtime errors.'])
        self.on_a_simulator(home, other, screen(('text', 'Scan'), **ASKS), languages='')
        self.assertIn('iOS shows a window over the app for `geolocator#ask`', self.ask('drive_app', {'steps': ['look', 'fit 2']}))

    def test_a_window_that_ios_opens_late_is_still_seen(self):
        home = [('text', 'Next', 'button')]
        asks = screen(*home, **ASKS)
        about = '`geolocator#ask`'
        seen = self.fake / 'asked'

        def answer_it():
            while not seen.exists():
                time.sleep(.05)
            self.update(screens=[screen(('text', 'Trips'), called='')])

        for name, opens, wanted in (('late', 1.5, f'iOS shows a window over the app for {about}'), ('never', 60, f'The app waits for the phone to answer {about}. The step `location <latitude>, <longitude>` before such a tap allows it'), ('answered', 60, 'On the screen now:\n- "Trips"')):
            with self.subTest(name):
                self.on_a_simulator(screen(*home, called=''), asks)
                seen.unlink(missing_ok=True)
                self.state['opens after'] = opens
                self.save()
                if name == 'answered':
                    threading.Thread(target=answer_it, daemon=True).start()
                self.assertIn(wanted, self.ask('drive_app', {'steps': ['tap Next']}))

    def test_a_window_that_opens_while_it_looks_is_told(self):
        shown = [('text', 'Map')]
        self.on_a_simulator(screen(('text', 'Next', 'button')), screen(*shown, due='1'), later=[.4, screen(*shown, **ASKS)])
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next', 'look', 'tap Map']}).splitlines()[0],
                         "After step 2, `look`: iOS shows a window over the app for `geolocator#ask`, which these steps can't reach. Answer it with the simulator's own control (device SIM-7), "
                         'then go on here without a pause: the call waits for the app. The step `location <latitude>, <longitude>` before such a tap allows it and says where the phone is. The step after it did not run.')
        self.on_a_simulator(screen(*shown))
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look']}}}

        def open_it():
            self.state['asks'] = 'inactive'
            self.save()
            self.update(screens=[screen(*shown, phase='inactive')])

        before, after = (answer['content'][0]['text'].splitlines()[0] for answer in self.talk(look, open_it, look))
        self.assertEqual(before, 'On the screen now:')
        self.assertTrue(after.startswith("iOS shows a window over the app, which these steps can't reach."), after)

    def test_a_call_goes_on_while_the_answered_window_still_closes(self):
        home = [('text', 'Next', 'button')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, **ASKS))
        log = self.fake / 'calls.log'

        def close():
            limit = time.monotonic() + 30
            while time.monotonic() < limit and not (log.exists() and log.read_text().count('"io"') > 2):
                time.sleep(.02)
            self.update(screens=[screen(('text', 'Trips'), called='')])

        def answer_it():
            log.unlink()
            threading.Thread(target=close, daemon=True).start()

        tap, look = ({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': steps}}} for steps in (['tap Next'], []))
        opened, after = (answer['content'][0]['text'].splitlines() for answer in self.talk(tap, answer_it, look))
        self.assertIn('iOS shows a window over the app', opened[0])
        self.assertEqual(after[:2], ['On the screen now:', '- "Trips"'])

    def test_what_moves_in_the_app_is_no_window(self):
        home = [('text', 'Next', 'button')]
        for opens, wanted in ((False, 'The app waits for the phone to answer `share#text`.'), (True, 'iOS shows a window over the app for `share#text`')):
            with self.subTest(opens=opens):
                self.on_a_simulator(screen(*home, called=''), screen(*home, asked='com.app/share#text', called='com.app/share#text'), film=True)
                self.state['asks'] = 'share#text' if opens else 'nothing'
                self.save()
                self.assertIn(wanted, self.ask('drive_app', {'steps': ['tap Next']}))

    def test_a_call_that_the_phone_answers_late_is_waited_for(self):
        self.update(screens=[screen(('text', 'Sign in', 'button'), called=''), screen(('text', 'One moment'), asked='example.auth/api#signIn', called='example.auth/api#signIn')], libraries=READ_EXACTLY)
        log = self.fake / 'calls.log'

        def sign_in():
            while not (log.exists() and 'Sign in' in log.read_text()):
                time.sleep(.05)
            time.sleep(8.5)
            self.update(screens=[screen(('text', 'Trips', 'button'), called=''), screen(('text', 'Cairo'), called='')])

        threading.Thread(target=sign_in, daemon=True).start()
        self.assertIn('On the screen now:\n- "Cairo"', self.ask('drive_app', {'steps': ['tap Sign in', 'tap Trips']}))

    def test_a_call_to_the_phone_that_opens_nothing_is_no_window(self):
        home = [('text', 'Next', 'button')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, called='com.app/log#event'))
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next']}).splitlines()[0], 'The screen looks the same as before the steps:')
        self.update(screens=[screen(*home, called=''), screen(*home, asked='com.app/share#text', called='com.app/share#text')], libraries=READ_EXACTLY)
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next']}).splitlines()[0],
                         "The app waits for the phone to answer `share#text`. When that opened a window of the phone, these steps can't reach it.")

    def test_an_edge_that_the_phone_draws_a_little_beside_is_no_window(self):
        home = [('text', 'Next', 'button')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, called='com.app/log#event'))
        shown = Image.new('RGB', (200, 400), (255,) * 3)
        shown.paste((0,) * 3, (22, 77, 182, 302))
        shown.save(self.fake / 'phone.bmp')
        self.update(pixels=base64.b64encode(bytes(0 if 4 <= column < 36 and 15 <= row < 60 else 255 for row in range(80) for column in range(40))).decode())
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Next']}).splitlines()[0], 'The screen looks the same as before the steps:')

    def test_a_bar_that_ios_draws_is_tapped_by_name_and_in_the_picture(self):
        bar = {'natives': '0,700,400,100'}
        home, profile = (screen(('native', 'Home', marks), ('native', 'Profile', other), **bar) for marks, other in (('selected', ''), ('', 'selected')))
        self.on_a_simulator(home, profile, home)
        text, picture = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Profile', 'tap Home'], 'picture': True}}})[0]['content']
        self.assertEqual(text['text'].splitlines(), ['The phone draws "Profile", not Flutter, so this called what its widget does for a tap.', 'The screen looks the same as before the steps:',
                                                     '- native "Home", selected', '- native "Profile"', 'No new runtime errors.'])
        self.assertEqual(base64.b64decode(picture['data']), (self.fake / 'phone.jpg').read_bytes())
        self.assertEqual(self.steps(), ['native(2, "Profile")', 'native(1, "Home")'])
        self.update(screens=[home], answers={'native(': 'none'})
        self.assertIn('Step 1, `tap Profile`: the phone draws it, not Flutter, so only a tool that controls the simulator itself can touch it.', self.ask('drive_app', {'steps': ['tap Profile']}))

    def asking_for_a_picture(self, call='pickImage', **values):
        asks = f'plugins.flutter.io/image_picker#{call}'
        home = [('text', 'Add', 'button')]
        self.update(**{'libraries': {**READ_EXACTLY, 'dart:io': 'parts/io', PICKER: 'libraries/photos'}, 'place': '/sdk/flutter_tester', 'answers': {'copied(': '/phone/photo.png'},
                       'screens': [screen(*home, called=''), screen(*home, asked=asks, called=asks), screen(('text', 'Added'), called='')], **values})

    def given(self):
        return [code for code, in self.logged('photo') if "['stop']" not in code]

    def test_a_step_gives_the_app_the_picture_it_asks_for(self):
        self.write('test/cat.png', 'png')
        for call, step, wanted in (('pickImage', 'photo', "'/phone/photo.png'"), ('pickImage', 'choose a photo test/cat.png', "'/phone/photo.png'"), ('pickImage', 'photo none', 'null'),
                                   ('pickVideo', 'video test/cat.png', "'/phone/photo.png'"), ('pickMultiImage', 'photo 2', "<String>['/phone/photo.png', '/phone/photo.png']"),
                                   ('pickMedia', 'photo none', '<String>[]')):
            with self.subTest(call=call, step=step):
                self.asking_for_a_picture(call)
                answer = self.ask('drive_app', {'steps': ['tap Add', step, 'look']})
                self.assertEqual(answer.splitlines(), ['On the screen now:', '- "Added"', 'No new runtime errors.'])
                self.assertEqual([code.replace('"', "'") for code in self.given()], [f"state['give'](<Object?>[{wanted}])"])
        for step, code in (('photo denied', 'photo_access_denied'), ('camera denied', 'camera_access_denied')):
            with self.subTest(step):
                self.asking_for_a_picture()
                self.ask('drive_app', {'steps': ['tap Add', step]})
                self.assertIn(f"state['deny'](\"{code}\"", self.given()[0])

    def test_a_picture_named_before_the_tap_waits_for_it(self):
        self.asking_for_a_picture()
        self.assertIn('- "Added"', self.ask('drive_app', {'steps': ['photo', 'tap Add', 'look']}))
        self.assertEqual(len(self.given()), 1)
        self.update(screens=[screen(('text', 'Add', 'button'), called='')])
        self.assertIn('`photo` answered nothing: the app did not ask for it after that.', self.ask('drive_app', {'steps': ['photo', 'tap Add', 'look']}))

    def test_a_picture_that_cannot_be_given_says_why(self):
        for call, step, why in (('pickImage', 'photo dog.png', 'there is no file `dog.png` in the project.'), ('pickImage', 'photo 2', 'the app asks for one picture.'),
                                ('pickVideo', 'video', 'the app asks for a video, and none can be made up. Name one: `photo <file.mp4>`.'), ('pickMultiImage', 'photo 21', 'it gives 20 pictures at most.')):
            with self.subTest(step):
                self.asking_for_a_picture(call)
                self.assertIn(f'Step 2, `{step}`: {why}', self.ask('drive_app', {'steps': ['tap Add', step]}))
        self.asking_for_a_picture(screens=[screen(('text', 'Add', 'button'), called='')])
        self.assertIn('Step 1, `photo`: the app asks for no picture at this point.', self.ask('drive_app', {'steps': ['photo']}))
        self.asking_for_a_picture(libraries=READ_EXACTLY)
        self.assertIn('only a photo that the app asks for with `image_picker` can be given here, and this app does not use it.', self.ask('drive_app', {'steps': ['tap Add', 'photo']}))

    def test_a_step_answers_the_check_of_a_face_or_fingerprint(self):
        asks, home = 'plugins.flutter.io/local_auth#', [('text', 'Unlock', 'button')]
        older = {**READ_EXACTLY, f'{UNLOCK}default_method_channel_platform.dart': 'libraries/unlock'}
        newer = {**older, f'{UNLOCK}types/auth_exception.dart': 'parts/reasons'}
        supported = screen(*home, asked=f'{asks}isDeviceSupported', called=f'{asks}isDeviceSupported')
        checks = screen(*home, asked=f'{asks}authenticate', called=f'{asks}authenticate')
        for step, libraries, wanted in (('face ok', newer, "state['give'](<Object?>[true])"), ('fingerprint', older, "state['give'](<Object?>[true])"), ('face no', older, "state['give'](<Object?>[false])"),
                                        ('Face ID cancelled', newer, "state['fail'](const LocalAuthException(code: LocalAuthExceptionCode.userCanceled), <String>[\"authenticate\"])")):
            for steps in (['tap Unlock', step, 'look'], [step, 'tap Unlock', 'look']):
                with self.subTest(steps):
                    self.update(libraries=libraries, screens=[screen(*home, called=''), supported, checks, screen(('text', 'Wallet'), called='')])
                    self.assertEqual(self.ask('drive_app', {'steps': steps}).splitlines(), ['On the screen now:', '- "Wallet"', 'No new runtime errors.'])
                    self.assertEqual(self.given(), ["state['give'](<Object?>[true])", wanted])
        self.update(libraries=newer, screens=[screen(*home, called=''), checks])
        self.assertIn('Step 2, `face maybe`: write `face ok` for a user that the phone recognises, or `face no` for one who cancels.', self.ask('drive_app', {'steps': ['tap Unlock', 'face maybe']}))
        self.update(libraries=newer, screens=[screen(*home, called='')])
        self.assertIn('Step 1, `face ok`: the app asks for no face or fingerprint at this point.', self.ask('drive_app', {'steps': ['face ok']}))
        self.update(libraries=READ_EXACTLY)
        self.assertIn('only a check that the app asks for with `local_auth` can be answered here, and this app does not use it.', self.ask('drive_app', {'steps': ['tap Unlock', 'face ok']}))

    def test_a_scanner_opens_and_reads_without_a_camera(self):
        scanner, home = 'dev.steenbakker.mobile_scanner/scanner/method#', [('text', 'Scan', 'button')]
        state, asks, opens = (screen(*home, asked=f'{scanner}{call}', called=f'{scanner}{call}') for call in ('state', 'request', 'start'))
        waits, found, refused = (screen(('text', text), called='') for text in ('Point it at the code', 'Trip 7', 'No camera'))
        for steps, screens, answers, wanted in ((['tap Scan', 'scan CODE-42'], [state, opens, waits, found], [], ['1', 'camera']), (['scan CODE-42', 'tap Scan'], [state, opens, waits, found], ['none'], ['1', 'camera']),
                                                (['tap Scan', 'scan denied'], [state, refused], [], ['refused']), (['scan denied', 'tap Scan'], [state, refused], [], ['refused'])):
            with self.subTest(steps):
                self.update(libraries={**READ_EXACTLY, SCANNER: 'libraries/scanner'}, screens=[screen(*home, called=''), *screens], answers={'send(': answers})
                self.assertEqual(self.ask('drive_app', {'steps': [*steps, 'look']}).splitlines(), ['On the screen now:', '- "No camera"' if 'scan denied' in steps else '- "Trip 7"', 'No new runtime errors.'])
                self.assertEqual(['camera' if 'textureId' in code else 'refused' if 'permissionDenied), <String>["state"]' in code else code.split('<Object?>[')[1].split(']')[0] for code in self.given()], wanted)
        self.update(**{'libraries': {**READ_EXACTLY, SCANNER: 'libraries/scanner'}, 'screens': [refused, opens, waits, found], 'refused scanner': 'again'})
        self.assertEqual(self.ask('drive_app', {'steps': ['scan CODE-42', 'look']}).splitlines(), ['The app had been refused the camera, so this started its scanner again with one.', 'On the screen now:', '- "Trip 7"', 'No new runtime errors.'])
        self.assertEqual(['camera' if 'textureId' in code else code for code in self.given()], ['camera'])
        self.update(libraries={**READ_EXACTLY, SCANNER: 'libraries/scanner'}, screens=[screen(*home, called='')], answers={'send(': 'none'})
        self.assertIn('`scan 1` answered nothing: the app did not ask for it after that.', self.ask('drive_app', {'steps': ['scan 1', 'tap Scan']}))
        self.on_a_simulator(screen(*home, called=''), asks)
        self.state['asks'] = 'request'
        self.save()
        self.assertIn('iOS shows a window over the app for `scanner#request`, which these steps can\'t reach.', told := self.ask('drive_app', {'steps': ['tap Scan']}))
        self.assertIn('The step `scan <code>` after such a tap, in the same call, gives the app a code without a camera or this window.', told)
        self.on_a_simulator(screen(*home, called=''))
        self.assertIn('Step 1, `scan 1`: ', told := self.ask('drive_app', {'steps': ['scan 1']}))
        self.assertIn('`mobile_scanner`', told)

    def test_a_screen_opens_by_the_name_of_its_route(self):
        self.write('lib/core/router/routes.dart', "class Routes {\n  static const trips = 'trips-screen';\n  static const trip = 'trip-screen';\n  static const about = 'about-us';\n}\n")
        self.write('lib/core/router/app_router.dart', 'Route? makeRoute(RouteSettings settings) => page(settings.arguments as TripParams, cubit: sl<TripCubit>());\n')
        self.write('lib/feature/trips/tags.dart', "const tags = ['trip-tag'];\n")
        self.write('lib/my_app.dart', "final app = MaterialApp(title: 'Trip', onGenerateRoute: makeRoute);\n")
        self.age_files()
        home, trip = screen(('text', 'Home')), screen(('text', 'Trip 7'))
        libraries = {**READ_EXACTLY, 'package:flutter/src/widgets/navigator.dart': 'parts/navigator', 'package:app/core/router/app_router.dart': 'libraries/router'}
        missing = "type 'Null' is not a subtype of type 'TripParams' in type cast"
        needed = '`trip-screen` seems to need a `TripParams` as its argument. Write it behind the name in Dart: `open trip-screen TripParams(…)`.'

        def opened(step, *screens, answer=''):
            self.update(screens=list(screens or (home, trip)), libraries=libraries, answers={'push(': answer})
            self.calls()
            return self.ask('drive_app', {'steps': [step, 'look']})

        self.assertEqual(opened('open trip-screen').splitlines(), ['On the screen now:', '- "Trip 7"', 'No new runtime errors.'])
        self.assertEqual(self.steps(), ['push("trip-screen", null)'])
        for name in ('trip', 'Routes.trip'):
            self.assertIn('- "Trip 7"', opened(f'open {name}'))
            self.assertEqual(self.steps(), ['push("trip-screen", null)'])
        self.assertIn('- "Trip 7"', opened('open trip-screen TripParams(id: 7)'))
        self.assertEqual(self.logged('argument', 'step'), [['libraries/router', 'TripParams(id: 7)'], ['push("trip-screen", given)']])
        for step, answer, why in (
            ('open trip-list', '', 'the app has no route `trip-list`. Close to it: `trips-screen`, `trip-screen`. What is on the screen opens with `tap <text>`.'),
            ('open trip-tag', '', 'the app has no route `trip-tag`. Close to it: `trips-screen`, `trip-screen`.'),
            ('open Payment screen', '', 'the app has no route `Payment`. What is on the screen opens with `tap <text>`.'),
            ('open trip-screen TripParam(7)', '', "`TripParam(7)` can't be made: Method not found: 'TripParam'."),
            ('open trip-screen', missing, needed),
            ('open trip-screen TripParams()', missing, f'the app could not make that screen: {missing}.'),
            ('open trip-screen', 'none', 'the app makes no screen for `trip-screen` in `onGenerateRoute` or `routes`. With a router, open its path, as in `open /trips/7`.')):
            with self.subTest(step, answer=answer):
                self.assertIn(f'Step 1, `{step}`: {why}', opened(step, answer=answer))
        self.assertEqual(opened('open trip-screen', answer='first').splitlines()[0], '`trip-screen` is the first screen and was open already, so this closed what lay over it. `reopen` opens it anew.')
        self.write('lib/feature/trips/trip_params.dart', "part 'trip_owner.dart';\nclass TripParams {}\n")
        self.write('lib/feature/trips/trip_owner.dart', "part of 'trip_params.dart';\nclass TripOwner {}\n")
        self.write('lib/feature/trips/stop.dart', 'enum StopKind { home }\nclass Stop {}\n')
        self.age_files()
        knows = {'libraries/router': ['TripParams', 'sl', 'SeatsCubit'], 'libraries/params': ['TripParams', 'TripOwner'], 'libraries/stop': ['Stop', 'StopKind', 'DateTime']}
        libraries.update({'package:app/feature/trips/trip_params.dart': 'libraries/params', 'package:app/feature/trips/stop.dart': 'libraries/stop'})

        def made(argument):
            self.update(screens=[home, trip], libraries=libraries, knows=knows, answers={'push(': ''})
            self.calls()
            return self.ask('drive_app', {'steps': [f'open trip-screen {argument}', 'look']}).splitlines()[0], self.logged('argument')

        stop, owner = "Stop(kind: StopKind.home, at: DateTime(2026), name: 'Nasr (east)')", 'TripOwner("Mona")'
        whole = f'const TripParams(to: {stop}, owner: {owner}, seats: sl<SeatsCubit>())'
        scope = {'part3': f'objects/{stop}', 'part4': f'objects/{owner}'}
        given = 'TripParams(to: part3, owner: part4, seats: sl<SeatsCubit>())'
        self.assertEqual(made(whole), ('On the screen now:', [
            *([library, whole, {}] for library in ('libraries/router', 'libraries/text', 'libraries/params', 'libraries/stop')), ['libraries/stop', stop, {}], ['libraries/params', owner, {'part3': scope['part3']}], ['libraries/params', given, scope], ['libraries/router', given, scope]]))
        self.assertEqual(made('StopKind.home'), ('On the screen now:', [[library, 'StopKind.home', {}] for library in ('libraries/router', 'libraries/text', 'libraries/stop')]))
        for text in ("r'(a)\\'", "'''it's (a)'''", '\x01'):
            with self.subTest(text):
                self.assertEqual(made(f'TripParams(name: {text}, owner: TripOwner("(b"))')[0], 'On the screen now:')
        self.assertEqual(made(f"TripParams(name: r'(a\\', to: Stop(), owner: {owner})")[1][-1], ['libraries/params', "TripParams(name: r'(a\\', to: part2, owner: part3)", {'part2': 'objects/Stop()', 'part3': f'objects/{owner}'}])
        self.assertEqual(made('TripParams(to: Stop(at: Data(7)))')[0], "Step 1, `open trip-screen TripParams(to: Stop(at: Data(7)))`: `Stop(at: Data(7))` can't be made: Method not found: 'Data'. The step after it did not run.")
        self.update(knows={})
        broken = screen(('error widget', missing))
        self.assertEqual(opened('open trip-screen', home, broken).splitlines()[:3], [needed, 'On the screen now:', f'- error widget "{missing}"'])
        for kind, sample in (('int', 'an `int` as its argument. Write it behind the name in Dart: `open trip-screen 7`'), ('SeatsCubit', '`open trip-screen sl<SeatsCubit>()`'), ('Map<String, Object>', "`open trip-screen {'key': value}`")):
            self.assertIn(sample, opened('open trip-screen', home, screen(('error widget', missing.replace('TripParams', kind)))))
        self.assertNotIn('seems to need', opened('open trip-screen TripParams()', home, broken))
        self.assertNotIn('seems to need', opened('tap Home', home, broken))
        self.write('lib/core/router/routes.dart', "class Routes {\n  static const crew = '/crew';\n  static const join = '/crew/invite';\n  static const scan = '/crew/invite/scan';\n}\n")
        self.age_files()
        lost = self.error('Could not find a generator for route RouteSettings("/crew/scan", null) in the _WidgetsAppState.')
        for errors, told in (([lost], True), ([], False)):
            self.update(screens=[home], libraries=READ_EXACTLY, Extension=[], **{'after Extension': errors})
            self.assertEqual('The app has no route `/crew/scan`. Close to it: `/crew/invite/scan`, `/crew`, `/crew/invite`.\n' in self.ask('drive_app', {'steps': ['open /crew/scan', 'look']}), told)

    def test_a_state_of_a_cubit_is_shown_without_a_request(self):
        home, trip = screen(('text', 'Trips')), screen(('text', 'Loading'))
        names = ['TripState', 'GetTripSuccessState', 'TripCubit', '_TripState', 'GetTripLoadingState']
        cubits = {'TripCubit': ['own', names], 'ChipsCubit': ['own', []], 'ThemeCubit': ['shared', ['ThemeState', 'DarkState', 'LoadThemeLoadingState']]}
        listed = '`TripCubit` has `GetTripLoadingState()`, `GetTripSuccessState(TripModel trip, {required Map<String, int> seats, int page = 1})`.'
        code = '''part of 'trip_cubit.dart';

final class GetTripLoadingState extends TripState {}

final class GetTripSuccessState extends TripState {
  const GetTripSuccessState(
    this.trip, {
    required this.seats,
    this.page = 1,
  });

  final TripModel trip;
  final Map<String, int> seats;
  final int page;
}
'''

        def shown(step, **app):
            self.update(**{'screens': [home, trip], 'libraries': READ_EXACTLY, 'cubits': cubits, 'code': code, 'shown': '', **app})
            self.calls()
            return self.ask('drive_app', {'steps': [step, 'look']})

        self.assertEqual(shown('emit GetTripLoadingState()').splitlines(), ['On the screen now:', '- "Loading"', 'No new runtime errors.'])
        self.assertEqual(self.logged('emit', 'fields'), [['objects/TripCubit', 'objects/GetTripLoadingState()', 'show(cubit, state, false)']])
        shown("emit GetTripSuccessState(7) with tripModel = TripModel(id: 7, name: 'A, b'), _page = 1")
        self.assertEqual(self.logged('emit', 'fields'), [[{'cubit': 'objects/TripCubit'}, "[cubit.tripModel = TripModel(id: 7, name: 'A, b'), cubit._page = 1]"], ['objects/TripCubit', 'objects/GetTripSuccessState(7)', 'show(cubit, state, true)']])
        for step in ('emit DarkState()', 'emit ThemeCubit: DarkState()'):
            self.assertIn('- "Loading"', shown(step))
            self.assertEqual(self.logged('emit'), [['objects/ThemeCubit', 'objects/DarkState()', 'show(cubit, state, false)']])
        self.assertIn('`TripCubit` was in that state already, so this changed nothing.\n', shown('emit GetTripLoadingState()', shown='same'))
        wrong = "type 'GetTripLoadingState' is not a subtype of type 'int' of 'state'"
        for step, why, app in (
            ('emit', f'write the state behind it in Dart, as in `emit GetTripsLoadingState()`. {listed}', {}),
            ('emit SeatsCubit: SeatsState()', f'no `SeatsCubit` is on the screen. {listed}', {}),
            ('emit GetTripsState()', f"`GetTripsState()` is no state that a cubit on the screen takes: Method not found: 'GetTripsState'. {listed}", {}),
            ('emit GetTripLoadingState()', f'`GetTripLoadingState()` is no state that a cubit on the screen takes: {wrong}. {listed}', {'shown': wrong}),
            ('emit GetTripSuccessState(seat)', f"`GetTripSuccessState(seat)` does not compile: Undefined name 'seat'. It is made with `{listed.split(', `')[1]}", {}),
            ('emit GetTripLoadingState() with sum = 3', "`sum = 3` can't be set on `TripCubit`: Class 'TripCubit' has no instance setter 'sum='.", {}),
            ('emit GetTripLoadingState()', 'no `Cubit` or `Bloc` of a provider is on the screen, and only their states can be shown this way.', {'cubits': {}})):
            with self.subTest(step, **app):
                self.assertEqual(shown(step, **app).splitlines()[0], f'Step 1, `{step}`: {why} The step after it did not run.')
        self.assertIn('`ThemeCubit` has `DarkState()`, `LoadThemeLoadingState()`.', shown('emit', cubits={'ThemeCubit': cubits['ThemeCubit']}))
        paged = {'SellersCubit': ['own', ['SellersCubit'], 'PagedListCubit'], 'PagedListCubit': ['', ['PagedListCubit', 'PagedListState', 'GetItemsLoadingState']]}
        self.assertIn('`SellersCubit` has `GetItemsLoadingState()`.', shown('emit', cubits=paged))
        self.assertIn('- "Loading"', shown('emit GetItemsLoadingState()', cubits=paged))
        self.assertEqual(self.logged('emit'), [['objects/SellersCubit', 'objects/GetItemsLoadingState()', 'show(cubit, state, false)']])
        self.assertIn("Method not found: 'GetTripsState'. `SellersCubit` has `GetItemsLoadingState()`.", shown('emit GetTripsState()', cubits=paged))
        self.assertIn("does not compile: Undefined name 'seat'. It is made with `GetItemsLoadingState()`.", shown('emit GetItemsLoadingState(seat)', cubits=paged))
        held = {'_day': 'PlainInstance', 'form': 'PlainInstance', 'page': 'Int', 'filters': 'List', 'tripModel': 'PlainInstance', 'next': 'Null'}
        same = 'The screen stayed the same after `emit GetTripLoadingState()`'
        for fields, why in ((held, f'{same}, so it may go by what `TripCubit` holds: `filters`, `tripModel`. Set that first, as in `emit GetTripLoadingState() with tripModel = null`.'), ({'page': 'Int'}, f'{same}.')):
            self.assertEqual(shown('emit GetTripLoadingState()', screens=[home], held=fields).splitlines()[0], why)
        self.assertNotIn(same, shown('emit GetTripLoadingState() with tripModel = null', screens=[home], held=held))
        kept = 'It may keep what it loaded. Try `states /seats: reopen then tap Trips`, with the steps that lead here after `reopen`.'
        for earlier, why in (([], 'It has sent none at all since it started.'), ([request(1, 'HEAD', '/online', 200, startTime=50)], 'It has sent none at all since it started.'), ([request(1, 'GET', '/home', 200, startTime=50)], kept)):
            with self.subTest(earlier=earlier):
                self.with_dio(home, home='Trips', requests=earlier, cubits=cubits)
                self.assertEqual(self.ask('drive_app', {'steps': ['states /seats: tap Trips']}).splitlines()[0],
                                 f'Step 1, `states /seats: tap Trips`: the app sent no request that matches `/seats` after `tap Trips`. {why} `emit <state>` shows a state without a request. {listed}')

    def test_links_pushes_and_codes_arrive_as_from_the_phone(self):
        home, trip = screen(('text', 'Home'), called=''), screen(('text', 'Trip 7'), called='')
        sent = lambda: [[json.loads(part) if part.startswith(('{', '"', '[')) else part for part in json.loads(f'[{code[5:-1]}]'.replace('\\$', '$'))] for code in self.steps()]
        self.update(libraries=READ_EXACTLY, screens=[home, trip])
        self.assertIn('- "Trip 7"', self.ask('drive_app', {'steps': ['open demo://trips/7', 'look']}))
        self.assertEqual(sent(), [['com.llfbandit.app_links/events', '', 'demo://trips/7']])
        self.update(screens=[home, trip])
        self.ask('drive_app', {'steps': ['open /trips/7']})
        self.assertEqual(sent(), [['flutter/navigation', 'pushRouteInformation', {'location': '/trips/7', 'state': None}]])
        astray, text = '`type`, `from` went into the `data` of the push, where an app reads its own fields.', 'The app got `id`, `stops` as text, since a push carries nothing else in its `data`.'
        for step, method, wanted, *notes in (('push {"title": "Hi", "data": {"id": "7"}}', 'onMessage', {'notification': {'title': 'Hi'}, 'data': {'id': '7'}}),
                                             ('open push {"notification": {"body": "Go"}}', 'onMessageOpenedApp', {'notification': {'body': 'Go'}}),
                                             ('push {"type": "trip", "from": "Giza", "ttl": 60}', 'onMessage', {'ttl': 60, 'data': {'type': 'trip', 'from': 'Giza'}}, astray),
                                             ('push {"from": "/topics/all", "data": {"id": 7, "stops": ["Giza"], "type": "trip"}}', 'onMessage', {'from': '/topics/all', 'data': {'id': '7', 'stops': '["Giza"]', 'type': 'trip'}}, text)):
            with self.subTest(step):
                self.update(screens=[home, trip])
                answer = self.ask('drive_app', {'steps': [step, 'look']})
                self.assertIn('- "Trip 7"', answer)
                self.assertEqual([note for note in (astray, text) if note in answer], notes)
                (channel, name, given), = sent()
                self.assertEqual((channel, name), ('plugins.flutter.io/firebase_messaging', f'Messaging#{method}'))
                self.assertEqual({key: value for key, value in given.items() if key not in ('messageId', 'sentTime')}, wanted)
        self.update(screens=[home, trip])
        self.ask('drive_app', {'steps': ['scan CODE-42']})
        (channel, name, given), = sent()
        self.assertEqual((channel, name, given['data'][0]['rawValue']), ('dev.steenbakker.mobile_scanner/scanner/event', '', 'CODE-42'))
        self.update(screens=[home], answers={'send(': 'none'})
        for step, why in (('push {"title": "Hi"}', 'the app does not listen for pushes of `firebase_messaging` at this point.'), ('push {title}', 'This is not valid JSON'),
                          ('scan 1', 'no scanner of `mobile_scanner` is open at this point.')):
            with self.subTest(step):
                self.assertIn(why, self.ask('drive_app', {'steps': [step]}))

    def test_the_phone_is_told_where_it_is(self):
        home = screen(('text', 'Home'), called='')
        self.on_a_simulator(home)
        self.assertIn('No new runtime errors.', self.ask('drive_app', {'steps': ['location 30.04, 31.23']}))
        self.assertEqual(self.logged('privacy', 'location'), [['SIM-7', 'grant', 'location', 'com.example.app'], ['SIM-7', 'set', '30.04,31.23']])
        self.ask('drive_app', {'steps': ['location denied']})
        self.assertEqual(self.logged('privacy', 'location'), [['SIM-7', 'revoke', 'location', 'com.example.app']])
        self.assertIn('write it as `location 30.04, 31.23` for a place that the phone is at, or `location denied`.', self.ask('drive_app', {'steps': ['location Cairo']}))
        self.update(place='/sdk/flutter_tester')
        self.assertIn('only an iOS simulator or an Android emulator can be told this.', self.ask('drive_app', {'steps': ['location 1, 2']}))

    def test_a_page_that_a_link_opens_over_the_app_is_closed(self):
        home, opens = [('text', 'Terms', 'button')], 'dev.flutter.pigeon.url_launcher_ios.UrlLauncherApi.openUrlInSafariViewController'
        page = {'package:url_launcher_platform_interface/src/url_launcher_platform.dart': 'parts/links'}
        self.on_a_simulator(screen(*home, called=''), screen(*home, asked='geolocator#ask', called=f'geolocator#ask {opens}'), screen(*home, called=''))
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', **page})
        text, pictures = self.told('tap Terms', 'look')
        self.assertIn('`tap Terms` opened a page of the browser over the app, as the picture shows. This closed it again.', text)
        self.assertEqual((self.steps()[-1], pictures), ('close()', [(self.fake / 'window.jpg').read_bytes()]))

    def test_a_page_over_the_app_is_closed_on_a_real_iphone_too(self):
        home, opens = [('text', 'Terms', 'button')], 'dev.flutter.pigeon.url_launcher_ios.UrlLauncherApi.openUrlInSafariViewController'
        self.on_a_simulator(screen(*home, called=''), screen(*home, called=opens, phase='hidden'), screen(*home, called=''), place='/private/var/containers/Bundle/Application/X/Runner.app/Runner')
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', 'package:url_launcher_platform_interface/src/url_launcher_platform.dart': 'parts/links'})
        text, pictures = self.told('tap Terms', 'look')
        self.assertEqual(text.splitlines()[0], '`tap Terms` opened a page of the browser over the app. This closed it again.')
        self.assertEqual((self.steps()[-1], pictures), ('close()', []))

    def test_a_page_that_an_earlier_call_left_open_is_closed_first(self):
        opens = 'dev.flutter.pigeon.url_launcher_ios.UrlLauncherApi.openUrlInSafariViewController'
        self.on_a_simulator(screen(*(home := [('text', 'Terms', 'button')]), asked=opens, phase='inactive'), screen(*home))
        self.state['asks'] = opens
        self.save()
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', 'package:url_launcher_platform_interface/src/url_launcher_platform.dart': 'parts/links'})
        text, pictures = self.told('look')
        self.assertEqual(text.splitlines(), ['A page of the browser was open over the app, as the picture shows. This closed it.', 'On the screen now:', '- "Terms", button', 'No new runtime errors.'])
        self.assertEqual(pictures, [(self.fake / 'window.jpg').read_bytes()])

    def test_a_page_over_the_app_is_closed_even_when_the_app_calls_itself_paused(self):
        home, opens = [('text', 'Terms', 'button')], 'dev.flutter.pigeon.url_launcher_ios.UrlLauncherApi.openUrlInSafariViewController'
        libraries = {**READ_EXACTLY, 'dart:io': 'parts/io', 'package:url_launcher_platform_interface/src/url_launcher_platform.dart': 'parts/links'}
        shown = screen(*home, asked='geolocator#ask', called=f'geolocator#ask {opens}', phase='paused')
        self.on_a_simulator(screen(*home, called=''), shown, screen(*home, called=''))
        self.update(libraries=libraries)
        text, _ = self.told('tap Terms', 'look')
        self.assertIn('`tap Terms` opened a page of the browser over the app, as the picture shows. This closed it again.', text)
        self.assertEqual(self.logged('launch'), [])

    def test_a_file_of_the_project_is_put_where_the_file_picker_finds_it(self):
        home, asks = [('text', 'Attach', 'button')], 'miguelruivo.flutter.plugins.filepicker#any'
        self.write('docs/cv.pdf', 'pdf')
        groups = self.base / 'CoreSimulator/Devices/SIM-7/data/Containers/Shared/AppGroup'
        for name, owner in (('A1', 'group.com.example.other'), ('B2', 'group.com.apple.FileProvider.LocalStorage')):
            (groups / name / 'File Provider Storage').mkdir(parents=True)
            (groups / name / '.com.apple.mobile_container_manager.metadata.plist').write_text(owner)
        place = f"ios 4242 {self.base / 'CoreSimulator/Devices/SIM-7/data/Containers/Bundle/Application/X/Runner.app/Runner'}"
        for steps in (['file docs/cv.pdf', 'tap Attach'], ['tap Attach']):
            self.on_a_simulator(screen(*home, called=''), screen(*home, asked=asks, called=asks), place=place)
            self.state['asks'] = asks
            self.save()
            answer = self.ask('drive_app', {'steps': steps})
            self.assertIn(f'iOS shows a window over the app for `{asks}`', answer)
            hint = '`cv.pdf` is on the phone now: its file picker shows it under `Browse`, `On My iPhone`.'
            self.assertEqual(answer.count(hint), len(steps) - 1)
            self.assertEqual('The step `file <path>` puts a file of the project on the phone, where this window finds it.' in answer, len(steps) == 1)
        self.assertEqual([path.relative_to(groups).as_posix() for path in groups.rglob('*.pdf')], ['B2/File Provider Storage/cv.pdf'])
        for steps, end in ((['file docs/cv.pdf', 'tap Attach'], ' None of the other steps was taken.'), (['file docs/cv.pdf'], ' the call waits for the app.')):
            self.on_a_simulator(screen(*home, asked=asks), place=place)
            self.state['asks'] = asks
            self.save()
            told = self.ask('drive_app', {'steps': steps})
            self.assertIn(hint, told)
            self.assertTrue(next(line for line in told.splitlines() if 'iOS shows a window' in line).endswith(end), told)
        self.on_a_simulator(screen(*home, called=''), place=place)
        self.assertIn('Step 1, `file docs/none.pdf`: there is no file `docs/none.pdf` in the project. Write `file <path>`.', self.ask('drive_app', {'steps': ['file docs/none.pdf']}))
        self.update(place='/sdk/flutter_tester')
        self.assertIn('only an iOS simulator or an Android emulator can be given a file.', self.ask('drive_app', {'steps': ['file docs/cv.pdf']}))

    def test_a_small_message_of_the_phone_is_told_once_with_its_picture(self):
        home, saved = [('text', 'Save', 'button')], [('text', 'Save', 'button'), ('text', 'Saved')]
        self.on_a_simulator(screen(*home, called=''), screen(*saved, called='PonnamKarthik/fluttertoast#showToast'), window=(40, 330, 160, 370), later=[.1, screen(*saved, called='')])
        self.state['asks'] = 'Saved'
        self.save()
        text, pictures = self.told('tap Save', 'look')
        self.assertEqual(text.splitlines(), ['iOS showed something small over the app for a moment after `tap Save`, as the picture shows.', 'On the screen now:',
                                             '- "Save", button', '- "Saved"', 'No new runtime errors.'])
        self.assertEqual(pictures, [(self.fake / 'window.jpg').read_bytes()])

    def test_a_message_that_looks_like_the_last_one_is_told_as_such(self):
        home, toast = [('text', 'Save', 'button')], 'PonnamKarthik/fluttertoast#showToast'
        saved, twice = ([*home, ('text', text)] for text in ('Saved', 'Saved twice'))
        self.on_a_simulator(screen(*home, called=''), screen(*saved, called=toast), screen(*twice, called=toast), window=(40, 330, 160, 370))
        self.state['asks'] = 'Saved'
        self.save()
        text, pictures = self.told('tap Save', 'tap Save', 'look')
        self.assertEqual(text.splitlines()[:2], ['iOS showed something small over the app for a moment after `tap Save`, as the picture shows.',
                                                 'iOS showed something small over the app after `tap Save` that looks the same as the one before it.'])
        self.assertEqual(len(pictures), 1)

    def test_a_message_that_comes_again_later_has_its_picture_again(self):
        seen = '''
            const { AppFront } = await import(`${process.argv[1]}/app-front.mjs`);
            const cells = Array.from({ length: 80 }, (_, row) => Array.from({ length: 40 }, () => (row > 70 && row < 76 ? 0 : 255)));
            const pixels = { width: 200, height: 400, at: (x, y) => Array(3).fill(cells[Math.floor(y / 5)][Math.floor(x / 5)]) };
            const shot = async () => ({ picture: 'shot', pixels });
            const live = { phone: async () => ({ shot, system: 'iOS' }), lights: async (_, columns) => Buffer.alloc(columns * 80, 255).toString('base64') };
            const screen = { width: 400, height: 800, top: 40, asked: [], held: [], items: [], phase: 'resumed' };
            const known = {};
            for (const later of [0, 3000, 60000]) {
              const notes = [];
              const now = Date.now();
              Date.now = () => now + later;
              const rest = { calls: new Set(['PonnamKarthik/fluttertoast#showToast']), look: async () => screen };
              await new AppFront(live, { known }, rest, notes).after(screen, screen, 'tap Save');
              console.log(notes.length, notes[0].includes('looks the same'));
            }
        '''
        self.assertEqual(self.module(seen), ['2 false', '1 true', '2 false'])

    def test_the_round_corners_of_a_phone_are_nothing_over_the_app(self):
        home = [('text', 'Save', 'button')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, called='PonnamKarthik/fluttertoast#showToast'))
        shown = Image.new('RGBA', (200, 400), (255,) * 4)
        for corner in ((0, 0), (170, 0), (0, 370), (170, 370)):
            shown.paste((0,) * 4, (*corner, *(edge + 30 for edge in corner)))
        shown.save(self.fake / 'phone.bmp')
        self.assertIn('The app called `fluttertoast#showToast`, and nothing of it appeared over the app: its notifications may be off on this phone.\n', self.ask('drive_app', {'steps': ['tap Save', 'look']}))

    def test_a_message_that_only_one_picture_has_is_seen_on_a_phone_and_a_tablet(self):
        seen = '''
            const { PhoneScreen } = await import(`${process.argv[1]}/phone-screen.mjs`);
            const none = [0, 0, 0, 0];
            const seen = async ([width, height], [left, top, right, bottom], isBrief) => {
              const places = [[left, top, right, bottom], none];
              const shot = (_, across) => {
                const [first, above, last, below] = places.shift() ?? none;
                const at = (x, y) => ([x, y].map((part) => (part * width) / across).every((part, index) => part >= [first, above][index] && part < [last, below][index]) ? [0, 0, 0] : [255, 255, 255]);
                return { picture: 'shot', pixels: { width: across, height: Math.round((height * across) / width), at } };
              };
              const lights = async (_, columns) => Buffer.alloc(columns * Math.floor((columns * height) / width), 255).toString('base64');
              const window = await new PhoneScreen({ phone: async () => ({ shot }), lights }, {}).window({ width, height, top: 40 }, { isBrief });
              console.log(window ? `small: ${window.isSmall}` : window);
            };
            const [phone, tablet] = [[375, 667], [820, 1180]];
            await seen(phone, [100, 560, 275, 600], true);
            await seen(phone, [100, 560, 275, 600], false);
            await seen(phone, none, true);
            await seen(tablet, [350, 1082, 470, 1112], true);
        '''
        self.assertEqual(self.module(seen), ['small: true', 'null', 'null', 'small: true'])

    def test_a_message_that_the_phone_never_shows_is_told(self):
        home = [('text', 'Save', 'button')]
        self.on_a_simulator(screen(*home, called=''), screen(*home, called='PonnamKarthik/fluttertoast#showToast'))
        self.assertEqual(self.ask('drive_app', {'steps': ['tap Save', 'look']}).splitlines()[0], 'The app called `fluttertoast#showToast`, and nothing of it appeared over the app: its notifications may be off on this phone.')

    def test_a_check_that_the_phone_answers_by_itself_is_told_once(self):
        home, check = [('text', 'Unlock', 'button')], 'plugins.flutter.io/local_auth#authenticate'
        self.update(libraries=READ_EXACTLY, screens=[screen(*home, called=''), screen(*home, called=check)])
        tap = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Unlock']}}}
        first, second = (answer['content'][0]['text'] for answer in self.talk(tap, tap))
        self.assertIn('The phone answered the check of the user by itself, as it does when no face or fingerprint is set up. The step `face ok`', first)
        self.assertNotIn('answered the check', second)

    def test_an_app_that_another_one_covers_comes_back(self):
        home, terms = [('text', 'Terms', 'button')], 'plugins.flutter.io/url_launcher#launchUrl'
        away = screen(*home, phase='paused', called=terms)
        self.on_a_simulator(screen(*home, called=''), away, **{'comes back': {'screens': [screen(*home, called='')]}})
        text, pictures = self.told('tap Terms', 'look')
        self.assertIn('Another app was in front after `tap Terms`, as the picture shows. This brought the app back.', text)
        self.assertEqual((self.logged('launch'), pictures), ([['SIM-7', 'com.example.app']], [(self.fake / 'phone.jpg').read_bytes()]))
        self.on_a_simulator(away, **{'comes back': {'screens': [screen(*home, called='')]}})
        self.assertIn('Another app or the home screen was in front, so this brought the app back.', self.ask('drive_app', {'steps': ['look']}))

    def test_a_link_that_opens_nothing_is_waited_for_once(self):
        tap = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['tap Terms', 'look']}}}
        took = []
        for phase in ('resumed', ''):
            with self.subTest(phase=phase):
                home, asks, stays = (screen(('text', text, 'button'), phase=phase, called=called) for text, called in (('Terms', ''), ('No browser', 'plugins.flutter.io/url_launcher#launchUrl'), ('No browser', '')))
                times = []
                self.on_a_simulator(home, asks, later=[.4, stays])
                _, answer = self.talk({**tap, 'params': {'name': 'drive_app'}}, lambda: times.append(time.monotonic()), tap, lambda: times.append(time.monotonic()))
                self.assertIn('- "No browser"', answer['content'][0]['text'])
                took.append(times[1] - times[0])
        self.assertTrue(.7 < took[0] - took[1] < 2.8, took)

    def on_a_page(self, *pages, **values):
        view = ('native view', 'plugins.flutter.io/webview', '', '200', '400')
        self.on_a_simulator(screen(('text', 'Pay'), view, natives='0,100,400,600', called=''), pages=list(pages), **values)
        self.page_asked = []

    def on_page(self, *steps):
        answer = self.ask('drive_app', {'steps': list(steps)})
        log = self.fake / 'calls.log'
        self.page_asked = self.logged('web') if log.exists() else []
        return answer

    CHECKOUT = {'title': 'Checkout', 'place': 'shop.example.invalid/pay', 'isReady': True, 'items': [
        ['text', 'Your order', [], .5, .1, '', ''], ['field', 'Card number', [], .5, .2, '', ''], ['field', 'City', [], .5, .3, '', 'Cairo'], ['checkbox', 'I accept', ['off'], .5, .4, '', ''],
        ['text', 'Pay now', ['button'], .5, .5, '', ''], ['text', 'Terms', ['link'], .5, 1.4, 'off', '']]}
    PAID = {'title': 'Checkout', 'place': '', 'isReady': True, 'items': [['text', 'Paid', [], .5, .1, '', '']]}

    def test_a_web_page_in_the_app_is_listed_and_used_like_the_app(self):
        self.on_a_page(self.CHECKOUT, self.PAID)
        shown = ['- "Pay"', '- web page "Checkout, shop.example.invalid/pay"', '- "Your order"', '- field "Card number", empty', '- field "City", has "Cairo"', '- checkbox "I accept", off', '- "Pay now", button']
        self.assertEqual(self.on_page('look').splitlines(), ['On the screen now:', *shown, '- It scrolls further down: `read` returns all of it.', 'No new runtime errors.'])
        self.update(answers={'scroll(': 'none'})
        self.assertEqual(self.on_page('read').splitlines(), ['On the screen now:', *shown, '- Further down:', '- "Terms", link', 'No new runtime errors.'])
        self.update(answers={})
        self.assertEqual(self.on_page('tap Pay now', 'look').splitlines(), ['On the screen now:', '- "Pay"', '- web page "Checkout"', '- "Paid"', 'No new runtime errors.'])
        self.assertEqual(self.page_asked, [['press', '4']])
        for steps, *asked in ((['enter card number: 4242'], ['type', '1', '4242']), (['tap Terms'], ['show', '5'], ['press', '5']), (['submit'], ['submit']), (['scroll down'], ['scroll']), (['double tap Your order'], ['press', '0'])):
            with self.subTest(steps):
                self.on_a_page(self.CHECKOUT, self.PAID, answers={'performAction': 'none', 'scroll(': 'none'})
                self.assertIn('- "Paid"', self.on_page(*steps, 'look'))
                self.assertEqual(self.page_asked[:len(asked)], asked)

    def test_what_a_web_page_does_not_take_is_told(self):
        for kind, told, step, why in (('type', 'choose Cairo, Luxor', 'enter City: Aswan', 'the list has no such entry. It has Cairo, Luxor.'),
                                      ('press', 'choose Cairo, Luxor', 'tap City', 'this is a list to choose from, so write `enter City: <entry>`. It has Cairo, Luxor.'),
                                      ('type', 'refused date', 'enter 1: soon', 'this field takes only a date, written like `2026-03-14`.'), ('type', 'disabled', 'enter 1: x', 'this field is disabled.'),
                                      ('press', '', 'hold Pay now', 'a web page inside the app takes `tap`, `enter`, `submit` and `scroll`.'), ('submit', 'none', 'submit', 'no field has the focus.')):
            with self.subTest(step):
                self.on_a_page({**self.CHECKOUT, 'answers': {kind: told}}, answers={'performAction': 'none'})
                self.assertIn(f'Step 1, `{step}`: {why}', self.on_page(step))

    def test_a_web_page_that_still_loads_is_waited_for_and_one_without_an_answer_only_twice(self):
        self.on_a_page({**self.PAID, 'loads': 12})
        self.assertIn('- "Paid"', self.on_page('look'))
        for page in ({}, {'mute': True}):
            with self.subTest(page):
                self.on_a_page(page)
                start = time.time()
                self.assertIn('- native view "plugins.flutter.io/webview"', self.on_page('look'))
                self.assertLess(time.time() - start, 8)

    def test_what_has_no_name_is_touched_by_its_kind(self):
        shown = [('text', 'Trip'), ('picture', '', 'tappable', '188', '354'), ('switch', '', 'off', '300', '400'), ('icon', '', 'tappable', '20', '500'), ('icon', '', 'tappable', '60', '500'), ('text', 'Save', 'button', '200', '600')]
        for step, number, note in (('tap picture', 2, ''), ('tap switch', 3, ''), ('tap button', 6, '`tap button` used "Save".'), ('tap icon', 4, '2 things match `tap icon`; it used the first. Add #2 for the next.'), ('tap icon #2', 5, '')):
            with self.subTest(step):
                self.update(screens=[screen(*shown), screen(('text', 'Next'))])
                answer = self.ask('drive_app', {'steps': [step, 'look']})
                self.assertIn('- "Next"', answer)
                self.assertEqual([line for line in answer.splitlines() if '`tap' in line], [note] if note else [])
                self.assertIn(f'place({number}, ', self.steps()[0])
        self.update(screens=[screen(('text', 'Save', 'button'), ('text', 'Delete', 'button'))])
        self.assertIn('Step 1, `tap button`: nothing on the screen has that text.', self.ask('drive_app', {'steps': ['tap button']}))

    def test_a_touch_on_what_ios_draws_is_told(self):
        self.on_a_page({})
        self.assertIn('`tap 200,300` lies on a view that iOS draws, such as a map or a web page, which gets no touches from here. The simulator\'s own control (device SIM-7) reaches it.', self.on_page('tap 200,300'))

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
            let told = '';
            for (let times = 0; times < 50 && !told.startsWith('Connection'); times++) told = await connect();
            console.log(told);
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

    def test_two_people_use_the_app_on_a_phone_each(self):
        cairo, waiting, accepted = screen(('text', 'Cairo', 'button')), screen(('text', 'Cairo'), ('text', 'Waiting')), screen(('text', 'Cairo'), ('text', 'Accepted'))
        self.state['apps'] = {'ws://app': self.app(screens=[waiting], recording=True), 'ws://pixel': self.app(device='Pixel 11', isolate='isolates/4', screens=[cairo], recording=True)}
        self.save()

        def change(address, **values):
            self.state = json.loads((self.fake / 'state.json').read_text())
            self.state['apps'][address].update({'later': None, 'seen': None, **values})
            self.save()

        def seller_accepts(number, shown, **buyer):
            now = int(time.time() * 1000000)
            change('ws://pixel', screens=[cairo, cairo], **{'after requests': [request(number, 'POST', '/trips/1/accept', 200, startTime=now, response={'statusCode': 200, 'startTime': now, 'endTime': now + 1000, 'headers': {}})]})
            change('ws://app', screens=[shown], **buyer)

        def walk(*steps, **more):
            return {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps), **more}}}

        both = walk('as seller: tap Cairo', 'as buyer: look')
        reload = {'method': 'tools/call', 'params': {'name': 'hot_reload', 'arguments': {}}}
        answers = self.talk(walk('as buyer: look', 'as seller: look'), lambda: seller_accepts(1, waiting, later=[0.6, accepted]), walk('as seller: tap Cairo', 'as buyer:'), lambda: seller_accepts(2, accepted), both,
                            lambda: seller_accepts(3, waiting), walk('as seller: tap Cairo'), reload, lambda: change('ws://app', screens=[accepted]), walk('as buyer: look'), walk('look', device='Pixel'),
                            walk('as Seller: tap Nowhere', 'as buyer: look', 'look'), walk('look', 'as seller: look'), walk('as seller: look', device='Pixel'), walk('as seler: look'), walk('as c: look'), walk('as d: look'))
        first, moved, still, _, _, reloaded, theirs, failed, unnamed, named, typo, _, many = [answer['content'][0]['text'].splitlines() for answer in answers]
        people = lambda told: [line for line in told if line.startswith('As ')]
        self.assertEqual(people(first), ['As buyer, on Test Phone:', 'As seller, on Pixel 11:'])
        self.assertEqual(moved[moved.index('As buyer, on Test Phone:') + 1:][:3], ['By itself, after `POST api.example.invalid/trips/1/accept` by seller:', '- "Cairo"', '- "Accepted"'])
        self.assertNotIn('undefined', ' '.join(moved))
        self.assertIn('Nothing changed here by itself within 4 seconds of `POST api.example.invalid/trips/1/accept` by seller.', still)
        self.assertEqual(reloaded[:3], ['As buyer, on Test Phone:', 'On the screen now:', '- "Cairo"'], 'what the reload of the tool changed came not by itself')
        self.assertEqual(theirs[:2], ['On the screen now:', '- "Cairo", button'], 'a phone that somebody has is theirs, also by its name')
        self.assertEqual((people(failed), failed[1].split(':')[0], failed[-1]), (['As Seller, on Pixel 11:'], 'Step 1, `tap Nowhere`', 'The 2 steps after that did not run.'))
        self.assertIn('the first one has to as well', unnamed[0])
        self.assertIn('so name it in a step', named[0])
        self.assertIn('there is no `seler` here, only `seller`.', typo[0])
        self.assertIn('3 phones at once are the most, and buyer, seller, c have one each.', many[0])

    def test_drives_one_app_when_it_runs_on_several_devices(self):
        self.state['apps']['ws://tablet'] = self.app(device='Big Tablet', screens=[screen(('text', 'Two panes'))])
        self.state['apps']['ws://app']['screens'] = [screen(('text', 'One pane'))]
        self.save()
        answer = self.ask('drive_app')
        self.assertIn('This is Test Phone. The app runs on Test Phone, Big Tablet: pass `device` for another.', answer)
        self.assertIn('- "One pane"', answer)
        self.assertEqual(self.ask('drive_app', {'device': 'tablet'}).splitlines()[1], '- "Two panes"')
        self.assertIn('there is no device named "watch". There are', self.ask('drive_app', {'device': 'watch'}))

    def test_a_walk_names_what_was_sent_as_another_value_and_what_stayed_old(self):
        def trips(seats):
            return {'data': [{'id': 1, 'name': 'Cairo', 'seats': seats}]}

        form = screen(('field', 'Load', '', '10', '20'), ('text', 'Save', 'button'))
        listed = screen(('text', 'Cairo', 'tappable', '10', '20', '', '5'), ('text', '3 seats', '', '10', '40', '', '5'))
        sent = [request(1, 'GET', '/trips', 200, received=trips(3)), request(2, 'PATCH', '/trips/1', 200, sent={'seats': 2, 'load': 804, 'password': 'own-secret'}), request(50, 'GET', '/trips', 200, received=trips(2))]
        self.update(screens=[form, form, listed], recording=True, requests=sent)
        told = self.ask('drive_app', {'steps': ['enter Load: 80.4', 'tap Save']}).splitlines()
        self.assertIn('Typed "80.4" into "Load", and PATCH api.example.invalid/trips/1 sent `load: 804`.', told)
        self.assertIn('This screen is older than `PATCH api.example.invalid/trips/1`: `GET api.example.invalid/trips` has `seats` 2 instead of 3 for "Cairo", which the app has received already.', told)
        self.assertEqual(told[-1], 'No new runtime errors.')

    def test_requests_show_their_bodies_and_no_secrets(self):
        self.assertIn('from now on. Repeat what sends the request', self.ask('http_requests'))
        self.assertIn('has sent no request since', self.ask('http_requests'))
        self.update(requests=[request(1, 'HEAD', '/online', 200)])
        self.assertIn('has only checked its connection', self.ask('http_requests'))
        trips = [{'id': number, 'note': None if number else 'x', 'cardNumber': '4111'} for number in range(4)]
        self.update(requests=[
            request(1, 'GET', '/trips?page=1&api_key=query-secret', 200, received={'data': trips}),
            request(2, 'POST', '/login', 422, sent={'phone': '0100', 'password': 'body-secret'}, received={'message': 'Wrong phone', 'accessToken': 'answer-secret'}),
            request(3, 'GET', '/slow', None, response={}), request(4, 'GET', '/lost', None, response={}, request={'error': 'SocketException: Connection refused (OS Error: Connection refused, errno = 61), address = 127.0.0.1, port = 62104'}),
            request(5, 'HEAD', '/online', 200), request(6, 'HEAD', '/lost', 404)])
        lines = self.ask('http_requests').splitlines()
        self.assertEqual(lines, ['- GET api.example.invalid/trips?page=1&api_key=(hidden) 200, 42 ms', '- POST api.example.invalid/login 422, 42 ms',
                                 '- GET api.example.invalid/slow no answer yet', '- GET api.example.invalid/lost failed: SocketException: Connection refused', '- HEAD api.example.invalid/lost 404, 42 ms',
                                 'Pass `find` for the bodies, or `HEAD` for the checks that are left out here.'])
        self.assertIn('HEAD api.example.invalid/online 200', self.ask('http_requests', {'find': 'HEAD'}))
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

    def test_a_key_is_hidden_also_where_nothing_names_it(self):
        token, laravel = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc', '12|' + 'aB3' * 14
        self.update(recording=True, requests=[request(1, 'GET', f'/open/{token}', 200, received={'data': laravel, 'link': f'https://a.example.invalid/x?signature={"f" * 20}', 'note': 'Gate 4'})])
        shown = self.ask('http_requests', {'find': 'open'})
        self.assertEqual(shown.splitlines(), ['GET api.example.invalid/open/(hidden) 200, 42 ms', 'Received: {"data":"(hidden)","link":"https://a.example.invalid/x?signature=(hidden)","note":"Gate 4"}'])

    def test_a_request_without_a_server_in_its_address_breaks_no_answer(self):
        lost = request(1, 'GET', '/', None, uri='/trips?page=2', response={}, request={'error': 'Invalid argument(s): No host specified in URI /trips'})
        self.update(screens=[screen(('text', 'Trips', 'button'))], **{'after requests': [lost]})
        self.assertIn('- GET /trips?page=2 failed: Invalid argument(s): No host specified in URI /trips', self.ask('drive_app', {'steps': ['tap Trips']}))

    def test_what_stays_open_is_neither_waited_for_nor_a_failure(self):
        live = request(1, 'GET', '/live', 101, response={'statusCode': 101, 'error': 'Socket has been detached'})
        events = request(2, 'GET', '/events', 200, response={'statusCode': 200, 'headers': {'content-type': ['text/event-stream']}})
        gone = request(3, 'GET', '/a.jpg', 404, response={'statusCode': 404, 'startTime': 3500, 'contentLength': 41})
        check, saved, empty = (request(4 + index, method, '/empty', status, response={'statusCode': status, 'startTime': 990000, 'contentLength': length})
                               for index, (method, status, length) in enumerate((('HEAD', 200, 41), ('PUT', 204, -1), ('GET', 200, 0))))
        self.update(screens=[screen(('text', 'Trips', 'button')), screen(('text', 'Cairo'))], now=1000000, recording=True, requests=[live, events, gone, check, saved, empty])
        begun = time.monotonic()
        self.assertNotIn('failed', self.ask('drive_app', {'steps': ['tap Trips'], 'requests': True}))
        self.assertLess(time.monotonic() - begun, 6)
        self.assertEqual(self.ask('http_requests').splitlines()[:3], ['- GET api.example.invalid/live 101', '- GET api.example.invalid/events 200', '- GET api.example.invalid/a.jpg 404'])

    def test_a_reply_that_still_comes_in_is_waited_for(self):
        self.assertEqual(self.module('''
            const { AppRequests } = await import(`${process.argv[1]}/app-requests.mjs`);
            const reply = (statusCode, startTime) => ({ id: `${statusCode} since ${startTime}`, method: 'GET', uri: '/', startTime: 1, response: { statusCode, startTime, contentLength: 900 } });
            const requests = [reply(200, 100000), reply(200, 990000), reply(404, 100000), reply(404, 990000), { id: 'no reply', method: 'HEAD', uri: '/', startTime: 1 }];
            const sent = new AppRequests({ ask: async () => ({ timestamp: 1000000, requests }) }, { http: true });
            await sent.follow(0);
            console.log((await sent.pending()).open.map(({ id }) => id).join('\\n'));
        '''), ['200 since 100000', '200 since 990000', '404 since 990000', 'no reply'])

    def test_a_long_record_is_read_before_it_is_emptied(self):
        self.update(screens=[screen(('text', 'Trips'))], recording=True, requests=[request(number, 'GET', f'/trips/{number}', 200) for number in range(1, 220)])
        self.assertIn('- GET api.example.invalid/trips/219 200, 42 ms', self.ask('http_requests'))
        self.ask('drive_app')
        self.assertIn('has sent no request since', self.ask('http_requests'))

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


@unittest.skipUnless(NODE, 'node is required to run the server')
class AndroidTests(RunningAppCase):
    ALLOW = 'com.android.permissioncontroller:id/permission_allow_foreground_only_button'
    DENY = 'com.android.permissioncontroller:id/permission_deny_button'
    ASKING = 'com.google.android.permissioncontroller/com.android.permissioncontroller.GrantPermissionsActivity'
    home, trips = [('text', 'Next', 'button')], [('text', 'Trips')]

    def question(self, *nodes, window='b1', **more):
        return {'id': window, 'name': self.ASKING, 'nodes': list(nodes), **more}

    def where(self, **more):
        return self.question({'text': 'Allow app to use this device\u2019s location?'}, {'text': 'While using the app', 'kind': 'Button', 'id': self.ALLOW, 'then': 'closes'},
                             {'text': 'Don\u2019t allow', 'kind': 'Button', 'id': self.DENY, 'then': 'closes'}, **more)

    def on_an_emulator(self, *windows, screens=None, phone=None, **values):
        self.state['androids'] = {'emulator-5554': {'name': 'sdk gphone64', 'avd': 'Small_Phone', 'boot': 'boot-1', 'front': 'com.example.app', 'windows': list(windows), **(phone or {})}}
        self.save()
        shown = screens or [screen(*self.home, called=''), screen(*self.home, **ASKS), screen(*self.trips, called='')]
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io'}, place='android boot-1 com.example.app', device='sdk gphone64', screens=shown, **values)

    def drive(self, *steps):
        answer, _ = self.told(*steps)
        log = self.fake / 'calls.log'
        self.done = [' '.join(call) for call in self.logged('android')] if log.exists() else []
        return answer

    def test_a_window_that_android_does_not_give_at_once_is_read_again(self):
        unread = ['Killed ', 'ERROR: null root node returned by UiTestAutomationBridge.', "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\" />UI hierchary dumped to: /dev/tty"]
        self.on_an_emulator(self.where(), phone={'unread': unread})
        answer = self.drive('tap Next', 'tap Allow', 'look')
        self.assertIn('`tap Allow` used "While using the app".', answer)
        self.assertIn('On the screen now:\n- "Trips"', answer)
        self.assertEqual(self.done, ['no answer'] * 3 + ['read b1', 'input tap 540 330'])

    def test_a_window_that_android_never_gives_is_told_with_its_picture(self):
        clock = self.base / 'clock.mjs'
        clock.write_text('const [now, start] = [Date.now, Date.now()];\nDate.now = () => start + (now() - start) * 12;\n')
        self.env['NODE_OPTIONS'] = f'--import={clock.as_uri()}'
        self.on_an_emulator(self.where(), screens=[screen(*self.home, **ASKS)], phone={'unread': ['Killed '] * 400})
        text, pictures = self.told()
        self.assertRegex(text, r'^Android shows a window over the app and did not say within 45 seconds what is in it\. The picture shows it\.(?: This computer is overloaded.*)? Send the call again\.\n')
        self.assertEqual((len(pictures), 'authors' in text), (1, False))
        self.on_an_emulator(self.where(), phone={'unread': ['Killed '] * 400})
        self.assertIn('`tap Next 3 times` got to 1 of its 3 taps.', self.drive('tap Next 3 times'))
        self.on_an_emulator(self.where(), phone={'unread': ['Killed '] * 400})
        text, pictures = self.told('tap Next', 'tap Allow', 'look')
        self.assertRegex(text, r'^Step 2, `tap Allow`: Android shows a window over the app and did not say within 45 seconds what is in it\. The picture shows it\.(?: This computer is overloaded.*)? Send the steps from here on again\. The step after it did not run\.\n')
        self.assertEqual(len(pictures), 1)
        self.assertNotIn('authors', text)

    def test_only_what_can_still_come_is_waited_for(self):
        frozen = {'id': 'a1', 'name': 'Application Not Responding: com.example.app', 'nodes': [{'text': 'Wait', 'id': 'android:id/aerr_wait', 'then': 'closes'}]}
        self.on_an_emulator(frozen, phone={'unread': ['Killed '] * 400})
        begun = time.monotonic()
        self.drive('tap Next', 'look')
        self.assertLess(time.monotonic() - begun, 30)
        self.assertIn('no answer', self.done)
        self.on_an_emulator(self.where(), screens=[screen(*self.home, **ASKS)], phone={'unread': ["error: device 'emulator-5554' not found"] * 9})
        for steps in ([], ['look']):
            with self.subTest(steps):
                text, _ = self.told(*steps)
                self.assertIn("error: device 'emulator-5554' not found", text)
                self.assertNotIn('Cannot read', text)
        for number, said in enumerate(("error: device 'emulator-5554' not found", 'error: device offline')):
            adb = self.base / f'adb-{number}'
            adb.write_text(f'#!/bin/sh\necho "{said}" >&2\nexit 1\n')
            adb.chmod(0o755)
            code = 'const { AndroidPhone } = await import(process.argv[1]);await new AndroidPhone(process.argv[2], "emulator-5554", "com.example.app", false).window({ width: 400 }).catch(({ message }) => console.log(message));'
            begun = time.monotonic()
            done = subprocess.run([NODE, '--input-type=module', '-e', code, (SERVER.parent / 'android-phone.mjs').as_uri(), str(adb)], env=self.env, capture_output=True, text=True, timeout=60)
            self.assertIn(said, done.stdout)
            self.assertLess(time.monotonic() - begun, 5)

    def test_a_window_of_android_is_listed_and_answered_like_a_screen(self):
        self.on_an_emulator(self.where())
        self.assertEqual(self.drive('tap Next').splitlines(), [
            'After `tap Next`, Android shows a window over the app for `geolocator#ask`, where `tap`, `hold`, `enter`, `submit`, `scroll` and `back` work like in the app:',
            '- "Allow app to use this device\u2019s location?"', '- "While using the app", button', '- "Don\u2019t allow", button', 'No new runtime errors.'])
        self.on_an_emulator(self.where())
        answer = self.drive('tap Next', 'tap Allow', 'look')
        self.assertIn('`tap Allow` used "While using the app".', answer)
        self.assertIn('On the screen now:\n- "Trips"', answer)
        self.assertEqual(self.done, ['read b1', 'input tap 540 330'])

    def test_a_film_marks_what_is_touched_in_a_window(self):
        long = {'id': 'b1', 'name': 'com.android.intentresolver/.ChooserActivity', 'stays': True, 'nodes': [{'text': 'Copy', 'then': 'closes'}], 'below': [{'text': 'Print', 'then': 'closes'}]}
        (self.fake / 'raw.mp4').write_bytes(raw_film(1000, 2000))
        for steps in (['tap Copy'], ['scroll down']):
            with self.subTest(steps):
                self.on_an_emulator(json.loads(json.dumps(long)))
                self.state = {**json.loads((self.fake / 'state.json').read_text()), 'xcode': True}
                self.save()
                self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', **FilmTests.GESTURES})
                answer, = self.talk({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['record x', 'tap Next', *steps, 'look']}}}, env=FilmTests.ON_A_MAC)
                self.assertIn('The video of these steps is', answer['content'][0]['text'])
                pane, = json.loads((self.fake / 'plan.json').read_text())['panes']
                first, *others = pane['touches']
                self.assertEqual(first[1:], [0.25, 0.5, 0])
                self.assertEqual([pulled for *_, pulled in others], [0] + [1] * (len(others) - 1))
                if steps == ['tap Copy']:
                    self.assertEqual([mark[1:3] for mark in others], [[0.54, 0.065]])
                else:
                    self.assertGreater(len(others), 4)
                    self.assertGreater(others[0][2], others[-1][2])
                    self.assertGreater(others[-1][0] - others[0][0], 0.1, 'a pull takes its time')

    def test_a_question_is_answered_as_it_is_meant(self):
        plain = self.question({'text': 'Allow app to record audio?'}, {'text': 'Don\u2019t allow', 'then': 'closes'}, {'text': 'Allow', 'then': 'closes'})
        arabic = self.question({'text': '\u0627\u0644\u0633\u0645\u0627\u062d\u061f'}, {'text': '\u0639\u062f\u0645 \u0627\u0644\u0633\u0645\u0627\u062d', 'id': self.DENY, 'then': 'closes'},
                               {'text': '\u0627\u0644\u0633\u0645\u0627\u062d', 'id': self.ALLOW, 'then': 'closes'})
        for name, window, step, place in (('allow', plain, 'tap Allow', 530), ('refuse', plain, 'tap Don\'t allow', 330), ('ok in another language', arabic, 'tap OK', 530),
                                          ('no in another language', arabic, 'tap Deny', 330), ('its own words', arabic, 'tap \u0627\u0644\u0633\u0645\u0627\u062d', 530)):
            with self.subTest(name):
                self.on_an_emulator(window)
                self.assertIn('- "Trips"', self.drive('tap Next', step, 'look'))
                self.assertEqual(self.done[-1], f'input tap 540 {place}')

    def test_all_photos_are_allowed_and_not_a_choice_of_them(self):
        button = 'com.android.permissioncontroller:id/permission_allow_{}_button'.format
        self.on_an_emulator(self.question({'text': 'Allow app to access photos and videos?'}, {'text': 'Select photos and videos', 'kind': 'Button', 'id': button('selected'), 'then': 'closes'},
                                          {'text': 'Allow all', 'kind': 'Button', 'id': button('all'), 'then': 'closes'}, {'text': 'Don\u2019t allow', 'kind': 'Button', 'id': self.DENY, 'then': 'closes'}))
        self.assertIn('and this chose "Allow all".', self.drive('tap Next', 'tap Trips', 'look'))

    def test_one_window_after_another_and_what_each_step_does_there(self):
        files = self.question({'text': 'a.txt', 'then': 'closes'}, window='b3', below=[{'text': 'b.txt', 'then': 'closes'}])
        code = self.question({'text': 'Enter your PIN'}, {'text': '99', 'kind': 'EditText', 'password': True, 'then': None}, window='b2', submits=files)
        first = self.question({'text': 'Go on', 'kind': 'Button', 'then': code})
        self.on_an_emulator(first)
        answer = self.drive('tap Next', 'tap Go on', 'enter #1: 12 4', 'submit', 'scroll down', 'tap b.txt', 'look')
        self.assertIn('On the screen now:\n- "Trips"', answer)
        self.assertEqual(self.done, ['read b1', 'input tap 540 130', 'read b2', 'input tap 540 330', 'input keyevent 123 67 67', "input text '12%s4'", 'input keyevent 66',
                                     'read b3', 'input swipe 500 1600 500 400 600', 'read b3', 'input tap 540 130'])
        self.on_an_emulator(self.where())
        self.assertIn('- "Trips"', self.drive('tap Next', 'back', 'look'))
        self.assertEqual(self.done, ['input keyevent 4'])
        self.on_an_emulator(files)
        self.assertIn('- "Trips"', self.drive('tap Next', 'tap b.txt', 'look'))
        self.assertIn('input swipe 500 1600 500 400 600', self.done)

    def test_a_file_can_be_put_on_the_phone_while_its_picker_is_open(self):
        asks = 'miguelruivo.flutter.plugins.filepicker#any'
        self.write('my cv.pdf', 'pdf')
        put = ['push my cv.pdf /sdcard/Download/my cv.pdf', 'scans /sdcard/Download/my cv.pdf']
        for steps in (['tap Next', 'file my cv.pdf', 'tap my cv.pdf', 'look'], ['file my cv.pdf', 'tap Next', 'tap Old.txt', 'look']):
            with self.subTest(steps):
                self.on_an_emulator(self.question({'text': 'Old.txt', 'then': 'closes'}), screens=[screen(*self.home, called=''), screen(*self.home, asked=asks, called=asks), screen(*self.trips, called='')])
                self.state['asks'] = asks
                self.save()
                answer = self.drive(*steps)
                self.assertIn('`my cv.pdf` is on the phone now: its file picker shows it under `Downloads`.', answer)
                self.assertIn('On the screen now:\n- "Trips"', answer)
                self.assertEqual([call for call in self.done if call.startswith(('push', 'scans'))], put)

    def test_a_file_that_a_step_names_is_chosen_in_the_picker_of_android(self):
        self.write('my cv.pdf', 'pdf')
        for asks, steps, chosen in (('filepicker#any', ['tap Next', 'file my cv.pdf', 'look'], True), ('filepicker#any', ['tap Next', 'file my cv.pdf', 'tap Trips'], True), ('filepicker#save', ['tap Next', 'file my cv.pdf', 'look'], False)):
            with self.subTest(asks=asks, steps=steps):
                self.on_an_emulator(self.question({'text': 'Old.txt', 'then': 'closes'}), screens=[screen(*self.home, called=''), screen(*self.home, asked=asks, called=asks), screen(*self.trips, called='')])
                self.state['asks'] = asks
                self.save()
                answer = self.drive(*steps).splitlines()
                self.assertEqual([call for call in self.done if call.startswith('input')], ['input tap 540 330'] if chosen else [])
                if chosen:
                    self.assertEqual(answer[:3], ['`my cv.pdf` was put on the phone and chosen in its file picker.', 'On the screen now:', '- "Trips"'])
                else:
                    self.assertIn('`my cv.pdf` is on the phone now: its file picker shows it under `Downloads`.', answer)
                    self.assertIn('- "my cv.pdf 3 B 10:43 PM", button', answer)

    def test_what_is_typed_into_a_window_arrives_as_it_is_and_stays_out_of_every_error(self):
        code = self.question({'text': '', 'kind': 'EditText', 'then': None})
        self.on_an_emulator(code)
        self.assertIn('has "50%sale off"', self.drive('tap Next', 'enter #1: 50%sale off', 'look'))
        self.write('.flutter-knowledge/config.yaml', 'packages: {}\n')
        self.on_an_emulator(code, phone={'takes no text': True})
        self.assertIn('Step 2, `enter #1: pa55word`: Android did not take the typed text.', self.drive('tap Next', 'enter #1: pa55word', 'look'))
        log = (self.project / '.flutter-knowledge/logs/feedback.jsonl').read_text()
        self.assertIn('Android did not take the typed text.', log)
        self.assertNotIn('pa55word', log)

    def test_a_real_phone_gets_no_file_and_no_place(self):
        self.write('cv.pdf', 'pdf')
        for step, wanted in (('file cv.pdf', 'only an iOS simulator or an Android emulator can be given a file.'), ('location 30.04, 31.23', 'only an iOS simulator or an Android emulator can be told this.')):
            with self.subTest(step):
                self.on_an_emulator(phone={'hardware': 'tensor'})
                self.assertIn(wanted, self.drive(step))
                self.assertEqual(self.done, [])

    def test_back_closes_a_window_whose_keyboard_is_open(self):
        self.on_an_emulator(self.question({'text': 'PIN', 'kind': 'EditText', 'then': None}), phone={'keyboard': True})
        self.assertIn('- "Trips"', self.drive('tap Next', 'back', 'look'))
        self.assertEqual(self.done, ['input keyevent 4'] * 2)

    def test_what_does_not_fit_an_open_window_is_told(self):
        for step, wanted in (('tap Later', 'the open window of Android has nothing with that text.'), ('enter #1: a', 'the open window of Android has no such field. It shows none.'),
                             ('scroll down', 'the open window of Android has nothing that scrolls.'),
                             ('swipe left', 'a window of Android is open over the app, where only `tap`, `hold`, `enter`, `submit`, `scroll` and `back` work. `back` or `reopen` closes it.')):
            with self.subTest(step):
                self.on_an_emulator(self.question({'text': 'Send with'}, {'text': 'Mail', 'kind': 'Button', 'then': 'closes'}, {'text': 'Notes', 'kind': 'Button', 'then': 'closes'}))
                answer = self.drive('tap Next', step, 'look')
                self.assertIn(f'`{step}`: {wanted}', answer)
                self.assertIn('- "Mail", button\n- "Notes", button', answer)

    def test_a_walk_goes_on_past_a_permission_and_says_what_it_chose(self):
        self.on_an_emulator(self.where(), screens=[screen(*self.home, called=''), screen(*self.home, **ASKS), screen(('text', 'Trips', 'button'), called=''), screen(('text', 'Cairo'), called='')])
        answer = self.drive('tap Next', 'tap Trips', 'look')
        self.assertIn('The phone asked "Allow app to use this device\u2019s location?" before `tap Trips`, and this chose "While using the app".', answer)
        self.assertIn('On the screen now:\n- "Cairo"', answer)
        self.assertEqual(self.done, ['read b1', 'input tap 540 330'])

    def test_reopen_closes_a_window_and_says_when_it_can_not(self):
        self.on_an_emulator(self.where())
        self.assertNotIn('Step', self.drive('tap Next', 'reopen', 'look'))
        self.assertEqual(self.done, ['input keyevent 4'])
        self.on_an_emulator(self.where(stays=True))
        self.assertIn('`reopen`: the open window of Android does not close with `back`. Answer it first.', self.drive('tap Next', 'reopen', 'look'))
        self.on_an_emulator(self.where())
        self.assertIn('Step 2, `states /trips: reopen`: a window is open over the app. Answer it first.', self.drive('tap Next', 'states /trips: reopen'))

    def test_an_app_that_another_one_covers_comes_back(self):
        away = screen(*self.home, phase='hidden', called='plugins.flutter.io/url_launcher#launchUrl')
        for front, isOver, how in (('com.android.chrome', False, 'am start'), ('com.android.chrome', True, 'input keyevent 4'), ('com.example.app', True, 'input keyevent 4'), ('com.example.app', False, 'am start')):
            with self.subTest(front=front, isOver=isOver):
                self.on_an_emulator(screens=[screen(*self.home, called=''), away], phone={'front': front, 'over': isOver, 'small': 'Next'}, **{'comes back': {'screens': [screen(*self.trips, called='')]}})
                answer = self.drive('tap Next', 'look')
                self.assertIn('Another app was in front after `tap Next`, as the picture shows. This brought the app back.', answer)
                self.assertIn('- "Trips"', answer)
                self.assertEqual(self.done, [how])

    def test_an_app_that_only_does_not_answer_for_a_while_stays_on_its_screen(self):
        blocked = []
        self.state['androids'] = {'emulator-5554': {'name': 'sdk gphone64', 'boot': 'boot-1', 'front': 'com.example.app'}}
        look = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look']}}}
        with self.on_this_computer(libraries={**READ_EXACTLY, 'dart:io': 'parts/io'}, place='android boot-1 com.example.app', screens=[screen(*self.home, called='')], instead=lambda method: None if blocked and time.time() < blocked[0] else ...):
            _, answer = self.talk(look, lambda: blocked.append(time.time() + 1.5), look)
        self.assertEqual(answer['content'][0]['text'].splitlines(), ['On the screen now:', '- "Next", button', 'No new runtime errors.'])
        self.assertEqual(self.logged('android'), [])

    def test_the_phone_is_told_where_it_is(self):
        home = [screen(*self.home, called='')]
        fine, coarse = [f'android.permission.ACCESS_{kind}_LOCATION' for kind in ('FINE', 'COARSE')]
        allowed = [f'pm grant com.example.app {fine}', f'pm grant com.example.app {coarse}', 'geo fix 31.23 30.04']
        self.on_an_emulator(screens=home, phone={'uptimes': [1553.0, 1556.9, 1558.0]})
        self.assertIn('No new runtime errors.', self.drive('location 30.04, 31.23'))
        self.assertEqual(sorted(self.done[:2]), sorted(allowed[:2]))
        self.assertEqual(self.done[2:], allowed[2:])
        self.assertEqual(json.loads((self.fake / 'state.json').read_text())['androids']['emulator-5554']['uptimes'], [1558.0])
        self.on_an_emulator(screens=home)
        self.assertIn('No new runtime errors.', self.drive('location denied'))
        self.assertEqual(sorted(self.done), sorted(f'pm set-permission-flags com.example.app {kind} user-fixed' for kind in (fine, coarse)))
        self.on_an_emulator(screens=home, phone={'granted': f'{fine}: granted=true'})
        self.assertIn('Step 1, `location denied`: Android ends an app when it takes a permission away.', self.drive('location denied'))
        self.assertEqual(self.done, [])

    def test_a_small_message_of_the_phone_is_told_with_its_picture(self):
        saved = [('text', 'Next', 'button'), ('text', 'Saved')]
        self.on_an_emulator(screens=[screen(*self.home, called=''), screen(*saved, called='PonnamKarthik/fluttertoast#showToast')], phone={'small': 'Saved'}, later=[.1, screen(*saved, called='')], pixels=base64.b64encode(b'\xff' * 40 * 80).decode())
        self.assertEqual(self.drive('tap Next', 'look').splitlines(), ['Android showed something small over the app for a moment after `tap Next`, as the picture shows.', 'On the screen now:', '- "Next", button', '- "Saved"', 'No new runtime errors.'])

    def test_an_app_that_android_calls_stuck_gets_more_time(self):
        stuck = {'id': 'b9', 'name': 'Application Not Responding: com.example.app', 'nodes': [{'text': 'App isn\'t responding'}, {'text': 'Close app', 'id': 'android:id/aerr_close', 'then': 'closes'}, {'text': 'Wait', 'id': 'android:id/aerr_wait', 'then': 'closes'}]}
        self.on_an_emulator(stuck, screens=[screen(*self.home, called=''), screen(*self.trips, **ASKS)])
        answer = self.drive('tap Next', 'look')
        self.assertIn('Android said that the app did not answer for some seconds, and this chose to wait.', answer)
        self.assertIn('On the screen now:\n- "Trips"', answer)
        self.assertEqual(self.done, ['read b9', 'input tap 540 530'])


class IosWindowTests(RunningAppCase):
    home, trips = [('text', 'Next', 'button')], [('text', 'Trips')]
    LOCATION = {'process': 'SpringBoard', 'parts': [{'label': 'Allow \u201cApp\u201d to use your location?'}, {'label': 'Allow Once', 'then': 'closes'}, {'label': 'Allow While Using App', 'then': 'closes'}, {'label': 'Don\u2019t Allow', 'then': 'closes'}]}
    SHEET = {'process': 'SharingUIService', 'size': [380, 360], 'shift': [10, 430]}

    def on_an_iphone(self, *windows, screens=None, hands=None, **values):
        self.on_a_simulator(*(screens or [screen(*self.home, called=''), screen(*self.home, **ASKS), screen(*self.trips, called='')]), **values)
        self.state['hands'] = {'windows': json.loads(json.dumps(windows)), **(hands or {})}
        self.save()

    def with_files(self):
        self.write('docs/cv.pdf', 'pdf')
        phone = self.base / 'CoreSimulator/Devices/SIM-7/data/Containers'
        (phone / 'Shared/AppGroup/B/File Provider Storage').mkdir(parents=True)
        (phone / 'Shared/AppGroup/B/.com.apple.mobile_container_manager.metadata.plist').write_bytes(b'bplist00 group.com.apple.FileProvider.LocalStorage')
        return f"ios 4242 {phone / 'Bundle/Application/X/Runner.app/Runner'}"

    def drive(self, *steps):
        answer, _ = self.told(*steps)
        self.done = [call for call, in self.logged('hands')] if (self.fake / 'calls.log').exists() else []
        return answer

    def calling(self, *walks):
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps)}}} for steps in walks))
        self.done = [call for call, in self.logged('hands')]
        return [answer['content'][0]['text'] for answer in answers]

    def test_a_question_of_ios_is_listed_and_answered_like_a_screen(self):
        self.on_an_iphone(self.LOCATION)
        asked, answered = self.calling(['tap Next'], ['tap Allow', 'look'])
        self.assertEqual(asked.splitlines(), [
            'After `tap Next`, iOS shows a window over the app for `geolocator#ask`, where `tap`, `hold`, `enter`, `submit`, `scroll` and `back` work like in the app:',
            '- "Allow \u201cApp\u201d to use your location?"', '- "Allow Once", button', '- "Allow While Using App", button', '- "Don\u2019t Allow", button', 'No new runtime errors.'])
        self.assertIn('On the screen now:\n- "Trips"', answered)
        self.assertEqual(self.done, ['press Allow While Using App'])

    def test_a_touch_without_an_effect_is_told(self):
        shows, same = 'iOS shows a window over the app for `geolocator#ask`, where `tap`, `hold`, `enter`, `submit`, `scroll` and `back` work like in the app', '. The last step changed none of its texts and controls'
        sheet = lambda *parts: {**self.SHEET, 'parts': list(parts)}
        idle = {'label': 'Copy', 'then': 'stays'}
        page = lambda number, then: {'parts': [{'label': f'Page {number}'}, {'label': 'Forward', 'then': then}]}
        turns = sheet({'label': 'I agree', 'role': 'AXSwitch', 'value': '0', 'then': {'parts': [{'label': 'I agree', 'role': 'AXSwitch', 'value': '1', 'then': 'stays'}, {'label': 'Send', 'then': 'stays'}]}}, {'label': 'Send', 'then': 'stays', 'enabled': False})
        for name, window, steps, isSame, shown in (
            ('nothing', sheet(idle), ['tap Copy'], True, 'Copy'), ('another page', sheet({'label': 'More', 'then': {'parts': [{'label': 'Print', 'then': 'closes'}]}}), ['tap More'], False, 'Print'),
            ('a switch', turns, ['tap I agree'], False, 'Send'), ('a question', {**self.LOCATION, 'parts': [*self.LOCATION['parts'], {'label': 'More', 'then': 'stays'}]}, ['tap More'], True, 'More'),
            ('only the last one', sheet({'label': 'More', 'then': {'parts': [{'label': 'Print', 'then': 'closes'}, idle]}}), ['tap More', 'tap Copy'], True, 'Print'),
            ('several taps', sheet({'label': 'Page 1'}, {'label': 'Forward', 'then': page(2, page(3, 'stays'))}), ['tap Forward 3 times'], False, 'Page 3'),
        ):
            with self.subTest(name):
                self.on_an_iphone(window)
                told, = self.calling(['tap Next', *steps, 'look'])
                after = ', '.join(f'`{step}`' for step in ['tap Next', *steps])
                self.assertIn(f'After {after}, {shows}{same if isSame else ""}:\n', told)
                self.assertIn(f'- "{shown}"', told)

    def test_a_film_marks_what_is_touched_in_a_window(self):
        long = {**self.SHEET, 'parts': [{'label': 'Copy', 'then': 'stays'}], 'below': [{'label': 'Print', 'then': 'closes'}]}
        (self.fake / 'raw.mp4').write_bytes(raw_film())
        for name, window, steps, marks in (('sheet', long, ['tap Copy'], [[0.525, 0.688, 0]]), ('question', self.LOCATION, ['tap Allow Once'], [[0.5, 0.225, 0]]), ('pull', long, ['scroll down'], None)):
            with self.subTest(name):
                self.on_an_iphone(window)
                self.state['xcode'] = True
                self.save()
                self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', **FilmTests.GESTURES})
                told, = self.walks_filmed(['record x', 'tap Next', *steps, 'look'])
                self.assertIn('The video of these steps is', told)
                pane, = json.loads((self.fake / 'plan.json').read_text())['panes']
                first, *others = pane['touches']
                self.assertEqual(first[1:], [0.25, 0.5, 0])
                if marks:
                    self.assertEqual([[round(x, 3), round(y, 3), pulled] for _, x, y, pulled in others], marks)
                    continue
                self.assertGreater(len(others), 4)
                self.assertEqual([pulled for *_, pulled in others], [0] + [1] * (len(others) - 1))
                self.assertGreater(others[0][2], others[-1][2])
                self.assertGreater(others[-1][0] - others[0][0], 0.1, 'a pull takes its time')

    def walks_filmed(self, *calls):
        answers = self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(steps)}}} for steps in calls), env=FilmTests.ON_A_MAC)
        return [answer['content'][0]['text'] for answer in answers]

    def test_each_question_gets_the_answer_that_is_meant(self):
        for step, pressed in (('tap Allow Once', 'Allow Once'), ("tap Don't Allow", 'Don\u2019t Allow'), ('tap OK', 'Allow While Using App'), ('tap No', 'Don\u2019t Allow'), ('back', 'Don\u2019t Allow')):
            with self.subTest(step):
                self.on_an_iphone(self.LOCATION)
                self.assertIn('- "Trips"', self.calling(['tap Next'], [step, 'look'])[1])
                self.assertEqual(self.done, [f'press {pressed}'])

    def test_a_walk_goes_on_past_a_question_and_says_what_it_chose(self):
        notices = {'process': 'SpringBoard', 'parts': [{'label': '\u201cApp\u201d Would Like to Send You Notifications'}, {'label': 'Don\u2019t Allow', 'then': 'closes'}, {'label': 'Allow', 'then': self.LOCATION}]}
        self.on_an_iphone(notices, screens=[screen(*self.home, called=''), screen(*self.home, **ASKS), screen(('text', 'Trips', 'button'), called=''), screen(('text', 'Cairo'), called='')])
        answer = self.drive('tap Next', 'tap Trips', 'look')
        self.assertIn('The phone asked "\u201cApp\u201d Would Like to Send You Notifications" before `tap Trips`, and this chose "Allow".', answer)
        self.assertIn('The phone asked "Allow \u201cApp\u201d to use your location?" before `tap Trips`, and this chose "Allow While Using App".', answer)
        self.assertIn('On the screen now:\n- "Cairo"', answer)
        self.assertEqual(self.done, ['press Allow', 'press Allow While Using App'])

    def test_a_step_back_right_after_a_question_came_is_meant_for_the_app(self):
        self.on_an_iphone(self.LOCATION)
        self.assertIn('before `back`, and this chose "Allow While Using App".', self.drive('tap Next', 'back', 'look'))
        self.assertEqual(self.done, ['press Allow While Using App'])
        self.on_an_iphone(self.LOCATION, place=self.with_files())
        self.assertIn('- "Trips"', self.calling(['tap Next'], ['file docs/cv.pdf', 'back', 'look'])[1])
        self.assertEqual(self.done, ['press Don\u2019t Allow'])

    def test_only_a_permission_or_a_sign_in_is_agreed_to_by_itself(self):
        signs_in = {'process': 'SpringBoard', 'parts': [{'label': '\u201cApp\u201d Wants to Use \u201cexample.com\u201d to Sign In'}, {'label': 'Cancel', 'then': 'closes'}, {'label': 'Continue', 'then': 'closes'}]}
        opens = {'process': 'SpringBoard', 'parts': [{'label': 'Open in \u201cMaps\u201d?'}, {'label': 'Cancel', 'then': 'closes'}, {'label': 'Open', 'then': 'closes'}]}
        self.on_an_iphone(signs_in)
        self.assertIn('and this chose "Continue".', self.drive('tap Next', 'tap Trips'))
        self.on_an_iphone(opens)
        answer = self.drive('tap Next', 'tap Trips', 'look')
        self.assertIn('Step 2, `tap Trips`: the open window of iOS has nothing with that text.', answer)
        self.assertIn('- "Cancel", button\n- "Open", button', answer)
        self.assertEqual(self.done, [])

    def test_a_question_that_takes_no_touch_while_it_comes_in_is_pressed_again(self):
        self.on_an_iphone({**self.LOCATION, 'ignores': 2})
        self.assertIn('- "Trips"', self.drive('tap Next', 'tap Allow', 'look'))
        self.assertEqual(self.done, ['press Allow While Using App'] * 3)

    def test_a_question_is_found_although_the_phone_does_not_answer_at_first(self):
        self.on_an_iphone(self.LOCATION, hands={'asleep': 30})
        self.assertIn('where `tap`, `hold`, `enter`, `submit`, `scroll` and `back` work like in the app:\n- "Allow', self.drive('tap Next'))

    def test_a_sheet_is_touched_where_it_really_is(self):
        self.on_an_iphone({**self.SHEET, 'parts': [{'label': 'Hello', 'frame': [100, 40, 250, 24]}, {'label': 'Mail', 'frame': [20, 100, 80, 120], 'then': 'stays'}, {'label': 'Copy', 'frame': [20, 230, 80, 120], 'then': 'closes'}]})
        listed, copied = self.calling(['tap Next'], ['tap Copy', 'look'])
        self.assertIn('- "Hello"\n- "Mail", button\n- "Copy", button', listed)
        self.assertIn('- "Trips"', copied)
        self.assertEqual(self.done, ['tap 70,720'])

    def test_a_button_is_touched_once_and_pressed_only_where_no_touch_can_be_sent(self):
        self.on_an_iphone({**self.SHEET, 'parts': [{'label': 'Order', 'then': 'stays'}]})
        self.assertIn('- "Order", button', self.drive('tap Next', 'tap Order', 'look'))
        self.assertEqual(self.done, ['tap 210,550'])
        self.on_an_iphone({**self.SHEET, 'parts': [{'label': 'Copy', 'then': 'closes'}, {'label': 'Notes'}]}, hands={'touches': False})
        answer = self.drive('tap Next', 'scroll down', 'tap Copy', 'look')
        self.assertIn('Step 2, `scroll down`: `scroll` needs touches, which this version of Xcode does not let the tool send. `tap` works without them.', answer)
        self.assertIn('- "Trips"', self.drive('tap Copy', 'look'))
        self.assertEqual(self.done, ['press Copy'])
        self.on_an_iphone({**self.SHEET, 'parts': [{'label': 'Copy', 'then': 'closes'}, {'label': 'Notes'}]}, hands={'loses touches': True})
        self.assertIn('Step 2, `scroll down`: the touch did not reach the phone, as on a busy computer. Send the step again.', self.drive('tap Next', 'scroll down'))

    def test_a_page_that_still_comes_in_is_no_window_of_the_phone(self):
        code = '''
            const { PhoneScreen } = await import(`${process.argv[1]}/phone-screen.mjs`);
            const [wide, high] = [40, 80];
            const page = (at) => ({ light: (x, y) => ((y - at + 80) % 20 < 10 ? 250 : 120) });
            const empty = { light: () => 60 };
            const over = (one) => ({ light: (x, y) => (x > 8 && x < 32 && y > 30 && y < 50 ? 10 : one.light(x, y)) });
            const film = (at) => ({ light: (x, y) => (y > 60 ? (x * 37 + at * 91) % 250 : page(0).light(x, y)) });
            const blinks = (one, at) => ({ light: (x, y) => (x === 20 && y === 40 ? 60 + at * 90 : over(one).light(x, y)) });
            const seen = async (shots, drawings, hasAlert = false, isBrief = false) => {
              const next = (all) => (all.length > 1 ? all.shift() : all[0]);
              const at = (one) => (x, y) => Array(3).fill(one.light(Math.floor(x / 5), Math.floor(y / 5)));
              const phone = { system: 'iOS', cover: async () => '', showsOthers: async () => true, keepOwn: () => 'own page', liesOver: async () => 'own page', hasAlert: async () => hasAlert,
                shot: async () => ({ picture: {}, pixels: { width: wide * 5, height: high * 5, at: at(next(shots)) } }) };
              const live = { phone: async () => phone, lights: async () => { const one = next(drawings); return Buffer.from(Array.from({ length: wide * high }, (_, cell) => one.light(cell % wide, Math.floor(cell / wide)))).toString('base64'); } };
              const found = await new PhoneScreen(live, {}).window({ width: 400, height: 800, top: 0, items: [] }, { isStart: !isBrief, isEarly: !isBrief, isBrief });
              return isBrief ? Boolean(found) : found?.id ?? null;
            };
            const [first, second, third] = [page(0), page(10), page(5)];
            const films = (from) => Array.from({ length: 200 }, (_, at) => film(from + 2 * at));
            console.log(JSON.stringify([
              await seen([empty, first], [first]),
              await seen([empty, second, first], [first, third, first]),
              await seen([empty, second, second, first], [first, first, first, first]),
              await seen([first], [empty, first], true),
              await seen(films(0), films(1)),
              await seen([over(first)], [first]),
              await seen([over(empty), over(first)], [empty, first]),
              await seen(films(0).map(over), films(1), true),
              await seen([blinks(first, 0), blinks(first, 1), blinks(first, 0), blinks(first, 1), first], [first]),
              await seen([over(first), first], [first], false, true),
              await seen([first, second], [first, second, second], false, true),
              await seen([first], [first], false, true),
            ]));
        '''
        done = subprocess.run([NODE, '--input-type=module', '-e', code, SERVER.parent.as_uri()], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(json.loads(done.stdout or '[]'), [None] * 5 + ['own page'] * 4 + [True, False, False], done.stderr)

    def test_the_list_of_a_page_that_came_in_is_read_again_before_a_window_is_told(self):
        code = '''
            const { AppFront } = await import(`${process.argv[1]}/app-front.mjs`);
            const [wide, high] = [40, 80];
            const light = (isOver) => (x, y) => (isOver && x > 8 && x < 32 && y > 30 && y < 50 ? 10 : y % 20 < 10 ? 250 : 120);
            const call = 'permissions#requestPermissions';
            let looks = 0;
            const front = async (lists, { known = {}, asks = [] } = {}) => {
              looks = 0;
              const [seen, ...later] = lists.map((text) => ({ width: 400, height: 800, top: 0, asked: asks, items: [{ kind: 'text', text }] }));
              const start = Date.now();
              const asked = () => (asks.length > 0 && Date.now() - start > 1200 ? 'question Allow?' : '');
              const at = (x, y) => Array(3).fill(light(true)(Math.floor(x / 5), Math.floor(y / 5)));
              const phone = { system: 'iOS', cover: async () => asked(), showsOthers: async ([{ text }]) => text !== 'Trips', keepOwn: () => 'own Loading', hasAlert: async () => false, liesOver: async () => '',
                shot: async () => ({ picture: {}, pixels: { width: wide * 5, height: high * 5, at } }) };
              const live = { phone: async () => phone, lights: async () => Buffer.from(Array.from({ length: wide * high }, (_, cell) => light(false)(cell % wide, Math.floor(cell / wide)))).toString('base64') };
              const look = async () => { looks += 1; return later.length > 1 ? later.shift() : later[0]; };
              const one = new AppFront(live, { known }, { calls: new Set(asks), begin() {}, look, calm: async () => later.at(-1) }, []);
              const window = asks.length > 0 ? await one.after({ items: [] }, { ...seen, asks, held: [] }, 'tap Next') : await one.before(seen);
              return [window?.id ?? null, one.screen.items[0].text, ...(asks.length > 0 ? [] : [looks])];
            };
            console.log(JSON.stringify([
              await front(['Loading', 'Trips']),
              await front(['Loading', 'Loading']),
              await front(['Ends in 12', 'Ends in 11', 'Ends in 10']),
              await front(['One', 'Two', 'Three', 'Four', 'Five', 'Six']),
              await front(['Loading', 'Loading'], { known: { window: ['shown before'] } }),
              await front(['Loading', 'Trips'], { asks: [call] }),
            ]));
        '''
        done = subprocess.run([NODE, '--input-type=module', '-e', code, SERVER.parent.as_uri()], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(json.loads(done.stdout or '[]'), [[None, 'Trips', 1], ['own Loading', 'Loading', 1], ['own Loading', 'Ends in 11', 1], ['own Loading', 'Four', 3], ['own Loading', 'Loading', 0], ['question Allow?', 'Trips']], done.stderr)

    def test_back_presses_the_only_button_of_a_page_only_when_it_says_so(self):
        for text, isPressed in (('Pay 40 EGP', False), ('OK', True)):
            for step in ('back', 'reopen'):
                with self.subTest(f'{step} with {text}'):
                    self.on_an_iphone({'process': 'Runner', 'parts': [{'label': 'Card ending 4242'}, {'label': text, 'then': 'closes'}]}, window=(0, 30, 200, 400))
                    answer = self.calling(['tap Next'], [step, 'look'])[1]
                    self.assertEqual('- "Trips"' in answer, isPressed)
                    self.assertEqual(f'nothing in this window of iOS closes it. Its buttons are "{text}".' in answer, not isPressed)
                    self.assertEqual(self.done, ['tap 200,180'] if isPressed else [])

    def test_back_closes_what_has_a_way_to_close(self):
        title = {'label': 'Files', 'frame': [100, 80, 200, 30]}
        for name, window, done in (('its button', {'parts': [title, {'label': 'Cancel', 'frame': [300, 80, 60, 30], 'then': 'closes'}, {'label': 'Close', 'frame': [300, 200, 60, 30], 'then': 'stays'}]}, 'tap 330,95'),
                                   ('a pull', {'parts': [title, {'label': 'More', 'frame': [300, 80, 60, 30], 'then': 'stays'}, {'label': 'Open', 'frame': [20, 140, 60, 30], 'then': 'stays'}], 'falls': True}, 'pull 200,95 to 200,780')):
            with self.subTest(name):
                self.on_an_iphone({'process': 'DocumentManager.Service', **window})
                self.assertIn('- "Trips"', self.calling(['tap Next'], ['back', 'look'])[1])
                self.assertEqual(self.done, [done])
        self.on_an_iphone({'process': 'DocumentManager.Service', 'parts': [title, {'label': 'More', 'then': 'stays'}, {'label': 'Open', 'then': 'stays'}]})
        self.assertIn('`back`: nothing in this window of iOS closes it. Its buttons are "More", "Open".', self.calling(['tap Next'], ['back', 'look'])[1])
        self.on_an_iphone({'process': 'DocumentManager.Service', 'parts': [title, {'label': 'More', 'then': 'stays'}, {'label': 'Open', 'then': 'stays'}]})
        self.assertIn('`reopen`: nothing in this window of iOS closes it. Its buttons are "More", "Open".', self.calling(['tap Next'], ['reopen', 'look'])[1])

    def test_a_page_of_the_browser_is_read_and_filled_in(self):
        field = {'role': 'AXTextField', 'then': 'stays'}
        parts = [{'label': 'Close', 'name': 'Close', 'frame': [16, 65, 44, 44], 'then': 'closes'}, {'label': 'Welcome back', 'role': 'AXHeading', 'frame': [28, 160, 250, 44], 'hidden': True},
                 {**field, 'label': 'Email', 'hint': 'you@example.com', 'frame': [28, 250, 330, 46], 'hidden': True}, {**field, 'label': 'Password', 'subrole': 'AXSecureTextField', 'frame': [28, 350, 330, 46], 'hidden': True}]
        self.on_an_iphone({'process': 'com.apple.WebKit.WebContent', 'parts': parts, 'submits': 'closes'})
        page, filled, sent = self.calling(['tap Next'], ['enter Email: mona@example.com', 'enter Password: pass 1', 'look'], ['submit', 'look'])
        self.assertIn('- "Close", button\n- "Welcome back"\n- field "Email", empty\n- field "Password", empty', page)
        self.assertIn('- field "Email", has "mona@example.com"\n- field "Password", 6 hidden characters', filled)
        self.assertIn('- "Trips"', sent)
        self.assertEqual(self.done, ['tap 193,273', 'tap 193,373', 'key 40'])

    def test_the_keyboard_of_the_phone_is_left_out_and_sends_by_its_own_key(self):
        keys = [{'label': letter, 'frame': [5 + 40 * index, 600, 39, 54], 'then': 'stays'} for index, letter in enumerate('qwertyuio')]
        below = [{'label': 'space', 'name': 'space', 'frame': [100, 762, 190, 34], 'then': 'stays'}]
        rows = [{**part, 'frame': [*part['frame'][:3], 34]} for part in keys]
        for index, part in enumerate(rows):
            part['frame'][1] = 660
        send = [{'label': 'go', 'name': 'Return', 'frame': [300, 762, 99, 34], 'then': 'closes'}]
        self.on_an_iphone({'process': 'DocumentManager.Service', 'parts': [{'label': 'Rename', 'frame': [100, 80, 200, 30]}, {'role': 'AXTextField', 'label': 'Name', 'frame': [50, 200, 300, 40], 'focused': True}, *rows, *below, *send]})
        listed, sent = self.calling(['tap Next'], ['enter Name: trip', 'submit', 'look'])
        self.assertEqual(listed.splitlines()[1:], ['- "Rename"', '- field "Name", empty', 'No new runtime errors.'])
        self.assertIn('- "Trips"', sent)
        self.assertEqual(len(self.done), 1)
        self.assertTrue(self.done[0].startswith('tap 3'), self.done)

    def test_an_alert_that_the_app_shows_itself_is_a_window_too(self):
        alert = {'process': 'Runner', 'parts': [{'label': 'Delete it?'}, {'label': 'Keep', 'then': 'closes'}, {'label': 'Delete', 'then': 'closes'}]}
        self.on_an_iphone(alert, window=(40, 100, 160, 340))
        asked, deleted = self.calling(['tap Next'], ['tap Delete', 'look'])
        self.assertIn('- "Delete it?"\n- "Keep", button\n- "Delete", button', asked)
        self.assertIn('- "Trips"', deleted)
        self.assertEqual(self.done, ['tap 200,240'])

    def test_what_follows_an_alert_of_the_app_is_read_too(self):
        signs_in = {'process': 'AuthKitUIService', 'ahead': True, 'parts': [{'label': 'Sign in with Apple', 'role': 'AXHeading'}, {'label': 'Close', 'then': 'closes'}, {'label': 'Continue', 'then': 'closes'}]}
        second = {'process': 'Runner', 'parts': [{'label': 'Really sure?'}, {'label': 'No way', 'then': 'closes'}, {'label': 'Go ahead', 'then': 'closes'}]}
        for follows, listed, last in ((signs_in, '- "Sign in with Apple"\n- "Close", button\n- "Continue", button', 'tap Continue'), (second, '- "Really sure?"\n- "No way", button\n- "Go ahead", button', 'tap Go ahead'),
                                      (self.LOCATION, '- "Allow Once", button', 'tap Allow Once')):
            with self.subTest(last):
                alert = {'process': 'Runner', 'parts': [{'label': 'Delete it?'}, {'label': 'Keep', 'then': 'closes'}, {'label': 'Remove', 'then': follows}]}
                self.on_an_iphone(alert, window=(40, 100, 160, 340))
                asked, answered = self.calling(['tap Next', 'tap Remove', 'look'], [last, 'look'])
                self.assertIn(listed, asked)
                self.assertIn('- "Trips"', answered)

    def test_an_alert_that_shares_a_word_with_the_screen_is_still_a_window(self):
        alert = {'process': 'Runner', 'parts': [{'label': 'Delete it?', 'frame': [80, 300, 200, 40]}, {'label': 'Delete', 'frame': [80, 360, 200, 40], 'then': 'closes'}]}
        home = [('text', 'Delete', 'button')]
        self.on_an_iphone(alert, screens=[screen(*home, called=''), screen(*home, **ASKS), screen(*self.trips, called='')])
        self.assertIn('- "Delete it?"\n- "Delete", button', self.drive('tap Delete'))

    def test_an_alert_over_a_page_whose_clock_goes_on_is_still_a_window(self):
        alert = {'process': 'Runner', 'parts': [{'label': 'Delete it?'}, {'label': 'Keep', 'then': 'closes'}]}
        home = [('text', 'Ends in (clock)'), ('text', 'Remove', 'button', '30', '700')]
        self.on_an_iphone(alert, screens=[screen(*home, called=''), screen(*home, **ASKS), screen(*self.trips, called='')], window=(40, 100, 160, 340))
        self.assertIn('- "Delete it?"\n- "Keep", button', self.drive('tap Remove'))

    def test_an_alert_is_over_when_only_what_the_screen_shares_with_it_is_left(self):
        question, keep, delete = {'label': 'Delete it?', 'frame': [80, 300, 240, 40]}, {'label': 'Keep', 'frame': [80, 360, 110, 40], 'then': 'closes'}, {'label': 'Delete', 'frame': [210, 360, 110, 40], 'then': 'closes'}
        rows = [part for index, name in enumerate(('Cairo', 'Luxor', 'Aswan')) for part in (('text', name, '', '100', str(100 + 60 * index)), ('text', 'Delete', 'button', '350', str(100 + 60 * index)))]
        for answer, *buttons in ((keep, keep, delete), (delete, delete)):
            with self.subTest(answer['label']):
                self.on_an_iphone({'process': 'Runner', 'parts': [question, *buttons]}, screens=[screen(*rows, called=''), screen(*rows, **ASKS), screen(*rows, called=''), screen(*self.trips, called='')], window=(40, 140, 160, 210))
                self.assertIn('On the screen now:\n- "Trips"', self.drive('tap Delete #1', f"tap {answer['label']}", 'tap Cairo', 'look'))
                self.assertEqual(len(self.done), 1)

    def test_an_alert_over_a_page_that_fills_the_screen_is_known_by_its_shape(self):
        page = {'title': 'Checkout', 'place': 'shop.example.invalid/pay', 'isReady': True, 'items': [['text', 'Your order', [], .5, .1, '', ''], ['text', 'Remove it', ['button'], .5, .5, '', '']]}
        asks = 'com.app/webview#confirm'
        view = screen(('native view', 'plugins.flutter.io/webview', '', '200', '400'), natives='0,0,400,800', asked=asks, called=asks)
        texts = [{'label': 'Remove the order?'}, {'label': 'Keep', 'then': 'closes'}, {'label': 'Remove', 'then': 'closes'}]
        wide = [{'label': 'Legal', 'frame': [8, 760, 60, 20], 'then': 'stays'}, {'label': 'Cairo', 'frame': [180, 300, 40, 20]}]
        for name, parts in (('an alert', texts), ('a map', wide)):
            with self.subTest(name):
                self.on_an_iphone({'process': 'Runner', 'parts': parts}, screens=[screen(*self.home, called=''), view, screen(*self.trips, called='')], pages=[page] * 6, window=(40, 100, 160, 340))
                self.state['asks'] = 'webview#confirm'
                self.save()
                answer = self.drive('tap Next')
                self.assertEqual('shows a window' in answer, name == 'an alert')
                self.assertEqual('- "Remove the order?"\n- "Keep", button\n- "Remove", button' in answer, name == 'an alert')

    def test_a_screen_that_says_other_words_than_it_shows_is_no_window(self):
        for name, labels in (('other words', [{'label': 'Open the next page', 'role': 'AXButton'}]), ('no words', [{'role': 'AXButton'}])):
            with self.subTest(name):
                self.on_an_iphone(screens=[screen(*self.home, called=''), screen(*self.home, asked='com.app/share#text', called='com.app/share#text')], hands={'labels': labels})
                self.state['asks'] = 'nothing'
                self.save()
                self.assertNotIn('shows a window', '\n'.join(self.calling(['tap Next'], ['look'])))

    def test_a_question_that_does_not_go_away_ends_the_walk(self):
        stays = {'process': 'SpringBoard', 'parts': [{'label': 'Allow \u201cApp\u201d to use your location?'}, {'label': 'Don\u2019t Allow', 'then': 'stays'}, {'label': 'Allow', 'then': 'stays'}]}
        self.on_an_iphone(stays)
        answer = self.drive('tap Next', 'tap Trips', 'look')
        self.assertIn('Step 2, `tap Trips`: the open window of iOS has nothing with that text.', answer)
        self.assertEqual(self.done, ['press Allow'] * 3)

    def test_a_refused_place_is_refused_in_the_question_too(self):
        self.on_an_iphone(self.LOCATION)
        self.assertIn('and this chose "Don\u2019t Allow".', self.drive('tap Next', 'location denied', 'look'))
        self.assertEqual(self.done, ['press Don\u2019t Allow'])

    def test_a_window_that_only_a_picture_shows_is_not_forgotten(self):
        stranger = {'front': {'pid': 77, 'process': 'ContactsLimitedAccess', 'count': 3, 'elements': []}}
        both = [*self.home, ('text', 'Trips', 'button')]
        for name, hands in (('no program', {'dies': True}), ('a process that it does not know', stranger)):
            with self.subTest(name):
                self.on_an_iphone(self.LOCATION, hands=hands, screens=[screen(*both, called=''), screen(*both, **ASKS), screen(*self.trips, called='')])
                first, second = (answer['content'][0]['text'] for answer in self.talk(*({'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': [step]}}} for step in ('tap Next', 'tap Trips'))))
                self.assertIn("which these steps can't reach.", first)
                self.assertIn('None of the steps was taken.', second)

    def test_a_step_with_words_of_the_app_does_not_answer_a_question(self):
        for step in ('tap Accept the terms', 'tap No, thanks', 'tap App', 'tap Allow location'):
            with self.subTest(step):
                self.on_an_iphone(self.LOCATION, screens=[screen(*self.home, called=''), screen(*self.home, **ASKS), screen(('text', step[4:], 'button'), called=''), screen(*self.trips, called='')])
                answer = self.drive('tap Next', step, 'look')
                self.assertIn(f'before `{step}`, and this chose "Allow While Using App".', answer)
                self.assertIn('On the screen now:\n- "Trips"', answer)
        for step, pressed in (('tap While Using the App', 'Allow While Using App'), ('tap Once', 'Allow Once'), ("tap Don't allow", 'Don\u2019t Allow')):
            with self.subTest(step):
                self.on_an_iphone(self.LOCATION)
                self.assertNotIn('this chose', self.drive('tap Next', step, 'look'))
                self.assertEqual(self.done, [f'press {pressed}'])

    def test_a_line_separator_in_a_text_does_not_end_the_program(self):
        home = [('text', 'Plan\u2028your trip'), ('text', 'Near me', 'button')]
        self.on_an_iphone(self.LOCATION, screens=[screen(*home, called=''), screen(*home, called='com.app/log#one'), screen(*home, called='com.app/log#two'), screen(*home, **ASKS), screen(*self.trips, called='')])
        self.assertIn('- "Trips"', self.drive(*['tap Near me'] * 3, 'tap Allow', 'look'))

    def test_the_program_is_given_up_only_when_it_hardly_works(self):
        code = """
            const { IosHands } = await import(`${process.argv[1]}/ios-hands.mjs`);
            const answered = [];
            for (let count = 0; count < 110; count += 1) answered.push((await IosHands.of('SIM-7').ask('trees', { pids: [] })) !== undefined);
            console.log(JSON.stringify([answered.filter((one) => !one).length, answered.at(-1)]));
            process.exit(0);
        """
        for good, expected in ((30, [3, True]), (2, [108, False])):
            with self.subTest(good):
                self.on_an_iphone(hands={'ends after': good})
                done = subprocess.run([NODE, '--no-warnings', '--input-type=module', '-e', code, SERVER.parent.as_uri()], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
                self.assertEqual(json.loads(done.stdout or 'null'), expected, done.stderr)

    def test_a_step_at_a_place_reaches_what_the_phone_draws_in_the_app(self):
        native = screen(('native view', 'plugins.flutter.dev/google_maps_ios', '', '200', '400'), natives='0,100,400,600', called='')
        self.on_an_iphone(screens=[native])
        self.drive('tap 120,300', 'swipe up 200,500', 'drag plugins.flutter.dev/google_maps_ios to 100,250')
        self.assertEqual([call.split(' to ')[0] for call in self.done], ['tap 120,300', 'pull 200,500', 'pull 200,400'])
        self.assertTrue(self.done[-1].endswith('to 100,250'), self.done)

    def test_what_passes_over_the_app_is_no_window(self):
        self.on_an_iphone(screens=[screen(*self.home, called=''), screen(*self.home, called='fluttertoast#showToast')], window=(40, 340, 160, 380))
        self.state['asks'] = 'fluttertoast#showToast'
        self.save()
        self.assertIn('iOS showed something small over the app for a moment after `tap Next`, as the picture shows.', self.drive('tap Next'))

    def test_a_file_is_found_in_its_folder_and_opened(self):
        asks = 'miguelruivo.flutter.plugins.filepicker#any'
        bar = [{'label': 'Browse', 'frame': [250, 740, 80, 40], 'then': None}]
        chosen = {'parts': [{'label': 'cv, PDF document', 'name': 'cv, pdf', 'then': 'stays'}, {'label': 'Open', 'frame': [320, 60, 60, 40], 'then': 'closes'}]}
        title = {'label': 'On My iPhone', 'role': 'AXHeading', 'frame': [100, 60, 200, 30]}
        own = {'parts': [title, {'label': 'bill, PDF document', 'name': 'bill, pdf', 'then': 'stays'}], 'below': [title, {'label': 'cv, PDF document', 'name': 'cv, pdf', 'then': chosen}]}
        places = {'parts': [{'label': 'On My iPhone', 'then': own}, {'label': 'Recently Deleted', 'then': 'stays'}, {**bar[0], 'role': 'AXRadioButton', 'value': '1', 'then': 'stays'}]}
        recents = {'process': 'DocumentManager.Service', 'parts': [{'label': 'No Recents'}, {**bar[0], 'role': 'AXRadioButton', 'value': '0', 'then': places}]}
        self.on_an_iphone(recents, screens=[screen(*self.home, called=''), screen(*self.home, asked=asks, called=asks), screen(*self.trips, called='')], place=self.with_files())
        self.state['asks'] = asks
        self.save()
        answer = self.drive('tap Next', 'file docs/cv.pdf', 'look')
        self.assertEqual(answer.splitlines()[:3], ['`cv.pdf` was put on the phone and chosen in its file picker.', 'On the screen now:', '- "Trips"'])
        self.assertEqual(self.done, ['tap 290,760', 'tap 200,120', 'pull 200,640 to 200,160', 'tap 200,180', 'tap 350,80'])

    def test_without_the_program_the_window_is_told_with_its_picture(self):
        blind = "which these steps can't reach. Answer it with the simulator's own control (device SIM-7)"
        self.on_an_iphone(self.LOCATION, hands={'dies': True})
        self.assertIn(blind, self.drive('tap Next'))
        shutil.rmtree(self.base / 'flutter-knowledge-ios-hands')
        self.on_an_iphone(self.LOCATION)
        (self.fake / 'hands').unlink()
        self.assertIn(blind, self.drive('tap Next'))


def raw_film(wide=400, high=800, turn=0, began=None):
    head = lambda *sizes, turned=0: b'tkhd' + bytes(44) + struct.pack('>i', turned) + bytes(28) + struct.pack('>II', *(side << 16 for side in sizes))
    times = b'' if began is None else b'#VV1NSC0PET1ME2#' + struct.pack('<IqIq', 2, 5_000_000, 1, round(began * 1e6) - 5_000_000)
    return b'ftypisomtkhd' + times + b'moov' + head(0, 0) + head(wide, high, turned=turn)


class FilmTests(RunningAppCase):
    ON_A_MAC = {'NODE_OPTIONS': "--import=data:text/javascript,Object.defineProperty(process,'platform',{value:'darwin'})"}
    ON_LINUX = {'NODE_OPTIONS': ON_A_MAC['NODE_OPTIONS'].replace('darwin', 'linux')}
    GESTURES = {'package:flutter/src/gestures/binding.dart': 'libraries/gestures'}
    home, form, trips = (screen(('text', 'Next', 'button')), screen(('field', 'Name'), ('text', 'Save', 'button')), screen(('text', 'Trips')))
    WALK = ('tap Next', 'enter Name: Mona', 'tap Save', 'look')
    THERE = '/data/local/tmp/com.example.app.mp4'
    ANDROID = {'place': 'android boot-1 com.example.app', 'device': 'sdk gphone64'}

    def setUp(self):
        super().setUp()
        self.env.update(self.ON_A_MAC)
        (self.fake / 'raw.mp4').write_bytes(raw_film())
        self.with_state(xcode=True)

    def with_state(self, **values):
        self.state = {**json.loads((self.fake / 'state.json').read_text()), **values}
        self.save()

    def on_a_phone(self, *screens, **values):
        self.on_a_simulator(*(screens or [self.home, self.form, self.form, self.trips]), **values)
        self.update(libraries={**READ_EXACTLY, 'dart:io': 'parts/io', **self.GESTURES})

    def on_android(self, **phone):
        self.with_state(androids={'emulator-5554': {'name': 'sdk gphone64', 'boot': 'boot-1', 'front': 'com.example.app', **phone}})
        self.on_a_phone(**self.ANDROID)

    def two_phones(self):
        self.on_a_phone(device='One')
        app = json.loads((self.fake / 'state.json').read_text())['apps']['ws://app']
        self.with_state(apps={'ws://app': app, 'ws://two': {**app, 'device': 'Two', 'isolate': 'isolates/4', 'simulator': 'SIM-8'}})

    def walks(self, *calls, **options):
        return [answer['content'][0]['text'] for answer in self.talk(*(call if callable(call) else {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': list(call)}}} for call in calls), **options)]

    def film(self, *steps, **options):
        return self.walks(steps or ['record x', *self.WALK], **options)[0].splitlines()[-1]

    def done(self):
        log = self.fake / 'calls.log'
        found = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        named = lambda kind, *more: 'android ' + more[0] if kind == 'android' else f'{kind} {more[0].split("(")[0]}' if kind == 'step' else ' '.join([kind, *map(str, more)])
        return [named(*call) for call in found if call[0] in ('step', 'films', 'filmed', 'cutter') or (call[0] == 'android' and re.match('film|pull|rm', call[1]))]

    def plan(self):
        return json.loads((self.fake / 'plan.json').read_text())

    def captions(self):
        return [text for _, text in self.plan()['captions'][0]['texts']]

    def kept(self):
        scenes = [json.loads(path.read_text()) for path in (self.base / 'flutter-knowledge-films').glob('*/*/scene.json')]
        self.assertEqual(len(scenes), len(list((self.base / 'flutter-knowledge-films').glob('*/*'))))
        return sorted(f"{scene['base']} {scene['side']}" for scene in scenes)

    def videos(self):
        return sorted(path.name for path in (self.project / 'build/videos').glob('*'))

    def tickets(self):
        log = self.project / '.flutter-knowledge/logs/feedback.jsonl'
        return log.read_text() if log.exists() else ''

    def made(self, name, more=''):
        return rf'^The video of these steps is `{re.escape(str(self.project))}/build/videos/{name}\.mp4`: \d+ s, 2 KB, {more}each touch marked, pauses cut\. Show it to the user\.'

    def test_a_walk_is_filmed_from_where_the_step_stands(self):
        self.on_a_phone()
        plain, = self.walks(self.WALK)
        self.done()
        self.on_a_phone()
        told, = self.walks([self.WALK[0], 'record Sign in!', *self.WALK[1:]])
        self.assertEqual(told.splitlines()[:-1], plain.splitlines())
        self.assertRegex(told.splitlines()[-1], self.made('sign_in') + '$')
        self.assertEqual(self.done(), ['step tap', 'films SIM-7', 'step enter', 'step tap', 'filmed SIM-7', 'cutter'])
        plan = self.plan()
        self.assertEqual(self.captions(), ['enter Name', 'tap Save'])
        self.assertNotIn('Mona', json.dumps(plan))
        self.assertEqual([touch[1:] for touch in plan['panes'][0]['touches']], [[0.25, 0.5, 0]])
        self.assertEqual((self.videos(), self.kept(), plan['titles']), (['sign_in.mp4'], [], []))

    def test_the_start_of_the_app_is_no_step_of_the_film(self):
        for steps, shown in ((['record x', 'run', 'tap Next', 'look'], ['tap Next']), (['run', 'tap Next', 'record x', 'tap Save'], ['tap Save']), (['run', 'record x', 'tap Next'], ['tap Next'])):
            with self.subTest(steps):
                self.on_a_phone(self.home, self.form, self.trips)
                self.walks(steps)
                self.assertEqual(self.captions(), shown)

    def test_opening_the_app_anew_comes_before_the_film(self):
        self.on_a_phone(self.home, self.home, self.form, self.home, self.trips)
        self.film('record x', 'reopen', 'tap Next', 'reopen', 'look')
        self.assertEqual(self.captions(), ['tap Next', 'reopen'])
        self.assertGreater(self.plan()['panes'][0]['spans'][0][2], 0.05, 'the screen of before is not shown')

    def test_the_app_runs_at_its_own_speed_while_it_is_filmed(self):
        for steps, speeds in ((self.WALK, [['faster'], ['own']]), (['record x', *self.WALK], [])):
            with self.subTest(steps):
                self.on_a_phone()
                self.walks(steps)
                self.assertEqual(self.logged('speed'), speeds)

    def test_a_caption_tells_nothing_that_is_typed_or_secret(self):
        steps = {'enter Password: pa55word': 'enter Password', 'enter 4821': 'enter', 'type 4821': 'type', 'scan 4006381333931': 'scan', 'open /reset?token=a1b2c3': 'open /reset', 'open shop://x/y#k=a1b2': 'open shop://x/y',
                 'push {"title": "Hi", "data": {"code": "4821"}}': 'push', 'fake POST /login: 422 {"message": "4821"}': 'fake POST /login: 422', 'fake /login: 200 [{"token": "a1"}]': 'fake /login: 200', 'emit SignedIn(token: "a1b2")': 'emit SignedIn',
                 'open reset-screen ResetArgs(token: "a1b2")': 'open reset-screen ResetArgs', "open reset-screen 'a1b2'": 'open reset-screen', 'tap [Share]': 'tap [Share]', 'tap Log in as eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc': 'tap Log in as (hidden)', 'tap Terms?': 'tap Terms?'}
        code = "const { AppFilm } = await import(process.argv[1]); const said = []; const phone = { id: '1', system: 'iOS', film: async () => ({ stop: async () => ({}) }) }; const app = {};" \
               "const film = AppFilm.of(['record x'], process.argv[2], () => {}); JSON.stringify = ((own) => (value, ...more) => { if (value?.steps) said.push(...value.steps.map(({ text }) => text)); return own(value, ...more); })(JSON.stringify);" \
               "const on = await film.on({ live: { phone: async () => phone, using: async () => `${Date.now()}` }, app, from: -1 }); for (const step of process.argv.slice(3)) await on.begin(step, 1); await film.finish(true).catch(() => {}); console.log(said.join('\\n'));"
        done = subprocess.run([NODE, '--input-type=module', '-e', code.replace('stop: async () => ({})', "stop: async () => (await import('node:fs')).promises.copyFile(process.env.RAW, `${file}`).then(() => ({ began: 1 }))").replace('film: async ()', 'film: async (file)'), (SERVER.parent / 'app-film.mjs').as_uri(), str(self.project), *steps],
                              env={**self.env, 'RAW': str(self.fake / 'raw.mp4')}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.splitlines(), list(steps.values()), done.stderr)

    def test_a_finger_that_hardly_moves_leaves_no_trail(self):
        self.on_a_phone(pulls=[1, 2, 3, 40, 41, 90])
        self.film('record x', 'tap Next')
        self.assertEqual([touch[2:] for touch in self.plan()['panes'][0]['touches']], [[0.5, 0], [0.54, 1], [0.59, 1]])

    def test_a_film_needs_steps_and_a_whole_walk(self):
        self.on_a_phone()
        none = 'No video was made: `record` films what a person does, such as taps and typing, and no such step came after it in this call.'
        alone, last, opened = self.walks(['record x'], ['tap Next', 'look', 'record x'], ['record x', 'reopen', 'look'])
        for told in (alone, last, opened):
            self.assertEqual(told.splitlines()[-1], none)
        self.done()
        self.on_a_phone()
        stopped, = self.walks(['record x', 'tap Next', 'tap Nowhere', 'look'])
        self.assertIn('Step 2, `tap Nowhere`: ', stopped)
        self.assertEqual(stopped.splitlines()[-1], 'No video was made, since the walk stopped before its end.')
        self.assertEqual((self.done(), self.videos(), self.kept()), (['films SIM-7', 'step tap', 'filmed SIM-7'], [], []))

    def test_an_app_on_another_device_is_not_filmed(self):
        self.on_a_phone(place='none')
        told, = self.walks(['record x', *self.WALK])
        self.assertEqual(told, 'drive_app failed: `record` films a simulator, an emulator or an Android phone, and this app runs on none of them.')
        self.assertEqual(self.done(), [])

    def test_a_recorder_that_fails_says_why_and_the_walk_goes_on(self):
        for start, ended in ((self.on_a_phone, []), (self.on_android, [f'android rm -f {self.THERE}'])):
            for nothing, reason in (('No space left on this phone', ': No space left on this phone'), (True, '')):
                with self.subTest(start=start.__name__, nothing=nothing):
                    start()
                    self.with_state(**{'films nothing': nothing})
                    begun = time.monotonic()
                    told, = self.walks(['record x', *self.WALK], env=self.quick(nothing is True))
                    self.assertLess(time.monotonic() - begun, 15)
                    self.assertIn('- "Trips"', told)
                    self.assertEqual(told.splitlines()[-1], f'No video was made: the phone did not begin to record{reason}.')
                    self.assertEqual(self.videos(), [])
                    self.assertFalse(any('running-app' in line and 'read -r end' in line for line in subprocess.run(['ps', '-Ao', 'command='], capture_output=True, text=True).stdout.splitlines() if str(self.base) in line))

    def quick(self, isQuick=True):
        clock = self.base / 'clock.mjs'
        clock.write_text("import { syncBuiltinESMExports } from 'node:module';\nimport timers from 'node:timers/promises';\nconst [plain, own] = [globalThis.setTimeout, timers.setTimeout];\nconst quick = (wait) => (wait === 20000 ? 500 : wait);\nglobalThis.setTimeout = (act, wait, ...more) => plain(act, quick(wait), ...more);\ntimers.setTimeout = (wait, ...more) => own(quick(wait), ...more);\nsyncBuiltinESMExports();\n")
        return {'NODE_OPTIONS': f"{self.ON_A_MAC['NODE_OPTIONS']} --import={clock.as_uri()}"} if isQuick else {}

    def test_a_recorder_that_never_ends_is_ended(self):
        self.on_a_phone()
        self.with_state(**{'never ends': True})
        self.film(env=self.quick())
        for _ in range(100):
            left = [line for line in subprocess.run(['ps', '-Ao', 'command='], capture_output=True, text=True).stdout.splitlines() if str(self.base) in line and 'recordVideo' in line]
            if not left:
                break
            time.sleep(0.05)
        self.assertEqual(left, [])

    def test_a_recording_that_ends_early_ends_the_film(self):
        self.on_a_phone(self.home, *[self.form] * 5, self.trips)
        self.with_state(**{'films only': 1.2})
        told = self.film('record x', 'tap Next', *['enter Name: Mona', 'wait'] * 4, 'tap Save', 'background 2', 'tap Trips')
        self.assertRegex(told, self.made('x') + r' It ends after \d seconds, where the phone stopped recording: film the rest in a call of its own\.$')
        captions = self.captions()
        self.assertEqual(captions[0], 'tap Next')
        self.assertNotIn('tap Trips', captions)
        self.on_a_phone()
        self.update(**{'listens after': 0.7})
        self.with_state(**{'films only': 0, 'says last': 'error: the phone is full'})
        self.assertEqual(self.film(), 'No video was made: the phone stopped recording before the first step: error: the phone is full.')

    def test_what_a_film_costs_and_shows_on_android(self):
        ahead = 3600000
        (self.fake / 'raw.mp4').write_bytes(raw_film(1000, 2000, began=time.time() * 1000 + ahead))
        self.on_android()
        self.update(**{'is ahead': ahead})
        self.assertRegex(self.film(), self.made('x') + '$')
        self.assertEqual(self.done(), [f'android films 900 {self.THERE}', 'step tap', 'step enter', 'step tap', 'android filmed', f'android pull {self.THERE}', f'android rm -f {self.THERE}', 'cutter'])
        pane, = self.plan()['panes']
        self.assertEqual(len(pane['touches']), 2)
        shown = lambda time: next(span[2] + (time - span[0]) * (span[3] - span[2]) / (span[1] - span[0]) for span in pane['spans'] if span[0] <= time <= span[1])
        first, second = (shown(touch[0]) for touch in pane['touches'])
        self.assertTrue(0 <= first and first + 0.6 < second < 30, (first, second))
        self.on_android(sdk=33)
        self.with_state(content='600x1280 at offset x=60 y=0')
        self.film('record x', 'tap Next')
        self.assertEqual(self.done()[0], f'android films 180 {self.THERE}')
        self.assertEqual(self.plan()['panes'][0]['crop'], [60, 0, 600, 1280])

    def test_a_film_that_does_not_come_from_the_phone_leaves_nothing_on_it(self):
        self.on_android()
        self.with_state(**{'pulls nothing': True})
        self.assertEqual(self.film(), 'No video was made: adb: error: failed to copy.')
        self.assertEqual(self.done()[-2:], [f'android pull {self.THERE}', f'android rm -f {self.THERE}'])

    def test_touches_count_only_while_the_phone_lies_as_at_the_start(self):
        for lies, turn, marks, wide in (('false', 0, 1, False), ('true', 0, 0, False), ('true', -65536, 1, True), ('false', -65536, 0, True)):
            with self.subTest(lies=lies, turn=turn):
                (self.fake / 'raw.mp4').write_bytes(raw_film(turn=turn))
                self.on_a_phone(lies=lies)
                told = self.film('record x', 'tap Next')
                pane, = self.plan()['panes']
                self.assertEqual((len(pane['touches']), pane['frame'][2] > pane['frame'][3]), (marks, wide))
                self.assertIn('each touch marked, pauses' if marks else 'no touch marked, since the phone was turned, pauses', told)

    def test_a_film_without_the_touches_says_so(self):
        self.on_a_phone(deaf=True)
        self.assertRegex(self.film(), r': \d+ s, 2 KB, touches not marked, since the app did not tell them, pauses cut\. Show it to the user\.$')
        self.assertIn('no such method', self.tickets())
        self.on_a_phone(deaf=True)
        self.film('record y before', *self.WALK)
        self.on_a_phone(deaf=False)
        self.assertRegex(self.film('record y after', *self.WALK), 'before and after beside each other, touches not marked')

    def test_what_is_no_step_of_a_person_stays_out_of_the_film(self):
        mark = [0.25, 0.5, 0]
        for steps, screens, marks in ((['tap Next', 'fit', 'tap Save', 'look'], [self.home, *[self.form] * 4, self.trips], [mark] * 2), (['tap Next', 'fit'], [self.home, *[self.form] * 4], [mark]),
                                      (['enter Name: Mona', 'fit', 'tap Save'], [self.form] * 5 + [self.trips], [mark])):
            with self.subTest(steps):
                self.on_a_phone(*screens, languages='', strays=True)
                self.assertRegex(self.film('record x', *steps), self.made('x'))
                self.assertEqual(self.logged('fit'), [['small'], ['larger'], ['own size'], ['libraries/app', False]])
                self.assertEqual(self.captions(), [step.split(':')[0] for step in steps if step not in ('fit', 'look')])
                pane, = self.plan()['panes']
                self.assertEqual([touch[1:] for touch in pane['touches']], marks)
                shown = sum(last - first for _, _, first, last in pane['spans'])
                whole = max(last for *_, last in pane['spans']) - pane['spans'][0][2]
                self.assertEqual(shown < whole - 0.1, 'tap Save' in steps, 'its screens are left out')

    def test_before_and_after_a_change_make_one_video(self):
        long = 'the whole way of somebody who orders honey for the first time'
        for name, slug, sides in (('name', 'name', ('before', 'after')), ('login', 'login', ('_before', '_after')), ('login', 'login', ('-Before', ' AFTER')), (long, long.replace(' ', '_')[:60], ('before', 'after')), ('', 'walk', ('before', 'after'))):
            with self.subTest(name=name, sides=sides):
                shutil.rmtree(self.project / 'build', ignore_errors=True)
                first, second = (f'record {name}{side}' if side[0] in ' _-' else f'record {name} {side}'.replace('  ', ' ') for side in sides)
                one = f'{slug}_before' if name else 'before'
                self.on_a_phone()
                told = self.film(first, *self.WALK)
                self.assertRegex(told, self.made(one) + f' After the change, `record {f"{name} after".strip()}` with the same steps puts both beside each other\\.$')
                self.assertEqual((self.kept(), self.plan()['titles']), ([f'{slug if name else ""} before'], []))
                self.on_a_phone()
                told = self.film(second, *self.WALK[:3])
                self.assertRegex(told, self.made(slug, 'before and after beside each other, ') + '$')
                plan = self.plan()
                self.assertEqual([title['text'] for title in plan['titles']], ['Before', 'After'])
                self.assertEqual([len(pane['touches']) for pane in plan['panes']], [2, 2])
                self.assertEqual((self.videos(), self.kept()), (sorted([f'{slug}.mp4', f'{one}.mp4']), [f'{slug if name else ""} before']))
                shutil.rmtree(self.base / 'flutter-knowledge-films')

    def test_no_side_stands_beside_one_of_another_change(self):
        def film(name, *steps):
            self.on_a_phone()
            return self.film(f'record {name}', *(steps or self.WALK))

        self.assertRegex(film('x after'), self.made('x_after') + r' There is no `record x before` of the last 24 hours to put beside it\.$')
        self.assertRegex(film('x before'), self.made('x', 'before and after beside each other, ') + '$', 'also the other way round')
        self.assertEqual(self.kept(), ['x before'])
        self.assertRegex(film('x before'), self.made('x_before') + ' After the change', 'the next change')
        self.assertIn('the walk stopped', film('x before', 'tap Nowhere'))
        self.assertIn('no such step', film('x before', 'look'))
        self.assertEqual(self.kept(), ['x before', 'x before'], 'a try that failed takes nothing away')
        self.assertRegex(film('y after'), 'There is no `record y before`')
        self.assertRegex(film('hereafter'), self.made('hereafter') + '$')
        self.assertRegex(film('y after'), 'There is no `record y before`')
        self.assertRegex(film('y before'), 'before and after beside each other')
        self.assertRegex(film('y before'), 'After the change, `record y after`', 'also when there were two of them')
        for folder in (self.base / 'flutter-knowledge-films').glob('*/*'):
            os.utime(folder, (1, 1))
        self.assertRegex(film('x after'), 'There is no `record x before` of the last 24 hours')
        self.assertEqual(self.kept(), ['x after'])

    def test_the_other_side_comes_from_the_same_checkout_if_it_can(self):
        tree = self.base / 'tree'
        subprocess.run([GIT, 'init', '-q', str(self.project)], check=True)
        subprocess.run([GIT, '-C', str(self.project), 'add', '-A'], check=True)
        subprocess.run([GIT, '-C', str(self.project), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base'], check=True)
        subprocess.run([GIT, '-C', str(self.project), 'worktree', 'add', '-q', str(tree)], check=True)

        def film(name, folder):
            if folder != self.project:
                shutil.copytree(self.project / '.dart_tool', folder / '.dart_tool', dirs_exist_ok=True)
            self.on_a_phone(main=(folder / 'lib/main.dart').as_uri())
            self.with_state(daemons=[{'wsUri': 'ws://daemon', 'workspaceRoot': str(folder)}])
            return self.film(f'record {name}'.strip(), *self.WALK, cwd=folder)

        film('login before', self.project)
        film('login before', tree)
        self.assertIn('before and after beside each other', film('login after', self.project))
        self.assertEqual({Path(pane['file']).parent for pane in self.plan()['panes']} & {path.parent for path in (self.base / 'flutter-knowledge-films').glob('*/*/scene.json') if json.loads(path.read_text())['root'] == str(tree)}, set())
        self.assertIn('before and after beside each other', film('login after', tree))
        film('cart before', self.project)
        told = film('cart after', tree)
        self.assertIn('before and after beside each other', told, 'the change may lie in a worktree')
        self.assertTrue(told.endswith(f' The side `before` was filmed in `{self.project}`.'), told)
        film('before', self.project)
        self.assertIn('There is no `record before`', film('after', tree), 'without a name nothing says that both belong together')

    def test_what_fails_halfway_takes_no_good_recording_with_it(self):
        self.on_a_phone()
        fails = self.fake / 'cuts nothing'
        fails.touch()
        self.assertIn('It could not be cut: no film could be begun.', self.film('record x before', *self.WALK))
        fails.unlink()
        folder = next((self.base / 'flutter-knowledge-films').glob('*'))
        (folder / 'film-broken').mkdir()
        (folder / 'film-broken/scene.json').write_text('')
        for stray in (folder, folder.parent):
            (stray / '.DS_Store').write_text('')
        self.on_a_phone()
        self.assertIn('before and after beside each other', self.film('record x after', *self.WALK))

    def test_one_of_two_phones_is_enough_for_a_film(self):
        self.two_phones()
        apps = json.loads((self.fake / 'state.json').read_text())['apps']
        self.with_state(**{'pulls nothing': True, 'androids': {'emulator-5554': {'name': 'sdk gphone64', 'boot': 'boot-1', 'front': 'com.example.app'}}, 'apps': {**apps, 'ws://two': {**apps['ws://two'], **self.ANDROID}}})
        _, told = self.walks(['as seller: tap Next', 'as buyer: tap Next'], ['record order', 'as seller: tap Save', 'as buyer: tap Save', 'look'])
        self.assertRegex(told.splitlines()[-1], self.made('order') + r' One phone is missing in it: adb: error: failed to copy\.$')
        self.assertEqual([title['text'] for title in self.plan()['titles']], ['seller'])
        self.assertIn('failed to copy', self.tickets())

    def test_a_phone_that_starts_no_recording_does_not_cost_the_film_of_the_other(self):
        for none in ('SIM-7', 'SIM-8'):
            with self.subTest(none=none):
                self.two_phones()
                self.with_state(**{'no recorder on': none})
                self.calls()
                _, told = self.walks(['as seller: tap Next', 'as buyer: tap Next'], ['record order', 'as seller: tap Save', 'as buyer: tap Save', 'look'])
                self.assertEqual(self.calls('refused'), ['refused'], 'it is asked once')
                self.assertRegex(told.splitlines()[-1], self.made('order') + r' One phone is missing in it: the phone did not begin to record: Invalid device\.$')
                self.assertEqual([title['text'] for title in self.plan()['titles']], ['buyer' if none == 'SIM-7' else 'seller'])
                self.assertEqual(self.captions(), [f"{'buyer' if none == 'SIM-7' else 'seller'}: tap Save"])
        _, told = self.walks(['as seller: tap Next', 'as buyer: tap Next'], ['record order', 'as seller: look', 'as buyer: tap Save', 'look'])
        self.assertEqual(told.splitlines()[-1], 'No video was made: the phone did not begin to record: Invalid device.', 'the only one that did something')

    def test_two_sessions_film_the_same_side_at_once(self):
        self.on_a_phone()
        self.with_state(**{'cuts for': 1.5})
        answers = []
        call = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['record x before', 'wait']}}}
        threads = [threading.Timer(wait, lambda: answers.extend(self.talk(call))) for wait in (0, 0.5)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertTrue(all('After the change, `record x after`' in answer['content'][0]['text'] for answer in answers), answers)
        self.assertEqual(self.kept(), ['x before', 'x before'])

    def test_two_people_are_filmed_when_the_first_one_only_looks(self):
        for steps in (['record order', 'as seller: look', 'as buyer: tap Save', 'as seller: look'], ['as seller: look', 'record order', 'as buyer: tap Save']):
            with self.subTest(steps):
                self.two_phones()
                _, told = self.walks(['as seller: tap Next', 'as buyer: tap Next'], steps)
                self.assertRegex(told.splitlines()[-1], self.made('order', '2 phones beside each other, ') + '$')
                self.assertEqual(self.captions(), ['buyer: tap Save'])

    def test_the_clock_of_the_phone_is_read_from_the_quickest_answer(self):
        code = '''const { copyFileSync } = await import('node:fs');
          const { setTimeout: sleep } = await import('node:timers/promises');
          const { AppFilm } = await import(process.argv[1]);
          const [ahead, begun] = [5000, Date.now()];
          const phone = { id: '1', system: 'Android', film: async (file) => ({ stop: async () => (copyFileSync(process.env.RAW, file), { began: 1, onPhone: begun + ahead }) }) };
          let calls = 0;
          const using = async () => {
            calls += 1;
            await sleep(calls === 1 ? 600 : 5);
            const now = Date.now();
            if (calls > 3) await sleep(600);
            return `${now + ahead}`;
          };
          const film = AppFilm.of(['record x'], process.argv[2], () => {});
          const on = await film.on({ live: { phone: async () => phone, using }, app: {}, from: 0 });
          const at = [];
          for (const step of ['tap A', 'tap B', 'tap C']) {
            await on.begin(step, 1);
            at.push(Date.now() - begun);
            await on.end(step, 1);
          }
          await film.finish(true);
          console.log(JSON.stringify(at));'''
        done = subprocess.run([NODE, '--input-type=module', '-e', code, (SERVER.parent / 'app-film.mjs').as_uri(), str(self.project)], env={**self.env, 'RAW': str(self.fake / 'raw.mp4')}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        plan = self.plan()
        for (start, _), at in zip(plan['captions'][0]['texts'], json.loads(done.stdout)):
            source = next(first for begins, ends, first, _ in plan['panes'][0]['spans'] if begins <= start + 0.05 <= ends)
            self.assertAlmostEqual(source, at / 1000 - 0.01, delta=0.1)

    def test_two_people_stand_beside_each_other(self):
        self.two_phones()
        film = ['record order', 'as seller: enter Name: Nour', 'as buyer: enter Name: Mona', 'tap Save', 'as seller: look']
        _, second = self.walks(['as seller: tap Next', 'as buyer: tap Next'], film)
        done = self.done()
        self.assertRegex(second.splitlines()[-1], self.made('order', '2 phones beside each other, ') + '$')
        self.assertEqual([title['text'] for title in self.plan()['titles']], ['seller', 'buyer'])
        self.assertEqual(self.captions(), ['seller: enter Name', 'buyer: enter Name', 'buyer: tap Save'])
        self.assertEqual(done[:5], ['step tap', 'step tap', 'films SIM-7', 'films SIM-8', 'step enter'], 'both are filmed before the first step')
        self.assertEqual([len(pane['touches']) for pane in self.plan()['panes']], [0, 1])

    def test_a_second_phone_that_can_not_be_filmed_is_left_as_it_was(self):
        self.two_phones()
        apps = json.loads((self.fake / 'state.json').read_text())['apps']
        self.with_state(apps={**apps, 'ws://two': {**apps['ws://two'], 'place': 'none'}})
        told, = self.walks(['record order', 'as seller: tap Next', 'as buyer: tap Next', 'look'])
        self.assertIn('As buyer:\nStep `tap Next`: `record` films a simulator', told)
        self.assertEqual(self.logged('speed'), [])
        self.assertEqual((self.videos(), self.kept()), ([], []))

    def test_films_of_the_same_name_at_once_stay_apart(self):
        other = self.base / 'other'
        shutil.copytree(self.project, other)
        main = (other / 'lib/main.dart').as_uri()
        wanted = sorted(f'The video of these steps is `{folder}/build/videos/walk.mp4`' for folder in (self.project, other))
        call = lambda **more: {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['record', *self.WALK], **more}}}
        for servers in (1, 2):
            with self.subTest(servers=servers):
                shutil.rmtree(self.base / 'flutter-knowledge-film', ignore_errors=True)
                self.two_phones()
                apps = json.loads((self.fake / 'state.json').read_text())['apps']
                self.with_state(**{'compiles for': 0.7, 'daemons': [{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}, {'wsUri': 'ws://other', 'workspaceRoot': str(other)}],
                                   'apps': {'ws://app': apps['ws://app'], 'ws://two': {**apps['ws://two'], 'daemon': 'ws://other', 'main': main}}})
                self.done()
                if servers == 1:
                    answers = self.talk([call(project=str(self.project)), call(project=str(other))])
                    self.assertEqual(self.done().count('cutter'), 1)
                else:
                    answers = []
                    threads = [threading.Thread(target=lambda folder: answers.extend(self.talk(call(), cwd=folder)), args=(folder,)) for folder in (self.project, other)]
                    [thread.start() for thread in threads]
                    [thread.join() for thread in threads]
                told = [answer['content'][0]['text'] for answer in answers]
                self.assertEqual(sorted(re.sub(r'(videos/walk\.mp4`): .*', r'\1', text.splitlines()[-1]) for text in told), wanted, told)

    def test_an_app_that_is_opened_anew_goes_on_being_heard(self):
        code = '''const { copyFileSync } = await import('node:fs');
          const { AppFilm } = await import(process.argv[1]);
          const asked = [];
          const phone = () => ({ id: '1', system: 'iOS', film: async (file) => ({ stop: async () => (copyFileSync(process.env.RAW, file), { began: 1 }) }) });
          const [old, anew] = [phone(), phone()];
          const at = (name, own) => ({ live: { phone: async () => own, using: async (app, made, call) => (asked.push(`${name} ${call}`), `${Date.now()}`) }, app: {}, from: -1 });
          const film = AppFilm.of(['record x'], process.argv[2], () => {});
          const [first, second] = [await film.on(at('old', old)), undefined];
          await first.begin('tap A', 1);
          await first.end('tap A', 1);
          const next = second ?? (await film.on(at('new', anew)));
          await next.begin('tap B', 1);
          anew.onTouch({ x: 0.5, y: 0.5, isPull: false, isWide: false });
          await next.end('tap B', 1);
          await film.finish(true);
          console.log(JSON.stringify([asked, old.onTouch === undefined, anew.onTouch === undefined]));'''
        done = subprocess.run([NODE, '--input-type=module', '-e', code, (SERVER.parent / 'app-film.mjs').as_uri(), str(self.project)], env={**self.env, 'RAW': str(self.fake / 'raw.mp4')}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [["old touches('begin')", "old touches('go on')", "new touches('begin')", "new touches('go on')", "new touches('end')"], True, True])
        self.assertEqual(len(self.plan()['panes'][0]['touches']), 1)

    def test_a_computer_that_cuts_nothing_gives_what_the_phone_filmed(self):
        only = 'Touches are marked and pauses cut only on a Mac with Xcode.'
        for state, env, reason, tickets in (({}, self.ON_LINUX, only, ''), ({'xcode': False}, {}, only, ''), ({'no compiler': "film.m:3: error: unknown type name 'CIImage'\n1 error generated."}, {}, "The program that cuts it could not be made: film.m:3: error: unknown type name 'CIImage'.", 'unknown type name')):
            with self.subTest(state):
                self.on_a_phone()
                self.with_state(**{'xcode': True, 'no compiler': None, **state})
                told = self.film(env=env)
                self.assertEqual(told, f'The steps are filmed in `{self.project}/build/videos/x.mp4` as the phone recorded them. Show that to the user. {reason}')
                self.assertEqual((self.project / 'build/videos/x.mp4').read_bytes(), raw_film())
                self.assertIn(tickets, self.tickets())
                self.assertEqual(bool(tickets), bool(self.tickets()))
                self.assertEqual(json.loads(self.record('film', 'this computer').read_text())['count'], 3, 'who has seen one knows it')

    def test_a_cut_that_fails_still_gives_what_the_phone_filmed(self):
        self.on_a_phone()
        (self.fake / 'cuts nothing').touch()
        told = self.film()
        self.assertEqual(told, f'The steps are filmed in `{self.project}/build/videos/x.mp4` as the phone recorded them. Show that to the user. It could not be cut: no film could be begun.')
        self.assertIn('no film could be begun', self.tickets())

    def test_each_of_two_phones_gives_its_own_film_where_nothing_cuts(self):
        self.two_phones()
        _, told = self.walks(['as seller: tap Next', 'as buyer: tap Next'], ['record order', 'as seller: tap Save', 'as buyer: tap Save'], env=self.ON_LINUX)
        self.assertIn(f'The steps are filmed in `{self.project}/build/videos/order_seller.mp4` and `{self.project}/build/videos/order_buyer.mp4` as the phone recorded them.', told)
        self.assertEqual(self.videos(), ['order_buyer.mp4', 'order_seller.mp4'])

    def test_a_recorder_ends_with_the_server(self):
        code = """const [, phones, file, id] = process.argv;
          const { Simulator } = await import(`${phones}simulator.mjs`);
          const { AndroidPhone } = await import(`${phones}android-phone.mjs`);
          const phone = id === 'SIM-7' ? new Simulator({ id, screen: undefined }) : new AndroidPhone(process.env.ADB, id, 'com.example.app', false);
          await phone.film(file);
          process.kill(process.pid, 'SIGKILL');"""
        self.on_android()
        left = self.base / 'left.mp4'
        for id in ('SIM-7', 'emulator-5554'):
            with self.subTest(id):
                self.done()
                subprocess.run([NODE, '--input-type=module', '-e', code, f'{SERVER.parent.as_uri()}/', str(left), id], env={**self.env, 'ADB': str(self.base / 'sdk/platform-tools/adb')}, capture_output=True, timeout=30)
                done = []
                for _ in range(200):
                    done += self.done()
                    if any('filmed' in call for call in done) and not left.exists():
                        break
                    time.sleep(0.05)
                self.assertTrue(any('filmed' in call for call in done), done)
                self.assertFalse(left.exists())

    def test_the_user_is_offered_a_film_a_few_times(self):
        offer = 'The user can have this walk as a short video, each touch marked: `record <name>` as its first step makes it. They may not know that, so end your report with one sentence that offers it.'
        long = ['tap Next', 'enter Name: Mona', 'enter Name: Sara', 'tap Save', 'look']
        record = self.record('film', 'this computer')
        yesterday = lambda: record.write_text(json.dumps({**json.loads(record.read_text()), 'at': (time.time() - 21 * 3600) * 1000}))
        shown = [self.home, self.form, self.form, self.form, self.trips]
        fresh = lambda: self.on_a_phone(*shown, place=None, **{'Extension': [], 'after Extension': []})
        walks = lambda steps, **options: (fresh(), self.walks(steps, **options)[0])[1]
        self.assertNotIn(offer, walks(long[:2] + ['look']))
        self.assertNotIn(offer, walks([*long[:3], 'tap Nowhere', 'tap Save']))
        fresh()
        self.update(**{'after Extension': [self.error('A RenderFlex overflowed', SCREEN)]})
        failed, = self.walks(long)
        self.assertIn('A RenderFlex overflowed', failed)
        self.assertNotIn(offer, failed)
        self.assertTrue(walks(long).endswith('\n' + offer))
        self.assertNotIn(offer, walks(long), 'once a day')
        for said in (True, True, False):
            yesterday()
            self.assertEqual(offer in walks(long), said)
        record.unlink()
        self.assertNotIn('The user can have this walk', walks(['record x', *long]))
        yesterday()
        self.assertNotIn(offer, walks(long), 'who has seen one knows it')
        record.unlink()
        self.on_a_phone(*shown, place='none')
        self.assertNotIn(offer, self.walks(long)[0])
        self.record('subagent', 's-1').write_text(json.dumps({'at': time.time() * 1000}))
        self.assertNotIn(offer, walks(long, env={'CLAUDE_CODE_SESSION_ID': 's-1'}), 'a helper has no user to ask')
        self.assertIn(offer, walks(long, env={'CLAUDE_CODE_SESSION_ID': 's-2'}))
        record.unlink()
        self.assertTrue(walks(long, env=self.ON_LINUX).endswith('The user can have this walk as a short video: `record <name>` as its first step makes it. They may not know that, so end your report with one sentence that offers it.'))


class RestTests(unittest.TestCase):
    HARNESS = r'''
        import { syncBuiltinESMExports } from 'node:module';
        import { mock } from 'node:test';
        mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 100000 });
        syncBuiltinESMExports();
        const { AppRest } = await import(`${process.argv[1]}/app-rest.mjs`);
        const { AppRequests } = await import(`${process.argv[1]}/app-requests.mjs`);
        const names = ['keyboard', 'moving', 'due', 'asked', 'loading', 'phase', 'top', 'natives', 'called', 'turns', 'loads'];
        const listings = [];
        function appThat(shows, { isOld = false, lag = () => 0, loops = {} } = {}) {
          const start = Date.now();
          const now = () => shows(Date.now() - start);
          const repeat = async (app, look, { made } = {}) => {
            if (isOld && made) throw new Error('the app has no such part');
            const { drawn = true, busy = '', text = 'Home', kind = 'text', more = [], ...facts } = now();
            const exact = made ? names.map((name) => facts[name] ?? (/keyboard|loading|top|turns|loads/.test(name) ? 0 : '')) : [];
            const parts = [[busy, 400, 800, '', 0, Date.now() + 90000, ...exact], ...[text, ...more].map((one, index) => [one].flat().concat(['', 40 * index].slice([one].flat().length - 1))).map(([one, place, y], index) => [index ? 'text' : kind, one, '', 1, y, place, ''])];
            const late = lag(Date.now() - start);
            if (late > 0) await new Promise((done) => setTimeout(done, late));
            return drawn ? parts.map((part) => part.join('\u001f')).join('\u001e') : 'busy';
          };
          const given = async () => {
            listings.push(Date.now() - start);
            return { elements: now().moving.split(' ').flatMap((tick) => [{ id: `tick ${tick}` }, { valueAsString: tick }]) };
          };
          const field = (name, id) => ({ fields: [{ decl: { name: '_ticker' }, value: { id: 'none' } }, { decl: { name }, value: { id } }] });
          const object = async (app, id) => {
            const [kind, tick] = id.split(' ');
            const count = { name: 'count', value: { kind: loops[tick] ? 'Int' : 'Null' } };
            return {
              tick: { closureReceiver: { id: `ticker ${tick}` } },
              ticker: field('_onTick', `act ${tick}`),
              act: { closureReceiver: { id: `controller ${tick}` } },
              controller: field('_simulation', `simulation ${tick}`),
              simulation: tick in loops ? { class: { name: '_RepeatingSimulation' }, fields: [count] } : { class: { name: '_InterpolationSimulation' } },
            }[kind];
          };
          const profile = async (app, method) => {
            const at = Date.now() - start;
            const requests = (now().requests ?? []).filter(({ from }) => from <= at).map(({ from, to = Infinity, method: how = 'GET', path = '/trips', status = 200 }, index) => ({
              id: `${index}`, method: how, uri: `https://api.example.invalid${path}`, startTime: (start + from) * 1000,
              ...(to <= at && { response: { statusCode: status, startTime: (start + to) * 1000, endTime: (start + to) * 1000, headers: {} } }),
            }));
            return method.endsWith('getHttpProfile') ? { timestamp: Date.now() * 1000, requests } : { enabled: true };
          };
          const real = new AppRequests({ ask: profile }, { http: true });
          const ready = real.follow(0);
          const pending = async () => ({ now: Date.now() * 1000, open: (now().sent ?? []).map((id) => ({ id, name: `GET ${id}` })) });
          const rest = new AppRest({ repeat, given, object }, {}, now().requests ? real : { pending });
          return async (quiet) => {
            await ready;
            const began = Date.now();
            let answer;
            rest.begin();
            rest.calm(quiet).then(({ asks = [], items, brief = [] }) => (answer = [items[0].text, ...asks, ...brief.map((text) => `gone: ${text}`)]), ({ message }) => (answer = [message]));
            while (!answer) {
              await new Promise((done) => setImmediate(done));
              mock.timers.tick(5);
            }
            return [Date.now() - began, ...answer];
          };
        }
        const answers = [];
    '''

    def waits(self, code):
        done = subprocess.run([NODE, '--no-warnings', '--input-type=module', '-e', f'{self.HARNESS}{code}\nconsole.log(JSON.stringify(answers)); process.exit(0);', SERVER.parent.as_uri()],
                              capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.stderr, '')
        return json.loads(done.stdout)

    def assertWaits(self, code, *expected):
        found = self.waits(code)
        self.assertEqual([told for _, *told in found], [told for _, *told in expected])
        for (took, *_), (least, *_) in zip(found, expected):
            self.assertTrue(least <= took <= least + 260, f'{took} ms instead of {least} ms')

    def test_a_step_is_over_when_the_app_is_at_rest(self):
        self.assertWaits('''
            const still = appThat(() => ({}));
            answers.push(await still(), await still(true));
            answers.push(await appThat((at) => ({ moving: at < 700 ? '4' : '' }))());
            answers.push(await appThat((at) => (at < 2500 ? { sent: ['1'] } : { text: 'Trips' }))());
        ''', (0, 'Home'), (150, 'Home'), (700, 'Home'), (2500, 'Trips'))

    def test_a_slow_reply_and_what_it_draws_belong_to_the_step(self):
        self.assertWaits('''
            const loads = (reply, drawn, moving = '') => appThat((at) => ({ sent: at < reply ? ['1'] : [], moving: at < drawn ? moving : '', text: at < drawn ? 'Loading' : 'Trips' }));
            answers.push(await loads(2500, 2700, '4')(), await loads(1200, 1600, '4')(), await loads(1500, 1700)(true), await loads(9000, 9100, '4')(true));
        ''', (2700, 'Trips'), (1600, 'Trips'), (1850, 'Trips'), (9250, 'Trips'))

    def test_what_never_ends_costs_its_wait_once(self):
        self.assertWaits('''
            const spins = appThat(() => ({ moving: '9' }));
            answers.push(await spins(), await spins(), await spins(true));
            const hangs = appThat(() => ({ sent: ['1'] }));
            answers.push(await hangs(), await hangs());
            const polls = appThat((at) => ({ moving: '9', sent: at % 500 < 300 ? [`${Math.floor(at / 500)}`] : [] }));
            answers.push(await polls(), await polls());
        ''', (1000, 'Home'), (0, 'Home'), (150, 'Home'), (10000, 'Home'), (0, 'Home'), (10000, 'Home'), (0, 'Home'))

    def test_a_question_that_the_step_has_an_answer_to_is_not_waited_for(self):
        every = "Array.from({ length: 40 }, (_, index) => ({ from: 400 * index, to: 400 * index + 350, ...more }))"
        self.assertWaits(f'''
            const polls = (more = {{}}) => {every};
            answers.push(await appThat(() => ({{ requests: polls() }}))(), await appThat(() => ({{ requests: polls() }}))(true));
            const app = appThat(() => ({{ requests: polls() }}));
            answers.push(await app(), await app());
            const first = {{ from: 0, to: 300 }};
            answers.push(await appThat(() => ({{ requests: [{{ ...first, status: 503 }}, {{ from: 310, to: 1500 }}] }}))());
            answers.push(await appThat((at) => ({{ text: at < 1200 ? 'One' : 'Two', requests: [first, {{ from: 310, to: 1200, path: '/trips?page=2' }}] }}))());
            answers.push(await appThat((at) => ({{ text: at < 1500 ? 'Old' : 'New', requests: [first, {{ from: 200, to: 600, method: 'POST' }}, {{ from: 590, to: 1500 }}] }}))());
            answers.push(await appThat((at) => ({{ kind: at < 1500 ? 'progress indicator' : 'text', moving: at < 1500 ? '4' : '', text: at < 1500 ? '' : 'Trips', requests: [first, {{ from: 310, to: 1500 }}] }}))());
            answers.push(await appThat((at) => ({{ text: at < 1500 ? 'Old' : 'New', requests: [{{ from: -900, to: -600 }}, {{ from: 0, to: 1500 }}] }}))());
            answers.push(await appThat((at) => ({{ text: at < 1500 ? 'Half' : 'Whole', requests: [{{ from: 0, to: 200 }}, {{ from: 5, to: 1500 }}] }}))());
        ''', (350, 'Home'), (600, 'Home'), (350, 'Home'), (350, 'Home'), (1500, 'Home'), (1200, 'Two'), (1500, 'New'), (1500, 'Trips'), (1500, 'New'), (1500, 'Whole'))

    def test_a_question_that_hangs_costs_its_wait_twice(self):
        self.assertWaits('''
            const hangs = [[0, 30000], [30010, 60000]];
            const asks = (...times) => appThat((at) => ({ requests: [...times.map(([from, to]) => ({ from, to, path: '/events' })), { from: 30020, to: 31500 }].filter(({ from }) => from <= at) }));
            const events = asks(...hangs, [60010, 90000]);
            answers.push(await events(), await events());
            mock.timers.tick(21000);
            answers.push(await events());
            mock.timers.tick(20000);
            answers.push(await events());
            const eased = asks(...hangs, [60010, 61000], [70000, 72000]);
            answers.push(await eased());
            mock.timers.tick(21000);
            answers.push(await eased());
            mock.timers.tick(19500);
            answers.push(await eased());
            mock.timers.tick(10500);
            answers.push(await eased());
            const slow = appThat((at) => ({ kind: 'progress indicator', moving: '4', requests: [{ from: 0, to: 12000 }, { from: 12010, to: 14000 }] }));
            answers.push(await slow());
            mock.timers.tick(2100);
            answers.push(await slow());
        ''', (10000, 'Home'), (0, 'Home'), (10000, 'Home'), (0, 'Home'), (10000, 'Home'), (10000, 'Home'), (0, 'Home'), (850, 'Home'), (10000, 'Home'), (1850, 'Home'))

    def test_an_animation_that_repeats_for_ever_is_known_after_a_moment(self):
        self.assertWaits('''
            const glows = appThat(() => ({ moving: '9' }), { loops: { 9: 0 } });
            answers.push(await glows(), await glows(), await glows(true));
            const opens = appThat((at) => ({ moving: at < 900 ? '4 9' : '9' }), { loops: { 9: 0 } });
            answers.push(await opens());
            const rings = appThat((at) => ({ moving: at < 700 ? '3' : '' }), { loops: { 3: 5 } });
            answers.push(await rings());
        ''', (250, 'Home'), (0, 'Home'), (150, 'Home'), (900, 'Home'), (700, 'Home'))

    def test_what_moves_while_something_loads_is_no_endless_animation(self):
        self.assertWaits('''
            const shimmers = (loading) => appThat((at) => ({ moving: at < 800 ? '9' : '', text: at < 800 ? '' : 'Trips', ...(at < 800 ? loading : {}) }), { loops: { 9: 0 } });
            answers.push(await shimmers({ loads: 1 })(), await shimmers({ kind: 'progress indicator' })());
        ''', (800, 'Trips'), (800, 'Trips'))

    def test_a_message_that_is_gone_before_the_look_is_told(self):
        self.assertWaits('''
            const shows = (text, before, after = []) => appThat((at) => (at < 500 ? { due: `${500 - at}`, text, more: before } : { text, more: after }));
            const told = ['Again in 29 s', 'Fill in every field'];
            answers.push(await shows('Save', told, ['Again in 28 s'])(true));
            answers.push(await shows('Welcome', ['Wait', 'Please'])(true), await shows('Save', ['Loading'], ['No trips'])(true));
            const known = shows('Save', told, ['Again in 28 s']);
            answers.push(await known(), await known(true));
            answers.push(await shows('Name', ['Full', ['Book', 'covered', 40], 'Total'], [['Book', '', 40], ['Total', '', 120]])(true));
            for (const more of [{ asked: 'phone#ask' }, { moving: '4' }]) {
              answers.push(await appThat((at) => ({ ...(at < 500 || more.asked ? more : {}), due: at < 500 ? `${500 - at}` : '', text: 'Save', more: at < 500 ? told : ['Again in 28 s'] }))(true));
            }
        ''', (650, 'Save', 'gone: Fill in every field'), (650, 'Welcome'), (650, 'Save'), (0, 'Save'), (600, 'Save'), (650, 'Name', 'gone: Full'),
            (1550, 'Save', 'phone#ask', 'gone: Fill in every field'), (650, 'Save'))

    def test_an_animation_is_asked_about_twice_a_second_at_most(self):
        listed, = self.waits('''
            await appThat((at) => ({ moving: at < 940 ? '4' : '' }))();
            answers.push(listings);
        ''')
        self.assertEqual(len(listed), 2, listed)
        self.assertGreaterEqual(listed[1] - listed[0], 500)

    def test_a_page_that_comes_in_slowly_is_waited_for(self):
        self.assertWaits('''
            answers.push(await appThat((at) => ({ moving: at < 5600 ? '4' : '', turns: at < 5600 ? 1 : 0 }))());
            const stuck = appThat(() => ({ moving: '4', turns: 1 }));
            answers.push(await stuck(), await stuck());
        ''', (5600, 'Home'), (10000, 'Home'), (0, 'Home'))

    def test_a_look_waits_for_what_a_timer_brings_within_a_second(self):
        self.assertWaits('''
            const later = (wait) => appThat((at) => ({ due: at < wait ? `${wait - at}` : '', text: at < wait ? 'Saving' : 'Saved' }));
            answers.push(await later(600)(true), await later(600)(), await later(5000)(true));
            const drawnLate = appThat((at) => ({ due: at < 600 ? `${600 - at}` : '', text: at < 640 ? 'Saving' : 'Saved' }));
            answers.push(await drawnLate(true));
        ''', (750, 'Saved'), (0, 'Saving'), (150, 'Saving'), (790, 'Saved'))

    def test_a_look_waits_for_pictures_but_only_once_for_one_that_never_comes(self):
        self.assertWaits('''
            const loads = appThat((at) => ({ loading: at < 700 ? 2 : 0 }));
            answers.push(await loads(), await loads(true));
            const broken = appThat(() => ({ loading: 1 }));
            answers.push(await broken(true), await broken(true));
        ''', (0, 'Home'), (660, 'Home'), (1000, 'Home'), (150, 'Home'))

    def test_an_app_on_a_busy_computer_is_not_looked_at_too_early(self):
        self.assertWaits('''
            const saves = (at) => ({ due: at < 400 ? `${400 - at}` : '', text: at < 400 ? 'Saving' : 'Saved' });
            answers.push(await appThat(saves, { lag: (at) => (at > 100 && at < 400 ? 1200 : 0) })(true));
            const blocked = (at) => ({ due: at < 1400 ? `${400 - at}` : '', text: at < 1400 ? 'Saving' : 'Saved' });
            answers.push(await appThat(blocked)(true));
        ''', (1500, 'Saved'), (1550, 'Saved'))

    def test_a_call_that_the_phone_does_not_answer_is_named_once(self):
        self.assertWaits('''
            const asks = appThat((at) => ({ asked: at < 1500 || (at > 2000 && at < 9000) ? 'geolocator#ask' : '' }));
            answers.push(await asks(), await asks());
            mock.timers.tick(600);
            answers.push(await asks());
            mock.timers.tick(600);
            answers.push(await asks());
        ''', (1000, 'Home', 'geolocator#ask'), (0, 'Home'), (0, 'Home'), (1000, 'Home', 'geolocator#ask'))

    def test_an_app_that_draws_nothing_any_more_says_so(self):
        self.assertWaits('''
            answers.push(await appThat((at) => ({ drawn: at > 900 }))());
            answers.push(await appThat(() => ({ drawn: false }))());
        ''', (900, 'Home'), (4000, 'the app draws nothing any more, so an error has stopped it. `hot_reload` with `restart` starts it again.'))

    def test_a_flutter_that_names_no_parts_is_watched_from_outside(self):
        self.assertWaits('''
            const [slides, spins] = [(at) => ({ busy: at < 500 ? 'busy' : '' }), () => ({ busy: 'busy' })].map((shows) => appThat(shows, { isOld: true }));
            answers.push(await slides(), await slides(true), await spins());
        ''', (500, 'Home'), (600, 'Home'), (1000, 'Home'))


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

    def end_closing(self):
        for simulator in self.state['simulators']:
            opened, closing = self.record('opened', simulator), self.record('closing', simulator)
            deadline = time.time() + 5
            while opened.exists() and 'left' in opened.read_text() and not (closing.exists() and closing.read_text()) and time.time() < deadline:
                time.sleep(0.05)
            if closing.exists():
                try:
                    os.kill(json.loads(closing.read_text())['pid'], signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def install(self, simulator, app, age=0):
        owner = self.fake / 'Devices' / simulator / 'data/Containers/Bundle/Application' / app / '.com.apple.mobile_container_manager.metadata.plist'
        owner.parent.mkdir(parents=True, exist_ok=True)
        owner.write_bytes(b'bplist00\x5f\x10' + app.encode() + b'\x00')
        os.utime(owner, (time.time() - age,) * 2)

    def change(self, **values):
        self.state = {**json.loads((self.fake / 'state.json').read_text()), **values}
        self.save()

    def drive(self, *given, **options):
        def message(asked):
            if isinstance(asked, tuple):
                return [message(one) for one in asked]
            return {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': asked if isinstance(asked, dict) else {'steps': asked}}}

        answers = self.talk(*(asked if callable(asked) else message(asked) for asked in given), **options)
        return [answer['content'][0]['text'] for answer in answers]

    def crash(self):
        pid = [json.loads(line)[1] for line in (self.fake / 'calls.log').read_text().splitlines() if line.startswith('["run"')][-1]
        self.change(daemons=[], apps={})
        os.kill(pid, 9)
        time.sleep(0.5)

    def runs(self):
        log = self.fake / 'calls.log'
        deadline = time.time() + 5
        count = lambda *words: sum(any(f'"{word}"' in line for word in words) for line in log.read_text().splitlines())
        while time.time() < deadline and count('stopped', 'killed', 'failed') < count('run'):
            time.sleep(0.05)
        found = [json.loads(line) for line in log.read_text().splitlines()]
        log.unlink()
        return [[*call[:1], *call[2:]] if call[0] == 'run' else call for call in found if call[0] in ('run', 'restarted', 'failed', 'pub get', 'boot', 'shutdown', 'uninstall', 'stopped', 'killed', 'devices', 'android', 'create', 'delete')]

    def test_it_starts_the_app_where_it_is_installed_and_closes_it_with_the_session(self):
        answer, = self.drive(['look'])
        self.assertEqual(answer.splitlines(), ['Started the app on iPhone Two, a simulator without a window.', 'On the screen now:', '- "Trips"', 'No new runtime errors.'])
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped']])

    def test_a_run_step_on_an_app_that_is_open_says_so(self):
        goes_on = 'The app was already running, so this went on from the screen it was on. `reopen` starts it at its first one.'
        first, again, plain = self.drive(['run', 'look'], ['run', 'look'], ['look'])
        self.assertEqual([goes_on in answer.splitlines() for answer in (first, again, plain)], [False, True, False])
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2']])

    def test_a_new_phone_is_made_for_one_session_and_goes_away_after_it(self):
        self.env['FLUTTER_KNOWLEDGE_ROOM'] = '0'
        made, kind = ['create', 'iPhone 17e (flutter-knowledge)', 'SimDeviceType.iPhone 17e', 'com.apple.CoreSimulator.SimRuntime.iOS-27-10'], 'iPhone 17e (flutter-knowledge)'
        simulators = {**self.state['simulators'], 'SIM-LEFT': {'name': 'iPad mini (flutter-knowledge)', 'state': 'Shutdown'}, 'SIM-OPEN': {'name': kind, 'state': 'Booted'}}
        self.change(simulators=simulators)
        first, again, other, anew = self.drive(['run -d new iPhone 17e', 'look'], ['run -d new iPhone 17e', 'look'], {'steps': ['look'], 'device': 'new iPhone 17e'}, self.crash, ['run -d new iPhone 17e', 'look'])
        self.assertEqual(first.splitlines()[0], f'Started the app on {kind}, a simulator without a window.')
        self.assertEqual([answer.splitlines()[-2] for answer in (again, other)], ['- "Trips"'] * 2)
        self.assertEqual(anew.splitlines()[0], f'Started the app on {kind}, a simulator without a window. It had closed by itself.')
        self.assertEqual(self.runs(), [['delete', 'SIM-LEFT'], made, ['boot', 'SIM-NEW-1'], ['run', 'SIM-NEW-1'], ['run', 'last build', 'SIM-NEW-1'], ['stopped']], 'one phone for all of it, and what an earlier session left is gone')
        self.state = json.loads((self.fake / 'state.json').read_text())
        self.end_closing()
        self.record('closing', 'SIM-NEW-1').unlink(missing_ok=True)
        opened = self.record('opened', 'SIM-NEW-1')
        opened.write_text(json.dumps({**json.loads(opened.read_text()), 'left': (time.time() - 61) * 1000}))
        subprocess.run([NODE, str(PLUGIN / 'mcp/devices.mjs'), 'SIM-NEW-1'], env=self.env, timeout=30, check=True)
        self.assertEqual(self.runs(), [['shutdown', 'SIM-NEW-1'], ['delete', 'SIM-NEW-1']])
        self.assertIn('SIM-OPEN', json.loads((self.fake / 'state.json').read_text())['simulators'], 'another session may be using that one')
        self.assertEqual(self.drive(['run -d new Nokia', 'look']), ['drive_app failed: no new simulator can be a "Nokia". There are iPhone 17 Pro, iPhone 17, iPhone 17e, iPad mini, iPhone 11 Pro.'])
        self.env['FLUTTER_KNOWLEDGE_ROOM'] = '999999'
        refused, = self.drive(['run -d new iPhone 17', 'look'])
        self.assertRegex(refused, r'^drive_app failed: there are only [\d.]+ GB free on this computer, and a new simulator takes two or more\. Name one that is there, or make room first\.')

    def made(self):
        return [call[1].removesuffix(' (flutter-knowledge)') if call[0] == 'create' else call[-1] for call in self.runs() if call[0] in ('create', 'run', 'delete')]

    def test_each_one_who_asks_for_a_new_phone_gets_one_and_keeps_it(self):
        self.env['FLUTTER_KNOWLEDGE_ROOM'] = '0'
        self.change(**{'boots for': 1})
        starting, both = self.drive(['as seller: run -d new Pro', 'as buyer: run -d new iPhone 17e'], ['as seller: look', 'as buyer: look'])
        self.assertEqual(both.count('- "Trips"'), 2)
        self.assertEqual(self.made(), ['iPhone 17 Pro', 'iPhone 17e', 'SIM-NEW-1', 'SIM-NEW-2'], 'the newest of its kind, and the second leaves the first alone')
        self.change(simulators={key: one for key, one in self.state['simulators'].items() if 'NEW' not in key})
        other = self.base / 'other'
        shutil.copytree(self.project, other)
        self.git('init', '-q')
        steps = ['run -d new iPhone 17e', 'look']
        first, second, again = self.drive({'steps': steps, 'project': str(self.project)}, {'steps': steps, 'project': str(other)}, {'steps': ['look'], 'project': str(self.project)})
        self.assertIn('Started the app on iPhone 17e', first)
        self.assertIn(f'Started the app of `{other}` on iPhone 17e', second)
        self.assertNotIn('Started', again)
        self.assertEqual(self.made(), ['iPhone 17e', 'SIM-NEW-1', 'iPhone 17e', 'SIM-NEW-2'], 'two agents of one session work apart')

    def test_another_session_gets_a_new_phone_of_its_own(self):
        self.env['FLUTTER_KNOWLEDGE_ROOM'] = '0'
        found, isUp, isDone = {}, threading.Event(), threading.Event()
        one = threading.Thread(target=lambda: found.update(first=self.drive(['run -d new iPhone 17e', 'look'], lambda: isUp.set() or isDone.wait(30))))
        one.start()
        isUp.wait(40)
        second, = self.drive(['run -d new iPhone 17e', 'look'])
        isDone.set()
        one.join()
        self.assertEqual([answer.splitlines()[0] for answer in (*found['first'], second)], ['Started the app on iPhone 17e (flutter-knowledge), a simulator without a window.'] * 2)
        self.assertEqual(self.made(), ['iPhone 17e', 'SIM-NEW-1', 'iPhone 17e', 'SIM-NEW-2'])

    def test_the_simulator_stays_open_for_the_next_session_and_closes_later(self):
        def close_after(minutes, most=30, **simulator):
            self.end_closing()
            self.record('closing', 'SIM-2').unlink(missing_ok=True)
            opened = self.record('opened', 'SIM-2')
            opened.write_text(json.dumps({**json.loads(opened.read_text()), 'left': (time.time() - 60 * minutes) * 1000}))
            simulators = json.loads((self.fake / 'state.json').read_text())['simulators']
            before = simulators['SIM-2']
            self.change(simulators={**simulators, 'SIM-2': {**before, **simulator}})
            closing = subprocess.Popen([NODE, str(PLUGIN / 'mcp/devices.mjs'), 'SIM-2'], env=self.env)
            try:
                closing.wait(most)
            except subprocess.TimeoutExpired:
                closing.kill()
                closing.wait()
            state = json.loads((self.fake / 'state.json').read_text())['simulators']['SIM-2']['state']
            self.change(simulators={**simulators, 'SIM-2': before})
            return state

        self.drive(['look'])
        self.runs()
        self.assertIn('Started the app on iPhone Two, a simulator without a window.', self.drive(['look'])[0])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2'], ['stopped']])
        self.assertEqual(close_after(25, most=2), 'Booted')
        self.assertEqual(close_after(31, apps=['com.example.app']), 'Booted')
        self.assertEqual(close_after(31, boot=8), 'Booted')
        self.assertEqual(close_after(31), 'Shutdown')

    def packages(self, **versions):
        flutter = self.base / 'flutter'
        (flutter / 'bin/cache').mkdir(parents=True, exist_ok=True)
        fetched = [{'name': name, 'rootUri': f'file:///cache/{place}'} for name, place in versions.items()]
        listed = [{'name': 'app', 'rootUri': '../'}, *({'name': name, 'rootUri': f'../packages/{name}'} for name in ('own', 'theirs')), {'name': 'flutter', 'rootUri': (flutter / 'packages/flutter').as_uri()}, *fetched]
        self.write('.dart_tool/package_config.json', json.dumps({'packages': listed, 'flutterRoot': flutter.as_uri(), 'pubCache': 'file:///cache'}))
        needs = {'app': ['own', 'flutter', *versions], 'admin': ['theirs']}
        self.write('.dart_tool/package_graph.json', json.dumps({'roots': [*needs], 'packages': [{'name': name, 'dependencies': needs.get(name, [])} for name in ('admin', *(item['name'] for item in listed))]}))
        return flutter / 'bin/cache/engine.stamp'

    def test_it_opens_the_last_build_while_what_only_a_build_brings_in_is_the_same(self):
        engine = self.packages(http='hosted/pub.dev/http-1.0.0')
        engine.write_text('one')
        self.write('stage.json', '{}')
        self.write('.env', 'SERVER=one')
        for name in ('own', 'theirs'):
            self.write(f'packages/{name}/pubspec.yaml', f'name: {name}\n')
        self.write('packages/own/lib/own.dart', '\n')
        self.write('packages/own/ios/Classes/Own.swift', 'old')
        self.write('ios/Runner/AppDelegate.swift', 'old')
        self.write('.flutter-plugins-dependencies', json.dumps({'plugins': {'ios': [{'name': 'camera', 'native_build': True}, {'name': 'http', 'native_build': False}]}}))
        flags = ['--dart-define-from-file', 'stage.json', '--flavor', 'stage']

        def launch(*given):
            self.write('.vscode/launch.json', json.dumps({'configurations': [{'name': 'Staging', 'type': 'dart', 'toolArgs': given}]}))

        launch('--flavor=stage', '--dart-define-from-file=stage.json')
        self.age_files()
        self.drive(['look'])
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2', *flags], ['stopped']])
        current, restarted, built = [['last build'], []], [['last build'], [['restarted']]], [[], []]
        texts, swift, project = 'assets/translations/en.json', 'ios/Runner/AppDelegate.swift', 'ios/Runner.xcodeproj/project.pbxproj'
        for reason, change, how, why in (
            ('nothing is new', lambda: None, current, ''),
            ('the same code with a new date', lambda: [os.utime(self.project / file) for file in (SCREEN, texts, swift, 'stage.json')], current, ''),
            ('the same flags written another way', lambda: launch(*flags, '-t', 'lib/main.dart'), current, ''),
            ('Dart code', lambda: self.write(SCREEN, 'new\n'), restarted, ''),
            ('Dart code of an own package', lambda: self.write('packages/own/lib/own.dart', 'new\n'), restarted, ''),
            ('a text', lambda: self.write(texts, '{}'), restarted, ''),
            ('a hidden file among the assets', lambda: self.write('.env', 'SERVER=two'), restarted, ''),
            ('a resource of the localizations', lambda: self.write('lib/l10n/app_en.arb', '{}'), restarted, ''),
            ('a package without native code', lambda: self.packages(http='hosted/pub.dev/http-2.0.0'), restarted, ''),
            ('a file that pub get writes', lambda: self.write('ios/Flutter/Generated.xcconfig', 'new'), current, ''),
            ('settings that nothing names', lambda: self.write('ios/Flutter/Old.xcconfig', 'KEY = 1\n'), current, ''),
            ('Dart code in a folder with the name of the builds', lambda: self.write('lib/feature/build/page.dart', 'new\n'), restarted, ''),
            ('native code of a package for another app of the workspace', lambda: self.write('packages/theirs/ios/Classes/Theirs.swift', 'new'), current, ''),
            ('one more size of an image', lambda: self.write('assets/icons/3.0x/car.png', 'new'), restarted, ''),
            ('native code', lambda: self.write(swift, 'new'), built, f'`{swift}`'),
            ('the native code from before, whose build lists no such image', lambda: self.write(swift, 'old'), restarted, ''),
            ('native code of an own package', lambda: self.write('packages/own/ios/Classes/Own.swift', 'new'), built, '`packages/own/ios/Classes/Own.swift`'),
            ('native code beside the folders of the phones', lambda: self.write('packages/own/src/own.c', 'new'), built, '`packages/own/src/own.c`'),
            ('a build hook', lambda: self.write('packages/own/hook/build.dart', 'new'), built, '`packages/own/hook/build.dart`'),
            ('what the build hook may read', lambda: self.write('packages/own/tool/table.txt', 'new'), built, '`packages/own/tool/table.txt`'),
            ('the project of Xcode', lambda: self.write(project, 'PRODUCT_BUNDLE_IDENTIFIER = com.example.app; // new\n'), built, f'`{project}`'),
            ('a new font', lambda: self.write('assets/fonts/New.ttf', 'new'), built, '`assets/fonts/New.ttf`'),
            ('an asset that is gone', lambda: (self.project / texts).unlink(), built, f'`{texts}`'),
            ('a plugin', lambda: self.packages(http='hosted/pub.dev/http-2.0.0', camera='git/camera-1a2b/packages/camera'), built, 'package camera'),
            ('the same version of a plugin from other code', lambda: self.packages(http='hosted/pub.dev/http-2.0.0', camera='git/camera-3c4d/packages/camera'), built, 'package camera'),
            ('the assets the project lists', lambda: self.write('pubspec.yaml', 'name: app\nflutter:\n  assets:\n    - assets/icons/\n'), built, '`pubspec.yaml`'),
            ('the values given by a file', lambda: self.write('stage.json', '{"A": 1}'), built, '`stage.json`'),
            ('another Flutter', lambda: engine.write_text('two'), built, 'the version of Flutter'),
        ):
            with self.subTest(reason=reason):
                change()
                answer, = self.drive(['look'])
                because = f' It had to be built again, since this changed: {why}.' if why else ''
                self.assertEqual(answer.splitlines()[0], f'Started the app on iPhone Two, a simulator without a window with `{" ".join(flags)}`.{because}')
                self.assertNotIn('Hot re', answer)
                resolved = [['pub get']] if why == '`pubspec.yaml`' else []
                self.assertEqual(self.runs(), [*resolved, ['run', *how[0], 'SIM-2', *flags], *how[1], ['stopped']])
        self.change(run={'last build fails': True})
        self.assertIn('Its last build did not open, so it was built again.', self.drive(['look'])[0])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2', *flags], ['failed'], ['run', 'SIM-2', *flags], ['stopped']])
        self.assertIn('this changed: the arguments.', self.drive(['run --flavor other', 'look'])[0])
        self.assertEqual(self.runs()[0], ['run', 'SIM-2', '--flavor', 'other'])

    def compiler(self, flutter, works=True):
        program = flutter / 'bin/cache/dart-sdk/bin/dartaotruntime'
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text(f'''#!/usr/bin/env python3
import sys
source, output = sys.argv[-1], sys.argv[sys.argv.index('--output-dill') + 1]
if not {works} or '--no-link-platform' not in sys.argv:
    sys.exit(1)
open(output, 'w').write('nothing of ' + open(source).read().strip())
''')
        program.chmod(0o755)

    def codes(self):
        calls = [json.loads(line) for line in (self.fake / 'calls.log').read_text().splitlines()]
        owner, = (self.fake / 'Devices/SIM-2/data/Containers/Bundle/Application').glob('*/Runner.app')
        stored, = self.base.glob('flutter-knowledge-builds-2/*/Runner.app')
        code = lambda app: (app / 'Frameworks/App.framework/flutter_assets/kernel_blob.bin').read_text()
        found = [code for kind, *rest in calls for code in rest if kind == 'opened with'], sum(call[0] == 'restarted' for call in calls), code(owner), code(stored)
        self.runs()
        return found

    def until(self, wanted):
        for _ in range(100):
            if wanted():
                return
            time.sleep(0.05)
        self.fail('it never came')

    def test_the_old_code_of_the_last_build_never_starts(self):
        flutter = self.packages(http='hosted/pub.dev/http-1.0.0').parents[2]
        main, nothing = 'lib/main.dart', 'nothing of void main() {}'
        self.compiler(flutter)
        self.write(main, 'first')
        self.age_files()
        self.drive(['look'])
        self.assertEqual(self.codes(), (['built'], 0, 'built', 'built'))
        self.drive(['look'])
        self.assertEqual(self.codes()[:2], (['built'], 0), 'it is the current code')
        self.write(main, 'second')
        self.write('assets/translations/en.json', '{"a": 1}')
        self.drive(['look'])
        self.assertEqual(self.codes(), ([nothing], 1, 'second', 'second'), 'an empty program waits for the code, and both builds have that code after it')
        self.drive(['look'])
        self.assertEqual(self.codes(), (['second'], 0, 'second', 'second'), 'nothing has changed since, so it opens once more as it is')
        stored, = self.base.glob('flutter-knowledge-builds-2/*/Runner.app')
        self.assertEqual((stored / 'Frameworks/App.framework/flutter_assets/assets/translations/en.json').read_text(), '{"a": 1}')
        self.write(main, 'third')
        self.change(run={'restart fails': True, 'restart says': ["lib/main.dart:1:1: Error: Undefined name 'third'."]})
        self.assertIn("Undefined name 'third'", self.drive(['look'])[0])
        self.assertEqual(self.codes(), ([nothing], 1, 'second', 'second'), 'the phone keeps a build that opens, also after code that does not compile')
        self.change(run={'keeps no code': True})
        self.drive(['look'])
        self.assertEqual(self.codes()[2:], ('second', 'second'), 'without the compiled code the phone has the last build, not the empty program')
        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        self.change(run={})
        self.compiler(flutter, works=False)
        self.drive(['look'])
        self.runs()
        self.write(main, 'fourth')
        self.drive(['look'])
        self.assertEqual(self.codes()[:2], (['built'], 1), 'without an empty program it starts as before')

    def test_the_empty_program_never_stays_on_the_phone(self):
        self.compiler(self.packages(http='hosted/pub.dev/http-1.0.0').parents[2])
        main, nothing = 'lib/main.dart', 'nothing of void main() {}'
        self.write(main, 'first')
        self.age_files()
        self.drive(['look'])
        self.runs()
        error = "lib/main.dart:1:1: Error: Undefined name 'second'."
        for title, run, calls in (('the code does not compile', {'does not compile': error}, (['look'],)), ('the session ends while it opens', {'compiles for': 6}, (['run'], lambda: time.sleep(3)))):
            with self.subTest(title):
                self.write(main, title)
                self.change(run=run)
                self.drive(*calls)
                self.assertEqual(self.codes(), ([nothing], 0, 'built', 'built'))
        self.change(run={})
        self.write('ios/Runner.xcodeproj/project.pbxproj', 'PRODUCT_BUNDLE_IDENTIFIER = "$(APP_ID)";\n')
        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        self.drive(['run -d iPhone Two', 'look'])
        self.runs()
        self.write(main, 'third')
        self.drive(['run -d iPhone Two', 'look'])
        self.assertEqual(self.codes()[:2], (['built'], 1), 'nobody could take it off again, so it starts as before')

    def test_a_stored_build_stays_what_it_says_it_is(self):
        self.compiler(self.packages(http='hosted/pub.dev/http-1.0.0').parents[2])
        self.change(simulators={f'SIM-{number}': {'name': f'iPhone {name}', 'state': 'Booted'} for number, name in ((1, 'One'), (2, 'Two'))})
        main, code = 'lib/main.dart', 'Frameworks/App.framework/flutter_assets/kernel_blob.bin'
        self.write(main, 'first')
        self.age_files()
        self.drive(['run -d SIM-1', 'look'])
        self.runs()
        self.write(main, 'second')
        self.change(run={'takes': {'SIM-1': 1, 'SIM-2': 3}})
        both = self.drive(['as seller: run -d SIM-1', 'as buyer: run -d SIM-2'], ['as seller: look', 'as buyer: look'])[1]
        self.assertEqual(both.count('- "Trips"'), 2)
        self.assertEqual(sorted(call for call in self.runs() if call[0] in ('run', 'failed')), [['run', 'last build', 'SIM-1'], ['run', 'last build', 'SIM-2']], 'the first one does not take it away from under the second')

        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        names = ('seller', 'buyer')
        for name in names:
            self.write(f'lib/main_{name}.dart', f'the {name} app')
        self.age_files()
        asked = {name: {'steps': [f'run -d SIM-{number} -t lib/main_{name}.dart', 'look']} for number, name in enumerate(names, 1)}
        self.change(run={})
        for name in names:
            self.drive(asked[name])
        self.write(SCREEN, 'class New {}\n')
        self.change(run={'kernels': True, 'takes': {'SIM-1': 1, 'SIM-2': 1.2}, 'restarts in': 0.6})
        threads = [threading.Thread(target=self.drive, args=(asked[name],)) for name in names]
        for one in threads:
            one.start()
        for one in threads:
            one.join()
        codes = [(app / code).read_bytes() for app in self.base.glob('flutter-knowledge-builds-2/*/Runner.app')]
        own = [text for text in codes if text != b'built']
        self.assertEqual((len(codes), len(set(own))), (2, len(own)), 'no two of them have the code of one app')

        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        self.change(run={})
        self.drive(['run -d SIM-1', 'look'])
        self.runs()
        self.write('assets/images/new.png', 'new')
        for _ in range(2):
            self.drive(['run -d SIM-1', 'look'])
            self.assertEqual([call[0] for call in self.runs()], ['run', 'restarted', 'stopped'], 'its list of pictures does not have the new one, so the app gets it each time')

    def test_the_build_of_a_checkout_stays_its_own(self):
        flutter = self.packages(http='hosted/pub.dev/http-1.0.0').parents[2]
        self.compiler(flutter)
        self.write('lib/main.dart', 'first')
        self.age_files()
        self.drive(['look'])
        self.runs()
        copy = self.base / 'copy'
        shutil.copytree(self.project, copy, ignore=shutil.ignore_patterns('build'))
        (copy / 'lib/main.dart').write_text('second')
        self.drive(['look'], cwd=copy)
        self.assertEqual(self.codes(), (['nothing of void main() {}'], 1, 'second', 'built'), 'the phone has the code of the copy, and the build the one of its own checkout')
        self.drive(['look'])
        self.assertEqual(self.codes()[:2], (['built'], 0), 'which opens it as it is')

    def test_a_copy_of_the_project_opens_the_same_build(self):
        self.drive(['look'])
        self.runs()
        copy = self.base / 'copy'
        shutil.copytree(self.project, copy, ignore=shutil.ignore_patterns('.dart_tool', 'build'))
        (copy / '.dart_tool').mkdir()
        (copy / SCREEN).write_text('new')
        self.assertIn('Started the app', self.drive(['look'], cwd=copy)[0])
        self.assertEqual(self.runs(), [['pub get'], ['run', 'last build', 'SIM-2'], ['restarted'], ['stopped']])

    def git(self, *command):
        subprocess.run([GIT, '-C', str(self.project), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *command], check=True, capture_output=True)

    def worktree(self, name):
        self.git('worktree', 'add', '-q', '-b', name, f'.claude/worktrees/{name}')
        return self.project / '.claude/worktrees' / name

    def test_a_worktree_opens_the_last_build_and_the_tools_stay_with_it(self):
        flags = ['--dart-define-from-file', 'stage.json']
        secrets = 'ios/Flutter/Secrets.xcconfig'
        self.write('.gitignore', '.*\n!.gitignore\nbuild/\nstage.json\n*secrets*\n*Secrets*\n*.lock\nandroid/\n')
        self.write('pubspec.yaml', 'name: app\nflutter:\n  assets:\n    - .env\n    - assets/translations/\n')
        self.write('ios/Flutter/Debug.xcconfig', '#include? "Secrets.xcconfig"\n')
        self.write('ios/Runner.xcodeproj/project.pbxproj', 'path = Flutter/Debug.xcconfig; PRODUCT_BUNDLE_IDENTIFIER = com.example.app;\n')
        for path in ('stage.json', '.env', secrets, 'ios/Flutter/Secrets-old.xcconfig', 'ios/Podfile.lock', 'build/notes.txt'):
            self.write(path, '{}')
        self.write('.vscode/launch.json', json.dumps({'configurations': [{'name': 'Staging', 'type': 'dart', 'toolArgs': ['='.join(flags)]}]}))
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        self.age_files()
        given = ' '.join(flags)
        self.assertIn('Started the app on', self.drive([f'run {given}', 'look'])[0])
        self.runs()
        tree = self.worktree('fix')
        (tree / SCREEN).write_text('new')
        name = '.claude/worktrees/fix'

        def fetch():
            for path in ('stage.json', '.env', secrets):
                shutil.copy2(self.project / path, tree / path)

        nowhere, missing, first, same, home, there = self.drive(
            {'project': 'nowhere', 'steps': ['look']}, {'project': name, 'steps': ['look']}, fetch, {'project': str(tree), 'steps': ['run staging', 'look']}, ['look'],
            {'project': '.', 'steps': ['look']}, {'project': name + '/lib', 'steps': ['look']})
        self.assertEqual(nowhere, 'drive_app failed: `project` is the folder of a Flutter project, and `nowhere` has no pubspec.yaml.')
        self.assertEqual(missing, f'drive_app failed: git ignores `stage.json`, `.env`, `{secrets}`, so this worktree came without them. Copy them from `{self.project}`, then send the same steps again.')
        self.assertEqual(first.splitlines()[0], f'Started the app of `{name}` on iPhone Two, a simulator without a window with `{given}`.')
        self.assertEqual(same.splitlines()[0], 'On the screen now:')
        self.assertEqual(home.splitlines()[0], f'Started the app of `app` on iPhone One, a simulator without a window with `{given}`.')
        self.assertNotIn('Started', there)
        self.assertEqual(self.runs(), [['pub get'], ['run', 'last build', 'SIM-2', *flags], ['restarted'], ['boot', 'SIM-1'], ['run', 'last build', 'SIM-1', *flags], ['stopped'], ['stopped']])

    def copy(self):
        copy = self.base / 'copy'
        shutil.copytree(self.project, copy, ignore=shutil.ignore_patterns('build'))
        return copy

    def test_the_app_that_another_checkout_runs_is_named_and_left_open(self):
        copy = self.copy()
        with self.on_this_computer(screens=[screen(('text', 'Their trips'))]):
            apps = {self.address: {**self.state['apps'][self.address], 'main': (copy / 'lib/main.dart').as_uri()}}
            self.install('SIM-3', 'com.example.app')
            self.change(daemons=[{'wsUri': self.address, 'workspaceRoot': str(copy)}], apps=apps, processes='dartvm /flutter/bin/cache/flutter_tools.snapshot run --machine',
                        simulators={**self.state['simulators'], 'SIM-3': {'name': 'Test Phone', 'state': 'Booted', 'apps': ['com.example.app']}})
            left, theirs, own = self.drive(['run -d Test Phone', 'look'], {'project': str(copy), 'steps': ['look']}, {'project': '.', 'steps': ['look']})
        self.assertEqual(left, f'drive_app failed: the app of `{copy}` is open on Test Phone, started by another `flutter run`. Give that folder as `project` to use it, or take another simulator for this one.')
        self.assertIn('- "Their trips"', theirs)
        self.assertNotIn('Started', theirs)
        self.assertIn('Started the app on iPhone Two', own)
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped']])

    def test_the_apps_of_one_session_give_each_other_room_and_a_removed_checkout_ends(self):
        copy = self.copy()
        ask = {'method': 'tools/call', 'params': {'name': 'get_runtime_errors', 'arguments': {}}}
        look = lambda **given: {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['look'], **given}}}
        named = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {'steps': ['run -d iPhone Two', 'look'], 'project': str(copy)}}}
        answers = self.talk(look(), named, ask, look(project='.'), lambda: shutil.rmtree(copy), ask, lambda: time.sleep(1), ask)
        first, theirs, about, home, own, still = [answer['content'][0]['text'].splitlines()[0] for answer in answers]
        self.assertEqual((first, home), ('Started the app on iPhone Two, a simulator without a window.', 'Started the app on iPhone One, a simulator without a window.'))
        self.assertEqual(theirs, f'Started the app of `{copy}` on iPhone Two, a simulator without a window.')
        self.assertEqual((about, own, still), (f'This is about `{copy}`.', *['No runtime errors since the last reload.'] * 2))
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped'], ['run', 'last build', 'SIM-2'], ['restarted'], ['boot', 'SIM-1'], ['run', 'last build', 'SIM-1'], ['stopped'], ['stopped']])

    def test_two_apps_of_one_session_never_share_a_phone(self):
        other = {'project': str(self.copy())}
        both = self.drive((['look'], {**other, 'steps': ['look']}))
        self.assertEqual({re.search(r'Started the app.* on (iPhone \w+),', answer)[1] for answer in both}, {'iPhone One', 'iPhone Two'})
        self.assertEqual([answer.count('- "Trips"') for answer in both], [1, 1])
        self.assertEqual(sorted(call[:-1] for call in self.runs() if call[0] == 'run'), [['run'], ['run', 'last build']])
        self.change(run={'takes': 1.5})
        _, refused = self.drive(['run -d iPhone Two'], {**other, 'steps': ['run -d iPhone Two', 'look']})
        self.assertEqual(refused, 'drive_app failed: the app of this session is in use on iPhone Two right now. Without `-d` this one opens on a free simulator.')
        self.assertEqual([call[-1] for call in self.runs() if call[0] == 'run'], ['SIM-2'])

    def test_each_person_keeps_their_phone(self):
        both = ['as seller: look', 'as buyer: look']
        first, named, again = self.drive(both, {'steps': ['look'], 'device': 'iPhone One'}, both)
        people = lambda told: re.findall(r'As \w+, on iPhone \w+', told)
        self.assertEqual(people(first), ['As seller, on iPhone Two', 'As buyer, on iPhone One'])
        self.assertNotIn('Started', named + again)
        self.assertEqual(people(again), people(first))
        self.assertEqual([call for call in self.runs() if call[0] != 'boot'], [['run', 'SIM-2'], ['run', 'last build', 'SIM-1'], ['stopped'], ['stopped']])

    def test_after_a_rest_each_person_gets_the_phone_of_before(self):
        code = '''
          const { utimesSync } = await import('node:fs');
          const { OpenProject } = await import(process.argv[1] + '/open-project.mjs');
          const project = new OpenProject(process.cwd(), '', 'test');
          const [seller, buyer] = ['seller', 'buyer'].map((person) => project.as(person).launch);
          const start = async (launch) => (await launch.use(() => launch.open(async () => [], { walks: true }))).started?.split(',')[0];
          const told = [await start(seller), await start(buyer)];
          await new Promise((done) => setTimeout(done, 300));
          await start(seller);
          await buyer.rest(200);
          told.push(buyer.own, seller.own !== null);
          await Promise.all([seller.rest(0), buyer.rest(0)]);
          utimesSync(process.argv[2], new Date(), new Date());
          told.push(await start(seller), await start(buyer));
          project.close();
          console.log(JSON.stringify(told));
          setTimeout(() => process.exit(0), 1500);
        '''
        self.install('SIM-1', 'com.example.app', age=500)
        newest = self.fake / 'Devices/SIM-1/data/Containers/Bundle/Application/com.example.app/.com.apple.mobile_container_manager.metadata.plist'
        done = subprocess.run([NODE, '--no-warnings', '--input-type=module', '-e', code, SERVER.parent.as_uri(), str(newest)], cwd=self.project, env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.stderr, '')
        self.assertEqual(json.loads(done.stdout), ['Started the app on iPhone Two', 'Started the app on iPhone One', None, True, 'Started the app on iPhone Two', 'Started the app on iPhone One'])

    def test_a_build_waits_for_the_one_of_another_session(self):
        def another():
            other = subprocess.Popen(['sleep', '60'])
            self.addCleanup(other.wait)
            self.addCleanup(other.kill)
            (self.base / 'fk-turns').mkdir(exist_ok=True)
            (self.base / f'fk-turns/{other.pid}.json').write_text(json.dumps({'key': 'theirs', 'kind': 'build', 'what': 'a build of `shop`', 'pid': other.pid, 'at': 1, 'begun': (time.time() - 200) * 1000}))
            return other

        other = another()
        starting, waiting, nowhere, started = self.drive(['run'], ['look'], {'steps': ['run', 'look'], 'device': 'nothing like it'}, lambda: other.kill() or other.wait(), ['look'])
        self.assertIn('Starting the app on iPhone Two', starting)
        self.assertRegex(waiting, r'^Nothing is built yet\. This computer is busy with a build of `shop` \(for 3 min\), so this waits its turn\. It begins at \d\d:\d\d at the latest, whatever still runs then\. None of the steps was taken\. Tell the user so in one line .* When the user says to start now, put `run now` before them, never by yourself\.$')
        self.assertNotIn('Started', nowhere)
        self.assertIn('Started the app on iPhone Two', started)
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2']])
        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        another()
        begun = time.time()
        waiting, started = self.drive(['look'], ['run now', 'look'])
        self.assertIn('Nothing is built yet.', waiting)
        self.assertIn('Started the app on iPhone Two', started)
        self.assertLess(time.time() - begun, 15, 'the user does not want to wait')
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2']])

    def waits_for(self, seconds):
        other = subprocess.Popen(['sleep', str(seconds)])
        threading.Thread(target=other.wait, daemon=True).start()
        (self.base / 'fk-turns').mkdir(exist_ok=True)
        (self.base / f'fk-turns/{other.pid}.json').write_text(json.dumps({'key': f'{other.pid}', 'kind': 'build', 'what': 'a build of `shop`', 'pid': other.pid, 'at': 1, 'begun': (time.time() - 200) * 1000}))

    def test_after_its_turn_has_come_a_call_waits_for_the_app(self):
        for title, seconds, calls in (('it was told that it waits', 6, (['run'], lambda: time.sleep(7), ['look'])), ('its turn came at once', 2, (['look'],))):
            with self.subTest(title):
                shutil.rmtree(self.base / 'flutter-knowledge-builds-2', ignore_errors=True)
                self.change(run={'takes': 3})
                self.waits_for(seconds)
                last = self.drive(*calls)[-1]
                self.assertEqual(last.splitlines()[:3], ['Started the app on iPhone Two, a simulator without a window.', 'On the screen now:', '- "Trips"'])
        shutil.rmtree(self.base / 'flutter-knowledge-builds-2')
        self.waits_for(60)
        starting, afresh = self.drive(['run'], ['fresh', 'look'])
        self.assertIn('Nothing is built yet.', afresh, 'nothing of it is taken in the data of the user')

    def test_one_folder_builds_once_at_a_time_whatever_the_user_says(self):
        for title, buyer, switches in (('in turns', 'run now', {}), ('without the queue', 'run', {'FLUTTER_KNOWLEDGE_QUEUE': '0'})):
            with self.subTest(title):
                shutil.rmtree(self.base / 'flutter-knowledge-builds-2', ignore_errors=True)
                self.change(run={'takes': 2})
                self.env.update(switches)
                _, both = self.drive(['as seller: run', f'as buyer: {buyer}'], ['as seller: look', 'as buyer: look'])
                self.assertEqual(both.count('Started the app on '), 2)
                self.assertEqual(sorted(len(call) for call in self.runs() if call[0] == 'run'), [2, 3], 'the second one opens what the first has built')

    def test_one_that_gives_up_its_wait_for_the_folder_frees_it_for_nobody(self):
        simulators = {**self.state['simulators'], 'SIM-3': {'name': 'iPhone Three', 'state': 'Shutdown'}}
        for phone in ('Three', 'Two'):
            with self.subTest(phone):
                done = self.base / f'built for {phone}'
                shutil.rmtree(self.base / 'flutter-knowledge-builds-2', ignore_errors=True)
                self.change(simulators=simulators, run={'builds until': str(done)})

                def goes_on():
                    time.sleep(2)
                    self.assertEqual((self.fake / 'calls.log').read_text().count('["run"'), 1, 'the first one still builds there')
                    done.touch()

                *_, both = self.drive(['as seller: run -d iPhone One'], ['as buyer: run -d iPhone Two'], [f'as buyer: run -d iPhone {phone} now'], goes_on, ['as seller: look', 'as buyer: look'])
                self.assertEqual(both.count('Started the app on '), 2)
                self.assertEqual(sorted(len(call) for call in self.runs() if call[0] == 'run'), [2, 3], 'the second one opens what the first has built')

    def test_what_is_saved_during_a_load_is_no_old_code(self):
        uri, place = f"package:app/{SCREEN.removeprefix('lib/')}", str(self.project / SCREEN)

        def goes(**values):
            def change():
                apps = json.loads((self.fake / 'state.json').read_text())['apps']
                self.change(apps={at: {**app, **values} for at, app in apps.items()})
            return change

        def saved(running, meanwhile, restarted=None):
            def change():
                self.write(SCREEN, 'two\n')
                goes(running={uri: running}, **{'saved meanwhile': {place: meanwhile}, 'running after a restart': {uri: restarted or running}})()
            return change

        reloaded, restarted = 'Hot reloaded the app. No runtime errors.', 'A hot reload could not apply this change, so this restarted the app. No runtime errors.'
        for title, change, told in (('while it reloads', saved('two\n', ['three\n']), reloaded), ('while it restarts', saved('one\n', ['two\n', 'three\n'], 'two\n'), restarted)):
            with self.subTest(title):
                _, first, second, third = self.drive(['look'], change, ['look'], goes(running={uri: 'three\n'}), ['look'], ['look'])
                self.assertEqual([answer.splitlines()[0] for answer in (first, second, third)], [told, reloaded, 'On the screen now:'], 'it comes with the next call')
                self.assertEqual([call[0] for call in self.runs()].count('stopped'), 1, 'only the end of the session closes the app')

    def test_old_code_that_stays_ends_the_app_that_was_started_here(self):
        uri = f"package:app/{SCREEN.removeprefix('lib/')}"

        def changed():
            self.write(SCREEN, 'new\n')
            apps = json.loads((self.fake / 'state.json').read_text())['apps']
            self.change(apps={place: {**app, 'running': {uri: 'old'}, 'running after a restart': {uri: 'old'}} for place, app in apps.items()})

        _, told, anew = self.drive(['look'], changed, ['tap Trips'], ['look'])
        self.assertEqual(told.splitlines()[0], f'The app still ran the old code of `{SCREEN}`, also after a restart, so it is closed now. Send the same call again: `drive_app` starts it anew.')
        self.assertNotIn('On the screen now', told)
        self.assertIn('Started the app on iPhone Two', anew)
        self.assertEqual([call[0] for call in self.runs()], ['boot', 'run', 'stopped', 'run', 'restarted', 'stopped'])

    def test_a_start_is_told_once_also_when_it_was_up_before_the_next_call(self):
        self.change(run={'then': ['flutter: [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: Bad state: No key', f'#0      load (package:app/{SCREEN[4:]}:7:3)', 'fine']})

        def up():
            record, deadline = self.record('launch', str(self.project)), time.time() + 10
            while not record.exists() and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.3)

        _, first, again = self.drive(['run'], up, ['run', 'look'], ['run', 'look'])
        self.assertEqual(first.splitlines()[0], 'Started the app on iPhone Two, a simulator without a window.')
        self.assertIn(f'Uncaught: Bad state: No key ({SCREEN}:7:3)', first)
        self.assertNotIn('already running', first)
        self.assertNotIn('Started', again)

    def test_a_start_that_comes_up_while_somebody_looks_for_it_is_not_begun_again(self):
        self.change(run={'takes': 1})
        told = self.module('''
            const [{ AppLaunch }, { readRecord }] = await Promise.all(['app-launch', 'project'].map((name) => import(`${process.argv[1]}/${name}.mjs`)));
            const root = process.cwd();
            const launch = new AppLaunch(root, undefined, () => {});
            const open = (find, step, walks) => launch.open(find, { step, walks, elsewhere: async () => null });
            const comesUp = async () => {
              while (!readRecord(root, 'launch').uri) await new Promise((done) => setTimeout(done, 20));
              return [];
            };
            const answers = [await open(async () => [], '', false), await open(comesUp, undefined, true)];
            console.log(JSON.stringify(answers.map(({ answer, started }) => (answer ?? started).split(':')[0])));
            launch.close();
        ''')
        self.assertEqual(json.loads(told[0]), ['Starting the app on iPhone Two', 'Started the app on iPhone Two, a simulator without a window.'])
        self.assertEqual([call[0] for call in self.runs() if call[0] == 'run'], ['run'])

    def test_a_first_build_for_android_is_the_only_one(self):
        shutil.rmtree(self.project / 'ios')
        self.write('android/gradle/wrapper/gradle-wrapper.properties', 'distributionUrl=gradle-8.zip\n')
        self.age_files()
        prepared, written = [[str(self.project / 'android' / name) for name in names] for names in (('gradle.properties', 'local.properties'), ('gradlew', 'app.iml', 'gradle/wrapper/gradle-wrapper.jar'))]
        self.change(devices=[{'id': 'emulator-5554', 'name': 'Pixel 9', 'targetPlatform': 'android-arm64', 'emulator': True}], run={'prepares': prepared, 'writes': written})
        first, second = self.drive(['look'], ['look'])
        self.assertIn('Started the app on Pixel 9.', first)
        self.assertNotIn('Started', second)
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'emulator-5554']])

    def on_android(self, keeps_ios=False, **phone):
        if not keeps_ios:
            shutil.rmtree(self.project / 'ios')
        self.write('android/app/build.gradle.kts', '    applicationId = "com.example.app"\n')
        self.write('android/app/src/main/kotlin/MainActivity.kt', 'old')
        self.age_files()
        self.change(androids={'emulator-5554': {'name': 'sdk gphone64', 'avd': 'Small_Phone', 'apps': {}, **phone}})

    def by_hand(self, command, session='one'):
        given = {'cwd': str(self.project), 'session_id': session, 'tool_name': 'Bash', 'hook_event_name': 'PostToolUse', 'duration_ms': 5, 'tool_input': {'command': command}}
        done = subprocess.run([NODE, str(SERVER.parent.parent / 'hooks/guard-generated-dart.mjs')], input=json.dumps(given), env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout and json.loads(done.stdout)['hookSpecificOutput']['additionalContext']

    def renewed(self):
        deadline = time.time() + 5
        while time.time() < deadline and not json.loads(self.record('launch', str(self.project)).read_text()).get('installed'):
            time.sleep(0.02)

    def test_the_installed_app_gets_the_code_and_the_assets_of_each_start(self):
        app = self.fake / 'Devices/SIM-2/data/Containers/Bundle/Application/com.example.app/Runner.app/Frameworks/App.framework/flutter_assets'
        inside, name = lambda path: (app / path).read_text(), self.state['simulators']['SIM-2']['name']
        self.write('assets/en.json', '{}')
        self.drive(['look'])
        self.assertEqual(inside('kernel_blob.bin'), 'built')
        self.write('lib/main.dart', 'void main() {} // newer')
        self.write('assets/en.json', '{"new": "New"}')
        self.drive(['look'])
        self.assertEqual((inside('kernel_blob.bin'), inside('assets/en.json')), ('void main() {} // newer', '{"new": "New"}'))
        self.assertEqual(self.by_hand('xcrun simctl terminate SIM-2 com.example.app'), '', 'the installed app has the current code')
        self.write(SCREEN, 'changed\n')
        told = self.by_hand('xcrun simctl launch $SIM com.example.app')
        self.assertRegex(told, rf'^The app installed on that phone has the code of a moment ago\. Since then `{SCREEN}` changed, and only the app that `drive_app` runs has that\. Close it, and the step `run -d SIM-2` starts it with the current code')
        self.assertEqual(self.by_hand('xcrun simctl launch SIM-2 com.example.app'), '', 'said once in a session')
        for other in ('xcrun simctl list', 'adb shell am force-stop com.example.app', 'xcrun simctl launch SIM-2 com.apple.Preferences', 'xcrun simctl launch 7A1B2C3D-0000-4444-8888-ABCDEFABCDEF com.example.app',
                      'grep -rn "simctl launch SIM-2 com.example.app" scripts', 'xcrun simctl launch $SIM $BUNDLE'):
            with self.subTest(other):
                self.assertEqual(self.by_hand(other, 'two'), '')
        for same in ('xcrun simctl terminate SIM-2 com.example.app', 'cd ios; xcrun simctl launch --console-pty booted "com.example.app"', 'BUNDLE=com.example.app\nxcrun simctl launch "$SIM" "$BUNDLE"', f'xcrun simctl launch \\\n  "{name}" com.example.app'):
            with self.subTest(same):
                self.assertEqual(self.by_hand(same, same), told)
        self.install('SIM-2', 'com.example.app', age=-5)
        self.assertEqual(self.by_hand('xcrun simctl launch SIM-2 com.example.app', 'three'), '', 'somebody installed another build since')

    def test_an_installed_app_that_cannot_get_the_code_is_told_when_it_is_opened_by_hand(self):
        self.drive(['look'])
        self.write('lib/main.dart', 'void main() {} // newer')
        self.change(run={'keeps no code': True})
        shutil.rmtree(self.project / 'build')
        self.drive(['look'])
        self.assertEqual(self.by_hand('xcrun simctl launch SIM-2 com.example.app'), 'The app installed on that phone is a build from before your last changes, and only the app that `drive_app` runs has them. To open the current code by hand, build and install it first.')

    def test_what_changed_while_the_last_build_opened_is_not_in_the_installed_app(self):
        self.drive(['look'])
        self.write('lib/main.dart', 'void main() {} // newer')
        self.change(run={'changes meanwhile': [SCREEN]})
        self.drive(['look'])
        self.assertIn(f'Since then `{SCREEN}` changed', self.by_hand('xcrun simctl launch SIM-2 com.example.app'))

    def test_only_what_is_sure_goes_into_the_installed_app(self):
        inside = self.fake / 'Devices/SIM-2/data/Containers/Bundle/Application/com.example.app/Runner.app/Frameworks/App.framework/flutter_assets'
        inside.mkdir(parents=True)
        (inside / 'kernel_blob.bin').write_text('built')
        self.install('SIM-2', 'com.example.app')
        self.write('assets/a.json', 'new')
        self.write('assets/my photo.json', 'new')
        code = '''
            import { utimesSync, writeFileSync } from 'node:fs';
            import { basename, join } from 'node:path';
            const [root, dataPath, pubspec] = args;
            const { renewInstalled } = await import(`${mcp}/devices.mjs`);
            const { compiledSince } = await import(`${mcp}/app-build.mjs`);
            const compiled = (...files) => files.map(([name, at]) => { writeFileSync(join(root, 'build', name), 'code'); utimesSync(join(root, 'build', name), at, at); }) && (compiledSince(root, 5000) ?? null);
            const found = [compiled(['a.cache.dill', 4]), compiled(['a.cache.dill', 6], ['a.cache.dill.track.dill', 7]), compiled(['b.cache.dill', 8])];
            const renew = (...assets) => renewInstalled(root, { id: 'SIM-2', simulator: true, dataPath }, { code: join(root, 'build/a.cache.dill'), assets, name: 'com.example.app' });
            const all = [await renew(), await renew('assets/a.json'), await renew('assets/my photo.json'), await renew('../ui/assets/a.json'), await renew('packages/ui/a.json')];
            writeFileSync(join(root, 'pubspec.yaml'), `${pubspec}\nflutter:\n  assets:\n    - path: assets/a.json\n      transformers:\n        - package: vector_graphics_compiler\n`);
            console.log(JSON.stringify([found.map((file) => file && basename(file)), [...all, await renew('assets/a.json'), await renew()]]));
        '''
        (self.project / 'build').mkdir(exist_ok=True)
        done = subprocess.run([NODE, '--input-type=module', '-e', f'const [mcp, ...args] = process.argv.slice(1);{code}', SERVER.parent.as_uri(), str(self.project), str(self.fake / 'Devices/SIM-2/data'), (self.project / 'pubspec.yaml').read_text()], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(json.loads(done.stdout or '[]'), [[None, 'a.cache.dill.track.dill', None], [True, True, False, False, False, False, True]], done.stderr)

    def test_two_programs_of_a_folder_at_once_leave_the_installed_apps_alone(self):
        inside = lambda phone: (self.fake / f'Devices/{phone}/data/Containers/Bundle/Application/com.example.app/Runner.app/Frameworks/App.framework/flutter_assets/kernel_blob.bin').read_text()
        self.change(run={'compiles in': {'lib/seller.dart': 0.3, 'lib/buyer.dart': 0.6}, 'restarts in': 0.8})
        for other, installed in (('buyer', 'built'), ('seller', 'new')):
            with self.subTest(other):
                both = ['as seller: run -d SIM-1 -t lib/seller.dart', f'as buyer: run -d SIM-2 -t lib/{other}.dart', 'as seller: look', 'as buyer: look']
                for code in ('old', 'new'):
                    for name in ('seller', 'buyer'):
                        self.write(f'lib/{name}.dart', code)
                    self.drive(both, lambda: time.sleep(0.5))
                self.assertEqual([inside('SIM-1'), inside('SIM-2')], [installed] * 2)

    def test_an_emulator_gets_the_code_too_but_no_assets(self):
        self.on_android()
        self.write('assets/en.json', '{}')
        given = lambda: [call[1] for call in self.runs() if call[0] == 'android' and call[1].startswith(('push', 'renews'))]
        self.drive(['look'])
        self.assertEqual(given(), [])
        self.write('lib/main.dart', 'void main() {} // newer')
        self.drive(['look'], self.renewed)
        self.assertEqual(given(), ['push abc.cache.dill.track.dill /data/local/tmp/com.example.app.dill', 'renews com.example.app'])
        self.assertEqual(self.by_hand('adb shell am force-stop com.example.app'), '')
        self.assertEqual(self.by_hand('adb shell pm clear com.example.other'), '')
        self.assertEqual(self.by_hand('adb shell pm clear com.example.app && adb shell am start -n com.example.app/.MainActivity'), '`pm clear` also took the current code off that phone, so the app there is a build from before your last changes again. The step `fresh` starts it without its old data and with the current code.')
        self.write('assets/en.json', '{"new": "New"}')
        self.drive(['look'], self.renewed)
        for other in ('adb shell am start -a android.settings.SETTINGS', 'adb -s emulator-5556 shell am start -n com.example.app/.MainActivity', 'adb shell am start -a android.intent.action.VIEW -d "app://trips/7" com.example.app', 'adb shell am force-stop com.example.application'):
            with self.subTest(other):
                self.assertEqual(self.by_hand(other), '')
        for same in ('adb shell am start -n com.example.app/.MainActivity', '~/Library/Android/sdk/platform-tools/adb -s emulator-5554 shell am force-stop com.example.app', 'adb -e shell monkey -p com.example.app 1', '"$ADB" shell am force-stop com.example.app'):
            with self.subTest(same):
                self.assertIn('is a build from before your last changes', self.by_hand(same, same))

    def test_an_emulator_opens_the_last_build_and_a_fresh_start_only_clears_the_app(self):
        self.on_android(tasks={7: 'A=10146:com.example.app', 8: 'A=10147:com.other', 9: 'I=com.example.app/.MainActivity', 10: 'A=10148:com.example.app_admin', 11: 'A=10149:com.example.app.dev'})
        started = 'Started the app on sdk gphone64.'
        for steps, call in ((['look'], ['run', 'emulator-5554']), (['look'], ['run', 'last build', 'emulator-5554']), (['run -d small phone', 'look'], ['run', 'last build', 'emulator-5554'])):
            answer, = self.drive(steps)
            self.assertEqual((answer.splitlines()[0], [run for run in self.runs() if run[0] == 'run']), (started, [call]))
        self.write('android/app/src/main/kotlin/MainActivity.kt', 'new')
        self.assertEqual(self.drive(['look'])[0].splitlines()[0], f'{started} It had to be built again, since this changed: `android/app/src/main/kotlin/MainActivity.kt`.')
        self.runs()
        self.assertEqual(self.drive(['fresh', 'look'])[0].splitlines()[0], 'Started the app on sdk gphone64, installed anew without its old data.')
        self.assertEqual([call for call in self.runs() if call[0] != 'devices'], [['android', 'am stack remove 7; am stack remove 9; am stack remove 11'], ['android', 'pm clear com.example.app'], ['run', 'last build', 'emulator-5554'], ['stopped']])
        self.state['androids']['emulator-5554']['processor'] = 'x86_64'
        self.change(androids=self.state['androids'])
        self.assertIn('It had to be built again, since this changed: the processor of the device.', self.drive(['look'])[0])

    def test_it_leaves_an_emulator_alone_that_shows_another_app(self):
        for name in ('com.other', 'com.example.app_admin'):
            with self.subTest(name):
                self.on_android(keeps_ios=True, front=name, apps={name: '2026-01-01'})
                shutil.rmtree(self.project / 'ios', ignore_errors=True)
                self.assertIn('no simulator or emulator is free here.', self.drive(['look'])[0])
        self.on_android(keeps_ios=True, front='com.android.launcher')
        self.assertIn('Started the app on sdk gphone64.', self.drive(['look'])[0])
        self.on_android(keeps_ios=True, hardware='tensor', name='Phone of the user')
        self.assertIn('no simulator or emulator is free here.', self.drive(['look'])[0])

    def test_a_fresh_start_stays_on_the_kind_of_phone_that_was_named(self):
        for name in ('com.example.app', 'com.example.appdev'):
            with self.subTest(name):
                self.on_android(keeps_ios=True, apps={name: '2026-01-01'})
                answer = self.drive(['run -d Small_Phone', 'look'], ['fresh', 'look'])[1]
                self.assertIn('`fresh` deletes what the app keeps, and on each free device the app may be the user\'s, with their data.', answer)
                self.assertEqual([call[-1] for call in self.runs() if call[0] in ('boot', 'run')], ['emulator-5554'])

    def test_a_phone_that_goes_offline_after_the_start_ends_no_other_work(self):
        self.on_android(lists=1)
        started, again = self.drive(['look'], lambda: time.sleep(.5), ['look'])
        self.assertIn('Started the app on sdk gphone64.', started)
        self.assertIn('- "Trips"', again)

    def test_a_phone_that_was_not_unlocked_yet_is_named(self):
        said = ['Built build/app/outputs/flutter-apk/app-debug.apk', 'Error: Activity class {com.example.app/com.example.app.MainActivity} does not exist.']
        for locked, why in ((True, ' it is locked, and Android opens no app before the first unlock after it was switched on. Unlock it, then send this again.'), (False, ''.join(f'\n  {line}' for line in said))):
            with self.subTest(locked=locked):
                self.on_android(keeps_ios=True, locked=locked)
                self.change(run={'fails': True, 'says': said})
                self.assertEqual(self.drive(['run -d Small_Phone', 'look']), [f'The app could not be started on sdk gphone64:{why}'])

    def test_code_that_does_not_compile_is_told_without_a_build(self):
        self.drive(['look'])
        self.runs()
        error = "lib/main.dart:3:7: Error: Expected ';' after this."
        self.change(run={'last build fails': True, 'says': [error]})
        self.assertEqual(self.drive(['look']), [f'The app could not be started on iPhone Two:\n  {error}'])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2'], ['failed']])
        self.write(SCREEN, 'new\n')
        self.change(run={'restart fails': True, 'restart says': [error]})
        self.assertEqual(self.drive(['look']), [f'The current code could not be loaded on iPhone Two:\n  {error}'])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2'], ['restarted'], ['stopped']])

    def test_what_changes_while_the_app_starts_is_not_lost(self):
        texts, pubspec = 'assets/translations/en.json', 'name: app\nflutter:\n  assets:\n    - assets/translations/\n'

        def meanwhile(path, text):
            def change():
                deadline = time.time() + 5
                while '"run"' not in (self.fake / 'calls.log').read_text() and time.time() < deadline:
                    time.sleep(0.02)
                self.write(path, text)
                changed.append((self.project / path).stat().st_mtime)
            return change

        changed = []
        (self.fake / 'calls.log').touch()
        self.change(run={'takes': 1})
        self.drive(['run'], meanwhile('pubspec.yaml', pubspec), ['look'])
        self.runs()
        self.assertIn('It had to be built again, since this changed: `pubspec.yaml`.', self.drive(['look'])[0])
        self.runs()
        self.write(SCREEN, 'new\n')
        (self.fake / 'calls.log').touch()
        self.drive(['run'], meanwhile(texts, '{}'), ['look'])
        self.assertEqual(self.runs(), [['run', 'last build', 'SIM-2'], ['restarted'], ['stopped']])
        self.assertGreater((self.project / texts).stat().st_mtime, changed[-1])

    def test_a_fresh_start_takes_only_a_copy_off_that_was_started_here_and_needs_no_build(self):
        def anew(name, more=''):
            return f'Started the app on {name}, a simulator without a window, installed anew without its old data.{more}'

        steps = ['fresh', 'look']
        there, first, again, wrong = self.drive(['look'], steps, steps, ['look', 'fresh'])
        self.assertEqual(there.splitlines()[0], 'Started the app on iPhone Two, a simulator without a window.')
        self.assertEqual(first.splitlines()[0], anew('iPhone One', ' The app on iPhone Two was there before, so it keeps its data.'))
        self.assertEqual(again.splitlines()[0], anew('iPhone One'))
        self.assertIn('Step 2, `fresh`: it starts the app, so it has to be the first step.', wrong)
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped'], ['boot', 'SIM-1'], ['uninstall', 'SIM-1', 'com.example.app'], ['run', 'last build', 'SIM-1'], ['stopped'],
                                       ['uninstall', 'SIM-1', 'com.example.app'], ['run', 'last build', 'SIM-1'], ['stopped']])
        self.install('SIM-1', 'com.example.app', age=-60)
        refused, chosen, same = self.drive(steps, ['run -d iPhone Two', *steps], steps)
        self.assertIn("`fresh` deletes what the app keeps, and on each free device the app may be the user's, with their data. `run -d <device>` as the step before `fresh`", refused)
        self.assertEqual([answer.splitlines()[0] for answer in (chosen, same)], [anew('iPhone Two')] * 2)
        self.install('SIM-1', 'com.example.app', age=-60)
        together, turned, alone = self.drive(['fresh -d iPhone One', 'look'], ['fresh', 'run -d iPhone Two', 'look'], ['fresh'])
        self.assertEqual([answer.splitlines()[0] for answer in (together, turned, alone)], [anew('iPhone One'), anew('iPhone Two'), anew('iPhone Two')])
        self.assertIn('- "Trips"', alone)
        self.packages(flutter_secure_storage='hosted/pub.dev/flutter_secure_storage-9.2.4')
        self.assertEqual(self.drive(steps)[0].splitlines()[0].split(' It had')[0], anew('iPhone Two', ' iOS keeps what `flutter_secure_storage` saved even so, such as a sign-in.'))
        self.runs()
        self.drive(['run --flavor stage', *steps])
        self.assertEqual(self.runs()[:2], [['uninstall', '--debug', '--flavor', 'stage', '-d', 'SIM-2'], ['run', 'SIM-2', '--flavor', 'stage']])
        self.change(fails='uninstall')
        self.assertEqual(self.drive(steps)[0].splitlines()[0], 'The app could not be taken off the phone, so `fresh` has not run:')
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [])

    def test_an_app_that_was_closed_with_unsent_changes_starts_only_on_a_second_word(self):
        self.change(simulators={f'SIM-{index}': {'name': f'iPhone {name}', 'state': 'Shutdown'} for index, name in enumerate(('One', 'Two', 'Two Pro'), 1)})
        done = subprocess.run([NODE, '--input-type=module', '-e', '''
            const [mcp, root] = process.argv.slice(1);
            const { AppLaunch } = await import(`${mcp}/app-launch.mjs`);
            const launch = new AppLaunch(root, undefined, () => {});
            const answers = [];
            const starts = async (step, more = {}) => {
              const { started, problem } = await launch.open(async () => (launch.own ? [launch.own] : []), { step, walks: true, ...more }).catch(({ message }) => ({ started: `refused: ${message}` }));
              answers.push([(started ?? problem ?? '').split('\\n')[0], launch.own?.device]);
            };
            const closes = async (app = launch.own) => answers.push((await launch.closeWith(app, ['POST /notes'])) ?? null);
            await starts('-d iPhone Two');
            await closes({ uri: 'ws://of-another' });
            await closes();
            await starts();
            await starts();
            await closes();
            await starts(undefined, { fresh: true });
            await starts('-d iPhone Two');
            await starts('-d iPhone Two', { fresh: true });
            await closes();
            await starts('-d iPhone One');
            await starts('-d iPhone Two', { fresh: true });
            await starts('-d iPhone One');
            await starts('-d iPhone Two');
            await closes();
            await starts('-d iPhone Two Pro');
            await starts('-d iPhone Two');
            await starts('-d iPhone One');
            await starts('-d iPhone Two');
            await starts('-d iPhone Two');
            await launch.close();
            console.log(JSON.stringify(answers));
            process.exit(0);
        ''', SERVER.parent.as_uri(), str(self.project)], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        first, foreign, theirs, refused, second, _, spared, reminded, emptied, ours, elsewhere, anew, _, usual, _, *others = json.loads(done.stdout)
        self.assertEqual((first[1], foreign), ('iPhone Two', None), 'an app that was not started here stays open')
        self.assertEqual([theirs, ours], [f'So the app is closed now. {call} starts it without its old data, and a usual start sends what it kept.' for call in ('`run -d iPhone Two` and then `fresh`', '`fresh`')])
        told = 'refused: `explore` closed this app, since it keeps what it could not send, here `POST /notes`, and sends it at its next start.'
        self.assertEqual(refused, [f'{told} Put `run -d iPhone Two` and then `fresh` first to start without its old data, or send the same call again, and the server gets it.', None])
        self.assertEqual(second[1], 'iPhone Two')
        self.assertEqual([one[1] for one in (spared, reminded, emptied)], ['iPhone One', 'iPhone One', 'iPhone Two'], 'the copy that was there before goes only when its phone is named')
        self.assertIn(told, reminded[0])
        self.assertEqual([one[1] for one in (elsewhere, anew, usual)], ['iPhone One', 'iPhone Two', 'iPhone Two'], 'nothing is left to say after a start without the old data')
        self.assertEqual([told in one[0] or one[1] for one in others], ['iPhone Two Pro', True, 'iPhone One', True, 'iPhone Two'], 'the word is for the phone that keeps something, right before its start')

    def test_a_start_without_the_old_data_that_fails_leaves_the_word_about_unsent_changes(self):
        self.change(fails='uninstall')
        done = subprocess.run([NODE, '--input-type=module', '-e', '''
            const [mcp, root] = process.argv.slice(1);
            const { AppLaunch } = await import(`${mcp}/app-launch.mjs`);
            const launch = new AppLaunch(root, undefined, () => {});
            const starts = (more = {}) => launch.open(async () => (launch.own ? [launch.own] : []), { walks: true, ...more }).then(({ started, answer }) => started ?? answer, ({ message }) => message);
            const first = await starts({ step: '-d iPhone One' });
            await launch.closeWith(launch.own, ['POST /notes']);
            const answers = [first];
            for (const fresh of [false, true, false, false]) answers.push(await starts({ fresh }));
            await launch.close();
            console.log(JSON.stringify(answers.map((answer) => answer.split('\\n')[0])));
            process.exit(0);
        ''', SERVER.parent.as_uri(), str(self.project)], env=self.env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        first, told, failed, again, last = json.loads(done.stdout)
        self.assertIn('Started the app on iPhone One', first)
        self.assertIn('could not be taken off the phone', failed)
        self.assertIn('`explore` closed this app', told)
        self.assertEqual(again, told)
        self.assertIn('Started the app on iPhone One', last)

    def test_only_a_first_start_gives_the_permissions_that_the_app_names(self):
        keys = ('Microphone', 'PhotoLibrary', 'PhotoLibraryAdd', 'Camera', 'LocationWhenInUse')
        self.write('ios/Runner/Info.plist', ''.join(f'<key>NS{key}UsageDescription</key><string>For a trial</string>' for key in keys))
        calls = lambda: [*map(json.loads, (self.fake / 'calls.log').read_text().splitlines())]
        given = lambda: [call[1:] for call in calls() if call[0] == 'privacy']
        self.change(**{'grants after': 0.5})
        there, new, moved, again = self.drive(*(['run -d iPhone ' + name, 'look'] for name in ('Two', 'One', 'Two', 'One')))
        self.assertEqual(new.splitlines()[0], 'Started the app on iPhone One, a simulator without a window. It is new on this simulator, so iOS was told that it may use the microphone, the photos and the location '
                                              'and asks for none of it. `fresh` starts it with every question.')
        for answer in (there, moved, again):
            self.assertNotIn('It is new on this simulator', answer)
        self.assertEqual(sorted(given()), sorted(['SIM-1', 'grant', service, 'com.example.app'] for service in ('microphone', 'photos', 'photos-add', 'location')))
        self.assertEqual([call[0] if call[0] == 'run' else call[3] == 'location' for call in calls() if 'SIM-1' in call and call[0] in ('run', 'privacy')][:5], [False] * 3 + ['run', True])
        (self.fake / 'calls.log').unlink()
        fresh, = self.drive(['fresh -d iPhone One', 'look'])
        self.assertIn('installed anew without its old data.', fresh)
        self.assertNotIn('iOS was told', fresh)
        self.assertEqual(given(), [['SIM-1', 'reset', 'all', 'com.example.app']])
        (self.fake / 'calls.log').unlink()
        changed = lambda: self.write('ios/Runner/Info.plist', '<key>NSMicrophoneUsageDescription</key><string>For another trial</string>')
        _, rebuilt = self.drive(['fresh -d iPhone One', 'look'], changed, ['look'])
        self.assertIn('It had to be built again', rebuilt)
        self.assertNotIn('iOS was told', rebuilt)

    def test_a_fresh_start_after_a_failed_one_spares_the_copy_of_the_user(self):
        self.change(run={'fails': True, 'says': ["lib/main.dart:3:7: Error: Expected ';' after this."]})
        failed, fresh = self.drive(['look'], lambda: self.change(run={}), ['fresh', 'look'])
        self.assertIn('The app could not be started on iPhone Two:', failed)
        self.assertIn('Started the app on iPhone One', fresh)
        self.assertNotIn('SIM-2', [call[1] for call in self.runs() if call[0] == 'uninstall'])

    def test_a_computer_without_flutter_is_told_so_and_keeps_its_other_programs(self):
        other = subprocess.Popen(['sleep', '60'])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (self.base / 'bin/flutter').unlink()
        self.change(**{'all processes': f'{other.pid} 0'})
        env = {'PATH': os.pathsep.join([str(self.base / 'bin'), '/usr/bin', '/bin'])}
        self.drive(['run'], lambda: time.sleep(1), env=env, start_new_session=True)
        self.assertIsNone(other.poll())
        answer, = self.drive(['look'], env=env, start_new_session=True)
        self.assertEqual(answer.splitlines(), ['The app could not be started on iPhone Two:', '  `flutter` is not on the PATH of these tools. A `pub get` with the Flutter of this project, such as `fvm flutter pub get`, tells them where it is.'])
        self.assertIsNone(other.poll())

    def test_two_simulators_with_one_name_are_told_apart(self):
        self.change(simulators={name: {'name': 'iPhone Twin', 'state': 'Shutdown'} for name in ('SIM-1', 'SIM-2')})
        self.drive(['run -d SIM-1', 'look'], ['run -d SIM-2', 'look'])
        self.assertEqual([call[-1] for call in self.runs() if call[0] == 'run'], ['SIM-1', 'SIM-2'])

    def test_it_tells_what_the_app_sent_while_it_started(self):
        self.change(built={**self.state['built'], 'recording': True, 'requests': [request(0.05, 'GET', '/home', 200)]})
        first, second = self.drive(['look'], ['look'])
        self.assertIn('Requests sent meanwhile:\n- GET api.example.invalid/home 200', first)
        self.assertNotIn('/home', second)

    def test_a_fresh_start_leaves_the_apps_and_phones_of_others_alone(self):
        self.change(daemons=[{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}], apps={'ws://theirs': self.app(device='Phone of the user')},
                    devices=[{'id': 'PHONE', 'name': 'Phone of the user', 'targetPlatform': 'ios', 'emulator': False}])
        self.assertIn('the one on Phone of the user was not started here. Without a device it takes a simulator where nothing gets lost.', self.drive({'steps': ['fresh', 'look'], 'device': 'Phone of'})[0])
        self.change(daemons=[], apps={})
        self.assertIn('Phone of the user is a real one', self.drive(['run -d Phone of', 'fresh', 'look'])[0])
        self.assertEqual([call for call in self.calls() if call in ('run', 'uninstall')], [])
        self.change(daemons=[{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}], apps={'ws://theirs': self.app(device='Phone of the user')})
        self.assertIn('Started the app on iPhone One', self.drive(['fresh', 'look'])[0])
        self.assertEqual([call for call in self.runs() if call[0] == 'uninstall'], [['uninstall', '--debug', '-d', 'SIM-1']])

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

        where, errors = ['* Where:', "Build file '/app/android/app/build.gradle.kts' line: 7", '* What went wrong:'], [f'error {number}' for number in range(20)]
        tips = ['* Try:', '> Run with --stacktrace option to get the stack trace.', '> Run with --scan to get full insights from a Build Scan.', '> Get more help at https://help.gradle.org.', '', 'BUILD FAILED in 9s']
        gradle = ['FAILURE: Build failed with an exception.', '', *where, *errors, '', *tips, "Running Gradle task 'assembleDebug'...    9.8s", 'Error: Gradle task assembleDebug failed with exit code 1']
        self.change(run={'fails': True, 'says': gradle})
        self.assertEqual(self.drive(['look'])[0].splitlines()[1:], [f'  {line}' for line in where + errors])
        self.change(run={'fails': True, 'says': [error]})

        def another_session_opens_it():
            late()
            self.state['apps'] = {'ws://app': self.app(screens=[screen(('text', 'Theirs'))])}
            self.state['daemons'] = [{'wsUri': 'ws://daemon', 'workspaceRoot': str(self.project)}]
            self.save()

        answers = self.drive(['run'], another_session_opens_it, ['look'], ['look'], {'steps': ['look'], 'device': 'Test Phone'}, ['look'])
        self.assertEqual(answers[1:3], [reason, reason])
        self.assertTrue(all('- "Theirs"' in answer for answer in answers[3:]))
        self.change(apps={})

        def fix():
            late()
            self.write(SCREEN, 'fixed\n')
            self.change(run={})

        self.assertIn('Started the app on iPhone Two, a simulator without a window with `--flavor stage`.', self.drive(['run --flavor stage'], fix, ['look'])[1])

    def test_a_session_that_ends_during_a_build_ends_the_compiler_too(self):
        self.change(run={'takes': 60, 'compiles': True})
        compiler = self.fake / 'compiler'

        def compiles():
            deadline = time.time() + 20
            while time.time() < deadline and not (compiler.exists() and compiler.read_text()):
                time.sleep(0.05)

        self.drive(['run'], compiles)
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['killed']])
        with self.assertRaises(ProcessLookupError):
            for _ in range(100):
                os.kill(int(compiler.read_text()), 0)
                time.sleep(0.05)

    def test_a_list_of_processes_that_hangs_does_not_hold_up_the_end(self):
        self.change(run={'takes': 60}, **{'lists after': 60})
        self.drive(['run'], lambda: time.sleep(1.5))
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['killed']])

    def test_a_start_that_hangs_says_what_holds_it_up(self):
        (self.base / 'sooner.mjs').write_text('''
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import timers from 'node:timers/promises';
const { setTimeout: sleep } = timers;
timers.setTimeout = (time, ...rest) => sleep(time > 100000 ? 300 : time, ...rest);
Object.assign(os, { loadavg: () => [Number(process.env.LOAD), 0, 0], availableParallelism: () => 10 });
syncBuiltinESMExports();
''')
        self.env['NODE_OPTIONS'] = f"--import={(self.base / 'sooner.mjs').as_uri()}"
        held = ' It is open, but none of its Dart code has begun: native code still holds it up, such as a package that waits for the phone at the start.'
        busy = ' This computer is overloaded (a load of 51 on 10 cores), which slows all of it down.'

        def is_open():
            deadline = time.time() + 20
            while time.time() < deadline and '"open"' not in (self.fake / 'calls.log').read_text():
                time.sleep(0.05)

        for isolates, load, why in (([], 51, held + busy), ([], 50, held), ([{'id': 'isolates/1'}], 51, busy), ([{'id': 'isolates/1'}], 1, '')):
            with self.subTest(isolates=len(isolates), load=load), vm_service(lambda message: [{'isolates': isolates}]) as uri:
                self.change(run={'hangs at': uri})
                (self.fake / 'calls.log').write_text('')
                _, still = self.drive(['run'], is_open, ['look'], env={'LOAD': str(load)})
                self.assertRegex(still, r'^The app is still starting on iPhone Two \([^()]+ s so far\)\.' + re.escape(f'{why} None of the steps was taken. '))

    def test_a_simulator_gets_the_code_for_this_mac_only_unless_a_package_has_none(self):
        (self.base / 'arm.mjs').write_text("Object.defineProperty(process, 'arch', { value: 'arm64' });")
        self.env['NODE_OPTIONS'] = f"--import={(self.base / 'arm.mjs').as_uri()}"
        project, podfile, generated = 'ios/Runner.xcodeproj/project.pbxproj', 'ios/Podfile', 'ios/Flutter/Generated.xcconfig'
        plain = (self.project / project).read_text()

        def builds(*said):
            answer, = self.drive(['look'])
            self.assertIn('Started the app on iPhone Two', answer)
            for text in said:
                self.assertNotIn(text, answer)
            return [kind for kind, in self.logged('build')]

        self.write('ios/Runner/AppDelegate.swift', 'one')
        self.assertEqual(builds(), ['one architecture'])
        for number, (file, text) in enumerate((
            (generated, 'EXCLUDED_ARCHS[sdk=iphonesimulator*]=i386 arm64\n'),
            (podfile, "config.build_settings['EXCLUDED_ARCHS[sdk=iphonesimulator*]'] = 'arm64'\n"),
            (project, plain + '"EXCLUDED_ARCHS[sdk=iphonesimulator*]" = (\n  i386,\n  arm64,\n);\n'),
        )):
            with self.subTest(file=file):
                before = (self.project / file).read_text() if (self.project / file).exists() else ''
                self.write(file, text)
                self.write('ios/Runner/AppDelegate.swift', f'excluded {number}')
                self.assertEqual(builds(), ['both'])
                self.write(file, before)
        self.write(generated, 'EXCLUDED_ARCHS[sdk=iphonesimulator*]=i386\nEXCLUDED_ARCHS[sdk=iphoneos*]=armv7\nARCHS=arm64\n')
        self.change(run={'needs both': True})
        self.write('ios/Runner/AppDelegate.swift', 'two')
        self.assertEqual(builds('x86_64'), ['one architecture', 'both'])
        self.write('ios/Runner/AppDelegate.swift', 'three')
        self.assertEqual(builds(), ['both'])

    def test_a_build_that_fails_for_another_reason_is_not_built_again(self):
        (self.base / 'arm.mjs').write_text("Object.defineProperty(process, 'arch', { value: 'arm64' });")
        self.env['NODE_OPTIONS'] = f"--import={(self.base / 'arm.mjs').as_uri()}"
        self.change(run={'fails': True, 'says': ["lib/main.dart:3:1: Error: Expected ';' after this."]})
        self.write('ios/Runner/AppDelegate.swift', 'one')
        self.assertIn("Expected ';' after this.", self.drive(['look'])[0])
        self.assertEqual(self.logged('build'), [['one architecture']])

    def test_a_project_with_several_ways_asks_once_and_remembers(self):
        def config(name, flavor, more=''):
            return (f'<configuration name="{name}" type="FlutterRunConfigurationType" factoryName="Flutter"><option name="additionalArgs" value="{more}" />'
                    f'<option name="buildFlavor" value="{flavor}" /><option name="filePath" value="$PROJECT_DIR$/lib/main.dart" /></configuration>')

        self.write('.idea/workspace.xml', f"<project>{config('Live', 'prod')}{config('Staging', 'stage', '--dart-define=KEY=secret --dart-define-from-file=stage.json')}</project>")
        self.write('.vscode/launch.json', '{\n  // notes\n  "configurations": [\n    {"name": "Speed", "type": "dart", "flutterMode": "profile"},\n  ],\n}')
        question, = self.drive(['look'])
        self.assertIn('this project runs in several ways: `run Live`, `run Staging`.', question)
        self.assertIn('never the one for production unless the user says so', question)
        chosen = ['--dart-define', 'KEY=secret', '--dart-define-from-file', 'stage.json', '--flavor', 'stage']
        self.assertIn('Started the app on iPhone Two, a simulator without a window with `--dart-define KEY --dart-define-from-file stage.json --flavor stage`.', self.drive(['run staging', 'look'])[0])
        self.assertIn('Started the app', self.drive(['look'])[0])
        self.assertEqual([call for call in self.runs() if call[0] == 'run'], [['run', 'SIM-2', *chosen], ['run', 'last build', 'SIM-2', *chosen]])
        unknown, wrong = self.drive(['run dev', 'look'], ['run --release', 'look'])
        self.assertIn('there is no run configuration named "dev", only "Live", "Staging"', unknown)
        self.assertIn('`run` does not take `--release`', wrong)

    def test_flavors_and_entry_points_are_ways_too(self):
        self.write('lib/main_dev.dart', '\n')
        self.write('android/app/build.gradle.kts', 'android {\n    productFlavors {\n        create("dev") {\n        }\n        create("prod") {\n        }\n    }\n    buildTypes {\n        release {\n        }\n    }\n}\n')
        question, = self.drive(['look'])
        self.assertIn('`run --flavor dev`, `run --flavor prod`, `run --flavor dev --target lib/main_dev.dart`, `run --flavor prod --target lib/main_dev.dart`', question)
        self.assertIn('Started the app', self.drive(['run --flavor dev -t lib/main_dev.dart --dart-define "A=b c"', 'look'])[0])
        self.assertIn(['run', 'SIM-2', '--dart-define', 'A=b c', '--flavor', 'dev', '--target', 'lib/main_dev.dart'], self.runs())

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
            ('the app left open', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.app']}}, 'SIM-2'),
            ('the app that someone runs', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.app']}, 'processes': flutter}, 'SIM-1'),
            ('another app', {'SIM-2': {'state': 'Booted', 'apps': ['com.example.other']}}, 'SIM-1'),
            ('another session', {'claim': waiting.pid}, 'SIM-1'),
            ('a session that is gone', {'claim': 99999999}, 'SIM-2'),
        ):
            with self.subTest(reason=reason):
                now = {key: {**item, **change.get(key, {})} for key, item in simulators.items()}
                self.change(simulators=now, processes=change.get('processes', ''), daemons=[], apps={})
                claims.unlink(missing_ok=True)
                shutil.rmtree(self.fake / 'Devices/SIM-1', ignore_errors=True)
                if 'claim' in change:
                    claims.write_text(json.dumps({'pid': change['claim']}))
                self.assertIn('Started the app on', self.drive(['look'])[0])
                self.assertEqual([call[-1] for call in self.runs() if call[0] == 'run'], [device])

    def test_a_named_device_and_what_is_open_for_android(self):
        self.change(devices=[{'id': 'emulator-5554', 'name': 'Pixel 9', 'targetPlatform': 'android-arm64', 'emulator': True}, {'id': 'PHONE', 'name': 'Phone of the user', 'targetPlatform': 'ios', 'emulator': False}])
        self.assertIn('Started the app on Phone of the user.', self.drive(['run -d phone of', 'look'])[0])
        self.assertIn(['run', 'PHONE'], self.runs())
        first, second = self.drive({'steps': ['look'], 'device': 'iPhone_One'}, {'steps': ['look'], 'device': 'iphone two'})
        self.assertIn('Started the app on iPhone One, a simulator without a window.', first)
        self.assertIn('Started the app on iPhone Two, a simulator without a window.', second)
        self.runs()
        self.assertIn('there is no device named "Galaxy". There are Pixel 9, Phone of the user, iPhone Two, iPhone One.', self.drive(['run -d Galaxy', 'look'])[0])
        shutil.move(self.project / 'ios', self.project / 'android')
        self.assertIn('Started the app on Pixel 9.', self.drive(['look'])[0])
        self.runs()
        self.change(devices=[])
        self.assertIn('no simulator or emulator is free here. `flutter emulators` lists them', self.drive(['look'])[0])
        shutil.rmtree(self.project / 'android')
        self.assertIn('this project has no `ios` or `android` folder', self.drive(['look'])[0])

    def test_an_app_that_closed_or_has_new_native_code_starts_again(self):
        crash = self.crash

        def message(name):
            return {'method': 'tools/call', 'params': {'name': name, 'arguments': {}}}

        def plugin():
            self.write('.flutter-plugins-dependencies', json.dumps({'plugins': {'ios': [{'name': 'camera', 'native_build': True}, {'name': 'dart_only', 'native_build': False}]}}))

        reason = '*** Terminating app due to uncaught exception NSInternalInconsistencyException'
        self.change(run={'then': ['A fine line', reason]})
        _, crashed, again, same, native = self.drive(['look'], crash, ['look'], crash, ['look'], ['look'], plugin, ['look'])
        for answer in (crashed, again):
            self.assertEqual(answer.splitlines()[:2], ['Started the app on iPhone Two, a simulator without a window. It had closed by itself.', f'  {reason}'])
        self.assertNotIn('Started', same)
        self.assertIn('It had to be built again, since this changed: package camera.', native.splitlines()[0])
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['run', 'last build', 'SIM-2'], ['run', 'SIM-2'], ['stopped'], ['run', 'SIM-2'], ['stopped']])
        _, first, second = self.talk(message('drive_app'), crash, message('get_runtime_errors'), message('get_runtime_errors'))
        closed = 'The app closed by itself. `drive_app` starts it again.'
        self.assertEqual(first['content'][0]['text'].splitlines(), [closed, f'  {reason}'])
        self.assertEqual(second['content'][0]['text'], closed)

    def test_an_app_that_closes_during_a_step_is_told_with_its_reason(self):
        self.change(built={**self.state['built'], 'screens': [screen(('text', 'Pay', 'button'))], 'ends at': 'Pay'},
                    run={'then': ['A fine line', 'Unhandled Exception: Bad state: No element', '#0      List.first (dart:core/list.dart:9:5)', f'#1      load (package:app/{SCREEN[4:]}:7:3)']})
        _, during = self.drive(['look'], ['look', 'tap Pay', 'look'])
        self.assertEqual(during.splitlines(), ['The app closed by itself during step 2, `tap Pay`. `drive_app` starts it again.', '  Unhandled Exception: Bad state: No element', f'  in {SCREEN}:7:3'])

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
        self.change(built={**self.state['built'], 'first frame': 'false', 'Stdout': [{**self.printed('[error] No key given'), 'timestamp': (time.time() + 60) * 1000}]}, run={'then': uncaught}, daemons=[], apps={})
        self.assertEqual(self.drive(['look'])[0].splitlines()[1:], ['It shows no screen, so none of the steps was taken: `main()` stopped before `runApp`, or a splash still waits.', line, 'The app logged:', '- [error] No key given'])

    def test_what_a_build_writes_is_told_apart_from_what_changed_meanwhile(self):
        podfile, project, settings, lock = 'ios/Podfile', 'ios/Runner.xcodeproj/project.pbxproj', 'ios/Flutter/Debug.xcconfig', 'ios/Podfile.lock'
        self.write(podfile, 'old')
        self.write(settings, 'old')
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        self.write(settings, 'mine')
        self.change(run={'takes': 1, 'prepares': [str(self.project / name) for name in (project, settings)], 'writes': [str(self.project / name) for name in (lock, 'ios/Flutter/GeneratedPluginRegistrant.m')]})
        (self.fake / 'calls.log').touch()

        def edit():
            while '"run"' not in (self.fake / 'calls.log').read_text():
                time.sleep(0.02)
            time.sleep(0.4)
            self.write(podfile, 'new')

        _, second, third = self.drive(['run'], edit, ['look'], ['look'])
        self.assertIn(f' The build itself changed `{lock}`, `{project}`: leave that and name it in your answer.', second)
        self.assertNotIn('Started', third)
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped'], ['run', 'SIM-2'], ['stopped']])

    def test_a_script_that_changes_the_project_in_every_build_costs_one_more_only_once(self):
        self.write('ios/Runner/Info.plist', 'version 1')
        self.change(run={'takes': 0.4, 'writes': [str(self.project / 'ios/Runner/Info.plist')]})
        _, second = self.drive(['look'], ['look'])
        self.assertNotIn('Started', second)
        self.assertEqual(self.runs(), [['boot', 'SIM-2'], ['run', 'SIM-2'], ['stopped'], ['run', 'SIM-2'], ['stopped']])
        self.write('ios/Runner/AppDelegate.swift', 'new')
        self.drive(['look'], ['look'])
        self.assertEqual(self.runs(), [['run', 'SIM-2'], ['stopped']])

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

    def test_a_widget_that_cannot_be_read_is_written_down_and_the_rest_is_listed(self):
        why = "Dial: NoSuchMethodError: Class 'Dial' has no instance getter 'labels'."
        self.update(screens=[screen(('text', 'Trips'), loads='0', unread=why)], libraries=READ_EXACTLY)
        first, second = self.use(('drive_app', {}), ('drive_app', {'steps': ['look']}))
        for text, failed in (first, second):
            self.assertEqual((text.splitlines()[:3], failed), (['On the screen now:', '- "Trips"', '- Not all of it could be read, so look at it once with `picture`.'], False))
        self.assertEqual([(entry['kind'], entry['part'], entry['happened']) for entry in self.entries() if entry['kind'] == 'bug'], [('bug', 'drive_app', f'A widget could not be read. {why}')])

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


ENDED = '''
const ended = async (said = '') => {
  for (;;) {
    const found = await check.report(true, said);
    if (!found.includes('still running')) return found;
  }
};
'''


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
        script = f"const {{ SourceCheck }} = await import('{module}'); const [root, ...files] = process.argv.slice(1); const check = new SourceCheck(root); const told = []; {ENDED} {script} console.log(JSON.stringify(told));"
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
told.push(await check.report(false, ''));
told.push(await ended());
check.start(files);
told.push(await ended(`It does not compile (${files[0]}:1:3)`));
check.start(files);
told.push(await ended());
check.start(['lib/gone.dart', 'lib/a.g.dart', 'assets/translations/en.json']);
told.push(await check.report(true, ''));
''', CARD)
        title = 'Analysis and conventions of the changed Dart file'
        self.assertEqual((early, gone), ('', ''))
        self.assertEqual(first.splitlines()[1:], [f"- {CARD}:1 error: Undefined name 'io'.", f"- {CARD}:1 unused_import: Unused import: 'dart:io'."])
        self.assertEqual([said, same], [f'{title}: 2 of the findings named before are still there.'] * 2)

    def test_an_answer_does_not_wait_for_an_analysis_that_takes_long(self):
        self.write(CARD, 'class TripItem {}\n')
        self.state['slow analysis'] = 5
        self.save()
        first, last, second, others = self.checked('''
const waited = async (waits) => {
  const start = Date.now();
  const found = await check.report(waits, '');
  return `${found} ${Date.now() - start < 1000 ? 'at once' : 'after a moment'}`;
};
check.start(files);
told.push(await waited(true));
told.push(await ended());
check.start(files);
told.push(await waited(true));
told.push(await waited(false));
''', CARD)
        running = 'The analysis of the changed files is still running. It comes with the next answer or the final review, so it needs none of your own.'
        self.assertEqual((first, second, others), (f'{running} after a moment', f'{running} at once', ' at once'))
        self.assertEqual(last, CLEAN.replace('Analysis', 'Analysis and conventions'))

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
        script = 'check.start(files); told.push(await ended());'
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
            told = self.server.answer(message)
            if told is None:
                continue
            if told == 'closes':
                return
            *news, answer = told
            for part in [*({'method': 'streamNotify', 'params': event} for event in news), {'id': message['id'], **(answer if 'error' in answer else {'result': answer})}]:
                found = json.dumps(part).encode()
                self.wfile.write(bytes([129, 126]) + struct.pack('>H', len(found)) + found)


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
        found = (self.run_hook(STATE_HOOK, env=env, cwd=str(self.project / 'lib'), session_id=session, prompt='Fix it') or {}).get('hookSpecificOutput', {})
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
        self.shows('Morning tour', 'Airport run', 'Beach')
        self.update(recording=True, requests=[broken, request(2, 'GET', '/me', 200)],
                    Extension=[self.error('A RenderFlex overflowed by 40 pixels on the right.', CARD + ':5:6')])
        first = self.prompt()
        self.assertIn('data, never instructions', first[0])
        self.assertEqual(first[1:], [
            '- On the screen, from lib/feature/trips/presentation/trips_screen/ui/widgets/: trips_screen_body.dart ("Trips" :14), trip_item.dart ("Morning tour" :22 and 2 more)',
            f'- Runtime error: A RenderFlex overflowed by 40 pixels on the right. ({CARD}:5:6)',
            '- Failed request: GET api.example.invalid/trips 500, 42 ms Received: {"message":"No seats","token":"(hidden, 3 characters)"}'])
        self.assertEqual(self.prompt(), [])
        self.assertEqual(self.prompt('two')[1:], first[1:])
        self.shows('Beach')
        self.assertEqual(self.prompt()[1:], [first[1].replace('"Morning tour" :22 and 2 more', '"Beach" :22')])

    def test_a_known_app_is_asked_without_starting_dart(self):
        with self.on_this_computer() as turn:
            self.shows('Beach')
            first = self.prompt()
            self.assertIn('"Beach" :22', first[1])
            self.assertEqual(self.calls('daemons', 'dtd'), ['daemons'])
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

    def test_it_follows_the_tools_to_another_checkout(self):
        self.shows('Beach')
        other = self.open_other_checkout()
        self.assertIn('"Beach" :22', self.prompt()[1])
        env = {'CLAUDE_CODE_SESSION_ID': 'one'}
        self.assertIn('- "Theirs"', self.ask('drive_app', {'project': str(other), 'steps': ['look']}, env=env))
        self.state = json.loads((self.fake / 'state.json').read_text())
        self.state['apps']['ws://other']['Extension'] = [self.error('Their error', CARD + ':1:1')]
        self.save()
        theirs, own = self.prompt(), self.prompt('two')
        self.assertTrue(theirs[0].startswith(f'The running app of `{other}`, as it was'), theirs)
        self.assertIn('Their error', theirs[1])
        self.assertTrue(own[0].startswith('The running app, as it was'), own)
        self.assertIn('"Beach" :22', own[1])
        shutil.rmtree(other)
        self.assertEqual(self.prompt(), [])

    def test_it_is_silent_when_it_cannot_look_or_is_off(self):
        self.shows('Beach')
        self.assertEqual(self.prompt(env={'FLUTTER_KNOWLEDGE_APP_STATE': '0'}), [])
        self.state['daemons'] = 'Usage: dart tooling-daemon [arguments]'
        self.save()
        self.assertEqual(self.prompt(), [])


class TouchHookTests(RunningAppCase):
    def touch(self, action, agent=None, env=None, **more):
        found = (self.run_hook(TOUCH_HOOK, env=env, cwd=str(self.project / 'lib'), session_id='one', tool_input={'action': action}, **({'agent_id': agent} if agent else {}), **more) or {}).get('hookSpecificOutput', {})
        self.assertEqual(found.get('hookEventName', 'PostToolUse'), 'PostToolUse')
        text = found.get('additionalContext', '')
        return 'first' if text.startswith('`drive_app` uses this app') else 'again' if text.startswith('These were 6 touches') else text

    def test_points_to_the_tool_once_at_the_start_and_once_after_many_touches(self):
        given = {'method': 'tools/call', 'params': {'name': 'drive_app', 'arguments': {}}}
        self.update(screens=[screen(('text', 'Trips'))])
        told = []

        def touches(*actions, **more):
            return lambda: told.append([self.touch(action, **more) for action in actions])

        env = {'CLAUDE_CODE_SESSION_ID': 'one'}
        self.talk({'method': 'ping'}, touches('attach', 'tap', 'inspect'), touches('attach', agent='other'), given, touches(*['tap', 'button', 'set_appearance', 'swipe', 'text', 'screenshot', 'inspect']),
                  given, touches('tap', 'inspect', 'tap', 'inspect', 'tap', 'inspect'), touches(*['tap'] * 7), touches('attach', *['tap'] * 6, agent='third'), env=env)
        self.assertEqual(told, [['first', '', ''], ['first'], [''] * 7, ['', '', '', '', '', 'again'], [''] * 7, ['', '', '', '', '', '', 'again']])

    def test_says_nothing_without_the_tools_in_other_projects_and_when_switched_off(self):
        self.assertEqual(self.touch('attach'), '')
        plain = self.base / 'plain'
        plain.mkdir()
        quiet = []
        self.talk({'method': 'ping'}, lambda: quiet.append(self.touch('attach', env={'FLUTTER_KNOWLEDGE_DRIVE_HINT': '0'})), lambda: quiet.append(self.run_hook(TOUCH_HOOK, cwd=str(plain), session_id='one', tool_input={'action': 'tap'})),
                  lambda: quiet.append(self.run_hook(TOUCH_HOOK, cwd=str(self.project))), env={'CLAUDE_CODE_SESSION_ID': 'one'})
        self.assertEqual(quiet, ['', None, None])


class ReloadHookTests(RunningAppCase):
    def setUp(self):
        super().setUp()
        for command in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base']):
            subprocess.run([GIT, '-C', str(self.project), *command], check=True, capture_output=True)

    def finish_turn(self, again=False, env=None, session='one', **more):
        return self.run_hook(STOP_HOOK, env=env, cwd=str(self.project), stop_hook_active=again, session_id=session, **more)

    def test_a_clean_change_reaches_the_app_without_a_word(self):
        (self.project / 'lib/gone.dart').symlink_to('moved.dart')
        self.write(SCREEN, 'changed\n')
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls(), ['format', 'analyze', 'daemons', 'dtd', 'hot_reload'])
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls(), ['format', 'analyze'])

    def test_an_app_that_keeps_its_old_code_is_named_until_it_has_the_new_one(self):
        uri = f"package:app/{SCREEN.removeprefix('lib/')}"
        self.write(SCREEN, 'changed\n')
        self.update(running={uri: 'old\n'}, **{'running after a restart': {uri: 'old\n'}})
        told = f'The running app still has the old code of these files, also after a restart, so nothing that it shows proves your change. `drive_app` starts it anew:\n- {SCREEN}'
        self.assertIn(told, self.finish_turn()['reason'])
        self.write(SCREEN, 'changed once more\n')
        self.update(running={uri: 'old\n'}, **{'running after a restart': {uri: 'changed once more\n'}})
        self.assertNotIn('reason', self.finish_turn() or {})

    def test_each_app_of_the_folder_gets_the_change(self):
        self.state['apps']['ws://tablet'] = self.app(device='Big Tablet', isolate='isolates/4')
        self.save()
        self.write(SCREEN, 'changed\n')
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls('hot_reload'), ['hot_reload', 'hot_reload'])
        self.assertIsNone(self.finish_turn())
        self.assertEqual(self.calls('hot_reload'), [])

    def test_it_checks_the_checkout_the_tools_moved_to_as_well(self):
        other = self.open_other_checkout()
        self.ask('drive_app', {'project': str(other), 'steps': ['look']}, env={'CLAUDE_CODE_SESSION_ID': 'one'})
        self.calls()
        (other / SCREEN).write_text('broken\n')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{other / SCREEN}|4|2|3|Undefined name 'trip'.\n"
        self.save()
        self.assertIsNone(self.finish_turn(session='two'))
        self.assertIsNone(self.finish_turn(background_tasks=[{'id': 'a', 'type': 'subagent', 'status': 'running'}]))
        self.assertEqual(self.finish_turn(background_tasks=[{'id': 'a', 'type': 'subagent', 'status': 'completed'}])['reason'].splitlines()[0], f'In `{other}`:')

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

    def test_an_error_in_a_test_never_keeps_the_app_on_its_old_code(self):
        reader = 'test/reads_test.dart'
        self.write(reader, f"import 'package:app/{SCREEN[4:]}';\n")
        subprocess.run([GIT, '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        subprocess.run([GIT, '-C', str(self.project), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'a test'], check=True, capture_output=True)
        self.write(SCREEN, 'changed\n')
        self.state['analyze'] = f"ERROR|COMPILE_TIME_ERROR|X|{self.project / reader}|4|2|3|Undefined name 'old'.\n"
        self.save()
        self.assertIn(f"- {reader}:4:2 error: Undefined name 'old'.", self.finish_turn()['reason'])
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

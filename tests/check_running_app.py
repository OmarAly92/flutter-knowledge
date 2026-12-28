import argparse
import base64
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
MCP = ROOT / 'plugins/flutter-knowledge/mcp'
SERVER = MCP / 'server.mjs'
STATE_HOOK = ROOT / 'plugins/flutter-knowledge/hooks/app-state.mjs'
START_LIMIT = 240
READS_SOURCES = 5
LONGEST_OF_THE_APP = 20000


class Backend(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    changed = []

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith('/stops'):
            return self.answer(200, {'data': [{'id': 1}, {'id': 2}, {'id': 3}]})
        if self.path.startswith('/mine'):
            return self.answer(200, {'data': [{'id': 1, 'stops': [1, 2]}, {'id': 2, 'stops': []}], 'page': 1})
        time.sleep(1.5)
        self.answer(200, {'data': [{'id': number, 'note': None if number > 2 else 'x'} for number in range(5)]})

    def do_POST(self):
        self.changed.append(self.path)
        self.rfile.read(int(self.headers.get('content-length', 0)))
        self.answer(422, {'message': 'Wrong phone', 'access_token': 'answer-secret'})

    def log_message(self, *_):
        pass


class Tools:
    def __init__(self, project, env, *options):
        self.process = subprocess.Popen(['node', *options, str(SERVER)], cwd=project, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.count = 0

    def ask(self, name, **arguments):
        self.count += 1
        message = {'jsonrpc': '2.0', 'id': self.count, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}
        self.process.stdin.write(json.dumps(message) + '\n')
        self.process.stdin.flush()
        content = json.loads(self.process.stdout.readline())['result']['content']
        return [part['text'] if part['type'] == 'text' else base64.b64decode(part['data']) for part in content]

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=20)


class Check:
    def __init__(self, tools):
        self.tools = tools
        self.failed = 0
        self.count = 0

    def __call__(self, title, name, *expected, absent=(), **arguments):
        start = time.monotonic()
        answer = self.tools.ask(name, **arguments)
        text = '\n'.join(part for part in answer if isinstance(part, str))
        problems = [f'missing: {part}' for part in expected if part not in text] + [f'should not be there: {part}' for part in absent if part in text]
        self.that(f'{title} ({time.monotonic() - start:.1f}s)', not problems, '\n'.join([*problems, text]))
        return answer

    def that(self, title, holds, details=''):
        self.count += 1
        self.failed += not holds
        print(f'ok  {title}' if holds else f'FAIL  {title}\n{details}', flush=True)


def children(pid):
    found = [int(child) for child in subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True).stdout.split()]
    return found + [deeper for child in found for deeper in children(child)]


def through_dart(check, project, env):
    direct, check.tools = check.tools, Tools(project, env, '--no-experimental-websocket')
    check('drives the app through the Dart server where Node has no line of its own', 'drive_app', 'After `tap Add trip`', 'has "Giza"', '- "Trips"', steps=['tap Add trip', 'look', 'enter Name: Giza', 'look', 'back'])
    source = project / 'lib/counter.dart'
    source.write_text(source.read_text().replace("'Total $count'", "'Whole $count'"))
    check('loads a change through it', 'drive_app', 'Hot reloaded the app. No runtime errors.', '"Whole 0"')
    stuck = children(check.tools.process.pid)
    for pid in stuck:
        os.kill(pid, signal.SIGSTOP)
    check('starts the Dart server again when it stops answering', 'drive_app', '"Trip 1"')
    for pid in stuck:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGCONT)
    limit = time.monotonic() + 10
    while (left := subprocess.run(['ps', '-o', 'pid=', '-p', ','.join(map(str, stuck))], capture_output=True, text=True).stdout.split()) and time.monotonic() < limit:
        time.sleep(0.2)
    check.that('leaves none of the old one behind', stuck and not left, f'{stuck}, left: {left}')
    check.tools.close()
    check.tools = direct


def drive(check, project):
    def steps(title, *taken, expect=(), absent=(), **options):
        return check(title, 'drive_app', *expect, absent=absent, steps=list(taken), **options)

    steps('starts with the title', expect=('On the screen now:\n- "Trips"\n',))
    steps('reads the screen', expect=('- "Trips"', '- icon "Filter", button', '- icon at ', '- "Off", button, disabled', '- "Trip 1"', '- "Archive", button', '- It scrolls further down.'))
    steps('does not take a part of a word', 'tap Arch', expect=('Step 1, `tap Arch`: nothing on the screen has that text, and scrolling did not bring it up.',))
    steps('taps the second match', 'tap Archive #2', expect=('"Trip 2 archived"',), absent=('"Trip 1 archived"',))
    steps('scrolls to a row that is not built yet', 'scroll to Trip 47', 'hold Trip 47', expect=('"Trip 47 held"',))
    steps('scrolls by itself to what it holds', 'hold Trip 21', expect=('"Trip 21 held"',))
    steps('goes back up', 'scroll to Trip 1', expect=('"Trip 1"',))
    steps('swipes a row away', 'swipe left Trip 3', expect=('"Removed 3"',))
    steps('opens a sheet and closes it', 'tap Filter', expect=('On the screen now:\n- "Only mine"\n- A sheet, dialog or menu is open over the rest.\n',), absent=('Hidden behind',))
    steps('goes back from a sheet', 'back', absent=('Only mine',))
    screen = steps('says that there is nothing to go back from', 'back', 'tap Dead', expect=('`back` did nothing: this is the first screen.',))
    place = next(line.removeprefix('- icon at ') for line in screen[0].splitlines() if line.startswith('- icon at '))
    steps('taps a place', f'tap {place}', expect=('"Plain icon"',))
    steps('says when nothing changed', 'back', 'tap Dead', expect=('- "Dead", button',))
    steps('notices a button that does nothing', 'tap Dead', expect=('The screen looks the same as before the steps:',))
    steps('counts rebuilds', 'tap Count 0', 'tap Count 1', rebuilds=True, expect=('"Count 2"', 'Widgets rebuilt meanwhile:', '- Text, 2 times (lib/counter.dart:17)'), absent=('HomeScreen',))
    steps('reports an exception with its line', 'tap Throw', expect=('It now reports:', 'No trip is selected (lib/main.dart:'))
    steps('reads a screen whose layout failed', 'tap Broken', expect=('- "Still here"', 'It now reports:', 'No room'))
    steps('reports an overflow', 'back', 'tap Wide', expect=('overflowed by', 'lib/main.dart:'))
    steps('fills a form', 'back', 'tap Add trip', 'tap Save', 'scroll to Name', expect=('"Write a name"', 'field "Password", empty', 'field "Date", empty, read-only', 'field "City", empty\n- switch'), absent=('used "Not saved"',))
    steps('types by label and by the text above', 'enter Name: Cairo $1 "x" رحلة', 'enter Phone: 0100', 'submit', expect=('has "Cairo $1 "x" رحلة"', 'has "0100"'))
    steps('reports an exception from a field', 'enter Phone: !', expect=('It now reports:', 'Not a phone number (lib/main.dart:'))
    steps('submits the focused field', 'enter name: Giza', 'submit', expect=('"Saved Giza"',))
    steps('fills a field that hides what is typed', 'enter Password: Trip-2026', expect=('field "Password", 9 hidden characters',), absent=('Trip-2026"',))
    steps('taps a link inside a text', 'tap terms', expect=('"Terms opened"', '`tap terms` used "By saving'))
    steps('turns a switch', 'tap Notify me', expect=('- switch "Notify me", on',), absent=('- "Notify me"',))
    steps('explains an unknown step', 'press Save', expect=('it is not a step this tool knows', '`tap <text>`'))
    profile(steps)
    steps('waits for an answer', 'back', 'tap Requests', 'tap Load', expect=('"Status 200', 'Requests sent meanwhile:', '/trips?page=1&api_key=(hidden) 200,'), absent=('query-secret',))
    steps('does not wait for a spinner for ever', 'back', 'tap Spinner', expect=('"Please wait"',))
    steps('sends the sign-in', 'back', 'tap Requests', 'tap Sign in', expect=('/login 422,',))
    check('shows what was sent and received', 'http_requests', '"phone":"0100"', '"password":"(hidden, 11 characters)"', '"message":"Wrong phone"', '"access_token":"(hidden, 13 characters)"',
          absent=('body-secret', 'answer-secret', 'header-secret', 'authorization'), find='422')
    check('shortens a list and names its empty fields', 'http_requests', '…3 more. Null or missing in some of the 5: note', find='/trips')
    states(check, steps)
    again(steps)
    _, *pictures = steps('takes a picture', 'back', 'tap Count 0', 'tap Count 1', picture=True)
    size = [int.from_bytes(picture[start:start + 4], 'big') for picture in pictures for start in (16, 20)]
    check.that('gives it the size of the screen', size == [800, 600], size)
    fit(check, steps)
    new_texts(project, steps)
    check('finds the code behind a text', 'widget_inspector', 'TextButton lib/counter.dart:15\nText "Count 2" :17', find='Count')
    source = project / 'lib/counter.dart'
    source.write_text(source.read_text().replace("'Count $count'", "'Total $count'"))
    check('reloads a change', 'hot_reload', 'Hot reloaded the app. No runtime errors.')
    steps('keeps the state', expect=('"Total 2"',))
    source.write_text(source.read_text().replace("'Total $count'", "'Sum $count'"))
    steps('loads a change by itself', 'tap Sum 2', expect=('Hot reloaded the app. No runtime errors.\nOn the screen now:\n', '"Sum 3"'))
    source.write_text(source.read_text().replace("'Sum $count'", "'Total $count' +"))
    steps('names the error in code that does not compile', 'tap Dead', expect=('still runs the old code, because the project does not compile:\n- ', 'lib/counter.dart:17:'), absent=('On the screen now:',))
    source.write_text(source.read_text().replace("'Total $count' +", "'Total $count'"))
    check('restarts', 'hot_restart', 'Hot restarted the app.')
    steps('starts again', expect=('"Total 0"',))
    new_assets(check, project, source, steps)
    steps('opens the first screen again', 'tap Total 0', 'tap Add trip', 'reopen', expect=('- "Trips"\n', '"Total 0"', '"Trip 1"'), absent=('New trip',))
    start = project / 'lib/main.dart'
    start.write_text(start.read_text().replace('const easy = true;', 'const easy = false;'))
    steps('restarts by itself for a change that needs it', expect=('so this restarted the app. No runtime errors.\nOn the screen now:\n- "Trips"\n', '"Total 0"'))
    check('sends a request with the client that is only registered', 'http_requests', '/mine 200, ', 'Received: {"data":[{"id":1,"stops":[1,2]}', send='/mine')
    fit(check, steps)
    first_change(check, project, steps)
    left = [rest for rest in timers(project) if rest > LONGEST_OF_THE_APP]
    check.that('leaves no timer of its own in the app', not left, left)


def first_change(check, project, steps):
    main, sent = project / 'lib/main.dart', [*Backend.changed]
    main.write_text(main.read_text().replace('  GetIt.instance.registerLazySingleton(() => api);\n', ''))
    check('restarts an app that registers no client', 'hot_restart', 'Hot restarted the app.')
    book = '`POST /mine/*/book`'
    steps('shows the states of a change before the app has a client', 'states POST /mine/*/book: tap Mine then tap Book', 'tap Again', expect=(
        f'{book}, offline:\n- icon "Back", button\n- "My trips"\n- "2 trips"\n- "Not booked"\n', '- "connectionError"\n', f'{book}, loading', '"Booking"', f'{book}, failed with a 500', '"badResponse"',
        '/mine/7/book: loading, 500 without a body\n', '/mine?page=1 200,'))
    check.that('sends none of it to the server', Backend.changed == sent, Backend.changed)
    steps('leaves that screen', 'back', expect=('- "Trips"\n',))


def timers(project):
    code = f'''
        const {{ LiveApp }} = await import('{(MCP / 'live-app.mjs').as_uri()}');
        const {{ EXACT_LOOK, PARTS, readScreen }} = await import('{(MCP / 'app-screen.mjs').as_uri()}');
        const live = new LiveApp('{project}');
        const [app] = await live.find();
        console.log(JSON.stringify(readScreen(await live.repeat(app, EXACT_LOOK, {{ made: PARTS }})).due));
        live.close();
    '''
    done = subprocess.run(['node', '--input-type=module', '-e', code], cwd=project, text=True, capture_output=True, timeout=60)
    return json.loads(done.stdout or '[null]')


def profile(steps):
    steps('names a field by what stands in it or by its number', 'back', 'tap Profile', expect=('- field "DD", empty\n- field "MM", empty\n- field #3, empty\n- "Not sent"\n', '- native "Home", selected\n- native "Account"\n'))
    steps('fills a whole form and submits it once', 'enter DD: 15', 'enter MM: 06', 'enter #3: Mona', 'tap Send', expect=('- field "DD", has "15"\n- field "MM", has "06"\n- field #3, has "Mona"', '- "Sent with 1"\n'))
    steps('waits for what a timer brings', 'tap Send later', 'look', expect=('- "Sent later"\n',))
    steps('leaves a field under a sheet alone', 'tap Add a driver', 'enter MM: 7', expect=('Step 2, `enter MM: 7`: a sheet, dialog or menu is open over that field. The field there is "Driver".',))
    steps('counts the fields that nothing lies over', 'enter #1: Omar', 'look', 'back', expect=('- field "Driver", has "Omar"', '- field "MM", has "06"\n- field #3, has "Mona"'))
    steps('goes on with a form below the screen', 'tap My car', 'enter Seats: 3', 'enter Plate number: 77', 'look', 'enter Brand: Kia',
          expect=('- field after "Seats", has "3"', '- field "Red", empty\n- "Plate number"\n- field "ABC 123", has "77"', '- field after "Brand", has "Kia"'))
    steps('goes back to where the form began', 'back', expect=('- field #3, has "Mona"',))
    steps('taps a bar that the phone draws', 'tap Account', expect=('The phone draws "Account", not Flutter, so this called what its widget does for a tap.', '- native "Home"\n- native "Account", selected\n', '- error widget "Bad state: No picture was chosen"', 'No picture was chosen (lib/profile.dart:'))
    steps('says that only once', 'tap Home', expect=('- native "Home", selected\n',), absent=('The phone draws', 'error widget'))


def new_assets(check, project, source, steps):
    pubspec = project / 'pubspec.yaml'
    old, new = project / 'assets/words/old.txt', project / 'assets/texts/new.txt'
    before, listed = source.read_text(), pubspec.read_text()

    def shows(path):
        loads = f"rootBundle.loadString('{path}').then((text) => AssetManifest.loadFromAssetBundle(rootBundle).then((all) => '$text ${{all.listAssets().contains('{path}')}}'))"
        return before.replace("import 'package:flutter/material.dart';", "import 'package:flutter/material.dart';\nimport 'package:flutter/services.dart';").replace(
            "Text('Total $count')", f"FutureBuilder(future: {loads}, builder: (context, found) => Text('${{found.data}} $count'))")

    (project / 'assets/translations/note.txt').write_text('A note')
    source.write_text(shows('assets/translations/note.txt').replace('int count = 0;', 'int count = ;'))
    steps('leaves a new asset until the code compiles', expect=('still runs the old code, because the project does not compile:',))
    source.write_text(shows('assets/translations/note.txt'))
    steps('brings in the asset that the failed reload lost', expect=('No runtime errors.\n', '"A note '))
    shutil.rmtree(old.parent)
    new.parent.mkdir()
    new.write_text('New words')
    pubspec.write_text(listed.replace('assets/words/old.txt', 'assets/texts/'))
    source.write_text(shows('assets/texts/new.txt'))
    steps('brings in a listed asset although the old one is gone', expect=('No runtime errors.\n', '"New words true 0"'))
    check.that('leaves nothing in the place of the old one', not old.parent.exists())
    steps('counts', 'tap New words true 0', expect=('"New words true 1"',))
    source.write_text(before)
    steps('reloads after that and keeps the state', expect=('Hot reloaded the app', '"Total 1"'))
    (project / 'assets/translations/note.txt').unlink()
    source.write_text(before + '\n')
    steps('goes on after a file is deleted', expect=('No runtime errors.\n', '"Total 0"'))
    drawing = new.with_name('mark.svg')
    drawing.write_text('<svg/>')
    steps('reloads for a new drawing', 'tap Total 0', expect=('Hot reloaded the app', '"Total 1"'))
    drawing.write_text('<svg></svg>')
    steps('restarts for a drawing the app already has', expect=('so this restarted the app. No runtime errors.\n', '"Total 0"'))


def new_texts(project, steps):
    texts = project / 'assets/translations/en.json'
    before = texts.read_text()
    steps('opens a screen with a translated text', 'tap Tight', expect=('- "Nobody is here"\n',))
    texts.write_text(before.replace('Nobody is here', 'Nobody came'))
    steps('shows the new text and stays on the screen', expect=('Hot reloaded the app. No runtime errors.\n', '- "Nobody came"\n'), absent=('"Trips"', 'Nobody is here'))
    texts.write_text(before)
    steps('goes back from there', 'back', expect=('Hot reloaded the app. No runtime errors.\n', '- "Trips"\n'))


def fit(check, steps):
    english = '- "Mona 4.9 · 3 orders"\n- "السبت 17 أكتوبر"\n- "Reservation", splits Reservation\n- "We go"\n- "Nobody is here"\n- "Invite", button'
    normal = f'- "Wide"\n- "A name that is too long for one line of a small phone"\n{english}'
    answer = steps('shows a screen on a small phone and in the other language', 'look', 'tap Tight', 'fit', 'back', picture=True, expect=(
        'At the start:\n- "Trips"\n', f'After `tap Tight`:\n{normal}\n',
        'On a 320x568 phone with text at 1.3:\n- "A name that is too long for one line of a small phone", cut off\n- "Mona 4.9 · 3 orders"\n- "السبت 17 أكتوبر"\n- "Reservation", splits Reservation\n- "We go"\n- "Invite", button\n- Hidden behind something else: "Nobody is here"\n',
        'It now reports:\n- A RenderFlex overflowed by', 'With text at 2, also:\n- "', 'In `ar`:\n', '- "Mona 4.9 · 3 طلبات", 3 is drawn away from طلبات\n- "السبت 17 أكتوبر"\n- "Reservation", splits Reservation\n- "We go"\n- "لا أحد هنا"\n', 'In `ar` on a 320x568 phone with text at 2, also:\n- "', 'After `back`:\n- "Trips"\n'))
    sizes = [tuple(int.from_bytes(part[start:start + 4], 'big') for start in (16, 20)) for part in answer if isinstance(part, bytes)]
    check.that('gives each its own picture', sizes == [(800, 600), (800, 600), (320, 568), (320, 568), (800, 600), (320, 568), (800, 600)], sizes)
    steps('puts the size and the language back', 'tap Tight', expect=(normal,))
    prompt(check)
    match(steps)
    steps('leaves the screen', 'back', expect=('- "Trips"\n',))
    steps('closes a message that the design does not show', 'tap Mine', 'fake POST /mine/*/book: 409 {"message": "Closed"}', 'tap Book', 'match design/tight.png', 'back', expect=('A snackbar was showing before `match design/tight.png`.', 'After `back`:\n- "Trips"\n'))


def prompt(check):
    project = os.environ['CHECKED_PROJECT']
    session = f'session {check.count}'

    def told():
        start = time.monotonic()
        done = subprocess.run(['node', str(STATE_HOOK)], cwd=project, text=True, capture_output=True, input=json.dumps({'cwd': project, 'session_id': session}))
        text = json.loads(done.stdout)['hookSpecificOutput']['additionalContext'] if done.stdout else ''
        return text, f'{time.monotonic() - start:.1f}s'

    text, took = told()
    check.that(f'tells with a message which screen is open ({took})', '- On the screen, from lib/: ' in text and 'tight.dart ("Wide" :' in text and 'Trip 1' not in text, text)
    text, took = told()
    check.that(f'says nothing when nothing is new ({took})', text == '', text)


def match(steps):
    project = Path(os.environ['CHECKED_PROJECT'])
    design = project / 'design/tight.png'
    design.parent.mkdir(exist_ok=True)
    Image.new('RGB', (780, 1688), 'green').save(design)
    steps('compares a screen with a picture', 'match design/tight.png', expect=('`match design/tight.png`: does not match, ', 'Insets 47/34.'))
    shutil.copy(project / 'build/visual_diff/tight.png', design)
    def drawn(text, x, y, right, line=20, size=14, weight=400, lines=1):
        return {'text': text, 'x': x, 'y': y, 'right': right, 'bottom': y + 16, 'lines': lines, 'size': size, 'weight': weight, 'color': '', 'line': line}

    def shows(*texts):
        design.with_suffix('.json').write_text(json.dumps({'width': 390, 'height': 844, 'scale': 2, 'texts': texts}))

    shows(drawn('Mona 4.9 · 3 orders', 0, 0, 10, size=30, weight=700), drawn('Nothing here', 0, 0, 10), drawn('We go', 120, 300, 148, lines=2))
    steps('finds the same screen again and names what is off', 'match design/tight.png', 'look', expect=(
        ', 0.00 % of the pixels differ', ' still to fix', 'Space above "Mona 4.9 · 3 orders": ', '- "Mona 4.9 · 3 orders": size 14 instead of 30, weight 400 instead of 700',
        '- "We go": 1 lines instead of 2\n- Not on the screen: "Nothing here"\nNow: the screen looks the same as before.\n'))


def states(check, steps):
    def shown(status, booking='Not booked', *messages):
        return '\n'.join([f'\n- icon "Back", button\n- "My trips"\n- {status}\n- "{booking}"\n- "Again", button\n- "Book", button', *(f'- "{message}"' for message in messages)])

    def follow(parts):
        titles = [title for title, _ in parts]
        states = [status for _, status in parts]
        changes = [f'{title}, as before except:\n- new: {new}\n- gone: {old}' for title, new, old in zip(titles[1:], states[1:], states)]
        return [f'{titles[0]}:{shown(states[0])}', *changes]

    loading, empty, offline = 'progress indicator at 40,74', '"No trips yet"', '"Failed: connectionError"'
    steps('answers the first request that the app sends', 'back', 'fake /mine: 500', 'tap Mine', 'look', 'back', expect=('"Failed: badResponse"', '- "Trips"\n'), absent=('answered nothing',))
    parts = [('`/mine`, loading', loading), ('`/mine`, empty', empty), ('`/mine`, failed with a 500', '"Failed: badResponse"'), ('`/mine`, offline', offline), ('`/mine`, without a fake', '"2 trips"')]
    answer = steps('shows a screen in every state with one step', 'states /mine: tap Mine', picture=True,
                   expect=[*follow(parts), '/mine?page=1: loading, its list emptied, 500 without a body, offline\n', '/mine?page=1 200,'])
    kinds = [type(part) for part in answer]
    check.that('puts its own picture after each state', kinds == [str, bytes] * len(parts) + [str] and len(set(answer)) == len(answer), kinds)
    steps('opens it once more for each state', 'back', expect=('- "Trips"\n', '"Mine", button'))
    steps('starts the app again for each state', 'states /mine: reopen then tap Mine', expect=follow(parts))
    steps('shows the states of a change', 'states POST /mine/*/book: tap Book', expect=(f'`POST /mine/*/book`, loading:{shown(parts[-1][1], "Booking")}', f'`POST /mine/*/book`, failed with a 500:{shown(parts[-1][1], "Not booked", "badResponse")}', '- new: "connectionError"\n- gone: "badResponse"', '/mine/7/book: loading, 500 without a body, offline\n'))
    steps('says when the screen keeps what it loaded', 'states /mine: tap My trips', expect=('Step 1, `states /mine: tap My trips`: the app sent no request that matches `/mine` after `tap My trips`.', 'Try `states /mine: reopen then tap My trips`, with the steps that lead here after `reopen`.'))
    steps('starts afresh', 'back', 'tap Mine', expect=(shown(parts[-1][1]),))
    parts = [('After `fake /mine: loading`, `tap Again`', loading), ('After `fake /mine: empty`', empty), ('After `fake /mine: 500 {"message": "Down"}`, `tap Again`', '"Failed: Down"')]
    steps('answers with one reply after the other', 'fake /mine: loading', 'tap Again', 'fake /mine: empty', 'fake /mine: 500 {"message": "Down"}', 'tap Again', expect=follow(parts))
    steps('lets the server answer again', 'tap Again', expect=(shown('"2 trips"'), '/mine?page=1 200,'), absent=('Answered with made-up replies',))
    steps('finds the request by method, path and query', 'fake GET /mine/{id}/book: 500', 'fake /mine?page=2: 500', 'fake POST mine/*/book: 422 {"message": "Full $1"}', 'tap Book',
          expect=(shown('"2 trips"', 'Not booked', 'Full $1'), '`fake GET /mine/{id}/book: 500` answered nothing: ', '`fake /mine?page=2: 500` answered nothing: ', '/mine/7/book: 422\n'))
    steps('clears the message of an earlier reply', 'fake POST /book: 409 {"message": "Closed"}', 'tap Book', expect=(shown('"2 trips"', 'Not booked', 'Closed'),), absent=('Full $1',))
    steps('reports an exception that follows a reply', 'fake /mine: 200 {"data": {"id": 1}}', 'tap Again', expect=('It now reports:', 'is not a subtype of type', '(lib/mine.dart:'))
    steps('gives a repeated request back to the server', 'fake /mine?page=1: 500', *['tap Again'] * 6, expect=(f'''{shown('"2 trips"')}\nAnswered''', '/mine?page=1: 500 without a body (5 times), left to the server after 5 answers\n', '/mine?page=1 200,'))
    steps('never sends a change it held back', 'fake /book: loading', 'tap Book', expect=(shown('"2 trips"', 'Booking'), '/mine/7/book: loading'))
    steps('fails that change', expect=('- "Not booked"\n',), absent=('"Booking"',))
    check.that('sends no booking to the server', Backend.changed == ['/login'], Backend.changed)
    steps('sends the change itself after its states', 'states POST /mine/*/book: tap Book', 'tap Book', expect=('After `tap Book`', '- new: "Wrong phone"', '/mine/7/book 422,'))
    check.that('sends that one booking', Backend.changed == ['/login', '/mine/7/book'], Backend.changed)
    steps('answers as before the states once they are shown', 'fake POST: {}', 'states POST /: tap Book', 'tap Book', expect=('After `tap Book`', '"Booked"', '/mine/7/book: loading, 500 without a body, offline, 200\n'))
    check.that('holds every change back without a path', Backend.changed == ['/login', '/mine/7/book'], Backend.changed)


def again(steps):
    def shown(title, bus='', metro=''):
        found = [('loading', 'Searching'), ('empty', 'No stops'), ('failed with a 500', 'Failed: badResponse'), ('offline', 'Failed: connectionError'), ('without a fake', '3 stops')]
        return [f'`{title}`, {state}:\n- field "Find a stop", has "cai", focused\n- "Bus", button{bus}\n- "Metro", button{metro}\n- "{text}"\n' for state, text in found]

    steps('types a search again for each state', 'back', 'tap Stops', 'states /stops: enter Find a stop: cai', expect=shown('/stops', bus=', selected'))
    steps('takes back a choice before each state', 'states /stops?kind=Metro: tap Metro', expect=shown('/stops?kind=Metro', metro=', selected'))


def start(project, env, log):
    app = subprocess.Popen(
        ['flutter', '--show-test-device', 'run', '--no-pub', '-d', 'flutter-tester', f"--dart-define=SERVER={env['BACKEND']}"],
        cwd=project, env=env, stdin=subprocess.PIPE, stdout=log.open('w'), stderr=subprocess.STDOUT,
    )
    limit = time.monotonic() + START_LIMIT
    while 'Flutter run key commands' not in log.read_text():
        if app.poll() is not None or time.monotonic() > limit:
            app.kill()
            raise SystemExit(f'The app did not start:\n{log.read_text()}')
        time.sleep(0.5)
    return app


def running(project):
    return subprocess.run(['pgrep', '-f', str(project)], capture_output=True, text=True).stdout.split()


def launch(check, project, env):
    source, main = project / 'lib/counter.dart', project / 'lib/main.dart'
    check('starts the app itself and goes on meanwhile', 'drive_app', 'Starting the app on Flutter test device with `--dart-define SERVER`',
          steps=[f"run -d flutter-tester --dart-define SERVER={env['BACKEND']}"])
    check('says that the app is starting', 'get_runtime_errors', 'The app is still starting on Flutter test device')
    time.sleep(READS_SOURCES)
    source.write_text(re.sub(r"'\w+ \$count'", "'Early $count'", source.read_text()))
    check('waits for it and brings in what changed after Flutter had read the sources', 'drive_app', 'Started the app on Flutter test device with `--dart-define SERVER`.\nHot restarted the app.', '- "Trips"', '"Early 0"', steps=['look'])
    check('uses the one it started', 'drive_app', '"Early 1"', absent=('Started the app',), steps=['tap Early 0'])
    code = main.read_text()
    main.write_text(code.replace('  WidgetsFlutterBinding.ensureInitialized();', "  WidgetsFlutterBinding.ensureInitialized();\n  Future<void>.delayed(const Duration(milliseconds: 500), () => throw StateError('No key was found'));"))
    check('names the reason when the app closes', 'drive_app', 'The app closed by itself. `drive_app` starts it again.', 'Exception: Bad state: No key was found', steps=['look'])
    main.write_text(code)
    check.tools.close()
    limit = time.monotonic() + 15
    while (left := running(project)) and time.monotonic() < limit:
        time.sleep(0.2)
    check.that('closes the app with the session', not left, left)
    check.tools = Tools(project, env)
    main.write_text(code.replace('  WidgetsFlutterBinding.ensureInitialized();', '  WidgetsFlutterBinding.ensureInitialized()'))
    check('names the error of a build', 'drive_app', 'The app could not be started on Flutter test device', "lib/main.dart:23:43: Error: Expected ';' after this.", steps=['run -d flutter-tester', 'look'])
    main.write_text(code)


def main():
    parser = argparse.ArgumentParser(description='Run a small Flutter app on the Flutter tester device and use every tool of the MCP server on it.')
    parser.add_argument('--fetch', action='store_true', help='Permit package downloads for the app; default resolution is offline')
    parser.add_argument('--only', choices=('user', 'own'), help='Check only the app that the user started, or only the one that the server starts')
    options = parser.parse_args()
    for tool in ('flutter', 'node'):
        if not shutil.which(tool):
            raise SystemExit(f'{tool} is not on PATH')
    backend = ThreadingHTTPServer(('127.0.0.1', 0), Backend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='running-app-') as folder:
        project = Path(folder).resolve() / 'running_app'
        shutil.copytree(ROOT / 'tests/fixtures/running-app', project)
        env = {**os.environ, 'BACKEND': f'http://127.0.0.1:{backend.server_port}', 'CLAUDE_PROJECT_DIR': str(project)}
        subprocess.run(['flutter', 'pub', 'get', *([] if options.fetch else ['--offline'])], cwd=project, env=env, check=True, stdout=subprocess.DEVNULL)
        os.environ['CHECKED_PROJECT'] = str(project)
        check = Check(Tools(project, env))
        try:
            if options.only != 'own':
                app = start(project, env, Path(folder) / 'run.log')
                try:
                    drive(check, project)
                    through_dart(check, project, env)
                finally:
                    check.that('the app ran to the end', app.poll() is None, (Path(folder) / 'run.log').read_text()[-3000:])
                    if app.poll() is None:
                        app.communicate(b'q', timeout=60)
            if options.only != 'user':
                launch(check, project, env)
        finally:
            check.tools.close()
    print(f'{check.failed} failed' if check.failed else 'All passed')
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())

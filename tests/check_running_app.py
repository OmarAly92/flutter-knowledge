import argparse
import base64
import contextlib
import hashlib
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

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'tests/fixtures/running-app'
MCP = ROOT / 'plugins/flutter-knowledge/mcp'
SERVER = MCP / 'server.mjs'
STATE_HOOK = ROOT / 'plugins/flutter-knowledge/hooks/app-state.mjs'
START_LIMIT = 240
READS_SOURCES = 5
LONGEST_OF_THE_APP = 20000


class Backend(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    changed, asked = [], []
    rooms = [{'id': 1, 'name': 'Sea view', 'beds': 3, 'rent': 60}, {'id': 2, 'name': 'Garden view', 'beds': 3, 'rent': 50}]

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.asked.append(self.path.split('?')[0])
        if self.path.startswith('/stops'):
            return self.answer(200, {'data': [{'id': 1}, {'id': 2}, {'id': 3}]})
        if self.path.startswith('/mine'):
            return self.answer(200, {'data': [{'id': 1, 'stops': [1, 2]}, {'id': 2, 'stops': []}], 'page': 1})
        if self.path == '/rooms':
            return self.answer(200, {'data': self.rooms})
        if self.path == '/gone':
            return self.answer(404, {'message': 'No such picture'})
        if self.path == '/me':
            isKnown = self.headers.get('authorization') == 'Bearer new'
            return self.answer(200 if isKnown else 401, {'name': 'Mona Ali'} if isKnown else {'message': 'Too old'})
        time.sleep(1.5)
        self.answer(200, {'data': [{'id': number, 'note': None if number > 2 else 'x'} for number in range(5)]})

    def do_POST(self):
        self.changed.append(self.path)
        self.chunks() if self.headers.get('transfer-encoding') == 'chunked' else self.rfile.read(int(self.headers.get('content-length', 0)))
        if self.path == '/session/extend':
            return self.answer(200, {'token': 'new'})
        self.answer(422, {'message': 'Wrong phone', 'access_token': 'answer-secret'})

    def chunks(self):
        while (size := int(self.rfile.readline() or b'0', 16)):
            self.rfile.read(size + 2)
        self.rfile.readline()

    def do_PUT(self):
        self.changed.append(self.path)
        self.rfile.read(int(self.headers.get('content-length', 0)))
        self.answer(200, {})

    def do_PATCH(self):
        room = next(room for room in self.rooms if self.path == f"/rooms/{room['id']}")
        room.update(json.loads(self.rfile.read(int(self.headers.get('content-length', 0)))))
        self.answer(200, room)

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


LISTENS = """import { once } from 'node:events';
const [, mcp, root] = process.argv;
const { LiveApp } = await import(`${mcp}live-app.mjs`);
const { TOUCHES } = await import(`${mcp}app-film.mjs`);
const live = new LiveApp(root);
const [app] = await live.find();
const told = (what) => live.using(app, { touches: TOUCHES }, `touches('${what}')`);
await told('begin');
console.log('listens');
for (const what of ['go on', 'end', 'go on']) {
  await once(process.stdin, 'data');
  console.log(JSON.stringify(await told(what)));
}
process.exit(0);"""


def marks_touches(check, project, env):
    listener = subprocess.Popen(['node', '--input-type=module', '-e', LISTENS, f'{SERVER.parent.as_uri()}/', str(project)], cwd=project, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    started = listener.stdout.readline().strip()

    def heard():
        listener.stdin.write('next\n')
        listener.stdin.flush()
        now, *lines = json.loads(listener.stdout.readline() or '""').split('\n')
        return int(now or 0), [line.split(' ') for line in lines if line]

    begun = time.time() * 1000
    check('is touched at a place while a film listens', 'drive_app', '- "', steps=['tap 200,450', 'look'])
    now, lines = heard()
    near = lambda value, wanted: abs(float(value) - wanted) < 0.002
    kinds = [kind for kind, *_ in lines]
    right = kinds[:1] == ['down'] and kinds[-1:] == ['up'] and near(lines[0][2], 0.25) and near(lines[0][3], 0.75) and lines[0][4] == 'true' and begun <= int(lines[0][5]) <= now <= time.time() * 1000
    check.that('tells a film where and when the app was touched', started == 'listens' and right, f'{started} {begun} {now} {lines}')
    check('is touched again', 'drive_app', '- "', steps=['tap 400,300', 'look'])
    _, lines = heard()
    check.that('tells the last touch too', bool(lines) and near(lines[0][2], 0.5) and near(lines[0][3], 0.5), lines)
    listener.kill()


class Check:
    def __init__(self, tools):
        self.tools = tools
        self.failed = 0
        self.count = 0

    def __call__(self, title, name, *expected, absent=(), within=None, **arguments):
        start = time.monotonic()
        answer = self.tools.ask(name, **arguments)
        took = time.monotonic() - start
        text = '\n'.join(part for part in answer if isinstance(part, str))
        problems = [f'missing: {part}' for part in expected if part not in text] + [f'should not be there: {part}' for part in absent if part in text]
        problems += [f'took longer than {within} seconds'] if within and took > within else []
        self.that(f'{title} ({took:.1f}s)', not problems, '\n'.join([*problems, text]))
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
    commands = {pid: subprocess.run(['ps', '-o', 'command=', '-p', str(pid)], capture_output=True, text=True).stdout for pid in children(check.tools.process.pid)}
    stuck = [pid for pid, command in commands.items() if re.search('mcp.server', command)]
    for pid in stuck:
        os.kill(pid, signal.SIGSTOP)
    check('starts the Dart server again when it stops answering', 'drive_app', '"Trip 1"')
    for pid in stuck:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGCONT)
    limit = time.monotonic() + 10
    while (left := subprocess.run(['ps', '-o', 'pid=', '-p', ','.join(map(str, stuck))], capture_output=True, text=True).stdout.split()) and time.monotonic() < limit:
        time.sleep(0.2)
    check.that('leaves none of the old one behind', stuck and not left, f'{commands}, left: {left}')
    check.tools.close()
    check.tools = direct


def drive(check, project):
    def steps(title, *taken, expect=(), absent=(), **options):
        return check(title, 'drive_app', *expect, absent=absent, steps=list(taken), **options)

    steps('starts with the title', expect=('On the screen now:\n- "Trips"\n',))
    steps('reads the screen', expect=('- "Trips"', '- icon "Filter", button', '- icon "star", tappable', '- "Off", button, disabled', '- "Trip 1", "Archive", each a button', '- It scrolls further down: `read` returns all of it.'))
    steps('does not take a part of a word', 'tap Arch', expect=('Step 1, `tap Arch`: nothing on the screen has that text, and scrolling did not bring it up.',))
    steps('taps the second match', 'tap Archive #2', expect=('"Trip 2 archived"',), absent=('"Trip 1 archived"',))
    steps('scrolls to a row that is not built yet', 'scroll to Trip 47', 'hold Trip 47', expect=('"Trip 47 held"',))
    steps('scrolls by itself to what it holds', 'hold Trip 21', expect=('"Trip 21 held"',))
    steps('goes back up', 'scroll to Trip 1', expect=('"Trip 1"',))
    steps('swipes a row away', 'swipe left Trip 3', expect=('"Removed 3"',))
    steps('opens a sheet and closes it', 'tap Filter', expect=('On the screen now:\n- "Only mine"\n- icon "close", button\n- A sheet, dialog or menu is open over the rest.\n',), absent=('Hidden behind',))
    steps('goes back from a sheet', 'back', absent=('Only mine',))
    steps('minds no number too many in a list that shows all it has', 'tap Filter', 'tap close #2', expect=('Only one thing matches `close`, so `close #2` used that.',), absent=('Only mine',))
    steps('refuses it in a list that goes on', 'tap Trip 4 #2', expect=('Step 1, `tap Trip 4 #2`: only one thing matches `Trip 4`.',))
    steps('says that there is nothing to go back from', 'back', 'tap Dead', expect=('`back` did nothing: this is the first screen.',))
    steps('taps a place', 'tap 788,28', expect=('"Plain icon"',))
    steps('taps an icon by its name', 'back', 'tap star', expect=('"Plain icon"',))
    steps('goes on after a dialog', 'back', 'tap Dead', expect=('"Throw", "Dead", each a button',))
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
    code(steps)
    seats(steps)
    meals(steps)
    routes(steps)
    unlaid(project, steps)
    talk(steps)
    stats(steps)
    steps('waits for an answer', 'back', 'tap Requests', 'tap Load', expect=('"Status 200', 'Requests sent meanwhile:', '/trips?page=1&api_key=(hidden) 200,'), absent=('query-secret',))
    steps('does not wait for a spinner for ever', 'back', 'tap Spinner', expect=('"Please wait"',))
    steps('sends the sign-in', 'back', 'tap Requests', 'tap Sign in', expect=('/login 422,',))
    check('shows what was sent and received', 'http_requests', '"phone":"0100"', '"password":"(hidden, 11 characters)"', '"message":"Wrong phone"', '"access_token":"(hidden, 13 characters)"',
          absent=('body-secret', 'answer-secret', 'header-secret', 'authorization'), find='422')
    check('shortens a list and names its empty fields', 'http_requests', '…3 more. Null or missing in some of the 5: note', find='/trips')
    states(check, steps)
    again(steps)
    truth(steps)
    _, *pictures = steps('takes a picture', 'back', 'tap Count 0', 'tap Count 1', picture=True)
    size = [int.from_bytes(picture[start:start + 4], 'big') for picture in pictures for start in (16, 20)]
    check.that('gives it the size of the screen', size == [800, 600], size)
    fit(check, steps)
    tries_alone(check, project, steps)
    ready_step(check, project, steps)
    design_alone(check, project, steps)
    settings(check, project, steps)
    structure(check, project)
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
    check('restarts', 'hot_reload', 'Hot restarted the app.', restart=True)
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
    check('restarts an app that registers no client', 'hot_reload', 'Hot restarted the app.', restart=True)
    book = '`POST /mine/*/book`'
    steps('shows the states of a change before the app has a client', 'states POST /mine/*/book: tap Mine then tap Book', 'tap Again', expect=(
        f'{book}, offline:\n- icon "Back", button\n- "My trips"\n- "2 trips"\n- "Not booked"\n', '- "connectionError"\n', f'{book}, loading', '"Booking"', f'{book}, failed with a 500', '"badResponse"',
        '/mine/7/book: loading, 500 without a body, each time sent {"tickets":2}\n', '/mine?page=1 200,'))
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
    steps('leaves a field under a sheet alone', 'tap Add a seller', 'enter MM: 7', expect=('Step 2, `enter MM: 7`: a sheet, dialog or menu is open over that field. The field there is "Seller".',))
    steps('counts the fields that nothing lies over', 'enter #1: Omar', 'look', 'back', expect=('- field "Seller", has "Omar"', '- field "MM", has "06"\n- field #3, has "Mona"'))
    steps('goes on with a form below the screen', 'tap My bike', 'enter Gears: 3', 'enter Frame number: 77', 'look', 'enter Brand: Kona',
          expect=('- field after "Gears", has "3"', '- field "Red", empty\n- "Frame number"\n- field "ABC 123", has "77"', '- field after "Brand", has "Kona"'))
    steps('goes back to where the form began', 'back', expect=('- field #3, has "Mona"',))
    steps('taps a bar that the phone draws', 'tap Account', expect=('The phone draws "Account", not Flutter, so this called what its widget does for a tap.', '- native "Home"\n- native "Account", selected\n', '- error widget "Bad state: No picture was chosen"', 'No picture was chosen (lib/profile.dart:'))
    steps('says that only once', 'tap Home', expect=('- native "Home", selected\n',), absent=('The phone draws', 'error widget'))


def code(steps):
    steps('lists a field that the app keeps invisible under what it draws', 'back', 'tap Code', expect=('- field "Invite code", empty, invisible\n',), absent=('field "Gate code"', 'Not there yet'))
    steps('fills it by its label', 'enter Invite code: AB12', expect=('- "A", "B", "1", "2", tappable\n- field "Invite code", has "AB12", invisible, focused\n',))
    steps('finds one that lies under the drawing when it has the focus', 'tap Gate code', 'enter Gate code: 77', expect=('field "Gate code", has "77", invisible, focused\n',))
    steps('names a field once and takes its label as well', 'enter Email: mona@example.com', 'look', expect=('- field "you@example.com", has "mona@example.com", focused\n',), absent=('label "Email"',))
    steps('names a picture that takes taps by its file, and a slider by the text before it', 'back', 'tap Code', 'tap bell', expect=('- "Rung"\n- picture "bell.png", tappable\n- box at 400,', '- slider after "Price", 40 of 0 to 200, set by `drag Price to <value>`\n'), absent=('Not there yet',))
    steps('tells what takes a tap without being a button, and lists a row by its text alone', 'tap Printer', expect=('- "Printing"\n', '\n- "Printer", tappable\n- "Price"\n'), absent=('icon at', '"Printing", tappable'))
    steps('names the handle of a slide button after its text', 'look', expect=('- slide handle "Slide to pay", moved by `swipe right Slide to pay`\n- "Slide to pay"\n',))
    steps('slides it to its end, where it takes a tap', 'swipe right Slide to pay', expect=('- "Paid"\n', 'moved by `swipe left Slide to pay`\n- "Slide to pay", tappable\n'))
    steps('slides it back from a point', 'tap Printer', 'swipe left 772,464', expect=('- "Printing"\n', 'moved by `swipe right Slide to pay`\n'))
    steps('takes a control and its label for one thing', 'tap Sign in', expect=('- "Member"',), absent=('things match',))


def seats(steps):
    start = time.monotonic()
    steps('tells what is chosen when only its color shows it', 'back', 'tap Seats', expect=('- "Seat A1"\n- "A1" in #1D1B20 on #009688, "A2", "A3", "A4", each tappable\n',), absent=('- "Map", "List", "Map"',))
    print(f'    an endless animation is on that screen: {time.monotonic() - start:.1f}s')
    steps('tells that a tap changed only a color', 'look', 'tap A3', 'look', expect=('- "Seat A3"\n', '"A3" in #1D1B20 on #009688'))
    steps('lists a bar once that is drawn in two layers', 'tap Map', expect=('- "Map opened"\n', '- "Map", "List", each tappable'))
    steps('presses a button where nothing covers it', 'tap Book it', expect=('- "Booked"\n',))
    steps('tells a message that is gone before the look', 'tap Hold a seat', 'look', expect=('- Shown for a moment: "Held for you"\n',))
    steps('keeps what lies behind an open menu apart', 'tap Economy', expect=('- "Economy"', '"Business"', '"First"'), absent=('- "Under the menu", button',))
    steps('chooses in the menu', 'tap First', expect=('"First"',), absent=('"Business"',))
    steps('names what lies outside its parent', 'tap News', expect=('- "Read on", button', '- "Not now", button, out of reach outside its parent'))
    steps('says why it can not be tapped', 'tap Not now', expect=('Step 1, `tap Not now`: it lies outside of its parent, as after an overflow, so no touch reaches it.',))
    steps('takes the one that can', 'tap Read on', absent=('"New timetable"',))


def meals(steps):
    steps('opens a page with lists inside', 'back', 'tap Meals', expect=('- "Food"\n- It scrolls further down',))
    steps('scrolls to what the page shows below the edge of the screen', 'tap Breakfast', 'look', expect=('- "Breakfast", "Snack", each a button\n- "Chosen: Breakfast"\n',))
    steps('scrolls a page and a list inside it to one thing', 'tap Lunch', 'look', expect=('- "Chosen: Lunch"\n',), absent=('did not run',))
    steps('finds what a list has not built yet', 'tap Dinner', 'look', expect=('- "Chosen: Dinner"\n',), absent=('did not run',))
    steps('leaves it where it is when the next thing is on the screen too', 'tap Dinner', 'look', expect=('The screen looks the same as before the steps:',))
    steps('moves only the row when the page need not move', 'scroll to Made by hand', 'tap Late', 'look', expect=('- "Notes"\n', '- "Noon", "Late, chosen", each a button\n'))
    steps('moves the page and the row when neither shows it', 'scroll to Chosen: Dinner', 'tap Early', 'look', expect=('- "Early, chosen", "Noon", each a button\n',))
    steps('follows it when the list inside it moves it off the page', 'scroll to Twelve', 'scroll to Hours', 'tap Two', 'look', expect=('- "Two, chosen", button\n- "Four", button\n',))
    steps('scrolls a page with a folding header to its end', 'scroll to The end', expect=('- "The end"\n- It scrolls further up',), absent=('"Food"',))
    steps('scrolls back in both ways', 'tap Snack', 'look', expect=('- "Chosen: Snack"\n',))
    steps('leaves the page where it was when a name is nowhere', 'tap Supper', expect=('nothing on the screen has that text, and scrolling did not bring it up.', '- "Chosen: Snack"\n'))
    steps('lists a box that is only drawn, by the text beside it', expect=('- "Tiny"\n- progress bar, NaN\n- "Oats"\n- box beside "Oats", tappable\n- "Eggs"\n- box beside "Eggs", tappable\n',))
    steps('taps such a box as a checkbox', 'tap checkbox beside "Eggs"', expect=('- "Eggs"\n- "Eaten", tappable\n', '- box beside "Oats", tappable\n'), absent=('"Tiny"',))
    steps('lists a field whose text has no room', 'scroll to grams', expect=('- field "40", empty, no room for its text\n- "grams"',))
    steps('types into it all the same', 'enter 40: 55', expect=('- field "40", has "55", no room for its text, focused\n',))
    steps('goes back up to the header', 'scroll to Food', expect=('- "Food"\n',))
    steps('reads on when a field with the focus is pushed off the page', 'enter More: Less salt', 'tap Water', 'look', expect=('- "Chosen: Water"\n- "Sent: nothing"\n- It scrolls',), absent=('"Oats"', 'field "More"'))
    steps('scrolls to what was pushed off', 'tap checkbox beside "Rice"', expect=('- "Rice"\n- "Eaten", tappable\n',))
    steps('submits that field also when the page does not show it', 'scroll to Chosen: Water', 'submit', expect=('- "Sent: Less salt"\n',))
    steps('reads on when what had the focus is gone', 'tap Lunch', 'tap Take the focus', 'tap Snack', 'look', expect=('- "Chosen: Snack"\n',))
    steps('finds no field to submit then', 'submit', expect=('Step 1, `submit`: no field has the focus.\n', '- "Chosen: Snack"\n'))


def routes(steps):
    steps('opens a screen by the name of its route, with what it needs', "open meal-screen MealChoice('Soup')", 'look', expect=('- "Meal: Soup"\n',))
    steps('says what a route asks for', 'back', 'open meal-screen', expect=('Step 2, `open meal-screen`: `meal-screen` seems to need a `MealChoice` as its argument. Write it behind the name in Dart: `open meal-screen MealChoice(…)`.',))
    steps('says what the screen of a route asks for', 'open late-meal-screen', 'look', expect=("`late-meal-screen` seems to need a `String` as its argument. Write it behind the name in Dart: `open late-meal-screen 'abc'`.\n", '- error widget "type'))
    steps('names the routes close to one that is not there', 'back', 'open meal', expect=('the app has no route `meal`. Close to it: `meal-screen`, `late-meal-screen`.',))
    steps('goes back to the first screen instead of opening it twice', "open meal-screen MealChoice('Soup')", 'tap Meal: Soup', 'open home-screen', 'look', expect=('`home-screen` is the first screen and was open already, so this closed what lay over it. `reopen` opens it anew.\n', '- "Trips"\n'), absent=('Meal: Soup',))
    steps('says what is wrong with an argument', 'open meal-screen MealChoices(1)', expect=("`MealChoices(1)` can't be made: Method not found: 'MealChoices'.",))
    steps('makes an argument out of others that the router does not import', "open meal-screen const MealChoice('Soup (hot)', portion: Portion(3, helping: Helping.large))", 'look', expect=('- "Meal: Soup (hot) for 3, large"\n',))
    steps('names the part of it that is wrong', "open meal-screen MealChoice('Soup', portion: Portion(3, size: 2))", expect=("`Portion(3, size: 2)` can't be made: No named parameter with the name 'size'.",))
    steps('opens the app again in the language that somebody chose', 'back', 'open words-screen', 'tap Nobody is here', 'reopen', 'open words-screen', 'look', expect=('- "لا أحد هنا", button\n',))
    steps('changes it back', 'tap لا أحد هنا', 'reopen', 'open words-screen', 'look', 'back', expect=('- "Nobody is here", button\n', '- "Trips"\n'))


def talk(steps):
    steps('lists what an app paints itself, and does not wait for a reply that nobody reads', 'open talk-screen', 'look', within=5, expect=(
        '- "Talk , opened 0"\n- label "Message 13, sent"\n', '- label "Message 3, sent"\n- label "Message 2, sent"\n- label "Message 1, sent"\n- label "Message 0, sent"\n- It scrolls further up: `read` returns all of it.\n', '/gone 404\n'))
    steps('opens no link that a message starts by itself when it is looked at', 'wait 1 second', 'look', expect=('- "Talk , opened 0"\n',))
    steps('finds older messages above', 'scroll to Message 40', 'hold Message 40', 'look', within=5, expect=('- "Talk about 40, opened 1"\n', '- label "Message 40, sent"\n- label "Message 39, sent"\n', '- It scrolls further up and down: `read` returns all of it.\n'))
    steps('reads the messages on both sides', 'read', expect=(
        '- Further up:\n- label "Message 59, sent"\n', '- label "Message 46, sent"\n- In view:\n- icon "Back", button\n- "Talk about 40, opened 1"\n', '- Further down:\n- label "Message 31, sent"\n', '- label "Message 0, sent"\nNo new'))
    steps('goes back to the newest message', 'scroll down', 'scroll to Message 0', 'scroll down', 'back', expect=('`scroll down` did nothing: it is already at the end.\n', '- "Trips"\n'))


def stats(steps):
    steps('reads on when a widget only has the name of one of Flutter', 'open range-screen', 'look', 'back', expect=(
        '- "From 3 to 7"\n- Not all of it could be read, so look at it once with `picture`.\n', '- "Trips"\n'))
    steps('knows the clock of Flutter from a drawing with its name', 'open stats-screen', 'look', 'back', expect=('- "Stats"\n- "40%"\n- "This week"\n- "Total 7"\n',), absent=('Not all of it',))
    steps('names its states when no request brings them', 'states /totals: open stats-screen', expect=(
        '`emit <state>` shows a state without a request. `StatsCubit` has `GetStatsFailureState(String message)`, `GetStatsLoadingState()`, `GetStatsSuccessState()`.',))
    steps('says which states there are', 'emit GetStatsLostState()', expect=(
        "`GetStatsLostState()` is no state that a cubit on the screen takes: Method not found: 'GetStatsLostState'. `StatsCubit` has `GetStatsFailureState(String message)`, `GetStatsLoadingState()`, `GetStatsSuccessState()`.",))
    steps('says which field a cubit does not have', 'emit GetStatsLoadingState() with sum = 3', expect=("`sum = 3` can't be set on `StatsCubit`: Class 'StatsCubit' has no instance setter 'sum='.",))
    steps('says what a screen may go by that stays the same', 'emit const GetStatsLoadingState()', expect=(
        'The screen stayed the same after `emit const GetStatsLoadingState()`, so it may go by what `StatsCubit` holds: `week`, `stats`. Set that first, as in `emit const GetStatsLoadingState() with stats = null`.\n',))
    steps('shows a state of a cubit that no request brings', "emit GetStatsFailureState('No network')", 'look', 'emit const GetStatsLoadingState() with stats = null', 'look', 'emit StatsCubit: const GetStatsLoadingState() with stats = Stats(9)', 'look',
          'emit const GetStatsLoadingState()', 'back', expect=('- "No network"\n', '- "Counting"\n', '- "Total 9"\n', '`StatsCubit` was in that state already, so this changed nothing.\n'))
    steps('names the states that several cubits share', 'open tours-screen', 'emit', expect=('`ToursCubit` has `GetItemsFailureState(Reason reason)`, `GetItemsLoadingState(int page)`, `GetItemsSuccessState()`.',))
    steps('says what a state is made of', 'emit GetItemsLoadingState()', expect=(
        '`GetItemsLoadingState()` does not compile: Too few positional arguments: 1 required, 0 given. It is made with `GetItemsLoadingState(int page)`.',))
    steps('shows a state that several cubits share', "emit GetItemsFailureState(Reason('No network'))", 'look', 'emit GetItemsLoadingState(1) with items = null', 'look', 'back', expect=('- "No network"\n', '- "Loading page 1"\n', '- "Trips"\n'))


def unlaid(project, steps):
    source = project / 'lib/router.dart'
    before = source.read_text()
    line = before.split('              ListView(')[0].count('\n') + 1
    part = 'part of the screen, not drawn because its layout failed\n'
    reason = f'- Vertical viewport was given unbounded height. (lib/router.dart:{line}:15)'
    steps('says which layout fails on a small phone only', 'open lists-screen', 'fit', 'look', expect=(
        f'On a 320x568 phone with text at 1.3, as before except:\n- new: {part}- gone: "Row", button\nIt now reports:\n{reason}\nWith text at 2: nothing else is cut off or split.\nIt reports the same errors again.\n'
        'In `ar`, as before except:\n- new: icon "رجوع", button\n- gone: icon "Back", button\nIn `ar` on a 320x568 phone',
        'Now: the screen looks the same as before.'))
    source.write_text(before.replace('MediaQuery.sizeOf(context).width > 330', 'false'))
    steps('says which part a failed layout leaves out, and why', 'look', expect=(reason, f'- "Tapped 0", button\n- {part}- "Below"\n'))
    steps('does not wait for a frame that never comes', 'look', within=3, expect=(part,))
    steps('goes on in such an app', 'tap Tapped 0', 'enter Name: Mona', expect=(f'- "Tapped 1", button\n- {part}', 'Step 2, `enter Name: Mona`: no field on the screen has that name'))
    source.write_text(before)
    whole = '- "Tapped 1", button\n- "Row", button\n- "Below"\n'
    steps('reads all of it once the code is right', 'look', expect=('Hot reloaded the app. No runtime errors.\n', whole))
    source.write_text(before.replace('MediaQuery.sizeOf(context).width > 330', 'false'))
    steps('opens such a screen', 'back', 'open lists-screen', 'fit 2', 'look', expect=(reason, part))
    source.write_text(before)
    steps('goes on from there too', 'look', expect=(whole.replace('1', '0'),))
    steps('goes back from there', 'back', expect=('- "Trips"\n',))
    source.write_text(before.replace('MediaQuery.sizeOf(context).width > 330', 'false'))
    steps('opens such a screen without another size', 'open lists-screen', 'look', expect=(reason, part))
    source.write_text(before)
    steps('draws it with the right code', 'look', 'back', expect=(whole.replace('1', '0'), '- "Trips"\n'))
    steps('reads such a screen also while something turns on it', 'open laps-screen', 'look', 'back', within=5, expect=('- progress indicator at 400,300\n', part.replace('failed', 'failed, 2 times'), '- "Trips"\n'))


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
    check.that('gives each its own picture', sizes == [(800, 600), (800, 600), (480, 852), (480, 852), (800, 600), (480, 852), (800, 600)], sizes)
    steps('puts the size and the language back', 'tap Tight', expect=(normal,))
    prompt(check)
    match(steps)
    steps('leaves the screen', 'back', expect=('- "Trips"\n',))
    steps('closes a message that the design does not show', 'tap Mine', 'fake POST /mine/*/book: 409 {"message": "Closed"}', 'tap Book', 'match design/tight.png', 'back', expect=('A snackbar was showing before `match design/tight.png`.', 'After `back`:\n- "Trips"\n'))


def tries_alone(check, project, steps):
    git = lambda *args: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=project, check=True, capture_output=True)
    source = project / 'lib/tight.dart'
    before = source.read_text()
    record = Path(tempfile.gettempdir()) / f"flutter-knowledge-tried-{hashlib.sha256(str(project).encode()).hexdigest()}.json"
    line = before.split("child: const Text('Invite')")[0].count('\n') + 1
    tried = '`tight.dart` changed, so this screen was also tried on a small phone, with large text and in `ar`. What breaks there:\n'
    wide = before.replace("child: const Text('Invite')", "child: const Row(children: [Text('Invite a friend who wants to come along with us')])")
    try:
        git('init', '-q')
        git('add', '-A')
        git('commit', '-qm', 'first')
        steps('opens a screen that nobody changed', 'tap Tight', expect=('"Invite", button',), absent=('was also tried',))
        source.write_text(before + '\n')
        answer = steps('tries a screen by itself once its file changed', 'look', expect=(
            f'No new runtime errors.\n{tried}', '- "A name that is too long for one line of a small phone", cut off (lib/tight.dart:19), on a 320x568 phone with text at 1.3', 'Fix what your change caused, and name what is older in one line instead.'))
        check.that('says the same fault of several sizes once', answer[0].count('too long for one line') == 2, answer[0])
        steps('leaves the screen as it was', 'look', expect=('"Invite", button',), absent=('was also tried',), within=3)
        source.write_text(wide)
        steps('tries it again at once while something was broken', 'look', expect=(tried, f'- A RenderFlex overflowed by', f'(lib/tight.dart:{line}:', 'Still there, as named before: "A name that is too long for one line of a small phone", cut off'), absent=('- "A name that is too long for one line of a small phone", cut off',))
        source.write_text(before + '\n\n')
        steps('says in one line what is left of it', 'look', expect=('"Invite", button', '`tight.dart` changed, so this screen was tried again. Still there, as named before: '), absent=('was also tried',))
        source.write_text(wide)
        steps('rests after a good try', 'look', expect=('"Invite a friend',), absent=('was also tried',), within=4)
        facts = json.loads(record.read_text())
        facts['files']['lib/tight.dart']['at'] -= 200000
        record.write_text(json.dumps(facts))
        source.write_text(wide + '\n')
        steps('tries it again later, and names what came back', 'look', expect=(tried, 'A RenderFlex overflowed by'))
        source.write_text(before)
        steps('goes back', 'back', expect=('- "Trips"\n',), absent=('was also tried',))
    finally:
        source.write_text(before)
        shutil.rmtree(project / '.git', ignore_errors=True)
        record.unlink(missing_ok=True)
    steps('loads the first code again', 'look', expect=('- "Trips"\n',))


def ready_step(check, project, steps):
    git = lambda *args: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=project, check=True, capture_output=True)
    mine, loaders = project / 'lib/mine.dart', project / 'lib/loaders.dart'
    before = {source: source.read_text() for source in (mine, loaders)}
    record = Path(tempfile.gettempdir()) / f"flutter-knowledge-tried-{hashlib.sha256(str(project).encode()).hexdigest()}.json"
    unseen = 'Nobody has seen this screen loading, empty or failed since `mine.dart` changed.'
    try:
        git('init', '-q')
        git('add', '-A')
        git('commit', '-qm', 'first')
        steps('says nothing of a screen that nobody changed', 'tap Mine', 'look', 'back', absent=(unseen,))
        mine.write_text(before[mine] + '\n')
        answer = steps('names the step that shows the states of a changed screen', 'tap Mine', expect=(f'{unseen} The steps `back` and `states /mine: tap Mine` show all three in one call, unless a story of this flow does.',))
        named = re.findall('`([^`]+)`', answer[0].split(unseen)[1].split(' show')[0])
        steps('which does so as it is written', *named, expect=('`/mine`, loading:', '`/mine`, empty', '`/mine`, failed with a 500', '`/mine`, offline', '`/mine`, without a fake'), absent=(unseen,))
        steps('goes back from there', 'back', expect=('- "Trips"\n',))
        mine.write_text(before[mine] + '\n\n')
        steps('says it once a day', 'tap Mine', expect=('- "2 trips"\n',), absent=(unseen,))
        record.unlink(missing_ok=True)
        mine.write_text(before[mine] + '\n')
        steps('names it for a screen that was open before the change', 'look', expect=(f'{unseen} The steps `back` and `states /mine: tap Mine` show',))
        record.unlink(missing_ok=True)
        steps('and after more steps on it', 'back', 'tap Mine', 'tap My trips', 'look', expect=(f'{unseen} The steps `back` and `states /mine: tap Mine` show',))
        record.unlink(missing_ok=True)
        booked = Backend.changed.count('/mine/7/book')
        steps('never names a step that changes something', 'tap Book', expect=('"Wrong phone"', '`states /mine: tap Mine` show'), absent=('tap Book`',))
        check.that('sends that booking once', Backend.changed.count('/mine/7/book') == booked + 1, Backend.changed)
        steps('goes back from it', 'back', expect=('- "Trips"\n',))
        loaders.write_text(before[loaders] + '\n')
        steps('tries a page whose parts only have the names of loaders', 'open loaders-screen', expect=('`loaders.dart` changed, so this screen was also tried', '- "A name that does not fit on one line of a phone", cut off'))
        record.unlink(missing_ok=True)
        steps('waits with a page of bones', 'back', 'open bones-screen', absent=('was also tried',))
        steps('goes back from that', 'back', expect=('- "Trips"\n',))
    finally:
        for source, text in before.items():
            source.write_text(text)
        shutil.rmtree(project / '.git', ignore_errors=True)
        record.unlink(missing_ok=True)
        Backend.changed.clear()
    steps('loads the first code of those screens again', 'look', expect=('- "Trips"\n',))


def design_alone(check, project, steps):
    git = lambda *args: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=project, check=True, capture_output=True)
    source, design, path = project / 'lib/tight.dart', project / 'design/reference/tight.png', 'design/reference/tight.png'
    before = source.read_text()
    kept = project / '.flutter-knowledge/design/matches/design/reference/tight.json'
    records = [Path(tempfile.gettempdir()) / f"flutter-knowledge-{kind}-{hashlib.sha256(str(project).encode()).hexdigest()}.json" for kind in ('tried', 'designs')]
    line = before[:before.index('FilledButton(')].count('\n') + 1
    off = lambda *lines: f'Compared with its design `{path}` as well. Off there, and not before:\n' + ''.join(f'- {one}' for one in lines)

    def becomes(*changes):
        text = before
        for old, new in changes:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        records[0].unlink(missing_ok=True)
        source.write_text(text)

    try:
        git('init', '-q')
        git('add', '-A')
        git('commit', '-qm', 'first')
        design.parent.mkdir(parents=True)
        Image.new('RGB', (780, 1688), 'green').save(design)
        steps('takes the picture of a screen', 'tap Tight', f'match {path}', expect=('does not match',))
        shutil.copy(project / 'build/visual_diff/tight.png', design)
        picture = Image.open(design).convert('RGB')
        fill = '#%02x%02x%02x' % picture.getpixel((390, 1510))
        names = ('Mona 4.9 · 3 orders', 'Reservation', 'We go', 'Nobody is here', 'Invite', 'Wide')
        texts = [{'text': name, 'x': 0, 'y': 40 * index, 'right': 40, 'bottom': 40 * index + 16, 'lines': 1, 'size': 14, 'weight': 400, 'color': '', 'line': 20} for index, name in enumerate(names)]
        design.with_suffix('.json').write_text(json.dumps({'width': 390, 'height': 844, 'scale': 2, 'texts': texts, 'boxes': [{'kind': 'box', 'x': 0, 'y': 744, 'w': 390, 'h': 100, 'fill': fill, 'radius': [50] * 4}]}))
        for record in records:
            record.unlink(missing_ok=True)
        source.write_text(before + '\n')
        first = steps('finds the design of a changed screen by its texts', 'look', expect=(f'This screen has a design, `{path}`, and differs from it in ', f' places. `match {path}` names them.'))
        check.that('says nothing of it before a change', 'Compared with its design' not in first[0], first[0])
        (project / '.flutter-knowledge').mkdir(exist_ok=True)
        steps('keeps what an asked comparison leaves', f'match {path}', expect=(f'`match {path}`: ',))
        check.that('keeps it in the folder of the plugin', kept.exists() and json.loads(kept.read_text())['left'], kept)
        becomes(("'Mona 4.9 · 3 orders'),", "'Mona 4.9 · 3 orders', style: const TextStyle(fontWeight: FontWeight.w700)),"))
        steps('tells only what the change broke', 'look', expect=(off('"Mona 4.9 · 3 orders": ', 'Mend what your change caused. ')[:-len('- Mend what your change caused. ')], 'weight 700 instead of 400'), absent=('"We go":', 'Box '))
        becomes(('onPressed: () {},', "onPressed: () {}, style: FilledButton.styleFrom(backgroundColor: const Color(0xFF0F766E)),"))
        steps('names a box in another color with its line', 'look', expect=(off(f'Box 390x100 at 0,744 (lib/tight.dart:{line}): fill #0f766e instead of {fill}\n'),), absent=('weight 700',))
        steps('keeps it when that is meant', f'match {path} as it is', expect=('All of this is kept as meant',))
        records[1].unlink(missing_ok=True)
        becomes(('onPressed: () {},', "onPressed: () {}, style: FilledButton.styleFrom(backgroundColor: const Color(0xFF0F766E)), "))
        steps('says no more about what is meant', 'look', absent=('Compared with its design', 'This screen has a design'))
        answer = steps('leaves it out of an asked comparison', f'match {path}', expect=(' meant, as decided before.',), absent=('Box 390x100',))
        check.that('has nothing else to fix', 'still to fix' not in answer[0], answer[0])
        source.write_text(before)
        steps('goes back from that screen', 'back', expect=('- "Trips"\n',))
    finally:
        source.write_text(before)
        shutil.rmtree(project / '.git', ignore_errors=True)
        shutil.rmtree(project / 'design/reference', ignore_errors=True)
        shutil.rmtree(project / '.flutter-knowledge', ignore_errors=True)
        for record in records:
            record.unlink(missing_ok=True)
    steps('loads the first code of it again', 'look', expect=('- "Trips"\n',))


def settings(check, project, steps):
    source = project / 'lib/tight.dart'
    before = source.read_text()
    told = "Text('${MediaQuery.platformBrightnessOf(context).name}, ${WidgetsBinding.instance.platformDispatcher.locale.languageCode}')"
    try:
        source.write_text(before.replace("const Text('Invite')", told))
        answer = steps('shows the look and the language of the phone', 'tap Tight', expect=('"light, ',))
        usual = re.search(r'"(light, \w+)"', answer[0])[1]
        other = 'de' if usual.endswith('ar') else 'ar'
        steps('makes the phone dark and gives it another language', 'dark', 'look', f'language {other}-EG', 'light', 'look', 'dark', expect=(f'"dark, {usual[7:]}"', f'"light, {other}"', f'"dark, {other}"'))
        steps('gives both back when the call ends', 'look', expect=(f'"{usual}"',))
        steps('keeps both when the app starts anew', 'dark', f'language {other}', 'reopen', 'tap Tight', expect=(f'"dark, {other}"',))
        steps('gives them back after that too', 'look', expect=(f'"{usual}"',))
        steps('saves a picture for the user', 'save tight.png', expect=('Saved build/pictures/tight.png, ',))
        with Image.open(project / 'build/pictures/tight.png') as picture:
            check.that('in the full size of the screen', picture.size[0] >= 800 and len(picture.convert('RGB').getcolors(1 << 20)) > 20, picture.size)
    finally:
        source.write_text(before)
    steps('loads the usual code again', 'back', 'tap Count 0', 'tap Count 1', expect=('- "Trips"\n', '"Count 2"'))


STRUCTURE = '''import 'package:flutter/material.dart' as m;
import 'package:flutter/widgets.dart';

abstract class AppBase extends StatelessWidget {
  const AppBase({super.key});
}

class TripItem extends AppBase {
  const TripItem({super.key});

  Widget _one() => const SizedBox();
  TripItem _two() => const TripItem();
  _three() => const Padding(padding: EdgeInsets.zero);
  m.Text? _four() => null;
  List<Widget> get _five => [];
  String _six() => 'Widget';
  void _open() => m.showDialog<void>(context: throw 1, builder: (_) => const Text(''));
  _opens() => m.showDialog<void>(context: throw 1, builder: (_) => const Text(''));
  static Map<String, Widget> get _map => {};
  _insets() => const EdgeInsets.all(4);
  _day() => DateTime(2027);
  List<m.DropdownMenuItem<int>> _items() => [];
  TripList _list() => TripList();
  _maybe(bool isIt) {
    if (isIt) {
      return const Text('');
    }
    return null;
  }

  Widget
      _far(
    int count,
  ) =>
          const Text('');
  Future<Widget> _later() async => const Text('');

  @override
  Widget build(BuildContext context) => _one();
}

class TripList extends ListBase {}

class ListBase<T extends Object> extends StatefulWidget {
  const ListBase({super.key});

  @override
  State<ListBase<T>> createState() => throw 1;
}

class Row2<T extends Widget> {
  T? _of(T one) => one;
  PreferredSizeWidget? get _bar => null;
}
'''


def structure(check, project):
    source = project / 'lib/structure.dart'
    source.write_text(STRUCTURE)
    code = f'''
        const {{ openFacts }} = await import('{(MCP / 'analysis.mjs').as_uri()}');
        console.log(JSON.stringify(await openFacts('{project}', ['lib/structure.dart'], {{ timeout: 120000 }})));
    '''
    try:
        start = time.monotonic()
        done = subprocess.run(['node', '--input-type=module', '-e', code], cwd=project, text=True, capture_output=True, timeout=180)
        facts = (json.loads(done.stdout or 'null') or {}).get('lib/structure.dart')
        if facts is None:
            return check.that('asks the analyzer, which needs room in the memory', 'null' in done.stdout, done.stderr)
        widgets = [one['name'] for one in facts['members'] if 'Widget' in one['above']]
        check.that(f'the analyzer tells which members return a widget ({time.monotonic() - start:.1f}s)', widgets == ['_one', '_two', '_three', '_four', '_five', '_items', '_list', '_maybe', '_far', 'build', '_bar'], widgets)
        check.that('which class is one, also through one of the project', [(one['name'], 'Widget' in one['above']) for one in facts['classes']] == [('AppBase', True), ('TripItem', True), ('TripList', True), ('ListBase', True), ('Row2', False)], facts['classes'])
        check.that('and what overrides another', [one['name'] for one in facts['members'] if one['isOverride']] == ['build', 'createState'], facts['members'])
    finally:
        source.unlink()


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

    def shows(*texts, **more):
        design.with_suffix('.json').write_text(json.dumps({'width': 390, 'height': 844, 'scale': 2, 'texts': texts, **more}))

    shows(drawn('Mona 4.9 · 3 orders', 0, 0, 10, size=30, weight=700), drawn('Nothing here', 0, 0, 10), drawn('We go', 120, 300, 148, lines=2))
    steps('finds the same screen again and names what is off', 'match design/tight.png', 'look', expect=(
        ', 0.00 % of the pixels differ', ' still to fix', 'Space above "Mona 4.9 · 3 orders": ', '- "Mona 4.9 · 3 orders": size 14 instead of 30, weight 400 instead of 700',
        '- "We go": 1 lines instead of 2\n- Not on the screen: "Nothing here"\nNow: the screen looks the same as before.\n'))
    picture = Image.open(design).convert('RGB')
    fill = '%02x%02x%02x' % picture.getpixel((390, 1510))
    ImageDraw.Draw(picture).rectangle((0, 1488, 779, 1687), fill='#0f766e')
    picture.save(design)
    code = (project / 'lib/tight.dart').read_text()
    line = code[:code.index('FilledButton(')].count('\n') + 1
    shows(drawn('We go', 120, 300, 148, lines=2), boxes=[{'kind': 'box', 'x': 0, 'y': 744, 'w': 390, 'h': 100, 'fill': '#0f766e', 'radius': [50] * 4}])
    steps('names a box in another color with its line in the code', 'match design/tight.png', expect=(f'- Box 390x100 at 0,744 (lib/tight.dart:{line}): fill #{fill} instead of #0f766e',))
    steps('draws a sheet over a page', 'back', 'tap Filter', 'match design/tight.png', expect=('`match design/tight.png`: ',))
    sheet = Image.open(project / 'build/visual_diff/tight.png').convert('RGB')
    ImageDraw.Draw(sheet).rectangle((0, 200, 779, 900), fill='#b91c1c')
    sheet.save(design)
    page = {**drawn('Trips', 200, 400, 240, size=30), 'behind': True}
    shows(page, drawn('Only mine', 16, 790, 80), front=[[0, 780, 390, 844]], sheet=[0, 700, 390, 844], boxes=[{'kind': 'box', 'x': 0, 'y': 780, 'w': 390, 'h': 64, 'fill': '#ffffff'}], barrier='#0f172a73')
    steps('compares only what lies over the page', 'match design/tight.png', 'back', 'tap Tight', expect=(
        ', 0.00 % of the pixels differ', '- Only what lies over the page was compared, from 0,780 to 390,844: the page behind has a design of its own.\n', '- "Only mine": ', '- What lies over the page is 390x', ' instead of 390x144 at 0,700\n', '- The page behind is dimmed with #0000008a instead of #0f172a73\n'), absent=('"Trips": ', '"Trips" ', 'of the page behind is dimmed, not all'))


def states(check, steps):
    def shown(status, booking='Not booked', *messages):
        return '\n'.join([f'\n- icon "Back", button\n- "My trips"\n- {status}\n- "{booking}"\n- "Again", button\n- "Book", button\n- "Resend", button', *(f'- "{message}"' for message in messages)])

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
    steps('opens it once more for each state', 'back', expect=('- "Trips"\n', '"Mine", "Stops"'))
    steps('starts the app again for each state', 'states /mine: reopen then tap Mine', expect=follow(parts))
    steps('shows the states of a change', 'states POST /mine/*/book: tap Book', expect=(f'`POST /mine/*/book`, loading:{shown(parts[-1][1], "Booking")}', f'`POST /mine/*/book`, failed with a 500:{shown(parts[-1][1], "Not booked", "badResponse")}', '- new: "connectionError"\n- gone: "badResponse"', '/mine/7/book: loading, 500 without a body, offline, each time sent {"tickets":2}\n'))
    steps('says when the screen keeps what it loaded', 'states /mine: tap My trips', expect=('Step 1, `states /mine: tap My trips`: the app sent no request that matches `/mine` after `tap My trips`.', 'Try `states /mine: reopen then tap My trips`, with the steps that lead here after `reopen`.'))
    steps('starts afresh', 'back', 'tap Mine', expect=(shown(parts[-1][1]),))
    parts = [('After `fake /mine: loading`, `tap Again`', loading), ('After `fake /mine: empty`', empty), ('After `fake /mine: 500 {"message": "Down"}`, `tap Again`', '"Failed: Down"')]
    steps('answers with one reply after the other', 'fake /mine: loading', 'tap Again', 'fake /mine: empty', 'fake /mine: 500 {"message": "Down"}', 'tap Again', expect=follow(parts))
    steps('lets the server answer again', 'tap Again', expect=(shown('"2 trips"'), '/mine?page=1 200,'), absent=('Answered with made-up replies',))
    steps('finds the request by method, path and query', 'fake GET /mine/{id}/book: 500', 'fake /mine?page=2: 500', 'fake POST mine/*/book: 422 {"message": "Full $1"}', 'tap Book',
          expect=(shown('"2 trips"', 'Not booked', 'Full $1'), '`fake GET /mine/{id}/book: 500` answered nothing: ', '`fake /mine?page=2: 500` answered nothing: ', '/mine/7/book: 422, sent {"tickets":2}\n'))
    steps('clears the message of an earlier reply', 'fake POST /book: 409 {"message": "Closed"}', 'tap Book', expect=(shown('"2 trips"', 'Not booked', 'Closed'),), absent=('Full $1',))
    steps('reports an exception that follows a reply', 'fake /mine: 200 {"data": {"id": 1}}', 'tap Again', expect=('It now reports:', 'is not a subtype of type', '(lib/mine.dart:'))
    steps('gives a repeated request back to the server', 'fake /mine?page=1: 500', *['tap Again'] * 6, expect=(f'''{shown('"2 trips"')}\nAnswered''', '/mine?page=1: 500 without a body (5 times), left to the server after 5 answers\n', '/mine?page=1 200,'))
    steps('never sends a change it held back', 'fake /book: loading', 'tap Book', expect=(shown('"2 trips"', 'Booking'), '/mine/7/book: loading'))
    steps('fails that change', expect=('- "Not booked"\n',), absent=('"Booking"',))
    steps('keeps it back when the app repeats it', 'tap Resend', expect=('"connectionError"', '/mine/7/book: offline again, since the app repeated the request that got it, sent {"tickets":2}\n'))
    steps('gives a repeat the reply of the call before', 'fake POST /book: 503 {"message": "Busy"}', 'tap Resend', expect=('"Busy"', '/mine/7/book: 503, sent {"tickets":2}\n'))
    steps('names it each time', 'tap Resend', 'tap Resend', expect=('"Busy"', '/mine/7/book: 503 again, since the app repeated the request that got it (2 times), each time sent {"tickets":2}\n'))
    steps('gives a repeat a new reply', 'fake POST /book: {}', 'tap Resend', expect=('"Booked"', '/mine/7/book: 200, sent {"tickets":2}\n'), absent=('"Busy"', 'again, since'))
    check.that('sends no booking to the server', Backend.changed == ['/login'], Backend.changed)
    steps('sends the change itself after its states', 'states POST /mine/*/book: tap Book', 'tap Book', expect=('After `tap Book`', '- new: "Wrong phone"', '/mine/7/book 422,'))
    check.that('sends that one booking', Backend.changed == ['/login', '/mine/7/book'], Backend.changed)
    steps('answers as before the states once they are shown', 'fake POST: {}', 'states POST /: tap Book', 'tap Book', expect=('After `tap Book`', '"Booked"', '/mine/7/book: loading, 500 without a body, offline, 200, each time sent {"tickets":2}\n'))
    check.that('holds every change back without a path', Backend.changed == ['/login', '/mine/7/book'], Backend.changed)


def again(steps):
    def shown(title, bus='', metro=''):
        found = [('loading', 'Searching'), ('empty', 'No stops'), ('failed with a 500', 'Failed: badResponse'), ('offline', 'Failed: connectionError'), ('without a fake', '3 stops')]
        return [f'`{title}`, {state}:\n- field "Find a stop", has "cai", focused\n- "Bus", button{bus}\n- "Metro", button{metro}\n- "{text}"\n' for state, text in found]

    steps('types a search again for each state', 'back', 'tap Stops', 'states /stops: enter Find a stop: cai', expect=shown('/stops', bus=', selected'))
    steps('takes back a choice before each state', 'states /stops?kind=Metro: tap Metro', expect=shown('/stops?kind=Metro', metro=', selected'))


def truth(steps):
    old = '/rooms` has `beds` 2 instead of 3 for "Sea view", and the app has not asked again.'
    steps('names what the screen before still shows after a change', 'back', 'open rooms-screen', 'tap Sea view', 'enter Beds: 2', 'enter Rent: 80.4', 'tap Save', expect=(
        '- "Sea view", "3 beds"', 'Typed "80.4" into "Rent", and PATCH 127.0.0.1:', '/rooms/1 sent `rent: 804`.', 'This screen is older than `PATCH 127.0.0.1:', old))
    steps('says it once', 'look', absent=('This screen is older',))
    steps('is content once the app asked again', 'tap Reload', 'tap Garden view', 'enter Beds: 4', 'enter Rent: 80', 'tap Save', 'tap Reload', 'back', expect=('- "Trips"\n',), absent=('This screen is older', 'Typed "'))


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
    found = subprocess.run(['pgrep', '-fl', str(project)], capture_output=True, text=True).stdout.splitlines()
    return [line for line in found if 'analysis-keeper' not in line]


def launch(check, project, env):
    source, main = project / 'lib/counter.dart', project / 'lib/main.dart'
    shutil.copy(APP / 'lib/main.dart', main)
    check('starts the app itself and goes on meanwhile', 'drive_app', 'Starting the app on Flutter test device with `--dart-define SERVER --dart-define SHARES`',
          steps=[f"run -d flutter-tester --dart-define SERVER={env['BACKEND']} --dart-define SHARES=true"])
    check('says that the app is starting', 'get_runtime_errors', 'The app is still starting on Flutter test device')
    time.sleep(READS_SOURCES)
    source.write_text(re.sub(r"'\w+ \$count'", "'Early $count'", source.read_text()))
    check('waits for it and brings in what changed after Flutter had read the sources', 'drive_app', 'Started the app on Flutter test device with `--dart-define SERVER --dart-define SHARES`.\nHot restarted the app.', '- "Trips"', '"Early 0"', steps=['look'])
    check('uses the one it started', 'drive_app', '"Early 1"', absent=('Started the app',), steps=['tap Early 0'])
    check('restarts an app that would get its closed state owner back', 'drive_app', '`reopen` restarted the app, because opening this app again closes `VisitsCubit`', '"Early 0"', steps=['reopen', 'look'])
    check('goes on in it', 'drive_app', '"Early 1"', absent=('restarted',), steps=['tap Early 0'])
    run = f"run -d flutter-tester --dart-define SERVER={env['BACKEND']} --dart-define SHARES=true"
    saved = ('tap Sea view', 'enter Beds: 5', 'enter Rent: 60', 'tap Save')
    old = 'by seller: `GET 127.0.0.1:'
    marks_touches(check, project, env)
    check('films no app on the test device', 'drive_app', '`record` films a simulator, an emulator or an Android phone, and this app runs on none of them.', steps=['record nothing', 'reopen', 'look'])
    check('gives a second person a phone of their own', 'drive_app', 'As seller, on Flutter test device:', '\nAs buyer, on Flutter test device:\nStarted the app on Flutter test device', steps=['as seller: open rooms-screen', f'as buyer: {run}', 'open rooms-screen'])
    check('says when the screen of the other stays old', 'drive_app', 'Nothing changed here by itself within 4 seconds of `PATCH', 'This screen is older than `PATCH', old, '`beds` 5 instead of', steps=[f'as seller: {saved[0]}', *saved[1:], 'as buyer: look'])
    check('and when it changes by itself', 'drive_app', 'By itself, after `PATCH', '"Sea view", "7 beds"', absent=(old,), steps=['as buyer: tap Follow', f'as seller: {saved[0]}', 'enter Beds: 7', *saved[2:], 'as buyer: look'])
    code = source.read_text()
    source.write_text(code.replace("'Early $count'", "'Soon $count'"))
    check('also when the same call brings in new code', 'drive_app', 'Hot reloaded the app', 'By itself, after `PATCH', '"Sea view", "6 beds"', steps=[f'as seller: {saved[0]}', 'enter Beds: 6', *saved[2:], 'as buyer: look'])
    source.write_text(code)
    check('goes on alone on the first phone', 'drive_app', '"Early 1"', steps=['back', 'back', 'look'])
    changed = list(Backend.changed)
    check('goes round the app alone', 'drive_app', '- error after `tap Wide` on "Trips": A RenderFlex overflowed', 'lib/main.dart:', '`tap Dead` on "Trips"', 'held back with a made-up refusal', '- seen: "Trips"', absent=('reached the server',), steps=['explore 2 minutes'])
    check.that('and sends none of its changes to the server', Backend.changed == changed, Backend.changed)
    check('lets the app renew its session on the way', 'drive_app', '`explore 5 s`: ', 'no change to hold back', absent=('sign in',), steps=['open me-screen', 'explore 5 s'])
    check.that('with the request that it has for this', {*Backend.changed[len(changed):]} == {'/session/extend'}, Backend.changed)
    text = source.read_text()
    breaks = threading.Timer(4, lambda: source.write_text(text.replace("'Early", "WRONG 'Early")))
    breaks.start()
    check('keeps what it found when the code is broken at the end', 'drive_app', '- seen: "', 'it could not start the app anew: the app has to be restarted to open it again, and it refused that because the project does not compile: ', steps=['explore 8 s'])
    breaks.join()
    source.write_text(text)
    check('and starts it anew before anything else', 'drive_app', '`explore` had left the app cut off from its server, so this started it anew first.', '"Early 0"', steps=['look'])
    changed = list(Backend.changed)
    check('closes an app that keeps a change for later', 'drive_app', 'which sends `POST /shares`', 'the app keeps what it could not send and tries again as soon as it starts: `POST /notes`', 'So the app is closed now.', steps=['open notes-screen', 'explore 5 s'])
    check('and says so before it starts it again', 'drive_app', '`explore` closed this app', '`POST /notes`', steps=['look'])
    check.that('without sending it until then, nor what an isolate of the app sent', Backend.changed == changed, Backend.changed)
    check('and then starts it as it is', 'drive_app', 'Started the app', '- "Trips"', steps=['look'])
    check.that('which sends what it kept', {*Backend.changed[len(changed):]} == {'/notes'}, Backend.changed)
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
    line = code[:code.index('ensureInitialized();')].count('\n') + 1
    check('names the error of a build', 'drive_app', 'The app could not be started on Flutter test device', f"lib/main.dart:{line}:43: Error: Expected ';' after this.", steps=['run -d flutter-tester', 'look'])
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
        shutil.copytree(APP, project)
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
        log = project / '.flutter-knowledge/logs/feedback.jsonl'
        faults = [one for one in map(json.loads, log.read_text().splitlines()) if one.get('kind') == 'bug'] if log.exists() else []
        check.that('no tool failed without a word', not faults, json.dumps(faults, indent=1)[:3000])
    print(f'{check.failed} failed' if check.failed else 'All passed')
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())

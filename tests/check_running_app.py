import argparse
import base64
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'plugins/flutter-knowledge/mcp/server.mjs'
START_LIMIT = 240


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
    def __init__(self, project, env):
        self.process = subprocess.Popen(['node', str(SERVER)], cwd=project, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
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

    def __call__(self, title, name, *expected, absent=(), **arguments):
        start = time.monotonic()
        answer = self.tools.ask(name, **arguments)
        text = '\n'.join(part for part in answer if isinstance(part, str))
        problems = [f'missing: {part}' for part in expected if part not in text] + [f'should not be there: {part}' for part in absent if part in text]
        self.that(f'{title} ({time.monotonic() - start:.1f}s)', not problems, '\n'.join([*problems, text]))
        return answer

    def that(self, title, holds, details=''):
        self.failed += not holds
        print(f'ok  {title}' if holds else f'FAIL  {title}\n{details}', flush=True)


def children(pid):
    found = [int(child) for child in subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True).stdout.split()]
    return found + [deeper for child in found for deeper in children(child)]


def freeze(check, steps):
    stuck = children(check.tools.process.pid)
    for pid in stuck:
        os.kill(pid, signal.SIGSTOP)
    steps('starts the Dart server again when it stops answering', expect=('"Trip 1"',))
    for pid in stuck:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGCONT)
    limit = time.monotonic() + 10
    while (left := subprocess.run(['ps', '-o', 'pid=', '-p', ','.join(map(str, stuck))], capture_output=True, text=True).stdout.split()) and time.monotonic() < limit:
        time.sleep(0.2)
    check.that('leaves none of the old one behind', stuck and not left, f'{stuck}, left: {left}')


def drive(check, project):
    def steps(title, *taken, expect=(), absent=(), **options):
        return check(title, 'drive_app', *expect, absent=absent, steps=list(taken), **options)

    steps('starts with the title', expect=('On the screen now:\n- "Trips"\n',))
    steps('reads the screen', expect=('- "Trips"', '- icon "Filter", button', '- icon at ', '- "Off", button, disabled', '- "Trip 1"', '- "Archive", button', '- It scrolls further down.'))
    steps('does not take a part of a word', 'tap Arch', expect=('Step 1, `tap Arch`: nothing on the screen has that text. The screen scrolls further down, so try `scroll to Arch` before it.',))
    steps('taps the second match', 'tap Archive #2', expect=('"Trip 2 archived"',), absent=('"Trip 1 archived"',))
    steps('scrolls to a row that is not built yet', 'scroll to Trip 47', 'hold Trip 47', expect=('"Trip 47 held"',))
    steps('goes back up', 'scroll to Trip 1', expect=('"Trip 1"',))
    steps('swipes a row away', 'swipe left Trip 3', expect=('"Removed 3"',))
    steps('opens a sheet and closes it', 'tap Filter', expect=('On the screen now:\n- "Only mine"\n', 'Covered, clipped or not taking touches: "Trips"'))
    steps('goes back from a sheet', 'back', absent=('Only mine',))
    screen = steps('says that there is nothing to go back from', 'back', 'tap Dead', expect=('Step 1, `back`: there is no screen', 'The step after it did not run.'))
    place = next(line.removeprefix('- icon at ') for line in screen[0].splitlines() if line.startswith('- icon at '))
    steps('taps a place', f'tap {place}', expect=('"Plain icon"',))
    steps('says when nothing changed', 'back', 'tap Dead', expect=('- "Dead", button',))
    steps('notices a button that does nothing', 'tap Dead', expect=('The screen looks the same as before the steps:',))
    steps('counts rebuilds', 'tap Count 0', 'tap Count 1', rebuilds=True, expect=('"Count 2"', 'Widgets rebuilt meanwhile:', '- Text, 2 times (lib/counter.dart:17)'), absent=('HomeScreen',))
    steps('reports an exception with its line', 'tap Throw', expect=('It now reports:', 'No trip is selected (lib/main.dart:'))
    steps('reports an overflow', 'tap Wide', expect=('overflowed by', 'lib/main.dart:'))
    steps('fills a form', 'back', 'tap Add trip', 'tap Save', 'scroll to Name', expect=('"Write a name"', 'field "Password", empty', 'field "Date", empty, read-only'), absent=('used "Not saved"',))
    steps('types by label and by the text above', 'enter Name: Cairo $1 "x" رحلة', 'enter Phone: 0100', 'submit', expect=('has "Cairo $1 "x" رحلة"', 'has "0100"'))
    steps('reports an exception from a field', 'enter Phone: !', expect=('It now reports:', 'Not a phone number (lib/main.dart:'))
    steps('submits the focused field', 'enter name: Giza', 'submit', expect=('"Saved Giza"',))
    steps('leaves a hidden field to the user', 'enter Password: x', expect=('it is for the user to fill in',))
    steps('taps a link inside a text', 'tap terms', expect=('"Terms opened"', '`tap terms` used "By saving'))
    steps('turns a switch', 'tap Notify me', expect=('- switch "Notify me", on',), absent=('- "Notify me"',))
    steps('explains an unknown step', 'press Save', expect=('it is not a step this tool knows', '`tap <text>`'))
    steps('waits for an answer', 'back', 'tap Requests', 'tap Load', expect=('"Status 200', 'Requests sent meanwhile:', '/trips?page=1&api_key=(hidden) 200,'), absent=('query-secret',))
    steps('does not wait for a spinner for ever', 'back', 'tap Spinner', expect=('"Please wait"',))
    steps('sends the sign-in', 'back', 'tap Requests', 'tap Sign in', expect=('/login 422,',))
    check('shows what was sent and received', 'http_requests', '"phone":"0100"', '"password":"(hidden, 11 characters)"', '"message":"Wrong phone"', '"access_token":"(hidden, 13 characters)"',
          absent=('body-secret', 'answer-secret', 'header-secret', 'authorization'), find='422')
    check('shortens a list and names its empty fields', 'http_requests', '…3 more. Null or missing in some of the 5: note', find='/trips')
    states(check, steps)
    _, *pictures = steps('takes a picture', 'back', 'tap Count 0', 'tap Count 1', picture=True)
    size = [int.from_bytes(picture[start:start + 4], 'big') for picture in pictures for start in (16, 20)]
    check.that('gives it the size of the screen', size == [800, 600], size)
    check('finds the code behind a text', 'widget_inspector', 'TextButton lib/counter.dart:15\nText "Count 2" :17', find='Count')
    source = project / 'lib/counter.dart'
    source.write_text(source.read_text().replace("'Count $count'", "'Total $count'"))
    check('reloads a change', 'hot_reload', 'Hot reloaded the app. No runtime errors.')
    steps('keeps the state', expect=('"Total 2"',))
    check('restarts', 'hot_restart', 'Hot restarted the app.')
    steps('starts again', expect=('"Total 0"',))
    steps('opens the first screen again', 'tap Total 0', 'tap Add trip', 'reopen', expect=('- "Trips"\n', '"Total 0"', '"Trip 1"'), absent=('New trip',))
    freeze(check, steps)


def states(check, steps):
    def shown(status, booking='Not booked', *messages):
        return '\n'.join([f'\n- icon "Back", button\n- "My trips"\n- {status}\n- "{booking}"\n- "Again", button\n- "Book", button', *(f'- "{message}"' for message in messages)])

    def follow(parts):
        titles = [title for title, _ in parts]
        states = [status for _, status in parts]
        changes = [f'{title}, as before except:\n- new: {new}\n- gone: {old}' for title, new, old in zip(titles[1:], states[1:], states)]
        return [f'{titles[0]}:{shown(states[0])}', *changes]

    loading, empty, offline = 'progress indicator at 40,74', '"No trips yet"', '"Failed: connectionError"'
    steps('says that there is no client to answer for yet', 'back', 'fake /mine: 500', expect=('Step 2, `fake /mine: 500`: the app has made no `dio` client yet.',))
    parts = [('`/mine`, loading', loading), ('`/mine`, empty', empty), ('`/mine`, failed with a 500', '"Failed: badResponse"'), ('`/mine`, offline', offline), ('`/mine`, without a fake', '"2 trips"')]
    answer = steps('shows a screen in every state with one step', 'states /mine: tap Mine', picture=True,
                   expect=[*follow(parts), '/mine?page=1: loading, its list emptied, 500 without a body, offline\n', '/mine?page=1 200,'])
    kinds = [type(part) for part in answer]
    check.that('puts its own picture after each state', kinds == [str, bytes] * len(parts) + [str] and len(set(answer)) == len(answer), kinds)
    steps('opens it once more for each state', 'back', expect=('- "Trips"\n', '"Mine", button'))
    steps('starts the app again for each state', 'states /mine: reopen then tap Mine', expect=follow(parts))
    steps('shows the states of a change', 'states POST /mine/*/book: tap Book', expect=(f'`POST /mine/*/book`, loading:{shown(parts[-1][1], "Booking")}', f'`POST /mine/*/book`, failed with a 500:{shown(parts[-1][1], "Not booked", "badResponse")}', '- new: "connectionError"\n- gone: "badResponse"', '/mine/7/book: loading, 500 without a body, offline\n'))
    steps('says when the screen keeps what it loaded', 'states /mine: tap My trips', expect=('Step 1, `states /mine: tap My trips`: the app sent no request that matches `/mine` after `tap My trips`.', 'Try `states /mine: reopen then tap My trips`.'))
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
    steps('fails that change', expect=(shown('"2 trips"', 'Not booked', 'connectionError'),))
    check.that('sends no booking to the server', Backend.changed == ['/login'], Backend.changed)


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


def main():
    parser = argparse.ArgumentParser(description='Run a small Flutter app on the Flutter tester device and use every tool of the MCP server on it.')
    parser.add_argument('--fetch', action='store_true', help='Permit package downloads for the app; default resolution is offline')
    fetch = parser.parse_args().fetch
    for tool in ('flutter', 'node'):
        if not shutil.which(tool):
            raise SystemExit(f'{tool} is not on PATH')
    backend = ThreadingHTTPServer(('127.0.0.1', 0), Backend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='running-app-') as folder:
        project = Path(folder).resolve() / 'running_app'
        shutil.copytree(ROOT / 'tests/fixtures/running-app', project)
        env = {**os.environ, 'BACKEND': f'http://127.0.0.1:{backend.server_port}', 'CLAUDE_PROJECT_DIR': str(project)}
        subprocess.run(['flutter', 'pub', 'get', *([] if fetch else ['--offline'])], cwd=project, env=env, check=True, stdout=subprocess.DEVNULL)
        app = start(project, env, Path(folder) / 'run.log')
        tools = Tools(project, env)
        check = Check(tools)
        try:
            drive(check, project)
        finally:
            tools.close()
            if app.poll() is None:
                app.communicate(b'q', timeout=60)
            else:
                check.failed += 1
                print('FAIL  the app ended by itself:\n' + (Path(folder) / 'run.log').read_text()[-3000:])
    print(f'{check.failed} failed' if check.failed else 'All passed')
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Break the code of a flow in many small ways and say which breaks no test notices."""
import argparse
import json
import os
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from urllib.parse import quote, unquote

LEFT_OUT = {'build', '.git', 'ios', 'android', 'macos', 'windows', 'linux', 'web', 'node_modules', 'coverage', '.claude', '.idea'}
FAULT = '''int fault = 0;
final reached = <int>{};

bool broken(int id) {
  reached.add(id);
  return fault == id;
}
'''
WRAPPER = '''import 'package:flutter_test/flutter_test.dart';
import 'package:test_api/src/backend/invoker.dart';
import 'package:NAME/fault.dart';
IMPORTS
void main() {
  final seen = <Set<int>>[];
  final noticed = <int>{};
  for (final id in const IDS) {
    group('fault:$id:', () {
      var index = 0;
      var runs = false;
      setUp(() {
        runs = false;
        if (id != 0 && (!seen[index++].contains(id) || ONCE && noticed.contains(id))) throw StateError('not needed');
        runs = true;
        fault = id;
        reached.clear();
      });
      tearDown(() {
        if (id == 0) seen.add({...reached});
        if (id != 0 && runs && Invoker.current!.liveTest.state.result.isFailing) noticed.add(id);
        fault = 0;
      });
CALLS      tearDownAll(() {
        if (id == 0) print('REACHED ${seen.expand((one) => one).toSet().toList()}');
      });
    });
  }
}
'''
EMPTY = {'String': "''", 'int': '0', 'double': '0', 'num': '0', 'bool': 'false'}


def closing(text, start, whole=False):
    depth, index, quote = 0, start, ''
    while index < len(text):
        char = text[index]
        if quote:
            if char == '\\':
                index += 1
            elif char == quote:
                quote = ''
        elif char in '\'"':
            quote = char
        elif char in '([{':
            depth += 1
        elif char in ')]}':
            depth -= 1
            if depth < 0 or depth == 0 and not whole:
                return index + (depth == 0)
        elif char in ',;' and depth == 0:
            return index
        index += 1
    return index


def fields(sources):
    found = {}
    for text in sources.values():
        for match in re.finditer(r'\bclass (\w+)', text):
            body = text[match.end():closing(text, text.find('{', match.end()))]
            found[match[1]] = dict((name, kind) for kind, name in re.findall(r'final ([\w<>?, ]+?) (\w+);', body))
    return found


def breaks(path, text, types):
    logic = path.endswith('_cubit.dart') or '/logic/' in path

    def statement(start, end, what):
        if text[start - 3:start] == '=> ':
            return start, end, f'(broken(@) ? null : {text[start:end]})', what
        return start, end, f'if (!broken(@)) {text[start:end]}', what

    for match in re.finditer(r'\bemit\(\s*(?:const\s+)?(\w+?)(Failure|Loading)State\b', text):
        end = closing(text, match.start() + 4)
        yield statement(match.start(), end, f'{match[1]}: a failure is not shown' if match[2] == 'Failure' else f'{match[1]}: nothing shows that it is working')
    for match in re.finditer(r'\bif \(([^;{}]*?)\) return;', text) if logic else ():
        if match[1] == 'isClosed':
            what, new = 'a reply that arrives after leaving the screen', 'if (!broken(@) && isClosed) return;'
        elif match[1].startswith('isClosed ||'):
            what, new = 'an older reply replaces a newer one', f'if (broken(@) ? isClosed : ({match[1]})) return;'
        else:
            what, new = f'it goes on although {match[1]}', f'if (!broken(@) && ({match[1]})) return;'
        yield match.start(), match.end(), new, what
    for match in re.finditer(r'(?m)^ {4,}((?!return|final|var|await|late)[a-z]\w*) = ([^;=][^;]*);$', text) if logic else ():
        start = match.start(1)
        yield start, match.end(), f'if (!broken(@)) {text[start:match.end()]}', f'{match[1]} keeps its old value'
    for match in re.finditer(r'(?m)^ {4,}((?:await )?((?:get|load|fetch|count|search|refresh)\w*)\([^;]*\);)$', text) if logic else ():
        yield match.start(1), match.end(1), f'if (!broken(@)) {match[1]}', f'{match[2]} is not called again'
    for match in re.finditer(r'\bcontext\s*\.(push\w*|pop\w*)\(', text):
        end = closing(text, match.end() - 1)
        yield statement(match.start(), end, f'{match[1]} leads nowhere')
        if match[1] == 'pushReplacementNamed':
            call = text[match.start():end]
            yield match.start(), end, f'(broken(@) ? {call.replace("pushReplacementNamed", "pushNamed", 1)} : {call})', 'going back returns to a screen that is done'
    if '/model/' in path:
        for match in re.finditer(r"'(\w+)'(?=:)", text):
            yield match.start(), match.end(), f"(broken(@) ? '{match[1]}_' : '{match[1]}')", f'the server is not told `{match[1]}`'
        for match in re.finditer(r"\[\s*'(\w+)'\s*\]", text):
            yield match.start(), match.end(), f"[broken(@) ? '{match[1]}_' : '{match[1]}']", f'`{match[1]}` of the reply is lost'
    for match in re.finditer(r'\b(onPressed|onTap|onRetry|onAction|onChanged|onSubmitted): ', text):
        end = closing(text, match.end(), whole=True)
        value = text[match.end():end].strip()
        if value and value != 'null' and not value.startswith(match[1]):
            yield match.end(), end, f'broken(@) ? {"(_) {}" if match[1] in ("onChanged", "onSubmitted") else "() {}"} : ({value})', f'`{match[1]}: {" ".join(value.split())[:60]}` does nothing'
    for match in re.finditer(r'\bif \(', text):
        end = closing(text, match.end() - 1)
        value = text[match.end():end - 1]
        if re.match(r'\s*return;', text[end:]) or re.search(r'\bis\b|\bcase\b|isClosed|mounted', value):
            continue
        yield match.end(), end - 1, f'(broken(@)) != ({value})', f'the other way round: if ({" ".join(value.split())[:70]})'
    for match in re.finditer(r'\|\|\s*(?:current|state)\s+is\s+(\w+)(?=,|;|\))', text):
        yield match.start(), match.end(), f'|| (!broken(@) && {match[0][2:].strip()})', f'the screen does not follow {match[1]}'
    for match in re.finditer(r'\b(?:const )?([A-Z]\w*(?:Params|Model))\(', text) if '/model/' not in path else ():
        known, start, end = types.get(match[1], {}), match.end(), closing(text, match.end() - 1) - 1
        while start < end and not match[0].startswith('const'):
            stop = min(closing(text, start, whole=True), end)
            named = re.match(r'\s*(\w+):\s*', text[start:stop])
            kind = known.get(named[1], '') if named else ''
            empty = 'null' if kind.endswith('?') else EMPTY.get(kind)
            if empty:
                begin = start + named.end()
                yield begin, stop, f'broken(@) ? {empty} : ({text[begin:stop].strip()})', f'{match[1]} does not get `{named[1]}`'
            start = stop + 1


def chosen(found, most):
    groups = defaultdict(list)
    for item in found:
        groups[re.sub(r'`[^`]*`|\b\w*[A-Z]\w*\b|: .*', '', item['what'])[:24], item['path']].append(item)
    random.seed(1)
    lists = [random.sample(items, len(items)) for _, items in sorted(groups.items())]
    random.shuffle(lists)
    picked, taken = [], []
    while lists and len(picked) < most:
        for items in lists:
            item = items.pop()
            if len(picked) < most and not any(item['path'] == path and item['start'] < end and start < item['end'] for path, start, end in taken):
                picked.append(item)
                taken.append((item['path'], item['start'], item['end']))
        lists = [items for items in lists if items]
    return picked


def plant(copy, sources, picked, name):
    (copy / 'lib/fault.dart').write_text(FAULT)
    for path, original in sources.items():
        text = original
        for item in sorted((item for item in picked if item['path'] == path), key=lambda item: -item['start']):
            text = text[:item['start']] + item['new'].replace('@', str(item['id'])) + text[item['end']:]
        if text != original:
            target = path
            part = re.search(r"^part of '([^']+)'", text, re.M)
            if part:
                target = (Path(path).parent / part[1]).as_posix()
            (copy / path).write_text(text)
            home = copy / target
            code = home.read_text()
            line = f"import 'package:{name}/fault.dart';\n"
            if line not in code:
                home.write_text(line + code)


def left_out(folder, names):
    return (LEFT_OUT if 'pubspec.yaml' in names else {'.git', 'node_modules'}) & set(names)


def take_packages(root, copy):
    home = next((folder / '.dart_tool' for folder in (root, *root.parents) if (folder / '.dart_tool/package_config.json').is_file()), None)
    if not home:
        sys.exit('The packages are not there: run `flutter pub get` first.')
    config = json.loads((home / 'package_config.json').read_text())
    for package in config['packages']:
        if ':' in package['rootUri']:
            continue
        place = (home / unquote(package['rootUri'])).resolve()
        inside = place.is_relative_to(root)
        package['rootUri'] = quote(f'../{place.relative_to(root).as_posix()}') if inside else place.as_uri()
    (copy / '.dart_tool').mkdir(exist_ok=True)
    (copy / '.dart_tool/package_config.json').write_text(json.dumps(config, indent=1))
    if (home / 'package_graph.json').is_file() and home.parent != root:
        shutil.copy(home / 'package_graph.json', copy / '.dart_tool/package_graph.json')


class Failed(Exception):
    pass


running = []
endless = []


def end(run):
    if run.poll() is None:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(run.pid, signal.SIGKILL)
        run.wait()


def live(place, tests, name, todo, each):
    reached, results = set(), defaultdict(dict)
    while True:
        imports = ''.join(f"import '{test.removeprefix('test/')}' as t{index};\n" for index, test in enumerate(tests))
        calls = ''.join(f"      group('{Path(test).stem.removesuffix('_test')}:', () {{\n        setUp(() => goldenFileComparator = LocalFileComparator(Uri.file(r'{place / test}')));\n        t{index}.main();\n      }});\n" for index, test in enumerate(tests))
        wrapper = WRAPPER.replace('NAME', name).replace('IMPORTS', imports).replace('IDS', str([0, *todo])).replace('CALLS', calls).replace('ONCE', 'false' if each else 'true')
        (place / 'test/weak_test.dart').write_text(wrapper)
        run = subprocess.Popen(['flutter', 'test', '--no-pub', '--reporter', 'json', 'test/weak_test.dart'], cwd=place, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        running.append(run)
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put([lines.put(line) for line in run.stdout] and None), daemon=True).start()
        names, away, now, said = {}, set(), None, []
        while True:
            try:
                line = lines.get(timeout=180 if now else 900)
            except queue.Empty:
                break
            if line is None:
                if not now:
                    raise Failed('The tests do not run: ' + ''.join(said)[:900])
                return reached, results
            try:
                event = json.loads(line)
            except ValueError:
                event = None
            if not isinstance(event, dict):
                said.append(line)
                continue
            kind, number = event.get('type'), event.get('testID')
            if kind == 'print' and event['message'].startswith('REACHED '):
                reached |= set(json.loads(event['message'][8:]))
            if kind == 'testStart':
                names[event['test']['id']] = event['test']['name']
                match = re.match(r'fault:(\d+): (.*)', event['test']['name'], re.S)
                now = (int(match[1]), match[2]) if match else now
            if kind == 'error' and 'not needed' in event.get('error', ''):
                away.add(number)
            elif kind == 'error' and 'fault:' not in names.get(number, 'fault:'):
                raise Failed('The tests do not run: ' + event.get('error', '')[:900])
            if kind == 'testDone' and not event.get('hidden'):
                match = re.match(r'fault:(\d+): (.*)', names[number], re.S)
                if match:
                    results[int(match[1])][match[2]] = event['result'] == 'success' or number in away
        end(run)
        if not now or now[0] == 0:
            raise Failed(f'This test never ends without any break: {now and now[1]}')
        results[now[0]][now[1]] = False
        endless.append(now[0])
        todo = todo[todo.index(now[0]) + 1:]
        if not todo:
            return reached, results


def again(text):
    return re.sub(r'(?m)^(\s*static late|late) final ', r'\1 ', text)


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('--project', default='.')
    options.add_argument('--code', nargs='+', required=True, help='files or folders below lib/ to break')
    options.add_argument('--tests', nargs='+', required=True, help='the test files that should notice')
    options.add_argument('--most', type=int, default=60)
    options.add_argument('--parts', type=int, default=4)
    options.add_argument('--each', action='store_true', help='also say how much each test notices, to find tests without a use')
    options.add_argument('--json', help='also write the whole result to this file')
    args = options.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    root = Path(args.project).resolve()
    name = re.search(r'^(?:name|\s*"name"):\s*"?(\w+)', (root / 'pubspec.yaml').read_text(), re.M)[1]
    files = sorted({file for given in args.code for file in ([root / given] if given.endswith('.dart') else (root / given).rglob('*.dart')) if not file.name.endswith(('.g.dart', '.freezed.dart'))})
    sources = {file.relative_to(root).as_posix(): again(file.read_text()) for file in files}
    types = fields({path: path.read_text() for path in (root / 'lib').rglob('*.dart')})
    found = [{'path': path, 'start': start, 'end': end, 'new': new, 'what': what, 'line': text.count('\n', 0, start) + 1}
             for path, text in sources.items() for start, end, new, what in breaks(path, text, types)]
    picked = chosen(found, args.most)
    begun = time.time()
    with tempfile.TemporaryDirectory(prefix='weak_tests.') as folder:
        copy = Path(folder).resolve() / 'app'
        shutil.copytree(root, copy, symlinks=True, ignore=left_out)
        take_packages(root, copy)
        for file in (copy / 'lib').rglob('*.dart'):
            text = file.read_text()
            if again(text) != text:
                file.write_text(again(text))
        for attempt in range(12):
            for number, item in enumerate(picked, 1):
                item['id'] = number
            for path, text in sources.items():
                (copy / path).write_text(text)
            for path in {(Path(path).parent / part).as_posix() for path, text in sources.items() for part in re.findall(r"^part of '([^']+)'", text, re.M)}:
                if path not in sources:
                    shutil.copy(root / path, copy / path)
            plant(copy, sources, picked, name)
            report = subprocess.run(['dart', 'analyze', '--format=machine', 'lib'], cwd=copy, capture_output=True, text=True)
            wrong = set()
            for line in (report.stdout + report.stderr).splitlines():
                cells = line.split('|')
                if len(cells) > 6 and cells[0] == 'ERROR':
                    at = int(cells[4])
                    near = [(abs(number - at), int(id)) for number, text in enumerate(Path(cells[3]).read_text().splitlines(), 1) for id in re.findall(r'broken\((\d+)\)', text)]
                    if not near:
                        sys.exit(f'The project has an error of its own: {line}')
                    wrong.add(min(near)[1])
            if not wrong:
                break
            picked = [item for item in picked if item['id'] not in wrong]
        else:
            sys.exit('The breaks do not compile: ' + report.stdout[:600])
        tests = [Path(test).as_posix() for test in args.tests]
        ids = [item['id'] for item in picked]
        places = [copy, *(Path(folder).resolve() / f'part{part}' for part in range(1, args.parts))]
        for place in places[1:]:
            shutil.copytree(copy, place, symlinks=True)
        reached, results = set(), defaultdict(dict)
        try:
            with ThreadPoolExecutor(args.parts) as pool:
                for went, noted in pool.map(lambda part: live(places[part], tests, name, ids[part::args.parts], args.each), range(args.parts)):
                    reached |= went
                    for number, passed in noted.items():
                        results[number] |= passed
        except Failed as error:
            sys.exit(str(error))
        finally:
            for run in running:
                end(run)
    before = results.get(0, {})
    if not before or not all(before.values()):
        sys.exit('These tests fail without any break: ' + ', '.join(test for test, passed in before.items() if not passed) if before else 'No test ran.')
    noticed = {item['id']: [test for test, passed in results[item['id']].items() if not passed] for item in picked}
    missed = [item for item in picked if not noticed[item['id']]]
    print(f'{len(picked)} breaks in {len({item["path"] for item in picked})} files, {len(picked) - len(missed)} noticed by {len(before)} tests, in {time.time() - begun:.0f} s.' + (f' {len(endless)} of them made a test run for ever.' if endless else ''))
    for title, group in (('A test was there and did not notice', [item for item in missed if item['id'] in reached]), ('No test went there', [item for item in missed if item['id'] not in reached])):
        if group:
            print(f'\n{title}:')
            for item in sorted(group, key=lambda item: (item['path'], item['line'])):
                print(f'- {item["path"]}:{item["line"]} {item["what"]}')
    alone = {test: sum(noticed[number] == [test] for number in noticed) for test in before}
    all_of = {test: sum(test in tests for tests in noticed.values()) for test in before}
    if args.json:
        Path(args.json).write_text(json.dumps({'breaks': [{key: item[key] for key in ('id', 'path', 'line', 'what')} | {'reached': item['id'] in reached, 'noticed': noticed[item['id']]} for item in picked], 'tests': list(before), 'endless': endless}, indent=1))
    if not args.each:
        return
    print('\nWhat each test noticed, and how much of it no other test did:')
    for test in before:
        print(f'- {all_of[test]:3} {alone[test]:3}  {test}')


if __name__ == '__main__':
    main()

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'tests/fixtures/run-tests'
MCP = ROOT / 'plugins/flutter-knowledge/mcp'
RUNNER = MCP / 'run-tests.mjs'
CARD = 'lib/feature/trips/trip_card.dart'
MOVE = MCP / 'move.mjs'
FONT = '''import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {{
  {load}
  testWidgets('{title}', (tester) async {{
    await tester.pumpWidget(const Directionality(textDirection: TextDirection.ltr, child: Center(child: Text('iiii', style: TextStyle(fontFamily: 'Trips', fontSize: 20)))));
    expect(tester.getSize(find.text('iiii')).width, {width});
  }});
}}
'''
LOAD = "setUpAll(() => (FontLoader('Trips')..addFont(Future.value(ByteData.sublistView(File('{}').readAsBytesSync())))).load());"
LOADS = '''import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/services.dart';

Future<void> loadFont(String family) => (FontLoader(family)..addFont(Future.value(ByteData.sublistView(File('{}').readAsBytesSync())))).load();
'''
TALE = '''import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

final _written = File('test/tales/written/first.txt');
var _lived = 0;

void tale(int days) {
  if (Zone.current[#stories] case final Map<String, bool> stories) {
    stories['areNew'] = !_written.existsSync();
  }
  for (var day = 1; day <= days; day++) {
    test('on day $day', () async {
      _lived += 1;
      await Future<void>.delayed(const Duration(milliseconds: 1300));
      if (_written.existsSync()) return;
      _written
        ..createSync(recursive: true)
        ..writeAsStringSync('opens the app');
      fail('Now written in ${_written.path}: read it.');
    });
  }
  tearDownAll(() => stdout.writeln('Lived $_lived days here'));
}
'''
EACH_TEST = '''
const { TestEngine } = await import(process.argv[1] + '/test-engine.mjs');
const { TestFiles } = await import(process.argv[1] + '/test-files.mjs');
const engine = new TestEngine(process.cwd());
const { results, errors, lines } = await engine.run(new TestFiles(process.cwd()).all);
engine.close();
console.log(JSON.stringify({ results, errors, lines }));
'''


class Check:
    def __init__(self, project):
        self.project = project
        self.failed = self.count = 0

    def that(self, title, holds, details=''):
        self.count += 1
        self.failed += not holds
        print(f'ok  {title}' if holds else f'FAIL  {title}\n{details}', flush=True)

    def run(self, title, *args, expected=(), absent=(), code=0):
        start = time.monotonic()
        run = subprocess.run(['node', str(RUNNER), *args], cwd=self.project, capture_output=True, text=True)
        told = run.stdout + run.stderr
        problems = [f'missing: {part}' for part in expected if part not in told] + [f'should not be there: {part}' for part in absent if part in told]
        problems += [f'ended with {run.returncode}'] if run.returncode != code else []
        self.that(f'{title} ({time.monotonic() - start:.1f}s)', not problems, '\n'.join([*problems, told]))

    def change(self, file, old, new):
        path = self.project / file
        text = path.read_text()
        assert old in text, (file, old)
        path.write_text(text.replace(old, new))


def by_flutter(project):
    run = subprocess.run(['flutter', 'test', '--no-pub', '--reporter', 'json'], cwd=project, capture_output=True, text=True)
    suites, tests, results, late = {}, {}, {}, set()
    for line in run.stdout.splitlines():
        try:
            told = json.loads(line)
        except ValueError:
            continue
        kind = told.get('type') if isinstance(told, dict) else None
        if kind == 'suite':
            suites[told['suite']['id']] = Path(told['suite']['path']).relative_to(project).as_posix()
        elif kind == 'testStart':
            tests[told['test']['id']] = told['test']['suiteID'], told['test']['name']
        elif kind == 'error':
            late.add(told['testID'])
        elif kind == 'testDone' and not (told['hidden'] and told['result'] == 'success'):
            suite, name = tests[told['testID']]
            results[suites[suite], name] = 'skipped' if told['skipped'] else 'passed' if told['result'] == 'success' else 'failed'
    for suite, name in map(tests.get, late):
        results[suites[suite], name] = 'failed'
    return results


def by_ours(project):
    run = subprocess.run(['node', '--input-type=module', '-e', EACH_TEST, MCP.as_uri()], cwd=project, capture_output=True, text=True)
    told = json.loads(run.stdout)
    results, skipped = {}, 0
    for one in told['results']:
        for test in one['all']:
            skipped += test.get('skipped', 0)
            if 'test' in test:
                results[one['file'], test['test']] = 'failed' if test.get('errors') else 'skipped' if test.get('skips') else 'passed'
    return results, skipped


def compare(check, project):
    theirs, (ours, skipped) = by_flutter(project), by_ours(project)
    left_out = [key for key, how in theirs.items() if how == 'skipped' and key not in ours and key[0] != 'test/feature/left_out_test.dart']
    ran = {key: how for key, how in theirs.items() if key not in left_out and key[0] != 'test/feature/left_out_test.dart'}
    apart = '\n'.join(f'{key}: flutter test {ran.get(key)}, ours {ours.get(key)}' for key in sorted({*ran, *ours}) if ran.get(key) != ours.get(key))
    check.that(f'gives {len(ran)} tests the result of `flutter test`', ran and not apart, apart)
    check.that('counts what is marked to be skipped', skipped == len(left_out) == 3, f'{skipped} and {left_out}')


def pictures(check, project):
    golden = 'test/feature/trips_golden_test.dart', 'test/feature/profile_golden_test.dart'
    check.run('asks for pictures that nobody has approved', *golden, expected=['3 pictures have no approved one yet: profile, trips, trips_empty'], code=1)
    check.run('takes them', '--take', *golden, expected=['All 3 tests of 2 files passed', '3 new pictures: profile, trips, trips_empty'])
    quiet = subprocess.run(['flutter', 'test', '--no-pub', *golden], cwd=project, capture_output=True, text=True)
    check.that('takes the pictures that `flutter test` takes', quiet.returncode == 0, quiet.stdout[-1500:])
    subprocess.run(['git', 'add', '-A'], cwd=project, check=True)
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'pictures'], cwd=project, check=True)
    check.run('passes with them', *golden, expected=['All 3 tests of 2 files passed'], absent=['picture'])


def words(check):
    trips = 'test/feature/trips_golden_test.dart'
    for title, old, new, expected in (
        ('a color', '0xFFE8DEF8', '0xFFD0BCFF', ['box: #d0bcff, was #e8def8 (3 times)']),
        ('a corner', 'circular(8)', 'circular(20)', ['box: corner 20, was corner 8 (3 times)']),
        ('a space', 'padding: const EdgeInsets.all(12)', 'padding: const EdgeInsets.all(14)', ['box: 284x51, was 284x47', '"Cairo"', 'down']),
        ('a text', 'AppText(city)', "AppText('$city!')", ['"Cairo!": was "Cairo"']),
    ):
        check.change(CARD, old, new)
        check.run(f'says in words that {title} changed', trips, expected=['1 picture of 2 differs from the approved one', CARD, *expected, 'build/picture_changes/'], code=1)
        check.change(CARD, new, old)


def choice(check, project):
    check.run('runs every test once', '--all', expected=[' tests of 6 files failed, in', 'A RenderFlex overflowed by', 'Column:lib/feature/trips/trips_page.dart:12:11',
              '"starts to load and is closed before it is done" at test/feature/late_test.dart:7, after its end, so something in it is not awaited:'], absent=['Consider applying'], code=1)
    check.change(CARD, '0xFFE8DEF8', '0xFFD0BCFF')
    check.run('runs only what a change can touch', '--list', expected=['test/feature/trips_golden_test.dart', 'test/feature/trips_page_test.dart'], absent=['profile', 'store', 'translations'])
    check.change(CARD, '0xFFD0BCFF', '0xFFE8DEF8')
    check.change('assets/translations/en.json', 'No trips yet', 'Nothing here yet')
    check.run('knows who shows a changed text', '--list', expected=['test/translations_test.dart'], absent=['trips_golden', 'profile'])
    check.change('assets/translations/en.json', 'Nothing here yet', 'No trips yet')
    broken = project / 'test/feature/broken_test.dart'
    broken.write_text("import 'package:tested_app/feature/trips/trip_card.dart';\n\nvoid main() => TripCard(town: 'Cairo');\n")
    check.run('leaves a test out that does not compile, and runs the rest', 'test/feature/broken_test.dart', 'test/feature/profile_golden_test.dart',
              expected=["`test/feature/broken_test.dart` did not run: it does not compile. test/feature/broken_test.dart:3:", "No named parameter with the name 'town'", '1 test of 2 files passed'], code=1)
    broken.unlink()
    check.change(CARD, 'AppText(city)', 'AppText(town)')
    check.run('says why nothing compiles', 'test/feature/profile_golden_test.dart', 'test/feature/trips_golden_test.dart', expected=['The tests do not compile, so none ran:', f"{CARD}:17:20: Error:"], code=1)
    check.change(CARD, 'AppText(town)', 'AppText(city)')
    check.run('goes on once it is repaired', 'test/feature/trips_golden_test.dart', expected=['All 2 tests of 1 file passed'])


def fonts(check, project):
    sdk = json.loads(subprocess.run(['flutter', '--version', '--machine'], cwd=project, check=True, capture_output=True, text=True).stdout)['flutterRoot']
    load = LOAD.format(Path(sdk, 'bin/cache/artifacts/material_fonts/Roboto-Regular.ttf').as_posix())
    folder = project / 'test/fonts'
    folder.mkdir()
    for number in range(8):
        (folder / f'loaded_{number}_test.dart').write_text(FONT.format(title='has the font it loads', load=load, width='lessThan(40)'))
        (folder / f'plain_{number}_test.dart').write_text(FONT.format(title='has no font of another file', load='', width='80'))
    for time_of in ('first', 'second'):
        check.run(f'keeps the fonts of a file from the next one, the {time_of} time', 'test/fonts', expected=['All 16 tests of 16 files passed'], absent=['second try'])
    shutil.rmtree(folder)
    folder.mkdir()
    (folder / 'fonts.dart').write_text(LOADS.format(Path(sdk, 'bin/cache/artifacts/material_fonts/Roboto-Regular.ttf').as_posix()))
    for number in range(4):
        for name in ('Trips', 'Other'):
            text = FONT.format(title=f'loads {name}', load=f"setUpAll(() => loadFont('{name}'));", width='lessThan(40)' if name == 'Trips' else '80')
            (folder / f'{name.lower()}_{number}_test.dart').write_text(text.replace("import 'package:flutter_test/flutter_test.dart';\n", "import 'package:flutter_test/flutter_test.dart';\n\nimport 'fonts.dart';\n"))
    for time_of in ('first', 'second'):
        check.run(f'also when one helper loads both, the {time_of} time', 'test/fonts', expected=['All 8 tests of 8 files passed'], absent=['second try'])
    shutil.rmtree(folder)


def tales(check, project):
    folder = project / 'test/tales'
    (folder / 'support').mkdir(parents=True)
    (folder / 'support/tale.dart').write_text(TALE)
    (folder / 'tale_test.dart').write_text("import 'support/tale.dart';\n\nvoid main() => tale(6);\n")
    new = ['1 of 6 tests of 1 file failed', '"on day 1" at test/tales/support/tale.dart:', 'Now written in test/tales/written/first.txt: read it.', 'Lived 6 days here']
    check.run('tells what a test has written for the first time, and what it says', 'test/tales', expected=new, absent=['second try'], code=1)
    check.run('lives the days of a known tale side by side', 'test/tales', expected=['All 6 tests of 1 file passed', 'Lived 3 days here'], absent=['Lived 6'])
    (folder / 'written/first.txt').unlink()
    check.run('and all in one place when the tale is new', 'test/tales', expected=new, code=1)
    shutil.rmtree(folder)


def moves(check, project):
    env = {**os.environ, 'TMPDIR': tempfile.mkdtemp(prefix='fk-', dir='/tmp')}
    def move(*args):
        run = subprocess.run(['node', str(MOVE), *args], cwd=project, env=env, capture_output=True, text=True)
        return run.stdout + run.stderr
    told = move('lib/feature/trips/trip_card.dart', 'lib/feature/trips/widgets/trip_card.dart')
    check.that('moves a file with everything that imports it', told.startswith('Moved 1 file and changed what imports it in ') and told.rstrip().endswith('Dart finds no new error.'), told)
    told = move('--name', 'TripCard', 'JourneyCard')
    check.that('gives a class another name everywhere', told.startswith('TripCard is JourneyCard now, in ') and told.rstrip().endswith('Dart finds no new error.'), told)
    told = move('lib/core', 'lib/shared')
    check.that('moves a folder', told.startswith('Moved 2 files and changed what imports them in ') and told.rstrip().endswith('Dart finds no new error.') and not (project / 'lib/core').exists(), told)
    (project / 'analysis_options.yaml').write_text('analyzer:\n  exclude:\n    - "**/*.g.dart"\n')
    for name, text in {'order.dart': "part 'order.g.dart';\n\nclass Order {\n  final int seats = _seats;\n}\n", 'order.g.dart': "part of 'order.dart';\n\nconst _seats = 3;\n", 'order_view.dart': "import 'order.dart';\n\nint seatsOf(Order order) => order.seats;\n"}.items():
        (project / 'lib/feature/orders').mkdir(exist_ok=True)
        (project / 'lib/feature/orders' / name).write_text(text)
    told = move('lib/feature/orders/order.dart', 'lib/feature/orders/data/trip_order.dart')
    check.that('takes along what was generated, also when the analyzer leaves it out', told.startswith('Moved 2 files and changed what imports them in lib/feature/orders/order_view.dart.') and told.rstrip().endswith('Dart finds no new error.'), told)
    theirs = subprocess.run(['flutter', 'analyze', '--no-pub', '--no-fatal-infos', '--no-fatal-warnings'], cwd=project, capture_output=True, text=True)
    check.that('and `flutter analyze` agrees', theirs.returncode == 0, theirs.stdout)
    for path in Path(env['TMPDIR'], 'fk-engines').glob('analysis-*'):
        os.kill(int(path.name.split('-')[1]), signal.SIGTERM)
    shutil.rmtree(env['TMPDIR'], ignore_errors=True)


def analysis(check, project):
    (project / 'lib/faults.dart').write_text("import 'dart:async';\n\nclass Old extends Nothing {\n  final colour = 'x';\n}\n\ntwice(int a) => missing + a;\n")
    (project / 'analysis_options.yaml').write_text('linter:\n  rules:\n    - always_declare_return_types\nanalyzer:\n  errors:\n    unused_import: error\n')
    lines = lambda text: [line.strip() for line in text.splitlines() if ' • ' in line]
    theirs = subprocess.run(['flutter', 'analyze', '--no-pub', '--fatal-infos'], cwd=project, capture_output=True, text=True)
    env = {**os.environ, 'TMPDIR': tempfile.mkdtemp(prefix='fk-', dir='/tmp')}
    ask = lambda: subprocess.run(['node', str(MCP / 'analyze.mjs')], cwd=project, env=env, capture_output=True, text=True)
    first, opened, again = ask(), ask(), ask()
    check.that('finds what `flutter analyze` finds, word for word', lines(theirs.stdout) and all(lines(run.stdout) == lines(theirs.stdout) and run.returncode == 1 for run in (first, opened, again)),
               '\n'.join([theirs.stdout, opened.stdout, again.stdout]))
    begun = time.monotonic()
    check.change(CARD, 'required this.city', 'required this.town')
    broken = ask().stdout
    check.that(f'names the files that a changed one breaks ({time.monotonic() - begun:.1f}s)', 'lib/feature/trips/trips_page.dart:' in broken and 'missing_required_argument' in broken, broken)
    check.change(CARD, 'required this.town', 'required this.city')
    (project / 'lib/faults.dart').unlink()
    check.that('forgets a file that is gone', all('faults.dart' not in line for line in lines(ask().stdout)))
    keepers = [int(path.name.split('-')[1]) for path in Path(env['TMPDIR'], 'fk-engines').glob('analysis-*')]
    check.that('is one analyzer, however often it was asked', len(keepers) == 1, str(keepers))
    for pid in keepers:
        os.kill(pid, signal.SIGTERM)
    shutil.rmtree(env['TMPDIR'], ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description='Runs the tests of a small app with the tool and with flutter test, and compares them.')
    parser.add_argument('--keep', action='store_true', help='Keep the app and say where it is')
    args = parser.parse_args()
    for tool in ('flutter', 'node', 'git'):
        if not shutil.which(tool):
            sys.exit(f'{tool} is needed on PATH.')
    base = Path(tempfile.mkdtemp(prefix='run-tests-')).resolve()
    project = base / 'app'
    shutil.copytree(APP, project)
    try:
        subprocess.run(['flutter', 'pub', 'get', '--offline'], cwd=project, check=True, capture_output=True)
        (project / '.gitignore').write_text('build/\n.dart_tool/\nfailures/\n')
        subprocess.run(['git', 'init', '-q'], cwd=project, check=True)
        check = Check(project)
        pictures(check, project)
        compare(check, project)
        words(check)
        choice(check, project)
        fonts(check, project)
        tales(check, project)
        analysis(check, project)
        moves(check, project)
    finally:
        print(project) if args.keep else shutil.rmtree(base, ignore_errors=True)
    print(f'{check.failed} of {check.count} failed' if check.failed else f'All {check.count} passed')
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())

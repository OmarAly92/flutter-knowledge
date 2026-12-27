import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests/fixtures/core-references/manifest.json'
SDK_MATERIAL_IMPORT = "import 'package:flutter/material.dart';"
MATERIAL_UI_IMPORT = "import 'package:material_ui/material_ui.dart';"
WEAK_TESTS = ROOT / 'plugins/flutter-knowledge/skills/flutter-testing/scripts/weak_tests.py'
GOOD_DAY = 'on a good day'
BAD_DAY = 'when everything fails before it works'
SLOW_DAY = 'when every answer takes its time and they tap again'
SMALL_PHONE = 'on a small phone with large text'
LEAVES = 'when they leave and come back'
ANOTHER = 'when they choose something else'
ABROAD = 'in the other language'
STORY_FAULTS = {
    'silent': (BAD_DAY, 'nothing said that GET /loans loses its connection', True),
    'no sign': (SLOW_DAY, 'nothing shows that it is working', True),
    'twice': (SLOW_DAY, 'sends it twice', True),
    'wide': (SMALL_PHONE, 'overflowed', True),
    'raw': (GOOD_DAY, 'what only a program would', False),
    'another loan': (GOOD_DAY, 'is not as written', False),
    'lost choice': (GOOD_DAY, 'now: -> POST /loans/7/extend {weeks: 1}', False),
    'unmarked': (SMALL_PHONE, 'not marked as the chosen one', False),
    'falls': (BAD_DAY, 'The following DioException was thrown running a test', True),
    'club quiet': (BAD_DAY, 'now: GET /news loses its connection: You seem to be offline.', True),
    'club unsaid': (BAD_DAY, '"POST /courts/3/report loses its connection", and nothing says so', True),
    'club stale': (GOOD_DAY, 'now: + [The clay court]', False),
    'club covered': (SMALL_PHONE, 'the keyboard covers the field', True),
    'club late': (ANOTHER, 'when the answer to an older GET /places comes last, they see in the end: - [Cairo]', True),
    'mails page': (BAD_DAY, '"Mail 2-9" is not there', True),
    'mails pull': (BAD_DAY, 'was: [A new one]', False),
    'mails delete': (BAD_DAY, '"DELETE /mails/Rent loses its connection", and nothing says so', False),
    'code sign': (SLOW_DAY, 'after types "1234" the answer takes long, and nothing shows that it is working', True),
    'login clear': (GOOD_DAY, 'now: + [Password | <hunter22>]', False),
    'login digits': (SMALL_PHONE, 'the keyboard has no letters to type "hunter22"', False),
    'note off': (SMALL_PHONE, '"Send" can not be tapped', False),
    'plan below': (BAD_DAY, '"POST /plan/cancel loses its connection", and nothing says so', True),
    'plan stuck': (SMALL_PHONE, '"Yes, cancel" is outside the screen, and nothing scrolls there', True),
    'order bare': (BAD_DAY, 'nothing said that GET /order loses its connection', False),
    'parcels twice': (LEAVES, 'come again, and it is sent twice', True),
    'parcels quiet': (LEAVES, 'nobody tells them', True),
    'parcels old': (LEAVES, 'now: + The server says no to POST /parcels.', True),
    'parcels kind': (ANOTHER, 'was: + -> POST /parcels {way: mail, to: 01001234567}', True),
    'parcels half': (ANOTHER, 'now: types "010012" and chooses "By bike"', True),
    'parcels digits': (ABROAD, 'one screen has two kinds of digits', True),
    'parcels backwards': (ABROAD, 'the parts of "010 0123 4567" are read in the wrong order', True),
    'parcels retry': (BAD_DAY, '"Try again" the answer takes long, and nothing shows that it is working', True),
    'parcels conflict': (BAD_DAY, 'now: POST /parcels is refused with a 409: Something went wrong.', True),
    'parcels pad': (SMALL_PHONE, 'the keyboard covers the field', True),
    'parcels many': (SMALL_PHONE, 'with three times as much in every list', True),
    'parcels choose': (ANOTHER, 'now: taps "Send it", and "By bike" while POST /parcels is on its way', True),
    'parcels empty': (SLOW_DAY, 'now: Nothing sent yet', True),
    'parcels keys': (ABROAD, 'the keyboard of the other language types "٠١٠٠١٢٣٤٥٦٧", and the field takes ""', True),
    'parcels news': (BAD_DAY, 'the answer to GET /parcel after it is lost: the screen reads as before, and nobody tells them', True),
    'parcels lost': (BAD_DAY, 'the server does it, but its answer is lost: the screen reads as before, and nobody tells them', True),
    'parcels copied': (GOOD_DAY, 'now: copies "3"', False),
    'parcels calls': (GOOD_DAY, 'now: opens "tel:01055566677"', False),
    'parcels marks': (GOOD_DAY, 'the phone gets marks that nobody sees', False),
    'parcels stays': (ANOTHER, 'before the answer for this one is there they see: KX-3041 (the other one)', True),
    'parcels overtakes': (ANOTHER, 'when the answer for the other one comes late they see: KX-3041 (the other one)', True),
    'parcels first': (ANOTHER, 'taps "12 Nile Street", with every list the other way round now: + (x) [With a neighbour]', True),
    'parcels state': (ANOTHER, 'was: + Sent back', True),
    'parcels typed': (ABROAD, 'sent as they are: POST /parcels {way: mail, to: ٠١٠٠ ١٢٣ ٤٥٦٧}', True),
    'parcels still': (ANOTHER, 'now: still "The server says no to POST /parcels."', True),
    'parcels former': (LEAVES, 'they come again, go on before everything is there, and the older answer comes after taps "Send it"', True),
    'parcels fixed': (SMALL_PHONE, '"At the door" is outside the screen, and nothing scrolls there', True),
    'parcels ticked': (ANOTHER, 'as the first time, but an icon is another one', False),
    'parcels cursor': (GOOD_DAY, 'they type "01001234567", and the field turns it into "', False),
    'parcels corrects': (ANOTHER, 'now: taps "Send it" is refused, and they correct "01001234567" now: still "The server says no to POST /parcels."', True),
    'parcels bar': (SMALL_PHONE, 'the number pad covers "Send it", and it has no key to close it', True),
    'parcels keeps': (ANOTHER, 'taps "12 Nile Street", and after all they did there another one', False),
    'orders behind': (GOOD_DAY, 'was: (x) [My work]', False),
    'orders blind': (BAD_DAY, 'with no connection at all: it goes on working, and nothing is on its way', True),
    'orders first': (ANOTHER, 'with one in GET /basket already now: + -> POST /orders {address: 1000011, total: 120}', True),
    'orders only': (ANOTHER, 'now: the older one is gone: [My work (older)]', True),
    'orders both': (ANOTHER, 'taps "Save it", with one in GET /basket already now: + (x) [My work (older)]', True),
    'orders same': (ANOTHER, 'with one in GET /basket already, POST /addresses loses its connection, and nobody tells them', True),
    'orders stuck': (BAD_DAY, 'with no connection at all: it goes on working, and nothing is on its way', True),
    'orders words': (BAD_DAY, 'now: is told "That did not work."', True),
    'orders late': (BAD_DAY, 'too late: a 409, and the numbers have changed: nobody tells them', True),
    'orders total': (BAD_DAY, 'now: still "It costs EGP 120", and it is 127 now', True),
    'orders short': (LEAVES, 'pulls down after opens the app, and nothing happens', True),
    'orders gone': (LEAVES, 'pulls down after opens the app, and no sign stays until the answer is there', True),
    'orders quiet': (LEAVES, 'now: nobody tells them', True),
    'orders sheet': (LEAVES, 'now: still "For your basket of EGP 120", and it is 127 now', True),
    'orders older': (LEAVES, 'they pull down, go on, and the older answer comes after taps "Order it"', True),
    'orders shop card': (LEAVES, 'they choose "My work · 7 Garden Road" and go back: the screen still says "[Check out | To Home]", but opened again "My work · 7 Garden Road" is chosen', True),
    'orders shop forgets': (LEAVES, 'now: chooses "My work · 7 Garden Road", and goes back now: still "[Check out | To Home]" now: and opened again it is forgotten', True),
    'orders shop nameless': (LEAVES, 'was: goes back before "Order it" was: + [Check out | To My work]', False),
    'orders shop silent': (LEAVES, 'now: as before: nothing here tells of "Save it"', True),
}
WORDS_OF_A_PROGRAM = 9
OLDEST_DART = '3.0'
BREAKS = {
    '`title` of the reply is lost': True,
    'GetLoans: a failure is not shown': True,
    'isClosed keeps its old value': False,
}


def fixture_plan(components=None):
    manifest = json.loads(MANIFEST.read_text())
    selected = sorted(set(components or manifest['components']))
    unknown = set(selected) - manifest['components'].keys()
    if unknown:
        raise ValueError('Unknown components: ' + ', '.join(sorted(unknown)))
    groups = {name: manifest['components'][name] for name in selected}
    packages = sorted({name for group in groups.values() for name in group['packages']})
    return {'components': groups, 'sdk': manifest['sdk'],
            'packages': {name: manifest['tested_packages'][name] for name in packages},
            'design_packages': manifest['design_packages']}


def sdk_design_libraries_deprecated():
    flutter = shutil.which('flutter')
    if not flutter:
        return False
    library = Path(flutter).resolve().parents[1] / 'packages/flutter/lib/material.dart'
    if not library.is_file():
        return False
    header = library.read_text().split('library material;', 1)[0]
    return '@Deprecated(' in header


def write_fixture_file(project, target, content):
    destination = (project / target).resolve()
    if not destination.is_relative_to(project.resolve()):
        raise ValueError('Fixture output escapes its directory: ' + target)
    if destination.exists():
        raise ValueError('Duplicate fixture output: ' + target)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content)


def assemble(project, components=None, design_package=False):
    plan = fixture_plan(components)
    if project.exists() and any(project.iterdir()):
        raise ValueError('Fixture directory must be empty: ' + str(project))
    project.mkdir(parents=True, exist_ok=True)
    sources = {}
    for group in plan['components'].values():
        for source, target in group.get('copies', {}).items():
            path = ROOT / source
            content = path.read_text().replace('<app>', group.get('app', '<app>'))
            write_fixture_file(project, target, design_imports(content, design_package))
            sources[source] = hashlib.sha256(path.read_bytes()).hexdigest()
        for folder, target in group.get('written', {}).items():
            for path in sorted((ROOT / folder).glob('*.txt')):
                write_fixture_file(project, f'{target}/{path.name}', path.read_text())
                sources[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
        for template in group.get('templates', []):
            path = ROOT / template['source']
            content = path.read_text()
            sources[template['source']] = hashlib.sha256(path.read_bytes()).hexdigest()
            for placeholder, source in template['bindings'].items():
                if placeholder not in content:
                    raise ValueError('Missing fixture binding: ' + placeholder)
                path = ROOT / source
                content = content.replace(placeholder, path.read_text())
                sources[source] = hashlib.sha256(path.read_bytes()).hexdigest()
            if re.search(r'@@[A-Z_]+@@', content):
                raise ValueError('Unresolved fixture binding: ' + template['source'])
            write_fixture_file(project, template['target'], design_imports(content, design_package))
    pubspec = {'name': 'core_reference_check', 'environment': {'sdk': plan['sdk']},
               'dependencies': {'flutter': {'sdk': 'flutter'}, **plan['packages'],
                                **(plan['design_packages'] if design_package else {})},
               'dev_dependencies': {'flutter_test': {'sdk': 'flutter'}}}
    if any(group.get('uses_material_design') for group in plan['components'].values()):
        pubspec['flutter'] = {'uses-material-design': True}
    assets = [asset for group in plan['components'].values() for asset in group.get('assets', [])]
    if assets:
        pubspec['flutter']['assets'] = assets
    write_fixture_file(project, 'pubspec.yaml', json.dumps(pubspec, indent=2) + '\n')
    write_fixture_file(project, 'analysis_options.yaml',
                       'analyzer:\n  errors:\n    unused_import: error\n    unused_local_variable: error\n'
                       'linter:\n  rules:\n    - use_null_aware_elements\n')
    write_fixture_file(project, 'reference-inputs.json', json.dumps(sources, indent=2) + '\n')
    return plan


def design_imports(content, design_package):
    return content.replace(SDK_MATERIAL_IMPORT, MATERIAL_UI_IMPORT) if design_package else content


def test_outcome(completed):
    events = []
    for line in completed.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    failures = [event for event in events if event.get('type') == 'error' or
                (event.get('type') == 'testDone' and event.get('result') in {'failure', 'error'})]
    done = [event for event in events if event.get('type') == 'done']
    tests = [event for event in events if event.get('type') == 'testDone' and not event.get('hidden')]
    if completed.returncode:
        return completed.returncode if completed.returncode > 0 else 128 - completed.returncode
    if failures or any(event.get('success') is False for event in done):
        return 1
    if (len(done) != 1 or done[0].get('success') is not True or not tests
            or any(event.get('skipped') or event.get('result') != 'success' for event in tests)):
        return 2
    return 0


def run_reference_tests(project):
    command = ['flutter', 'test', '--no-pub', '--machine', '--timeout', '45s']
    print('Running: ' + ' '.join(command), flush=True)
    log = project / 'reference-tests.log'
    try:
        completed = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as error:
        chunks = [chunk.decode('utf-8', errors='replace') if isinstance(chunk, bytes) else chunk or ''
                  for chunk in (error.stdout, error.stderr)]
        log.write_text(''.join(chunks))
        print(f'Reference tests timed out; incomplete output: {log}')
        return 2
    log.write_text(completed.stdout + completed.stderr)
    status = test_outcome(completed)
    print(f'Reference test status: {status}; full output: {log}')
    if status:
        print((completed.stdout + completed.stderr)[-8000:])
    return status


def tell_stories(project, *arguments):
    command = ['flutter', 'test', '--no-pub', '--machine', '--timeout', '45s', *arguments]
    print('Running: ' + ' '.join(command), flush=True)
    completed = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=300)
    names, said, results = {}, {}, {}
    for line in completed.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get('type') if isinstance(event, dict) else None
        if kind == 'testStart':
            names[event['test']['id']] = event['test']['name']
        elif kind in {'error', 'print'}:
            said.setdefault(event['testID'], []).append(event.get('error') or event['message'])
        elif kind == 'testDone' and not event.get('hidden'):
            words = ' '.join(' '.join(said.get(event['testID'], [])).split())
            results[names[event['testID']]] = event['result'] == 'success', words
    return results


def check_oldest_dart(project, support):
    copies = project / 'test/oldest_dart'
    copies.mkdir()
    for path in (project / support).glob('*.dart'):
        (copies / path.name).write_text(f'// @dart={OLDEST_DART}\n' + path.read_text())
    command = ['dart', 'analyze', 'test/oldest_dart']
    print('Running: ' + ' '.join(command), flush=True)
    completed = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=120)
    shutil.rmtree(copies)
    if completed.returncode:
        print(f'The files of {support} need more than Dart {OLDEST_DART}: {completed.stdout}')
    return completed.returncode


def check_stories(project):
    problems = []
    told = tell_stories(project, *(f'test/stories/{app}_faults.dart' for app in ('loans', 'club', 'habits', 'parcels', 'orders')))
    for fault, (day, words, only_then) in STORY_FAULTS.items():
        days = {name.split(', ', 1)[1].split(' (known', 1)[0]: result for name, result in told.items() if name.startswith(fault + ':')}
        all_days = 2 if fault == 'parcels bar' else 7 if fault.startswith('parcels') else 6
        passed, said = days.get(day, (True, ''))
        if passed or words not in said:
            problems.append(f'The story does not notice "{fault}" {day}: {said[:400]}')
        if len(days) != all_days or only_then and sum(not passed for passed, _ in days.values()) != 1:
            problems.append(f'"{fault}" shows on other days than {day}: {days}')
    words = {name[5:].rsplit(':', 1)[0]: result for name, result in told.items() if name.startswith('says ')}
    unseen = [word for word, (passed, said) in words.items()
              if passed or f'what only a program would: "{word}"' not in said]
    if unseen or len(words) != WORDS_OF_A_PROGRAM:
        problems.append(f'A person would read words of a program: {unseen or words}')
    written = project / 'test/stories/written/someone_ticks_what_they_need.txt'
    text = written.read_text()
    written.unlink()
    [(passed, said)] = tell_stories(project, '--plain-name', 'ticks what they need, on a good day', 'test/stories/loans_test.dart').values()
    if passed or 'Now written in' not in said or written.read_text() != text:
        problems.append(f'The first run does not write the story and stop: {said[:400]}')
    written.write_text(text.replace('Milk', 'Bread'))
    command = ['flutter', 'test', '--no-pub', '--update-goldens', '--plain-name', 'ticks', 'test/stories/loans_test.dart']
    print('Running: ' + ' '.join(command), flush=True)
    said = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=300).stdout
    if 'was: ( ) [Bread]' not in said or 'now: ( ) [Milk]' not in said or written.read_text() != text:
        problems.append(f'A story that is written again does not say what changed: {said[-1500:]}')
    if 'There is no test/stories/loans_cases.txt' not in said:
        problems.append(f'Nothing asks for the cases of a flow that has none: {said[-1500:]}')
    command = ['flutter', 'test', '--no-pub', '--update-goldens', '--plain-name', 'sends a parcel, on a good day', 'test/stories/parcels_test.dart']
    print('Running: ' + ' '.join(command), flush=True)
    said = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=300).stdout
    if 'Never in one reply of GET /parcel: is_paid without courier, courier without is_paid.' not in said:
        problems.append(f'Nothing names what no reply holds together: {said[-1500:]}')
    asking = project / 'test/stories/asking_test.dart'
    asking.write_text("import 'orders_stories.dart';\n\nvoid main() {\n  someoneOrdersElsewhere('orders shop forgets');\n  someoneOrdersToTheirFirst('orders shop silent');\n}\n")
    kept = {path: path.read_text() for path in written.parent.glob('someone_orders_to_their_*')}
    command = ['flutter', 'test', '--no-pub', '--update-goldens', 'test/stories/asking_test.dart']
    print('Running: ' + ' '.join(command), flush=True)
    said = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=300).stdout
    for what in ('they choose "My work · 7 Garden Road" and go back: the screen still says "[Check out | To Home]", and the choice is forgotten.',
                 'they go back after "Save it", and the screen reads as before it.'):
        if f'On one day {what} Would they expect that?' not in said:
            problems.append(f'Nothing asks: {what} {said[-1500:]}')
    for path, text in kept.items():
        path.write_text(text)
    asking.unlink()
    cases = project / 'test/stories/parcels_cases.txt'
    text = cases.read_text()
    cases.write_text(text.replace(' -> slow', ''))
    passed, said = tell_stories(project, '--plain-name', 'sends a parcel, on a good day',
                                'test/stories/parcels_test.dart').get('(tearDownAll)', (True, ''))
    cases.write_text(text)
    if passed or 'tapped twice: sent once' not in said or 'Send another stays in reach' in said:
        problems.append(f'A case without a place is not named, or one with a place is: {said[:600]}')
    report = project / 'weak-tests.json'
    command = [sys.executable, str(WEAK_TESTS), '--project', str(project), '--code', 'lib/feature', 'lib/loans_app.dart',
               '--tests', 'test/stories/loans_test.dart', '--each', '--parts', '2', '--json', str(report)]
    print('Running: ' + ' '.join(command), flush=True)
    completed = subprocess.run(command, capture_output=True, text=True, timeout=600)
    breaks = json.loads(report.read_text())['breaks'] if report.is_file() else []
    noticed = {one['what']: bool(one['noticed']) for one in breaks}
    if {what: noticed.get(what) for what in BREAKS} != BREAKS:
        problems.append(f'Another result of the breaks: {noticed}\n{completed.stdout}{completed.stderr}')
    print('\n'.join(problems) or 'The stories notice all planted faults.')
    return 1 if problems else 0


def verify(project, components=None, fetch=False):
    if not shutil.which('flutter') or not shutil.which('dart'):
        raise RuntimeError('Flutter and Dart are required; no SDK is installed by this check')
    design_package = sdk_design_libraries_deprecated()
    plan = assemble(project, components, design_package)
    print('Design-widget imports: ' + ('material_ui' if design_package else 'Flutter SDK'), flush=True)
    resolve = ['flutter', 'pub', 'get'] + ([] if fetch else ['--offline'])
    files = [str(path.relative_to(project)) for path in sorted(project.rglob('*.dart'))]
    commands = [resolve, ['dart', 'format', *files],
                ['flutter', 'analyze', '--no-pub', '--fatal-infos']]
    for command in commands:
        print('Running: ' + ' '.join(command), flush=True)
        completed = subprocess.run(command, cwd=project)
        if completed.returncode:
            return completed.returncode if completed.returncode > 0 else 128 - completed.returncode
    status = run_reference_tests(project)
    if status:
        return status
    for name, support in {'start': 'test/start/support', 'stories': 'test/support'}.items():
        if name in plan['components'] and check_oldest_dart(project, support):
            return 1
    if 'stories' in plan['components'] and check_stories(project):
        return 1
    if 'logger' in plan['components']:
        binary = project / 'build' / ('logger_release_smoke.exe' if os.name == 'nt' else 'logger_release_smoke')
        binary.parent.mkdir(exist_ok=True)
        for command in (['dart', 'compile', 'exe', 'tool/logger_release_smoke.dart', '-o', str(binary)],
                        [str(binary)]):
            print('Running: ' + ' '.join(command), flush=True)
            completed = subprocess.run(command, cwd=project, timeout=120)
            if completed.returncode:
                return completed.returncode if completed.returncode > 0 else 128 - completed.returncode
    return 0


def main():
    parser = argparse.ArgumentParser(description='Compile and exercise shipped core reference implementations in an isolated fixture.')
    parser.add_argument('--only', choices=['cache', 'logger', 'theme', 'capture', 'start', 'stories'], action='append')
    parser.add_argument('--fetch', action='store_true', help='Permit fixture package downloads; default resolution is offline')
    parser.add_argument('--out', type=Path, help='Keep a fixture at a new or empty directory instead of a temporary directory')
    parser.add_argument('--list', action='store_true', help='Print the selected fixture plan without writing or running tools')
    args = parser.parse_args()
    try:
        if args.list:
            print(json.dumps(fixture_plan(args.only), indent=2))
            return 0
        if args.out:
            return verify(args.out.resolve(), args.only, args.fetch)
        with tempfile.TemporaryDirectory(prefix='flutter-core-reference-') as directory:
            return verify(Path(directory), args.only, args.fetch)
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    raise SystemExit(main())

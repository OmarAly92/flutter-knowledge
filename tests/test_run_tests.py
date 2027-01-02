import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path


LONGEST_TEST = 240
ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
RUNNER = PLUGIN / 'mcp/run-tests.mjs'
SERVER = PLUGIN / 'mcp/server.mjs'
GUARD = PLUGIN / 'hooks/guard-flutter-test.mjs'
HINT = PLUGIN / 'hooks/suggest-testing-skill.mjs'
NODE = shutil.which('node')
PLATFORM = {'darwin': 'darwin-x64', 'win32': 'windows-x64'}.get(sys.platform, f'linux-{"arm64" if os.uname().machine in ("arm64", "aarch64") else "x64"}')

SOURCES = {
    'pubspec.yaml': 'name: shop\nversion: 1.0.0+1\ndependencies:\n  dio: ^5.0.0\nflutter:\n  assets:\n    - assets/translations/\n    - assets/icons/\n',
    'pubspec.lock': 'packages:\n  dio:\n    dependency: "direct main"\n    version: "5.0.0"\n  meta:\n    dependency: transitive\n    version: "1.0.0"\n',
    'assets/translations/en.json': '{\n  "trips": {"title": "Trips", "count": {"one": "One trip", "other": "{} trips"}},\n  "profile": {"title": "Me"}\n}\n',
    'assets/icons/star.svg': '<svg/>',
    'assets/icons/plain.svg': '<svg/>',
    'lib/core/l10n/locale_keys.g.dart': "abstract class LocaleKeys {\n  static const trips_title = 'trips.title';\n  static const trips_count = 'trips.count';\n  static const profile_title = 'profile.title';\n}\n",
    'lib/core/helpers/app_assets.dart': "abstract final class AppAssets {\n  static const String star =\n      'assets/icons/star.svg';\n  static const String plain = 'assets/icons/plain.svg';\n}\n",
    'lib/core/helpers/icons.g.dart': "import 'app_assets.dart';\n\nenum AppIcon {\n  star(AppAssets.star, 24),\n  plain(AppAssets.plain, 24);\n\n  const AppIcon(this.path, this.size);\n\n  final String path;\n  final double size;\n}\n",
    'lib/core/api/client.dart': "import 'package:dio/dio.dart';\n\nfinal client = Dio();\n",
    'lib/core/router/app_router.dart': "import '../../feature/profile/profile_page.dart';\nimport '../../feature/trips/trips_page.dart';\n\nclass AppRouter {}\n",
    'lib/main.dart': "import 'package:shop/core/router/app_router.dart';\n\nvoid main() => AppRouter();\n",
    'lib/feature/trips/trips_store.dart': "import 'package:shop/core/api/client.dart';\n\nclass TripsStore {}\n",
    'lib/feature/trips/trip_card.dart': "import 'package:shop/core/helpers/icons.g.dart';\n\nclass TripCard extends StatelessWidget {\n  final icon = AppIcon.star;\n}\n",
    'lib/feature/trips/trips_page.dart': "import 'package:shop/core/l10n/locale_keys.g.dart';\nimport 'trip_card.dart';\nimport 'trips_store.dart';\n\nclass TripsPage extends StatelessWidget {\n  final title = LocaleKeys.trips_title;\n}\n",
    'lib/feature/profile/profile_page.dart': "import 'package:shop/core/l10n/locale_keys.g.dart';\n\nclass ProfilePage extends StatelessWidget {\n  final title = LocaleKeys.profile_title;\n}\n",
    'test/support/pump.dart': "import 'package:flutter_test/flutter_test.dart';\n",
    'test/trips_page_test.dart': "import 'package:shop/feature/trips/trips_page.dart';\nimport 'support/pump.dart';\n\nvoid main() {}\n",
    'test/trips_store_test.dart': "import 'package:shop/feature/trips/trips_store.dart';\n\nvoid main() {}\n",
    'test/profile_page_test.dart': "import 'package:shop/feature/profile/profile_page.dart';\nimport 'support/pump.dart';\n\nvoid main() {}\n",
    'test/app_test.dart': "import 'package:shop/main.dart';\n\nvoid main() {}\n",
    'test/texts/texts_test.dart': "import 'dart:io';\n\nvoid main() => File('assets/translations/en.json').readAsStringSync();\n",
    'test/texts/written/first.txt': 'opens the app',
    'test/texts/trips_cases.txt': 'nobody has a trip',
    'test/texts/trips_test.dart': 'void main() {}\n',
}
PAGE, STORE, PROFILE, WHOLE, TEXTS, TOLD = (f'test/{name}_test.dart' for name in ('trips_page', 'trips_store', 'profile_page', 'app', 'texts/texts', 'texts/trips'))
EVERY = sorted([PAGE, STORE, PROFILE, WHOLE, TEXTS, TOLD])


FLUTTER = """#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
state = json.loads(Path(STATE).read_text())
args = sys.argv[1:]
with open(LOG, 'a') as log:
    log.write(json.dumps(['flutter', *args]) + chr(10))
if 'build/flutter_knowledge_assets_test.dart' in args[-1]:
    time.sleep(state.get('bundles for', 0))
    Path('build/unit_test_assets').mkdir(parents=True, exist_ok=True)
    Path('build/unit_test_assets/AssetManifest.bin').write_text('')
    sys.exit(0)
if '--reporter' in args and state.get('old'):
    sys.exit(64)
if state.get('says first'):
    print(state['says first'], flush=True)
    time.sleep(state['runs for'])
if state.get('waits'):
    child = subprocess.Popen(['sleep', '60'])
    with open(LOG, 'a') as log:
        log.write(json.dumps(['under', os.getpid(), child.pid]) + chr(10))
    child.wait()
print(state.get('said', ''))
sys.exit(state.get('code', 0))
"""
COMPILER = """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
output = args[args.index('--output-dill') + 1]
roots = [args[index + 1] for index, word in enumerate(args) if word == '--filesystem-root']
def note(*what):
    with open(LOG, 'a') as log:
        log.write(json.dumps(['compiler', *what]) + chr(10))
note('starts', '--initialize-from-dill' in args)
def answer():
    time.sleep(json.loads(Path(STATE).read_text()).get('compiles for', 0))
    entry = Path(roots[1], 'entry.dart').read_text()
    seen, waiting = set(), [line.split("'")[1].split('///')[1] for line in entry.splitlines() if line.startswith("import 'org-dartlang-root")]
    while waiting:
        name = waiting.pop()
        path = Path(roots[0], name)
        if name in seen or not path.exists():
            continue
        seen.add(name)
        for line in path.read_text().splitlines():
            if line.startswith('import') and 'package:shop/' in line:
                waiting.append('lib/' + line.split('package:shop/')[1].split("'")[0])
            elif line.startswith('import') and ':' not in line:
                waiting.append((path.parent / line.split("'")[1]).resolve().relative_to(Path(roots[0]).resolve()).as_posix())
    faults = [name for name in sorted(seen) if 'WRONG' in Path(roots[0], name).read_text()]
    print('result key')
    for name in faults:
        print(f"org-dartlang-root:///{name}:3:9: Error: Undefined name 'WRONG'.")
        print('void main() => WRONG;')
    Path(output).write_text('kernel')
    print('key')
    print(f'key {output} {len(faults)}', flush=True)
changed, key = [], None
for line in map(str.strip, sys.stdin):
    if key:
        if line == key:
            note('recompile', *sorted(name for name in changed if name != 'entry.dart'))
            key = None
            answer()
        else:
            changed.append(line.split('///')[1])
    elif line.startswith('compile '):
        note('compile')
        answer()
    elif line.startswith('recompile '):
        key, changed = line.split()[2], []
    elif line == 'reject':
        note('reject')
        print('result old' + chr(10) + 'old', flush=True)
"""
TESTER = """#!/usr/bin/env python3
import json, os, re, sys, time
from pathlib import Path
own = Path(sys.argv[-1]).parent
tests = re.findall(r"^  [(]'file://[^']*/shop/(test/[^']+)'", (own / 'entry.dart').read_text(), re.M)
def tell(what):
    print('@@fk ' + json.dumps(what), flush=True)
for line in sys.stdin:
    job = json.loads(line)
    file = tests[job['file']]
    with open(LOG, 'a') as log:
        log.write(json.dumps(['test', file, job.get('name'), job['takes']]) + chr(10))
        log.write(json.dumps(['ran', os.getpid(), file]) + chr(10))
        if 'families' in job:
            log.write(json.dumps(['families', file, job['families']]) + chr(10))
        if 'only' in job or 'except' in job:
            log.write(json.dumps(['part', file, job.get('only'), job.get('except')]) + chr(10))
    before = sum(json.loads(one)[:2] == ['test', file] for one in Path(LOG).read_text().splitlines())
    told = json.loads(Path(STATE).read_text()).get('tests', {}).get(file, [{'test': 'works', 'ms': 3}])
    if told and isinstance(told[0], list):
        told = told[min(before, len(told)) - 1]
    isPart = 'only' in job or 'except' in job
    for one in told:
        name = isinstance(one, dict) and (one.get('test') or one.pop('with', None))
        if name and name != '(tearDownAll)' and name not in job.get('only', [name]) or name in job.get('except', []):
            continue
        if isinstance(one, dict) and not isPart:
            one = {key: value for key, value in one.items() if key != 'errors' or not one.get('apart')}
        if one == 'dies':
            sys.exit(9)
        if one == 'waits':
            time.sleep(60)
        if isinstance(one, dict) and 'sleeps' in one:
            time.sleep(one['sleeps'])
            continue
        tell(one)
    tell({'over': True, 'memory': 1})
"""


TEN_IDLE_CORES = """
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
Object.assign(os, { availableParallelism: () => 10, loadavg: () => [1, 1, 1] });
syncBuiltinESMExports();
"""


A_HUNDRED_TIMES_FASTER = """
import { syncBuiltinESMExports } from 'node:module';
import children from 'node:child_process';
const [timeout, interval, now, start, run] = [globalThis.setTimeout, globalThis.setInterval, Date.now, Date.now(), children.execFile];
const sooner = (wait) => (wait === 60000 || wait === 120000 ? wait / 20 : wait >= 20000 ? wait / 100 : wait);
globalThis.setTimeout = (work, wait, ...more) => timeout(work, sooner(wait), ...more);
globalThis.setInterval = (work, wait, ...more) => interval(work, wait >= 5000 ? wait / 100 : wait, ...more);
Date.now = () => start + (now() - start) * 100;
children.execFile = (command, args, options, done) => run(command, args, { ...options, timeout: options.timeout >= 600000 ? options.timeout / 200 : options.timeout }, done);
syncBuiltinESMExports();
"""


@unittest.skipUnless(NODE and shutil.which('git'), 'node and git are required to run the tests of a project')
class ProjectCase(unittest.TestCase):
    def setUp(self):
        signal.signal(signal.SIGALRM, self.takes_too_long)
        signal.alarm(LONGEST_TEST)
        self.addCleanup(signal.alarm, 0)
        self.temp = tempfile.TemporaryDirectory(prefix='run-tests-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.project = self.base / 'shop'
        self.sdk = self.base / 'flutter'
        (self.base / 'tmp').mkdir()
        idle = self.base / 'idle.mjs'
        idle.write_text(TEN_IDLE_CORES)
        self.env = {**os.environ, 'TMPDIR': str(self.base / 'tmp'), 'PATH': f'{self.sdk / "bin"}{os.pathsep}{os.environ["PATH"]}', 'NODE_OPTIONS': f'--import={idle.as_uri()}'}
        for name in ('CLAUDE_PROJECT_DIR', 'CLAUDE_CODE_SESSION_ID', 'FLUTTER_KNOWLEDGE_TEST_GUARD'):
            self.env.pop(name, None)
        self.write(SOURCES)
        packages = [{'name': 'shop', 'rootUri': '../', 'packageUri': 'lib/'}, {'name': 'flutter_test', 'rootUri': (self.sdk / 'packages/flutter_test').as_uri(), 'packageUri': 'lib/'}]
        self.write({'.dart_tool/package_config.json': json.dumps({'configVersion': 2, 'packages': packages, 'flutterRoot': self.sdk.as_uri(), 'pubCache': (self.base / 'cache').as_uri()}), '.gitignore': '.dart_tool/\nbuild/\n'})
        self.git('init', '-q')
        self.commit()

    def takes_too_long(self, *_):
        raise AssertionError(f'what this waits for has not come within {LONGEST_TEST} seconds')

    def install(self, state=None):
        self.log, self.state = self.base / 'calls.log', self.base / 'state.json'
        self.tell(**(state or {}))
        cache = self.sdk / 'bin/cache'
        tools = {'bin/flutter': FLUTTER, 'bin/cache/dart-sdk/bin/dartaotruntime': COMPILER, 'bin/cache/dart-sdk/bin/dart': '#!/bin/sh\nexit 0\n', 'bin/sysctl': '#!/bin/sh\necho 1\n', f'bin/cache/artifacts/engine/{PLATFORM}/flutter_tester': TESTER}
        for name, text in tools.items():
            path = self.sdk / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.replace('STATE', repr(str(self.state))).replace('LOG', repr(str(self.log))))
            path.chmod(0o755)
        snapshot = cache / 'dart-sdk/bin/snapshots/frontend_server_aot.dart.snapshot'
        snapshot.parent.mkdir(parents=True)
        snapshot.write_text('')
        library = self.sdk / 'packages/flutter_test/lib/src/_matchers_io.dart'
        library.parent.mkdir(parents=True)
        library.write_text("import 'goldens.dart';")
        (self.sdk / 'packages/flutter_test/pubspec.yaml').write_text('name: flutter_test')

    def tell(self, **state):
        self.state.write_text(json.dumps(state))

    def calls(self, *kinds):
        found = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return [call[1:] if len(kinds) == 1 else call for call in found if call[0] in kinds]

    def write(self, files):
        for name, text in files.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def change(self, name, old, new):
        path = self.project / name
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=self.project, check=True, capture_output=True)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'step')

    def run_tests(self, *args, code=0):
        run = subprocess.run([NODE, str(RUNNER), *args], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return (run.stdout + run.stderr).strip()

    def chosen(self, *args):
        return self.run_tests('--list', *args).split()


class ChoiceTests(ProjectCase):
    def test_each_kind_of_change_runs_the_tests_that_it_can_touch(self):
        card, page = 'lib/feature/trips/trip_card.dart', 'lib/feature/trips/trips_page.dart'
        texts, keys = 'assets/translations/en.json', 'lib/core/l10n/locale_keys.g.dart'
        for title, change, expected in (
            ('a widget, through the page around it, up to the router', lambda: self.change(card, 'icon', 'sign'), [WHOLE, PAGE]),
            ('what the pages are built on', lambda: self.change('lib/feature/trips/trips_store.dart', '{}', '{ }'), [WHOLE, PAGE, STORE]),
            ('the router itself', lambda: self.change('lib/core/router/app_router.dart', '{}', '{ }'), [WHOLE]),
            ('one text', lambda: self.change(texts, '"Me"', '"You"'), [WHOLE, PROFILE, TEXTS]),
            ('one form of a text', lambda: self.change(texts, 'One trip', 'A trip'), [TEXTS]),
            ('a new text with its key', lambda: (self.change(texts, '"title": "Me"', '"title": "Me", "name": "Name"'), self.change(keys, "  static const profile_title", "  static const profile_name = 'profile.name';\n  static const profile_title")), [TEXTS]),
            ('a key that a page uses', lambda: self.change(keys, "'profile.title'", "'profile.heading'"), [WHOLE, PROFILE]),
            ('an icon, through its constant and its enum', lambda: self.write({'assets/icons/star.svg': '<svg></svg>'}), [WHOLE, PAGE]),
            ('an icon that nothing shows yet', lambda: self.write({'assets/icons/new.svg': '<svg></svg>'}), []),
            ('a package', lambda: self.change('pubspec.lock', '5.0.0', '5.1.0'), [WHOLE, PAGE, STORE]),
            ('a package that only other packages use', lambda: self.change('pubspec.lock', '1.0.0', '1.1.0'), []),
            ('the version of the app', lambda: self.change('pubspec.yaml', '1.0.0+1', '1.0.1+2'), []),
            ('the fonts', lambda: self.change('pubspec.yaml', 'flutter:\n', 'flutter:\n  fonts:\n    - family: Inter\n'), EVERY),
            ('a test', lambda: self.change(PAGE, '{}', '{ }'), [PAGE]),
            ('a helper of the tests', lambda: self.write({'test/support/pump.dart': 'void pump() {}\n'}), [PROFILE, PAGE]),
            ('the config of a folder', lambda: self.write({'test/texts/flutter_test_config.dart': 'void testExecutable() {}'}), [TEXTS, TOLD]),
            ('the written words of a story', lambda: self.write({'test/texts/written/first.txt': 'closes the app'}), [TEXTS, TOLD]),
            ('the cases of a flow', lambda: self.write({'test/texts/trips_cases.txt': 'somebody has one'}), [TOLD]),
            ('a file that is gone', lambda: (self.project / card).unlink(), [WHOLE, PAGE]),
            ('a file that has moved', lambda: self.git('mv', 'lib/feature/profile/profile_page.dart', 'lib/feature/profile/page.dart'), [WHOLE, PROFILE]),
            ('what no test sees', lambda: self.write({'README.md': 'shop', 'ios/Podfile': 'pod', 'docs/plan.yaml': 'a: b', '.github/workflows/ci.yaml': 'on: push'}), []),
        ):
            with self.subTest(title):
                change()
                self.assertEqual(self.chosen(), expected)
                self.git('reset', '-q', '--hard')
                self.git('clean', '-fdq')

    def test_a_test_that_reads_the_sources_and_a_package_beside_the_app_count_too(self):
        reads, shared = 'test/rules_test.dart', self.base / 'shared'
        self.write({reads: "import 'dart:io';\n\nvoid main() => Directory('lib/feature/trips').listSync();\n", STORE: "import 'package:shared/shared.dart';\n\nvoid main() {}\n"})
        (shared / 'lib').mkdir(parents=True)
        (shared / 'pubspec.yaml').write_text('name: shared\n')
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], {'name': 'shared', 'rootUri': shared.as_uri(), 'packageUri': 'lib/'}]}))
        for folder in (self.project, shared):
            subprocess.run(['git', 'init', '-q'], cwd=folder, check=True)
            subprocess.run(['git', 'add', '-A'], cwd=folder, check=True)
            subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'more'], cwd=folder, check=True)
        self.change('lib/feature/trips/trip_card.dart', 'icon', 'sign')
        self.assertEqual(self.chosen(), [WHOLE, reads, PAGE])
        self.git('checkout', '-q', '.')
        (shared / 'lib/shared.dart').write_text('class Shared {}')
        self.assertEqual(self.chosen(), [STORE])

    def test_what_a_change_reaches_in_a_roundabout_way_counts_too(self):
        depends = lambda name, *others: f'name: {name}\ndependencies:\n' + ''.join(f'  {other}:\n    path: ../{other}\n' for other in others)
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], *({'name': name, 'rootUri': f'../packages/{name}', 'packageUri': 'lib/'} for name in 'abc')]}))
        os_name = {'darwin': 'mac-os', 'win32': 'windows'}.get(sys.platform, 'linux')
        self.write({
            'packages/a/pubspec.yaml': depends('a', 'b'), 'packages/b/pubspec.yaml': depends('b', 'c'), 'packages/c/pubspec.yaml': depends('c'), 'packages/c/lib/c.dart': 'class C {}\n',
            'lib/core/sizes.dart': 'abstract final class Sizes {\n  static const double base = 4;\n  static const double wide = 40;\n  static const double wider = 60;\n  static const double widest = 80;\n  static const double narrow = 20;\n  static const double narrower = 10;\n  static final double twice = base * 2;\n}\n',
            'lib/core/skins.dart': 'enum Skin {\n  light(1),\n  dark(2);\n\n  const Skin(this.number);\n\n  final int number;\n}\n',
            'lib/feature/orders/orders_repository.dart': 'abstract class OrdersRepository {}\n',
            'lib/feature/orders/orders_repository_impl.dart': "import 'orders_repository.dart';\n\nclass OrdersRepositoryImpl implements OrdersRepository {}\n",
            'lib/feature/orders/orders_injection.dart': "import 'orders_repository.dart';\nimport 'orders_repository_impl.dart';\n",
            'lib/feature/orders/orders_page.dart': "import 'orders_repository.dart';\n\nclass OrdersPage extends StatelessWidget {\n  final title = 'trips.$kind'.tr();\n}\n",
            'tool/words.dart': "const words = 'one';\n",
            'test/package_test.dart': "import 'package:a/a.dart';\n\nvoid main() {}\n", 'test/sizes_test.dart': "import 'package:shop/core/sizes.dart';\n\nvoid main() => Sizes.twice;\n",
            'test/skins_test.dart': "import 'package:shop/core/skins.dart';\n\nvoid main() => Skin.values;\n", 'test/orders_test.dart': "import 'package:shop/feature/orders/orders_injection.dart';\nimport 'package:shop/feature/orders/orders_page.dart';\n\nvoid main() {}\n",
            'test/tool_test.dart': "import '../tool/words.dart';\n\nvoid main() => words;\n", 'test/goldens/trips.png': 'png', 'test/feature/deep/trips_golden_test.dart': "void main() => matchesGoldenFile('../../goldens/trips.png');\n",
            'test/elsewhere_test.dart': f"// Not there\n@TestOn('!{os_name} || browser')\nlibrary;\n\nvoid main() {{}}\n", 'test/here_test.dart': f"@TestOn('vm && ({os_name} || chrome)')\nlibrary;\n\nvoid main() {{}}\n",
        })
        self.commit()
        for title, change, expected in (
            ('a package that a package of a package uses', lambda: self.change('packages/c/lib/c.dart', '{}', '{ }'), ['test/package_test.dart']),
            ('a constant that its own file reads again', lambda: self.change('lib/core/sizes.dart', 'base = 4', 'base = 5'), ['test/sizes_test.dart']),
            ('a constant that nothing reads', lambda: self.change('lib/core/sizes.dart', 'wide = 40', 'wide = 50'), []),
            ('one more value of an enum', lambda: self.change('lib/core/skins.dart', 'dark(2);', 'dark(2),\n  sepia(3);'), ['test/skins_test.dart']),
            ('another number of an enum', lambda: self.change('lib/core/skins.dart', 'dark(2)', 'dark(1)'), ['test/skins_test.dart']),
            ('what only the injection names', lambda: self.change('lib/feature/orders/orders_repository_impl.dart', '{}', '{ }'), ['test/orders_test.dart']),
            ('a text whose key is put together', lambda: self.change('assets/translations/en.json', '"title": "Trips"', '"title": "Journeys"'), [WHOLE, 'test/orders_test.dart', TEXTS, PAGE]),
            ('a file beside lib and test', lambda: self.change('tool/words.dart', 'one', 'two'), ['test/tool_test.dart']),
        ):
            with self.subTest(title):
                change()
                chosen = self.chosen()
                self.git('reset', '-q', '--hard')
                self.assertEqual(chosen, expected)
        self.write({'test/goldens/trips.png': 'other'})
        self.assertIn('test/feature/deep/trips_golden_test.dart', self.chosen(), 'a picture that a test far away compares')
        self.assertEqual([one for one in self.chosen('--all') if 'here' in one], ['test/here_test.dart'])

    def test_what_goes_by_another_name_counts_too(self):
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], {'name': 'words', 'rootUri': '../packages/words', 'packageUri': 'lib/'}]}))
        test = lambda *imports: ''.join(f"import '{one}';\n" for one in imports) + '\nvoid main() {}\n'
        enum = 'enum Status {\n' + ',\n'.join(f"  {name}('{name.upper()}', {number})" for number, name in enumerate(('open', 'waiting_for_the_seller', 'on_the_way_to_you', 'over', 'taken_back_by_the_seller', 'taken_back_by_the_buyer', 'run_out_of_time', 'full'))) + ';\n\n  const Status(this.key, this.order);\n\n  final String key;\n  final int order;\n'
        self.write({
            'lib/core/ends.dart': "abstract final class Ends {\n  static const base = '/v1';\n  static const trips = '$base/trips';\n  static const cars = '${base}/cars';\n  static const people = '/people';\n  static const stops = '/stops';\n}\n",
            'lib/core/sizes.dart': "abstract final class Sizes {\n  static const small = 4.0;\n  static const middle = 8.0;\n  static const large = 16.0;\n  static const larger = 24.0;\n  static const huge = 32.0;\n  // The seller's card\n  static double get card => small * 3; // as the design's\n}\n",
            'lib/core/status.dart': enum + '  static Status of(String key) => values.firstWhere((one) => one.key == key);\n}\n',
            'lib/core/trip.dart': "import 'package:shop/core/status.dart';\n\nfinal isOver = Status.of('OVER').order;\n",
            'lib/core/pictures.dart': "abstract final class Pictures {\n  static const _icons = 'assets/icons';\n  static const heart = '$_icons/heart.svg';\n}\n",
            'lib/core/glyphs.dart': "import 'pictures.dart';\n\nenum Glyph {\n  heart(Pictures.heart);\n\n  const Glyph(this.path);\n\n  final String path;\n\n  static const liked = heart;\n}\n",
            'lib/core/heart_button.dart': "import 'package:shop/core/glyphs.dart';\n\nclass HeartButton extends StatelessWidget {\n  final glyph = Glyph.liked;\n}\n",
            'lib/core/cities.dart': "Future<String> cities() => rootBundle.loadString('assets/data/cities.json');\n", 'lib/core/hello.dart': "Future<String> hello() => rootBundle.loadString('assets/words/hello.txt');\n",
            'lib/core/labels.dart': "String labelOf(String status) => 'status_$status'.tr();\n", 'lib/core/plus.dart': "String plusOf(String status) => ('state.' + status).tr();\n",
            'lib/core/counts.dart': "String countOf(String key) => '$key.zero'.tr();\nString wordOf(String one, String two) => 'word_${one}_of_$two';\n",
            'assets/icons/heart.svg': '<svg/>', 'assets/data/cities.json': '{"1": "Cairo", "2": "Giza"}\n', 'assets/words/hello.txt': 'hello\n', 'assets/translations/ar.json': '{"status_open": "Open", "state": {"full": "Full"}, "seats": {"zero": "None", "many": "Many"}, "word_end_of_trip": "Bye", "word_end": "End"}\n',
            'packages/words/pubspec.yaml': 'name: words\n', 'packages/words/lib/words.dart': 'class Words {}\n', 'packages/words/assets/list.json': '[1]\n', 'packages/words/README.md': 'Words\n',
            'test/support/fixture.dart': "import 'dart:io';\n\nString fixture(String name) {\n  final folder = Directory.current.path.replaceAll('/test', '');\n  return File('$folder/test/fixtures/$name').readAsStringSync();\n}\n",
            'test/fixtures/trip.json': '{"seats": 3}\n', 'test/feature/deep/model_test.dart': test('../../support/fixture.dart'),
            **{f'test/{name}_test.dart': test(f'package:shop/core/{name}.dart') for name in ('ends', 'sizes', 'trip', 'heart_button', 'cities', 'hello', 'labels', 'plus', 'counts')}, 'test/words_test.dart': test('package:words/words.dart'),
            'test/ends_test.dart': "import 'package:shop/core/ends.dart';\n\nvoid main() => Ends.trips;\n",
        })
        self.change('pubspec.yaml', '    - assets/icons/\n', '    - assets/icons/\n    - assets/data/\n    - assets/words/\n')
        self.commit()
        for title, change, expected in (
            ('a constant inside the text of others', lambda: self.change('lib/core/ends.dart', "'/v1'", "'/v2'"), ['test/ends_test.dart']),
            ('a constant used after a note with an apostrophe', lambda: self.change('lib/core/sizes.dart', '4.0', '5.0'), ['test/sizes_test.dart']),
            ('an enum that its own file reads through its values', lambda: self.change('lib/core/status.dart', "'OVER', 3", "'OVER', 2"), ['test/trip_test.dart']),
            ('an icon whose place is put together, under a second name', lambda: self.write({'assets/icons/heart.svg': '<svg></svg>'}), ['test/heart_button_test.dart']),
            ('a list of names that is no translation', lambda: self.change('assets/data/cities.json', 'Giza', 'Luxor'), ['test/cities_test.dart']),
            ('a folder that is no longer bundled', lambda: self.change('pubspec.yaml', '    - assets/words/\n', ''), ['test/hello_test.dart']),
            ('a key put together with an underscore', lambda: self.change('assets/translations/ar.json', '"Open"', '"Free"'), ['test/labels_test.dart']),
            ('a key put together with a plus', lambda: self.change('assets/translations/ar.json', '"Full"', '"Taken"'), ['test/plus_test.dart']),
            ('a key whose end is fixed', lambda: self.change('assets/translations/ar.json', '"None"', '"Nobody"'), ['test/counts_test.dart']),
            ('a key with parts in the middle', lambda: self.change('assets/translations/ar.json', '"Bye"', '"Goodbye"'), ['test/counts_test.dart']),
            ('keys that no form fits', lambda: (self.change('assets/translations/ar.json', '"Many"', '"Several"'), self.change('assets/translations/ar.json', '"End"', '"Over"')), []),
            ('a file that a helper finds from the folder of the process', lambda: self.change('test/fixtures/trip.json', '3', '4'), ['test/feature/deep/model_test.dart']),
            ('an asset of a package of the project', lambda: self.change('packages/words/assets/list.json', '1', '2'), ['test/words_test.dart']),
            ('what says something about a package', lambda: self.change('packages/words/README.md', 'Words', 'Words!'), []),
        ):
            with self.subTest(title):
                change()
                chosen = self.chosen()
                self.git('reset', '-q', '--hard')
                self.assertEqual(chosen, expected)

    def test_what_only_looks_untouched_counts_too(self):
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], {'name': 'ui', 'rootUri': '../packages/ui', 'packageUri': 'lib/'}]}))
        shows = lambda name, code: f'class {name} extends StatelessWidget {{\n  final icon = {code};\n}}\n'
        palette = lambda name, ink: f'abstract final class {name} {{\n  static const ink = {ink};\n  static const paper = 2;\n  static const line = 3;\n  static const faint = 4;\n}}\n'
        self.write({
            'lib/core/palettes.dart': palette('LightPalette', 10) + '\n' + palette('DarkPalette', 20),
            'lib/core/steps.dart': 'enum Step {\n  first(Colors.red),\n  second(Colors.blue),\n' + ''.join(f'  the_step_with_number_{number}(Color(0xFF{number}{number}{number}000)),\n' for number in range(2, 8)) + '  last(Colors.green);\n\n  const Step(this.color);\n\n  final Color color;\n}\n',
            'lib/core/places.dart': 'enum Side { left, right }\n\nabstract final class Gaps {\n  static const small = 4;\n' + ''.join(f'  static const the_gap_with_number_{number} = {number};\n' for number in range(12)) + '}\n\nint gapOf(Side side) => twice(Gaps.small);\n',
            'lib/core/bell.dart': "final bell = Image.asset('assets/pictures/bell.png');\n", 'lib/core/art.dart': "final art = Image.asset('assets/art/boat.png');\n", 'lib/core/quoted.dart': "final quoted = Image.asset('assets/quoted/car.png');\n",
            'lib/core/kinds.dart': "const folder = 'assets/kinds';\n\nWidget kindOf(Kind kind) => SvgPicture.asset('$folder/${kind.name}.svg');\n", 'lib/core/about.dart': "final about = SvgPicture.asset('assets/kinds/bus.svg');\n",
            'lib/core/state_label.dart': "String labelOf(TripState state) => state.name.tr();\n", 'lib/core/welcome.dart': "final welcome = 'greeting.welcome'.tr();\n", 'lib/core/titles.dart': "String titleOf(String kind) => (kind + '_title').tr();\n",
            'lib/gen/assets.gen.dart': "class $IconsGen {\n  /// File path: assets/drawn/car.svg\n  SvgGenImage get car => const SvgGenImage('assets/drawn/car.svg');\n  SvgGenImage get bus => const SvgGenImage('assets/drawn/bus.svg');\n}\n",
            'lib/core/car_button.dart': "import 'package:shop/gen/assets.gen.dart';\n\n" + shows('CarButton', 'Assets.icons.car'), 'lib/core/bus_button.dart': "import 'package:shop/gen/assets.gen.dart';\n\n" + shows('BusButton', 'Assets.icons.bus'),
            'lib/core/logo.dart': "final logo = Image.asset('assets/logo.png', package: 'ui');\n", 'packages/ui/pubspec.yaml': 'name: ui\n', 'packages/ui/assets/logo.png': 'logo', 'packages/ui/lib/ui.dart': '',
            'assets/pictures/bell.png': '1', 'assets/pictures/3.0x/bell.png': '3', 'assets/art/boat.png': 'boat', 'assets/quoted/car.png': 'car', 'assets/kinds/bus.svg': '<svg/>', 'assets/kinds/van.svg': '<svg/>', 'assets/drawn/car.svg': '<svg/>', 'assets/drawn/bus.svg': '<svg/>',
            'assets/translations/ar.json': '{"open": "Open", "app": "Shop", "greeting": {"welcome": "Welcome to @:app"}, "city_title": "City"}\n',
            'test/storage_test.dart': "import 'dart:io';\n\nvoid main() => File('${Directory.systemTemp.path}/kept').readAsStringSync();\n",
            'test/feature/card_golden_test.dart': "void main() => matchesGoldenFile('goldens/card.png');\n", 'test/feature/goldens/card.png': 'card', 'test/feature/goldens/failures/card_testImage.png': 'failed',
            **{f'test/{name}_test.dart': f"import 'package:shop/core/{name}.dart';\n\nvoid main() {{}}\n" for name in ('palettes', 'steps', 'places', 'bell', 'art', 'quoted', 'kinds', 'about', 'state_label', 'welcome', 'titles', 'car_button', 'bus_button', 'logo')},
        })
        self.write({'test/palettes_test.dart': "import 'package:shop/core/palettes.dart';\n\nvoid main() => LightPalette.ink;\n"})
        self.change('pubspec.yaml', '    - assets/icons/\n', '    - assets/icons/\n    - assets/pictures/\n    - path: assets/art/\n      flavors:\n        - test\n    - "assets/quoted/"  # drawn by hand\n    - assets/kinds/\n    - assets/drawn/\n')
        self.commit()
        temporary = 'test/storage_test.dart'
        for title, change, expected in (
            ('the first of two lists with the same names', lambda: self.change('lib/core/palettes.dart', 'ink = 10', 'ink = 11'), ['test/palettes_test.dart', temporary]),
            ('values in another order', lambda: self.change('lib/core/steps.dart', '  first(Colors.red),\n  second(Colors.blue),\n', '  second(Colors.blue),\n  first(Colors.red),\n'), ['test/steps_test.dart', temporary]),
            ('what stands behind an enum of one line', lambda: self.change('lib/core/places.dart', 'twice(Gaps.small)', 'twice(Gaps.the_gap_with_number_3)'), ['test/places_test.dart', temporary]),
            ('a picture for sharper screens', lambda: self.write({'assets/pictures/3.0x/bell.png': 'other'}), ['test/bell_test.dart', temporary]),
            ('a folder that is bundled by its path', lambda: self.write({'assets/art/boat.png': 'other'}), ['test/art_test.dart', temporary]),
            ('a folder in quotes', lambda: self.write({'assets/quoted/car.png': 'other'}), ['test/quoted_test.dart', temporary]),
            ('an icon by the name of a value, although another file names it too', lambda: self.write({'assets/kinds/bus.svg': '<svg></svg>'}), ['test/about_test.dart', 'test/kinds_test.dart', temporary]),
            ('the name of a value as the key', lambda: self.change('assets/translations/ar.json', '"Open"', '"Free"'), ['test/state_label_test.dart', temporary]),
            ('a text inside another one', lambda: self.change('assets/translations/ar.json', '"Shop"', '"Store"'), ['test/state_label_test.dart', temporary, 'test/welcome_test.dart']),
            ('a key whose end is added', lambda: self.change('assets/translations/ar.json', '"City"', '"Town"'), ['test/state_label_test.dart', temporary, 'test/titles_test.dart']),
            ('an icon behind a generated class', lambda: self.write({'assets/drawn/car.svg': '<svg></svg>'}), ['test/car_button_test.dart', temporary]),
            ('an asset of a package that nobody imports', lambda: self.write({'packages/ui/assets/logo.png': 'other'}), ['test/logo_test.dart', temporary]),
            ('a picture that is approved, beside a test with files of its own', lambda: self.write({'test/feature/goldens/card.png': 'other'}), ['test/feature/card_golden_test.dart', temporary]),
            ('the cases of a flow, beside a test with files of its own', lambda: self.write({'test/texts/trips_cases.txt': 'somebody has one'}), [temporary, TOLD]),
            ('what Flutter drew for a failure', lambda: self.write({'test/feature/goldens/failures/card_testImage.png': 'again'}), []),
        ):
            with self.subTest(title):
                change()
                chosen = self.chosen()
                self.git('reset', '-q', '--hard')
                self.assertEqual(chosen, sorted(expected))

    def test_after_a_commit_the_tests_are_those_of_the_commit(self):
        self.change('lib/feature/profile/profile_page.dart', 'title', 'heading')
        self.commit()
        self.assertEqual(self.chosen(), [WHOLE, PROFILE])


class Session:
    def __init__(self, case):
        self.case = case
        self.count = 0
        self.process = subprocess.Popen([NODE, str(SERVER)], cwd=case.project, env=case.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(self, method, **what):
        self.process.stdin.write(json.dumps({'jsonrpc': '2.0', 'method': method, **what}) + '\n')
        self.process.stdin.flush()

    def start(self, **arguments):
        self.count += 1
        self.send('tools/call', id=self.count, params={'name': 'run_tests', 'arguments': arguments})

    def ask(self, **arguments):
        self.start(**arguments)
        while True:
            told = json.loads(self.process.stdout.readline())
            if told['id'] == self.count:
                return told['result']['content'][0]['text']

    def close(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
            self.process.wait(timeout=20)
            self.process.stdout.close()


class RunTests(ProjectCase):
    def test_a_session_compiles_once_and_then_only_what_changed(self):
        def shows(*names):
            return [{'test': 'works', 'ms': 3}, {'built': [*names, 'MaterialApp']}]

        self.install({'tests': {PAGE: shows('TripsPage', 'TripCard'), PROFILE: shows('ProfilePage'), WHOLE: shows('TripsPage', 'TripCard', 'ProfilePage')}})
        self.write({'test/browser_test.dart': "@TestOn('browser')\nlibrary;\n"})
        self.commit()
        session = Session(self)
        self.addCleanup(session.close)
        self.assertRegex(session.ask(all=True), r'^All 6 tests of 6 files passed in [\d.]+ s\.$')
        self.assertEqual(len(self.calls('flutter')), 1)
        card = 'lib/feature/trips/trip_card.dart'
        self.change(card, 'icon', 'sign')
        self.assertRegex(session.ask(), r'^All 2 tests of 2 files passed in [\d.]+ s\. These are what your changes can touch, of 6 files; `all` runs every one, once before you are done\.\nAnalysis of the changed Dart file: nothing to fix\.$')
        self.assertEqual(sorted(self.calls('flutter', 'compiler', 'test')), [['compiler', 'recompile', card], ['test', WHOLE, None, False], ['test', PAGE, None, False]])
        self.write({PAGE: "import 'package:shop/feature/trips/trips_page.dart';\n\nvoid main() => WRONG;\n"})
        broken = session.ask(tests=['test'])
        self.assertRegex(broken, r'^5 tests of 6 files passed in [\d.]+ s, and 1 file did not run\.')
        self.assertIn(f"- `{PAGE}` did not run: it does not compile. {PAGE}:3:9: Error: Undefined name 'WRONG'.", broken)
        self.assertEqual(sorted(call[0] for call in self.calls('test')), sorted(set(EVERY) - {PAGE}))
        self.change(card, 'sign', 'WRONG')
        self.git('checkout', '-q', PAGE)
        self.assertEqual(session.ask(), f"The tests do not compile, so none ran:\n{card}:3:9: Error: Undefined name 'WRONG'.\nvoid main() => WRONG;")
        self.change(card, 'WRONG', 'icon')
        self.calls('test')
        self.assertIn('The 1 test of 1 file passed', session.ask(tests=[PAGE], name='works', pictures='take'))
        self.assertEqual(self.calls('compiler', 'test'), [['compiler', 'reject'], ['compiler', 'recompile', card, PAGE], ['test', PAGE, 'works', True]])
        self.assertIn('there are no tests under `test/nothing`.', session.ask(tests=['test/nothing']))
        children = subprocess.run(['pgrep', '-P', str(session.process.pid)], capture_output=True, text=True).stdout.split()
        self.assertEqual(len(children), 1)
        session.close()
        left = subprocess.run(['ps', '-o', 'pid=', '-p', children[0]], capture_output=True, text=True).stdout.strip()
        self.assertEqual(left, '')
        self.assertEqual([path.name for path in (self.base / 'tmp/flutter-knowledge-tests').glob('*/run-*')], [])

    def test_many_files_run_behind_other_work_also_when_the_run_itself_stands_back(self):
        many = {f'test/many/one_{number}_test.dart': 'void main() {}\n' for number in range(24)}
        self.write(many)
        self.install()
        run = subprocess.run(['nice', '-n', '15', NODE, str(RUNNER), 'test/many'], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        self.assertIn('24 files', run.stdout)
        self.assertEqual([call for call in self.calls('flutter') if 'test/many' in call], [], 'the engine has to run them itself')

    def test_what_failed_is_told_with_its_place_and_its_reason(self):
        overflow = ['The following assertion was thrown during layout:', 'A RenderFlex overflowed by 23 pixels on the bottom.', '', 'The relevant error-causing widget was:',
                    '  Column Column:org-dartlang-root:///lib/feature/trips/trips_page.dart:12:11', 'The overflowing RenderFlex has an orientation of Axis.vertical.', 'When the exception was thrown, this was the stack:']
        self.install({'tests': {
            STORE: [{'test': 'adds a trip', 'ms': 3, 'errors': [{'error': 'Expected: <2>\n  Actual: <1>\n', 'stack': '#0  fail (package:matcher/expect.dart:149:31)\n#1  main (org-dartlang-root:///test/trips_store_test.dart:9:5)'}]},
                    {'test': 'counts', 'ms': 1}, {'skipped': 2}],
            PAGE: [{'test': 'has room', 'ms': 9, 'errors': [{'error': 'Test failed. See exception logs above.', 'stack': ''}], 'prints': overflow}],
            PROFILE: [{'broken': 'Bad state: no phone\n#0 main'}],
            WHOLE: ['dies'],
        }})
        told = self.run_tests('--all', code=1)
        self.assertRegex(told, r'^2 of 5 tests of 6 files failed, in [\d.]+ s\. 2 tests are marked to be skipped\.\n')
        self.assertIn('- `test/trips_store_test.dart` "adds a trip" at test/trips_store_test.dart:9:\n  Expected: <2>\n    Actual: <1>\n', told)
        self.assertIn('- `test/trips_page_test.dart` "has room" at lib/feature/trips/trips_page.dart:12:\n  A RenderFlex overflowed by 23 pixels on the bottom.\n'
                      '  The relevant error-causing widget was:\n    Column Column:lib/feature/trips/trips_page.dart:12:11\n', told)
        self.assertIn('- `test/profile_page_test.dart` did not run: Bad state: no phone #0 main', told)
        self.assertIn('- `test/app_test.dart` did not run: its process ended or said nothing for two minutes.', told)
        self.assertNotIn('Axis.vertical', told)

    def test_a_file_that_fails_runs_once_more_before_it_is_told(self):
        fails = [{'test': 'works', 'ms': 3, 'errors': [{'error': 'too slow', 'stack': ''}]}]
        self.install({'tests': {PAGE: [fails, [{'test': 'works', 'ms': 3}]], STORE: [['dies'], [{'test': 'works', 'ms': 3}]], PROFILE: [fails, fails]}})
        told = self.run_tests('--all', code=1)
        self.assertIn('1 of 6 tests of 6 files failed', told)
        self.assertIn(f'- `{PROFILE}` "works":\n  too slow', told)
        self.assertIn(f'Failed at first and passed at a second try alone: `{PAGE}`, `{STORE}`. Such a test depends on the time, on chance or on the load.', told)
        ran = [call[0] for call in self.calls('test')]
        self.assertEqual({name: ran.count(name) for name in EVERY}, {**dict.fromkeys(EVERY, 1), PAGE: 2, STORE: 2, PROFILE: 2})

    def test_the_first_try_counts_where_a_second_one_would_hide_something(self):
        written = [{'test': 'opens the app', 'ms': 3, 'errors': [{'error': 'Now written in test/tales/written/first.txt: read it.', 'stack': ''}]}]
        fails = [{'test': 'works', 'ms': 3, 'errors': [{'error': 'too slow', 'stack': ''}]}]
        good = [{'test': 'works', 'ms': 3}]
        tale = 'test/tales/first_test.dart'
        self.write({'test/support/pump.dart': "import 'package:flutter_test/flutter_test.dart';\n\nvoid notes() => File('build/notes.txt').writeAsStringSync('');\n"})
        self.write({tale: "import '../support/tale.dart';\n\nvoid main() => tale();\n", 'test/support/tale.dart': "part 'tale_file.dart';\n",
                    'test/support/tale_file.dart': "part of 'tale.dart';\n\nvoid tale() => fail('Now written in $file: read it as the person.');\n", **{f'test/many/one_{number}_test.dart': f"void main() {{}}\n{' ' * 300}" for number in range(12)}})
        self.install({'tests': {tale: [written, good], PAGE: [fails, good]}})
        told = self.run_tests('--all', code=1)
        self.assertIn(f'- `{tale}` "opens the app":\n  Now written in test/tales/written/first.txt: read it.', told)
        self.assertIn(f'at a second try alone: `{PAGE}`.', told)
        ran = self.calls('ran')
        self.assertEqual([file for _, file in ran].count(tale), 1)
        (process,) = [process for process, file in ran if file == tale]
        self.assertEqual([file for one, file in ran if one == process][0], tale, 'what writes files gets a tester that has run nothing yet')
        self.tell(tests={PAGE: [fails, good]})
        self.assertIn('too slow', self.run_tests(PAGE, code=1))
        self.assertEqual(self.calls('test'), [[PAGE, None, False]], 'one that ran alone is not run again')
        self.tell(tests={PAGE: [['dies'], good]})
        self.assertIn('Failed at first and passed', self.run_tests(PAGE))

    def test_nothing_runs_again_while_nothing_has_changed_since_it_passed(self):
        self.install()
        self.write({'design/api.md': 'GET /trips', '.gitignore': '.dart_tool/\nbuild/\n*.g.dart\n'})
        self.assertRegex(self.run_tests('--all'), r'^All 6 tests of 6 files passed in [\d.]+ s\.$')
        self.calls('test')
        self.assertRegex(self.run_tests('--all'), r'^All 6 tests of 6 files passed in [\d.]+ s\. That was a moment ago, and nothing has changed since, so nothing ran again\.$')
        self.assertIn('so nothing ran again.', self.run_tests(PAGE, STORE))
        self.assertEqual(self.calls('test'), [])
        for title, change in (
            ('a source', lambda: self.change('lib/feature/trips/trip_card.dart', 'icon', 'sign')), ('a text', lambda: self.change('assets/translations/en.json', '"Me"', '"You"')),
            ('a file beside the code', lambda: self.write({'design/api.md': 'GET /tours'})), ('a file that git leaves out', lambda: self.write({'lib/core/l10n/more.g.dart': 'const more = 1;\n'})),
            ('a commit', self.commit), ('the packages', lambda: self.change('.dart_tool/package_config.json', '"configVersion": 2', '"configVersion": 2, "generator": "pub"')),
        ):
            with self.subTest(title):
                change()
                self.assertNotIn('ran again', self.run_tests('--all'))
                self.assertEqual(len(self.calls('test')), 6)
        self.run_tests('--name', 'works', PAGE)
        self.run_tests('--take', PAGE)
        self.assertEqual(self.calls('test'), [[PAGE, 'works', False], [PAGE, None, True]])
        self.run_tests(PAGE)
        self.calls('test')
        self.assertNotIn('ran again', self.run_tests(PAGE, STORE), 'the other one has not passed yet')
        self.run_tests(PAGE)
        record = next(path for path in (self.base / 'tmp').glob('flutter-knowledge-tests-*.json') if 'state' in path.read_text())
        known = json.loads(record.read_text())
        record.write_text(json.dumps({**known, 'at': known['at'] - 16 * 60000}))
        self.assertNotIn('ran again', self.run_tests(PAGE), 'a test may depend on the time')
        self.tell(tests={PAGE: [{'test': 'works', 'ms': 3, 'errors': [{'error': 'too slow', 'stack': ''}]}]})
        self.change('lib/feature/trips/trip_card.dart', 'sign', 'icon')
        self.calls('test')
        for _ in range(2):
            self.run_tests(PAGE, code=1)
        self.assertEqual(self.calls('test'), [[PAGE, None, False]] * 2, 'what has failed is worth another try')

    def test_what_a_test_says_to_the_agent_is_passed_on(self):
        self.install({'tests': {PAGE: [{'said': 'No tale touches [Save]'}, {'test': 'works', 'ms': 3}, {'said': ''}, {'said': '  and nothing else'}], STORE: [{'test': 'works', 'ms': 3}, {'said': ''}]}})
        self.assertRegex(self.run_tests('--all'), r'^All 6 tests of 6 files passed in [\d.]+ s\.\nNo tale touches \[Save\]\n\n  and nothing else$')
        self.change('test/support/pump.dart', 'flutter_test.dart', 'widgets.dart')
        self.tell(tests={PAGE: [{'said': f'line {number}'} for number in range(230)], STORE: [{'said': 'Short'}, {'test': 'works', 'ms': 3, 'errors': [{'error': 'wrong', 'stack': ''}]}]})
        told = self.run_tests(PAGE, STORE, code=1).split('\n')
        self.assertEqual(told[1:5], [f'- `{STORE}` "works":', '  wrong', f'`{PAGE}` says:', 'line 0'])
        self.assertEqual(told[-1], '… 33 more')
        changed = lambda name, *lines: [{'said': f'test/tales/written/{name}.txt reads differently. Is every line meant?'}, *({'said': line} for line in lines)]
        self.change('test/support/pump.dart', 'widgets.dart', 'material.dart')
        self.tell(tests={PAGE: [*(line for name in 'abcde' for line in changed(name, '  was: Pay', '  now: Send')), *changed('f', '  now: Send'), {'said': 'On one day'}, {'test': 'works', 'ms': 3}]})
        self.assertEqual(self.run_tests(PAGE).split('\n')[1:], [
            'test/tales/written/a.txt, test/tales/written/b.txt, test/tales/written/c.txt and 2 more read differently in the same way. Is every line meant?', '  was: Pay', '  now: Send',
            'test/tales/written/f.txt reads differently. Is every line meant?', '  now: Send', 'On one day'])

    def test_a_long_file_of_stories_is_split_over_several_testers_and_told_as_one(self):
        tale = 'test/tales/long_test.dart'
        self.write({tale: "import '../support/tale.dart';\n\nvoid main() => tale();\n", 'test/support/tale.dart': "final runner = Zone.current[#stories];\n"})
        def day(name, at, ms=3000, **more):
            return {'test': name, 'at': at, 'ms': ms, **more}
        wrong = {'errors': [{'error': 'Step 2 is not as written', 'stack': ''}]}
        names = [f'on day {number}' for number in range(6)]
        self.install({'tests': {tale: [day(name, at) for at, name in enumerate(names)], PAGE: [day('works', 0, 20000)]}})
        self.run_tests(tale, PAGE)
        self.assertEqual(self.calls('part'), [], 'how long each test takes is not known yet')
        self.change('test/support/tale.dart', 'runner', 'shares')
        self.assertRegex(self.run_tests(tale, PAGE), r'^All 7 tests of 2 files passed in [\d.]+ s\.$')
        parts = self.calls('part')
        self.assertEqual(sorted(file for file, _, _ in parts), [tale] * 3)
        only = [name for _, some, _ in parts for name in some or []]
        ((_, _, others),) = [part for part in parts if part[1] is None]
        self.assertEqual((sorted(only), len(set(only))), (sorted(others), 4), 'each test runs in one of them')
        ends = day('(tearDownAll)', 9, 1, errors=[{'error': 'Nobody lives this case', 'stack': ''}])
        self.tell(tests={tale: [*(day(name, at, **(wrong if at in (0, 1, 2, 5) else {})) for at, name in enumerate(names)), day('a new day', 6), ends, {'said': 'On one day'}]})
        self.change('test/support/tale.dart', 'shares', 'parts')
        told = self.run_tests(tale, code=1)
        self.assertRegex(told, r'^5 of 8 tests of 1 file failed, in [\d.]+ s\.\n')
        self.assertEqual(told.split('\n')[1:], [f'- `{tale}` 4 tests alike, "on day 0", "on day 1", "on day 2" and 1 more:', '  Step 2 is not as written', f'- `{tale}` "(tearDownAll)":', '  Nobody lives this case', 'On one day'])
        self.assertEqual(len(self.calls('part')), 3)
        self.run_tests(tale, '--name', 'on day 0', code=1)
        self.run_tests(tale, '--take', code=1)
        self.assertEqual(self.calls('part'), [], 'a part of the tests, or new texts, run in one')

    def test_a_split_file_is_told_and_known_like_a_whole_one(self):
        tale, wrong = 'test/tales/long_test.dart', [{'error': 'too slow', 'stack': ''}]
        names = [f'on day {number}' for number in range(4)]
        self.write({tale: "import '../support/tale.dart';\n\nvoid main() => tale();\n", 'test/support/tale.dart': 'final runner = Zone.current[#stories];\n// 1\n',
                    'lib/feature/trips/refusal.dart': 'class Refusal extends StatelessWidget {}\n'})
        day = lambda at, ms=4000, **more: {'test': names[at], 'at': at, 'ms': ms, **more}
        days = lambda **more: [day(at, 4000 + at, **(more if at == 0 else {})) for at in range(4)]
        self.install({'tests': {tale: [*days(), {'built': ['TripsPage'], 'with': names[1]}, {'built': ['Refusal'], 'with': names[0]}]}})
        self.commit()
        def again(*args, code=0, **state):
            again.count += 1
            text = (self.project / 'test/support/tale.dart').read_text()
            self.write({'test/support/tale.dart': f"{text.split('//')[0]}// {again.count}\n"})
            if state:
                self.tell(**state)
            told = self.run_tests(*args, code=code)
            return told, self.calls('part')
        again.count = 1
        self.run_tests(tale)
        told, parts = again(tale)
        self.assertEqual(len(parts), 3)
        self.commit()
        self.write({'lib/feature/trips/refusal.dart': 'class Refusal extends StatelessWidget {\n  final seats = 3;\n}\n'})
        self.assertIn(tale, self.chosen(), 'what only one of the parts has built counts too')
        self.git('checkout', '-q', '.')
        slower = [day(at, 9000 - 1000 * at) for at in range(4)]
        again(tale, tests={tale: slower})
        _, same = again(tale)
        only = lambda some: sorted(sorted(names) for _, names, _ in some if names)
        self.assertEqual(only(same), only(parts), 'the days stay together, however long they take')
        told, _ = again(tale, code=1, tests={tale: [*days(errors=wrong), day(1, errors=wrong), {'test': names[1], 'at': 1, 'ms': 5}]})
        self.assertRegex(told, r'^2 of 6 tests of 1 file failed')
        self.assertIn('"on day 0", "on day 1":\n  too slow', told)
        told, _ = again(tale, STORE, code=1, tests={tale: days(errors=wrong)})
        self.assertIn('1 of 5 tests of 2 files failed', told, 'a second try runs all of it')
        locked = [{'error': "FileSystemException: lock failed, path = 'box.lock' (OS Error: Resource temporarily unavailable, errno = 35)", 'stack': ''}]
        told, parts = again(tale, tests={tale: days(errors=locked, apart=True)})
        self.assertRegex(told, r'^All 4 tests of 1 file passed')
        self.assertEqual(len(parts), 3)
        self.assertEqual(again(tale)[1], [], 'days that share a file on the disk are never split again')

    def test_a_changed_picture_is_told_by_its_cause(self):
        card, page, text = 'lib/feature/trips/trip_card.dart', 'lib/feature/trips/trips_page.dart', 'lib/core/widgets/app_text.dart'

        def differs(name, *changes, **more):
            told = {'picture': f'/x/test/goldens/{name}.png', 'state': 'differs', 'share': 1.5, 'beside': str(self.project / f'build/picture_changes/{name}.png'), 'places': [], 'changes': [{'said': said, 'at': at} for said, at in changes], **more}
            return [told, {'test': name, 'ms': 5, 'errors': [{'error': f'  Which: Golden "{name}.png": Pixel test failed', 'stack': ''}]}]

        taller = [('box: 300x51, was 300x47', [f'{card}:10', f'{page}:16'])] * 2
        self.install({'tests': {
            PAGE: [*differs('trips_light', *taller, ('"Cairo" moved 4 down', [f'{text}:9', f'{card}:19'])), *differs('trips_dark', *taller),
                   {'picture': '/x/test/goldens/trips_empty.png', 'state': 'same'}, {'test': 'empty', 'ms': 4}],
            PROFILE: [*differs('profile', changes=None, places=[{'x': 24, 'y': 48, 'w': 72, 'h': 24, 'at': [f'{text}:9', f'{page}:30']}]),
                      {'picture': '/x/test/goldens/new.png', 'state': 'missing'}, {'test': 'new', 'ms': 4, 'errors': [{'error': '  Which: Could not be compared against non-existent file: "new.png"', 'stack': ''}]}],
        }})
        self.change(card, 'icon', 'sign')
        told = self.run_tests(PAGE, PROFILE, code=1)
        self.assertRegex(told.splitlines()[0], r'^4 of 5 tests of 2 files failed, in [\d.]+ s, each by its picture\.$')
        self.assertEqual(told.splitlines()[1:], [
            '3 pictures of 5 differ from the approved one. What changed, by the widget:',
            f'- {card}:10, in 2 pictures such as trips_light: box: 300x51, was 300x47 (2 times)',
            f'- {page}:30, in profile: it differs in 72x24 at 24,48',
            'Changed: profile, trips_dark, trips_light. Before and after stand side by side in `build/picture_changes/`, with the places marked. If the change is meant, look at a few and approve them with `"pictures": "take"`.',
            '1 picture has no approved one yet: new. `"pictures": "take"` makes it.',
        ])
        ran = [call[0] for call in self.calls('test')]
        self.assertEqual((ran.count(PAGE), ran.count(PROFILE)), (1, 2))
        overflow = ['══╡ EXCEPTION CAUGHT BY RENDERING LIBRARY ╞══', 'The following assertion was thrown during layout:', 'A RenderFlex overflowed by 205 pixels.', 'When the exception was thrown, this was the stack:',
                    '══╡ EXCEPTION CAUGHT BY FLUTTER TEST FRAMEWORK ╞══', 'The following TestFailure was thrown running a test:', '  Which: Golden "trips_dark.png": Pixel test failed, 1.5%', 'When the exception was thrown, this was the stack:']
        [picture, test] = differs('trips_dark', *taller)
        self.tell(tests={PAGE: [picture, {**test, 'errors': [{'error': 'Test failed. See exception logs above.', 'stack': ''}], 'prints': overflow}]})
        told = self.run_tests(PAGE, code=1)
        self.assertNotIn('each by its picture', told)
        self.assertIn(f'- `{PAGE}` "trips_dark":\n  A RenderFlex overflowed by 205 pixels.', told)

    def test_a_test_that_fails_after_its_end_has_failed(self):
        late = lambda name, error: {'late': name, 'errors': [{'error': error, 'stack': '#0 main (org-dartlang-root:///test/trips_store_test.dart:9:5)'}]}
        self.install({'tests': {STORE: [{'test': 'starts to load', 'ms': 1}, {'test': 'loads', 'ms': 1}, late('starts to load', 'Bad state: used after it was closed'), late('starts to load', 'This test failed after it had already completed.')],
                                PAGE: [{'test': 'works', 'ms': 1}, late('(tearDownAll)', 'Bad state: too late')]}})
        told = self.run_tests(PAGE, STORE, code=1)
        self.assertRegex(told, r'^2 of 4 tests of 2 files failed, in [\d.]+ s\.\n')
        self.assertIn(f'- `{STORE}` "starts to load" at test/trips_store_test.dart:9, after its end, so something in it is not awaited:\n  Bad state: used after it was closed', told)
        self.assertIn(f'- `{PAGE}` "(tearDownAll)" at test/trips_store_test.dart:9, after its end, so something in it is not awaited:\n  Bad state: too late', told)

    def test_what_only_the_router_knows_reaches_the_whole_app(self):
        shows = lambda *names: [{'test': 'works', 'ms': 3}, {'built': [*names]}]
        self.write({'lib/core/router/sign_in_guard.dart': 'abstract final class SignInGuard {\n  static bool isIn = true;\n}\n', 'lib/core/router/guard.dart': 'abstract class Guard {}\n',
                    'lib/core/router/role_guard.dart': "import 'guard.dart';\n\nclass RoleGuard extends Guard {\n  final isSeller = true;\n}\n"})
        self.change('lib/core/router/app_router.dart', 'class AppRouter {}', 'class AppRouter {\n  final isIn = SignInGuard.isIn;\n  final guards = <Guard>[RoleGuard()];\n}')
        self.change('lib/core/router/app_router.dart', "import '../../feature/profile", "import 'guard.dart';\nimport 'role_guard.dart';\nimport 'sign_in_guard.dart';\nimport '../../feature/profile")
        self.commit()
        self.install({'tests': {PAGE: shows('TripsPage'), PROFILE: shows('ProfilePage'), WHOLE: shows('TripsPage')}})
        self.run_tests('--all')
        for guard in ('sign_in_guard', 'role_guard'):
            with self.subTest(guard):
                self.change(f'lib/core/router/{guard}.dart', 'true', 'false')
                self.assertEqual(self.chosen(), [WHOLE])
                self.git('checkout', '-q', '.')

    def test_a_font_that_one_file_loads_never_helps_another(self):
        loads = "import 'support/fonts.dart';\n\nvoid main() {}\n"
        fonted, plain, named = [[f'test/{kind}_{number}_test.dart' for number in range(4)] for kind in ('fonted', 'plain', 'named')]
        self.write({'test/support/fonts.dart': "final loader = FontLoader('Inter');\n", **dict.fromkeys(fonted + named, loads), **dict.fromkeys(plain, 'void main() {}\n')})
        told = lambda fonts: [{'test': 'works', 'ms': 3}, {'fonts': fonts}]
        self.install({'tests': {**{name: told('2 Inter=510') for name in fonted[:3]}, fonted[3]: told('2 Cairo=480')}})
        for round in ('nothing is known yet', 'it knows from the last run which files load some'):
            with self.subTest(round):
                self.assertRegex(self.run_tests('--all'), r'^All \d+ tests of \d+ files passed')
                before, last = {}, {}
                for pid, file in self.calls('ran'):
                    last[file] = [*before.get(pid, [])]
                    before.setdefault(pid, []).append(file)
                fonts = lambda file: 0 if file not in fonted else 'Cairo' if file == fonted[3] else 'Inter'
                for file, earlier in last.items():
                    self.assertTrue({fonts(one) for one in earlier} - {0} <= ({fonts(file)} if fonts(file) else set()), f'{file} ran after {earlier}')
        self.assertEqual(sum(map(len, before.values())), len(last), 'and then no file runs twice')
        self.change('test/fonted_0_test.dart', 'void main() {}', "void main() => loadFont('My Font 2');\n")
        self.write({'pubspec.yaml': SOURCES['pubspec.yaml'] + '  fonts:\n    - family: "Trip Sans"\n'})
        self.run_tests(fonted[0])
        self.assertEqual([families for _, families in self.calls('families')], [['Trip Sans', 'My Font 2', 'Inter']])

    def test_what_flutter_test_would_refuse_or_run_in_its_own_way(self):
        self.install({'tests': {}})
        self.write({'test/empty_test.dart': '// Nothing yet\n', 'test/slow_test.dart': "@Timeout(Duration(minutes: 1, seconds: 30))\n@Retry(2)\nlibrary;\n\nvoid main() {}\n",
                    'test/own_test.dart': "@OnPlatform({'windows': Skip('No')})\nlibrary;\n\nvoid main() {}\n"})
        told = self.run_tests('test/empty_test.dart', 'test/slow_test.dart', 'test/own_test.dart', code=1)
        self.assertIn('- `test/empty_test.dart` did not run: it does not compile. It has no `main`.', told)
        self.assertIn('1 file with settings of its own, such as `test/own_test.dart`, ran with `flutter test`: all passed.', told)
        self.assertEqual([call for call in self.calls('flutter') if 'test/own_test.dart' in call], [['test', '--no-pub', '--reporter', 'failures-only', 'test/own_test.dart']])
        self.tell(tests={PAGE: []}, code=1, said='own_test.dart: works [E]')
        self.assertIn('No test of this file has "nobody has this" in its name, so none ran.', self.run_tests(PAGE, '--name', 'nobody has this', code=1))
        self.tell(tests={PAGE: []}, code=79)
        self.assertIn('No test of these 2 files has "nobody has this" in its name', self.run_tests(PAGE, 'test/own_test.dart', '--name', 'nobody has this', code=1))
        named = self.run_tests('test/slow_test.dart', 'test/own_test.dart', '--name', 'works')
        self.assertRegex(named, r'^The 1 test of 1 file passed')
        self.assertIn('ran with `flutter test`: none has a test with "works" in its name.', named)
        self.assertRegex(self.run_tests('test/own_test.dart', '--name', 'works', code=1), r'^No test of this file has "works" in its name')
        self.tell(code=1, said='own_test.dart: works [E]')
        told = self.run_tests('test/slow_test.dart', 'test/own_test.dart', code=1)
        self.assertIn('ran with `flutter test`: some tests failed.\nown_test.dart: works [E]', told)
        self.assertRegex(told, r'^1 test of 1 file passed in [\d.]+ s, and others did not\.')

    def test_it_ends_its_testers_when_it_is_stopped(self):
        self.install({'tests': {PAGE: ['waits']}})
        run = subprocess.Popen([NODE, str(RUNNER), PAGE], cwd=self.project, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 20
        while time.time() < deadline and not (self.log.exists() and '"ran"' in self.log.read_text()):
            time.sleep(0.05)
        [[pid, _]] = self.calls('ran')
        run.terminate()
        run.communicate(timeout=20)
        time.sleep(0.3)
        self.assertEqual(subprocess.run(['ps', '-o', 'pid=', '-p', str(pid)], capture_output=True, text=True).stdout.strip(), '')

    def runs(self, pid):
        return subprocess.run(['ps', '-o', 'pid=', '-p', str(pid)], capture_output=True, text=True).stdout.strip() != ''

    def until(self, is_so, message):
        deadline = time.time() + 20
        while time.time() < deadline:
            if is_so():
                return
            time.sleep(0.05)
        self.fail(message)

    def test_a_cancelled_run_stops_at_once_and_the_next_one_works(self):
        self.install({'tests': {PAGE: ['waits']}})
        session = Session(self)
        self.addCleanup(session.close)
        session.start(tests=[PAGE])
        self.until(lambda: self.log.exists() and '"ran"' in self.log.read_text(), 'the test never started')
        [[pid, _]] = self.calls('ran')
        session.send('notifications/cancelled', params={'requestId': session.count})
        self.until(lambda: not self.runs(pid), 'the test still runs')
        self.tell()
        self.assertRegex(session.ask(tests=[PAGE]), r'^The 1 test of 1 file passed')
        self.assertEqual([file for _, file in self.calls('ran')], [PAGE], 'nothing of the cancelled run starts again')

    def test_a_run_of_flutter_ends_with_the_session_too(self):
        self.install({'waits': True})
        self.write({'dart_test.yaml': 'timeout: 2x\n'})
        run = subprocess.Popen([NODE, str(RUNNER), '--all'], cwd=self.project, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.until(lambda: self.log.exists() and '"under"' in self.log.read_text(), 'flutter never started')
        pids = self.calls('under')[0]
        run.terminate()
        run.communicate(timeout=20)
        self.until(lambda: not any(map(self.runs, pids)), 'flutter or what it started still runs')

    def test_a_runner_that_does_not_compile_leaves_the_run_to_flutter(self):
        self.install()
        compiler = self.sdk / 'bin/cache/dart-sdk/bin/dartaotruntime'
        compiler.write_text(compiler.read_text().replace("print('result key')", "print('result key'); print(\"org-dartlang-root:///runner.dart:9:3: Error: No such class.\"); faults = ['runner.dart']"))
        self.assertIn('This was `flutter test`', self.run_tests('--all'))

    def test_the_compiler_hears_of_every_file_that_changed(self):
        shared = self.base / 'shared'
        (shared / 'lib').mkdir(parents=True)
        (shared / 'pubspec.yaml').write_text('name: shared\nflutter:\n  assets:\n    - "pictures/"\n')
        (shared / 'lib/shared.dart').write_text('class Shared {}\n')
        (shared / 'pictures').mkdir()
        (shared / 'pictures/a.png').write_text('a')
        config = self.project / '.dart_tool/package_config.json'
        known = json.loads(config.read_text())
        config.write_text(json.dumps({**known, 'packages': [*known['packages'], {'name': 'shared', 'rootUri': shared.as_uri(), 'packageUri': 'lib/'}]}))
        self.write({'tool/words.dart': "const words = 'one';\n", 'data/list.txt': 'one', 'test/tool_test.dart': "import '../tool/words.dart';\n\nvoid main() {}\n"})
        self.change('pubspec.yaml', '    - assets/icons/\n', '    - assets/icons/\n    - "data/list.txt" # quoted\n')
        self.install()
        session = Session(self)
        self.addCleanup(session.close)
        session.ask(all=True)
        self.calls('flutter', 'compiler')
        card = self.project / 'lib/feature/trips/trip_card.dart'
        for title, change, compiled, bundles in (
            ('a file that is gone', card.unlink, [['recompile', 'lib/feature/trips/trip_card.dart']], 0),
            ('a file of a package beside the app', lambda: (shared / 'lib/shared.dart').write_text('class Shared { }\n'), [['recompile', f'{shared}/lib/shared.dart'.lstrip('/')]], 0),
            ('a file beside lib and test', lambda: self.change('tool/words.dart', 'one', 'two'), [['recompile', 'tool/words.dart']], 0),
            ('an asset between quotes', lambda: self.write({'data/list.txt': 'two'}), [['recompile']], 1),
            ('an asset of the package', lambda: (shared / 'pictures/a.png').write_text('b'), [['recompile']], 1),
            ('other packages', lambda: config.write_text(config.read_text().replace('"configVersion": 2', '"configVersion": 2, "generator": "pub"')), [['starts', False], ['compile']], 1),
        ):
            with self.subTest(title):
                change()
                session.ask(tests=['test/tool_test.dart'])
                calls = self.calls('flutter', 'compiler')
                self.assertEqual([call[1:] for call in calls if call[0] == 'compiler'], compiled)
                self.assertEqual(sum(call[0] == 'flutter' for call in calls), bundles)

    def test_a_record_counts_only_while_nothing_behind_it_changed(self):
        shows = lambda *names: [{'test': 'works', 'ms': 3}, {'built': [*names]}]
        self.install({'tests': {PAGE: shows('TripsPage', 'TripCard'), PROFILE: shows('ProfilePage'), WHOLE: shows('TripsPage')}})
        self.run_tests('--all')
        card = 'lib/feature/trips/trip_card.dart'
        self.change(card, 'icon', 'sign')
        self.assertEqual(self.chosen(), [PAGE], 'the whole app never built the card')
        self.git('checkout', '-q', '.')
        self.change('lib/feature/trips/trips_store.dart', '{}', '{ /* opens the card now */ }')
        self.commit()
        self.change(card, 'icon', 'sign')
        self.assertEqual(self.chosen(), [WHOLE, PAGE], 'the logic behind the page has changed since, so it may build the card now')

    def test_flutter_runs_them_where_the_engine_can_not(self):
        self.install({'code': 1, 'said': '+0 -1: test/trips_page_test.dart: works [E]\n  Expected: <2>'})
        self.write({'dart_test.yaml': 'tags:\n  golden:\ntimeout: 2x\n'})
        self.commit()
        self.change('lib/feature/trips/trip_card.dart', 'icon', 'sign')
        told = self.run_tests('--name', 'works', code=1)
        self.assertRegex(told, r'^Some tests failed in [\d.]+ s\. .*This was `flutter test`, since the faster way does not work here\.\n\+0 -1: test/trips_page_test\.dart: works \[E\]\n  Expected: <2>$')
        quiet = ['--reporter', 'failures-only']
        self.assertEqual(self.calls('flutter', 'compiler', 'test'), [['flutter', 'test', '--no-pub', *quiet, '--plain-name', 'works', PAGE, WHOLE]])
        self.tell(old=True)
        self.assertRegex(self.run_tests('--all'), r'^All tests passed in [\d.]+ s\. This was `flutter test`')
        self.assertEqual(self.calls('flutter'), [['test', '--no-pub', *quiet], ['test', '--no-pub']])

    def test_a_compiler_that_ends_leaves_the_run_to_flutter(self):
        self.install()
        (self.sdk / 'bin/cache/dart-sdk/bin/dartaotruntime').write_text('#!/bin/sh\necho "no memory left" >&2\nexit 1\n')
        self.assertIn('This was `flutter test`', self.run_tests('--all'))


class LongRunTests(ProjectCase):
    STAYS = 0.3
    REST = r'The other \d+ go on by themselves, for about [\d]+ (?:seconds|minutes)\. Go on with other work meanwhile and send the same call again for the rest\. You are not done before it has told you that all of them passed\.(?:\nAnalysis of .*)?'

    def setUp(self):
        super().setUp()
        faster = self.base / 'faster.mjs'
        faster.write_text(A_HUNDRED_TIMES_FASTER)
        self.env['NODE_OPTIONS'] += f' --import={faster.as_uri()}'
        self.card = 'lib/feature/trips/trip_card.dart'

    def many(self, count, stays=STAYS, **tests):
        self.far = [f'test/far/page_{index:02}_test.dart' for index in range(count)]
        self.write({'lib/feature/trips/tiles.dart': "import 'trip_card.dart';\n\nclass Tiles extends StatelessWidget {}\n", **dict.fromkeys(self.far, "import 'package:shop/feature/trips/tiles.dart';\n\nvoid main() {}\n"),
                    'test/trip_card_test.dart': "import 'package:shop/feature/trips/trip_card.dart';\n\nvoid main() {}\n"})
        self.commit()
        shows = lambda *names: {'built': [*names, 'TripCard']}
        self.works = {**{file: [{'sleeps': stays}, {'test': f'{Path(file).stem} opens', 'ms': 3}, shows('Tiles')] for file in self.far}, 'test/trip_card_test.dart': [{'test': 'works', 'ms': 3}, shows()], PAGE: [{'test': 'works', 'ms': 3}, shows('TripsPage')], WHOLE: [{'test': 'works', 'ms': 3}, shows('TripsPage')]}
        self.install({'tests': {**self.works, **tests}})
        self.session = Session(self)
        self.addCleanup(self.session.close)

    def known(self):
        self.change(self.card, 'icon', 'sign')
        while 'so far' in (told := self.session.ask()) or 'No test has run' in told:
            pass
        self.calls('test')
        return told

    def under_way(self, **asked):
        while 'No test has run yet, after' in (told := self.session.ask(**asked)):
            pass
        self.assertIn('so far', told)
        return told

    def ran(self):
        return [call[0] for call in self.calls('test')]

    def hook(self, **given):
        done = subprocess.run([NODE, str(PLUGIN / 'hooks/dart-stop-check.mjs')], cwd=self.project, env={**self.env, 'FLUTTER_KNOWLEDGE_HOT_RELOAD': '0'}, input=json.dumps({'cwd': str(self.project), 'session_id': 's1', **given}), capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout).get('reason', '') if done.stdout else ''

    def test_a_short_run_is_told_at_once_and_whole(self):
        self.many(4, stays=0.02)
        self.change(self.card, 'icon', 'sign')
        told = self.whole()
        self.assertRegex(told, r'^All 7 tests of 7 files passed in \d+(?:\.\d)? s\. These are what your changes can touch, of 11 files; `all` runs every one, once before you are done\.(?:\nAnalysis of the changed Dart file: nothing to fix\.)?$')
        self.assertEqual(len(self.ran()), 7)

    def test_a_long_run_answers_in_time_and_goes_on_by_itself(self):
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.assertRegex(self.under_way(), rf'^(?:All \d+ tests|1 test) passed so far, in \d+ of 39 files, after [12]\d\d s\.\n{self.REST}$')
        self.assertRegex(self.whole(), r'^All 39 tests of 39 files passed in \d+ s\. These are what your changes can touch, of 43 files')
        self.assertEqual(sorted(self.ran()), sorted([*self.far, 'test/trip_card_test.dart', PAGE, WHOLE]), 'nothing ran twice')
        self.assertRegex(self.session.ask(), r'nothing has changed since, so nothing ran again\.')

    def test_one_quick_file_says_nothing_about_how_long_the_others_take(self):
        self.many(8, stays=1.5)
        self.known()
        self.change(self.card, 'sign', 'mark')
        told = self.under_way()
        self.assertRegex(told, r'^(?:1 test|All \d tests) passed so far, in \d of 11 files')
        count, unit = re.search(r'for about (\d+) (seconds|minutes)\.', told).groups()
        self.assertLess(int(count) * {'seconds': 1, 'minutes': 60}[unit], 3 * 8 * 160, told)

    def test_a_long_run_waits_its_turn_on_a_crowded_computer(self):
        in_line = (r'^No test has run yet\. This computer is busy with the tests of `\w+` \(for -?\d+ (?:s|min)\) and the tests of `\w+` \(for -?\d+ (?:s|min)\), so this waits its turn\. It begins at \d\d:\d\d at the latest, whatever still runs then\. '
                   r'Tell the user so in one line and go on with other work: the run begins by itself, and the same call again waits for it\. When the user says to start now, add `"now": true`, never by yourself\.')

        def crowd(times=100):
            other = subprocess.Popen(['sleep', '60'])
            self.addCleanup(other.wait)
            self.addCleanup(other.kill)
            turns = self.base / 'tmp/fk-turns'
            turns.mkdir(exist_ok=True)
            for name in ('club', 'bank'):
                (turns / f'{name}.json').write_text(json.dumps({'key': name, 'kind': 'tests', 'what': f'the tests of `{name}`', 'pid': other.pid, 'at': 1, 'begun': time.time() * 1000 + 3600000}))
            return other

        self.many(36)
        self.known()
        other = crowd()
        self.change(self.card, 'sign', 'mark')
        faster = self.env['NODE_OPTIONS']
        self.env['NODE_OPTIONS'] = faster.split()[0]
        usual = Session(self)
        self.addCleanup(usual.close)
        self.env['NODE_OPTIONS'] = faster
        begun = time.monotonic()
        self.assertRegex(usual.ask(), in_line)
        self.assertLess(time.monotonic() - begun, 60, 'it is told at once, and not after the two minutes')
        usual.close()
        self.assertRegex(self.session.ask(), in_line)
        self.assertIn('`run_tests` still runs: ', self.hook(), 'the turn of the agent does not end before')
        self.assertEqual(self.ran(), [])
        other.kill()
        other.wait()
        self.assertRegex(self.whole(), r'^All 39 tests of 39 files passed')
        crowd()
        self.change(self.card, 'mark', 'sign')
        self.assertRegex(self.session.ask(), in_line)
        while 'so far' in (told := self.session.ask(now=True)) or 'No test has run' in told:
            self.assertNotIn('waits its turn', told, 'the user wants it now')
        self.assertRegex(told, r'^All 39 tests of 39 files passed')
        self.change('test/trip_card_test.dart', '{}', '{ }')
        self.assertRegex(self.session.ask(), r'^The 1 test of 1 file passed', 'a small run goes beside them')
        self.change(self.card, 'sign', 'mark')
        self.assertRegex(self.session.ask(), in_line)
        self.assertRegex(self.whole(), r'^All 39 tests of 39 files passed', 'five minutes are the longest wait')
        self.assertEqual(sorted(path.stem for path in (self.base / 'tmp/fk-turns').glob('*.json')), ['bank', 'club'], 'it leaves nothing behind')

    def test_what_fails_next_to_the_change_is_told_before_the_rest_has_run(self):
        fails = [{'test': 'shows the sign', 'ms': 3, 'errors': [{'error': 'Expected: a sign', 'stack': 'package:shop/feature/trips/trip_card.dart:4:3'}]}, {'built': ['TripCard']}]
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.tell(tests={**self.works, 'test/trip_card_test.dart': fails})
        told = self.under_way()
        self.assertRegex(told, rf'^1 of \d tests? failed so far, in \d of 39 files, after [\d.]+ s\. These are the nearest to your change\.\n- `test/trip_card_test\.dart` "shows the sign" at lib/feature/trips/trip_card\.dart:4:\n  Expected: a sign\n{self.REST}$')
        self.assertIn('test/trip_card_test.dart', self.ran()[:6])
        self.assertRegex(self.whole(), r'^1 of 39 tests of 39 files failed', 'the same call has the rest')
        self.ran()
        self.tell(tests=self.works)
        self.change('test/trip_card_test.dart', '{}', '{ }')
        self.assertRegex(self.whole(), r'^The 1 test of 1 file passed in [\d.]+ s\. These are what .* 38 more files passed before, the first of them (?:\d+ min|a moment) ago, and nothing that they use has changed since\.')
        self.assertEqual(self.ran(), ['test/trip_card_test.dart'])

    def test_a_change_while_it_runs_stops_it_and_keeps_what_it_has_learned(self):
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.under_way()
        before = set(self.ran())
        self.change('test/far/page_00_test.dart', '{}', '{ }')
        told = self.whole()
        again = self.ran()
        self.assertRegex(told, r'^All \d+ tests of \d+ files passed in \d+ s\. .* \d+ more files passed before')
        self.assertIn('test/far/page_00_test.dart', again)
        self.assertLess(len(before.intersection(again)), 10, 'only what was still under way ran once more')
        self.assertEqual(before.union(again), {*self.far, 'test/trip_card_test.dart', PAGE, WHOLE})
        self.change(self.card, 'mark', 'sign')
        self.whole()
        self.assertGreater(len(self.ran()), 10, 'what every one of them uses has changed')

    def test_another_call_comes_first_and_the_long_one_goes_on_after_it(self):
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.under_way()
        before = self.ran()
        self.assertRegex(self.whole(tests=[PROFILE]), r'^The 1 test of 1 file passed')
        meanwhile = self.ran()
        self.assertEqual((meanwhile[-1], meanwhile.count(PROFILE)), (PROFILE, 1), 'the long one stops for it')
        before += meanwhile
        self.assertIn('more files passed before', self.whole())
        self.assertLess(len(set(before).intersection(self.ran())), 10)

    def test_only_what_a_later_change_can_touch_runs_again(self):
        texts, keys = 'assets/translations/en.json', 'lib/core/l10n/locale_keys.g.dart'
        self.many(4, stays=0.01, **{PROFILE: [{'test': 'works', 'ms': 3}, {'built': ['ProfilePage']}], STORE: [{'test': 'works', 'ms': 3}, {'built': []}], TEXTS: [{'test': 'works', 'ms': 3}, {'built': []}], TOLD: [{'test': 'works', 'ms': 3}, {'built': []}]})
        every = [*self.far, 'test/trip_card_test.dart', PAGE, WHOLE]
        cards = sorted(every)
        for title, change, expected in (
            ('the first time', lambda: self.change(self.card, 'icon', 'sign'), cards),
            ('the same again, saved once more', lambda: (self.project / self.card).write_text((self.project / self.card).read_text()), []),
            ('a commit, which changes no file', self.commit, []),
            ('a text that another page shows', lambda: self.change(texts, '"Me"', '"You"'), [PROFILE, TEXTS]),
            ('another text of the same file', lambda: self.change(texts, 'One trip', 'A trip'), [TEXTS]),
            ('a new key', lambda: (self.change(texts, '"title": "You"', '"title": "You", "name": "Name"'), self.change(keys, "  static const profile_title", "  static const profile_name = 'profile.name';\n  static const profile_title")), [TEXTS]),
            ('that key again', lambda: self.change(keys, "'profile.name'", "'profile.names'"), []),
            ('the card, and back', lambda: self.change(self.card, 'sign', 'mark'), cards),
            ('back to what had passed before', lambda: self.change(self.card, 'mark', 'sign'), None),
            ('a test', lambda: self.change(self.far[0], '{}', '{ }'), [self.far[0]]),
            ('the config of a folder', lambda: self.write({'test/far/flutter_test_config.dart': 'void testExecutable() {}'}), self.far),
            ('what no test sees', lambda: self.write({'README.md': 'shop', 'ios/Podfile': 'pod'}), []),
            ('a package', lambda: self.change('pubspec.lock', '5.0.0', '5.1.0'), [WHOLE, PAGE, STORE]),
        ):
            with self.subTest(title):
                change()
                told = self.whole()
                ran = sorted(self.ran())
                if expected is None:
                    self.assertLessEqual(set(ran), set(cards))
                    continue
                self.assertEqual(ran, sorted(expected), told)
                self.assertRegex(told, r'^(?:All|The) \d+ tests? of \d+ files? passed' if expected else r'nothing (?:ran again|that (?:they|it) uses? has changed since|has changed since)|^No test reaches')
        self.assertRegex(self.whole(all=True), r'^All 8 tests of 8 files passed in [\d.]+ s\. 3 more files passed before,', 'nothing has changed since those')
        self.assertEqual(len(self.ran()), 8)

    def test_two_that_ask_the_same_get_one_run(self):
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.session.start()
        self.session.start()
        told = [json.loads(self.session.process.stdout.readline())['result']['content'][0]['text'] for _ in range(2)]
        goes_on = 'so far, in|No test has run yet, after'
        self.assertRegex(told[0], goes_on)
        self.assertRegex(self.whole() if re.search(goes_on, told[1]) else told[1], r'^All 39 tests of 39 files passed')
        self.assertEqual(len(self.ran()), 39)
        for old, new, later in (('mark', 'badge', 1), ('badge', 'label', 0)):
            with self.subTest('the first one leaves', after=later):
                self.change(self.card, old, new)
                self.session.start()
                self.session.start()
                time.sleep(later)
                self.session.send('notifications/cancelled', params={'requestId': self.session.count - 1})
                answers = {told['id']: told['result']['content'][0]['text'] for told in (json.loads(self.session.process.stdout.readline()) for _ in range(2))}
                self.assertIn('This run was stopped.', answers[self.session.count - 1])
                other = answers[self.session.count]
                self.assertIn('All 39 tests of 39 files passed', self.whole() if re.search(goes_on, other) else other)
                self.assertEqual(len(self.ran()), 39, 'it goes on for the other one')

    def test_the_end_of_a_turn_waits_for_the_rest(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        fails = [{'sleeps': 0.3}, {'test': 'opens', 'ms': 3, 'errors': [{'error': 'Expected: a door', 'stack': ''}]}]
        self.many(36)
        self.known()
        self.assertEqual(self.hook(), '')
        self.change(self.card, 'sign', 'mark')
        self.tell(tests={**self.works, self.far[-1]: fails})
        self.session.ask()
        self.assertRegex(self.hook(), r'^`run_tests` still runs: \d+ of 39 test files are left\. Send the same call again for the rest before you report\.$')
        self.assertEqual(self.hook(session_id='s2'), '', 'it is not the run of this session')
        for _ in range(60):
            time.sleep(0.1)
            if 'has ended' in (said := self.hook()):
                break
        self.assertRegex(said, r'^The `run_tests` that went on by itself has ended:\n1 of 39 tests of 39 files failed, in \d+ s\..*\n- `test/far/page_35_test\.dart` "opens":\n  Expected: a door')
        self.assertEqual(self.hook(), '', 'it is told once')
        self.change(self.card, 'mark', 'sign')
        self.session.ask()
        self.session.process.kill()
        self.session.process.wait()
        self.assertEqual(self.hook(), '', 'nobody waits for a server that is gone')

    def test_the_end_of_a_turn_is_held_only_while_something_moves(self):
        self.install()
        run = {'pid': os.getpid(), 'session': 's1', 'at': 1, 'count': 90}

        def tell(**facts):
            for path in (self.base / 'tmp').glob('flutter-knowledge-test run-*'):
                path.unlink()
            known = {**run, **facts}
            key = f"{self.project}\n{known['session'] or ''}"
            (self.base / 'tmp' / f'flutter-knowledge-test run-{hashlib.sha256(key.encode()).hexdigest()}.json').write_text(json.dumps(known))

        holds = lambda **given: 'still runs' in self.hook(**given)
        tell(done=3)
        self.assertTrue(holds())
        self.assertFalse(holds(stop_hook_active=True), 'nothing has moved since')
        for done in (10, 20, 30, 40, 50):
            tell(done=done)
            self.assertTrue(holds(stop_hook_active=True))
        tell(done=60)
        self.assertFalse(holds(stop_hook_active=True), 'six times are enough')
        self.assertTrue(holds(), 'another turn')
        tell(done=5, at=2)
        self.assertTrue(holds(stop_hook_active=True), 'another run')
        for _ in range(5):
            tell(done=0, at=3, isPlain=True)
            self.assertTrue(holds(stop_hook_active=True), 'flutter test itself does not say how far it is')
        tell(done=3)
        self.assertEqual(self.hook(background_tasks=[{'type': 'subagent', 'status': 'running'}]), '', 'it may be the run of an agent that still works')
        for facts in ({'pid': 999999}, {'session': 's9'}):
            with self.subTest(facts):
                tell(done=3, **facts)
                self.assertEqual(self.hook(), '')
        tell(done=3, session=None)
        self.assertTrue(holds(), 'a harness that gives its server no session')
        tell(done=90, isOver=True, isGood=True, said='All 90 tests of 90 files passed in 300 s.')
        self.assertEqual(self.hook(stop_hook_active=True), 'The `run_tests` that went on by itself has ended:\nAll 90 tests of 90 files passed in 300 s.')
        self.assertEqual(list((self.base / 'tmp').glob('flutter-knowledge-test run-*')), [])
        tell(done=3)
        next((self.base / 'tmp').glob('flutter-knowledge-test run-*')).write_text('{broken')
        self.assertEqual(self.hook(), '')

    def test_flutter_test_does_not_hold_the_agent_either(self):
        self.many(3)
        self.write({'dart_test.yaml': 'retry: 2\n'})
        self.tell(**{'says first': 'test/app_test.dart: opens [E]', 'runs for': 3, 'code': 1, 'said': 'Some tests failed.'})
        self.change(self.card, 'icon', 'sign')
        told = self.session.ask()
        self.assertRegex(told, r'^`flutter test` still runs every test, for [12]\d\d s so far, since the faster way does not work here\. So far it says:\ntest/app_test\.dart: opens \[E\]\nIt goes on by itself\. Go on with other work')
        while 'still runs every test' in (told := self.session.ask()):
            pass
        self.assertRegex(told, r'^Some tests failed in \d+ s\. This was `flutter test`')
        self.assertEqual(len(self.calls('flutter')), 1)

    def test_what_comes_before_the_first_test_does_not_hold_it_either(self):
        self.many(3)
        self.change(self.card, 'icon', 'sign')
        self.tell(tests=self.works, **{'bundles for': 3})
        self.assertRegex(self.session.ask(), r'^No test has run yet, after [12]\d\d s: it still bundles the assets\.\nAll 6 go on by themselves')
        self.assertRegex(self.whole(), r'^All 6 tests of 6 files passed')
        self.assertEqual([call[-1].split('/')[-1] for call in self.calls('flutter')], ['flutter_knowledge_assets_test.dart'], 'flutter test never ran them')

    def crowd(self, seconds=100):
        other = subprocess.Popen(['sleep', str(seconds)])
        threading.Thread(target=other.wait, daemon=True).start()
        self.addCleanup(other.kill)
        (self.base / 'tmp/fk-turns').mkdir(exist_ok=True)
        for name in ('club', 'bank'):
            (self.base / f'tmp/fk-turns/{name}.json').write_text(json.dumps({'key': name, 'kind': 'tests', 'what': f'the tests of `{name}`', 'pid': other.pid, 'at': 1, 'begun': time.time() * 1000 + 3600000}))

    def whole(self, **asked):
        older = ''
        while 'so far' in (told := self.session.ask(**asked)) or 'No test has run' in told:
            older += ''.join(re.findall(r'(?s)\nThe run that .*', told))
        return told + older

    def test_two_agents_in_one_checkout_both_get_their_answer(self):
        slow = [{'sleeps': 0.5}, {'test': 'works', 'ms': 3}]
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        self.many(36, **{PAGE: slow, STORE: slow})
        self.whole(tests=[PROFILE])
        self.ran()
        for test in (PAGE, STORE):
            self.session.start(tests=[test])
        answers = [json.loads(self.session.process.stdout.readline())['result']['content'][0]['text'] for _ in range(2)]
        for answer in answers:
            self.assertNotIn('was stopped', answer)
        for test in (PAGE, STORE):
            self.assertRegex(self.whole(tests=[test]), r'^(?:The 1 test of 1 file passed|Nothing ran again)')
        self.assertEqual(sorted(self.ran()), sorted([PAGE, STORE]), 'neither ended the run of the other')
        self.env['CLAUDE_CODE_SESSION_ID'] = 's2'
        other = Session(self)
        self.addCleanup(other.close)
        for one in (self.session, other):
            one.start(all=True)
        for one in (self.session, other):
            self.assertRegex(json.loads(one.process.stdout.readline())['result']['content'][0]['text'], 'so far|No test has run yet, after')
        said = {'s1': '', 's2': ''}
        for _ in range(80):
            for session in said:
                said[session] += self.hook(session_id=session)
            if all('has ended' in told for told in said.values()):
                break
            time.sleep(0.1)
        self.assertEqual([told.count('has ended') for told in said.values()], [1, 1], 'each session hears of its own run')

    def test_an_end_that_nobody_waited_for_is_told_for_what_it_is(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        self.many(36)
        self.known()

        def ended():
            for _ in range(100):
                if 'has ended' in (said := self.hook()):
                    return said
                time.sleep(0.1)
            self.fail('it never ended')

        self.change(self.card, 'sign', 'mark')
        self.session.ask()
        self.change(self.card, 'mark', 'WRONG')
        self.assertRegex(ended(), r'The `run_tests` that went on by itself has ended, but the code has changed since it began, so this is about the older one\. Send the same call again:\nAll 39 tests')
        self.change(self.card, 'WRONG', 'badge')
        self.session.ask()
        store, = (self.base / 'tmp/flutter-knowledge-tests').iterdir()
        (store / 'built.json').unlink()
        (store / 'built.json').mkdir()
        (store / 'built.json/x').write_text('')
        self.assertRegex(ended(), r'has ended:\nIt ended with an error of its own: \S')

    def test_what_passed_counts_no_more_when_something_outside_of_the_code_is_new(self):
        config, lock = self.project / '.dart_tool/package_config.json', 'android/app/src/main/AndroidManifest.xml'
        known = json.loads(config.read_text())
        reads = 'test/manifest_test.dart'
        self.many(3, **{reads: [{'test': 'works', 'ms': 3}]})
        self.write({reads: f"import 'dart:io';\n\nvoid main() => File('{lock}').readAsStringSync();\n", lock: '<manifest/>'})
        self.commit()
        self.git('branch', 'other')
        self.git('checkout', '-q', 'other')
        self.write({lock: '<manifest><broken/></manifest>'})
        self.commit()
        self.git('checkout', '-q', '-')
        stamp = self.sdk / 'bin/cache/engine.stamp'
        stamp.write_text('one')

        def upgrade():
            stamp.write_text('two')
            config.write_text(json.dumps({**known, 'flutterVersion': '3.44.0'}))

        for number, (title, change) in enumerate((('another Flutter', upgrade), ('another package', lambda: config.write_text(json.dumps({**known, 'generated': 'later'}))))):
            with self.subTest(title):
                self.change(self.card, ('icon', 'sign')[number], ('sign', 'mark')[number])
                self.assertRegex(self.whole(), r'^All 6 tests of 6 files passed')
                self.ran()
                change()
                self.assertRegex(self.whole(), r'^All 6 tests of 6 files passed in \S+ s\.')
                self.assertEqual(len(self.ran()), 6)
        self.git('checkout', '-q', self.card)
        self.change(reads, 'void main()', 'void  main()')
        self.assertRegex(self.whole(), r'^The 1 test of 1 file passed')
        self.ran()
        self.git('stash', '-q')
        self.git('checkout', '-q', 'other')
        self.git('stash', 'pop', '-q')
        self.whole()
        self.assertEqual(self.ran(), [reads], 'another branch has another file that it reads')

    def test_a_file_that_was_right_for_a_moment_proves_nothing(self):
        self.many(36)
        self.known()
        tiles = self.project / 'lib/feature/trips/tiles.dart'
        right = tiles.read_text()
        wrong = right.replace('{}', '{\n  final broken = WRONG;\n}')
        self.change(self.card, 'sign', 'mark')
        self.tell(tests={**self.works, 'test/trip_card_test.dart': [{'sleeps': 0.8}, *self.works['test/trip_card_test.dart']]})
        tiles.write_text(wrong)
        self.calls('compiler')
        seen = lambda kind: sum(json.loads(line)[:len(kind)] == kind for line in self.log.read_text().splitlines()) if self.log.exists() else 0
        self.session.start()
        has_answer = lambda: bool(select.select([self.session.process.stdout], [], [], 0)[0])
        for kind, times, text in ((['test'], 1, right), (['compiler', 'recompile'], 2, wrong)):
            while seen(kind) < times and not has_answer():
                time.sleep(0.02)
            time.sleep(0.15)
            tiles.write_text(text)
        told = json.loads(self.session.process.stdout.readline())['result']['content'][0]['text']
        self.assertRegex(told, 'passed|^The tests do not compile', 'on a slow computer the whole is compiled before the first test begins')
        if 'so far' in told:
            self.whole()
        self.assertRegex(self.whole(), r'^(?:The tests do not compile|\d+ tests? of .* did not run)', 'the code of now has to be tried')

    def test_edits_between_its_calls_cost_an_agent_no_place_in_the_line(self):
        self.many(36)
        self.known()
        self.crowd()
        begun = time.monotonic()
        for number in range(12):
            path = self.project / self.card
            path.write_text(path.read_text() + f'// step {number}\n')
            if 'this waits its turn' not in self.session.ask():
                break
            waited = (time.monotonic() - begun) * 100
            time.sleep(0.4)
        self.assertLess(waited, 600, 'five minutes are five minutes')
        self.assertTrue(self.ran())
        self.whole()
        self.write({'dart_test.yaml': 'retry: 2\n'})
        begun = time.monotonic()
        self.assertNotIn('waits its turn', self.session.ask(tests=[PROFILE]))
        self.assertLess((time.monotonic() - begun) * 100, 300, 'one file is small work, whoever runs it')

    def test_nothing_that_cannot_be_read_stops_the_tests(self):
        self.install()
        session = Session(self)
        self.addCleanup(session.close)

        def works():
            while 'about to end' in (told := session.ask(tests=[PAGE])) or 'No test has run' in told:
                pass
            self.assertRegex(told, r'^The 1 test')

        turns, export = self.base / 'tmp/fk-turns', self.project / 'storage/export.json'
        works()
        turns.mkdir(exist_ok=True)
        for mode in (0, 0o500):
            with self.subTest(mode=mode):
                turns.chmod(mode)
                self.addCleanup(turns.chmod, 0o700)
                self.change(self.card_of(), ('icon', 'sign')[mode > 0], ('sign', 'icon')[mode > 0])
                works()
        turns.chmod(0o700)
        export.parent.mkdir()
        export.write_text('{}')
        export.chmod(0)
        (self.project / 'storage/all.json').symlink_to(self.project / 'lib')
        self.change(self.card_of(), 'icon', 'sign')
        works()

    def card_of(self):
        return 'lib/feature/trips/trip_card.dart'

    def test_a_small_call_tells_what_it_stopped_and_the_rest_goes_on_after_it(self):
        self.many(36)
        self.known()
        self.change(self.card, 'sign', 'mark')
        self.under_way(all=True)
        before = self.ran()
        self.assertRegex(self.whole(tests=[PROFILE]), r'\nThe run that was going on by itself was stopped for this one, after \d+ of 43 test files\. Send its call again for the rest\.')
        self.ran()
        self.assertRegex(self.whole(all=True), r'^All \d+ tests of \d+ files passed in \S+ s\. \d+ more files passed before,')
        self.assertLess(len(set(before) & set(self.ran())), 10, 'what had run does not run again')
        self.change(self.card, 'mark', 'badge')
        self.under_way(all=True)
        self.assertRegex(self.session.ask(stop=True), r'^The run was stopped after \d+ of 43 test files\.')
        self.assertEqual(self.session.ask(stop=True), 'No `run_tests` goes on here.')

    def has_ended(self):
        for _ in range(200):
            if any(json.loads(path.read_text()).get('isOver') for path in (self.base / 'tmp').glob('flutter-knowledge-test run-*.json')):
                return
            time.sleep(0.05)
        self.fail('it never ended')

    def turns(self):
        return [json.loads(path.read_text())['what'] for path in (self.base / 'tmp/fk-turns').glob('*.json')]

    def test_what_a_run_has_found_by_itself_is_never_lost(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        fails = [{'test': 'opens', 'ms': 3, 'errors': [{'error': 'Expected: a door', 'stack': ''}]}]
        ended = r'The run that went on by itself had already ended{}: \d+ of 43 tests of 43 files failed, in \d+ s\.\n- `test/far/page_35_test\.dart` "opens":\n  Expected: a door'
        self.many(36)
        self.known()
        last = {**self.works, self.far[35]: [{'sleeps': 0.6}, *fails]}

        def goes_on():
            path = self.project / self.card
            path.write_text(path.read_text() + '// more\n')
            self.tell(tests=last)
            return self.under_way(all=True)

        def after_a_change():
            self.change(PROFILE, '{}', '{ }')
            return self.whole(tests=[PROFILE])

        for title, then, answer in (
            ('a call that has to run', after_a_change, r'^The 1 test of 1 file passed in .*\n' + ended.format(', with the code as it was then')),
            ('a call that needs no tester', lambda: self.whole(tests=[PROFILE]), r'^Nothing ran again: .*\n' + ended.format('')),
            ('it was to be stopped', lambda: self.session.ask(stop=True), '^' + ended.format('')),
        ):
            with self.subTest(title):
                goes_on()
                self.has_ended()
                self.assertRegex(then(), answer)
                self.assertEqual(self.hook(), '', 'it is told once')
                self.assertNotIn('already ended', self.whole(tests=[PROFILE]))
        goes_on()
        self.has_ended()
        self.session.start(tests=[PROFILE])
        self.session.send('notifications/cancelled', params={'requestId': self.session.count})
        self.assertIn('This run was stopped.', self.session.process.stdout.readline())
        self.assertRegex(self.whole(tests=[STORE]), ended.format(''), 'nor does a call that nobody waited for take it along')
        told = goes_on()
        while 'failed so far' not in told:
            told = self.under_way(all=True)
        cut = r'was stopped for this one, after \d+ of 43 test files, of which failed: `test/far/page_35_test\.dart`\. Send its call again for the rest\.'
        self.change(PROFILE, '{ }', '{  }')
        self.tell(tests={**last, PROFILE: [{'sleeps': 1}, {'test': 'works', 'ms': 3}]})
        self.ran()
        self.session.start(tests=[PROFILE])
        while PROFILE not in self.ran():
            time.sleep(0.02)
        self.session.send('notifications/cancelled', params={'requestId': self.session.count})
        self.assertIn('This run was stopped.', self.session.process.stdout.readline())
        self.assertRegex(self.whole(tests=[STORE]), f"{cut}|{ended.format(', with the code as it was then')}", 'nobody has read that one')

    def test_a_call_that_needs_no_tester_leaves_the_running_one_alone(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        self.many(36)
        self.known()
        self.whole(all=True)
        self.commit()
        for title, asked, answer in (
            ('a name that is not there', {'tests': ['test/trips_tset.dart']}, r'^run_tests failed: .*trips_tset'),
            ('what no test reaches', {}, r'^No test reaches your changes\.'),
            ('passed in this very state', {'tests': [PROFILE]}, r'^The 1 test of 1 file passed in \S+ s\. That was .*, and nothing has changed since, so nothing ran again\.'),
        ):
            with self.subTest(title):
                with (self.project / 'README.md').open('a') as read_me:
                    read_me.write('more\n')
                self.whole(tests=[PROFILE])
                self.ran()
                self.under_way(all=True)
                told = self.session.ask(**asked)
                self.assertRegex(told, answer)
                self.assertNotIn('was stopped', told)
                self.assertIn('still runs', self.hook())
                self.assertRegex(self.whole(all=True), r'^All 42 tests of 42 files passed')
                ran = self.ran()
                self.assertEqual((len(ran), len(set(ran))), (42, 42), 'nothing ran twice')
                self.assertEqual(self.turns(), [], 'and its turn is given back')
        with (self.project / 'README.md').open('a') as read_me:
            read_me.write('more\n')
        self.under_way(all=True)
        over = self.ran()[0]
        self.assertRegex(self.session.ask(tests=[over]), r'^Nothing ran again: .*\nThe run that was going on by itself was stopped for this one', 'it had just passed there')
        for _ in range(40):
            if not self.turns():
                break
            time.sleep(0.05)
        self.assertEqual(self.turns(), [], 'nobody waits for a run that is over')

    def test_the_end_of_a_turn_leaves_the_run_alone_that_it_waits_for(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 's1'
        self.many(36)
        self.known()
        dart = self.sdk / 'bin/cache/dart-sdk/bin/dart'
        dart.write_text(f'#!/bin/sh\necho "$1" >> {self.base}/dart\n')
        self.change(self.card, 'sign', 'mark')
        self.session.ask()
        self.assertEqual(self.hook(background_tasks=[{'type': 'subagent', 'status': 'running'}]), '')
        self.assertIn('still runs', self.hook())
        self.assertNotIn('format', (self.base / 'dart').read_text() if (self.base / 'dart').exists() else '')
        fails = [{'test': 'shows the sign', 'ms': 3, 'errors': [{'error': 'Expected: a sign', 'stack': ''}]}]
        self.whole()
        self.calls('compiler')
        self.tell(tests={**self.works, 'test/trip_card_test.dart': fails})
        for step in range(2):
            path = self.project / self.card
            path.write_text(path.read_text() + f'// step {step}\n')
            self.under_way()
        self.assertNotIn('starts', [call[0] for call in self.calls('compiler')], 'a run that is stopped while it tests keeps its compiler')

    def test_a_small_call_that_is_cancelled_leaves_the_long_run_alone(self):
        slow, asked, hold = (self.base / name for name in ('slow', 'asked', 'hold'))
        slow.mkdir()
        (slow / 'git').write_text(f'#!/bin/sh\necho . >> {asked}\nwhile [ -e {hold} ] && [ $(wc -l < {asked}) -ge $(cat {hold}) ]; do sleep 0.05; done\nexec {shutil.which("git")} "$@"\n')
        (slow / 'git').chmod(0o755)
        self.env['PATH'] = f"{slow}:{self.env['PATH']}"
        fails = [{'sleeps': 0.8}, {'test': 'opens', 'ms': 3, 'errors': [{'error': 'Expected: a door', 'stack': ''}]}]
        self.many(36)
        self.known()
        with (self.project / 'README.md').open('a') as read_me:
            read_me.write('more\n')
        for test in (PROFILE, STORE):
            self.whole(tests=[test])
        asked.unlink()
        self.assertIn('Nothing ran again', self.session.ask(tests=[PROFILE]))
        count = len(asked.read_text().split())
        self.whole(tests=[STORE])
        self.tell(tests={**self.works, self.far[-1]: fails})
        self.under_way(all=True)
        asked.write_text('')
        hold.write_text(f'{count - 1}')
        self.session.start(tests=[PROFILE])
        while len(asked.read_text().split()) < count - 1:
            time.sleep(0.02)
        self.session.send('notifications/cancelled', params={'requestId': self.session.count})
        self.assertIn('This run was stopped.', self.session.process.stdout.readline())
        hold.unlink()
        self.assertRegex(self.whole(all=True), r'^1 of \d+ tests of \d+ files failed')

    def test_what_did_not_run_is_never_good(self):
        code = f'''
            const {{ partReport, testReport }} = await import('{(PLUGIN / 'mcp/test-report.mjs').as_uri()}');
            const ran = ['a_test.dart', 'b_test.dart'].map((file) => ({{ file, all: [{{ test: 'works', ms: 3 }}] }}));
            const part = (count, results = ran) => partReport({{ root: '/app', results, count, seconds: 1, stage: 'runs the first of them' }}).split('\\n').slice(results.length > 0 ? 1 : 0).join(' ').split('. ').slice(0, results.length > 0 ? 1 : 2).join('. ');
            const told = (results, more) => testReport({{ root: '/app', count: 3, results, seconds: 1, known: {{ count: 2, at: Date.now() }}, ...more }});
            console.log(JSON.stringify([told(ran), told([]), told(ran, {{ theirs: {{ files: ['c_test.dart'], isGood: true }} }}), told([...ran, {{ ...ran[0], file: 'c_test.dart' }}])].map(({{ isGood, text }}) => [isGood, text.split('. ')[0]]).concat([[part(4), part(3), part(2), part(1, []), part(3, [])]])));
        '''
        told = json.loads(subprocess.run([NODE, '--input-type=module', '-e', code], capture_output=True, text=True, timeout=30).stdout)
        self.assertEqual(told[:2], [[False, 'This run was cut: 1 of 3 files did not run'], [False, 'This run was cut: 3 of 3 files did not run']])
        self.assertEqual([isGood for isGood, _ in told[2:4]], [True, True])
        self.assertEqual(told[4], ['The other 2 go on by themselves', 'The other one goes on by itself', 'That was the last one, and the run is about to end',
                                   'No test has run yet, after 1.0 s: it still runs the file. It goes on by itself', 'No test has run yet, after 1.0 s: it still runs the first of them. All 3 go on by themselves'])

    def test_a_stopped_run_leaves_no_compiler_open(self):
        self.many(36)
        self.known()
        engines = lambda: [path.name for path in (self.base / 'tmp/fk-engines').glob('tests-*')]
        for title, leave in (
            ('it was to be stopped', lambda: self.assertIn('was stopped', self.session.ask(stop=True))),
            ('it was cancelled', lambda: (self.session.start(all=True), time.sleep(0.5), self.session.send('notifications/cancelled', params={'requestId': self.session.count}), self.session.process.stdout.readline())),
        ):
            with self.subTest(title):
                path = self.project / self.card
                path.write_text(path.read_text() + '// more\n')
                self.under_way(all=True)
                leave()
                for _ in range(300):
                    if engines() == []:
                        break
                    time.sleep(0.05)
                self.assertEqual(engines(), [], 'a minute is as long as it stays')

    def test_a_script_says_that_it_waits(self):
        self.install()
        self.crowd(6)
        self.env['NODE_OPTIONS'] = self.env['NODE_OPTIONS'].split(' --import=')[0] if ' --import=' in self.env['NODE_OPTIONS'] else self.env['NODE_OPTIONS']
        run = subprocess.run([NODE, str(RUNNER), 'test'], cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertRegex(run.stderr, r'^(?:This computer is busy with the tests of `\w+` .* whatever still runs then\.\n)?$')
        self.assertIn('6 files passed', run.stdout)

    def test_a_run_in_which_nothing_moves_any_more_is_ended(self):
        (self.base / 'faster.mjs').write_text(A_HUNDRED_TIMES_FASTER.replace('wait >= 5000 ? wait / 100 : wait', 'wait / 1000'))
        self.many(3)
        self.change(self.card, 'icon', 'sign')
        self.tell(tests=self.works, **{'compiles for': 60})
        begun = time.monotonic()
        while 'go on by themselves' in (told := self.session.ask()):
            self.assertIn('No test has run yet, after ', told)
        self.assertRegex(told, r'^This run was ended, since nothing in it had moved for 20 minutes\..* Send the call again\.')
        self.assertLess(time.monotonic() - begun, 30)
        self.tell(tests=self.works)
        self.assertRegex(self.whole(), r'^All 6 tests of 6 files passed')

    def test_what_passed_longer_ago_than_an_hour_runs_again(self):
        code = f"""
            import {{ mock }} from 'node:test';
            mock.timers.enable({{ apis: ['Date'], now: Date.now() }});
            const {{ TestPasses }} = await import('{(PLUGIN / 'mcp/test-passes.mjs').as_uri()}');
            const passes = new TestPasses();
            const unchanged = {{ files: {{ reaching: async () => [] }}, changes: {{ since: () => ({{ files: [] }}) }} }};
            const after = async (minutes) => {{
              mock.timers.tick(minutes * 60000);
              return [...(await passes.holding(['a_test.dart', 'b_test.dart'], {{}}, unchanged)).keys()];
            }};
            passes.note(['a_test.dart'], {{}});
            const answers = [await after(0), await after(59), await after(2)];
            passes.note(['a_test.dart', 'b_test.dart'], {{}});
            passes.forget(['a_test.dart']);
            console.log(JSON.stringify([...answers, await after(0)]));
        """
        done = subprocess.run([NODE, '--no-warnings', '--input-type=module', '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.stdout.strip(), done.stderr), ('[["a_test.dart"],["a_test.dart"],[],["b_test.dart"]]', ''), 'and what has failed since does not count')

    def test_nothing_goes_on_when_it_is_cancelled_or_the_session_ends(self):
        for title, leave in (('cancelled', lambda: self.session.send('notifications/cancelled', params={'requestId': self.session.count})), ('ended', lambda: self.session.close())):
            with self.subTest(title):
                self.many(36) if title == 'cancelled' else None
                self.change(self.card, 'icon', 'sign') if title == 'cancelled' else self.change(self.card, 'sign', 'mark')
                if title == 'cancelled':
                    self.session.start()
                    time.sleep(1)
                    leave()
                    self.assertIn('This run was stopped.', self.session.process.stdout.readline())
                else:
                    self.session.ask()
                    leave()
                time.sleep(0.6)
                self.ran()
                time.sleep(0.6)
                self.assertEqual(self.ran(), [])
                left = subprocess.run(['ps', '-Ao', 'command='], capture_output=True, text=True).stdout
                self.assertEqual([line for line in left.splitlines() if str(self.sdk) in line and 'flutter_tester' in line], [])


class GuardTests(ProjectCase):
    def guard(self, command, session='s1', cwd=None, env=None):
        given = {'session_id': session, 'cwd': str(cwd or self.project), 'tool_name': 'Bash', 'tool_input': {'command': command}}
        run = subprocess.run([NODE, str(GUARD)], input=json.dumps(given), text=True, capture_output=True, env={**self.env, 'FLUTTER_KNOWLEDGE_QUEUE': '0', **(env or {})}, timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        return json.loads(run.stdout)['hookSpecificOutput']['permissionDecisionReason'] if run.stdout else None

    def test_tests_by_hand_take_their_turn_once_the_tool_was_named(self):
        self.install()
        other = subprocess.Popen(['sleep', '60'])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        turns = self.base / 'tmp/fk-turns'
        turns.mkdir()
        for name in ('club', 'bank'):
            (turns / f'{name}.json').write_text(json.dumps({'key': name, 'kind': 'tests', 'what': f'the tests of `{name}`', 'pid': other.pid, 'at': 1, 'begun': time.time() * 1000}))
        on = {'FLUTTER_KNOWLEDGE_QUEUE': ''}
        self.assertIn('This computer is busy with the tests of `', self.guard('flutter test --coverage', env=on))
        self.assertIsNone(self.guard('flutter test --coverage test/trip_card_test.dart', env=on), 'one file is no long work')
        self.assertIsNone(self.guard('FK_NOW=1 flutter test --coverage', session='s2', env=on))
        self.assertEqual(len(list(turns.glob('*.json'))), 4 + 1)

    def test_an_agent_that_runs_tests_by_hand_is_told_the_tool_with_the_same_call(self):
        self.install()
        self.assertIsNone(self.guard('flutter test'))
        session = Session(self)
        self.addCleanup(session.close)
        session.ask(tests=['test/nothing'])
        for number, (command, call) in enumerate((
            ('flutter test', '`{"all": true}` for every one'),
            (f'cd {self.project} && flutter test --reporter failures-only {PAGE} 2>&1 | tail -20', f'`{{"tests":["{PAGE}"]}}`'),
            (f'flutter test --plain-name "adds a trip" ./{STORE} test/texts/', f'`{{"tests":["./{STORE}","test/texts/"],"name":"adds a trip"}}`'),
            (f'fvm flutter test --update-goldens {PAGE}; git status', f'`{{"tests":["{PAGE}"],"pictures":"take"}}`'),
            (f'CI=1 time flutter test --name "adds a trip" {STORE}', f'`{{"tests":["{STORE}"],"name":"adds a trip"}}`'),
            (f"sed -i '' 's/icon/sign/' {PAGE} && flutter test {PAGE} | grep -c ok", f'`{{"tests":["{PAGE}"]}}`'),
        )):
            with self.subTest(command):
                told = self.guard(command, session=f'agent {number}')
                self.assertIn(call, told or '')
                self.assertEqual(told.startswith('Nothing of this command has run, also not what it does besides the tests. '), 'sed' in command or 'git' in command)
                self.assertIsNone(self.guard(command, session=f'agent {number}'))
        for number, command in enumerate((
            'flutter test --coverage', 'flutter test integration_test/app_test.dart', 'flutter test -d macos', 'flutter test --dart-define=A=1',
            'git commit -m "run flutter test; and more"', "cat > .github/ci.yml <<'E'\nrun: |\n  flutter test\nE", f'flutter test --name "adds .* trip" {STORE}',
            'flutter build ios', 'grep -rn "flutter tests" docs', f'cd {self.base} && flutter test', 'echo done',
        )):
            with self.subTest(command):
                self.assertIsNone(self.guard(command, session=f'other {number}'))
        self.assertIsNone(self.guard('flutter test', session='off', env={'FLUTTER_KNOWLEDGE_TEST_GUARD': '0'}))
        for number in range(3):
            told = self.guard(f'flutter test test/{number}_test.dart', session='busy')
            self.assertEqual(told is None, number == 2)

    def test_a_session_from_before_an_update_is_not_sent_to_a_tool_that_it_does_not_have(self):
        self.install()
        record = self.base / 'tmp' / f"flutter-knowledge-servers-{hashlib.sha256(str(self.project).encode()).hexdigest()}.json"
        me, gone = os.getpid(), 999999
        for number, (title, facts, is_told) in enumerate((
            ('a server from before it said what it has', {'pids': [me]}, False),
            ('a server without the tool', {'pids': [me], 'offered': {me: {'session': 'mine', 'names': ['drive_app']}}}, False),
            ('a server with the tool', {'pids': [me], 'offered': {me: {'session': 'mine', 'names': ['drive_app', 'run_tests']}}}, True),
            ('only the server of another session has it', {'pids': [me], 'offered': {me: {'session': 'other', 'names': ['run_tests']}}}, False),
            ('a harness that names no session', {'pids': [me], 'offered': {me: {'names': ['run_tests']}}}, True),
            ('a server that is gone', {'pids': [gone], 'offered': {gone: {'session': 'mine', 'names': ['run_tests']}}}, False),
            ('nothing', {}, False),
        )):
            with self.subTest(title):
                record.write_text(json.dumps(facts))
                told = self.guard(f'flutter test test/{number}_test.dart', session='mine')
                self.assertEqual(told is not None, is_told)
        record.write_text('{broken')
        self.assertIsNone(self.guard('flutter test', session='mine'))
        self.env['CLAUDE_CODE_SESSION_ID'] = 'new'
        session = Session(self)
        session.ask(tests=['test/nothing'])
        self.assertIsNotNone(self.guard('flutter test test/a_test.dart', session='new'))
        self.assertIsNone(self.guard('flutter test test/b_test.dart', session='older'))
        session.close()
        self.assertIsNone(self.guard('flutter test test/c_test.dart', session='new'))


class HintTests(ProjectCase):
    def after(self, session, transcript='', env=None, **call):
        (self.base / 'transcript.jsonl').write_text(transcript)
        given = {'session_id': session, 'cwd': str(self.project), 'transcript_path': str(self.base / 'transcript.jsonl'), 'duration_ms': 40, **call}
        run = subprocess.run([NODE, str(HINT)], input=json.dumps(given), text=True, capture_output=True, env={**self.env, **(env or {})}, timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        return json.loads(run.stdout)['hookSpecificOutput']['additionalContext'] if run.stdout else None

    def test_the_first_test_without_the_skill_names_it_once(self):
        shell = lambda command, **more: {'tool_input': {'command': command}, **more}
        time.sleep(2)
        self.assertIsNone(self.after('older', **shell(f'sed -i s/a/b/ {PAGE}')))
        new = {'test/new_test.dart': 'void main() {}\n', 'test/shop_golden_test.dart': "void main() => matchesGoldenFile('a.png');\n", 'lib/not_test.dart': 'class A {}\n'}
        loaded = '{"name":"Skill","input":{"skill":"flutter-knowledge:flutter-testing"}}\n'
        write = {'tool_input': {'file_path': str(self.project / 'test/new_test.dart')}, 'tool_response': {'type': 'create'}}
        for title, call, hinted in (
            ('a command that wrote it', shell("cat > test/new_test.dart <<'E'\nvoid main() {}\nE"), True),
            ('the tool that writes files', write, True),
            ('a script whose files the harness names', shell('python3 make_tests.py', tool_response={'bashEditDiff': {'createdFiles': [str(self.project / 'test/new_test.dart')]}}), True),
            ('a picture', shell('cat > test/shop_golden_test.dart'), False),
            ('a file that is no test', shell('cat > lib/not_test.dart'), False),
            ('the skill is there', {**write, 'transcript': loaded}, False),
            ('it is switched off', {**write, 'env': {'FLUTTER_KNOWLEDGE_TESTING_HINT': '0'}}, False),
        ):
            with self.subTest(title):
                for path in new:
                    (self.project / path).unlink(missing_ok=True)
                self.write(new)
                said = self.after(title, **call)
                self.assertEqual('`new_test.dart` is a new test' in (said or ''), hinted)
                self.assertIsNone(self.after(title, **call))


if __name__ == '__main__':
    unittest.main()

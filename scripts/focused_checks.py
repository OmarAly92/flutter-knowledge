import argparse
import collections
import concurrent.futures
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
SKILLS = 'plugins/flutter-knowledge/skills/'
GEMINI_REFERENCES = {
    line[1:].removeprefix('./')
    for line in (ROOT / 'GEMINI.md').read_text().splitlines()
    if line.startswith('@')
}
SUITES = {
    name: f'tests/test_{name}.py'
    for name in (
        'focused_checks', 'harness_compatibility', 'skill_selection', 'flutter_init',
        'flutter_init_bootstrap', 'flutter_core', 'flutter_review', 'token_audit',
        'compare', 'design_cache', 'verification_runner', 'stage_usage',
        'golden_handoff', 'html_to_theme', 'layout_tree', 'benchmark_grade', 'core_references',
        'stop_hook', 'generated_guard', 'package_guard', 'running_app', 'weak_tests',
        'plugin_feedback', 'project_folder', 'web_pages', 'ios_windows', 'run_tests', 'open_analysis',
        'pictures', 'app_truth', 'app_explore', 'real_use', 'film', 'app_tries', 'turns', 'dart_structure',
    )
}
SUITES['calibration'] = SKILLS + 'visual-verification/tests/test_calibration.py'
INIT = {'flutter_init', 'flutter_init_bootstrap', 'flutter_core', 'flutter_review'}
HOOKS_AND_SERVER = {'stop_hook', 'generated_guard', 'package_guard', 'running_app', 'plugin_feedback', 'project_folder', 'run_tests', 'open_analysis', 'app_truth', 'app_explore', 'app_tries', 'turns'}
BROWSER = {'layout_tree', 'html_to_theme', 'web_pages'}
VISUAL = {'compare', 'design_cache', 'verification_runner', 'calibration', 'golden_handoff'}
GROUPS = {
    'flutter-init': INIT,
    'flutter-core': {'flutter_core'},
    'flutter-review': {'flutter_review', 'stop_hook', 'dart_structure'},
    'flutter-app-theme': {'token_audit', 'flutter_review', 'stop_hook', 'dart_structure'},
    'golden-tests': {'golden_handoff'},
    'flutter-testing': {'weak_tests'},
    'flutter-knowledge': {'plugin_feedback'},
    'html-to-widget': {'layout_tree', 'html_to_theme', 'calibration'},
    'set-theme-from-html': {'html_to_theme', 'calibration'},
}
KNOWN_HELPERS = {
    'flutter-init': {'dart_source.py', 'empty_project.py', 'init_config.py', 'project_discovery.py', 'project_folder.py'},
    'flutter-core': {'inspect_core.py'},
    'flutter-review': {'build_effects.py', 'checks.py', 'conventions.py', 'design_evidence.py', 'new_findings.py', 'review.py'},
    'flutter-app-theme': {'project_tokens.py', 'token_audit.py'},
    'golden-tests': {'golden_handoff.py', 'state_coverage.py'},
    'flutter-testing': {'weak_tests.py'},
    'flutter-knowledge': {'plugin_feedback.mjs'},
    'html-to-widget': {'board-runtime.js', 'boards.py', 'capture_html.py', 'layout-tree.js', 'page_boxes.py', 'page_outline.py', 'page_states.py', 'read-page.js', 'small-phone.js', 'still-page.js', 'symbol_font.py'},
    'set-theme-from-html': {'audit_fonts.py', 'audit_handoff.py', 'foundation-snapshot.js', 'import_assets.py'},
}
DEPENDENCIES = {
    'package.json', 'package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock',
    'pnpm-lock.yaml', 'pyproject.toml', 'poetry.lock', 'uv.lock', 'Pipfile',
    'Pipfile.lock', 'setup.py', 'setup.cfg',
}
UNITTEST_RUNNER = '''import pathlib, sys, unittest
path = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(path.parent))
if sys.argv[2:]:
    suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[2:])
else:
    suite = unittest.defaultTestLoader.discover(str(path.parent), pattern=path.name)
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.skipped:
    print('Required checks skipped:', result.skipped, file=sys.stderr)
sys.exit(0 if result.wasSuccessful() and not result.skipped and result.testsRun else 1)
'''
TEST_NAMES = '''import pathlib, sys, unittest
path = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(path.parent))
def names(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from names(item)
        else:
            yield item.id()
print(*names(unittest.defaultTestLoader.discover(str(path.parent), pattern=path.name)), sep=chr(10))
'''
ONE_BY_ONE = {'running_app', 'app_tries'}
IN_ONE_PIECE = {'compare', 'token_audit', *BROWSER}
TESTS_AT_ONCE = 10
LONGEST_JOB = 900


def select(paths):
    selected = set()
    fallback = []
    manual = set()
    for raw in paths:
        path = PurePosixPath(raw).as_posix().removeprefix('./')
        name = PurePosixPath(path).name
        core_reference = path in {
            'tests/check_core_references.py', SKILLS + 'golden-tests/scripts/capture_readiness.dart',
        } or (
            path.startswith((
                SKILLS + 'flutter-core/assets/reference-implementations/',
                SKILLS + 'flutter-app-theme/assets/reference-implementations/',
                SKILLS + 'flutter-testing/references/support/',
                'tests/fixtures/core-references/',
            )) and name.endswith(('.dart', '.dart.inc', '.dart.in', '.json', '.txt'))
        )
        if core_reference:
            selected.add('core_references')
        if core_reference or path == SKILLS + 'flutter-testing/scripts/weak_tests.py':
            manual.add('Run python3 tests/check_core_references.py with Flutter/Dart and cached fixture packages; '
                       'reference implementations are not compiled or exercised by this Python/Node CI.')
        if path in GEMINI_REFERENCES:
            selected.add('harness_compatibility')
        if path in {'tests/check_state_references.py', 'tests/state_reference_test.dart'} or (
            path.startswith(SKILLS + 'flutter-state-management/references/')
            and name.endswith(('.md', '.dart', '.dart.txt'))
        ):
            manual.add('Run python3 tests/check_state_references.py with Flutter on PATH and cached recipe dependencies; '
                       'changed Dart recipes are not analyzed or exercised by this CI.')
        faster_tests = path.startswith(('tests/fixtures/run-tests/', 'plugins/flutter-knowledge/mcp/tests/', 'plugins/flutter-knowledge/mcp/test-')) or path in {
            'tests/check_run_tests.py', *(f'plugins/flutter-knowledge/mcp/{name}.mjs' for name in ('run-tests', 'analysis-keeper', 'analysis', 'analyze', 'move', 'links', 'engines')),
        }
        if faster_tests:
            manual.add('Run python3 tests/check_run_tests.py with Flutter and Node on PATH; '
                       'this CI has stand-ins for the compiler, the tester and the analyzer.')
        real_app = path.startswith(('tests/fixtures/running-app/', 'tests/fixtures/run-tests/')) or path in {'tests/check_running_app.py', 'tests/check_run_tests.py'}
        if not faster_tests and (real_app or path.startswith('plugins/flutter-knowledge/mcp/')):
            manual.add('Run python3 tests/check_running_app.py with Flutter and Node on PATH; '
                       'this CI answers for the running app itself, so the Dart that the tools send to it is not compiled.')
        if path in {'tests/check_film.py', 'plugins/flutter-knowledge/mcp/film.m', 'plugins/flutter-knowledge/mcp/mac-program.mjs'}:
            manual.add('Run python3 tests/check_film.py on a Mac with Xcode; this CI compiles no Objective-C.')
        if path.startswith('.github/workflows/') or path in {
            'scripts/focused_checks.py', 'tests/test_focused_checks.py',
        } or name in DEPENDENCIES or (name.startswith('requirements') and name.endswith('.txt')):
            selected.update(SUITES)
        elif core_reference or real_app or path == 'tests/check_film.py':
            pass
        elif path in SUITES.values():
            selected.update(key for key, value in SUITES.items() if value == path)
        elif path.startswith(('.claude-plugin/', '.agents/plugins/', '.cursor-plugin/',
                              '.kimi-plugin/', '.opencode/', '.pi/', 'plugins/flutter-knowledge/hooks/',
                              'plugins/flutter-knowledge/mcp/',
                              'plugins/flutter-knowledge/.claude-plugin/',
                              'plugins/flutter-knowledge/.codex-plugin/')) or path in {
                                  'GEMINI.md', 'gemini-extension.json', 'install.sh',
                                  'bump-version.sh', 'version.json', 'plugins/flutter-knowledge/LICENSE',
                              }:
            selected.add('harness_compatibility')
            if path.startswith(('plugins/flutter-knowledge/hooks/', 'plugins/flutter-knowledge/mcp/',
                                'plugins/flutter-knowledge/.claude-plugin/', 'plugins/flutter-knowledge/.codex-plugin/')):
                selected.update(HOOKS_AND_SERVER)
            if faster_tests:
                selected.add('flutter_review')
            if name == 'app-web.mjs':
                selected.add('web_pages')
            if name == 'ios-window.mjs':
                selected.add('ios_windows')
            if name == 'film-cut.mjs':
                selected.add('film')
        elif path == 'scripts/real_use.py':
            selected.add('real_use')
        elif path == 'benchmark/known_faults.py':
            selected.add('flutter_review')
        elif path in {'benchmark/skill_selection.py', 'benchmark/selection_cases.json'}:
            selected.add('skill_selection')
        elif path.startswith('tests/fixtures/layout-tree/'):
            selected.add('layout_tree')
        elif path.startswith('tests/fixtures/web-pages/'):
            selected.add('web_pages')
        elif path.startswith('tests/fixtures/ios-windows/'):
            selected.add('ios_windows')
        elif path.startswith('tests/fixtures/round-button/'):
            selected.add('pictures')
        elif path.startswith('tests/fixtures/html-to-theme/'):
            selected.add('html_to_theme')
        elif path.startswith(SKILLS):
            relative = path[len(SKILLS):]
            skill = relative.split('/')[0]
            if name == 'SKILL.md':
                selected.add('skill_selection')
            if relative == 'flutter-knowledge/references/project-folder.md':
                selected.add('plugin_feedback')
            if relative == 'visual-verification/SKILL.md':
                selected.add('layout_tree')
            if name.endswith('.md') or '/references/' in relative:
                selected.add('harness_compatibility')
            if '/scripts/' in relative or '/tests/' in relative:
                if skill == 'visual-verification':
                    if name == 'stage_usage.py':
                        selected.add('stage_usage')
                    elif name in {'box_check.py', 'sheet.py'}:
                        selected.update({'pictures', 'running_app' if name == 'box_check.py' else 'generated_guard'})
                    elif name in {'compare.py', 'design_cache.py', 'calibrate.py', 'calibration_probe.dart', 'run_verification.py'}:
                        selected.update(VISUAL)
                        selected.add('html_to_theme')
                        if name == 'compare.py':
                            selected.add('running_app')
                    else:
                        selected.update(SUITES)
                        fallback.append(path)
                elif name in KNOWN_HELPERS.get(skill, set()):
                    selected.update(GROUPS[skill])
                    if name == 'dart_source.py':
                        selected.update({'stop_hook', 'dart_structure'})
                    if name == 'project_tokens.py':
                        selected.add('layout_tree')
                    if name == 'project_folder.py':
                        selected.add('project_folder')
                else:
                    selected.update(SUITES)
                    fallback.append(path)
            elif skill == 'flutter-init' and name == 'package-catalog.json':
                selected.update(INIT)
            elif PurePosixPath(path).suffix in {'.py', '.js', '.mjs', '.cjs', '.ts', '.sh', '.dart'}:
                selected.update(SUITES)
                fallback.append(path)
            elif skill == 'flutter-core' and '/references/' in relative:
                selected.add('flutter_core')
        elif path in {'benchmark/grade.py', 'benchmark/build_fixtures.py', 'benchmark/tasks.json'}:
            selected.add('benchmark_grade')
        elif PurePosixPath(path).suffix in {'.py', '.js', '.mjs', '.cjs', '.ts', '.sh', '.dart'}:
            selected.update(SUITES)
            fallback.append(path)
    suites = sorted(selected)
    return {
        'files': sorted(set(paths)),
        'suites': suites,
        'commands': [suite_command(SUITES[name]) for name in suites],
        'relevant': bool(suites),
        'browser': bool(selected & BROWSER),
        'fallback': sorted(fallback),
        'required_manual_checks': sorted(manual),
        'not_run': ['Live harness clients', 'Native apps', 'Flutter/Dart recipe analysis and tests',
                    'Model discovery probes and implementation benchmarks'],
    }


def suite_command(path):
    if path in {SUITES['compare'], SUITES['token_audit']}:
        return [sys.executable, path]
    return [sys.executable, '-c', UNITTEST_RUNNER, path]


def git_files(base, head, merge_base=False):
    revision = f'{base}{"..." if merge_base else ".."}{head}'
    result = subprocess.run(['git', 'diff', '--name-only', '-z', '--no-renames', revision, '--'],
                            cwd=ROOT, check=True, capture_output=True)
    return [os.fsdecode(path) for path in result.stdout.split(b'\0') if path]


def base_files(base, head):
    if head:
        return git_files(base, head)
    tracked = subprocess.run(['git', 'diff', '--name-only', '-z', '--no-renames', base, '--'],
                             cwd=ROOT, check=True, capture_output=True)
    untracked = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard', '-z'],
                               cwd=ROOT, check=True, capture_output=True)
    return [os.fsdecode(path) for path in (tracked.stdout + untracked.stdout).split(b'\0') if path]


def event_files():
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    if 'pull_request' in event:
        pr = event['pull_request']
        return git_files(pr['base']['sha'], pr['head']['sha'], merge_base=True)
    before, after = event.get('before'), event.get('after')
    if before and after and set(before) != {'0'}:
        return git_files(before, after)
    result = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, check=True, capture_output=True)
    return [os.fsdecode(path) for path in result.stdout.split(b'\0') if path]


def require_runtimes(plan):
    for suite, tools in {**dict.fromkeys(('stop_hook', 'running_app', 'app_tries', 'plugin_feedback', 'project_folder', 'run_tests', 'open_analysis'), ('node', 'git')), 'generated_guard': ('node',), 'package_guard': ('node',), 'turns': ('node',), 'dart_structure': ('git',)}.items():
        for tool in tools:
            if suite in plan['suites'] and not shutil.which(tool):
                raise RuntimeError(f'Required {tool} runtime is unavailable')
    if 'harness_compatibility' in plan['suites']:
        if not shutil.which('bash'):
            raise RuntimeError('Required bash runtime is unavailable')
        if not shutil.which('node'):
            raise RuntimeError('Required Node runtime is unavailable')
        subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e',
                        'await import(process.argv[1])',
                        (ROOT / '.pi/extensions/flutter-knowledge.ts').as_uri()],
                       input='', text=True, check=True)
    if plan['browser']:
        chrome = os.environ.get('CHROME_EXECUTABLE') or next((str(path) for path in (
            Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
            Path(shutil.which('google-chrome') or '/missing'),
            Path(shutil.which('chromium') or '/missing'),
        ) if path.is_file()), None)
        if not chrome or not Path(chrome).is_file():
            raise RuntimeError('Required Chrome runtime is unavailable; no browser is downloaded')
        if shutil.which('npm'):
            modules = subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True, check=True).stdout.strip()
            os.environ['NODE_PATH'] = os.pathsep.join(filter(None, [os.environ.get('NODE_PATH'), modules]))
        subprocess.run(['node', '-e', "require('playwright')"], check=True)
        os.environ['CHROME_EXECUTABLE'] = chrome


def pieces(name, command):
    if command[:2] != [sys.executable, '-c'] or command[2] != UNITTEST_RUNNER or name in IN_ONE_PIECE:
        return [command]
    listed = subprocess.run([sys.executable, '-c', TEST_NAMES, command[3]], cwd=ROOT, capture_output=True, text=True)
    tests = listed.stdout.split()
    if listed.returncode or not tests or any('_FailedTest' in test for test in tests):
        return [command]
    size = 1 if name in ONE_BY_ONE else TESTS_AT_ONCE
    return [[*command, *tests[at:at + size]] for at in range(0, len(tests), size)]


def run_piece(name, command):
    begun = time.monotonic()
    try:
        done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=LONGEST_JOB)
        code, output = done.returncode, done.stdout
    except subprocess.TimeoutExpired as error:
        code, output = 124, f'{(error.output or b"").decode(errors="replace")}\nStopped after {LONGEST_JOB} seconds.'
    return name, command, code, output, time.monotonic() - begun


def execute(plan, workers=None):
    require_runtimes(plan)
    workers = workers or int(os.environ.get('FOCUSED_WORKERS') or os.cpu_count() or 1)
    named = sorted(zip(plan['suites'], plan['commands']), key=lambda suite: suite[0] not in ONE_BY_ONE)
    jobs = [(name, piece) for name, command in named for piece in pieces(name, command)]
    left = collections.Counter(name for name, _ in jobs)
    spent, failed = collections.Counter(), []
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for done in concurrent.futures.as_completed([pool.submit(run_piece, *job) for job in jobs]):
            name, command, code, output, took = done.result()
            left[name] -= 1
            spent[name] += took
            if code:
                failed.append((name, code))
                print(f'FAILED {name} {" ".join(command[4:])}\n{output}', flush=True)
            if left[name] == 0:
                print(f'{"FAILED" if any(name == other for other, _ in failed) else "ok"} {name}, {spent[name]:.0f} s of work', flush=True)
    if not failed:
        return 0
    print('Failed: ' + ', '.join(sorted({name for name, _ in failed})), flush=True)
    code = failed[0][1]
    return code if code > 0 else 128 - code


def main(argv=None):
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--files', nargs='*')
    source.add_argument('--base')
    source.add_argument('--all', action='store_true')
    source.add_argument('--github-event', action='store_true')
    parser.add_argument('--head')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--github-output', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.all:
            paths = ['scripts/focused_checks.py']
        elif args.github_event:
            paths = event_files()
        elif args.base:
            paths = base_files(args.base, args.head)
        else:
            paths = args.files
        plan = select(paths)
        if args.github_output:
            with args.github_output.open('a') as output:
                output.write(f'relevant={str(plan["relevant"]).lower()}\n')
                output.write(f'browser={str(plan["browser"]).lower()}\n')
        print(json.dumps(plan, indent=2) if args.json else
              ('Selected: ' + ', '.join(plan['suites']) if plan['relevant'] else 'No relevant checks.'),
              flush=True)
        if plan['required_manual_checks'] and not args.json:
            print('Required manual checks: ' + ' '.join(plan['required_manual_checks']), flush=True)
        return 0 if args.dry_run else execute(plan)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f'Focused checks failed: {error}', file=sys.stderr)
        return error.returncode if isinstance(error, subprocess.CalledProcessError) and error.returncode > 0 else 2


if __name__ == '__main__':
    sys.exit(main())

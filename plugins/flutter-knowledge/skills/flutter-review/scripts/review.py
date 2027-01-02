import argparse
import json
import os
import re
import tempfile
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

SKILLS = Path(__file__).resolve().parents[2]
TEST_RUNNER = SKILLS.parent / 'mcp/run-tests.mjs'
ANALYZER = SKILLS.parent / 'mcp/analyze.mjs'
MOST_ASKED = 80
LARGE = 15
sys.path.insert(0, str(SKILLS / 'flutter-init/scripts'))
from init_config import ConfigError, declared_packages, read_mapping, yaml
from project_folder import config_path, report_path
from dart_source import GENERATED_SUFFIXES, authored_dart
from checks import finding, inspect_scope
from conventions import source_findings, translation_findings, package_findings
from design_evidence import inspect_design

MANUAL_CHECKS = [
    'Preserve the state/data naming and ownership contract, including late async completion after disposal.',
    'Confirm Screen/Body and route-owned provisioning, repository boundaries and per-method Params.',
    'Inspect RTL/semantics, large text and parent constraints on affected UI.',
    'Review changed golden PNGs and their reason; never regenerate them merely to pass.',
    'Confirm necessary dependency additions and reuse existing components by role.',
    'Establish design-driven scope from the task; inspect every screen/state source, capture, diff and comparison settings/output.',
    'Check state/file naming, payload-free success, builder effects, controller cleanup and stale-request handling.',
]


def capture(command, cwd):
    at_once = {**os.environ, 'FLUTTER_KNOWLEDGE_QUEUE': '0'}
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=540, env=at_once)


def represented_by_git(project):
    on_disk = any(authored_dart(path) for directory in ('lib', 'test')
                  for path in (project / directory).rglob('*.dart'))
    if not on_disk:
        return True
    known = capture(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z', '--', 'lib', 'test'], project)
    if known.returncode:
        raise ConfigError('Git scope could not be read')
    return any(name.endswith('.dart') and not name.endswith(GENERATED_SUFFIXES) for name in known.stdout.split('\0'))


def git_changes(project):
    if shutil.which('git') is None:
        return None
    root = capture(['git', 'rev-parse', '--show-toplevel'], project)
    if root.returncode:
        return None
    repo = Path(root.stdout.strip()).resolve()
    head = capture(['git', 'rev-parse', '--verify', 'HEAD'], repo)
    diff = ['git', 'diff', '--name-only', '-z', '--diff-filter=ACDMRTUXB']
    if head.returncode == 0:
        diff.append('HEAD')
    else:
        diff.append('--cached')
    changed = capture(diff, repo)
    untracked = capture(['git', 'ls-files', '--others', '--exclude-standard', '-z'], repo)
    if changed.returncode or untracked.returncode:
        raise ConfigError('Git scope could not be read')
    if not represented_by_git(project):
        return None
    selected = []
    for name in (changed.stdout + untracked.stdout).split('\0'):
        if not name:
            continue
        try:
            relative = (repo / name).resolve().relative_to(project)
        except ValueError:
            continue
        selected.append(relative.as_posix())
    return sorted(set(selected))


CHANGED_FILES, ALL_FILES = 'changed and untracked files', 'all authored Dart files'


def source_scope(project, all_files):
    changes = git_changes(project)
    if not all_files and changes is not None:
        scoped = [name for name in changes if PurePosixPath(name).parts[0] in ('lib', 'test') and (project / name).is_file() and authored_dart(project / name)]
        return scoped, CHANGED_FILES, changes
    paths = [path.relative_to(project).as_posix() for directory in ('lib', 'test')
             for path in (project / directory).rglob('*.dart') if authored_dart(path)]
    return sorted(paths), ALL_FILES, changes or []


def artifact_findings(changes):
    hits = []
    for path in changes:
        if 'goldens' in PurePosixPath(path).parts and path.endswith('.png'):
            hits.append(finding('golden_png', 'review', 'Inspect this changed/new baseline and its intentional reason.', path))
        elif path == 'pubspec.yaml':
            hits.append(finding('dependencies', 'review', 'Inspect dependency/asset changes against the selected config and task scope.', path))
    return hits


def dependency_changes(project, pubspec, changes):
    if 'pubspec.yaml' not in changes:
        return []
    root = capture(['git', 'rev-parse', '--show-toplevel'], project)
    if root.returncode:
        return [finding('dependency_baseline', 'review', 'No Git baseline; inspect all declared packages.', 'pubspec.yaml')]
    relative = (project / 'pubspec.yaml').relative_to(Path(root.stdout.strip()).resolve()).as_posix()
    previous = capture(['git', 'show', 'HEAD:' + relative], project)
    if previous.returncode:
        return [finding('dependency_baseline', 'review', 'No HEAD pubspec available; inspect all declared packages.', 'pubspec.yaml')]
    old = yaml.safe_load(previous.stdout)
    if not isinstance(old, dict):
        return [finding('dependency_baseline', 'review', 'HEAD pubspec is not a mapping; inspect dependency changes manually.', 'pubspec.yaml')]
    hits = []
    for section in ('dependencies', 'dev_dependencies'):
        current, before = pubspec.get(section) or {}, old.get(section) or {}
        if not isinstance(before, dict):
            hits.append(finding('dependency_baseline', 'review', f'Cannot compare HEAD {section}; inspect manually.', 'pubspec.yaml'))
            continue
        for name in sorted(current.keys() - before.keys()):
            hits.append(finding('dependency_added', 'review', f'Added {section} package {name}. Confirm purpose, existing alternatives and config selection.', 'pubspec.yaml'))
        for name in sorted(current.keys() & before.keys()):
            if current[name] != before[name]:
                hits.append(finding('dependency_changed', 'review', f'Changed {section} package {name}. Inspect its source/version constraint and check compatibility.', 'pubspec.yaml'))
    return hits


FAILED_TEST = re.compile(r'^(?:\d+:\d+\s+)?[^:]*-[1-9]\d*[^:]*:\s+(.+?)\s+\[E\]$')
TEST_PROGRESS = re.compile(r'^(?:\d+:\d+\s+)?\+\d+[^:]*:\s')
QUIET_TESTS = ['--reporter', 'failures-only']
PACKAGE_LOG = re.compile(r'^\[[^\]]*Easy Localization\] \[(?:DEBUG|INFO)\]')
WAITING = 'the blocking findings come first, since both have to run again after the fix; --keep-going runs them now'


def flutter_test_failures(lines):
    failures, current, caught, inside = {}, None, [], False
    for line in lines:
        match = FAILED_TEST.match(line)
        if match:
            current = failures.setdefault(match.group(1), [])
            current += caught
            caught = []
        elif 'EXCEPTION CAUGHT BY' in line:
            current, caught, inside = None, [], True
        elif inside:
            inside = line.strip('\u2550') != ''
            caught += [line] if inside else []
        elif TEST_PROGRESS.match(line) or line == 'Failing tests:':
            current = None
        elif current is not None:
            current.append(line)
    if failures and 'Failing tests:' in lines:
        for line in lines[lines.index('Failing tests:') + 1:]:
            case = line.strip()
            if re.search(r'\.dart:\s', case):
                failures.setdefault(case, [])
    return failures


def output_lines(output):
    clean = re.sub(r'\x1b\[[0-9;]*m', '', output).replace('\r', '\n')
    return [line.rstrip() for line in clean.splitlines() if line.strip() and not PACKAGE_LOG.match(line)]


ANALYZER_ISSUE = re.compile(r'^\s*(error|warning|info) \u2022 (.+) \u2022 ([^\u2022]+):\d+:\d+ \u2022 ([a-z0-9_]+)\s*$')
ISSUE_COUNT = re.compile(r'\b(\d+) issues? found')
DESIGN_REPLACEMENT = re.compile(r'package:(?:material_ui/material_ui|cupertino_ui/cupertino_ui)\.dart instead')
DESIGN_PACKAGES = {'material_ui', 'cupertino_ui'}
REACHES_EVERY_FILE = {'analysis_options.yaml', 'pubspec.lock'}
KEEPS_THE_REST = 12000, '--log-dir <path> keeps the rest.'


def is_design_deprecation(issue):
    return issue.group(4) == 'deprecated_member_use' and bool(DESIGN_REPLACEMENT.search(issue.group(2)))


def files_of(issues, most=5):
    paths = sorted({issue.group(3) for issue in issues})
    return f'{len(paths)} file(s): ' + ', '.join(paths[:most]) + (f' and {len(paths) - most} more' if len(paths) > most else '')


def listed(issues, *limit):
    return concise_output('\n'.join(issue.group(0).strip() for issue in issues), *limit)


def weigh_analysis(output, pubspec, report):
    check = report['checks'][-1]
    if output is None or check['status'] != 'failed' or check['exit_code'] != 1:
        return
    issues = [issue for issue in map(ANALYZER_ISSUE.match, output_lines(output)) if issue]
    said = ISSUE_COUNT.search(output)
    if not issues or said and int(said.group(1)) != len(issues):
        return
    declared = DESIGN_PACKAGES & set(pubspec.get('dependencies') or {})
    excused = [] if declared else [issue for issue in issues if is_design_deprecation(issue)]
    counted = [issue for issue in issues if issue not in excused]
    touched = set(report['changed_files'])
    reaches_every_file = bool(touched & REACHES_EVERY_FILE) or any(hit['rule'].startswith('dependency_') for hit in report['findings'])
    everything = report['scope_kind'] == ALL_FILES or not touched or reaches_every_file
    own = [issue for issue in counted if everything or issue.group(1) == 'error' or issue.group(3) in touched]
    elsewhere = [issue for issue in counted if issue not in own]
    blocking = next(hit for hit in report['findings'] if hit['rule'] == 'analysis' and hit['severity'] == 'blocking')
    if own:
        log = check.get('log_path')
        blocking['message'] = f'{listed(own)}\nFull log: {log}' if log else listed(own, *KEEPS_THE_REST)
    else:
        report['findings'].remove(blocking)
        check['status'] = 'passed'
    if elsewhere:
        check['issues_elsewhere'] = len(elsewhere)
        check['reason'] = f'{len(elsewhere)} older issue(s) in files this change does not touch'
        report['findings'].append(finding(
            'analysis_elsewhere', 'review',
            f'{len(elsewhere)} analyzer issue(s) in files this change does not touch, {files_of(elsewhere)}. They are older than the change '
            'and none of its business, unless it altered what those files use:\n' + listed(elsewhere, 1000, 'The rest: flutter analyze --no-pub')))
    if excused:
        check['excused_design_deprecations'] = len(excused)
        report['findings'].append(finding(
            'design_widget_migration', 'review',
            f'{len(excused)} Flutter 3.50 design-library deprecation(s) (package:flutter/material.dart, cupertino.dart or '
            'flutter_localizations delegates) are left out of the analysis: the project does not declare material_ui, so moving to it is a '
            f'separate task (flutter-screen-ui: Design-widget imports). In {files_of(excused)}'))


def concise_output(output, limit=2000, rest='More details retained in the full log.'):
    lines = output_lines(output)
    failures = flutter_test_failures(lines)
    if failures:
        summary = 'Failing tests:'
        for case, reason in failures.items():
            summary += '\n  ' + case
            if len(summary) < 4000:
                summary += ''.join('\n    ' + line.strip()[:200] for line in reason[:8])
        return summary
    if 'Failing tests:' in lines:
        selected = lines[lines.index('Failing tests:'):]
    else:
        selected = [line for line in lines if ' • ' in line or 'Error:' in line or 'Exception' in line]
        if not selected:
            selected = lines[-8:]
    summary = '\n'.join(selected)
    if len(summary) > limit:
        summary = summary[:limit] + '\n' + rest
    return summary


def retain_output(name, output, report, check, complete=True):
    check['log_complete'] = complete
    summary = concise_output(output, *KEEPS_THE_REST)
    if not complete:
        summary = '\n'.join(dict.fromkeys([*summary.splitlines(), *output_lines(output)[-8:]]))
    if report.get('log_directory'):
        log_path = Path(report['log_directory']) / (name + '.log')
        try:
            log_path.write_text(output, encoding='utf-8')
            summary = concise_output(output)
            check.update({'log_path': str(log_path), 'output_bytes': len(output.encode()),
                          'summary_bytes': len(summary.encode())})
        except OSError as error:
            report['findings'].append(finding('check_log', 'error', str(error), str(log_path)))
    return summary


def attempt(command, project):
    try:
        completed = capture(command, project)
        if completed.returncode == 64 and command[-2:] == QUIET_TESTS:
            command = command[:-2]
            completed = capture(command, project)
        return command, completed
    except (subprocess.TimeoutExpired, OSError) as error:
        return command, error


def run_check(name, command, project, report):
    return record_check(name, *attempt(command, project), report)


def record_check(name, command, completed, report):
    if isinstance(completed, OSError):
        report['checks'].append({'name': name, 'status': 'error', 'command': command})
        report['findings'].append(finding(name, 'error', str(completed)))
        return
    if isinstance(completed, subprocess.TimeoutExpired):
        check = {'name': name, 'status': 'error', 'command': command}
        report['checks'].append(check)
        chunks = [chunk.decode('utf-8', errors='replace') if isinstance(chunk, bytes) else chunk or ''
                  for chunk in (completed.output, completed.stderr)]
        summary = retain_output(name, ''.join(chunks), report, check, complete=False)
        message = str(completed) + '\nIncomplete output: ' + summary
        if check.get('log_path'):
            message += '\nPartial log: ' + check['log_path']
        report['findings'].append(finding(name, 'error', message))
        return
    output = completed.stdout + completed.stderr
    reported_failures = name == 'tests' and bool(flutter_test_failures(output_lines(output)))
    failed = completed.returncode != 0 or reported_failures
    status = 'failed' if failed else 'passed'
    check = {'name': name, 'status': status, 'command': command, 'exit_code': completed.returncode}
    report['checks'].append(check)
    summary = retain_output(name, output, report, check)
    if failed:
        message = summary or f'{name} returned {completed.returncode}'
        if reported_failures and completed.returncode == 0:
            message = 'Test output reports failures despite process exit code 0.\n' + message
        if check.get('log_path'):
            message += '\nFull log: ' + check['log_path']
        report['findings'].append(finding(name, 'blocking', message))
    return output


def check_configuration(project, report):
    init = SKILLS / 'flutter-init/scripts/init_config.py'
    completed = capture([sys.executable, str(init), '--project', str(project), '--check'], project)
    if completed.returncode:
        raise ConfigError('Configuration requires attention: ' + (completed.stderr or completed.stdout).strip())
    return read_mapping(config_path(project))


def test_command(project, all_tests):
    if shutil.which('node') is None or not TEST_RUNNER.is_file():
        return ['flutter', 'test', '--no-pub', *QUIET_TESTS]
    return ['node', str(TEST_RUNNER), '--project', str(project), '--json', *(['--all'] if all_tests else [])]


def record_tests(command, completed, report):
    try:
        told = json.loads(completed.stdout) if command[0] == 'node' else None
    except (AttributeError, TypeError, ValueError):
        told = None
    if told is None:
        return record_check('tests', command, completed, report)
    covered = '' if told['chosen'] == told['total'] else (
        f"{told['chosen']} of {told['total']} test files, the ones the change can reach; --all-tests runs every one")
    if not told['chosen']:
        report['checks'].append({'name': 'tests', 'status': 'skipped', 'reason': f"None of the {told['total']} test files can reach the change"})
        return None
    plain = told.get('plain')
    if plain:
        output = record_check('tests', plain['call'], subprocess.CompletedProcess(plain['call'], plain['code'], plain['output'], ''), report)
    else:
        output = told['text']
        check = {'name': 'tests', 'status': 'passed' if told['isGood'] else 'failed', 'command': command, 'exit_code': completed.returncode}
        report['checks'].append(check)
        retain_output('tests', output, report, check)
        if not told['isGood']:
            report['findings'].append(finding('tests', 'blocking', output))
    known = 'they passed before, and nothing has changed since' if told.get('isKnown') else ''
    if covered or known:
        report['checks'][-1]['reason'] = '; '.join(filter(None, (covered, known)))
    return output


def run_tools(project, scope, config, skip_tests, keep_going, report, pubspec, all_tests=False):
    for tool in ('dart', 'flutter'):
        if shutil.which(tool) is None:
            raise ConfigError(f'Missing tool: {tool}')
    has_node = shutil.which('node') is not None and ANALYZER.is_file()
    commands = {'analysis': ['node', str(ANALYZER), '--project', str(project)] if has_node else ['flutter', 'analyze', '--no-pub', '--fatal-infos']}
    skipped = {}
    runner = config['packages']['test_runner']
    if skip_tests:
        skipped['tests'] = 'Explicit --skip-tests'
    elif not any(authored_dart(path) for path in (project / 'test').rglob('*.dart')):
        skipped['tests'] = 'No authored test files'
    elif runner == 'flutter_test':
        commands['tests'] = test_command(project, all_tests)
    if not keep_going and any(hit['severity'] == 'blocking' for hit in report['findings']):
        skipped = {'analysis': WAITING, 'tests': WAITING, **skipped}
        commands = {}
    if scope:
        run_check('format', ['dart', 'format', '--output=none', '--set-exit-if-changed', *scope], project, report)
    else:
        report['checks'].append({'name': 'format', 'status': 'skipped', 'reason': 'No changed authored Dart files'})
    with ThreadPoolExecutor() as pool:
        running = {name: pool.submit(attempt, command, project) for name, command in commands.items()}
    for name in ('analysis', 'tests'):
        if name in skipped:
            report['checks'].append({'name': name, 'status': 'skipped', 'reason': skipped[name]})
        elif name == 'tests' and name in running:
            record_tests(*running[name].result(), report)
        elif name in running:
            weigh_analysis(record_check(name, *running[name].result(), report), pubspec, report)
        else:
            raise ConfigError(f'No verified review command for test_runner: {runner}')


def seen_by_the_analyzer(project, scope, known):
    files = [path for path in scope if path.startswith('lib/')]
    if not files or len(files) > MOST_ASKED or not ANALYZER.is_file() or shutil.which('node') is None:
        return []
    try:
        told = subprocess.run(['node', str(ANALYZER), '--project', str(project), '--facts', *files], capture_output=True, text=True, timeout=90)
        facts = json.loads(told.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    place = lambda hit: (hit['rule'], hit.get('path'), hit.get('line'), hit['message'])
    before = {place(hit) for hit in known}
    found = source_findings(project, scope, facts) if facts else []
    return [{name: value for name, value in hit.items() if name != 'declared'} for hit in found if place(hit) not in before]


def review(project, all_files, skip_tests, design_screens=None, design_report=None, log_dir=None, keep_going=False, all_tests=False):
    report = {'project': str(project), 'scope': [], 'scope_kind': '', 'checks': [], 'findings': [], 'manual_checks': MANUAL_CHECKS, 'design_results': [], 'completion': 'manual_review_required'}
    try:
        if log_dir is not None:
            directory = (project / log_dir).resolve()
            directory.mkdir(parents=True, exist_ok=True)
            report['log_directory'] = tempfile.mkdtemp(prefix='review-', dir=directory)
        pubspec = read_mapping(project / 'pubspec.yaml')
        declared_packages(pubspec)
        config = check_configuration(project, report)
        scope, label, changes = source_scope(project, all_files)
        report['changed_files'] = changes
        report['findings'].extend(artifact_findings(changes))
        report['scope'], report['scope_kind'] = scope, label
        report['findings'].extend(inspect_scope(project, scope, pubspec))
        report['findings'].extend(source_findings(project, scope))
        report['findings'].extend(package_findings(pubspec, config))
        report['findings'].extend(dependency_changes(project, pubspec, changes))
        translation_hits, translation_status = translation_findings(project, config, changes, all_files)
        report['findings'].extend(translation_hits)
        report['checks'].append({'name': 'translation_keys', 'status': translation_status.split(':')[0], 'reason': translation_status})
        design_hits, results, design_check = inspect_design(project, design_screens or [], design_report or report_path(project))
        report['findings'].extend(design_hits)
        report['design_results'] = results
        report['checks'].append(design_check)
        run_tools(project, scope, config, skip_tests, keep_going, report, pubspec, all_files or all_tests)
        report['findings'].extend(seen_by_the_analyzer(project, scope, report['findings']))
        count = sum(path.startswith('lib/') for path in scope)
        if count >= LARGE and label == CHANGED_FILES and not any(hit['severity'] in ('blocking', 'error') for hit in report['findings']):
            report['next'] = (f'This change touches {count} Dart files of the app. Before you call it done, let somebody read it once who does not know how it came about: '
                              'the `flutter-reviewer` agent of this plugin. See "Large work" in the flutter-review skill.')
    except (ValueError, OSError, yaml.YAMLError, subprocess.TimeoutExpired) as error:
        report['findings'].append(finding('configuration' if not report['scope_kind'] else 'tooling', 'error', str(error)))
    errors = any(hit['severity'] == 'error' for hit in report['findings'])
    blocking = any(hit['severity'] == 'blocking' for hit in report['findings'])
    report['completion'] = 'could_not_complete' if errors else 'blocked' if blocking else 'manual_review_required'
    return report, 2 if errors else 1 if blocking else 0


def print_report(report):
    print(f"Scope: {report['scope_kind']} ({len(report['scope'])} files)")
    for severity, label in [('error', 'COULD NOT COMPLETE'), ('blocking', 'BLOCKING'), ('review', 'REVIEW REQUIRED')]:
        entries = [entry for entry in report['findings'] if entry['severity'] == severity]
        if entries:
            print(label)
            for entry in entries:
                location = f"{entry.get('path', '')}:{entry.get('line', '')}".strip(':')
                print(f"  {location} {entry['rule']}: {entry['message']}")
    for check in report['checks']:
        print(f"{check['name']}: {check['status']} {check.get('reason', '')}")
    print('Completion: ' + report['completion'])
    print('NOT CHECKED AUTOMATICALLY — manual review still required:')
    for item in report['manual_checks']:
        print('  ' + item)
    if report.get('next'):
        print(report['next'])


def main():
    parser = argparse.ArgumentParser(description='Read-only Flutter mechanical checks and review findings.')
    parser.add_argument('--project', type=Path, default=Path.cwd())
    parser.add_argument('--all', action='store_true', dest='all_files')
    parser.add_argument('--skip-tests', action='store_true')
    parser.add_argument('--all-tests', action='store_true', help='Run every test, not only the ones that the change can reach')
    parser.add_argument('--keep-going', action='store_true', help='Run the analysis and the tests although a blocking finding is already known')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--design-screen', action='append', default=[], help='Exact screen/state label from the evidence table; repeat for every design-backed variant in scope')
    parser.add_argument('--design-report', type=Path, help='Evidence Markdown file, relative to the project unless absolute; .flutter-knowledge/design/verification.md by default')
    parser.add_argument('--log-dir', type=Path, help='Retain full check output in a new report directory and emit concise findings')
    args = parser.parse_args()
    report, exit_code = review(args.project.resolve(), args.all_files, args.skip_tests, args.design_screen, args.design_report, args.log_dir, args.keep_going, args.all_tests)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())

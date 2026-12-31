import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
for skill in ('flutter-review', 'flutter-init', 'flutter-app-theme'):
    sys.path.insert(0, str(PLUGIN / 'skills' / skill / 'scripts'))

from conventions import NEW_CODE_RULES, source_findings

MADE = re.compile(r'\.(?:g|freezed|gr|gen|mocks)\.dart$')
FIXES = re.compile(r'\b(?:fix(?:ed|es)?|bug|wrong|stale|crash\w*|missing|still|never|instead|no longer|again|broken|lost|twice|overflow\w*|cut off|hidden)\b', re.I)


def git(folder, *args, **options):
    return subprocess.run(['git', '-C', str(folder), *args], capture_output=True, text=True, **options)


def commits(history, since, most_files, most_lines):
    shown = git(history, 'log', f'--since={since}', '--no-merges', '--format=@%H%x09%s', '--numstat').stdout
    for part in shown.split('@')[1:]:
        head, *rows = [line for line in part.splitlines() if line.strip()]
        sha, _, subject = head.partition('\t')
        files = [row.split('\t') for row in rows if row.count('\t') == 2]
        code = [(int(more), int(less), name) for more, less, name in files if name.startswith('lib/') and name.endswith('.dart') and not MADE.search(name) and more.isdigit()]
        if code and FIXES.search(subject) and len(code) <= most_files and sum(more + less for more, less, _ in code) <= most_lines:
            yield {'sha': sha, 'subject': subject, 'files': [name for *_, name in code], 'tests': [name for *_, name in files if name.startswith('test/')]}


def node(copy, script, *args, timeout=600):
    done = subprocess.run(['node', str(PLUGIN / 'mcp' / script), *args], cwd=copy, capture_output=True, text=True, timeout=timeout)
    return done.stdout


def errors_in(copy):
    return set(re.findall(r'^ *error • (.*?) • (lib/\S+?):', node(copy, 'analyze.mjs'), re.M))


def rules_in(copy, files):
    return Counter((hit['rule'], hit['message']) for hit in source_findings(copy, [name for name in files if (copy / name).is_file()]) if hit['rule'] in NEW_CODE_RULES)


def tests_in(copy, wanted=()):
    told = node(copy, 'run-tests.mjs', '--json', *wanted)
    try:
        return json.loads(told[told.index('{'):])
    except ValueError:
        return {'isGood': None, 'text': told[-300:]}


def noticed(copy, fault, known_errors, known_rules):
    found = {}
    if errors_in(copy) - known_errors:
        found['analyzer'] = True
    if rules_in(copy, fault['files']) - known_rules:
        found['conventions'] = True
    chosen = [name for name in node(copy, 'run-tests.mjs', '--list').splitlines() if name.startswith('test/')]
    others = [name for name in chosen if name not in fault['tests']]
    if others and tests_in(copy, others)['isGood'] is False:
        found['tests that were there'] = True
    own = [name for name in fault['tests'] if name.endswith('_test.dart') and (copy / name).is_file()]
    if own and tests_in(copy, own)['isGood'] is False:
        found['tests written with the fix'] = True
    return found


def main():
    parser = argparse.ArgumentParser(description='Put mistakes that a real project has fixed back into a copy of it, one at a time, and count what notices them.')
    parser.add_argument('history', type=Path, help='The project whose history is read. It is never changed')
    parser.add_argument('copy', type=Path, help='A copy of it with a git of its own and a clean tree, which gets the mistakes')
    parser.add_argument('--since', default='1 month ago')
    parser.add_argument('--most', type=int, default=30)
    parser.add_argument('--files', type=int, default=3)
    parser.add_argument('--lines', type=int, default=40)
    parser.add_argument('--out', type=Path, default=ROOT / 'benchmark/out/known-faults.json')
    args = parser.parse_args()
    own = git(args.copy, 'rev-parse', '--show-toplevel').stdout.strip()
    if args.copy.resolve() == args.history.resolve() or not own or Path(own).resolve() != args.copy.resolve() or git(args.copy, 'status', '--porcelain').stdout.strip():
        sys.exit('The copy has to be another folder than the project, with a git of its own and nothing uncommitted in it.')
    known_errors, results = errors_in(args.copy), []
    for fault in commits(args.history, args.since, args.files, args.lines):
        if len(results) == args.most:
            break
        patch = git(args.history, 'show', '--format=', fault['sha'], '--', *fault['files']).stdout
        if not patch or git(args.copy, 'apply', '-R', '--check', '-', input=patch).returncode:
            continue
        known_rules = rules_in(args.copy, fault['files'])
        git(args.copy, 'apply', '-R', '-', input=patch)
        try:
            found = noticed(args.copy, fault, known_errors, known_rules)
        finally:
            git(args.copy, 'checkout', '-q', '--', '.')
            git(args.copy, 'clean', '-fdq', 'lib')
        results.append({**fault, 'noticed': sorted(found)})
        print(f"{len(results):3} {', '.join(sorted(found)) or 'nothing'}", flush=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1))
    counts = Counter(name for result in results for name in result['noticed'])
    before = sum(bool(set(result['noticed']) - {'tests written with the fix'}) for result in results)
    print(f"\n{len(results)} mistakes of real work put back. Noticed without the test of their own fix: {before}. By {', '.join(f'{name}: {count}' for name, count in counts.most_common()) or 'nothing'}.")


if __name__ == '__main__':
    main()

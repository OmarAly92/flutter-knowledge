import argparse
import datetime
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HOME = Path.home() / '.claude/projects'
OWN = {path.name for path in (Path(__file__).resolve().parents[1] / 'plugins/flutter-knowledge/skills').iterdir()}
VERSION = re.compile(r'/flutter-knowledge/(\d+\.\d+\.\d+)/')
OURS = re.compile(r'^mcp__.*flutter[-_]knowledge.*__(\w+)$')
LONGEST = 3600
BY_HAND = {
    'tests by hand': r'\bflutter test\b',
    'analysis by hand': r'\b(?:flutter|dart) analyze\b',
    'builds and starts by hand': r'\bflutter (?:run|build)\b|\bxcodebuild\b',
    'pictures put together by hand': r'Image\.new\([\s\S]*\.paste\(',
    'files moved by hand with their imports': r'\bmv\s[^\n;|&]*\blib/[\s\S]*(?:\bsed\s+-\S*i|\.replace\()',
    'simulator by hand': r'\bsimctl\b|\badb\b',
}
SCRIPTS = {'sheet.py': r'visual-verification/scripts/sheet\.py', 'capture_html.py': r'capture_html\.py', 'compare.py': r'compare\.py', 'review.py': r'flutter-review/scripts/review\.py', 'move.mjs': r'mcp/move\.mjs'}
STEPS = {'fit': r'^fit', 'states': r'^states\b', 'match': r'^match\b', 'explore': r'^explore\b', 'two people': r'^as\s+[^:]+:', 'fake': r'^fake\b', 'look': r'^look$'}
REFUSED = re.compile(r'^\w+ failed: |^Step \d+, `', re.M)
STOPPED = re.compile(r'flutter-knowledge convention\(s\) that the last commit did not|Dart analysis found \d+ error')
REFERENCE = re.compile(r'skills/([\w-]+/references/[\w./-]+?\.md)')


class Use:
    def __init__(self):
        self.sessions, self.requests, self.output = set(), 0, 0
        self.took, self.steps, self.refused, self.skills, self.references = defaultdict(list), Counter(), Counter(), Counter(), Counter()
        self.turns = self.stops = 0


def when(text):
    return datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def kind_of(name, given):
    ours = OURS.match(name)
    if ours:
        return ours[1]
    if name != 'Bash':
        return None
    command = given.get('command', '')
    return next((label for label, form in {**SCRIPTS, **BY_HAND}.items() if re.search(form, command)), None)


def text_of(content):
    return content if isinstance(content, str) else '\n'.join(part.get('text', '') for part in content or [] if isinstance(part, dict))


def read(path, since, uses):
    version, waiting, seen = None, {}, set()
    for line in path.open(errors='replace'):
        found = VERSION.findall(line)
        version = max(found, key=lambda one: tuple(map(int, one.split('.')))) if found and version is None else version
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        at, message = entry.get('timestamp'), entry.get('message') or {}
        if version is None or not at or at < since:
            continue
        use = uses[version]
        use.sessions.add(path)
        usage = message.get('usage')
        if usage and message.get('id') not in seen:
            seen.add(message.get('id'))
            use.requests += 1
            use.output += usage.get('output_tokens') or 0
        content = message.get('content')
        if entry.get('type') == 'user' and isinstance(content, str) and not entry.get('isMeta'):
            use.turns += 1
        if STOPPED.search(line) and '"stop_hook' in line.lower():
            use.stops += 1
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict):
                continue
            given = part.get('input') or {}
            if part.get('type') == 'tool_use':
                use.references.update({name for name in REFERENCE.findall(json.dumps(given)) if name.split('/')[0] in OWN})
                if part['name'] == 'Skill':
                    name = f"{given.get('skill', '')}".split(':')[-1]
                    use.skills[name if name in OWN else 'any other'] += 1
                kind = kind_of(part['name'], given)
                if kind and not given.get('run_in_background'):
                    waiting[part['id']] = (kind, when(at))
                for step in given.get('steps', []) if kind == 'drive_app' else []:
                    use.steps.update(name for name, form in STEPS.items() if isinstance(step, str) and re.search(form, re.sub(r'^as\s+[^:]+:\s*', '', step, flags=re.I) if name != 'two people' else step, re.I))
            elif part.get('type') == 'tool_result' and part.get('tool_use_id') in waiting:
                kind, start = waiting.pop(part['tool_use_id'])
                use.took[kind].append(min(LONGEST, when(at) - start))
                use.refused[kind] += bool(REFUSED.search(text_of(part.get('content'))))


def table(title, rows, versions):
    lines = [title, f"{'':42}{''.join(f'{version:>16}' for version in versions)}"]
    return '\n'.join([*lines, *(f"{name:42}{''.join(f'{cell:>16}' for cell in cells)}" for name, cells in rows)])


def report(uses, most):
    versions = sorted(uses, key=lambda version: tuple(map(int, version.split('.'))))[-most:]
    shown = [uses[version] for version in versions]
    per = lambda use, count: f'{1000 * count / max(1, use.requests):.1f}'
    kinds = [kind for kind, _ in sum((Counter({kind: len(took) for kind, took in use.took.items()}) for use in shown), Counter()).most_common()]
    waited = lambda use, kind: f"{len(use.took[kind])} x {statistics.median(use.took[kind]):.1f} s" if use.took[kind] else '-'
    share = lambda use, kind: f'{100 * use.refused[kind] / len(use.took[kind]):.0f} %' if use.took[kind] else '-'
    parts = [
        table('Sessions', [('sessions', [len(use.sessions) for use in shown]), ('requests', [use.requests for use in shown]), ('output tokens a request', [round(use.output / max(1, use.requests)) for use in shown])], versions),
        table('Calls and their median wait', [(kind, [waited(use, kind) for use in shown]) for kind in kinds], versions),
        table('Minutes of waiting per 1,000 requests', [(kind, [per(use, sum(use.took[kind]) / 60) for use in shown]) for kind in kinds], versions),
        table('Calls that were turned down', [(kind, [share(use, kind) for use in shown]) for kind in kinds if any(use.refused[kind] for use in shown)], versions),
        table('Steps of drive_app per 1,000 requests', [(name, [per(use, use.steps[name]) for use in shown]) for name in STEPS], versions),
        table('Skills loaded', [(name, [use.skills[name] for use in shown]) for name, _ in sum((use.skills for use in shown), Counter()).most_common(24)], versions),
        table('References opened', [(name, [use.references[name] for use in shown]) for name, _ in sum((use.references for use in shown), Counter()).most_common(40)], versions),
    ]
    return '\n\n'.join(parts)


def main():
    parser = argparse.ArgumentParser(description='Count how the plugin was used in the real sessions of this computer, by version. It prints numbers only, no names, paths or texts of a project.')
    parser.add_argument('--since', default='', help='Only what happened from this date on, such as 2026-12-20')
    parser.add_argument('--folders', default='', help='Only sessions whose folder name matches this expression')
    parser.add_argument('--versions', type=int, default=4, help='How many of the newest versions to show')
    parser.add_argument('--home', type=Path, default=HOME, help='Where the transcripts are')
    args = parser.parse_args()
    uses = defaultdict(Use)
    for path in sorted(args.home.glob('*/**/*.jsonl')):
        if re.search(args.folders, path.relative_to(args.home).parts[0]) and datetime.datetime.fromtimestamp(path.stat().st_mtime).isoformat() >= args.since:
            read(path, args.since, uses)
    if not uses:
        sys.exit('No session here has used the plugin.')
    print(report(uses, args.versions))


if __name__ == '__main__':
    main()

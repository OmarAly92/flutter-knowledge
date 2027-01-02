import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from checks import has_tokens, print_findings, token_findings
from conventions import NEW_CODE_RULES, linked_findings, text_findings
from dart_source import GENERATED_SUFFIXES, read_source, scan_dart

OLDER_VERSIONS = ('HEAD', 'MERGE_HEAD', 'REBASE_HEAD', 'CHERRY_PICK_HEAD')


def enforced_findings(project, relative, text, tokens, facts=None):
    code, _ = scan_dart(text)
    hits = text_findings(relative, text, facts=facts) + linked_findings(project, relative, text) + print_findings(relative, code) + token_findings(relative, text, tokens)
    return [hit for hit in hits if 'line' in hit and (hit['severity'] == 'blocking' or hit['rule'] in NEW_CODE_RULES)]


def git(project, *args, data=None, env=None):
    return subprocess.run(['git', '-c', 'core.quotePath=false', *args], cwd=project, input=data, env=env,
                          capture_output=True, check=True, timeout=20).stdout


def has_commits(project):
    return subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'HEAD'], cwd=project, capture_output=True, timeout=20).returncode == 0


def renames_from_head(project):
    untracked = git(project, 'ls-files', '--others', '--exclude-standard', '-z', '--', 'lib/*.dart').split(b'\0')[:-1]
    index = project / os.fsdecode(git(project, 'rev-parse', '--git-path', 'index')).strip()
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / 'index'
        env = {**os.environ, 'GIT_INDEX_FILE': str(copy)}
        if index.is_file():
            shutil.copyfile(index, copy)
        if untracked:
            git(project, 'add', '--intent-to-add', '--', *untracked, env=env)
        return os.fsdecode(git(project, 'diff', '--name-status', '-z', '--find-renames', '--relative', 'HEAD', '--', 'lib/*.dart', env=env))


def older_names(names, files):
    older = {path: {path} for path in files}
    fields = iter(names.split('\0')[:-1])
    for status in fields:
        old = next(fields)
        new = next(fields) if status[0] in 'RC' else old
        older.setdefault(new, set()).update((old, new))
    return older


def older_texts(project, names):
    wanted = [(path, f'{version}:./{old}') for version in OLDER_VERSIONS for path, older in names.items() for old in sorted(older)
              if '\n' not in old and not old.endswith(GENERATED_SUFFIXES)]
    objects = git(project, 'cat-file', '--batch', data=os.fsencode(''.join(name + '\n' for _, name in wanted)))
    cursor = 0
    for path, _ in wanted:
        end = objects.index(b'\n', cursor)
        size = objects[cursor:end].rsplit(b' ', 1)[-1]
        cursor = end + 1
        if size.isdigit():
            yield path, objects[cursor:cursor + int(size)].decode('utf-8', 'replace')
            cursor += int(size) + 1


def squeeze(text):
    return re.sub(r',([)\]}])', r'\1', re.sub(r'\s+', '', text))


def statement(rows, code_rows, line):
    depth, end = 0, line - 1
    while end < len(rows):
        depth += sum((char in '([{') - (char in ')]}') for char in code_rows[end])
        end += 1
        if depth <= 0:
            break
    return squeeze(''.join(rows[line - 1:end]))


def told(hit):
    return {name: value for name, value in hit.items() if name != 'declared'}


def place(hit):
    return hit['path'], hit['line'], hit['rule']


def kind(hit):
    return hit['rule'], hit['message']


def new_findings(project, files, facts=None):
    facts = facts or {}
    sources = {path: read_source(project / path) for path in files if path.startswith('lib/')}
    if not sources:
        return []
    tokens = has_tokens(project)
    found = [hit for path, text in sources.items() for hit in enforced_findings(project, path, text, tokens, facts.get(path))]
    found.sort(key=place)
    if not found or not has_commits(project):
        return [told(hit) for hit in found]
    added = Counter(map(kind, found))
    older = {}
    for path, text in older_texts(project, older_names(renames_from_head(project), sources)):
        added.subtract(map(kind, enforced_findings(project, path, text, tokens)))
        older.setdefault(path, []).append(squeeze(text))
    everywhere = [text for texts in older.values() for text in texts]
    candidates = [hit for hit in found if added[kind(hit)] > 0 and not (hit.get('declared') and any(squeeze(hit['declared']) in text for text in everywhere))]
    rows = {path: (sources[path].split('\n'), scan_dart(sources[path])[0].split('\n')) for path in {hit['path'] for hit in candidates}}

    def familiar(hit):
        source = statement(*rows[hit['path']], hit['line'])
        return any(source in text for text in older.get(hit['path'], [])), any(source in text for text in everywhere)

    new = []
    for hit in sorted(candidates, key=familiar):
        if added[kind(hit)] > 0:
            added[kind(hit)] -= 1
            new.append(told(hit))
    return sorted(new, key=place)


def main():
    parser = argparse.ArgumentParser(description='Report the convention violations that the last commit did not have.')
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--facts', choices=['-'], help='Read what the analyzer knows of the files from the standard input')
    parser.add_argument('files', nargs='*')
    args = parser.parse_args()
    print(json.dumps(new_findings(args.project.resolve(), args.files, json.load(sys.stdin) if args.facts else None)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

import argparse
import filecmp
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote, unquote

FOLDER = '.flutter-knowledge'
CONFIG = FOLDER + '/config.yaml'
OLDER_CONFIG = 'flutter-knowledge.yaml'
OLDER_REPORTS = 'docs/design'
REPORTS = ('verification.md', 'verification', 'theme-mapping.md', 'evidence', 'source-cache')
MOVES = {OLDER_CONFIG: CONFIG, **{f'{OLDER_REPORTS}/{name}': f'{FOLDER}/design/{name}' for name in REPORTS}}
SKILLS = Path(__file__).resolve().parents[2]
SKIPPED = {'.git', '.dart_tool', 'build', 'node_modules', 'Pods', '.gradle', '.symlinks', 'logs'}
PRIVATE = re.compile(r'(?:^|/)(?:\.env[^/]*|env[^/]*\.json|[^/]*\.(?:properties|jks|keystore|p8|p12|pem|key))$')
FOR_AGENTS = ('CLAUDE*.md', 'AGENTS*.md', 'GEMINI*.md', '.claude/*.md', '.claude/agents/**/*.md', '.claude/commands/**/*.md', '.claude/rules/**/*.md', '.claude/skills/**/*.md', '.cursor/rules/**/*')
MOST_BYTES = 3_000_000
WORDS = (b'flutter-knowledge.yaml', b'verification', b'theme-mapping', b'evidence', b'source-cache', b'docs/*', b'docs/design/*')
PIECE = r'(?:verification(?:\.md)?|theme-mapping\.md|evidence|source-cache)'
NEEDLE = re.compile(rf'(?:design/{PIECE}|flutter-knowledge\.yaml)(?![\w-])')
IN_PATH = frozenset('_./~%@+-')
AFTER = re.compile(r'[\w./%@+-]*')
IN_BRANCH = re.compile(r'/(?:blob|tree|raw|edit)/(?![0-9a-f]{7,40}/)')
LOOSE = re.compile(r'(?:^|/)(?:design/(?:(?:verification|theme-mapping)\.md|(?:verification|evidence|source-cache)/)|flutter-knowledge\.yaml)')
IN_STRING = re.compile(rf'(?:^|/)(?:design/{PIECE}|flutter-knowledge\.yaml)(?:/|$)')
SPLIT = re.compile(rf"""['"](?:[^'"\n]*/)?design['"]\s*[,/]\s*['"]{PIECE}(?![\w-])[^'"\n]*['"]""")
GLOB = re.compile(r'(?<![\w*])[\w./-]*docs/(?:design/)?\*[\w./*-]*')
LINK = re.compile(r'(\]\()(<[^>\n]+>|[^)\s]+)([^)\n]*\))|(^\[[^\]\n]+\]:\s*)(\S+)()|(\b(?:src|href)=")([^"\n]+)(")', re.M)
IN_CODE = re.compile(r'(?<!`)(`)([^`\s]+/[^`\s]*\.\w+|[\w-]+\.(?:css|html|json|png|svg|md))(`)(?!`)')
IN_REPORT = re.compile(r'(?<![\w/.%~$}>@`(<"\[-])()((?:\.{1,2}/)*\w[\w%+@-]*(?:[./][\w%+@-]+)*\.\w{2,5})()(?![\w/`"\]-])')
HERE = re.compile(r'\b(?:this|the same) folder\b|\b(?:copied|kept|saved|stored) here\b|\bnext to this\b', re.I)
SETTINGS = re.compile(r'(?:^|/)\.claude/settings[^/]*\.json$')
UNFINISHED = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply')
MOST_LINES = 12


class FolderError(ValueError):
    pass


def config_path(project):
    return next((project / name for name in (CONFIG, OLDER_CONFIG) if (project / name).exists()), project / CONFIG)


def report_path(project):
    names = (f'{FOLDER}/design/verification.md', f'{OLDER_REPORTS}/verification.md')
    return Path(next((name for name in names if (project / name).exists()), names[0]))


def git(folder, *args):
    try:
        done = subprocess.run(['git', '-c', 'core.quotePath=false', *args], cwd=folder, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode('utf-8', 'surrogateescape') if done.returncode == 0 else None


def older_pieces(project):
    return [old for old in MOVES if os.path.lexists(project / old)]


def check_places(project):
    pieces = [Path(old) for old in older_pieces(project)]
    places = [Path(FOLDER), Path(FOLDER, 'design'), *(place for piece in pieces for place in (piece, *piece.parents, Path(MOVES[piece.as_posix()])))]
    for name in places:
        if name.parts and (project / name).is_symlink():
            raise FolderError(f'{name.as_posix()} is a symlink, so move what is in it by hand')
    folder = git(project, 'rev-parse', '--absolute-git-dir')
    if pieces and folder and (git(project, 'ls-files', '--unmerged') or any((Path(folder.strip()) / name).exists() for name in UNFINISHED)):
        raise FolderError('a merge or rebase is not finished here, so move the files after it')
    if (project / FOLDER).exists() and not (project / FOLDER).is_dir():
        raise FolderError(f'{FOLDER} is a file, so there is no place for the folder')


def files_in(path):
    return [path] if path.is_file() or path.is_symlink() else sorted(item for item in path.rglob('*') if item.is_file() or item.is_symlink())


def same(one, other):
    return one.is_file() and other.is_file() and filecmp.cmp(one, other, shallow=False)


def plan(project):
    moves, copies, conflicts = [], [], []
    for old in older_pieces(project):
        source, target = project / old, project / MOVES[old]
        if not os.path.lexists(target):
            moves.append((old, MOVES[old]))
            continue
        for file in files_in(source):
            inside = file.relative_to(source).as_posix()
            pair = (old, MOVES[old]) if inside == '.' else (f'{old}/{inside}', f'{MOVES[old]}/{inside}')
            place = project / pair[1]
            if place.exists() and file.exists() and place.samefile(file):
                raise FolderError(f'{pair[1]} only leads to {pair[0]}, so move what is in it by hand')
            kind = moves if not os.path.lexists(place) else copies if same(file, place) or file.name == '.DS_Store' else conflicts
            kind.append(pair)
    return moves, copies, conflicts


def move(project, old, new):
    source, target = project / old, project / new
    target.parent.mkdir(parents=True, exist_ok=True)
    tracked = git(project, 'ls-files', '--', old)
    if not tracked or git(project, 'mv', '--', old, new) is None:
        os.rename(source, target)


def remove_copy(project, old):
    if not git(project, 'ls-files', '--', old) or git(project, 'rm', '-q', '--force', '--', old) is None:
        (project / old).unlink()


def remove_empty(project, moved):
    pieces = [path for old in MOVES for path, _, _ in os.walk(project / old, topdown=False) if not (project / old).is_symlink()]
    parents = {project / parent for old in moved for parent in Path(old).parents if parent.parts}
    for folder in [*pieces, *sorted(parents, reverse=True)]:
        try:
            os.rmdir(folder)
        except OSError:
            continue


def older_name(name):
    return next((MOVES[old] + name[len(old):] for old in MOVES if name == old or name.startswith(f'{old}/')), None)


def ignored_files(project, places):
    found = git(project, 'ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--', *places) if places else None
    return {name for name in (found or '').split('\0') if name}


def keep_ignored(project, before, moves):
    still = ignored_files(project, [FOLDER])
    seen = {older_name(name) for name in before if any(name == old or name.startswith(f'{old}/') for old, _ in moves)} - still
    if not seen:
        return []
    others = {relative(path, project) for path in files_in(project / FOLDER)} - seen - still
    shared = {parent.as_posix() for name in others for parent in Path(name).parents} | {FOLDER, '.'}
    rules = set()
    for name in seen:
        whole = next((parent.as_posix() + '/' for parent in reversed(Path(name).parents) if parent.as_posix() not in shared), name)
        rules.add(re.sub(r'([\\*?\[ ])', r'\\\1', whole[len(FOLDER):]))
    file = project / FOLDER / '.gitignore'
    text = file.read_text(encoding='utf-8') if file.is_file() else ''
    with file.open('w', encoding='utf-8', newline='') as stream:
        stream.write(text + ('\n' if text and not text.endswith('\n') else '') + ''.join(f'{rule}\n' for rule in sorted(rules)))
    return sorted(rules)


def own_skills():
    try:
        known = (SKILLS / 'flutter-knowledge/SKILL.md').read_text(encoding='utf-8')
    except OSError:
        known = ''
    names = {folder.name for folder in SKILLS.iterdir() if f'`{folder.name}`' in known} | {'flutter-knowledge', 'flutter-init'}
    return re.compile(rf'(?:^|/)skills/(?:{"|".join(map(re.escape, sorted(names)))})/')


def files_with_text(top, project):
    listed = git(top, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
    if listed is None:
        for folder, folders, files in os.walk(project):
            folders[:] = [name for name in folders if name not in SKIPPED]
            yield from (Path(folder) / name for name in files)
        return
    yield from (top / name for name in listed.split('\0') if name)
    yield from (path for folder in (FOLDER + '/design', OLDER_REPORTS) for path in (project / folder).rglob('*.md'))
    yield from (path for folder in {project, top} for pattern in FOR_AGENTS for path in folder.glob(pattern))


def text_files(top, project):
    records = [project / FOLDER / name for name in ('logs', 'design/evidence', 'design/source-cache')]
    skills = own_skills()
    for path in sorted(set(files_with_text(top, project))):
        name = path.relative_to(top).as_posix()
        if PRIVATE.search(name) or skills.search(name) or path.suffix != '.md' and not path.is_symlink() and any(inside(path, folder) for folder in records):
            continue
        try:
            if path.is_symlink() and not path.exists():
                yield path, None
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MOST_BYTES:
                continue
            data = path.read_bytes()
            if b'\0' not in data[:8000] and any(word in data for word in WORDS) and inside(path.resolve(), top):
                yield path, data.decode('utf-8')
        except (OSError, UnicodeDecodeError):
            continue


def inside(path, folder):
    return path == folder or folder in path.parents


def is_there(path):
    return os.path.lexists(path)


def normal(folder, name):
    return Path(os.path.normpath(folder / os.path.expanduser(unquote(name))))


def relative(path, folder):
    return Path(os.path.relpath(path, folder)).as_posix()


def written_like(name, new):
    encoded = set(unquote(''.join(re.findall(r'(?:%[0-9A-Fa-f]{2})+', name))))
    return ''.join(quote(char, safe='') if char in encoded else char for char in new)


def pattern_of(glob):
    signs = {'**/': '(?:.*/)?', '**': '.*', '*': '[^/]*'}
    parts = re.split(r'(\*\*/|\*\*|\*)', re.sub(r'^\.?/', '', glob))
    return re.compile(''.join(signs.get(part, re.escape(part)) for part in parts) + ('.*' if glob.endswith('/') else ''))


class Paths:
    def __init__(self, project, top):
        self.project = project
        self.top = top
        self.folder = '' if project == top else relative(project, top) + '/'
        self.unclear = []
        self.gone = [old for old in MOVES if not is_there(project / old) and is_there(project / MOVES[old])]
        self.older = re.compile(rf'(?:^|/)({"|".join(map(re.escape, self.gone))})(?=/|$)')
        self.moved = [old + relative(file, project)[len(MOVES[old]):] for old in self.gone for file in files_in(project / MOVES[old])]

    def new_place(self, path):
        for old in self.gone:
            if inside(path, self.project / old):
                return self.project / MOVES[old] / path.relative_to(self.project / old)
        return None

    def older_home(self, file):
        for old, new in MOVES.items():
            if inside(file, self.project / new):
                return (self.project / old / file.relative_to(self.project / new)).parent
        return None

    def place_from(self, file, name):
        new = self.new_place(normal(file.parent, name))
        home = self.older_home(file)
        if new is not None or home is None or is_there(normal(file.parent, name)):
            return new
        there = normal(home, name)
        return self.new_place(there) or (there if is_there(there) else None)

    def links(self, text, file):
        def corrected(match):
            before, target, after = next(match.groups()[at:at + 3] for at in (0, 3, 6) if match.groups()[at] is not None)
            wrapped = target.startswith('<') and target.endswith('>')
            name, mark, anchor = (target[1:-1] if wrapped else target).partition('#')
            if not name or re.match(r'[a-z][\w+.-]*:|/', name, re.I):
                return match[0]
            place = self.place_from(file, name)
            if place is None:
                return match[0]
            new = written_like(name, relative(place, file.parent)) + ('/' if name.endswith('/') else '') + mark + anchor
            return before + (f'<{new}>' if wrapped else new) + after
        return LINK.sub(corrected, text)

    def names(self, text, file):
        def corrected(match):
            if any(is_there(normal(folder, match[2])) for folder in (self.project, file.parent, self.top)):
                return match[0]
            place = self.place_from(file, match[2])
            return match[1] + relative(place, self.project) + match[3] if place and is_there(place) and inside(place, self.project) else match[0]
        text = IN_CODE.sub(corrected, text)
        return IN_REPORT.sub(corrected, text) if self.older_home(file) or inside(file, self.project / OLDER_REPORTS) else text

    def apps_above(self, file):
        return [folder for folder in file.parents if inside(folder, self.top) and (folder / 'pubspec.yaml').is_file()]

    def is_kept(self, place):
        return is_there(place) or any(is_there(one) and any(one.as_posix().endswith(f'/{old}') for old in MOVES) for one in place.parents)

    def beginning(self, text, at, least):
        start = at
        while start > least and (text[start - 1].isalnum() or text[start - 1] in IN_PATH):
            start -= 1
        whole = text.rfind(self.folder, max(least, start - len(self.folder)), at) if self.folder else -1
        return self.beginning(text, whole, least) if 0 <= whole < start else start

    def mentions(self, text, file):
        parts, end = [], 0
        for match in NEEDLE.finditer(text):
            if match.start() < end:
                continue
            start = self.beginning(text, match.start(), end)
            start += text[start] == '@'
            token = (text[start:match.end()] + AFTER.match(text, match.end())[0]).rstrip('.')
            new = self.mention(token, text[max(0, start - 1):start], file)
            if new:
                parts += [text[end:start], new]
                end = start + len(token)
            elif new is None and file.suffix != '.jsonl':
                self.unclear.append((file, text.count('\n', 0, start) + 1, ('$' if text[start - 1:start] == '$' else '') + token))
        return ''.join(parts) + text[end:]

    def mention(self, token, lead, file):
        if token.startswith('//'):
            return None if IN_BRANCH.search(token) else ''
        rules, rooted = file.name == '.gitignore', lead == '$' or token.startswith('/')
        name = (token.partition('/')[2] if lead == '$' else token).lstrip('/')
        if f'{FOLDER}/' in name or rules and '/' not in name.rstrip('/'):
            return ''
        apps = self.apps_above(file)
        folders = [file.parent] if rules else [*apps, self.top, *([self.project.parent] if self.project in apps else [])]
        if not (rules or rooted) or name.startswith('..'):
            folders.insert(0, file.parent)
        for place in [*([normal(self.top, token)] if token[0] in '/~' else []), *(normal(folder, name) for folder in folders)]:
            if self.is_kept(place):
                return ''
            new = self.new_place(place)
            if new is not None:
                return self.renamed(token, name, new, file)
        if rules or apps and self.project not in apps:
            return ''
        loose = IN_STRING if lead and lead in '$}>)\'"' else LOOSE
        return None if loose.search(name) and any(old.split('/')[-1] in name for old in self.gone) else ''

    def renamed(self, token, name, new, file):
        found = self.older.search(token)
        if found:
            return token[:found.start(1)] + MOVES[found[1]] + token[found.end(1):]
        if file.name.startswith('.git'):
            return '' if file.name == '.gitignore' else None
        return token[:len(token) - len(name)] + written_like(name, relative(new, file.parent))

    def puzzles(self, text, file):
        apps = self.apps_above(file)
        if file.name == '.gitignore' or file.suffix == '.jsonl' or apps and self.project not in apps:
            return
        for match in (*SPLIT.finditer(text), *(glob for glob in GLOB.finditer(text) if self.covers(glob[0]))):
            self.unclear.append((file, text.count('\n', 0, match.start()) + 1, match[0]))

    def covers(self, glob):
        pattern = pattern_of(glob)
        return any(pattern.fullmatch(name) or pattern.fullmatch(self.folder + name) for name in self.moved)

    def corrected(self, text, file):
        if file.suffix.lower() in ('.md', '.mdx', '.html'):
            text = self.links(text, file)
        if file.suffix.lower() == '.md' and self.apps_above(file)[:1] == [self.project]:
            text = self.names(text, file)
        text = self.mentions(text, file)
        self.puzzles(text, file)
        return text


def correct_paths(project, top):
    paths = Paths(project, top)
    changed, words = [], []
    if not paths.gone:
        return changed, words, []
    for file, text in text_files(top, project):
        if text is None:
            paths.unclear += [(file, 1, os.readlink(file))] if paths.place_from(file, os.readlink(file)) else []
            continue
        new = paths.corrected(text, file)
        if new != text and SETTINGS.search(file.as_posix()):
            paths.unclear.append((file, 1, OLDER_REPORTS))
        elif new != text:
            try:
                with file.open('w', encoding='utf-8', newline='') as stream:
                    stream.write(new)
                changed.append(file)
            except OSError as error:
                paths.unclear.append((file, 1, f'{OLDER_REPORTS} ({error.strerror})'))
        if file.suffix == '.md' and paths.older_home(file):
            words += [(file, number, line.strip()) for number, line in enumerate(new.split('\n'), 1) if HERE.search(line)]
    return changed, words, paths.unclear


def is_ignored(project, name):
    return git(project, 'check-ignore', '-q', '--no-index', name) is not None


def shown(paths, project, most=12):
    names = [relative(path, project) for path in paths]
    return ', '.join(names[:most]) + (f' and {len(names) - most} more' if len(names) > most else '')


def counted(project, moves):
    whole, parts = [], Counter()
    for old, new in moves:
        if old in MOVES:
            count = len(files_in(project / new)) if (project / new).is_dir() else 0
            whole.append(f'{old} to {new}' + (f' ({count} files)' if count else ''))
        else:
            parts[next(name for name in MOVES if old.startswith(name + '/'))] += 1
    return whole + [f'{count} files of {name}/ to {MOVES[name]}/' for name, count in parts.items()]


def run(project, check):
    if not (project / 'pubspec.yaml').is_file():
        raise FolderError(f'{project} has no pubspec.yaml')
    check_places(project)
    repository = (git(project, 'rev-parse', '--show-toplevel') or '').strip()
    top = Path(repository or project).resolve()
    if not inside(project, top):
        top = project
    moves, copies, conflicts = plan(project)
    if check:
        for old, new in [*moves, *copies, *conflicts]:
            print(f'{old} belongs in {new}')
        if not (moves or copies or conflicts):
            print(f'Nothing to move: the files of the plugin are in {FOLDER}/.')
        return 1 if moves or copies or conflicts else 0
    ignored = ignored_files(project, older_pieces(project))
    for old, new in moves:
        move(project, old, new)
    for old, _ in copies:
        remove_copy(project, old)
    remove_empty(project, [old for old, _ in (*moves, *copies)])
    changed, words, unclear = correct_paths(project, top)
    rules = keep_ignored(project, ignored, moves)
    for line in counted(project, moves):
        print(f'Moved {line}')
    if copies:
        print(f'Removed {len(copies)} older {"copy" if len(copies) == 1 else "copies"} of a file that is in {FOLDER}/ too')
    if changed:
        print(f'Corrected the paths in {len(changed)} {"file" if len(changed) == 1 else "files"}: {shown(changed, project)}')
    if not (moves or copies or changed or conflicts):
        print(f'Nothing to move: the files of the plugin are in {FOLDER}/.')
    if moves and (project / OLDER_REPORTS).is_dir() and {path.name for path in (project / OLDER_REPORTS).iterdir()} - {'.DS_Store'}:
        print(f'{OLDER_REPORTS}/ keeps the designs themselves, which are the project\'s own')
    if rules:
        print(f'{FOLDER}/.gitignore keeps out what git ignored in the older place: {", ".join(rules)}')
    if moves and OLDER_CONFIG not in ignored and is_ignored(project, CONFIG):
        print(f'git ignores {FOLDER}/ here: add `!{FOLDER}/` to .gitignore, or the configuration is missing in the next clone')
    for old, new in conflicts:
        print(f'Both {old} and {new} are there and differ: bring what is only in the older one over, then delete it')
    for file, line, token in unclear[:MOST_LINES]:
        print(f'Look at {relative(file, project)}:{line}: `{token}` seems to name a place that moved')
    if len(unclear) > MOST_LINES:
        print(f'and {len(unclear) - MOST_LINES} more such places: {shown(sorted({file for file, _, _ in unclear[MOST_LINES:]}), project)}')
    for file, line, text in words[:MOST_LINES]:
        print(f'Look at {relative(file, project)}:{line}: it speaks of its older folder: {text[:140]}')
    if repository and (moves or copies or changed):
        print('When this task ends in a commit, commit the move by itself first: mixed with your own changes it would hide them')
    return 1 if conflicts else 0


def main():
    parser = argparse.ArgumentParser(description=f'Move the files of the flutter-knowledge plugin from their older places to {FOLDER}/ and correct every path to them.')
    parser.add_argument('--project', type=Path, default=Path.cwd())
    parser.add_argument('--check', action='store_true', help='Only say what is still in an older place')
    args = parser.parse_args()
    try:
        return run(args.project.resolve(), args.check)
    except (FolderError, OSError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

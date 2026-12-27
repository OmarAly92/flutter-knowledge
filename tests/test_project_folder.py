import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'plugins/flutter-knowledge/skills'
SCRIPT = SKILLS / 'flutter-init/scripts/project_folder.py'
CONFIG = 'schema_version: 1\npackages:\n  state_management: flutter_bloc\n'
REPORT = '''# Design verification

## Trips

| Screen / state | Source and reference PNG | Flutter PNG / diff PNG |
| --- | --- | --- |
| Trips / loaded | [ref](reference/trips.png) | [actual](../../test/feature/trips/goldens/trips.png) [diff](verification/trips_diff.png) |
| Trips / empty | [ref](<reference/trips empty.png>) | [diff](verification/trips%20empty_diff.png "2 %") |
| Trips / second | [ref](reference/trips%20%232.png) | screens/trips.html |

Values come from `screens/trips.html`, the tokens from [the mapping](theme-mapping.md#colors) and `theme-mapping.md`.
The page is https://example.com/docs/design/verification.md and [here](#trips).
'''
OLDER = {
    'pubspec.yaml': 'name: trips\n',
    'flutter-knowledge.yaml': CONFIG,
    'docs/design/verification.md': REPORT,
    'docs/design/verification/trips_diff.png': '\0png',
    'docs/design/verification/trips empty_diff.png': '\0png',
    'docs/design/theme-mapping.md': '# Mapping\n\n`theme.css` and `trips.html` are copied here.\n\n<img src="evidence/buttons.png">\n',
    'docs/design/evidence/buttons.png': '\0png',
    'docs/design/evidence/results.json': '{"actual": "docs/design/evidence/buttons.png", "sha256": "1f"}\n',
    'docs/design/source-cache/trips-dark/manifest.json': '{"source": "../../screens/trips.html"}\n',
    'docs/design/README.md': '# Designs\n\n[Results](verification.md#trips), [tokens](./theme-mapping.md), [picture](verification/trips_diff.png), [brief](trips/trips.md).\nThe evidence is in evidence/buttons.png, the rest in verification.md.\n',
    'docs/design/trips/trips.md': 'Brief. Results in [the report](../verification.md) and `../verification.md`.\n',
    'docs/design/theme.css': ':root{}\n',
    'docs/design/screens/trips.html': '<p>trips</p>\n',
    'docs/design/reference/trips.png': '\0png',
    'docs/design/reference/trips empty.png': '\0png',
    'docs/design/reference/trips #2.png': '\0png',
    'docs/plan/progress.md': '| Trips | [row](../design/verification.md#trips) |\n| Theme | [map](../design/theme-mapping.md) |\n',
    'docs/README.md': '- design/verification.md: results\n- design/trips/trips.md: the brief\n- ![x](design/verification/trips%20empty_diff.png)\n',
    'test/feature/trips/goldens/trips.png': '\0png',
    'lib/core/theme/README.md': 'Each token: [mapping](../../../docs/design/theme-mapping.md), also `docs/design/theme-mapping.md`.\n',
    'lib/icons.dart': "const icon = '$_icons/design/verification_6bf2.svg';\nconst other = 'design/verification-badge.png';\n",
    'tool/compare.py': "OUT = 'docs/design/verification/trips'\nos.makedirs(f'{root}/docs/design/evidence', exist_ok=True)\nREFERENCE = 'docs/design/reference/trips.png'\n",
    'tool/run.sh': 'cat "$ROOT/docs/design/verification.md" ./docs/design/evidence/buttons.png\r\ncp ${APP}/flutter-knowledge.yaml my-flutter-knowledge.yaml\r\n',
    'CLAUDE.md': 'Packages: [flutter-knowledge.yaml](flutter-knowledge.yaml). Reports: docs/design/verification.md, `docs/design/evidence/`.\n@flutter-knowledge.yaml @docs/design/theme-mapping.md\n',
    'CLAUDE.local.md': 'My notes on docs/design/verification.md.\n',
    '.gitignore': 'docs/design/evidence/raw/\nCLAUDE.local.md\n',
    'env.json': '{"PATH": "docs/design/verification.md"}\n',
}
MOVED = {
    '.flutter-knowledge/config.yaml': CONFIG,
    '.flutter-knowledge/design/verification.md': REPORT.replace('(reference/trips.png)', '(../../docs/design/reference/trips.png)')
        .replace('<reference/trips empty.png>', '<../../docs/design/reference/trips empty.png>')
        .replace('(reference/trips%20%232.png)', '(../../docs/design/reference/trips%20%232.png)')
        .replace('screens/trips.html', 'docs/design/screens/trips.html'),
    '.flutter-knowledge/design/verification/trips_diff.png': '\0png',
    '.flutter-knowledge/design/verification/trips empty_diff.png': '\0png',
    '.flutter-knowledge/design/theme-mapping.md': OLDER['docs/design/theme-mapping.md'].replace('`theme.css`', '`docs/design/theme.css`'),
    '.flutter-knowledge/design/evidence/buttons.png': '\0png',
    '.flutter-knowledge/design/evidence/results.json': OLDER['docs/design/evidence/results.json'],
    '.flutter-knowledge/design/source-cache/trips-dark/manifest.json': OLDER['docs/design/source-cache/trips-dark/manifest.json'],
    'docs/design/README.md': '# Designs\n\n[Results](../../.flutter-knowledge/design/verification.md#trips), [tokens](../../.flutter-knowledge/design/theme-mapping.md), [picture](../../.flutter-knowledge/design/verification/trips_diff.png), [brief](trips/trips.md).\nThe evidence is in .flutter-knowledge/design/evidence/buttons.png, the rest in .flutter-knowledge/design/verification.md.\n',
    'docs/design/trips/trips.md': 'Brief. Results in [the report](../../../.flutter-knowledge/design/verification.md) and `.flutter-knowledge/design/verification.md`.\n',
    'docs/plan/progress.md': '| Trips | [row](../../.flutter-knowledge/design/verification.md#trips) |\n| Theme | [map](../../.flutter-knowledge/design/theme-mapping.md) |\n',
    'docs/README.md': '- ../.flutter-knowledge/design/verification.md: results\n- design/trips/trips.md: the brief\n- ![x](../.flutter-knowledge/design/verification/trips%20empty_diff.png)\n',
    'lib/core/theme/README.md': 'Each token: [mapping](../../../.flutter-knowledge/design/theme-mapping.md), also `.flutter-knowledge/design/theme-mapping.md`.\n',
    'tool/compare.py': "OUT = '.flutter-knowledge/design/verification/trips'\nos.makedirs(f'{root}/.flutter-knowledge/design/evidence', exist_ok=True)\nREFERENCE = 'docs/design/reference/trips.png'\n",
    'tool/run.sh': 'cat "$ROOT/.flutter-knowledge/design/verification.md" ./.flutter-knowledge/design/evidence/buttons.png\r\ncp ${APP}/.flutter-knowledge/config.yaml my-flutter-knowledge.yaml\r\n',
    'CLAUDE.md': 'Packages: [.flutter-knowledge/config.yaml](.flutter-knowledge/config.yaml). Reports: .flutter-knowledge/design/verification.md, `.flutter-knowledge/design/evidence/`.\n@.flutter-knowledge/config.yaml @.flutter-knowledge/design/theme-mapping.md\n',
    'CLAUDE.local.md': 'My notes on .flutter-knowledge/design/verification.md.\n',
    '.gitignore': '.flutter-knowledge/design/evidence/raw/\nCLAUDE.local.md\n',
}
REPORTS = {name: text for name, text in OLDER.items() if name == 'pubspec.yaml' or re.match(r'flutter-knowledge\.yaml|docs/design/(?:verification|theme-mapping|evidence|source-cache)\b', name)}


class ProjectFolderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name).resolve() / 'repository'
        self.app = self.top / 'My App'
        self.app.mkdir(parents=True)

    def write(self, files, folder=None):
        for name, text in files.items():
            path = (folder or self.app) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())

    def tree(self, folder=None):
        folder = folder or self.app
        return {path.relative_to(folder).as_posix(): path.read_bytes().decode() for path in folder.rglob('*') if path.is_file() and '.git' not in path.relative_to(folder).parts}

    def assert_tree(self, expected, *without):
        found = self.tree()
        for name in sorted({*found, *expected} - set(without)):
            with self.subTest(name):
                self.assertEqual(found.get(name), expected.get(name))

    def git(self, *args, folder=None):
        done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'core.quotePath=false', *args], cwd=folder or self.top, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self):
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')

    def move(self, *args, code=0, project=None):
        done = subprocess.run([sys.executable, str(SCRIPT), '--project', str(project or self.app), *args], capture_output=True, text=True, cwd=self.top, timeout=60)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        return done.stdout + done.stderr

    def expected(self):
        old = [name for name in OLDER if name == 'flutter-knowledge.yaml' or re.match(r'docs/design/(?:verification|theme-mapping|evidence|source-cache)\b', name)]
        return {**{name: text for name, text in OLDER.items() if name not in old}, **MOVED}

    def test_a_whole_project_moves_and_every_path_still_reaches_its_file(self):
        self.write(OLDER)
        sibling = {'backend/README.md': 'Pictures: `My App/docs/design/evidence/`, [report](<../My App/docs/design/verification.md>).\n', 'other/pubspec.yaml': 'name: other\n',
                   'other/flutter-knowledge.yaml': CONFIG, 'other/CLAUDE.md': 'Packages in `flutter-knowledge.yaml`, results in docs/design/verification.md.\n', 'other/docs/design/verification.md': '# Other\n'}
        self.write(sibling, self.top)
        self.commit()
        self.write({'docs/design/evidence/new.png': '\0new', 'notes.md': 'See docs/design/theme-mapping.md.\n'})
        said = self.move()
        self.assert_tree({**self.expected(), '.flutter-knowledge/design/evidence/new.png': '\0new', 'notes.md': 'See .flutter-knowledge/design/theme-mapping.md.\n'})
        self.assertEqual((self.top / 'backend/README.md').read_text(), 'Pictures: `My App/.flutter-knowledge/design/evidence/`, [report](<../My App/.flutter-knowledge/design/verification.md>).\n')
        self.assertEqual({name: (self.top / name).read_text() for name in sibling if name.startswith('other/')}, {name: text for name, text in sibling.items() if name.startswith('other/')})
        self.assertIn('Moved flutter-knowledge.yaml to .flutter-knowledge/config.yaml\n', said)
        self.assertIn('Moved docs/design/verification to .flutter-knowledge/design/verification (2 files)\n', said)
        self.assertIn('docs/design/ keeps the designs themselves', said)
        self.assertIn('Look at .flutter-knowledge/design/theme-mapping.md:3: it speaks of its older folder', said)
        self.assertTrue(said.strip().split('\n')[-1].startswith('When this task ends in a commit, commit the move by itself first'), said)
        states = self.git('status', '--short', '-uall').split('\n')
        self.assertFalse([line for line in states if line[:2] in (' D', 'D ', 'AD')], states)
        self.assertEqual([line for line in states if line.startswith('??')], ['?? "My App/.flutter-knowledge/design/evidence/new.png"', '?? "My App/notes.md"'])
        self.git('commit', '-qam', 'move')
        self.assertEqual(len(self.git('ls-files', 'My App/.flutter-knowledge').split('\n')), 9)
        before = self.tree()
        again = self.move()
        self.assertIn('Nothing to move', again)
        self.assertNotIn('commit the move', again)
        self.assertEqual(self.tree(), before)

    def test_what_a_script_cannot_judge_is_named_and_left(self):
        left = {
            'tool/make_table.py': "rows.append(f'[{name}](../design/verification.md#{anchor})')\nREPORT = ROOT / 'docs' / 'design' / 'verification.md'\n",
            'tool/shots.dart': "final picture = File('$docs/design/evidence/a.png');\nfinal report = p.join('docs', 'design', 'verification.md');\n",
            '.claude/settings.json': '{"permissions": {"allow": ["Read(docs/design/verification.md)"]}}\n',
            '.gitattributes': 'docs/design/**/*.png filter=lfs\ndocs/design/screens/*.html text\n',
            'README.md': 'The report on https://example.com/a/b/blob/main/docs/design/verification.md, the first one on https://example.com/a/b/blob/3f2a1bc/docs/design/verification.md.\n',
        }
        self.write({**REPORTS, **left})
        self.write({'MAP.md': 'The packages of the app are in `flutter-knowledge.yaml`.\n'}, self.top)
        (self.app / 'docs/latest.md').symlink_to('design/verification.md')
        self.commit()
        named = re.findall(r'^Look at (\S+): `(.+?)`', self.move(), re.M)
        self.assertEqual(sorted(named), sorted([
            ('tool/make_table.py:1', '../design/verification.md'), ('tool/make_table.py:2', "'design' / 'verification.md'"),
            ('tool/shots.dart:1', '$docs/design/evidence/a.png'), ('tool/shots.dart:2', "'design', 'verification.md'"),
            ('.claude/settings.json:1', 'docs/design'), ('.gitattributes:1', 'docs/design/**/*.png'),
            ('README.md:1', '//example.com/a/b/blob/main/docs/design/verification.md'), ('../MAP.md:1', 'flutter-knowledge.yaml'), ('docs/latest.md:1', 'design/verification.md'),
        ]))
        self.assertEqual({name: self.tree()[name] for name in left}, left)

    def test_the_paths_of_other_apps_stay_theirs(self):
        own = {
            'CLAUDE.md': 'Packages in `flutter-knowledge.yaml`, ./docs/design/verification.md and [report](docs/design/verification.md).\n',
            'lib/README.md': 'Report: ../docs/design/verification.md\n',
            'tool/compare.py': "OUT = 'docs/design/evidence'\nCONFIG = './flutter-knowledge.yaml'\n",
            '.gitignore': 'docs/design/evidence/raw/\n',
        }
        for app, other, to_the_app in (('', 'example', '../'), ('mobile', 'legacy/mobile', '../../mobile/')):
            with self.subTest(app or 'at the top'):
                self.top = self.top.parent / f'{other.split("/")[0]}s'
                self.app = self.top / app
                self.write(REPORTS)
                self.write({**REPORTS, **own, 'docs/shared.md': f'The other report: ../{to_the_app}docs/design/verification.md\n'}, self.top / other)
                self.write({'AGENTS.md': f'`{app}{app and "/"}flutter-knowledge.yaml` for the app, `{other}/flutter-knowledge.yaml` and {other}/docs/design/verification.md for the other.\n'}, self.top)
                self.commit()
                self.assertNotIn('seems to name a place', self.move())
                tree = self.tree(self.top)
                self.assertEqual({name: tree[f'{other}/{name}'] for name in {**REPORTS, **own}}, {**REPORTS, **own})
                self.assertEqual(tree[f'{other}/docs/shared.md'], f'The other report: ../{to_the_app}.flutter-knowledge/design/verification.md\n')
                self.assertEqual(tree['AGENTS.md'], f'`{app}{app and "/"}.flutter-knowledge/config.yaml` for the app, `{other}/flutter-knowledge.yaml` and {other}/docs/design/verification.md for the other.\n')
                self.move(project=self.top / other)
                self.assertIn(f'`{other}/.flutter-knowledge/config.yaml` and {other}/.flutter-knowledge/design/verification.md for the other', self.tree(self.top)['AGENTS.md'])

    def test_what_git_ignored_stays_out_of_git(self):
        pictures = ['design/evidence/buttons.png', 'design/evidence/results.json']
        reports = [name for name in MOVED if name.startswith('.flutter-knowledge/design/')]
        cases = {
            'the reports': ({'.gitignore': 'docs/design/\n'}, reports, ['/design/']),
            'a rule beside the older place': ({'docs/design/.gitignore': 'evidence/\n'}, pictures, ['/design/evidence/']),
            'a rule that cannot reach the new place': ({'docs/.gitignore': 'design/evidence/*.png\n'}, pictures[:1], ['/design/evidence/buttons.png']),
            'a pattern': ({'.gitignore': 'docs/**/evidence/\n'}, pictures, ['/design/evidence/']),
            'only on this machine': ({'.git/info/exclude': 'docs/design/evidence/\n'}, pictures, ['/design/evidence/']),
            'the configuration': ({'.gitignore': 'flutter-knowledge.yaml\n'}, ['config.yaml'], ['/config.yaml']),
            'a rule that still holds': ({'.gitignore': '*.png\n'}, ['design/verification/trips_diff.png'], []),
        }
        for number, (reason, (rules, hidden, added)) in enumerate(cases.items()):
            with self.subTest(reason):
                self.top = self.app = self.top.parent / f'ignored{number}'
                self.write({**REPORTS, '.flutter-knowledge/logs/.gitignore': '*\n', '.flutter-knowledge/logs/feedback.md': 'x\n'})
                self.git('init', '-q')
                self.write(rules)
                self.git('add', '-A')
                self.git('commit', '-qm', 'base')
                said = self.move()
                self.assertEqual(re.findall(r'keeps out what git ignored in the older place: (.+)', said), [', '.join(added)] if added else [])
                self.assertNotIn('git ignores', said)
                self.git('add', '-A')
                tracked = self.git('ls-files', '.flutter-knowledge').split('\n')[:-1]
                self.assertFalse([name for name in tracked if name.removeprefix('.flutter-knowledge/') in hidden or name in hidden or '/logs/' in name], tracked)
                self.assertEqual('.flutter-knowledge/.gitignore' in tracked, bool(added))
                self.assertTrue(all((self.app / '.flutter-knowledge' / name.removeprefix('.flutter-knowledge/')).is_file() for name in hidden))

    def test_what_is_not_its_own_neither_stops_nor_changes_it(self):
        self.write({**OLDER, 'android/report.xml': 'x\n'})
        self.commit()
        wiki = self.app / 'docs/wiki'
        self.write({'Home.md': 'x\n'}, wiki)
        for args in (('init', '-q'), ('add', '-A'), ('commit', '-qm', 'wiki'), ('gc', '-q')):
            self.git(*args, folder=wiki)
        for folder in ('docs/ideas', 'docs/shots', 'docs/design/evidence/empty'):
            (self.app / folder).mkdir()
        (self.app / 'docs/latest').symlink_to('shots')
        (self.app / '.flutter-knowledge/design/evidence').mkdir(parents=True)
        (self.app / 'android/report.xml').chmod(0)
        self.move()
        (self.app / 'android/report.xml').chmod(0o644)
        self.assert_tree({**self.expected(), 'android/report.xml': 'x\n', 'docs/wiki/Home.md': 'x\n'})
        self.assertEqual(self.git('log', '--format=%s', folder=wiki), 'wiki\n')
        self.assertTrue((self.app / 'docs/ideas').is_dir() and (self.app / 'docs/latest').is_symlink())
        self.assertFalse((self.app / 'docs/design/evidence').exists())

    def test_skills_that_were_copied_into_the_project_keep_their_own_words(self):
        copied = self.app / '.agents/skills'
        shutil.copytree(SKILLS, copied, ignore=shutil.ignore_patterns('__pycache__'))
        self.write({**OLDER, '.agents/skills/release/SKILL.md': 'First read docs/design/verification.md.\n'})
        self.commit()
        before = self.tree(copied)
        for _ in range(2):
            done = subprocess.run([sys.executable, '-B', str(copied / 'flutter-init/scripts/project_folder.py'), '--project', str(self.app)], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            self.assertEqual(self.tree(copied), {**before, 'release/SKILL.md': 'First read .flutter-knowledge/design/verification.md.\n'})
            self.assertEqual(self.tree()['.flutter-knowledge/config.yaml'], CONFIG)

    def test_it_works_without_git_and_with_files_git_does_not_know(self):
        for number, prepared in enumerate(('no git', 'nothing committed', 'ignored folder')):
            with self.subTest(prepared):
                self.app = self.top / f'app{number}'
                self.write(OLDER)
                if prepared != 'no git':
                    self.git('init', '-q', folder=self.app)
                if prepared == 'ignored folder':
                    self.write({'.gitignore': '.*/\n' + OLDER['.gitignore']})
                    self.git('add', '-A', folder=self.app)
                    self.git('commit', '-qm', 'base', folder=self.app)
                said = self.move()
                self.assert_tree(self.expected(), '.gitignore')
                self.assertEqual('git ignores .flutter-knowledge/ here' in said, prepared == 'ignored folder')
                self.assertEqual('commit the move by itself' in said, prepared != 'no git')

    def test_both_places_at_once(self):
        self.write({**OLDER, '.flutter-knowledge/logs/feedback.jsonl': '{}\n', '.flutter-knowledge/config.yaml': CONFIG,
                    '.flutter-knowledge/design/verification.md': '# Newer report\n', '.flutter-knowledge/design/evidence/buttons.png': '\0png', '.flutter-knowledge/design/evidence/sheet.png': '\0new'})
        self.commit()
        said = self.move(code=1)
        tree = self.tree()
        self.assertIn('Both docs/design/verification.md and .flutter-knowledge/design/verification.md are there and differ', said)
        self.assertIn('Removed 2 older copies', said)
        self.assertEqual((tree['docs/design/verification.md'], tree['.flutter-knowledge/design/verification.md']), (REPORT.replace('(verification/', '(../../.flutter-knowledge/design/verification/').replace('(theme-mapping.md#colors)', '(../../.flutter-knowledge/design/theme-mapping.md#colors)').replace('`theme-mapping.md`', '`.flutter-knowledge/design/theme-mapping.md`'), '# Newer report\n'))
        self.assertNotIn('flutter-knowledge.yaml', tree)
        self.assertEqual({name for name in tree if name.startswith('.flutter-knowledge/design/evidence/')}, {f'.flutter-knowledge/design/evidence/{name}' for name in ('buttons.png', 'sheet.png', 'results.json')})
        self.assertFalse((self.app / 'docs/design/evidence').exists())
        self.assertEqual(tree['.flutter-knowledge/logs/feedback.jsonl'], '{}\n')
        (self.app / 'docs/design/verification.md').unlink()
        self.assertIn('Corrected the paths in', self.move())
        self.assertEqual(self.tree()['CLAUDE.md'], MOVED['CLAUDE.md'])

    def test_a_place_it_should_not_touch_stops_it_before_the_first_move(self):
        self.write({'pubspec.yaml': 'name: trips\n', 'flutter-knowledge.yaml': CONFIG, 'shared/verification.md': REPORT, 'CLAUDE.md': 'flutter-knowledge.yaml\n'})
        self.commit()

        def link_docs():
            (self.app / 'docs').symlink_to('shared-docs')
            self.write({'verification.md': REPORT}, self.app / 'shared-docs/design')

        def stop_in_a_merge():
            self.git('checkout', '-qb', 'other')
            self.write({'CLAUDE.md': 'other\n'})
            self.git('commit', '-qam', 'other')
            self.git('checkout', '-q', '-')
            self.write({'CLAUDE.md': 'mine\n'})
            self.git('commit', '-qam', 'mine')
            subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'merge', '-q', 'other'], cwd=self.top, capture_output=True)

        def link_back():
            self.write({'docs/design/evidence/a.png': '\0a', '.flutter-knowledge/design/evidence/b.png': '\0b'})
            (self.app / '.flutter-knowledge/design/evidence/a.png').symlink_to('../../../docs/design/evidence/a.png')

        cases = {
            'docs is a symlink': link_docs,
            '.flutter-knowledge/config.yaml is a symlink': lambda: ((self.app / '.flutter-knowledge').mkdir(), (self.app / '.flutter-knowledge/config.yaml').symlink_to('../flutter-knowledge.yaml')),
            '.flutter-knowledge/design/evidence/a.png only leads to docs/design/evidence/a.png': link_back,
            '.flutter-knowledge is a file': lambda: self.write({'.flutter-knowledge': 'x'}),
            '.flutter-knowledge is a symlink': lambda: ((self.top / 'elsewhere').mkdir(), (self.app / '.flutter-knowledge').symlink_to(self.top / 'elsewhere')),
            'a merge or rebase is not finished': stop_in_a_merge,
        }
        for reason, prepare in cases.items():
            with self.subTest(reason):
                self.git('reset', '-q', '--hard')
                self.git('clean', '-fdq')
                prepare()
                before = self.tree()
                self.assertIn(reason, self.move(code=2))
                self.assertEqual(self.tree(), before)
        self.assertIn('has no pubspec.yaml', self.move(code=2, project=self.top))

    def test_check_only_lists_what_would_move(self):
        self.write({'pubspec.yaml': 'name: trips\n', 'docs/design/README.md': 'own\n'})
        self.assertIn('Nothing to move', self.move('--check'))
        self.write(OLDER)
        before = self.tree()
        said = self.move('--check', code=1)
        self.assertEqual(said.count(' belongs in .flutter-knowledge/'), 6)
        self.assertEqual(self.tree(), before)

    def test_a_link_to_the_docs_folder_does_not_hold_back_the_configuration(self):
        self.write({'pubspec.yaml': 'name: trips\n', 'flutter-knowledge.yaml': CONFIG, 'shared-docs/readme.md': 'x\n'})
        (self.app / 'docs').symlink_to('shared-docs')
        self.move()
        self.assertEqual(self.tree()['.flutter-knowledge/config.yaml'], CONFIG)

    def test_the_layout_of_a_session_looks_for_the_same_places(self):
        found = subprocess.run(['node', '--input-type=module', '-e', f"import {{ olderLayout }} from {json.dumps((ROOT / 'plugins/flutter-knowledge/mcp/snapshot.mjs').as_uri())};process.stdout.write(olderLayout(process.argv[1]))", str(self.app)],
                               capture_output=True, text=True, cwd=self.top)
        self.assertEqual((found.returncode, found.stdout, found.stderr), (0, '', ''))
        self.write(OLDER)
        said = {line.split(' belongs in ')[0] for line in self.move('--check', code=1).split('\n') if ' belongs in ' in line}
        found = subprocess.run([*found.args[:-1], str(self.app)], capture_output=True, text=True, cwd=self.top)
        self.assertEqual(set(re.findall(r'`([^` ]+)`', found.stdout.split(', which now')[0])), said)


if __name__ == '__main__':
    unittest.main()

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'plugins/flutter-knowledge/skills/flutter-review/scripts/review.py'
INIT = ROOT / 'plugins/flutter-knowledge/skills/flutter-init/scripts/init_config.py'


class FlutterReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / 'repo'
        self.project = self.repo / 'apps/sample'
        self.project.mkdir(parents=True)
        self.write('pubspec.yaml', yaml.safe_dump({'name': 'sample', 'dependencies': {'flutter': {'sdk': 'flutter'}},
                                                 'dev_dependencies': {'flutter_test': {'sdk': 'flutter'}}}))
        subprocess.run([sys.executable, str(INIT), '--project', str(self.project)], capture_output=True, check=True)
        self.write('lib/core/theme/app_tokens.dart', 'class AppTokens {}')
        self.write('lib/main.dart', 'class MainScreen extends StatelessWidget {}')
        self.write('test/main_test.dart', "import 'package:sample/main.dart';\n\nvoid main() {}")
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        self.tool_dir = self.base / 'tools'
        self.tool_dir.mkdir()
        self.log = self.base / 'calls.jsonl'
        stub = '''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
with open(os.environ['FK_REVIEW_LOG'], 'a') as stream:
    stream.write(json.dumps(sys.argv) + '\\n')
if len(sys.argv)>1 and sys.argv[1]=='format' and '--output=none' not in sys.argv:
    Path(sys.argv[-1]).write_text('MUTATED')
if 'analyze' in sys.argv and 'FK_ANALYZE_OUTPUT' in os.environ:
    print(os.environ['FK_ANALYZE_OUTPUT'])
    sys.exit(int(os.environ.get('FK_ANALYZE_EXIT','1')))
sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))
'''
        for name in ('dart', 'flutter'):
            tool = self.tool_dir / name
            tool.write_text(stub)
            tool.chmod(0o755)
        self.env = {**os.environ, 'PATH': str(self.tool_dir) + os.pathsep + os.environ['PATH'],
                    'FK_REVIEW_LOG': str(self.log), 'TMPDIR': str(self.base), 'FLUTTER_KNOWLEDGE_OPEN_ANALYSIS': '0'}

    def write(self, path, text):
        target = self.project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True, check=True)

    def run_review(self, *args, env=None):
        run = subprocess.run([sys.executable, str(SCRIPT), '--project', str(self.project), '--json', *args],
                             capture_output=True, text=True, env=env or self.env)
        report = json.loads(run.stdout) if run.stdout else {}
        return run, report

    def snapshot(self):
        return {str(p.relative_to(self.project)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.project.rglob('*') if p.is_file()}

    def test_subdirectory_scope_includes_tracked_and_untracked_files_without_writes(self):
        self.write('lib/main.dart', 'class MainScreen extends StatelessWidget { void load() {} }')
        self.write('lib/feature/new/presentation/new_screen/ui/new_screen.dart', 'class NewScreen extends StatelessWidget {}')
        before = self.snapshot()
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertCountEqual(report['scope'], ['lib/main.dart', 'lib/feature/new/presentation/new_screen/ui/new_screen.dart'])
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        formatter = next(call for call in calls if 'format' in call)
        self.assertIn('--output=none', formatter)
        self.assertIn('--set-exit-if-changed', formatter)
        self.assertTrue(all('--update-goldens' not in call for call in calls))
        self.assertTrue(any('analyze' in call and '--no-pub' in call for call in calls))
        self.assertTrue(any('test' in call and '--no-pub' in call for call in calls))
        self.assertEqual(before, self.snapshot())

    DESIGN_INFO = ("   info \u2022 'package:flutter/material.dart' is deprecated and shouldn't be used. Use "
                   "package:material_ui/material_ui.dart instead. This feature was deprecated after v3.47.0-0.0.pre. "
                   "Try replacing the use of the deprecated member with the replacement \u2022 lib/main.dart:1:1 \u2022 deprecated_member_use\n"
                   "   info \u2022 'GlobalCupertinoLocalizations' is deprecated and shouldn't be used. Use GlobalCupertinoLocalizations "
                   "from package:cupertino_ui/cupertino_ui.dart instead. This feature was deprecated after v3.47.0-0.0.pre. "
                   "Try replacing the use of the deprecated member with the replacement \u2022 lib/main.dart:5:20 \u2022 deprecated_member_use\n"
                   "2 issues found. (ran in 1.0s)")
    OTHER_INFO = "   info \u2022 Unused import \u2022 lib/main.dart:2:8 \u2022 unused_import"

    def test_large_work_is_for_somebody_who_does_not_know_how_it_came_about(self):
        for number in range(14):
            self.write(f'lib/core/helpers/rows/row_{number}.dart', f'const row{number} = {number};\n')
        self.assertNotIn('next', self.run_review()[1])
        self.write('lib/core/helpers/rows/row_14.dart', 'const row14 = 14;\n')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(report['next'], r'^This change touches 15 Dart files of the app\. .*`flutter-reviewer` agent of this plugin')
        plain = subprocess.run([sys.executable, str(SCRIPT), '--project', str(self.project)], capture_output=True, text=True, env=self.env)
        self.assertEqual(plain.stdout.strip().splitlines()[-1], report['next'])
        self.assertNotIn('next', self.run_review('--all')[1], 'nobody asked about a change')
        self.assertNotIn('next', self.run_review(env={**self.env, 'FK_ANALYZE_OUTPUT': self.OTHER_INFO.replace('lib/main.dart', 'lib/core/helpers/rows/row_1.dart')})[1], 'there is something to fix first')
        shutil.rmtree(self.project.parents[1] / '.git')
        self.assertNotIn('next', self.run_review()[1], 'without git nothing tells what was changed')

    def test_sdk_design_deprecations_alone_are_a_migration_recommendation_not_a_block(self):
        run, report = self.run_review(env={**self.env, 'FK_ANALYZE_OUTPUT': self.DESIGN_INFO})
        self.assertEqual(run.returncode, 0, run.stderr)
        analysis = next(check for check in report['checks'] if check['name'] == 'analysis')
        self.assertEqual(analysis['status'], 'passed')
        self.assertEqual(analysis['excused_design_deprecations'], 2)
        hits = [hit for hit in report['findings'] if hit['rule'] == 'design_widget_migration']
        self.assertEqual([hit['severity'] for hit in hits], ['review'])
        self.assertFalse(any(hit['severity'] == 'blocking' for hit in report['findings']))

    def analysis_of(self, *issues, args=(), said=None):
        output = '\n'.join([*issues, f'{len(issues) if said is None else said} issues found. (ran in 1.0s)'])
        run, report = self.run_review(*args, env={**self.env, 'FK_ANALYZE_OUTPUT': output})
        check = next(check for check in report['checks'] if check['name'] == 'analysis')
        said = {hit['rule']: hit['message'] for hit in report['findings'] if hit['rule'] in ('analysis', 'analysis_elsewhere', 'design_widget_migration')}
        blocking = [hit['rule'] for hit in report['findings'] if hit['severity'] == 'blocking']
        self.assertEqual((run.returncode, check['status']), (1, 'failed') if blocking else (0, 'passed'))
        self.assertEqual(blocking, ['analysis'] if 'analysis' in said else [])
        return said, check

    def test_an_older_issue_in_another_file_does_not_hold_up_a_change(self):
        issue = '{} \u2022 {} \u2022 {}:2:8 \u2022 {}'.format
        design = self.DESIGN_INFO.split('\n')[:2]
        older = issue('warning', 'Unused import: a', 'lib/main.dart', 'unused_import')
        odd = issue('   info', 'Older note', 'lib/my old/part one.dart', 'prefer_const')
        own = issue('   info', 'Own note', 'lib/new.dart', 'prefer_const')
        broken = issue('  error', 'No getter title', 'lib/main.dart', 'undefined_getter')
        self.write('lib/new.dart', 'final one = 1;')
        said, check = self.analysis_of(older, odd, *design)
        self.assertEqual((set(said), check['issues_elsewhere'], check['excused_design_deprecations']), ({'analysis_elsewhere', 'design_widget_migration'}, 2, 2))
        self.assertIn(f'2 file(s): lib/main.dart, lib/my old/part one.dart', said['analysis_elsewhere'])
        self.assertIn(older, said['analysis_elsewhere'])
        said, _ = self.analysis_of(older, own, *design)
        self.assertEqual(said['analysis'], own.strip())
        self.assertNotIn('Own note', said['analysis_elsewhere'])
        self.assertEqual(self.analysis_of(broken, older)[0]['analysis'], broken.strip())
        self.assertEqual(self.analysis_of(older, own, args=('--all',))[0], {'analysis': f'{older}\n{own.strip()}'})
        self.assertIn(older, self.analysis_of(older, said=2)[0]['analysis'])
        self.write('analysis_options.yaml', 'linter: {}\n')
        self.assertEqual(self.analysis_of(older)[0], {'analysis': older})
        self.git('add', '.')
        self.git('commit', '-qm', 'done')
        self.assertEqual(self.analysis_of(older)[0], {'analysis': older})

    def test_design_deprecations_still_block_with_other_issues_or_declared_material_ui(self):
        other = self.DESIGN_INFO.replace('2 issues found', self.OTHER_INFO + '\n3 issues found')
        run, report = self.run_review(env={**self.env, 'FK_ANALYZE_OUTPUT': other})
        self.assertEqual(run.returncode, 1)
        self.assertEqual([hit['message'] for hit in report['findings'] if hit['rule'] == 'analysis' and hit['severity'] == 'blocking'], [self.OTHER_INFO.strip()])
        self.write('pubspec.yaml', yaml.safe_dump({'name': 'sample', 'dependencies': {'flutter': {'sdk': 'flutter'}, 'material_ui': '^1.11.0'},
                                                 'dev_dependencies': {'flutter_test': {'sdk': 'flutter'}}}))
        run, report = self.run_review(env={**self.env, 'FK_ANALYZE_OUTPUT': self.DESIGN_INFO})
        self.assertEqual(run.returncode, 1)
        self.assertTrue(any(hit['rule'] == 'analysis' and hit['severity'] == 'blocking' for hit in report['findings']))

    def test_account_role_layout_checks_placement_and_role_prefix(self):
        screen = 'class {0} extends StatelessWidget {{}}'
        self.write('lib/feature/global/auth/auth_injection.dart', 'void registerAuthDependencies() {}')
        self.write('lib/feature/global/auth/presentation/auth_screen/ui/auth_screen.dart', screen.format('AuthScreen'))
        self.write('lib/feature/client/home/client_home_injection.dart', 'void registerClientHomeDependencies() {}')
        self.write('lib/feature/client/home/data/repository/client_home_repository.dart', 'abstract class ClientHomeRepository {}')
        self.write('lib/feature/client/home/presentation/client_home_screen/ui/client_home_screen.dart', screen.format('ClientHomeScreen'))
        self.write('lib/feature/client/home/presentation/helpers/home_formatter.dart', 'sealed class HomeFormatter {}')
        self.write('lib/feature/owner/home/home_injection.dart', 'void registerHomeDependencies() {}')
        self.write('lib/feature/owner/home/data/data_source/home_remote_data_source.dart', 'abstract class HomeRemoteDataSource {}')
        self.write('lib/feature/owner/home/presentation/home_screen/ui/home_screen.dart', screen.format('HomeScreen'))
        self.write('lib/feature/settings/presentation/settings_screen/ui/settings_screen.dart', screen.format('SettingsScreen'))
        run, report = self.run_review('--all')
        self.assertIn(run.returncode, (0, 1), run.stderr)
        prefix = sorted(hit['path'] for hit in report['findings'] if hit['rule'] == 'role_prefix')
        self.assertEqual(prefix, ['lib/feature/owner/home/data/data_source/home_remote_data_source.dart',
                                  'lib/feature/owner/home/home_injection.dart',
                                  'lib/feature/owner/home/presentation/home_screen/ui/home_screen.dart'])
        layout = [hit['path'] for hit in report['findings'] if hit['rule'] == 'role_layout']
        self.assertEqual(layout, ['lib/feature/settings/presentation/settings_screen/ui/settings_screen.dart'])
        placement = [hit['path'] for hit in report['findings'] if hit['rule'] == 'file_placement']
        self.assertEqual(placement, ['lib/feature/client/home/presentation/helpers/home_formatter.dart'])
        self.assertTrue(all(hit['severity'] == 'review' for hit in report['findings']
                            if hit['rule'] in ('role_prefix', 'role_layout', 'file_placement')))

    def test_flat_layout_has_no_role_findings(self):
        self.write('lib/feature/home/home_injection.dart', 'void registerHomeDependencies() {}')
        self.write('lib/feature/home/presentation/home_screen/ui/home_screen.dart', 'class HomeScreen extends StatelessWidget {}')
        run, report = self.run_review('--all')
        self.assertFalse(any(hit['rule'] in ('role_prefix', 'role_layout') for hit in report['findings']))

    def test_ignored_nested_project_falls_back_to_all_authored_files(self):
        (self.repo / '.gitignore').write_text('ignored_app/\n')
        self.git('add', '.gitignore')
        self.git('commit', '-qm', 'ignore')
        self.project = self.repo / 'ignored_app'
        self.project.mkdir()
        self.write('pubspec.yaml', yaml.safe_dump({'name': 'nested', 'dependencies': {'flutter': {'sdk': 'flutter'}},
                                                 'dev_dependencies': {'flutter_test': {'sdk': 'flutter'}}}))
        subprocess.run([sys.executable, str(INIT), '--project', str(self.project)], capture_output=True, check=True)
        self.write('lib/feature/demo/presentation/demo_screen/ui/demo_screen.dart', "class DemoScreen extends StatelessWidget { void f() { print('x'); } }")
        self.write('test/demo_test.dart', 'void main() {}')
        self.write('lib/generated.g.dart', "print('generated');")
        before = self.snapshot()
        run, report = self.run_review()
        self.assertEqual(report['scope_kind'], 'all authored Dart files')
        self.assertCountEqual(report['scope'], ['lib/feature/demo/presentation/demo_screen/ui/demo_screen.dart', 'test/demo_test.dart'])
        self.assertTrue(any(f['rule'] == 'print' for f in report['findings']))
        self.assertEqual(run.returncode, 1)
        self.assertEqual(before, self.snapshot())

    def test_generated_only_git_representation_falls_back_to_all_authored_files(self):
        (self.repo / '.gitignore').write_text('ignored_app/lib/feature/\nignored_app/test/\n')
        self.project = self.repo / 'ignored_app'
        self.project.mkdir()
        self.write('pubspec.yaml', yaml.safe_dump({'name': 'nested', 'dependencies': {'flutter': {'sdk': 'flutter'}},
                                                 'dev_dependencies': {'flutter_test': {'sdk': 'flutter'}}}))
        subprocess.run([sys.executable, str(INIT), '--project', str(self.project)], capture_output=True, check=True)
        self.write('lib/models.g.dart', "print('generated');")
        self.git('add', '.gitignore', 'ignored_app')
        self.git('commit', '-qm', 'generated only')
        self.write('lib/feature/a.dart', "class A { void f() { print('x'); } }")
        self.write('test/a_test.dart', 'void main() {}')
        run, report = self.run_review()
        self.assertEqual(report['scope_kind'], 'all authored Dart files')
        self.assertCountEqual(report['scope'], ['lib/feature/a.dart', 'test/a_test.dart'])
        self.assertNotIn('lib/models.g.dart', report['scope'])
        self.assertEqual(run.returncode, 1)

    def test_clean_tracked_project_keeps_changed_only_scope(self):
        run, report = self.run_review()
        self.assertEqual(report['scope'], [])
        self.assertEqual(report['scope_kind'], 'changed and untracked files')
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_tracked_project_with_one_ignored_file_keeps_changed_only_scope(self):
        self.write('.gitignore', 'lib/ignored.dart\n')
        self.write('lib/ignored.dart', "void f() { print('x'); }")
        self.write('lib/new_file.dart', 'class NewFile {}')
        run, report = self.run_review()
        self.assertEqual(report['scope_kind'], 'changed and untracked files')
        self.assertEqual(report['scope'], ['lib/new_file.dart'])

    def test_real_print_and_token_literals_block_but_comments_strings_and_generated_files_do_not(self):
        self.write('lib/feature/demo/presentation/demo_screen/ui/demo_screen.dart',
                   "class DemoScreen extends StatelessWidget { final color = Color(0xFF112233); void f() { print('x'); } }")
        self.write('lib/feature/demo/presentation/demo_screen/ui/fake.dart',
                   "// print('comment'); Color(0xFF000000)\nconst example = \"print('sample') Color(0xFF000000)\";")
        self.write('lib/generated.g.dart', "print('generated'); Color(0xFF000000);")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1)
        blocking = [finding for finding in report['findings'] if finding['severity']=='blocking']
        self.assertTrue(any(finding['rule']=='print' for finding in blocking))
        self.assertTrue(any(finding['rule']=='token' for finding in blocking))
        self.assertTrue(all(finding.get('path','').endswith('demo_screen.dart') for finding in blocking))
        self.assertNotIn('lib/generated.g.dart', report['scope'])

    def test_executable_interpolation_is_checked_but_raw_examples_are_not(self):
        self.write('lib/interpolation.dart', "void f() { final message = '${print(1)}'; final example = r'${print(2)}'; }")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1)
        prints = [finding for finding in report['findings'] if finding['rule']=='print']
        self.assertEqual(len(prints), 1)

    def test_a_class_with_its_own_print_method_is_not_using_the_console(self):
        self.write('lib/core/services/printer.dart', 'class Printer {\n  Future<void> print(Receipt receipt) => send(receipt);\n}\n')
        self.write('lib/core/services/report.dart', 'void report(bool verbose) {\n  if (verbose) print(1);\n  verbose ? print(2) : null;\n}\n')
        _, report = self.run_review()
        self.assertEqual([(hit['path'], hit['line']) for hit in report['findings'] if hit['rule'] == 'print'],
                         [('lib/core/services/report.dart', 2), ('lib/core/services/report.dart', 3)])

    def test_a_file_that_is_not_utf8_is_still_reviewed(self):
        path = self.project / 'lib/old.dart'
        path.write_bytes(b'// caf\xe9\nvoid show() => print(1);\n')
        _, report = self.run_review()
        self.assertEqual([hit['line'] for hit in report['findings'] if hit['rule'] == 'print'], [2])

    def test_literal_missing_assets_block_and_dynamic_assets_are_not_guessed(self):
        self.write('lib/feature/demo/presentation/demo_screen/ui/demo_screen.dart',
                   "final a = Image.asset('assets/missing.png'); final b = Image.asset('assets/$id.png');")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1)
        missing = [f for f in report['findings'] if f['rule']=='asset_missing']
        self.assertEqual(len(missing), 1)
        self.assertIn('assets/missing.png', missing[0]['message'])

    def test_existing_asset_must_be_declared_and_fonts_count_as_declarations(self):
        self.write('assets/icons/a.png', 'fixture')
        self.write('lib/assets.dart', "const a = 'assets/icons/a.png';")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1)
        self.assertTrue(any(f['rule']=='asset_undeclared' for f in report['findings']))
        pubspec = yaml.safe_load((self.project/'pubspec.yaml').read_text())
        pubspec['flutter'] = {'assets': ['assets/icons/']}
        self.write('pubspec.yaml', yaml.safe_dump(pubspec))
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_tool_failure_and_skip_are_visible_without_modifying_files(self):
        self.write('lib/main.dart', 'class MainScreen extends StatelessWidget {}')
        before = self.snapshot()
        run, report = self.run_review('--all', '--skip-tests', env={**self.env, 'FK_TOOL_EXIT':'1'})
        self.assertEqual(run.returncode, 1)
        self.assertTrue(any(f['rule']=='format' and f['severity']=='blocking' for f in report['findings']))
        self.assertTrue(any(check['name']=='tests' and check['status']=='skipped' for check in report['checks']))
        self.assertEqual(before, self.snapshot())

    def test_malformed_pubspec_returns_cannot_run_with_structured_evidence(self):
        self.write('pubspec.yaml', '[broken')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 2)
        self.assertTrue(any(f['severity']=='error' for f in report['findings']))

    def test_valid_asset_directory_prefix_is_reviewed_without_false_missing_file(self):
        self.write('assets/images/logo.png', 'fixture')
        pubspec = yaml.safe_load((self.project/'pubspec.yaml').read_text())
        pubspec['flutter'] = {'assets': ['assets/images/']}
        self.write('pubspec.yaml', yaml.safe_dump(pubspec))
        self.write('lib/assets.dart', "const prefix = 'assets/images/';")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(any(f['rule']=='asset_missing' for f in report['findings']))

    def test_a_folder_that_is_not_there_yet_blocks_nothing(self):
        self.write('assets/icons/bell.svg', '<svg/>')
        pubspec = yaml.safe_load((self.project / 'pubspec.yaml').read_text())
        pubspec['flutter'] = {'assets': ['assets/icons/']}
        self.write('pubspec.yaml', yaml.safe_dump(pubspec))
        paths = {'images': ('images', 'asset_prefix'), 'maps': ('images/maps', 'asset_prefix'), 'flags': ('icons/flags', 'asset_prefix'), 'icons': ('icons', 'asset_prefix'),
                 'star': ('star.svg', 'asset_missing'), 'bell': ('icons/bell', 'asset_missing'), 'secret': ('.env', 'asset_missing')}
        lines = [f"  static const {name} = 'assets/{path}';" for name, (path, _) in paths.items()]
        self.write('lib/assets.dart', '\n'.join(['abstract final class AppAssets {', *lines, "  static const egypt = '$flags/egypt.svg';", '}', '']))
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1)
        found = {hit['line']: hit['rule'] for hit in report['findings'] if hit['rule'].startswith('asset_')}
        self.assertEqual(found, {line: rule for line, (_, rule) in enumerate(paths.values(), 2)})

    def test_directory_constants_without_a_trailing_separator_remain_manual(self):
        self.write('assets/icons/a.png', 'fixture')
        pubspec = yaml.safe_load((self.project / 'pubspec.yaml').read_text())
        pubspec['flutter'] = {'assets': ['assets/icons/']}
        self.write('pubspec.yaml', yaml.safe_dump(pubspec))
        cases = [("static const String _icons = 'assets/icons';", 0),
                 ("final icon = Image.asset('assets/icons');", 1),
                 ("final photo = Image.asset('assets/missing');", 1),
                 ("const missing = 'assets/missing';", 0)]
        for code, expected in cases:
            with self.subTest(code=code):
                self.write('lib/assets.dart', code)
                run, report = self.run_review()
                self.assertEqual(run.returncode, expected, run.stderr)
                if expected == 0:
                    self.assertTrue(any(hit['rule'] == 'asset_prefix' for hit in report['findings']))

    def test_malformed_asset_metadata_reports_cannot_run(self):
        for flutter in [{'fonts': [{'family':'Demo', 'fonts':value}]} for value in (7, 0, False, {})] + [{'assets':7}, {'fonts':7}, 0, False, []]:
            with self.subTest(flutter=flutter):
                pubspec = yaml.safe_load((self.project/'pubspec.yaml').read_text())
                pubspec['flutter'] = flutter
                self.write('pubspec.yaml', yaml.safe_dump(pubspec))
                run, report = self.run_review('--all')
                self.assertEqual(run.returncode, 2)
                self.assertTrue(any(f['severity']=='error' for f in report['findings']))

    def test_missing_config_is_reported_without_initializing_it(self):
        (self.project/'.flutter-knowledge/config.yaml').unlink()
        run, report = self.run_review()
        self.assertEqual(run.returncode, 2)
        self.assertFalse((self.project/'.flutter-knowledge/config.yaml').exists())
        self.assertTrue(any(f['rule']=='configuration' for f in report['findings']))

    def test_local_logs_preserve_full_failures_with_a_concise_report(self):
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace("sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            "print('progress line\\n' * 2000)\nprint('Failing tests:\\n  example: actual failing case')\nsys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))"))
        before = self.snapshot()
        logs = self.base / 'review-logs'
        run, report = self.run_review('--log-dir', str(logs), env={**self.env, 'FK_TOOL_EXIT': '1'})
        self.assertEqual(run.returncode, 1, run.stderr)
        failed = [item for item in report['checks'] if item['status'] == 'failed']
        self.assertTrue(failed)
        for check in failed:
            raw = Path(check['log_path']).read_text()
            self.assertEqual(check['exit_code'], 1)
            if check['name'] != 'format':
                self.assertIn('example: actual failing case', raw)
                self.assertGreater(check['output_bytes'], check['summary_bytes'])
        self.assertLess(len(run.stdout), 8000)
        self.assertEqual(before, self.snapshot())

    def test_timeout_retains_partial_output_as_incomplete_evidence(self):
        import importlib.util
        from unittest.mock import patch
        sys.path.insert(0, str(SCRIPT.parent))
        spec = importlib.util.spec_from_file_location('review_timeout_subject', SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        logs = self.base / 'timeout-logs'
        logs.mkdir()
        report = {'checks': [], 'findings': [], 'log_directory': str(logs)}
        command = ['flutter', 'test', '--no-pub']
        error = subprocess.TimeoutExpired(command, 300, output=b'failed case before timeout', stderr=b'partial stack')
        with patch.object(module.subprocess, 'run', side_effect=error):
            module.run_check('tests', command, self.project, report)
        check = report['checks'][0]
        self.assertEqual(check['status'], 'error')
        self.assertFalse(check.get('log_complete', True))
        raw = Path(check['log_path']).read_text()
        self.assertIn('failed case before timeout', raw)
        self.assertIn('partial stack', raw)
        self.assertTrue(any(hit['severity'] == 'error' for hit in report['findings']))
        with patch.object(module.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['node'], 540)):
            module.record_tests(*module.attempt(['node', 'run-tests.mjs'], self.project), report)
        self.assertEqual(report['checks'][-1]['status'], 'error')

    def test_truncated_flutter_failure_list_retains_every_case_once(self):
        cases = [f'/fixture/test/feature_{index}/screen_test.dart: ' +
                 (f'failed scenario {index} with a long descriptive requirement ' * 3).rstrip()
                 for index in range(12)]
        progress = [f'00:30 +519 ~5 -7: {case} [E]' for case in cases]
        output = '\r'.join(progress + [progress[-1], 'Failing tests:',
                                      *cases[:4], '  ... and 8 more'])
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace(
            "sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            f"print({output!r})\nsys.exit(1)"))
        run, report = self.run_review('--log-dir', str(self.base / 'logs'))
        self.assertEqual(run.returncode, 1, run.stderr)
        failures = next(hit for hit in report['findings'] if hit['rule'] == 'tests')
        for case in cases:
            self.assertEqual(failures['message'].count(case), 1)
        self.assertNotIn('and 8 more', failures['message'])

    def test_reported_test_failures_block_despite_zero_process_exit(self):
        output = ('00:02 +21 -2: /fixture/test/profile_test.dart: save and reopen [E]\n'
                  '00:02 +21 -2: Some tests failed.')
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace(
            "sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            f"if len(sys.argv)>1 and sys.argv[1]=='test':\n    print({output!r})\nsys.exit(0)"))
        before = self.snapshot()
        run, report = self.run_review('--log-dir', str(self.base / 'logs'))
        self.assertEqual(run.returncode, 1, run.stderr)
        check = next(item for item in report['checks'] if item['name'] == 'tests')
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(check['exit_code'], 0)
        self.assertIn(output, Path(check['log_path']).read_text())
        self.assertTrue(any(hit['rule'] == 'tests' and hit['severity'] == 'blocking'
                            for hit in report['findings']))
        self.assertEqual(before, self.snapshot())

    def test_quiet_test_run_says_why_each_test_failed(self):
        output = '\n'.join([
            '+2 -1: /fixture/test/total_test.dart: adds the fee [E]',
            '  Expected: <30>',
            '    Actual: <25>',
            '  test/total_test.dart 12:5  main.<fn>',
            '\u2550\u2550\u2561 EXCEPTION CAUGHT BY FLUTTER TEST FRAMEWORK \u255e\u2550\u2550\u2550',
            'The following TestFailure was thrown running a test:',
            'Expected: exactly one matching candidate',
            '  Actual: _TextWidgetFinder:<Found 0 widgets with text "Saved": []>',
            '#4  main.<anonymous closure> (file:///fixture/test/profile_test.dart:41:5)',
            '\u2550' * 40,
            '+2 -2: /fixture/test/profile_test.dart: shows the saved name [E]',
            '  Test failed. See exception logs above.',
            '+3 -2: Some tests failed.'])
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace(
            "sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            f"if len(sys.argv)>1 and sys.argv[1]=='test':\n    print({output!r})\n    sys.exit(1)\nsys.exit(0)"))
        run, report = self.run_review('--log-dir', str(self.base / 'logs'))
        self.assertEqual(run.returncode, 1, run.stderr)
        check = next(item for item in report['checks'] if item['name'] == 'tests')
        self.assertEqual(check['command'][-2:], ['--reporter', 'failures-only'])
        message = next(hit['message'] for hit in report['findings'] if hit['rule'] == 'tests')
        fee, saved = message.split('/fixture/test/profile_test.dart: shows the saved name')
        self.assertIn('Expected: <30>', fee)
        self.assertIn('test/total_test.dart 12:5', fee)
        self.assertNotIn('matching candidate', fee)
        self.assertIn('Found 0 widgets with text "Saved"', saved)
        self.assertIn('profile_test.dart:41:5', saved)

    def stub_flutter(self, body):
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace("sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))", body))

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_a_failed_test_is_named_without_a_log_directory(self):
        output = '\n'.join([
            '+2 -1: /fixture/test/total_test.dart: adds the fee [E]',
            '[\U0001F30E Easy Localization] [DEBUG] Localization initialized',
            '  Expected: <30>',
            '    Actual: <25>',
            *(line for index in range(400) for line in (
                f'+{index + 3} -1: /fixture/test/profile_test.dart: opens the profile',
                '[\U0001F30E Easy Localization] [DEBUG] Load asset from assets/translations'))])
        self.stub_flutter(f"if 'test' in sys.argv:\n    print({output!r})\n    sys.exit(1)\nsys.exit(0)")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1, run.stderr)
        message = next(hit['message'] for hit in report['findings'] if hit['rule'] == 'tests')
        self.assertIn('/fixture/test/total_test.dart: adds the fee', message)
        self.assertIn('Expected: <30>', message)
        self.assertNotIn('Easy Localization', message)
        self.assertNotIn('Full log', message)
        self.assertLess(len(message), 500)

    def test_a_long_output_without_a_log_directory_says_how_to_keep_it(self):
        output = '\n'.join(f'   error \u2022 Undefined name {index} in this file \u2022 lib/main.dart:{index}:1 \u2022 undefined_identifier'
                           for index in range(1, 400))
        run, report = self.run_review(env={**self.env, 'FK_ANALYZE_OUTPUT': output})
        message = next(hit['message'] for hit in report['findings'] if hit['rule'] == 'analysis')
        self.assertIn('Undefined name 1 in this file', message)
        self.assertIn('--log-dir', message)
        self.assertLess(len(message), 13000)

    def test_the_analysis_and_the_tests_run_at_the_same_time(self):
        self.stub_flutter('''import time
marks = Path(os.environ['FK_REVIEW_LOG']).parent
(marks / sys.argv[1]).write_text('')
other = marks / ('test' if sys.argv[1] == 'analyze' else 'analyze')
for _ in range(100):
    if other.exists():
        sys.exit(0)
    time.sleep(0.1)
sys.exit(1)''')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, report['findings'])
        self.assertEqual([check['name'] for check in report['checks']][-3:], ['format', 'analysis', 'tests'])

    def test_definite_findings_come_back_before_the_slow_checks(self):
        self.write('lib/feature/new/presentation/new_screen/ui/widgets/new_body.dart',
                   'class NewBody extends StatelessWidget { final color = Color(0xFF112233); }')
        self.write('test/new_body_test.dart',
                   "import 'package:sample/feature/new/presentation/new_screen/ui/widgets/new_body.dart';\n\nvoid main() {}")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual({call[1] for call in self.calls()}, {'format'})
        waiting = [check for check in report['checks'] if check['name'] in ('analysis', 'tests')]
        self.assertEqual([check['status'] for check in waiting], ['skipped', 'skipped'])
        self.assertTrue(all('--keep-going' in check['reason'] for check in waiting))
        run, report = self.run_review('--keep-going')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertLessEqual({'analyze', 'test'}, {call[1] for call in self.calls()})
        self.assertEqual([check['status'] for check in report['checks'] if check['name'] in ('analysis', 'tests')], ['passed', 'passed'])

    def chosen_tests(self, *args):
        self.log.unlink(missing_ok=True)
        run, report = self.run_review(*args)
        check = next(item for item in report['checks'] if item['name'] == 'tests')
        call = next((call[2:] for call in self.calls() if call[1] == 'test'), None)
        return call and [argument for argument in call if argument.endswith('.dart')], check

    def commit_tests_of_two_features(self):
        self.write('lib/feature/trips/trips.dart', "export 'trip.dart' if (dart.library.io) 'trip_io.dart';\npart 'trips.g.dart';")
        for name in ('trip', 'trip_io', 'trips.g'):
            self.write(f'lib/feature/trips/{name}.dart', "part of 'trips.dart';")
        self.write('lib/feature/profile/profile.dart', 'class Profile {}')
        self.write('test/helpers/pump.dart', "import 'package:sample/feature/profile/profile.dart';")
        self.write('test/feature/trips_test.dart', "import 'package:sample/feature/trips/trips.dart';\n\nvoid main() {}")
        self.write('test/feature/profile_test.dart', "import '../helpers/pump.dart';\n\nvoid main() {}")
        self.git('add', '.')
        self.git('commit', '-qm', 'features')

    def test_only_the_tests_that_the_change_can_reach_run(self):
        self.commit_tests_of_two_features()
        for name in ('trips', 'trip', 'trip_io', 'trips.g'):
            with self.subTest(name):
                self.write(f'lib/feature/trips/{name}.dart', "part of 'trips.dart';\n")
                files, check = self.chosen_tests()
                self.assertEqual((files, check['status']), (['test/feature/trips_test.dart'], 'passed'))
                self.assertIn('1 of 3 test files', check['reason'])
                self.git('stash', '-q')
        self.write('test/helpers/pump.dart', "import 'package:sample/feature/profile/profile.dart';\n")
        self.assertEqual(self.chosen_tests()[0], ['test/feature/profile_test.dart'])
        files, check = self.chosen_tests('--all-tests')
        self.assertEqual((files, check['status']), ([], 'passed'))
        self.assertNotIn('reason', check)
        files, check = self.chosen_tests('--all')
        self.assertEqual((files, check['status'], check['reason']), (None, 'passed', 'they passed before, and nothing has changed since'))
        self.write('lib/feature/trips/trip.dart', "part of 'trips.dart';\n\n")
        self.assertEqual(self.chosen_tests('--all')[0], [])

    def test_a_change_that_no_test_can_see_runs_none(self):
        self.commit_tests_of_two_features()
        self.write('README.md', 'sample')
        files, check = self.chosen_tests()
        self.assertEqual((files, check['status']), (None, 'skipped'))
        self.assertIn('None of the 3 test files', check['reason'])

    def test_the_faster_run_answers_for_the_tests_and_flutter_where_node_is_missing(self):
        node = self.tool_dir / 'node'
        for good, code in ((False, 1), (True, 0)):
            told = {'isGood': good, 'text': '1 of 4 tests of 1 file failed, in 2.0 s.\n- `test/main_test.dart` "adds": Expected: <2>', 'chosen': 1, 'total': 3}
            (self.base / 'told.json').write_text(json.dumps(told))
            node.write_text(f'#!/bin/sh\ncat {self.base / "told.json"}\nexit {code}\n')
            node.chmod(0o755)
            run, report = self.run_review()
            check = next(item for item in report['checks'] if item['name'] == 'tests')
            self.assertEqual((run.returncode, check['status'], check['exit_code']), (code, 'passed' if good else 'failed', code))
            self.assertEqual(check['reason'], '1 of 3 test files, the ones the change can reach; --all-tests runs every one')
            self.assertEqual([hit['message'] for hit in report['findings'] if hit['rule'] == 'tests'], [] if good else [told['text']])
        node.unlink()
        self.log.unlink(missing_ok=True)
        links = self.base / 'links'
        links.mkdir()
        for name in ('git', 'python3', 'env', 'sh'):
            (links / name).symlink_to(shutil.which(name))
        run, report = self.run_review(env={**self.env, 'PATH': f'{self.tool_dir}{os.pathsep}{links}'})
        self.assertEqual([call[1:] for call in self.calls() if call[1] == 'test'], [['test', '--no-pub', '--reporter', 'failures-only']])

    def test_flutter_without_the_quiet_reporter_still_runs_the_tests(self):
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace(
            "sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            "sys.exit(64 if '--reporter' in sys.argv else 0)"))
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        check = next(item for item in report['checks'] if item['name'] == 'tests')
        self.assertEqual((check['status'], check['command']), ('passed', ['flutter', 'test', '--no-pub']))

    def test_passing_test_name_with_error_marker_is_not_a_failure(self):
        output = ('00:00 +0: /fixture/test/profile_test.dart: displays [E]\n'
                  '00:00 +1: All tests passed!')
        tool = self.tool_dir / 'flutter'
        tool.write_text(tool.read_text().replace(
            "sys.exit(int(os.environ.get('FK_TOOL_EXIT','0')))",
            f"if len(sys.argv)>1 and sys.argv[1]=='test':\n    print({output!r})\nsys.exit(0)"))
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        check = next(item for item in report['checks'] if item['name'] == 'tests')
        self.assertEqual(check['status'], 'passed')

    def test_convention_candidates_ignore_strings_and_report_real_code(self):
        self.write('lib/feature/x/presentation/x_screen/ui/x_screen.dart',
                   "class XScreen extends StatelessWidget { Widget build(BuildContext context) { return BlocProvider(create: (_) => XCubit(), child: AppText('Hello')); } }")
        self.write('lib/feature/x/presentation/x_screen/logic/x_state.dart',
                   'final class GetXSuccessState extends XState { final XModel model; GetXSuccessState(this.model); }')
        self.write('lib/feature/x/presentation/x_screen/logic/wrong.dart',
                   'class XNotifier extends ChangeNotifier { Future<void> load() async { await fetch(); notifyListeners(); } }')
        self.write('lib/example.dart', 'const example = "class FakeNotifier extends ChangeNotifier { BlocProvider(create: x); }";')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        rules = {hit['rule'] for hit in report['findings']}
        self.assertTrue({'screen_provider', 'success_payload', 'state_naming', 'async_lifecycle', 'localized_text'} <= rules)

    def test_nav_bar_change_tab_state_is_not_a_success_payload(self):
        self.write('lib/feature/app_nav_bar/presentation/app_nav_bar_screen/logic/app_nav_bar_state.dart',
                   'final class ChangeTabSuccessState extends AppNavBarState { final AppNavTab tab; const ChangeTabSuccessState(this.tab); }')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(any(hit['rule'] == 'success_payload' for hit in report['findings']))

    def test_a_back_button_in_a_builder_is_not_a_render_effect(self):
        screen = ('class XScreen extends StatelessWidget {{ Widget build(BuildContext context) => BlocBuilder<XCubit, XState>('
                  'builder: (context, state) => PopScope(canPop: state is! AddXLoadingState, child: AppHeader(onBack: () => {}))); }}')
        for call, flagged in (('Navigator.maybePop(context)', False), ('Navigator.pop(context)', True)):
            self.write('lib/feature/x/presentation/x_screen/ui/x_screen.dart', screen.format(call))
            run, report = self.run_review()
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(any(hit['rule'] == 'builder_effect' for hit in report['findings']), flagged, call)

    def test_digits_only_comes_after_the_formatter_for_an_arabic_keyboard(self):
        path = 'lib/feature/x/presentation/x_screen/ui/widgets/x_field.dart'
        field = 'class XField extends StatelessWidget {{ Widget build(BuildContext context) => AppTextField(textInputAction: TextInputAction.done, inputFormatters: [{}]); }}'
        for formatters, has_arabic, flagged in (
                ('FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(11)', False, False),
                ('FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(11)', True, True),
                ('const WesternDigitsFormatter(), FilteringTextInputFormatter.digitsOnly', True, False)):
            self.write(path, field.format(formatters))
            if has_arabic:
                self.write('assets/translations/ar.json', '{}')
                self.write('assets/translations/en.json', '{}')
            run, report = self.run_review()
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(any(hit['rule'] == 'typed_digits' for hit in report['findings']), flagged, formatters)

    def test_an_app_on_material_ui_brings_the_texts_of_its_widgets(self):
        path, pubspec = 'lib/my_app.dart', (self.project / 'pubspec.yaml').read_text()
        app = 'class MyApp extends StatelessWidget {{ Widget build(BuildContext context) => MaterialApp(localizationsDelegates: {}, home: const Home()); }}'
        for delegates, declares, flagged in (
                ('context.localizationDelegates', False, False), ('context.localizationDelegates', True, True), ('AppLocalizations.localizationsDelegates', True, True),
                ('[AppLocalizations.delegate, GlobalWidgetsLocalizations.delegate]', True, True), ('[...context.localizationDelegates, ...GlobalMaterialLocalizations.delegates]', True, False),
                ('appDelegates', True, False)):
            self.write('pubspec.yaml', pubspec.replace('dependencies:\n', 'dependencies:\n  material_ui: ^1.0.0\n', 1) if declares else pubspec)
            self.write(path, app.format(delegates))
            run, report = self.run_review()
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual([hit['line'] for hit in report['findings'] if hit['rule'] == 'material_ui_texts'], [1] * flagged, (delegates, declares))

    def test_file_placement_flags_misplaced_presentation_files(self):
        cases = {
            'lib/feature/x/presentation/widgets/x_avatar.dart': ('class XAvatar extends StatelessWidget {}', True),
            'lib/feature/x/presentation/widget/x_avatar.dart': ('class XAvatar extends StatelessWidget {}', False),
            'lib/feature/x/presentation/x_screen/logic/x_board.dart': ('class XBoard {\n  final String name;\n}', True),
            'lib/feature/x/presentation/x_screen/logic/helpers/x_board.dart': ('class XBoard {\n  final String name;\n}', True),
            'lib/feature/x/presentation/x_screen/logic/helpers/x_board_builder.dart': ('sealed class XBoardBuilder {\n  static XBoardModel build(XInputsParams input) {\n    final name = input.name;\n    return XBoardModel(name: name);\n  }\n}', False),
            'lib/feature/x/presentation/x_screen/logic/helpers/x_tab.dart': ('enum XTab {\n  home(labelKey: \'home\');\n\n  const XTab({required this.labelKey});\n\n  final String labelKey;\n}', False),
            'lib/feature/x/presentation/x_screen/logic/x_cubit.dart': ('class XCubit extends Cubit<XState> {\n  final XRepository repository;\n}', False),
            'lib/feature/x/presentation/x_screen/ui/widgets/x_row.dart': ('class XRow extends StatelessWidget {\n  final String name;\n}', False),
        }
        for path, (source, _) in cases.items():
            self.write(path, source)
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        flagged = {hit['path'] for hit in report['findings'] if hit['rule'] == 'file_placement'}
        self.assertEqual(flagged, {path for path, (_, expected) in cases.items() if expected})

    def test_state_instance_identity_cannot_replace_value_equality(self):
        path = 'lib/feature/x/presentation/x_screen/logic/x_state.dart'
        cases = [
            ('List<Object?> get props => [identityHashCode(this)];', True),
            ('List<Object?> get props => [identityHashCode(owner)];', False),
            ("const example = 'identityHashCode(this)';", False),
            ('void recordState() => log(identityHashCode(this));', False),
            ('int get hashCode => identityHashCode(this);', True),
        ]
        for source, blocked in cases:
            with self.subTest(source=source):
                self.write(path, source)
                run, report = self.run_review()
                findings = [hit for hit in report['findings'] if hit['rule'] == 'state_identity_equality']
                self.assertEqual(bool(findings), blocked)
                if blocked:
                    self.assertEqual(run.returncode, 1)
                    self.assertEqual(findings[0]['severity'], 'blocking')
                    self.assertEqual(findings[0]['path'], path)
        self.assertFalse(any(hit.get('path') == 'lib/example.dart' for hit in report['findings']))

    def test_error_handling_above_the_repository_is_flagged(self):
        logic = 'lib/feature/x/presentation/x_screen/logic/x_cubit.dart'
        ui = 'lib/feature/x/presentation/x_screen/ui/x_screen.dart'
        cases = [
            (logic, "try { await load(); } catch (error) { emit(const GetXFailureState()); }", 'error_boundary', 'blocking'),
            (logic, "if (response.data == null) throw const FormatException('Missing X');", 'error_boundary', 'blocking'),
            (ui, "try { await launch(); } on PlatformException catch (_) {}", 'error_boundary', 'review'),
            (logic, "try { await load(); } on ServerFailure { emit(const GetXFailureState()); }", 'error_boundary', 'blocking'),
            (logic, "class XCubit {}\n\nextension XLabels on XCubit {}\n\nmixin XLoader on XCubit {}", None, None),
            (logic, "if (error.apiStatus == 'ACCOUNT_SUSPENDED') redirect();", 'failure_code_branch', 'blocking'),
            (logic, "status = switch (error.apiStatus) { 'AUTH_OTP_INVALID' => wrong, _ => idle };", 'failure_code_branch', 'blocking'),
            (ui, "if (state.failure.statusCode == 401) logout();", 'failure_code_branch', 'blocking'),
            (logic, "try { await read; } finally { done(); }", None, None),
            (logic, "rethrowLater(); final message = 'throw catch (x) apiStatus == 1';", None, None),
            (logic, "if (failure.isAccountSuspended) redirect();", None, None),
            ('lib/core/data/error_handling/failure_extensions.dart', "bool get isUnauthorized => statusCode == StatusCode.unauthorized;", None, None),
        ]
        for path, source, rule, severity in cases:
            with self.subTest(source=source):
                self.write(path, source)
                run, report = self.run_review()
                findings = [hit for hit in report['findings']
                            if hit['rule'] in ('error_boundary', 'failure_code_branch') and hit.get('path') == path]
                self.assertEqual([hit['rule'] for hit in findings][:1], [rule] if rule else [])
                if rule:
                    self.assertEqual(findings[0]['severity'], severity)
                    self.assertEqual(run.returncode, 1 if severity == 'blocking' else 0)
                (self.project / path).unlink()

    def test_hard_rules_a_scan_can_see_are_reported_only_for_real_violations(self):
        card = 'lib/feature/x/presentation/x_screen/ui/widgets/x_card.dart'
        screen = 'lib/feature/x/presentation/x_screen/ui/x_screen.dart'
        injection = 'lib/feature/x/x_injection.dart'
        strings = 'lib/core/helpers/x_strings.dart'
        logic = 'lib/feature/x/presentation/x_screen/logic/x_cubit.dart'
        snackbar = 'context.showErrorSnackBar(state.failure.message);'
        cases = [
            (card, 'class XCard {\n  Widget _buildHeader() {\n    return const AppText();\n  }\n}', 'widget_method', 2),
            (card, 'class XCard {\n  List<Widget> _rows(BuildContext context) => [];\n}', 'widget_method', 2),
            (card, 'class XCard {\n  Widget get _header => const AppText();\n}', 'widget_method', 2),
            (card, 'class XCard {\n  final Widget _child;\n  Widget build(BuildContext context) => _child;\n}', None, None),
            (card, "const example = 'Widget _buildHeader() {}';", None, None),
            (card, 'class XCard extends StatelessWidget {\n  @override\n  Widget build(BuildContext context) {\n    Widget row(String name, {bool isLast = false}) => AppText(name);\n    return row(title);\n  }\n}', 'widget_method', 4),
            (card, 'class XDelegate extends SliverPersistentHeaderDelegate {\n  @override\n  Widget buildHeader(BuildContext context) => const XRow();\n  final Widget Function(int index) itemBuilder;\n}', None, None),
            ('lib/core/services/x_monitoring.dart', 'class XMonitoring {\n  static Widget wrap(Widget app) => XScope(child: app);\n}', None, None),
            (card, 'class XCard extends StatelessWidget {}\n\nclass _Mark extends StatelessWidget {}', 'widget_per_file', 3),
            (card, 'class XCard extends StatefulWidget {}\n\nclass _XCardState extends State<XCard> {}\n\nclass XClipper extends CustomClipper<Rect> {}', None, None),
            ('lib/core/widgets/layout/space_widgets.dart', 'class VerticalSpace extends StatelessWidget {}\n\nclass HorizontalSpace extends StatelessWidget {}', None, None),
            (card, 'void close() => Navigator.of(context).pop(result);', 'raw_navigator', 1),
            (card, 'void close() => Navigator.pop<bool>(\n  context,\n  true,\n);\nvoid leave() => Navigator.maybePop(context);\nvoid back() => context.pop();\nvoid whole() => Navigator.of(context, rootNavigator: true).pop();', 'raw_navigator', 1),
            ('lib/core/widgets/x_sheet.dart', 'void close() => Navigator.pop(context);', None, None),
            (card, 'final view = BlocBuilder<XCubit, XState>(\n  builder: (context, state) => BlocBuilder<YCubit, YState>(\n'
                   '    buildWhen: (_, state) => state is YReadyState,\n    builder: (context, state) => const XRow(),\n  ),\n);',
             'builder_filter', 1),
            (card, 'final view = BlocBuilder<XCubit, XState>(\n  buildWhen: (_, state) => state is XReadyState,\n'
                   '  builder: (context, state) => const XRow(),\n);', None, None),
            (card, 'final view = BlocBuilder<SkinCubit, SkinState>(builder: (context, state) => const XRow());', None, None),
            ('lib/my_app.dart', 'final view = BlocBuilder<XCubit, XState>(builder: (context, state) => const XRow());', None, None),
            (card, 'final view = BlocBuilder<XCubit, (int, String)>(builder: (context, state) => const XRow());', 'builder_filter', 1),
            (card, 'final view = BlocConsumer<XCubit, XState>(\n  listener: (context, state) => show(state),\n'
                   '  builder: (context, state) => const XRow(),\n);', 'builder_filter', 1),
            (card, 'final view = BlocConsumer<XCubit, XState>(\n  listener: (context, state) => show(state),\n'
                   '  buildWhen: (_, state) => state is XReadyState,\n  builder: (context, state) => const XRow(),\n);', None, None),
            (card, 'final field = AppTextField(\n  controller: cubit.nameController,\n);', 'text_input_action', 1),
            (card, 'final field = AppTextField(textInputAction: TextInputAction.done, controller: c);', None, None),
            (card, "import 'package:flutter_screenutil/flutter_screenutil.dart';", 'screenutil_import', 1),
            ('lib/core/theme/typography/app_typography.dart', "import 'package:flutter_screenutil/flutter_screenutil.dart';", None, None),
            (screen, f'void listen() {{\n  if (state is GetXFailureState) {{\n    {snackbar}\n  }}\n}}', 'fetch_failure_snackbar', 2),
            (screen, f'void listen() {{\n  if (state is DeleteXFailureState || state is GetXFailureState) {snackbar}\n}}', 'fetch_failure_snackbar', 2),
            (screen, 'void listen() {\n  if (state case FetchXFailureState(:final failure)) {\n    context.showSnackBar(failure.message);\n  }\n}',
             'fetch_failure_snackbar', 2),
            (screen, 'void listen() {\n  switch (state) {\n    case DeleteXFailureState():\n      return;\n    case LoadXFailureState(:final failure):\n'
                     '      context.showErrorSnackBar(failure.message);\n    default:\n  }\n}', 'fetch_failure_snackbar', 5),
            (screen, 'void listen() => switch (state) {\n  GetXFailureState(:final failure) => context.showErrorSnackBar(failure.message),\n  _ => null,\n};',
             'fetch_failure_snackbar', 2),
            (screen, f'void listen() {{\n  if (state is DeleteXFailureState) {{\n    {snackbar}\n  }}\n  if (state is GetXFailureState) context.pushLogin();\n}}',
             None, None),
            (screen, f'void listen() {{\n  if (state is GetXFailureState && context.read<XCubit>().x != null) {{\n    {snackbar}\n  }}\n}}', None, None),
            (screen, f'void listen() {{\n  if (state is GettingStartedFailureState) {snackbar}\n}}', None, None),
            (card, 'final view = switch (state) {\n  GetXFailureState(:final failure) => AppErrorWidget(message: failure.message, onRetry: cubit.getX),\n'
                   '  _ => const AppLoader(),\n};\nvoid notify() => context.showSnackBar(message);', None, None),
            (card, "final line = AppText('$name · $minutes');", 'joined_text', 1),
            (card, "final line = AppText(\n  '${trip.from ?? '-'} → ${trip.to}',\n);", 'joined_text', 2),
            (card, "final part = TextSpan(text: ' · ${LocaleKeys.x_count.tr(args: [count])}');", 'joined_text', 1),
            (card, "final line = AppText('${trip.from} - ${trip.to}');", 'joined_text', 1),
            (card, "final line = AppText(LocaleKeys.x_line.tr(args: ['${trip.minutes}', '$firstName $lastName']));", None, None),
            (card, "final time = DateTime.parse('$day-$month-${year}T$hour:00');", None, None),
            (card, "final sample = AppText('Cairo → Giza · 5 min');", None, None),
            (card, "final text = AppText('${labels['a → b']}');", None, None),
            (logic, "void log() => talker.debug('$from → $to');", None, None),
            (strings, "class XStrings {\n  XStrings._();\n  static const String a = 'a';\n}", 'static_constructor', 2),
            (strings, 'class XService {\n  const XService._();\n  static const instance = XService._();\n}', None, None),
            (strings, '@freezed\nabstract class XModel with _$XModel {\n  const XModel._();\n}', None, None),
            (strings, 'sealed class XMethod {\n  const XMethod._();\n  static XMethod parse(String value) => const XCard();\n}\n\n'
                      'class XCard extends XMethod {\n  const XCard() : super._();\n}', None, None),
            (strings, "part 'x_card.dart';\n\nsealed class XMethod {\n  const XMethod._();\n  static const String kind = 'x';\n}", None, None),
            (strings, "part of 'x_library.dart';\n\nclass XRoutes {\n  XRoutes._();\n  static const String a = 'a';\n}", 'static_constructor', 4),
            (strings, "class XMoney {\n  XMoney._();\n  XMoney.zero() : this._();\n  static const String currency = 'EGP';\n}", None, None),
            (strings, 'class XTab {\n  const XTab._();\n  static const List<XTab> values = [XTab._()];\n}', None, None),
            (strings, 'class XStore {\n  XStore._();\n  static XStore? _instance;\n'
                      '  static XStore of(XStore? other) => other ?? _instance ?? XStore._();\n}', None, None),
            (strings, "class XSession {\n  XSession._();\n  static const String name = 'x';\n  String token = '';\n}", None, None),
            (strings, "class XLabels {\n  XLabels._();\n  static const Map<String, int> all = {'a': 1};\n  @Deprecated('old')\n"
                      "  static String greet({String name = 'x'}) {\n    return name;\n  }\n}\n\n"
                      'class XSize {\n  const XSize.half() : this._(1);\n  const XSize._(this.value);\n  final int value;\n}',
             'static_constructor', 2),
            (injection, 'void registerXDependencies() {\n  sl.registerFactory<XCubit>(() => XCubit(sl()));\n}', 'untyped_locator', 2),
            (injection, 'void registerXDependencies() {\n  sl.registerFactory<XCubit>(() => XCubit(sl<XRepository>()));\n}', None, None),
        ]
        rules = {'widget_method', 'builder_filter', 'text_input_action', 'screenutil_import', 'static_constructor', 'untyped_locator',
                 'fetch_failure_snackbar', 'joined_text', 'widget_per_file', 'raw_navigator'}
        self.write('lib/core/helpers/extensions/router_extensions.dart', 'extension Navigation on BuildContext {\n  Future<dynamic> pushNamed(String routeName, {Object? arguments}) => Navigator.of(this).pushNamed(routeName);\n\n  void pop<T>([T? result]) => Navigator.pop(this, result);\n}')
        expected = {}
        for index, (path, source, rule, line) in enumerate(cases):
            path = path.replace('.dart', f'_{index}.dart') if not path.endswith('/space_widgets.dart') else path
            self.write(path, source)
            expected[path] = [(rule, line, 'review')] if rule else []
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        for path, findings in expected.items():
            with self.subTest(path=path, source=(self.project / path).read_text()):
                self.assertEqual([(hit['rule'], hit['line'], hit['severity']) for hit in report['findings']
                                  if hit['rule'] in rules and hit.get('path') == path], findings)

    def test_a_const_child_that_shows_changing_data_of_the_cubit_is_reported(self):
        folder = 'lib/feature/x/presentation/x_screen/'
        self.write(folder + 'logic/x_cubit.dart', 'class XCubit extends Cubit<XState> {\n  XCubit(this.params) : super(const XInitialState());\n\n  final XParams params;\n'
                   '  List<XModel>? items;\n  bool get isEmpty => items?.isEmpty ?? true;\n\n  void clear() {\n    items = null;\n  }\n}')
        child = "import '../../logic/x_cubit.dart';\n\nclass {} extends StatelessWidget {{\n  @override\n  Widget build(BuildContext context) {{\n    final cubit = context.read<XCubit>();\n    return {};\n  }}\n}}"
        children = {
            'XList': 'ListView.builder(itemCount: cubit.items?.length, itemBuilder: (context, index) => XRow(id: cubit.items![index].id))',
            'XEmpty': 'AppText(cubit.isEmpty ? LocaleKeys.x_empty.tr() : LocaleKeys.x_none.tr())',
            'XTitle': 'AppText(cubit.params.title)',
            'XClear': 'PrimaryButton(onPressed: () => cubit.items == null ? null : cubit.clear())',
            'XCount': 'BlocBuilder<XCubit, XState>(buildWhen: wanted, builder: (context, state) => AppText(cubit.items!.length))',
            'XWatch': 'BlocListener<XCubit, XState>(listenWhen: (before, now) => cubit.items != null, listener: (context, state) => cubit.items = null, child: const AppLoader())',
            'XSearch': 'AppTextField(controller: TextEditingController(text: cubit.items!.first.title))',
        }
        for name, content in children.items():
            self.write(f"{folder}ui/widgets/{name.replace('X', 'x_').lower()}.dart", child.format(name, content))
        imports = '\n'.join(f"import 'x_{name[1:].lower()}.dart';" for name in children)
        body = 'final view = BlocBuilder<XCubit, XState>(\n  buildWhen: wanted,\n  builder: (context, state) =>\n      {},\n);'
        cases = [
            ('const XList()', ['XList shows XCubit.items']), ('const Expanded(child: XList())', ['XList shows XCubit.items']),
            ('Column(children: const [XList(), XEmpty()])', ['XList shows XCubit.items', 'XEmpty shows XCubit.isEmpty']),
            ('XList()', []), ('const XTitle()', []), ('const XClear()', []), ('const XCount()', []), ('const XWatch()', []), ('const XSearch()', []), ('const AppLoader()', []),
        ]
        path = folder + 'ui/widgets/x_body.dart'
        for package in ('', 'package:app/feature/x/presentation/x_screen/ui/widgets/'):
            for source, expected in cases:
                with self.subTest(source=source, package=package):
                    self.write(path, imports.replace("import '", f"import '{package}") + '\n\n' + body.format(source))
                    run, report = self.run_review()
                    self.assertEqual(run.returncode, 0, run.stderr)
                    hits = [hit for hit in report['findings'] if hit['rule'] == 'stale_const']
                    self.assertEqual([hit['message'].split(', and')[0] for hit in hits], expected)
                    self.assertEqual({(hit['path'], hit['line'], hit['severity']) for hit in hits}, {(path, len(children) + 5, 'review')} if expected else set())

    def test_only_a_literal_with_words_of_its_own_is_a_text_to_translate(self):
        shown = {
            "'Trips'": True, "'رحلات'": True, "'Day $number'": True, "'${price} EGP'": True, "'${late ? 'Late' : 'On time'}'": True, "'$name\\nis here'": True,
            "'·'": False, "'$date  $time'": False, "'${LocaleKeys.price.tr()}: $price%\\n'": False, "'${'trips.title'.tr()}: 4'": False, "'trips.title'.tr()": False, "'${count['code']}'": False,
            "'${kind == 'box' ? LocaleKeys.box.tr(args: ['$count']) : LocaleKeys.piece.tr()} '": False,
        }
        path = 'lib/feature/x/presentation/x_screen/ui/widgets/x_line.dart'
        self.write(path, 'final all = [\n' + ''.join(f'  AppText({literal}),\n' for literal in shown) + '];\n')
        run, report = self.run_review()
        lines = [hit['line'] - 2 for hit in report['findings'] if hit['rule'] == 'localized_text']
        self.assertEqual([list(shown)[line] for line in lines], [literal for literal, is_text in shown.items() if is_text])

    def test_localized_accessor_and_physical_geometry_are_not_blocked(self):
        self.write('lib/feature/x/presentation/x_screen/ui/x_body.dart',
                   "class XBody extends StatelessWidget { Widget build(BuildContext context) => AppText(LocaleKeys.title.tr()); final padding = EdgeInsets.only(left: tokens.space.md); }")
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(any(hit['rule'] == 'localized_text' for hit in report['findings']))
        self.assertTrue(any(hit['rule'] == 'directional_layout' and hit['severity'] == 'review' for hit in report['findings']))

    def test_design_scope_requires_evidence_without_writes(self):
        before = self.snapshot()
        run, report = self.run_review('--design-screen', 'Login / loaded')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertTrue(any(hit['rule'] == 'design_evidence' and hit['severity'] == 'blocking' for hit in report['findings']))
        self.assertEqual(before, self.snapshot())

    def test_design_rows_require_artifacts_percentages_and_manual_inspection(self):
        self.write('.flutter-knowledge/design/verification.md',
                   '| Screen / state | Source and reference PNG | Capture profile | Flutter PNG / diff PNG | Overall difference | Worst region | Status / remaining differences |\n'
                   '| --- | --- | --- | --- | --- | --- | --- |\n'
                   '| Login / loaded | [source](screen.html) [ref](ref.png) | 375x812 DPR2 | [actual](actual.png) [diff](diff.png) | 1.24% | 8.10% | VERIFIED |\n')
        run, report = self.run_review('--design-screen', 'Login / loaded')
        self.assertEqual(run.returncode, 1, run.stderr)
        import base64
        png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII=')
        for name in ('ref.png', 'actual.png', 'diff.png'):
            path = self.project / '.flutter-knowledge/design' / name
            path.write_bytes(png)
        before = self.snapshot()
        run, report = self.run_review('--design-screen', 'Login / loaded')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(any(hit['rule'] == 'design_inspection' for hit in report['findings']))
        self.assertEqual(report['design_results'][0]['overall_percent'], 1.24)
        self.assertEqual(before, self.snapshot())
        run, report = self.run_review('--design-screen', 'Checkout / loaded')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(report['completion'], 'blocked')

    def test_an_older_project_is_reviewed_from_its_older_places(self):
        (self.project / '.flutter-knowledge/config.yaml').rename(self.project / 'flutter-knowledge.yaml')
        for name in ('ref.png', 'actual.png', 'diff.png'):
            self.write('docs/design/' + name, 'presence fixture; image inspection is manual')
        self.write('docs/design/verification.md', '| Login / loaded | [ref](ref.png) | DPR2 | [actual](actual.png) [diff](diff.png) | 1.24% | 8.10% | VERIFIED |')
        run, report = self.run_review('--design-screen', 'Login / loaded')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(report['design_results'][0]['overall_percent'], 1.24)

    def test_design_evidence_rejects_claims_without_valid_distinct_artifacts(self):
        for name in ('ref.png', 'actual.png', 'diff.png'):
            self.write('.flutter-knowledge/design/' + name, 'presence fixture; image inspection is manual')
        base = '| Login / loaded | [ref](ref.png) | DPR2 | [actual](actual.png) [diff](diff.png) | 1.24% | 8.10% | VERIFIED |'
        cases = [
            base.replace('VERIFIED', 'DIFF'),
            base.replace('VERIFIED', 'NOT VERIFIED'),
            base.replace('1.24%', '101%'),
            base.replace('8.10%', 'unknown'),
            base.replace('actual.png', 'ref.png'),
            base + '\n' + base,
        ]
        for row in cases:
            with self.subTest(row=row):
                self.write('.flutter-knowledge/design/verification.md', row)
                run, report = self.run_review('--design-screen', 'Login / loaded')
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertEqual(report['design_results'], [])
                self.assertEqual(report['completion'], 'blocked')

    def test_deleted_translation_is_checked_without_reading_deleted_dart(self):
        self.write('assets/translations/en.json', '{"title": "Title"}')
        self.write('assets/translations/ar.json', '{"title": "عنوان"}')
        self.git('add', '.')
        self.git('commit', '-qm', 'translations')
        (self.project / 'assets/translations/ar.json').unlink()
        (self.project / 'lib/main.dart').unlink()
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertTrue(any(hit['rule'] == 'translation_keys' for hit in report['findings']))
        self.assertNotIn('lib/main.dart', report['scope'])

    def translation_hits(self, english, arabic):
        self.write('assets/translations/en.json', json.dumps(english))
        self.write('assets/translations/ar.json', json.dumps(arabic, ensure_ascii=False))
        _, report = self.run_review('--skip-tests')
        return [hit for hit in report['findings'] if hit['rule'].startswith('translation')]

    def test_each_language_lists_the_plural_forms_it_needs(self):
        english = {'one': '{} trip', 'other': '{} trips'}
        arabic = {'zero': 'a', 'one': 'b', 'two': 'c', 'few': 'd', 'many': 'e', 'other': 'f'}
        self.assertEqual(self.translation_hits({'trips': {'count': english}}, {'trips': {'count': arabic}}), [])
        hits = self.translation_hits({'trips': {'count': english}}, {'trips': {'count': {'one': 'b', 'other': 'f'}}})
        self.assertEqual([hit['severity'] for hit in hits], ['review'])
        self.assertIn('trips.count (two, few, many)', hits[0]['message'])
        hits = self.translation_hits({'trips': {'count': {'zero': 'No trips', **english}}}, {'trips': {'count': {**arabic, 'zero': None}}})
        self.assertEqual(hits, [])
        del arabic['zero']
        self.assertEqual(self.translation_hits({'trips': {'count': english}}, {'trips': {'count': arabic}}), [])
        hits = self.translation_hits({'trips': {'count': {'zero': 'No trips', **english}}}, {'trips': {'count': arabic}})
        self.assertIn('trips.count (zero)', hits[0]['message'])
        hits = self.translation_hits({'trips': {'count': {'one': '{} trip'}}}, {'trips': {'count': arabic}})
        self.assertIn('blocking', [hit['severity'] for hit in hits])
        hits = self.translation_hits({'trips': {'count': english}}, {'trips': {}})
        self.assertEqual([hit['severity'] for hit in hits], ['blocking'])
        gender = {'male': 'his', 'female': 'her', 'other': 'their'}
        hits = self.translation_hits({'owner': gender}, {'owner': {'male': 'x', 'other': 'y'}})
        self.assertEqual([hit['severity'] for hit in hits], ['blocking'])

    def test_missing_translation_keys_and_dependency_selection_are_visible(self):
        self.write('assets/translations/en.json', '{"title": "Title"}')
        self.write('assets/translations/ar.json', '{}')
        pubspec = yaml.safe_load((self.project / 'pubspec.yaml').read_text())
        pubspec['dependencies']['http'] = '^1.0.0'
        self.write('pubspec.yaml', yaml.safe_dump(pubspec))
        run, report = self.run_review()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertTrue(any(hit['rule'] == 'translation_keys' for hit in report['findings']))
        self.assertTrue(any(hit['rule'] == 'package_selection' and 'http' in hit['message'] for hit in report['findings']))
        self.assertTrue(any(hit['rule'] == 'dependency_added' and 'http' in hit['message'] for hit in report['findings']))

    def test_duplicate_widget_in_new_file_is_reported(self):
        self.write('lib/feature/new/presentation/new_screen/ui/main_screen.dart', 'class MainScreen extends StatelessWidget {}')
        run, report = self.run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(any(f['rule']=='duplicate_widget' for f in report['findings']))


if __name__ == '__main__':
    unittest.main()

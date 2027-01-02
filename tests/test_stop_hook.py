import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SCRIPT = PLUGIN / 'hooks/dart-stop-check.mjs'
NODE = shutil.which('node')
GIT = shutil.which('git')

FAKE_DART = '''#!/usr/bin/env python3
import json, os, sys
with open(os.environ['FK_DART_LOG'], 'a') as log:
    log.write(json.dumps(sys.argv[1:]) + '\\n')
if sys.argv[1:2] == ['analyze']:
    sys.stdout.write(os.environ.get('FK_ANALYZE', ''))
    sys.exit(int(os.environ.get('FK_ANALYZE_EXIT', '0')))
'''


@unittest.skipUnless(NODE and GIT, 'node and git are required to execute the Stop hook')
class StopHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='stop-hook-')
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.project = base / 'app'
        self.write('pubspec.yaml', 'name: app\n')
        self.write('.dart_tool/package_config.json', '{}')
        self.write('lib/main.dart', 'void main() {}\n')
        self.git('init', '-q')
        self.git('add', 'pubspec.yaml', 'lib/main.dart')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base')
        tools = base / 'bin'
        tools.mkdir()
        dart = tools / 'dart'
        dart.write_text(FAKE_DART)
        dart.chmod(0o755)
        self.log = base / 'dart.log'
        self.env = {**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH'], 'FK_DART_LOG': str(self.log),
                    'TMPDIR': str(base), 'FLUTTER_KNOWLEDGE_HOT_RELOAD': '0', 'FLUTTER_KNOWLEDGE_OPEN_ANALYSIS': '0'}
        for switch in ('FLUTTER_KNOWLEDGE_STOP_HOOK', 'FLUTTER_KNOWLEDGE_CONVENTION_SCAN'):
            self.env.pop(switch, None)

    def write(self, relative, text):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.project), *args], check=True, capture_output=True, text=True).stdout

    def run_hook(self, payload=None, env=None):
        payload = {'cwd': str(self.project / 'lib'), 'stop_hook_active': False} if payload is None else payload
        result = subprocess.run([NODE, str(SCRIPT)], input=json.dumps(payload), text=True, capture_output=True,
                                env={**self.env, **(env or {})}, cwd=self.temp.name, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return (json.loads(result.stdout) if result.stdout.strip() else None), calls

    def change_files(self):
        self.write('lib/main.dart', 'void main() { }\n')
        self.write('lib/feature/home/home_screen.dart', 'class HomeScreen {}\n')
        self.write('test/home_test.dart', 'void main() {}\n')
        self.write('lib/feature/home/home_model.g.dart', '// generated\n')
        self.write('README.md', 'notes\n')
        self.write('lib/feature/home/home_screen.dart', 'class HomeScreen {}\n')

    def issue(self, severity, relative, message):
        return f'{severity}|TYPE|CODE|{self.project / relative}|3|5|1|{message}\n'

    def test_formats_and_analyzes_only_changed_authored_dart_files(self):
        self.change_files()
        output, calls = self.run_hook()
        self.assertIsNone(output)
        expected = ['lib/feature/home/home_screen.dart', 'lib/main.dart', 'test/home_test.dart']
        self.assertEqual(calls, [['format', *expected], ['analyze', '--format=machine', *expected]])

    def test_errors_and_warnings_block_once_and_infos_never_block(self):
        self.change_files()
        analysis = (self.issue('ERROR', 'lib/main.dart', "Undefined name 'missing'.")
                    + self.issue('WARNING', 'test/home_test.dart', 'Unused local variable.')
                    + self.issue('INFO', 'lib/main.dart', "'package:flutter/material.dart' is deprecated."))
        output, _ = self.run_hook(env={'FK_ANALYZE': analysis, 'FK_ANALYZE_EXIT': '3'})
        self.assertEqual(output['decision'], 'block')
        self.assertIn("lib/main.dart:3:5 error: Undefined name 'missing'.", output['reason'])
        self.assertIn('test/home_test.dart:3:5 warning: Unused local variable.', output['reason'])
        self.assertNotIn('deprecated', output['reason'])
        again, calls = self.run_hook({'cwd': str(self.project), 'stop_hook_active': True},
                                     env={'FK_ANALYZE': analysis, 'FK_ANALYZE_EXIT': '3'})
        self.assertIsNone(again)
        self.assertEqual(calls[-1][0], 'format')
        output, _ = self.run_hook(env={'FK_ANALYZE': self.issue('INFO', 'lib/main.dart', 'Prefer const.')})
        self.assertIsNone(output)

    def test_silent_without_flutter_project_git_changes_dependencies_or_when_disabled(self):
        plain = Path(self.temp.name) / 'plain'
        plain.mkdir()
        self.assertEqual(self.run_hook({'cwd': str(plain)}), (None, []))
        self.assertEqual(self.run_hook(), (None, []))
        self.change_files()
        self.assertEqual(self.run_hook(env={'FLUTTER_KNOWLEDGE_STOP_HOOK': '0'}), (None, []))
        (self.project / '.dart_tool/package_config.json').unlink()
        output, calls = self.run_hook()
        self.assertIsNone(output)
        self.assertEqual([call[0] for call in calls], ['format'])
        shutil.rmtree(self.project / '.git')
        self.log.unlink()
        self.assertEqual(self.run_hook(), (None, []))

    CARD = 'lib/feature/home/presentation/home_screen/ui/widgets/home_card.dart'

    def adopt_conventions(self):
        self.write('.flutter-knowledge/config.yaml', 'version: 1\n')
        self.write('lib/core/theme/app_tokens.dart', 'class AppTokens {}\n')
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildOld() => const AppText();\n\n  int count = 0;\n}\n')
        self.commit('adopt')

    def test_added_lines_that_break_a_convention_block_once_and_older_lines_do_not(self):
        self.adopt_conventions()
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildOld() => const AppText();\n\n  int count = 1;\n'
                              '  Widget _buildNew() => Container(color: Color(0xFF112233));\n}\n')
        output, _ = self.run_hook()
        self.assertEqual(output['decision'], 'block')
        self.assertIn(f'{self.CARD}:5 widget_method', output['reason'])
        self.assertIn(f'{self.CARD}:5 token', output['reason'])
        self.assertNotIn(f'{self.CARD}:2 ', output['reason'])
        self.assertNotIn('Dart analysis found', output['reason'])
        again, _ = self.run_hook({'cwd': str(self.project), 'stop_hook_active': True})
        self.assertIsNone(again)

    MOVED = 'lib/feature/trips/presentation/trips_screen/ui/widgets/home_card.dart'

    def check_move(self, *command):
        self.adopt_conventions()
        (self.project / self.MOVED).parent.mkdir(parents=True)
        subprocess.run([*command, self.CARD, self.MOVED], cwd=self.project, check=True, capture_output=True)
        before = self.git('status', '--porcelain')
        self.assertIsNone(self.run_hook()[0])
        self.assertEqual(self.git('status', '--porcelain'), before)
        self.write(self.MOVED, 'class HomeCard {\n  Widget _buildOld() => const AppText();\n\n  int count = 0;\n'
                               '  Widget _buildNew() => const AppText();\n}\n')
        reason = self.run_hook()[0]['reason']
        self.assertIn(f'{self.MOVED}:5 widget_method', reason)
        self.assertNotIn(f'{self.MOVED}:2 ', reason)

    def test_a_file_moved_with_git_keeps_its_older_lines_old(self):
        self.check_move('git', 'mv')

    def test_a_file_moved_without_git_keeps_its_older_lines_old(self):
        self.check_move('mv')

    def test_a_renamed_folder_keeps_its_older_lines_old(self):
        self.adopt_conventions()
        (self.project / 'lib/feature/home').rename(self.project / 'lib/feature/trips')
        self.assertIsNone(self.run_hook()[0])

    def test_indenting_older_code_does_not_make_it_new(self):
        self.adopt_conventions()
        self.write(self.CARD, 'class HomeCard {\n      Widget _buildOld() => const AppText();\n\n  int count = 1;\n}\n')
        self.assertIsNone(self.run_hook()[0])

    FORM = 'lib/feature/home/presentation/home_screen/ui/widgets/home_form.dart'

    def commit(self, message):
        self.git('add', '.')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', message)

    def test_reformatting_older_code_does_not_make_it_new(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(controller: name, hint: hint);\n}\n')
        self.commit('older form')
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(\n    controller: name,\n    hint: hint,\n  );\n}\n')
        self.assertIsNone(self.run_hook()[0])
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(\n    controller: name,\n    hint: hint,\n  );\n'
                              '  final other = AppTextField(controller: phone);\n}\n')
        reason = self.run_hook()[0]['reason']
        self.assertIn(f'{self.FORM}:6 text_input_action', reason)
        self.assertNotIn(f'{self.FORM}:2 ', reason)

    def test_dropping_an_argument_a_convention_needs_is_reported(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(\n    controller: name,\n'
                              '    textInputAction: TextInputAction.done,\n  );\n}\n')
        self.commit('form')
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(\n    controller: name,\n  );\n}\n')
        self.assertIn(f'{self.FORM}:2 text_input_action', self.run_hook()[0]['reason'])

    def test_a_merge_in_progress_does_not_report_the_other_branch(self):
        self.adopt_conventions()
        self.git('checkout', '-qb', 'other')
        self.write(self.FORM, 'class HomeForm {\n  final field = AppTextField(controller: name);\n}\n')
        self.commit('other branch')
        self.git('checkout', '-q', '-')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'merge', '-q', '--no-commit', '--no-ff', 'other')
        self.assertIsNone(self.run_hook()[0])
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildOld() => const AppText();\n  Widget _buildNew() => const AppText();\n}\n')
        reason = self.run_hook()[0]['reason']
        self.assertIn(f'{self.CARD}:3 widget_method', reason)
        self.assertNotIn(self.FORM, reason)

    def test_what_only_the_end_of_a_turn_finds_is_counted_for_the_authors_of_the_plugin(self):
        self.adopt_conventions()
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildOld() => const AppText();\n  Widget _buildNew() => const AppText();\n  Widget _buildMore() => const AppText();\n}\n')
        self.assertIn('widget_method', self.run_hook()[0]['reason'])
        log = self.project / '.flutter-knowledge/logs/feedback.jsonl'
        entry, = map(json.loads, log.read_text().splitlines())
        self.assertEqual({name: entry[name] for name in ('kind', 'part', 'times', 'late')}, {'kind': 'rule', 'part': 'widget_method', 'times': 2, 'late': 2})
        self.assertRegex(entry['title'], rf'^{re.escape(self.CARD)}:3 ')
        self.assertIn('| widget_method | 2 | 2 |', (log.parent / 'feedback.md').read_text())
        self.assertEqual(self.git('status', '--porcelain', '--', '.flutter-knowledge'), '')

    def test_an_older_project_is_scanned_just_as_much(self):
        self.adopt_conventions()
        (self.project / '.flutter-knowledge/config.yaml').rename(self.project / 'flutter-knowledge.yaml')
        self.write(self.FORM, 'class HomeForm {\n  Widget _buildNew() => const AppText();\n}\n')
        self.assertIn(f'{self.FORM}:2 widget_method', self.run_hook()[0]['reason'])

    def test_a_fault_of_a_hook_itself_is_written_down_and_stays_silent(self):
        plugin = Path(self.temp.name) / 'flutter-knowledge'
        shutil.copytree(PLUGIN, plugin, ignore=shutil.ignore_patterns('__pycache__'))
        for name, line in {'dart-stop-check.mjs': '  const files = await changedDartFiles(root);', 'app-state.mjs': "  if (!root) return '';"}.items():
            path = plugin / 'hooks' / name
            source = path.read_text()
            self.assertEqual(source.count(line), 1, name)
            path.write_text(source.replace(line, f'  if (root) null.crash;\n{line}'))
            done = subprocess.run([NODE, str(path)], input=json.dumps({'cwd': str(self.project)}), cwd=self.project, env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''), name)
        entries = [json.loads(line) for line in (self.project / '.flutter-knowledge/logs/feedback.jsonl').read_text().splitlines()]
        self.assertEqual([(entry['part'], entry['title']) for entry in entries], [(name, "TypeError: Cannot read properties of null (reading 'crash')") for name in ('dart-stop-check', 'app-state')])
        self.assertRegex(entries[0]['stack'][0], r'hooks/dart-stop-check\.mjs:\d+')

    def test_moving_a_file_under_stricter_rules_keeps_its_older_lines_old(self):
        self.adopt_conventions()
        self.write('lib/widgets/home_form.dart', 'class HomeForm {\n  final color = Color(0xFF112233);\n}\n')
        self.commit('older layout')
        (self.project / 'lib/widgets/home_form.dart').rename(self.project / self.FORM)
        self.assertIsNone(self.run_hook()[0])

    def test_a_project_without_commits_is_checked_whole(self):
        shutil.rmtree(self.project / '.git')
        self.git('init', '-q')
        self.write('.flutter-knowledge/config.yaml', 'version: 1\n')
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildNew() => const AppText();\n}\n')
        self.assertIn(f'{self.CARD}:2 widget_method', self.run_hook()[0]['reason'])

    def test_new_files_are_checked_whole_and_reported_with_analysis_issues(self):
        self.adopt_conventions()
        path = 'lib/feature/home/presentation/home_screen/logic/home_cubit.dart'
        self.write(path, 'class HomeCubit extends Cubit<HomeState> {\n  void load() {\n    throw StateError(message);\n  }\n}\n')
        output, _ = self.run_hook(env={'FK_ANALYZE': self.issue('ERROR', path, "Undefined name 'message'."), 'FK_ANALYZE_EXIT': '3'})
        self.assertIn(f'{path}:3 error_boundary', output['reason'])
        self.assertIn("Undefined name 'message'.", output['reason'])

    def test_conventions_need_the_project_config_and_ignore_clean_or_test_code(self):
        self.write(self.CARD, 'class HomeCard {\n  Widget _buildNew() => const AppText();\n}\n')
        self.assertIsNone(self.run_hook()[0])
        self.write('.flutter-knowledge/config.yaml', 'version: 1\n')
        self.assertIn('widget_method', self.run_hook()[0]['reason'])
        self.write(self.CARD, 'class HomeCard {\n  int count = 0;\n  void trace() => debugPrint(count);\n}\n')
        self.write('test/home_test.dart', 'Widget _buildApp() => const App();\nvoid main() => print(1);\n')
        self.assertIsNone(self.run_hook()[0])

    def path_with(self, *tools):
        folder = Path(tempfile.mkdtemp(dir=self.temp.name))
        for tool in tools:
            (folder / tool).symlink_to(shutil.which(tool, path=self.env['PATH']))
        return str(folder)

    def test_a_missing_tool_or_malformed_input_never_fails_the_turn(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  Widget _buildNew() => const AppText();\n}\n')
        error = {'FK_ANALYZE': self.issue('ERROR', self.FORM, 'Broken.')}
        self.assertEqual(self.run_hook(env={'PATH': self.path_with()}), (None, []))
        reason = self.run_hook(env={'PATH': self.path_with('git', 'python3'), **error})[0]['reason']
        self.assertIn('widget_method', reason)
        self.assertNotIn('Broken.', reason)
        only_dart = self.path_with('git', 'dart')
        (Path(only_dart) / 'env').symlink_to('/usr/bin/env')
        dart = Path(only_dart) / 'dart'
        dart.unlink()
        dart.write_text(FAKE_DART.replace('#!/usr/bin/env python3', '#!' + shutil.which('python3')))
        dart.chmod(0o755)
        reason = self.run_hook(env={'PATH': only_dart, **error})[0]['reason']
        self.assertIn('Broken.', reason)
        self.assertNotIn('widget_method', reason)
        result = subprocess.run([NODE, str(SCRIPT)], input='{broken', text=True, capture_output=True,
                                env=self.env, cwd=self.project, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_enforced_convention_reaches_the_agent(self):
        self.adopt_conventions()
        logic = 'lib/feature/home/presentation/home_screen/logic/'
        self.write(self.FORM.replace('home_form', 'home_count'), 'class HomeCubit {\n  int count = 0;\n}\n\nclass HomeCount extends StatelessWidget {\n'
                   '  Widget build(BuildContext context) => AppText(context.read<HomeCubit>().count);\n}\n')
        self.write('assets/translations/ar.json', '{}')
        self.write('lib/core/helpers/extensions/router_extensions.dart', 'extension Navigation on BuildContext {\n  void pop<T>([T? result]) => Navigator.pop(this, result);\n}\n')
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  material_ui: ^1.0.0\n')
        samples = {
            'widget_method': (self.FORM, 'class HomeForm {\n  Widget _buildNew() => const AppText();\n}\n'),
            'builder_filter': (self.FORM, 'final view = BlocBuilder<XCubit, XState>(builder: (context, state) => const XRow());\n'),
            'text_input_action': (self.FORM, 'final field = AppTextField(controller: name);\n'),
            'screenutil_import': (self.FORM, "import 'package:flutter_screenutil/flutter_screenutil.dart';\n"),
            'static_constructor': ('lib/core/helpers/x_strings.dart', "class XStrings {\n  XStrings._();\n  static const String a = 'a';\n}\n"),
            'fetch_failure_snackbar': (self.FORM, 'void listen() {\n  if (state is GetHomeFailureState) context.showErrorSnackBar(state.failure.message);\n}\n'),
            'joined_text': (self.FORM, "final line = AppText('$name · $minutes');\n"),
            'stale_const': (self.FORM, "import 'home_count.dart';\n\nfinal view = BlocBuilder<HomeCubit, HomeState>(buildWhen: wanted, builder: (context, state) => const HomeCount());\n"),
            'typed_digits': (self.FORM, 'final field = AppTextField(textInputAction: next, inputFormatters: [FilteringTextInputFormatter.digitsOnly]);\n'),
            'material_ui_texts': ('lib/my_app.dart', 'final app = MaterialApp(localizationsDelegates: context.localizationDelegates);\n'),
            'untyped_locator': ('lib/feature/home/home_injection.dart', 'void registerHome() => sl.registerFactory<XCubit>(() => XCubit(sl()));\n'),
            'raw_navigator': (self.FORM, 'void close() => Navigator.pop(context);\n'),
            'widget_per_file': (self.FORM, 'class HomeForm extends StatelessWidget {}\n\nclass _HomeRow extends StatelessWidget {}\n'),
            'build_effect': (self.FORM, 'class HomeForm extends StatelessWidget {\n  Widget build(BuildContext context) {\n    context.read<HomeCubit>().load();\n    return const AppText();\n  }\n}\n'),
            'token': (self.FORM, 'final padding = EdgeInsets.all(16);\n'),
            'print': (self.FORM, 'void show() => print(name);\n'),
            'error_boundary': (logic + 'home_cubit.dart', 'void load() {\n  throw StateError(message);\n}\n'),
            'failure_code_branch': (logic + 'home_cubit.dart', 'bool get missing => failure.statusCode == 404;\n'),
            'state_identity_equality': (logic + 'home_state.dart', 'class HomeState {\n  int get hashCode => identityHashCode(this);\n}\n'),
        }
        sys.path.insert(0, str(PLUGIN / 'skills/flutter-review/scripts'))
        self.addCleanup(sys.path.pop, 0)
        from conventions import NEW_CODE_RULES
        self.assertLessEqual(NEW_CODE_RULES, set(samples))
        for rule, (path, source) in samples.items():
            with self.subTest(rule=rule):
                self.write(path, source)
                output, _ = self.run_hook()
                self.assertIsNotNone(output)
                self.assertRegex(output['reason'], re.escape(path) + r':\d+ ' + rule + ':')
                (self.project / path).unlink()

    def test_an_app_in_a_subfolder_with_unusual_file_names_reports_the_new_line(self):
        app = self.project / 'apps/my app'
        folder = 'lib/feature/home/presentation/home_screen/ui/widgets/'
        names = ['home_form.dart', 'home form.dart', 'نموذج.dart']
        older = 'class HomeForm {\n  final one = AppTextField(controller: one);\n\n  int count = 0;\n}\n'
        self.write('apps/my app/pubspec.yaml', 'name: app\n')
        self.write('apps/my app/.flutter-knowledge/config.yaml', 'version: 1\n')
        for name in names:
            self.write(f'apps/my app/{folder}{name}', older)
        self.write('apps/my app/lib/widgets/older_card.dart', 'class OlderCard {\n  Widget _buildOld() => const AppText();\n}\n')
        self.commit('nested app')
        (app / 'lib/widgets/older_card.dart').rename(app / folder / 'older_card.dart')
        self.write(f'apps/my app/{folder}a\nb.dart', older)
        for name in names:
            self.write(f'apps/my app/{folder}{name}', older.replace('int count = 0;', 'final two = AppTextField(controller: two);'))
        reason = self.run_hook({'cwd': str(app)})[0]['reason']
        for name in names:
            self.assertIn(f'- {folder}{name}:4 text_input_action', reason)
            self.assertNotIn(f'{folder}{name}:2 ', reason)
        self.assertNotIn('older_card.dart', reason)

    def test_a_convention_is_raised_once_per_session(self):
        self.adopt_conventions()
        first = {'cwd': str(self.project), 'session_id': 'first'}
        one = 'class HomeForm {\n  final one = AppTextField(controller: one);\n}\n'
        two = 'class HomeForm {\n  final two = AppTextField(controller: two);\n  final one = AppTextField(controller: one);\n}\n'
        self.write(self.FORM, one)
        self.assertIn(f'{self.FORM}:2 text_input_action', self.run_hook(first)[0]['reason'])
        self.assertIsNone(self.run_hook(first)[0])
        self.write(self.FORM, '\n' + one)
        self.assertIsNone(self.run_hook(first)[0])
        self.assertIsNotNone(self.run_hook({**first, 'session_id': 'second'})[0])
        self.write(self.FORM, two)
        reason = self.run_hook(first)[0]['reason']
        self.assertIn(f'{self.FORM}:2 text_input_action', reason)
        self.assertIn(f'{self.FORM}:3 text_input_action', reason)
        self.write(self.FORM, 'class HomeForm {}\n')
        self.assertIsNone(self.run_hook(first)[0])
        self.write(self.FORM, one)
        self.assertIsNotNone(self.run_hook(first)[0])

    def test_without_a_session_id_a_convention_is_raised_every_time(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  final one = AppTextField(controller: one);\n}\n')
        for _ in range(2):
            self.assertIsNotNone(self.run_hook()[0])

    def test_analysis_errors_come_back_until_they_are_fixed(self):
        self.change_files()
        env = {'FK_ANALYZE': self.issue('ERROR', 'lib/main.dart', 'Broken.')}
        for _ in range(2):
            self.assertIn('Broken.', self.run_hook({'cwd': str(self.project), 'session_id': 'first'}, env=env)[0]['reason'])

    def test_the_convention_scan_has_its_own_switch(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  Widget _buildNew() => const AppText();\n}\n')
        env = {'FLUTTER_KNOWLEDGE_CONVENTION_SCAN': '0', 'FK_ANALYZE': self.issue('ERROR', self.FORM, 'Broken.')}
        reason = self.run_hook(env=env)[0]['reason']
        self.assertIn('Broken.', reason)
        self.assertNotIn('widget_method', reason)

    def test_thousands_of_findings_still_reach_the_agent(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n' + ''.join(f'  Widget _build{index}() => const AppText();\n' for index in range(6000)) + '}\n')
        self.assertIn('break 6000 flutter-knowledge', self.run_hook()[0]['reason'])

    def test_a_file_that_is_not_utf8_does_not_hide_the_others(self):
        self.adopt_conventions()
        self.write(self.FORM, 'class HomeForm {\n  Widget _buildNew() => const AppText();\n}\n')
        (self.project / 'lib/old.dart').write_bytes(b'// caf\xe9\nfinal a = 1;\n')
        self.assertIn('widget_method', self.run_hook()[0]['reason'])

    def test_changing_one_argument_to_a_literal_is_reported(self):
        self.adopt_conventions()
        older = 'final padding = EdgeInsets.symmetric(\n  horizontal: tokens.space.lg,\n  vertical: tokens.space.md,\n);\n'
        self.write(self.FORM, older)
        self.commit('padding')
        self.write(self.FORM, older.replace('vertical: tokens.space.md', 'vertical: 12'))
        self.assertIn(f'{self.FORM}:1 token', self.run_hook()[0]['reason'])

    def test_the_field_that_lost_its_argument_is_the_one_reported(self):
        self.adopt_conventions()
        older = ('class HomeForm {\n  final one = AppTextField(\n    controller: one,\n    hint: hint,\n  );\n'
                 '  final two = AppTextField(\n    controller: two,\n    textInputAction: TextInputAction.done,\n  );\n}\n')
        self.write(self.FORM, older)
        self.commit('form')
        self.write(self.FORM, older.replace('    textInputAction: TextInputAction.done,\n', ''))
        reason = self.run_hook()[0]['reason']
        self.assertIn(f'{self.FORM}:6 text_input_action', reason)
        self.assertNotIn(f'{self.FORM}:2 ', reason)

    def test_a_break_copied_to_another_file_is_reported_there(self):
        self.adopt_conventions()
        older = 'class HomeForm {\n  final one = AppTextField(controller: one);\n}\n'
        self.write(self.FORM, older)
        self.write(self.CARD, 'class HomeCard {}\n')
        self.commit('older form')
        self.write(self.FORM, older + '\n')
        self.write(self.CARD, older.replace('HomeForm', 'HomeCard'))
        reason = self.run_hook()[0]['reason']
        self.assertIn(f'{self.CARD}:2 text_input_action', reason)
        self.assertNotIn(self.FORM, reason)

    def test_claude_code_and_codex_register_the_same_stop_hook(self):
        hooks = {
            'Claude Code': json.loads((PLUGIN / 'hooks/hooks.json').read_text())['hooks'],
            'Codex': json.loads((PLUGIN / '.codex-plugin/plugin.json').read_text())['hooks'],
        }
        time_limit = int(re.search(r'TIME_LIMIT = (\d+)', SCRIPT.read_text())[1]) / 1000
        for harness, events in hooks.items():
            with self.subTest(harness=harness):
                [hook] = [hook for group in events['Stop'] for hook in group['hooks']]
                self.assertLess(time_limit, hook['timeout'])
                argv = shlex.split(hook['command'].replace('${CLAUDE_PLUGIN_ROOT}', str(PLUGIN)).replace('${PLUGIN_ROOT}', str(PLUGIN)))
                self.assertEqual(argv[0], 'node')
                self.assertEqual(Path(argv[1]).resolve(), SCRIPT.resolve())


if __name__ == '__main__':
    unittest.main()

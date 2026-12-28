import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SCRIPT = PLUGIN / 'hooks/guard-generated-dart.mjs'
NODE = shutil.which('node')


@unittest.skipUnless(NODE, 'node is required to execute the generated-file guard')
class GeneratedGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='generated-guard-')
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'app'
        (self.project / 'lib/core/l10n').mkdir(parents=True)
        (self.project / 'pubspec.yaml').write_text('name: app\n')
        self.env = {**os.environ}
        self.env.pop('FLUTTER_KNOWLEDGE_GENERATED_GUARD', None)

    def run_guard(self, payload, env=None):
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        result = subprocess.run([NODE, str(SCRIPT)], input=raw, text=True, capture_output=True,
                                env={**self.env, **(env or {})}, cwd=self.temp.name, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout) if result.stdout.strip() else None
        return output.get('hookSpecificOutput', output) if output else None

    def edit(self, relative, tool='Edit'):
        return {'cwd': str(self.project), 'tool_name': tool, 'tool_input': {'file_path': str(self.project / relative)}}

    def patch(self, text, cwd=None):
        return {'cwd': str(cwd or self.project), 'tool_name': 'apply_patch', 'tool_input': {'command': text}}

    def shell(self, command, **extra):
        return {'cwd': str(self.project), 'hook_event_name': 'PostToolUse', 'tool_name': 'Bash',
                'tool_input': {'command': command}, 'duration_ms': 400, **extra}

    def assert_denied(self, output, *texts):
        self.assertIsNotNone(output)
        self.assertEqual(output['hookEventName'], 'PreToolUse')
        self.assertEqual(output['permissionDecision'], 'deny')
        for text in texts:
            self.assertIn(text, output['permissionDecisionReason'])

    def test_denies_every_generated_suffix_for_edit_and_write(self):
        for name in ('trip_model.g.dart', 'trip_state.freezed.dart', 'trip_test.mocks.dart',
                     'app_router.gr.dart', 'assets.gen.dart'):
            for tool in ('Edit', 'Write'):
                with self.subTest(name=name, tool=tool):
                    output = self.run_guard(self.edit('lib/feature/trips/' + name, tool))
                    self.assert_denied(output, 'lib/feature/trips/' + name, 'dart run build_runner build')

    def test_locale_keys_denial_names_its_generator_and_output_folder(self):
        output = self.run_guard(self.edit('lib/shared/l10n/locale_keys.g.dart', 'Write'))
        self.assert_denied(
            output, 'en.json', 'ar.json',
            'dart run easy_localization:generate -S assets/translations -O lib/shared/l10n -f keys -o locale_keys.g.dart')
        self.assertNotIn('build_runner', output['permissionDecisionReason'])

    def test_allows_authored_dart_and_other_files(self):
        for name in ('lib/feature/trips/trip_model.dart', 'lib/main.dart', 'assets/translations/en.json', 'pubspec.yaml'):
            with self.subTest(name=name):
                self.assertIsNone(self.run_guard(self.edit(name)))

    def test_denies_codex_patches_that_add_update_or_move_to_generated_files(self):
        for header in ('*** Add File: lib/core/l10n/locale_keys.g.dart',
                       '*** Update File: lib/core/l10n/locale_keys.g.dart',
                       '  *** Update File: lib/core/l10n/locale_keys.g.dart',
                       '*** Update File: lib/keys.dart\n*** Move to: lib/core/l10n/locale_keys.g.dart'):
            with self.subTest(header=header):
                output = self.run_guard(self.patch(f'*** Begin Patch\n{header}\n@@\n+x\n*** End Patch'))
                self.assert_denied(output, 'lib/core/l10n/locale_keys.g.dart')

    def test_allows_codex_patches_for_authored_files_and_generated_deletions(self):
        text = ('*** Begin Patch\n*** Update File: lib/main.dart\n@@\n-a\n+see *** Add File: lib/a.g.dart\n'
                '*** Delete File: lib/old.g.dart\n*** End Patch')
        self.assertIsNone(self.run_guard(self.patch(text)))

    def test_resolves_patch_paths_from_a_nested_working_directory(self):
        output = self.run_guard(self.patch('*** Begin Patch\n*** Add File: l10n/locale_keys.g.dart\n+x\n*** End Patch',
                                           cwd=self.project / 'lib/core'))
        self.assert_denied(output, '-O lib/core/l10n')

    def test_reports_a_shell_command_that_changed_a_generated_file_by_hand(self):
        keys = self.project / 'lib/core/l10n/locale_keys.g.dart'
        keys.write_text('abstract class LocaleKeys {}\n')
        scripts = ("python3 - <<'EOF'\npath = 'lib/core/l10n/locale_keys.g.dart'\nopen(path, 'a').write('x')\nEOF",
                   "cd lib/core/l10n && sed -i '' 's/a/b/' locale_keys.g.dart",
                   'cat > lib/core/l10n/locale_keys.g.dart <<EOF\nx\nEOF\nflutter analyze')
        for command in scripts:
            with self.subTest(command=command):
                output = self.run_guard(self.shell(command, duration_ms=30000))
                self.assertEqual(output['decision'], 'block')
                self.assertIn('lib/core/l10n/locale_keys.g.dart by hand', output['reason'])
                self.assertIn('dart run easy_localization:generate', output['reason'])

    def test_silent_about_shell_commands_that_did_not_hand_edit_a_generated_file(self):
        keys = self.project / 'lib/core/l10n/locale_keys.g.dart'
        keys.write_text('abstract class LocaleKeys {}\n')
        edit = "sed -i '' 's/a/b/' lib/core/l10n/locale_keys.g.dart"
        for command in ('dart run easy_localization:generate -o locale_keys.g.dart',
                        'dart run build_runner build && grep a lib/core/l10n/locale_keys.g.dart',
                        'git checkout lib/core/l10n/locale_keys.g.dart', './tool/generate.sh && cat locale_keys.g.dart',
                        "python3 - <<'EOF'\nopen('lib/main.dart', 'a')\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_guard(self.shell(command)))
        self.assertIsNone(self.run_guard(self.shell(edit), env={'FLUTTER_KNOWLEDGE_GENERATED_GUARD': '0'}))
        without_duration = self.shell(edit)
        del without_duration['duration_ms']
        self.assertIsNone(self.run_guard(without_duration))
        os.utime(keys, (keys.stat().st_atime, keys.stat().st_mtime - 60))
        self.assertIsNone(self.run_guard(self.shell('cat lib/core/l10n/locale_keys.g.dart')))

    def test_silent_outside_a_flutter_project_when_disabled_or_on_bad_input(self):
        outside = {'cwd': self.temp.name, 'tool_name': 'Write',
                   'tool_input': {'file_path': str(Path(self.temp.name) / 'plain/model.g.dart')}}
        self.assertIsNone(self.run_guard(outside))
        self.assertIsNone(self.run_guard(self.edit('lib/a.g.dart'), env={'FLUTTER_KNOWLEDGE_GENERATED_GUARD': '0'}))
        for payload in ('{broken', '', '[]', 'null', '{"tool_input": null}', '{"tool_input": {"file_path": 7}}'):
            with self.subTest(payload=payload):
                self.assertIsNone(self.run_guard(payload))

    def test_a_command_in_another_checkout_names_it_for_the_tools_once(self):
        top = Path(self.temp.name).resolve()
        for folder in ('app', 'other', 'app/packages/own'):
            (top / folder / 'lib').mkdir(parents=True, exist_ok=True)
            (top / folder / 'pubspec.yaml').write_text('name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        for folder in ('app', 'other'):
            (top / folder / 'lib/main.dart').write_text('')

        def told(folder, session='one'):
            env = {'CLAUDE_PROJECT_DIR': str(self.project), 'TMPDIR': str(top)}
            return self.run_guard(self.shell('flutter run', cwd=str(top / folder), session_id=session), env=env)

        self.assertIn(f'give `drive_app` `"project": "{top / "other"}"`', told('other/lib')['additionalContext'])
        self.assertIsNone(told('other'))
        self.assertIsNotNone(told('other', session='two'))
        for folder in ('app', 'app/lib', 'app/packages/own', '.'):
            with self.subTest(folder=folder):
                self.assertIsNone(told(folder, session='three'))

    def test_claude_code_and_codex_declare_the_guard_for_their_edit_tools(self):
        claude = json.loads((PLUGIN / 'hooks/hooks.json').read_text())['hooks']['PreToolUse']
        codex = json.loads((PLUGIN / '.codex-plugin/plugin.json').read_text())['hooks']['PreToolUse']
        for groups, matcher, root in ((claude, 'Edit|Write', '${CLAUDE_PLUGIN_ROOT}'), (codex, 'apply_patch|Edit|Write', '${PLUGIN_ROOT}')):
            group, = [group for group in groups if group['matcher'] == matcher]
            self.assertEqual([hook['command'] for hook in group['hooks']], [f'node "{root}/hooks/guard-generated-dart.mjs"'])
        after = json.loads((PLUGIN / 'hooks/hooks.json').read_text())['hooks']['PostToolUse']
        self.assertEqual([(group['matcher'], hook['command']) for group in after for hook in group['hooks'] if 'guard-generated-dart' in hook['command']],
                         [('Bash', 'node "${CLAUDE_PLUGIN_ROOT}/hooks/guard-generated-dart.mjs"')])


if __name__ == '__main__':
    unittest.main()

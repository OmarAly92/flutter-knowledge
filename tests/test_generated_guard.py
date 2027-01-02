import hashlib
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
                        "python3 - <<'EOF'\nsubprocess.run(['dart', 'run', 'easy_localization:generate', '-o', 'locale_keys.g.dart'])\nEOF",
                        "python3 - <<'EOF'\nopen('lib/main.dart', 'a')\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_guard(self.shell(command)))
        self.assertIsNone(self.run_guard(self.shell(edit), env={'FLUTTER_KNOWLEDGE_GENERATED_GUARD': '0'}))
        without_duration = self.shell(edit)
        del without_duration['duration_ms']
        self.assertIsNone(self.run_guard(without_duration))
        os.utime(keys, (keys.stat().st_atime, keys.stat().st_mtime - 60))
        self.assertIsNone(self.run_guard(self.shell('cat lib/core/l10n/locale_keys.g.dart')))

    def test_keys_that_hold_what_the_texts_hold_are_right_however_they_were_written(self):
        texts = self.project / 'assets/translations'
        texts.mkdir(parents=True)
        (texts / 'en.json').write_text('{"trips": {"title": "Trips", "gender": "Gender", "count": {"one": "One", "other": "{}"}}}')
        (texts / 'ar.json').write_text('{"trips": {"title": "رحلات", "empty": "لا رحلات"}}')
        keys = self.project / 'lib/core/l10n/locale_keys.g.dart'
        held = ('trips.title', 'trips.gender', 'trips.count', 'trips', 'trips.empty')
        write = self.shell("python3 - <<'EOF'\nopen('lib/core/l10n/locale_keys.g.dart', 'w')\nEOF")
        for paths, is_right in ((held, True), (held[:-1], False), ((*held, 'trips.gone'), False)):
            with self.subTest(paths=paths):
                lines = [f"  static const {path.replace('.', '_')} = '{path}';" for path in paths]
                keys.write_text('\n'.join(['abstract class LocaleKeys {', *lines, '}', '']))
                self.assertEqual(self.run_guard(write) is None, is_right)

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

    def test_pictures_put_together_by_hand_are_told_of_the_script_for_it_once(self):
        by_hand = "python3 - <<'E'\nfrom PIL import Image\nsheet = Image.new('RGB', (800, 900))\nsheet.paste(Image.open('a.png'), (0, 0))\nE"
        told = lambda command, **extra: self.run_guard(self.shell(command, session_id='one', **extra), env={'TMPDIR': self.temp.name})
        self.assertIsNone(told("python3 -c \"from PIL import Image; print(Image.open('a.png').size)\""))
        self.assertIsNone(told(by_hand, cwd=self.temp.name))
        hint = told(by_hand)['additionalContext']
        script = Path(hint.split('`python3 "')[1].split('"')[0])
        self.assertTrue(script.is_file() and script.name == 'sheet.py', hint)
        self.assertIsNone(told(by_hand))
        self.assertIsNotNone(told(by_hand, agent_id='helper'))

    def test_a_phone_filmed_by_hand_is_told_of_the_step_for_it_once(self):
        told = lambda command, session='three', **extra: self.run_guard(self.shell(command, session_id=session, **extra), env={'TMPDIR': self.temp.name})
        for other in ('xcrun simctl io booted screenshot a.png', 'grep -rn screenrecording lib', 'echo recordVideo'):
            self.assertIsNone(told(other), other)
        by_hand = 'xcrun simctl io booted recordVideo --codec h264 a.mov & sleep 5; kill -INT $!'
        servers = Path(self.temp.name) / f"flutter-knowledge-servers-{hashlib.sha256(str(self.project).encode()).hexdigest()}.json"
        for facts in ({}, {'pids': [os.getpid()]}, {'pids': [os.getpid()], 'offered': {os.getpid(): {'session': 'three', 'names': ['drive_app']}}}):
            servers.write_text(json.dumps(facts))
            self.assertIsNone(told(by_hand), 'this session has no such step')
        servers.write_text(json.dumps({'pids': [os.getpid()], 'offered': {os.getpid(): {'names': ['drive_app', 'record']}}}))
        self.assertIsNone(told(by_hand, cwd=self.temp.name))
        self.assertIn('with `record <name>` as its first step', told(by_hand)['additionalContext'])
        self.assertIsNone(told(by_hand))
        self.assertIsNotNone(told('adb -s emulator-5554 shell screenrecord /sdcard/a.mp4', session='four'))

    def test_files_moved_by_hand_with_their_imports_are_told_of_the_script_for_it_once(self):
        told = lambda command, **extra: self.run_guard(self.shell(command, session_id='two', **extra), env={'TMPDIR': self.temp.name})
        by_hand = "git mv lib/a/x.dart lib/b/x.dart && grep -rl 'a/x.dart' lib | xargs sed -i '' 's#a/x.dart#b/x.dart#'"
        self.assertIsNone(told('git mv lib/a/x.dart lib/b/x.dart'))
        self.assertIsNone(told("mv build/x.txt notes.txt; sed -i '' 's/a/b/' lib/a.dart"))
        hint = told(by_hand)['additionalContext']
        self.assertTrue(Path(hint.split('`node "')[1].split('"')[0]).is_file(), hint)
        self.assertIsNone(told(by_hand))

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

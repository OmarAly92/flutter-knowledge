import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SCRIPT = PLUGIN / 'hooks/guard-package-files.mjs'
SERVER = PLUGIN / 'mcp/server.mjs'
NODE = shutil.which('node')
CACHE = '~/.pub-cache/hosted/pub.dev'


@unittest.skipUnless(NODE, 'node is required to execute the package-files guard')
class PackageGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='package-guard-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.project = self.base / 'app'
        (self.project / 'lib').mkdir(parents=True)
        (self.project / 'pubspec.yaml').write_text('name: app\n')
        self.env = {**os.environ, 'TMPDIR': str(self.base)}
        for name in ('CLAUDE_PROJECT_DIR', 'FLUTTER_KNOWLEDGE_PACKAGE_GUARD'):
            self.env.pop(name, None)

    def start_server(self, cwd=None):
        server = subprocess.Popen([NODE, str(SERVER)], cwd=cwd or self.project, env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(server.stdout.close)
        self.addCleanup(self.stop_server, server)
        server.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}}) + '\n')
        server.stdin.flush()
        server.stdout.readline()
        return server

    def stop_server(self, server):
        if not server.stdin.closed:
            server.stdin.close()
        server.wait(timeout=20)

    def run_guard(self, payload, env=None):
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        result = subprocess.run([NODE, str(SCRIPT)], input=raw, text=True, capture_output=True,
                                env={**self.env, **(env or {})}, cwd=self.base, timeout=30)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        if not result.stdout.strip():
            return None
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual((output['hookEventName'], output['permissionDecision']), ('PreToolUse', 'deny'))
        return output['permissionDecisionReason']

    def shell(self, command, **extra):
        return {'session_id': 's1', 'cwd': str(self.project), 'tool_name': 'Bash', 'tool_input': {'command': command, **extra}}

    def read(self, path, **extra):
        return {'session_id': 's1', 'cwd': str(self.project), 'tool_name': 'Read', 'tool_input': {'file_path': path, **extra}}

    def test_names_the_call_that_replaces_a_command(self):
        self.start_server()
        cases = {
            f'cat {CACHE}/dio-5.9.0/lib/src/dio.dart | head -40': '`package: dio`, `find: lib/src/dio.dart`',
            f"grep -rn 'class Box' /Users/x/.pub-cache/hosted/pub.dev/parcel-2.1.0/lib": '`package: parcel`',
            f"cat lib/main.dart; d=$(ls -d {CACHE}/motor-1* | tail -1); sed -n '1,40p' $d/lib/motor.dart": '`package: motor`',
            f'cd {CACHE}/easy_localization-3.0.8/lib; cat src/asset_loader.dart': '`package: easy_localization`',
            f'd={CACHE}/dio_smart_retry-7.0.1; cat $d/lib/a.dart': '`package: dio_smart_retry`',
            f'cd {CACHE}; for v in 8.3.1 9.0.1; do cat package_info_plus-$v/pubspec.yaml; done': '`package`',
            f'ls {CACHE} | grep -E "intl|motor"': '`package`',
            f"ls {CACHE}/ | grep '^motor'; d=$(ls -d {CACHE}/motor-1* | tail -1); cat $d/lib/motor.dart": '`package: motor`',
            'cat "$PUB_CACHE/hosted/pub.dev/dio-5.9.0/CHANGELOG.md"': '`package: dio`, `find: CHANGELOG.md`',
            "find ~/.pub-cache -name 'motor*' -maxdepth 4": '`package`',
            'grep -rn "class Carousel" /opt/flutter/packages/flutter/lib': '`package: flutter`',
            'sed -n 1,9p "$(dirname $(which flutter))/../packages/flutter_localizations/lib/src/l10n.dart"': '`package: flutter_localizations`, `find: lib/src/l10n.dart`',
            'cat ~/.pub-cache/git/parcel-3f2a/lib/parcel.dart': '`package: parcel`, `find: lib/parcel.dart`',
        }
        for command, call in cases.items():
            with self.subTest(command=command):
                reason = self.run_guard(self.shell(command))
                self.assertIsNotNone(reason)
                self.assertIn('`package_source`', reason)
                self.assertIn(call, reason)
                self.assertIn('without the package files', reason)
        reason = self.run_guard(self.read('/Users/x/.pub-cache/hosted/pub.dev/dio-5.9.0/lib/src/dio.dart', offset=40, limit=51))
        self.assertIn('`package: dio`, `find: lib/src/dio.dart:40-90`', reason)
        self.assertNotIn('without the package files', reason)
        self.assertIn('`find: lib/src/widgets/basic.dart`', self.run_guard(self.read('/opt/flutter/packages/flutter/lib/src/widgets/basic.dart')))

    def test_the_same_call_runs_when_the_agent_sends_it_again(self):
        self.start_server()
        command = f'cat {CACHE}/dio-5.9.0/lib/dio.dart'
        self.assertIn('send the same call again', self.run_guard(self.shell(command, description='Read dio')))
        self.assertIsNone(self.run_guard(self.shell(command, description='Read it anyway')))
        self.assertIsNotNone(self.run_guard(self.shell(command.replace('dio.dart', 'src/dio.dart'))))
        self.assertIsNotNone(self.run_guard({**self.shell(command), 'session_id': 's2'}))

    def test_leaves_everything_else_alone(self):
        self.start_server()
        for command in ('cat lib/main.dart', 'flutter pub get', f'rm -rf {CACHE}/dio-5.9.0', f'cp -r {CACHE}/dio-5.9.0 packages/dio', f'du -sh {CACHE}',
                        'export PUB_CACHE=/tmp/.pub-cache', 'PUB_CACHE=/tmp/.pub-cache flutter pub get', "grep -rn '.pub-cache' .gitignore README.md",
                        'cat packages/flutter/lib/main.dart', f'cat {CACHE}/firebase_core-3.1.0/android/build.gradle', f'ls {CACHE}/drift-2.0.0/bin',
                        f'dart run {CACHE}/drift-2.0.0/lib/tool.dart'):
            with self.subTest(command=command):
                self.assertIsNone(self.run_guard(self.shell(command)))
        for path in (self.project / 'lib/main.dart', '/Users/x/.pub-cache/hosted/pub.dev/firebase_core-3.1.0/ios/firebase_core.podspec'):
            with self.subTest(path=path):
                self.assertIsNone(self.run_guard(self.read(str(path))))

    def test_silent_without_the_tools_when_switched_off_or_on_bad_input(self):
        command = f'cat {CACHE}/dio-5.9.0/lib/dio.dart'
        self.assertIsNone(self.run_guard(self.shell(command)))
        server = self.start_server()
        self.assertIsNone(self.run_guard(self.shell(command), env={'FLUTTER_KNOWLEDGE_PACKAGE_GUARD': '0'}))
        self.assertIsNone(self.run_guard({**self.shell(command), 'cwd': str(self.base)}))
        for payload in ('{broken', '', '[]', 'null', '{"tool_input": null}', '{"tool_input": {"command": 7}}'):
            with self.subTest(payload=payload):
                self.assertIsNone(self.run_guard(payload))
        other = self.start_server()
        self.stop_server(server)
        self.assertIsNotNone(self.run_guard(self.shell(command)))
        other.kill()
        other.wait(timeout=20)
        self.assertIsNone(self.run_guard(self.shell(command + ' ')))

    def test_silent_about_the_sdk_in_a_project_that_belongs_to_it(self):
        sdk = self.base / 'flutter'
        package = sdk / 'packages/flutter'
        (package / 'lib').mkdir(parents=True)
        (package / 'pubspec.yaml').write_text('name: flutter\n')
        config = package / '.dart_tool/package_config.json'
        config.parent.mkdir()
        config.write_text(json.dumps({'flutterRoot': sdk.as_uri(), 'packages': []}))
        self.start_server(cwd=package)
        self.assertIsNone(self.run_guard({**self.shell(f'cat {package}/lib/material.dart'), 'cwd': str(package)}))

    def test_claude_code_runs_it_only_for_calls_that_name_package_files(self):
        claude = json.loads((PLUGIN / 'hooks/hooks.json').read_text())['hooks']['PreToolUse']
        codex = json.loads((PLUGIN / '.codex-plugin/plugin.json').read_text())['hooks']['PreToolUse']
        group, = [group for group in claude if group['matcher'] == 'Bash|Read']
        self.assertEqual([hook['if'] for hook in group['hooks']], [
            'Bash(*pub-cache*)', 'Bash(*PUB_CACHE*)', 'Bash(*packages/flutter*)', 'Read(//**/.pub-cache/**)', 'Read(//**/packages/flutter*/lib/**)'])
        self.assertEqual({(hook['command'], *hook['args']) for hook in group['hooks']}, {('node', '${CLAUDE_PLUGIN_ROOT}/hooks/guard-package-files.mjs')})
        shell, = [group for group in codex if group['matcher'] == 'Bash']
        self.assertEqual([hook['command'] for hook in shell['hooks']], ['node "${PLUGIN_ROOT}/hooks/guard-package-files.mjs"'])


if __name__ == '__main__':
    unittest.main()

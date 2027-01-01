import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/real_use.py'


class RealUseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def session(self, name, version, *entries):
        lines = [{'type': 'attachment', 'timestamp': '2026-12-20T10:00:00Z', 'content': f'/plugins/cache/x/flutter-knowledge/{version}/skills/flutter-knowledge/SKILL.md'}]
        for index, entry in enumerate(entries):
            tool, given, wait, answer = entry
            at = lambda second: f'2026-12-20T10:{index:02}:{second:02}Z'
            lines.append({'type': 'assistant', 'timestamp': at(1), 'message': {'id': f'{name}-{index}', 'usage': {'output_tokens': 100}, 'content': [{'type': 'tool_use', 'id': f't{index}', 'name': tool, 'input': given}]}})
            lines.append({'type': 'user', 'timestamp': at(1 + wait), 'message': {'content': [{'type': 'tool_result', 'tool_use_id': f't{index}', 'content': answer}]}})
        path = self.home / name / 'one.jsonl'
        path.parent.mkdir(parents=True)
        path.write_text('\n'.join(map(json.dumps, lines)) + '\n{broken\n')

    def report(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), '--home', str(self.home), *args], capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr

    def row(self, text, part, name):
        lines = next(block for block in text.split('\n\n') if block.startswith(part)).splitlines()
        return next(line for line in lines if line.startswith(name))[42:].split('  ')

    def test_each_version_has_its_own_numbers_and_no_text_of_a_project_is_shown(self):
        drive = 'mcp__plugin_flutter-knowledge_flutter-knowledge__drive_app'
        self.session('-secret-client-app', '2.16.0', ('Bash', {'command': 'cd app && flutter test test/secret_name_test.dart'}, 40, 'All passed'), ('Bash', {'command': 'cat lib/secret_client.dart'}, 1, ''))
        self.session('-other-app', '2.17.0', (drive, {'steps': ['tap Secret', 'look', 'fit']}, 5, 'On the screen now'), (drive, {'steps': ['as seller: match a.png', 'look']}, 9, [{'type': 'text', 'text': 'As seller:\nStep 1, `match a.png`: there is no picture'}]),
                     ('Bash', {'command': "python3 - <<'E'\nsheet = Image.new('RGB', (1, 1))\nsheet.paste(one)\nE"}, 3, ''), ('Read', {'file_path': '/x/skills/golden-tests/references/capture.md'}, 1, ''), ('Skill', {'skill': 'flutter-knowledge:golden-tests'}, 1, ''),
                     ('Skill', {'skill': 'secret-client-rules'}, 1, ''), ('Read', {'file_path': '/x/skills/secret-client-rules/references/secret.md'}, 1, ''))
        code, text, _ = self.report()
        cells = lambda part, name: [cell for cell in self.row(text, part, name) if cell.strip()]
        self.assertEqual((code, 'ecret' in text, 'client' in text), (0, False, False))
        self.assertEqual([cell.strip() for cell in cells('Calls and', 'tests by hand')], ['1 x 40.0 s', '-'])
        self.assertEqual([cell.strip() for cell in cells('Calls and', 'drive_app')], ['-', '2 x 7.0 s'])
        self.assertEqual([cell.strip() for cell in cells('Calls that', 'drive_app')], ['-', '50 %'])
        self.assertEqual([cell.strip() for cell in cells('Steps', 'look')], ['0.0', '285.7'])
        self.assertEqual([cell.strip() for cell in cells('Steps', 'two people')], ['0.0', '142.9'])
        self.assertEqual([cell.strip() for cell in cells('Calls and', 'pictures put')], ['-', '1 x 3.0 s'])
        self.assertIn('golden-tests/references/capture.md', text)
        self.assertEqual([cell.strip() for cell in cells('Skills', 'any other')], ['0', '1'])

    def test_only_the_wanted_sessions_and_versions_are_counted(self):
        self.session('-one', '2.15.0', ('Bash', {'command': 'flutter analyze'}, 2, ''))
        self.session('-two', '2.16.0', ('Bash', {'command': 'flutter analyze'}, 2, ''))
        self.assertNotIn('2.15.0', self.report('--versions', '1')[1])
        self.assertNotIn('2.16.0', self.report('--folders', 'one')[1])
        self.assertEqual(self.report('--folders', 'none')[0::2], (1, 'No session here has used the plugin.\n'))
        self.assertEqual(self.report('--since', '2027-01-01')[0], 1)


if __name__ == '__main__':
    unittest.main()

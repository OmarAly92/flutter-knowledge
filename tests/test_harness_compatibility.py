import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/flutter-knowledge'
SKILLS = PLUGIN / 'skills'
NODE = shutil.which('node')


def read_json(path):
    return json.loads(path.read_text())


def skill_files(directory):
    return {path.resolve() for path in directory.glob('*/SKILL.md')}


def map_body():
    return (SKILLS / 'flutter-knowledge/SKILL.md').read_text().split('---', 2)[2].strip()


def without_code_blocks(path):
    return re.sub(r'```.*?```', '', path.read_text(), flags=re.DOTALL)


def heading_anchors(path):
    headings = re.findall(r'^#{1,6}\s+(.*)$', without_code_blocks(path), re.MULTILINE)
    plain = [re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', heading) for heading in headings]
    return {re.sub(r'[^\w\- ]', '', heading.strip().lower()).replace(' ', '-') for heading in plain}


def broken_links(directory):
    broken = []
    for source in sorted(directory.rglob('*.md')):
        for target in re.findall(r'\]\((?!https?:|mailto:)([^)\s]+)\)', without_code_blocks(source)):
            name, _, anchor = target.partition('#')
            destination = (source.parent / name).resolve() if name else source
            if not destination.exists() or (anchor and destination.suffix == '.md' and anchor not in heading_anchors(destination)):
                broken.append(f'{source.relative_to(directory)}: {target}')
    return broken


class HarnessDiscoveryTests(unittest.TestCase):
    def test_links_between_skill_files_resolve(self):
        self.assertEqual(broken_links(SKILLS), [])
        with tempfile.TemporaryDirectory(prefix='harness-links-') as temp:
            root = Path(temp)
            (root / 'b.md').write_text('# A `real` heading\n')
            (root / 'a.md').write_text('[ok](b.md#a-real-heading) [file](gone.md) [anchor](b.md#gone) [web](https://example.invalid/x)\n```\n[code](gone.md)\n```\n')
            self.assertEqual(broken_links(root), ['a.md: gone.md', 'a.md: b.md#gone'])

    def test_the_map_names_every_other_skill(self):
        body = map_body()
        missing = [path.parent.name for path in skill_files(SKILLS)
                   if path.parent.name != 'flutter-knowledge' and f'`{path.parent.name}`' not in body]
        self.assertEqual(missing, [])

    def test_licence_keeps_the_upstream_author_notice(self):
        self.assertIn('Copyright (c) 2026 Mohamed Draz', (PLUGIN / 'LICENSE').read_text())

    def test_skill_catalog_has_names_descriptions_and_implicit_invocation(self):
        files = skill_files(SKILLS)
        self.assertEqual(len(files), 22)
        for path in sorted(files):
            with self.subTest(skill=path.parent.name):
                text = path.read_text()
                self.assertTrue(text.startswith('---\n'))
                fields = dict(line.split(':', 1) for line in text.split('---', 2)[1].splitlines() if ':' in line)
                self.assertEqual(fields['name'].strip(), path.parent.name)
                self.assertTrue(fields['description'].strip())
                self.assertNotIn(fields.get('disable-model-invocation', '').strip().lower(), ('true', 'yes', 'on'))

    def test_skill_frontmatter_is_valid_yaml(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML unavailable: strict frontmatter parsing skipped')
        for path in sorted(skill_files(SKILLS)):
            with self.subTest(skill=path.parent.name):
                frontmatter = yaml.safe_load(path.read_text().split('---', 2)[1])
                self.assertEqual(frontmatter['name'], path.parent.name)
                self.assertIsInstance(frontmatter['description'], str)

    def test_marketplaces_and_manifests_resolve_the_shared_catalog(self):
        claude = read_json(ROOT / '.claude-plugin/marketplace.json')['plugins']
        codex = read_json(ROOT / '.agents/plugins/marketplace.json')['plugins']
        claude_entry, = [entry for entry in claude if entry['name'] == 'flutter-knowledge']
        codex_entry, = [entry for entry in codex if entry['name'] == 'flutter-knowledge']
        claude_root = ROOT / claude_entry['source']
        codex_root = ROOT / codex_entry['source']['path']
        self.assertEqual(codex_entry['source']['source'], 'local')
        manifests = [
            ('Claude Code', claude_root, claude_root / '.claude-plugin/plugin.json', './skills'),
            ('Codex', codex_root, codex_root / '.codex-plugin/plugin.json', None),
            ('Cursor', ROOT, ROOT / '.cursor-plugin/plugin.json', None),
            ('Kimi', ROOT, ROOT / '.kimi-plugin/plugin.json', None),
        ]
        for harness, base, manifest_path, implicit_path in manifests:
            with self.subTest(harness=harness):
                manifest = read_json(manifest_path)
                self.assertEqual(manifest['name'], 'flutter-knowledge')
                directory = base / (implicit_path or manifest['skills'])
                self.assertEqual(directory.resolve(), SKILLS.resolve())
                self.assertEqual(skill_files(directory), skill_files(SKILLS))

    def test_claude_code_and_codex_declare_the_same_hook_scripts(self):
        def declared(events):
            return {(event, Path(script).name, *part)
                    for event, groups in events.items() for group in groups for hook in group['hooks']
                    for _, script, *part in [[hook['command'], *hook['args']] if 'args' in hook else shlex.split(hook['command'])]}

        claude = declared(read_json(PLUGIN / 'hooks/hooks.json')['hooks'])
        codex = declared(read_json(PLUGIN / '.codex-plugin/plugin.json')['hooks'])
        self.assertEqual(claude - codex, {('PostToolUse', 'guard-generated-dart.mjs')})
        self.assertEqual(codex - claude, set())
        self.assertEqual({name for _, name, *_ in claude}, {path.name for path in (PLUGIN / 'hooks').glob('*.mjs')})

    def test_claude_code_and_codex_start_the_same_server_each_in_its_own_way(self):
        claude = read_json(PLUGIN / '.claude-plugin/plugin.json')['mcpServers']
        codex = read_json(PLUGIN / '.codex-plugin/plugin.json')['mcpServers']
        self.assertEqual(claude, {'flutter': {'command': 'node', 'args': ['${CLAUDE_PLUGIN_ROOT}/mcp/server.mjs']}})
        self.assertEqual(codex, {'flutter': {'command': 'node', 'args': ['./mcp/server.mjs'], 'cwd': '.'}})
        self.assertFalse((PLUGIN / '.mcp.json').exists(), 'Codex would read it next to its own manifest')

    def test_the_map_and_its_reference_name_the_tools_the_server_has(self):
        tools = set(re.findall(r"^    name: '(\w+)'", (PLUGIN / 'mcp/server.mjs').read_text(), re.MULTILINE))
        reference = (SKILLS / 'flutter-knowledge/references/dart-mcp.md').read_text().split('## The official server')[0]
        self.assertEqual({tool for tool in tools if f'`{tool}`' not in reference}, set())
        self.assertEqual({tool for tool in tools if f'`{tool}`' not in map_body()}, {'hot_restart'})

    def test_gemini_context_includes_every_skill_and_existing_references(self):
        manifest = read_json(ROOT / 'gemini-extension.json')
        context = ROOT / manifest['contextFileName']
        includes = [ROOT / line[1:] for line in context.read_text().splitlines() if line.startswith('@')]
        self.assertTrue(includes)
        self.assertTrue(all(path.is_file() for path in includes))
        skills = [path.resolve() for path in includes if path.name == 'SKILL.md']
        self.assertEqual(len(skills), len(set(skills)))
        self.assertEqual(set(skills), skill_files(SKILLS))

    def test_pi_package_and_opencode_entry_points_exist(self):
        package = read_json(ROOT / 'package.json')
        self.assertEqual(package['type'], 'module')
        self.assertTrue((ROOT / package['main']).is_file())
        self.assertEqual((ROOT / package['main']).resolve(), (ROOT / '.opencode/plugins/flutter-knowledge.js').resolve())
        extensions = [ROOT / item for item in package['pi']['extensions']]
        self.assertIn((ROOT / '.pi/extensions/flutter-knowledge.ts').resolve(), [path.resolve() for path in extensions])
        self.assertTrue(all(path.is_file() for path in extensions))
        registered = set().union(*(skill_files(ROOT / item) for item in package['pi']['skills']))
        self.assertEqual(registered, skill_files(SKILLS))

    @unittest.skipUnless(shutil.which('bash'), 'bash unavailable: installer execution skipped')
    def test_installer_links_the_catalog_in_an_isolated_target_and_is_repeatable(self):
        with tempfile.TemporaryDirectory(prefix='harness-install-') as temp:
            target = Path(temp) / 'agent skills'
            env = {**os.environ, 'CLAUDE_SKILLS_DIR': str(target)}
            for attempt in range(2):
                with self.subTest(attempt=attempt):
                    result = subprocess.run(['bash', str(ROOT / 'install.sh')], env=env, text=True, capture_output=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual({path.name for path in target.iterdir()}, {path.parent.name for path in skill_files(SKILLS)})
                    for link in target.iterdir():
                        self.assertTrue(link.is_symlink())
                        self.assertEqual(link.resolve(), (SKILLS / link.name).resolve())


@unittest.skipUnless(NODE, 'Node unavailable: hook/module execution skipped; static discovery checks remain')
class HarnessRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='harness-runtime-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.flutter = self.root / 'flutter'
        self.nested = self.flutter / 'lib/feature/login'
        self.nested.mkdir(parents=True)
        (self.flutter / 'pubspec.yaml').write_text('name: compatibility_fixture\n')
        self.plain = self.root / 'plain'
        self.plain.mkdir()

    def node_json(self, script, *args, flags=()):
        result = subprocess.run([NODE, *flags, '--input-type=module', '-e', script, *map(str, args)],
                                cwd=self.plain, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assert_registered_catalog(self, paths):
        registered = set().union(*(skill_files(Path(path)) for path in paths))
        self.assertEqual(registered, skill_files(SKILLS))

    def test_declared_session_hooks_inject_nested_flutter_and_silence_other_projects(self):
        hooks = {
            'Claude Code': read_json(PLUGIN / 'hooks/hooks.json')['hooks'],
            'Codex': read_json(PLUGIN / '.codex-plugin/plugin.json')['hooks'],
        }
        scenarios = [
            ('nested input cwd', json.dumps({'cwd': str(self.nested)}), self.plain, True),
            ('non-Flutter input cwd', json.dumps({'cwd': str(self.plain)}), self.nested, False),
            ('malformed fallback', '{broken', self.nested, True),
            ('empty non-Flutter fallback', '', self.plain, False),
        ]
        for harness, events in hooks.items():
            commands = [hook['command'] for group in events['SessionStart'] for hook in group['hooks'] if hook['type'] == 'command']
            self.assertEqual(len(commands), 2)
            for scenario, payload, cwd, inject in scenarios:
                with self.subTest(harness=harness, scenario=scenario):
                    halves = [self.run_session_hook(command, payload, cwd) for command in commands]
                    if not inject:
                        self.assertEqual(halves, [None, None])
                        continue
                    second = halves[1].split('\n\n', 1)[1]
                    self.assertTrue(second.startswith('## '))
                    self.assertTrue(map_body().endswith('\n' + second))
                    self.assertTrue(halves[0].endswith('\n\n' + map_body()[:-len(second)].strip()))
                    self.assertLess(max(map(len, halves)), 9500, 'Claude Code cuts the text of one hook at 10,000 characters')

    def run_session_hook(self, command, payload, cwd, env=None):
        argv = shlex.split(command.replace('${CLAUDE_PLUGIN_ROOT}', str(PLUGIN)).replace('${PLUGIN_ROOT}', str(PLUGIN)))
        self.assertEqual(argv[0], 'node')
        result = subprocess.run([NODE, *argv[1:]], input=payload, cwd=cwd, env={**os.environ, **(env or {})},
                                text=True, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        if not result.stdout:
            return None
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], 'SessionStart')
        return output['additionalContext']

    def test_the_map_names_the_checks_of_the_stop_hook_only_where_it_runs(self):
        first = read_json(PLUGIN / 'hooks/hooks.json')['hooks']['SessionStart'][0]['hooks'][0]['command']
        payload = json.dumps({'cwd': str(self.nested)})
        note = 'hot reloads the app the user is running'
        self.assertNotIn(note, self.run_session_hook(first, payload, self.plain))
        (self.flutter / '.git').mkdir()
        self.assertIn(note, self.run_session_hook(first, payload, self.plain))
        self.assertNotIn(note, self.run_session_hook(first, payload, self.plain, {'FLUTTER_KNOWLEDGE_STOP_HOOK': '0'}))

    def test_opencode_registers_once_preserves_config_and_injects_only_flutter(self):
        script = '''
const { FlutterKnowledgePlugin } = await import(process.argv[1]);
const results = [];
for (const ctx of [{directory: process.argv[2]}, {worktree: process.argv[2]}, {directory: process.argv[3]}]) {
  const hooks = await FlutterKnowledgePlugin(ctx);
  const config = {skills: {paths: ['existing-skills'], urls: ['https://example.invalid/skills']}, other: 7};
  await hooks.config(config);
  await hooks.config(config);
  const output = {system: ['host context']};
  await hooks['experimental.chat.system.transform']({}, output);
  results.push({config, output});
}
const chosen = {mcp: {flutter: {type: 'remote', url: 'https://example.invalid'}}};
await (await FlutterKnowledgePlugin({directory: process.argv[2]})).config(chosen);
const emptyConfig = {};
await (await FlutterKnowledgePlugin({directory: process.argv[3]})).config(emptyConfig);
console.log(JSON.stringify({results, chosen, emptyConfig}));
'''
        package = read_json(ROOT / 'package.json')
        output = self.node_json(script, (ROOT / package['main']).as_uri(), self.nested, self.plain)
        for index, result in enumerate(output['results']):
            with self.subTest(context=index):
                self.assertEqual(result['config']['other'], 7)
                skills = result['config']['skills']
                self.assertEqual(skills['urls'], ['https://example.invalid/skills'])
                self.assertEqual(skills['paths'][0], 'existing-skills')
                self.assertEqual(skills['paths'].count(str(SKILLS)), 1)
                self.assert_registered_catalog(skills['paths'][1:])
                self.assertEqual(result['output']['system'], ['host context', map_body()] if index < 2 else ['host context'])
                server = {'flutter': {'type': 'local', 'command': ['node', str(PLUGIN / 'mcp/server.mjs')]}}
                self.assertEqual(result['config'].get('mcp'), server if index < 2 else None)
        self.assertTrue((PLUGIN / 'mcp/server.mjs').is_file())
        self.assertEqual(output['chosen']['mcp']['flutter']['type'], 'remote')
        self.assert_registered_catalog(output['emptyConfig']['skills']['paths'])

    def test_pi_native_typescript_discovers_resources_and_resets_between_sessions(self):
        extension = ROOT / '.pi/extensions/flutter-knowledge.ts'
        probe = subprocess.run([NODE, '--experimental-strip-types', '--input-type=module', '-e',
                                'await import(process.argv[1])', extension.as_uri()],
                               text=True, capture_output=True, timeout=20)
        if probe.returncode and ('bad option' in probe.stderr or 'ERR_UNKNOWN_FILE_EXTENSION' in probe.stderr):
            self.skipTest('Installed Node lacks native TypeScript stripping; Pi runtime skipped, package discovery checked separately')
        self.assertEqual(probe.returncode, 0, probe.stderr)
        script = '''
const {default: extension} = await import(process.argv[1]);
const handlers = new Map();
extension({on: (event, handler) => handlers.set(event, handler)});
const resources = await handlers.get('resources_discover')({}, {});
const sessions = [];
for (const cwd of [process.argv[3], process.argv[2], process.argv[3]]) {
  await handlers.get('session_start')({}, {cwd});
  sessions.push(await handlers.get('before_agent_start')({systemPrompt: 'host context'}, {cwd}) ?? null);
}
console.log(JSON.stringify({events: [...handlers.keys()], resources, sessions}));
'''
        output = self.node_json(script, extension.as_uri(), self.nested, self.plain, flags=('--experimental-strip-types',))
        self.assertEqual(set(output['events']), {'resources_discover', 'session_start', 'before_agent_start'})
        self.assert_registered_catalog(output['resources']['skillPaths'])
        self.assertEqual(output['sessions'], [None, {'systemPrompt': 'host context\n\n' + map_body()}, None])


if __name__ == '__main__':
    unittest.main()

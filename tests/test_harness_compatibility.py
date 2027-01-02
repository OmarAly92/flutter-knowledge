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

    def test_scripts_named_by_a_relative_path_exist(self):
        named = [(source, path) for source in sorted(SKILLS.rglob('*.md')) for path in re.findall(r'python3 (\.\./\S+\.py)', source.read_text(encoding='utf-8'))]
        self.assertIn('../flutter-init/scripts/init_config.py', [path for _, path in named])
        self.assertEqual([(source.name, path) for source, path in named if not (source.parent / path).is_file()], [])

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

    def test_the_reviewer_only_reads_and_is_named_where_it_is_needed(self):
        agents = sorted((PLUGIN / 'agents').glob('*.md'))
        self.assertEqual([path.stem for path in agents], ['flutter-reviewer'])
        head, body = agents[0].read_text().split('---', 2)[1:]
        fields = dict(line.split(':', 1) for line in head.splitlines() if ':' in line)
        self.assertEqual(fields['name'].strip(), 'flutter-reviewer')
        self.assertEqual(set(fields['tools'].replace(' ', '').split(',')), {'Read', 'Grep', 'Glob', 'Bash'})
        self.assertIn('You change no file', body)
        skill = (SKILLS / 'flutter-review/SKILL.md').read_text()
        self.assertIn('flutter-knowledge:flutter-reviewer', skill)
        self.assertTrue((SKILLS / 'flutter-review' / '../../agents/flutter-reviewer.md').resolve().is_file())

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
        self.assertEqual(claude - codex, {('PostToolUse', 'guard-generated-dart.mjs'), ('PreToolUse', 'guard-waiting-cat.mjs'), ('PreToolUse', 'guard-flutter-test.mjs'), ('PreToolUse', 'turn-of-commands.mjs'), ('PreToolUse', 'answer-analyze.mjs'), ('PostToolUse', 'log-script-failure.mjs'), ('PostToolUse', 'suggest-drive-app.mjs'), ('PostToolUse', 'suggest-testing-skill.mjs'), ('PostToolUseFailure', 'log-script-failure.mjs')})
        self.assertEqual(codex - claude, set())
        self.assertEqual({name for _, name, *_ in claude}, {path.name for path in (PLUGIN / 'hooks').glob('*.mjs')})

    def test_claude_code_and_codex_start_the_same_server_each_in_its_own_way(self):
        claude = read_json(PLUGIN / '.claude-plugin/plugin.json')['mcpServers']
        codex = read_json(PLUGIN / '.codex-plugin/plugin.json')['mcpServers']
        self.assertEqual(claude, {'flutter': {'command': 'node', 'args': ['${CLAUDE_PLUGIN_ROOT}/mcp/server.mjs']}})
        self.assertEqual(codex, {'flutter': {'command': 'node', 'args': ['./mcp/server.mjs'], 'cwd': '.', 'tool_timeout_sec': 300}})
        self.assertFalse((PLUGIN / '.mcp.json').exists(), 'Codex would read it next to its own manifest')

    def test_the_map_and_its_reference_name_the_tools_the_server_has(self):
        tools = set(re.findall(r"^    name: '(\w+)'", (PLUGIN / 'mcp/server.mjs').read_text(), re.MULTILINE))
        reference = (SKILLS / 'flutter-knowledge/references/dart-mcp.md').read_text().split('## The official server')[0]
        self.assertEqual({tool for tool in tools if f'`{tool}`' not in reference}, set())
        self.assertEqual({tool for tool in tools if f'`{tool}`' not in map_body()}, {'hot_reload'})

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
            self.assertEqual(len(commands), 3)
            for scenario, payload, cwd, inject in scenarios:
                with self.subTest(harness=harness, scenario=scenario):
                    *halves, project = [self.run_session_hook(command, payload, cwd) for command in commands]
                    if not inject:
                        self.assertEqual([*halves, project], [None] * 3)
                        continue
                    self.assertIn('\n- compatibility_fixture\n', project)
                    second = halves[1].split('\n\n', 1)[1]
                    self.assertTrue(second.startswith('## '))
                    self.assertTrue(map_body().endswith('\n' + second))
                    self.assertTrue(halves[0].endswith('\n\n' + map_body()[:-len(second)].strip()))
                    self.assertLess(max(map(len, halves)), 9500, 'Claude Code cuts the text of one hook at 10,000 characters')

    def repository(self, *apps, git=True):
        top = Path(tempfile.mkdtemp(dir=self.root))
        (top / 'server').mkdir()
        if git:
            (top / '.git').mkdir()
        for app in apps:
            (top / app / 'lib').mkdir(parents=True)
            (top / app / 'pubspec.yaml').write_text('name: mobile_app\ndependencies:\n  flutter:\n    sdk: flutter\n')
            (top / app / 'lib/main.dart').write_text('')
        return top

    def test_a_session_at_the_top_of_a_repository_finds_its_only_app(self):
        with_package = self.repository('apps/mobile', 'packages/ui')
        (with_package / 'packages/ui/lib/main.dart').rename(with_package / 'packages/ui/lib/ui.dart')
        cases = [(self.repository('app'), 'app'), (with_package, 'apps/mobile'), (self.repository('app', 'admin'), None),
                 (self.repository('app', git=False), None), (self.repository('a/b/app'), None), (self.repository(), None)]
        script = "const { projectFolder } = await import(process.argv[1]); console.log(JSON.stringify(process.argv.slice(2).map(projectFolder)))"
        found = self.node_json(script, (PLUGIN / 'mcp/project.mjs').as_uri(), *(top for top, _ in cases))
        self.assertEqual(found, [app and str(top / app) for top, app in cases])

        top = cases[1][0]
        first, second, project = [hook['command'] for hook in read_json(PLUGIN / 'hooks/hooks.json')['hooks']['SessionStart'][0]['hooks']]
        told = [self.run_session_hook(command, json.dumps({'cwd': str(top)}), self.plain) for command in (first, second, project)]
        self.assertTrue(told[0].startswith('The Flutter project of this repository is in `apps/mobile/`. '))
        self.assertTrue(told[2].startswith('The project in `apps/mobile/` when this session started'))
        self.assertIn('\n- mobile_app\n', told[2])

    def test_a_subagent_gets_the_tools_and_the_name_of_the_map(self):
        manifests = {'${CLAUDE_PLUGIN_ROOT}': PLUGIN / 'hooks/hooks.json', '${PLUGIN_ROOT}': PLUGIN / '.codex-plugin/plugin.json'}
        tools = re.search(r'^## Tools first\n.*?(?=^## )', map_body(), re.MULTILINE | re.DOTALL)[0].strip()
        tree = self.root.resolve() / 'tree'
        (tree / 'lib').mkdir(parents=True)
        (tree / 'pubspec.yaml').write_text('name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        (tree / 'lib/main.dart').write_text('')
        for folder, manifest in manifests.items():
            with self.subTest(manifest=manifest.name):
                group, = read_json(manifest)['hooks']['SubagentStart']
                hook, = group['hooks']
                self.assertIn(folder, hook['command'])

                def told(cwd, env=None, **more):
                    return self.run_session_hook(hook['command'], json.dumps({'cwd': str(cwd), **more}), self.plain, env=env, event='SubagentStart')

                text = told(self.nested, agent_type='general-purpose')
                self.assertIn('`flutter-knowledge` skill', text)
                before, project = text.split('\n\n' + tools + '\n\n')
                self.assertLess(len(before + tools), 4000)
                self.assertIn('\n- compatibility_fixture\n', project)
                self.assertIsNone(told(self.nested, agent_type='web-fetch'))
                self.assertNotIn('"project"', text)
                self.assertIn(f'give `drive_app` `"project": "{tree}"`', told(tree, env={'CLAUDE_PROJECT_DIR': str(self.nested)}, agent_type='general-purpose'))
                self.assertIsNone(told(self.plain, agent_type='general-purpose'))

    def write(self, files):
        for path, text in files.items():
            file = self.flutter / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)

    def layout(self, **more):
        command = read_json(PLUGIN / 'hooks/hooks.json')['hooks']['SessionStart'][0]['hooks'][2]['command']
        return self.run_session_hook(command, json.dumps({'cwd': str(self.nested), **more}), self.plain)

    def test_after_a_summary_the_session_gets_what_the_files_and_the_tools_know(self):
        self.nested.mkdir(parents=True, exist_ok=True)
        self.write({'lib/trips.dart': 'one\n', 'lib/old.dart': 'one\n'})
        root = self.flutter
        git = lambda *args: subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True)
        git('init', '-q')
        self.assertNotIn('Where the work stands', self.layout(source='startup'))
        git('add', '-A')
        git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'base')
        self.assertNotIn('Where the work stands', self.layout(source='compact'))
        self.write({'lib/trips.dart': 'one\ntwo\nthree\n', 'lib/new.dart': '', 'lib/trips.g.dart': '', 'notes.txt': ''})
        record = PLUGIN / 'mcp/project.mjs'
        subprocess.run(['node', '--input-type=module', '-e', f"import {{ projectFolder, writeRecord }} from '{record.as_uri()}'; const root = projectFolder('{self.nested}'); writeRecord(root, {{ at: Date.now() - 300000, isGood: false, said: '1 of 9 tests failed' }}, 'tests'); writeRecord(root, {{ apps: [{{ uri: 'ws://127.0.0.1:1/', device: 'iPhone 17' }}] }}, 'found');"], check=True)
        told = self.layout(source='compact').split('Where the work stands now')[1].splitlines()[1:]
        self.assertEqual(told, ['- Changed since the last commit, 2 files: lib/new.dart (new), lib/trips.dart (+2 -0)', '- The last `run_tests`, 5 min ago, failed: 1 of 9 tests failed', '- The app was last seen on iPhone 17: `drive_app` goes on there.'])
        self.assertNotIn('Where the work stands', self.layout())

    def test_the_session_starts_with_the_layout_of_the_project(self):
        sdk = self.root / 'sdk'
        shutil.rmtree(self.flutter / 'lib')
        self.nested.mkdir(parents=True)
        self.write({
            '../sdk/bin/cache/flutter.version.json': '{"frameworkVersion": "3.50.0", "dartSdkVersion": "3.14.0 (build 1)"}',
            '.dart_tool/package_config.json': json.dumps({'flutterRoot': sdk.as_uri(), 'packages': []}),
            'pubspec.yaml': 'name: trips\nversion: 1.2.0+3\n\ndependencies:\n  flutter:\n    sdk: flutter\n  dio: ^5.0.0\n  get_it: any # locator\n\ndev_dependencies:\n  mocktail: ^1.0.0\n\nflutter:\n  assets:\n    - assets/\n',
            'pubspec.lock': 'packages:\n  dio:\n    dependency: "direct main"\n    description:\n      name: dio\n    version: "5.11.1"\n  get_it:\n    version: "9.3.0"\n',
            '.flutter-knowledge/config.yaml': 'version: 1\npackages:\n  http_client: dio\n  local_database: drift\n  serialization: manual # by hand\n',
            **dict.fromkeys(['lib/main.dart', 'lib/core/router/app_router.dart', 'lib/core/router/app_router.g.dart', 'lib/core/widgets/buttons/primary_button.dart', 'lib/feature/login/login_injection.dart',
                             'lib/feature/login/data/login_repository.dart', 'assets/translations/en.json', 'assets/translations/ar.json', 'assets/icons/back.svg', 'test/login_test.dart', 'design/login.html'], '')})
        self.assertEqual(self.layout().split('\n')[1:], [
            '- trips 1.2.0+3, Flutter 3.50.0, Dart 3.14.0',
            '- .flutter-knowledge/config.yaml: http_client: dio 5.11.1, local_database: drift (not in pubspec.yaml), serialization: manual',
            '- Other packages: get_it 9.3.0, mocktail',
            '- lib/main', '- lib/core/router/app_router', '- lib/core/widgets/buttons/primary_button', '- lib/feature/login/{data/login_repository,login_injection}',
            '- test/: login_test.dart', '- assets/: icons/ (1), translations/{ar.json,en.json}', '- design/: login.html',
            '- One command of `html-to-widget` reads the HTML in design/ and prints its layout, so run it before you open a page.'])

    def test_an_older_project_is_told_once_how_to_move_its_files(self):
        self.write({'flutter-knowledge.yaml': 'packages:\n  http_client: http\n', 'docs/design/verification.md': '# Report\n', 'docs/design/README.md': 'the project\'s own\n'})
        text = self.layout()
        self.assertIn('- flutter-knowledge.yaml: http_client: http (not in pubspec.yaml)', text)
        self.assertIn('files of the plugin in their older places, `flutter-knowledge.yaml`, `docs/design/verification.md`, which', text)
        command, = re.findall(r'`(python3 [^`]+project_folder\.py[^`]*)`', text)
        subagent, = [hook['command'] for group in read_json(PLUGIN / 'hooks/hooks.json')['hooks']['SubagentStart'] for hook in group['hooks']]
        self.assertNotIn('project_folder.py', self.run_session_hook(subagent, json.dumps({'cwd': str(self.nested)}), self.plain, event='SubagentStart'))
        moved = subprocess.run([sys.executable, *shlex.split(command)[1:]], cwd=self.plain, capture_output=True, text=True, timeout=20)
        self.assertEqual((moved.returncode, moved.stderr), (0, ''))
        text = self.layout()
        self.assertIn('- .flutter-knowledge/config.yaml: http_client: http (not in pubspec.yaml)', text)
        self.assertNotIn('older place', text)
        self.assertTrue((self.flutter / 'docs/design/README.md').is_file())

    def test_the_layout_of_a_large_project_stays_short(self):
        for number in range(150):
            area = f'lib/feature/area_{number}'
            self.write(dict.fromkeys([f'{area}/data/repository/area_repository.dart', f'{area}/data/model/area_model.dart', f'{area}/presentation/area_screen/ui/area_screen.dart'], ''))
        self.write({'pubspec.yaml': 'name: large\ndependencies:\n' + ''.join(f'  package_{number}: any\n' for number in range(200))})
        text = self.layout()
        self.assertLess(len(text), 4000)
        self.assertIn('area_0/', text)
        self.assertIn(', …', text)

    def run_session_hook(self, command, payload, cwd, env=None, event='SessionStart'):
        argv = shlex.split(command.replace('${CLAUDE_PLUGIN_ROOT}', str(PLUGIN)).replace('${PLUGIN_ROOT}', str(PLUGIN)))
        self.assertEqual(argv[0], 'node')
        result = subprocess.run([NODE, *argv[1:]], input=payload, cwd=cwd, env={**os.environ, **(env or {})},
                                text=True, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        if not result.stdout:
            return None
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], event)
        return output['additionalContext']

    def test_a_cat_that_would_wait_for_input_is_refused(self):
        (matcher, handler), = [(group['matcher'], hook) for group in read_json(PLUGIN / 'hooks/hooks.json')['hooks']['PreToolUse'] for hook in group['hooks'] if 'guard-waiting-cat.mjs' in str(hook)]
        self.assertEqual((matcher, handler['if']), ('Bash', 'Bash(cat)'))

        def refused(command, cwd=self.nested, env=None):
            script = handler['args'][0].replace('${CLAUDE_PLUGIN_ROOT}', str(PLUGIN))
            result = subprocess.run([NODE, script], input=json.dumps({'cwd': str(cwd), 'tool_name': 'Bash', 'tool_input': {'command': command}}),
                                    text=True, capture_output=True, env={**os.environ, 'CLAUDE_PROJECT_DIR': '', **(env or {})}, timeout=20)
            self.assertEqual((result.returncode, result.stderr), (0, ''))
            if not result.stdout:
                return ''
            output = json.loads(result.stdout)['hookSpecificOutput']
            self.assertEqual((output['hookEventName'], output['permissionDecision']), ('PreToolUse', 'deny'))
            return output['permissionDecisionReason'].split('`')[1]

        edit = "python3 - <<'EOF'\nprint(1)\ncat > inside.txt\nEOF"
        for command, waiting in {
            f'cd app && cat > /dev/null && {edit}': 'cat > /dev/null',
            f'cat > /tmp/x 2>/dev/null; {edit}': 'cat > /tmp/x 2>/dev/null',
            f'mkdir -p lib/{{a,b}}\ncat >> "my notes.txt"\n{edit}': 'cat >> "my notes.txt"',
            f'{edit}\ncat > after.txt 2>&1': 'cat > after.txt 2>&1',
            f'for name in a b; do cp $name $(pwd)/c; done\ncat > /dev/null; {edit}': 'cat > /dev/null',
        }.items():
            with self.subTest(command=command):
                self.assertEqual(refused(command), waiting)
        for command in (edit, 'cat > /dev/null; ls', f'cat notes.txt > copy.txt; {edit}', "cat > a.txt <<'EOF'\ntext\nEOF", "cat <<-EOF > a.txt\n\ttext\n\tEOF",
                        f'ls | cat > a.txt; {edit}', f'cat < a.txt > b.txt; {edit}', f'echo "; cat > a.txt"; {edit}', f'ls | while read name; do cat > $name; done; {edit}',
                        f'keep() {{ cat > $1; }}; ls | keep a.txt; {edit}', f'case $1 in a) cat > a.txt;; esac < b.txt; {edit}',
                        f'(cat > a.txt) < b.txt; {edit}', f'cat > a.txt & {edit}', "cat > run.sh <<'EOF'\ncat > out.txt\nEOF\nsh run.sh"):
            with self.subTest(command=command):
                self.assertEqual(refused(command), '')
        self.assertEqual(refused(f'cat > a.txt; {edit}', cwd=self.plain), '')
        self.assertEqual(refused(f'cat > a.txt; {edit}', env={'FLUTTER_KNOWLEDGE_INPUT_GUARD': '0'}), '')

    def test_the_map_names_the_checks_of_the_stop_hook_only_where_it_runs(self):
        first = read_json(PLUGIN / 'hooks/hooks.json')['hooks']['SessionStart'][0]['hooks'][0]['command']
        payload = json.dumps({'cwd': str(self.nested)})
        note = 'hot reloads the running app'
        self.assertNotIn(note, self.run_session_hook(first, payload, self.plain))
        (self.flutter / '.git').mkdir()
        self.assertIn(note, self.run_session_hook(first, payload, self.plain))
        self.assertNotIn(note, self.run_session_hook(first, payload, self.plain, {'FLUTTER_KNOWLEDGE_STOP_HOOK': '0'}))

    def test_opencode_registers_once_preserves_config_and_injects_only_flutter(self):
        script = '''
const { FlutterKnowledgePlugin } = await import(process.argv[1]);
const results = [];
for (const ctx of [{directory: process.argv[2]}, {worktree: process.argv[2]}, {directory: process.argv[4]}, {directory: process.argv[3]}]) {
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
        output = self.node_json(script, (ROOT / package['main']).as_uri(), self.nested, self.plain, self.repository('app'))
        for index, result in enumerate(output['results']):
            with self.subTest(context=index):
                self.assertEqual(result['config']['other'], 7)
                skills = result['config']['skills']
                self.assertEqual(skills['urls'], ['https://example.invalid/skills'])
                self.assertEqual(skills['paths'][0], 'existing-skills')
                self.assertEqual(skills['paths'].count(str(SKILLS)), 1)
                self.assert_registered_catalog(skills['paths'][1:])
                self.assertEqual(result['output']['system'], ['host context', map_body()] if index < 3 else ['host context'])
                server = {'flutter': {'type': 'local', 'command': ['node', str(PLUGIN / 'mcp/server.mjs')], 'timeout': 300_000}}
                self.assertEqual(result['config'].get('mcp'), server if index < 3 else None)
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
for (const cwd of [process.argv[3], process.argv[2], process.argv[3], process.argv[4]]) {
  await handlers.get('session_start')({}, {cwd});
  sessions.push(await handlers.get('before_agent_start')({systemPrompt: 'host context'}, {cwd}) ?? null);
}
console.log(JSON.stringify({events: [...handlers.keys()], resources, sessions}));
'''
        output = self.node_json(script, extension.as_uri(), self.nested, self.plain, self.repository('app'), flags=('--experimental-strip-types',))
        self.assertEqual(set(output['events']), {'resources_discover', 'session_start', 'before_agent_start'})
        self.assert_registered_catalog(output['resources']['skillPaths'])
        told = {'systemPrompt': 'host context\n\n' + map_body()}
        self.assertEqual(output['sessions'], [None, told, None, told])


if __name__ == '__main__':
    unittest.main()

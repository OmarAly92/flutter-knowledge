---
name: verify
description: Use before committing a change in this repo, to check it by using the changed skill, hook or helper on a real Flutter project the way a user's agent would.
---

# Verify a change

The test suites check the scripts. They can't show what an agent does with the text you changed, or whether a harness really loads a hook, so use the part you changed as well. Show the output of each step you run.

## 1. Run the checks

```sh
python3 scripts/focused_checks.py --base master
```

A fresh clone needs Node 22+ and `python3 -m pip install 'PyYAML>=6,<7' 'Pillow>=10.1,<13' 'numpy>=1.26,<3' 'fonttools>=4.50,<5'`. The `layout_tree`, `html_to_theme` and `web_pages` suites also need Chrome and `playwright`.

## 2. Make a project to try it on

```sh
REPO=$PWD
WORK=$(mktemp -d)
python3 benchmark/build_fixtures.py "$WORK"
cd "$WORK/fixture-app"
python3 "$REPO/plugins/flutter-knowledge/skills/flutter-init/scripts/init_config.py" --project .
git init -q && git add -A && git -c user.name=t -c user.email=t@example.invalid commit -qm base
```

`fixture-app` has a finished `trips` feature. Use `fixture-drift`, `fixture-hive`, `fixture-skin` or `fixture-older` when the change is about storage, skins or projects without `context.tokens`.

## 3. Use what changed

**A hook.** Give it a case it should let through and one it should stop:

```sh
HOOKS="$REPO/plugins/flutter-knowledge/hooks"
edit() { echo "{\"cwd\":\"$PWD\",\"tool_name\":\"Edit\",\"tool_input\":{\"file_path\":\"$PWD/$1\"}}"; }
edit lib/my_app.dart | node "$HOOKS/guard-generated-dart.mjs"
edit lib/core/l10n/locale_keys.g.dart | node "$HOOKS/guard-generated-dart.mjs"
echo "{\"cwd\":\"$PWD\"}" | node "$HOOKS/dart-stop-check.mjs"
printf '\nclass Extra {\n  Widget _buildHeader() => const SizedBox();\n}\n' >> lib/feature/trips/presentation/trips_screen/ui/widgets/trip_item.dart
echo "{\"cwd\":\"$PWD\"}" | node "$HOOKS/dart-stop-check.mjs"
```

The first and third print nothing. The second refuses the edit and names the generator. The last reports `widget_method` at the line you added.

**A helper script.** Run it on the project, for example `python3 "$REPO/plugins/flutter-knowledge/skills/flutter-review/scripts/review.py" --project . --all --skip-tests --json`, and check its findings against the files it names.

**A skill, a reference or how a harness loads the plugin.** Start a session in the project with your copy of the plugin and give it an ordinary request that needs the text you changed:

```sh
claude --plugin-dir "$REPO/plugins/flutter-knowledge" --permission-mode acceptEdits -p "Add an Archive button to each trip in the list."
```

Then read `git diff` in the project against the rule you changed. Also ask for something the rule forbids and see that the agent handles it. One good run is not proof: before merging, run the benchmark as `benchmark/README.md` describes.

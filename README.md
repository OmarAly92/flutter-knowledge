# Flutter Knowledge

One **`flutter-knowledge`** plugin for Flutter code conventions, design implementation,
visual verification and golden tests. All 22 skills live in one plugin.

Flutter/Dart skills for coding agents. Install once and your agent follows a
consistent set of full-stack Flutter conventions — feature architecture, the
data layer, Cubit state management, dependency injection, routing, the core UI
wrappers, and localization. `flutter-knowledge` is a small map of hard rules
that routes the agent to five core mini skills (`flutter-feature-structure`,
`flutter-data-layer`, `flutter-state-management`, `flutter-screen-ui`,
`flutter-routing-di`) before it writes each kind of code — plus on-demand
helpers: `add-translation`
for keeping `en.json` / `ar.json` in sync, `drift-local-database` and
`hive-local-database` for local persistence (drift/SQLite or Hive),
`flutter-testing` for the stories that live a whole flow through the real app,
`flutter-app-theme` for the theme layer (skin colors with light/dark switching,
text styles, motion, shapes and `ThemeData`). HTML/Figma source readers handle both immediate screen
implementation and whole-app planning through the shared workflow.

Each skill has a scoped `description` for task-based discovery. Outside Gemini,
the mini skills and helpers load on demand through those descriptions, the
`flutter-knowledge` map or an explicit `/<skill-name>` request. Description-based
selection depends on the host and agent; it does not guarantee invocation.

**The code is fixed, the way to it is free.** The conventions decide how the code is
written: architecture, names, placement and style. How the agent gets there is up to it.
The tools and routes are written as the shortest way found so far, each with what it
saves, and what is asked for is a result: the agent saw it work, it matches its design,
and the project's checks pass. An agent that knows a better way can take it.

The configured Claude Code and Codex `SessionStart` hooks check for
`pubspec.yaml`, also when you open the top of a repository with one app in a folder below,
and inject the map and hard rules, with the layout of your project: its
package choices and the Dart files in each folder, in about 3,000 characters at most, so
the agent goes to the right file without listing folders first. A subagent starts without
all that, so a `SubagentStart` hook gives it the layout and the part about the tools, and
names the skill to load before it writes Dart. OpenCode adds the map through
`experimental.chat.system.transform`; Pi detects the project at `session_start`
and adds it through `before_agent_start`. Cursor and Kimi rely on descriptions.
Gemini's `GEMINI.md` includes all 22 skills and shared references, so its context
loading differs from the on-demand hosts. These loading paths alone establish
neither prompt-cache behavior nor measured token savings.

In Claude Code, Codex and OpenCode the plugin also connects a small MCP server named
`flutter`, so the agent asks one tool instead of searching logs and the pub cache:

| Tool | What the agent gets |
| --- | --- |
| `hot_reload` | Your running app with the new code, restarted when that is asked for, the runtime errors that follow, and what analysis and the conventions find in the changed files |
| `drive_app` | Your app, started when it isn't running, with the new code after a whole flow of taps, texts and scrolls in one call: what each screen shows, new errors, what analysis and the conventions find in the changed files, the requests it sent and, on request, pictures and the widgets that were rebuilt. One kind of step shows a screen on a small phone with large text and in the app's other languages, and names what breaks with the text twice as large. Another compares it with the picture of its design and names each text, box and icon that is off, with its line in the code. Another shows it in every state, loading, empty, failed and offline, by answering its `dio` request with made-up replies. Another goes round the app alone and names errors, dead buttons and what breaks, while no change reaches the server. Steps also open any screen by the name of its route, answer the app with a photo, a face check, a scanned code, a place or a push, and work in the windows that the phone opens itself: a permission, a share sheet, a file picker or the page of a sign-in. Two people, such as a seller and a buyer, can use the app at once, each on a phone of their own. Ask to see it, and you get a short video of the walk, on a Mac with Xcode with each touch marked and before and after a change side by side. After a saved change the answer names what a screen still shows although the server says otherwise. A screen whose code has changed is tried by itself where the walk stops at it: on a small phone, with large text, in the other languages, in its other states and against its design, and only what is off is told |
| `run_tests` | The tests that your changes can touch, in seconds instead of most of a minute, or all of them: what failed with its line, and what changed in a golden picture in words, with the widget behind it. A long run begins with the tests nearest to the change, goes on in the background and says how far it is, and the turn doesn't end before it. Works with your tests as they are, and leaves what it can't run to `flutter test` |
| `get_runtime_errors` | Exceptions, overflows and logged errors in the running app, one line each with file and line |
| `http_requests` | What the running app sent and what the server answered, with passwords, tokens and other secrets hidden, and the reply to a GET that no screen sends yet |
| `widget_inspector` | The widgets on the current screen, with the file and line that creates each |
| `package_source` | The code of classes, functions and members, any file, or the versions, requirements and changes of a package at the version your project resolves, Flutter included. A package your project does not have is fetched into the pub cache first, and your project stays as it is |
| `pub_dev_search` | Packages on pub.dev with their version, its date, the Dart and Flutter it needs, likes and points |
| `plugin_feedback` | A place to say what is wrong or missing in the plugin itself, as a ticket in [its log](#the-plugins-folder-in-your-project) |

You don't have to run your app for this. When you do, with `flutter run` or from the IDE,
the server finds it. Otherwise the agent starts it: on the simulator that already has it,
so you stay signed in, or on a free iPhone simulator or an open Android emulator. It leaves
a simulator alone that shows another app, and asks before it uses your own phone. The
simulator it opens has no window (`open -a Simulator` shows it). The app ends with the
session or after an hour without use. That simulator stays open for another half hour, so
the next session doesn't wait for it. While the native code is the same as in one of the
last builds, the app is up within seconds instead of being built again, also in another
worktree and for a first start without its old data.
In a project with several flavors or run configurations the agent takes the one for
development and keeps to it.

What you see is the code you have: after each load the tool asks the app for the code it
really runs and compares it with your files. When something is older, the app starts again,
and when that doesn't help, the answer says so and no step is taken. Set
`FLUTTER_KNOWLEDGE_TRY_SCREENS=0` to keep changed screens from being tried by themselves.

When several sessions keep one computer busy, native builds, long test runs and heavy
commands of a Laravel backend take turns, so the first ones are done early instead of all of
them late. Nobody waits longer than five minutes, short work goes on beside them, and the
agent says at once what it waits for. Tell it to start now and it does. Set
`FLUTTER_KNOWLEDGE_QUEUE=0` to let everything start at once.

The first test run and the first analysis of a day start as they always did. When the agent
asks again soon, the compiler of the tests stays open for a minute and Dart's analyzer for
two, so the next answer comes in one to five seconds. On a project with 250,000 lines and
2,150 golden pictures all tests took 2 minutes instead of 11. Both close by themselves, at
once when memory runs short, and the analyzer takes 1 to 1.6 GB while it is open. Set
`FLUTTER_KNOWLEDGE_OPEN_ANALYSIS=0` to keep the analyzer closed.

The server uses the Dart SDK's own `dart mcp-server`, so it needs Dart 3.13 or newer, and
`node` like the hooks. Nothing is added to your app. In Gemini CLI, Cursor, Kimi and Pi,
connect the official server yourself with the command `dart mcp-server`; the skills cover
it too.

In Claude Code and Codex the agent also gets the state of the running app with each of
your messages, from a `UserPromptSubmit` hook: the screen that is open with the files
behind it, the widget you selected in the inspector, and the runtime errors and failed
requests since your last message. "Fix this" is then enough, with no first look at the
app. It brings only what is new, takes about 0.2 seconds, and leaves out passwords,
tokens and other secrets. Set `FLUTTER_KNOWLEDGE_APP_STATE=0` to turn it off.

In Claude Code and Codex a `Stop` hook also runs when the agent finishes a turn in a
Flutter project: it runs `dart format` on the Dart files changed under `lib/`, `test/`,
`integration_test/` and `test_driver/` (from `git`, generated files excluded), then
`dart analyze` on them, and sends errors and warnings back so the agent fixes them
before stopping. Infos never block, analysis blocks at most once per stop, and it stays
silent outside git repositories; analysis waits for `pub get`. Set
`FLUTTER_KNOWLEDGE_STOP_HOOK=0` to turn the hook off.

When the project is running in debug mode, the same hook then hot reloads the app, or
restarts it when a reload does not apply the change, and sends back only the runtime
errors the change brought. A clean reload says nothing. Set
`FLUTTER_KNOWLEDGE_HOT_RELOAD=0` to turn off only this part.

In a project with a `.flutter-knowledge/config.yaml` it also scans the changed files under
`lib/` for broken conventions a scan can judge, such as a hardcoded color, a
`Widget _buildX()` method, a `BlocBuilder` without `buildWhen` or a `throw` in a
cubit. It sends back only the ones the last commit did not have, so moving or
reformatting older code stays quiet, and raises each one once per session. This part
needs `python3`. Set `FLUTTER_KNOWLEDGE_CONVENTION_SCAN=0` to turn off only the scan.

The same two harnesses declare a `PreToolUse` hook that refuses edits to generated
Dart files (`.g.dart`, `.freezed.dart`, `.mocks.dart`, `.gr.dart`, `.gen.dart`) and
names the generator to run instead. In Claude Code it also reports a shell command that
changed one by hand. Set `FLUTTER_KNOWLEDGE_GENERATED_GUARD=0` to turn it off.

A second `PreToolUse` hook refuses a call that opens or lists the files of a package or
of the Flutter SDK by hand, and names the `package_source` call to make instead, so the
agent reads the version your project uses. The same call goes through when the agent
sends it again, and the hook stays silent while the server is not running. Set
`FLUTTER_KNOWLEDGE_PACKAGE_GUARD=0` to turn it off.

A third one, in Claude Code only, refuses a `cat > file` that has nothing to read. In a
command with a heredoc Claude Code keeps the input open, so such a `cat` waits until the
command runs out of time. Agents wrote one in 10 of 116 benchmark runs, and most of those
stood still for two minutes or more. Set `FLUTTER_KNOWLEDGE_INPUT_GUARD=0` to turn it off.

Two more, in Claude Code only, answer what the tools do faster: a `flutter test` typed by hand
is refused with the `run_tests` call to make instead, twice in a session at most, and a plain
`flutter analyze` gets its findings from the open analyzer. Set `FLUTTER_KNOWLEDGE_TEST_GUARD=0`
or `FLUTTER_KNOWLEDGE_OPEN_ANALYSIS=0` to turn them off.

The last one, in Claude Code only, writes a crash of one of the plugin's own scripts into
[its log](#the-plugins-folder-in-your-project).

Codex runs plugin hooks only after you trust them. OpenCode, Pi and the other harnesses
have none of these hooks.

## Use ordinary requests

Describe the result you want; skill names and slash commands are optional:

```text
Build the login screen from ./design/app.html.
The login UI changed in the design. Update the existing screen.
Apply the updated shared colors and fonts from ./design/app.html to the app theme.
```

The workflow selects the source reader, relevant conventions, visual comparison and review. Existing-screen updates preserve working logic and use the screen's known design source; if that source or screen is unclear, the agent asks for the missing identity. A local UI update stays scoped to that screen. App-wide theme requests use the foundation workflow after core exists. Design comparisons report measured differences and unresolved gaps; passing an old Flutter golden does not prove a match to the updated design.

The agent also checks the foundation before implementation. It automatically prepares shared core in a confirmed fresh app, completes only task-required gaps in an existing core, and reuses working equivalents. Planning and review remain read-only. You can still use `/flutter-core` to prepare or complete the whole foundation explicitly.

## Start with an existing Flutter project

After installing the plugin, open your Flutter project's root folder in your coding agent—the folder containing `pubspec.yaml`. The top of the git repository also works while it holds only one app. The examples below are **agent-chat commands and requests**. Replace `./design/app.html` with your actual HTML design path; it may contain the whole app.

### 1. Initialize the project configuration

```text
/flutter-init
```

The agent reads the project's packages and source, then creates `.flutter-knowledge/config.yaml`. For a confirmed empty Flutter starter, it also adds the selected packages to `pubspec.yaml` with compatible versions, puts test packages in `dev_dependencies`, and resolves the dependencies. An existing app keeps its current pubspec; initialization only updates configuration there. Review the choices and resolve any ambiguity it reports. Initialization does not build core or screens, run app builds or add code generators. If package setup cannot run, the agent reports the incomplete step.

### 2. Prepare the shared core when needed

To prepare the whole shared foundation up front, run:

```text
/flutter-core
```

The agent creates or completes routing, dependency injection, API/error handling, network services, localization, shared widgets, theme tokens/skins and app startup wiring. Existing working equivalents and package choices are preserved. If configuration is absent, it runs config-only `flutter-init` first and adds dependencies needed for core work.

You can also go straight to a screen, feature or theme implementation request. In a confirmed fresh app the agent prepares core automatically; in an existing app it fills only proven gaps needed for that task, preserving unrelated infrastructure and styles. A missing `lib/core` folder alone does not trigger setup when working equivalents exist elsewhere. The agent states its scope and continues without asking you to select skills. Core setup provides the foundation; provisional theme values are not a match to a design you have not supplied. Real backend integration still needs your API contract and endpoint configuration.

For missing or incomplete compatible cache, HTTP logger and theme mappings,
core setup can use [tested reference implementations](plugins/flutter-knowledge/skills/flutter-core/references/reference-implementations.md).
These load only for the selected responsibility and preserve working project
APIs, package choices, keys and styles; they do not replace the whole core.

### 3. Apply the HTML design to the app theme

When you have the HTML design, run:

```text
/set-theme-from-html ./design/app.html
```

The agent resolves the design, prepares missing core through the scoped readiness workflow, imports its original icons, images and fonts, and applies the observed skin colors, spacing, radii, typography, elevation, motion and shapes through the existing theme and shared widgets. It verifies representative components and reports unsupported or unprovided values. This prepares foundations; it does not build business screens or replace working unrelated infrastructure.

Apply this step when preparing or deliberately refreshing app-wide foundations. An established app with the desired theme can go straight to screen work. If you do not have the design yet, continue using the existing theme and apply the design when it is available.

### 4. Build the screens you want

For one screen inside a whole-app HTML file:

```text
/html-to-widget ./design/app.html build the login screen
```

You can use an ordinary request instead:

```text
Build the login and signup screens from ./design/app.html.
```

Boards of Claude Design (`.dc.html`) work the same way, one of them or their whole folder:

```text
Build the trips flow from the boards in ./design/trips/.
```

Name the screens or feature you want implemented. The agent uses the existing core, selected packages and conventions, then captures Flutter output, compares supplied design states and reports measured differences. It also checks applicable behavior and regression variants, inspects candidate images, and runs ordinary golden tests after local baseline approval. States without a supplied design reference are reported separately from source-verified states. You do not need to select the verification skills yourself.

### 5. Update an already-working screen

When the HTML changes, update the design file and tell the agent:

```text
The login UI changed in ./design/app.html. Update the existing login screen.
```

The agent updates that implementation while preserving working validation, API calls, loading/error handling, controller ownership and navigation, then verifies it against the revised source. If the design path is already unambiguous in the conversation, you can simply say, "The login UI changed in the design. Update it." Supply the new path when you move or replace the design file.

For a deliberate app-wide foundation change, state that scope:

```text
The shared colors and fonts changed in ./design/app.html. Update the app theme
and verify the affected screens.
```

The agent selects the theme workflow for that request. A local screen update does not require repeating core setup or reapplying the whole theme. At handoff, check the source/Flutter/diff images, measured differences, behavior and golden results, and any remaining gaps. Missing source files or unavailable capture tooling are reported as blockers rather than successful verification.

## The plugin's folder in your project

What belongs to the plugin is in one folder beside `pubspec.yaml`:

| Place | What it holds | In git |
| --- | --- | --- |
| `.flutter-knowledge/config.yaml` | The packages and contracts of the project, and how much feedback agents write | Yes |
| `.flutter-knowledge/design/` | Reports of the design comparisons, what you want other than in a design, and the theme mapping | Yes |
| `.flutter-knowledge/logs/` | Feedback on the plugin | No, its own `.gitignore` keeps it out |

Your designs, briefs and tests stay where your project has them.

### Feedback that improves the plugin

While an agent works, it writes a ticket whenever it notices something about the plugin
itself, with the `plugin_feedback` tool or, in a harness without the tools, with a script.
Each ticket has a kind: a `bug`, an `improvement` for what works but could be better, an
`idea` for what is missing, or a `correction` when you wanted it another way than a skill
said. `feedback` in `config.yaml` sets how much is worth one:

| Value | What gets a ticket |
| --- | --- |
| `all` | Everything the agent notices, small things too |
| `balanced`, the default | Whatever broke, misled it or cost it a detour, and what would have made the task clearly shorter or surer |
| `important` | Only what stopped it, led to a wrong result or cost minutes |
| `off` | Nothing |

The tools add what they notice themselves: a tool or a script that crashed, the calls they
turned down, the conventions new code broke and how often each tool was used. Read all of it
in `.flutter-knowledge/logs/feedback.md`. One page over several projects, here of what was
seen since a version:

```bash
node plugins/flutter-knowledge/skills/flutter-knowledge/scripts/plugin_feedback.mjs report ../shop ../courier --from 2.14.0
```

Nothing is sent anywhere, and no later session reads it. Passwords, tokens, e-mail
addresses, long numbers and what was typed into the app are left out, but read the page
before you give it to somebody else. `FLUTTER_KNOWLEDGE_FEEDBACK=0` turns it off everywhere.

### A project from an older version

Up to 2.13 the configuration was `flutter-knowledge.yaml` and the reports were in
`docs/design/`. Both are still read. The next time you ask for a change to the app, the agent
first moves them with a script that also corrects the links to them, and tells you. Older
versions of the plugin don't look in the new folder, so update it on every machine of a team
before one of them commits the move.

## Project package configuration

Run `/flutter-init` in a Flutter project to create `.flutter-knowledge/config.yaml`
from its `pubspec.yaml` and authored `lib/` source. It detects the existing stack and fills missing
categories using the skill package catalog. Existing selections are preserved;
ambiguous alternatives are reported with unresolved choices. The helper requires
Python 3.10+ and PyYAML (requirements are bundled with `flutter-init`). Config-only discovery records recommendations without installing packages; explicit empty-starter initialization has the dependency setup described above.

All task skills follow the [configuration contract](plugins/flutter-knowledge/skills/flutter-init/references/configuration.md).
Source evidence also records shared widget/component locations, custom contract
entry points and asset declarations without creating a component inventory.
Package mechanics adapt while naming, layer ownership and other conventions
stay fixed. The renamed `flutter-state-management` skill keeps the existing
Cubit/state naming and uses Cubit for the default Bloc stack.

## Compatibility and evidence

The [configuration contract](plugins/flutter-knowledge/skills/flutter-init/references/configuration.md)
and [package adaptation](plugins/flutter-knowledge/skills/flutter-init/references/package-adaptation.md)
define compatibility: selected packages change implementation mechanics while
the architecture stays fixed. Feature/layer ownership, Screen/Body separation,
route-owned state provisioning, Cubit/state naming, owner-held data and
controllers, payload-free success states, model/params contracts, shared visual
tokens and complete English/Arabic translations still apply. Keep the
[generator restrictions](plugins/flutter-knowledge/skills/flutter-knowledge/SKILL.md#hard-rules-always-on).
The older-theme exception remains in its owning skill
notes; package selection does not broaden it.

Preserve working project contracts where the skills allow, follow explicit
user/project constraints, and keep changes within the requested scope. Conflicting
legacy patterns do not silently override the conventions or authorize unrelated
migrations. Report a precise incompatibility before dependent changes and continue
independent work. Catalog recognition supports detection; it does not verify every
package version or combination. Inspect installed APIs and relevant source for
the selected stack.

Local manifest and hook-contract checks establish repository wiring under their
test inputs; run `python3 tests/test_harness_compatibility.py` for those checks.
They do not establish live compatibility with all seven hosts or
reliable skill selection by their agents. The [state recipe fixture](tests/check_state_references.py)
checks specific package versions with host-side Flutter analysis/tests; those
results do not establish Android/iOS builds, native setup or device behavior.
The [agent benchmark](benchmark/README.md) measures its stated tasks and runs;
broader compatibility or token-reduction claims need separate evidence.
Use its [focused checks](benchmark/README.md#focused-discovery-and-compatibility-checks)
to select affected suites and compare skill discovery on identical requests.

## What's inside

| Skill | Purpose | Loads |
| --- | --- | --- |
| **flutter-init** | Detect packages and create or refresh `.flutter-knowledge/config.yaml`; explicit empty-starter initialization also adds/resolves selected dependencies. | On request or config-only discovery before package-dependent work when config is absent |
| **flutter-core** | Create/complete the full foundation explicitly or in a fresh app; fill only task-required core gaps in existing apps, preserving working equivalents. | Explicit setup or automatic readiness during implementation; never read-only planning/review |
| **flutter-knowledge** | The map: always-on hard rules plus which skill to invoke before writing each kind of code. | Host hook/context loading or task-based discovery as described above |
| **flutter-feature-structure** | Feature folder tree, `_screen` suffix, the `lib/core/` folders, mirroring an existing equivalent file, and moving or renaming with every import. | On demand, via `flutter-knowledge` or `/flutter-feature-structure` |
| **flutter-data-layer** | Models, params, remote data sources, repositories, `EndPoints`, `Failure`. | On demand, via `flutter-knowledge` or `/flutter-data-layer` |
| **flutter-state-management** | Cubit + state classes, per-method state naming, data and controller lifecycle. | On demand, via `flutter-knowledge` or `/flutter-state-management` |
| **flutter-screen-ui** | Screen/Body split, widget structure, core wrappers, design tokens through `context.tokens`, localization, navigation. | On demand, via `flutter-knowledge` or `/flutter-screen-ui` |
| **flutter-routing-di** | Routes in `lib/core/router/`, `BlocProvider` wiring, per-feature `get_it` injection files. | On demand, via `flutter-knowledge` or `/flutter-routing-di` |
| **drift-local-database** | Drift/SQLite local persistence: tables, DAOs, entities, migrations, local-only and hybrid repositories. | On demand, via `flutter-knowledge` or `/drift-local-database` |
| **hive-local-database** | Hive (hive_ce) local persistence: boxes, storage↔model mapping, local-only and hybrid repositories. | On demand, via `flutter-knowledge` or `/hive-local-database` |
| **flutter-testing** | A list of everything that can happen in a flow, written before its code, and the flow's stories: a few tests that use the real app like a person, against an imitated server, and write down what is seen, tapped and sent. Each story is lived on good, failing and slow days, with answers that come out of order or get lost, with no connection at all, after somebody was faster, on a small phone, leaving halfway, with the other choices and in the other language, and a run fails while a case of the list is lived nowhere. Also tables for code that decides, unit tests of one layer when you name it, and a script that says which tests notice nothing. | On demand, via `flutter-knowledge` or `/flutter-testing` |
| **add-translation** | Add localization key(s) to `en.json` and `ar.json` in sync, then regenerate `locale_keys.g.dart`. | On demand, via `flutter-knowledge` or `/add-translation` |
| **flutter-app-theme** | The `lib/core/theme` layer: `AppTokens` read as `context.tokens` (skin colors, spacing, radii, text, elevation, motion, shapes), skins as a list (built-in + JSON, `SkinRegistry`, `SkinCubit.select`), `AppTheme.of(skin)` with the `ColorScheme` mapping, when a design's value becomes a token, and `scripts/token_audit.py`, an audit that finds hardcoded values. | On demand, via `flutter-knowledge` or `/flutter-app-theme` |
| **flutter-accessibility-rtl** | Semantics, logical direction, large text, focus, targets and Arabic/RTL behavior. | Before affected user-facing UI work |
| **flutter-responsive-layout** | Parent constraints, breakpoints, overflow, keyboard/safe-area behavior and target sizes. | Before affected layout work |
| **flutter-performance** | Lazy lists, image decoding, rebuild/animation costs and evidence-based profiling. | When those mechanisms or performance concerns are touched |
| **flutter-review** | Read-only mechanical checks and manual architectural review, including app-relative untracked files. After large work, an agent of its own reads the change without knowing how it came about and names what would go wrong for a person. | Before substantial work is handed off, committed or reviewed |

## Design implementation and visual testing

Five skills cover the step between a design and the app, built on the
conventions above. The Figma, verification and golden skills were adapted from [Mohamed Draz's `flutter-design-fidelity`](https://github.com/draz26648/flutter_craft_skills)
(MIT). These design skills target projects on the current theme layer
(`context.tokens`).

| Skill | Purpose |
| --- | --- |
| **figma-to-widget** | Turns a Figma frame into widgets: Auto Layout to `Row`/`Column`, gaps to `VerticalSpace`, variables and styles to `context.tokens`, component instances to existing core widgets, `Stack` only where layers overlap. |
| **set-theme-from-html** | Applies the whole HTML design after automatic core readiness when needed: original assets/fonts, all seven theme groups and component mappings, with scoped source-backed checks. Invoke `/set-theme-from-html <html-design-path>` before later screen implementation. |
| **html-to-widget** | Turns an HTML prototype or boards of Claude Design into widgets: one command prints the computed layout, your project's own token beside each value and what no design shows on a small phone, then it maps flex to `Row`/`Column`, gaps to `VerticalSpace`, values to `context.tokens`, and JS-toggled states to cubit states. |
| **visual-verification** | Requires per-screen reference/Flutter/diff evidence and overall/worst-region percentages. Captures at matching viewport/DPR (default 750×1624), diffs them with `scripts/compare.py`, checks every box and icon with `scripts/box_check.py`, and fixes until it matches — four rounds of guesses, then only fixes whose cause is known. |
| **golden-tests** | Locks the matched screen in plain `flutter_test` goldens through a shared harness (the app's theme, real fonts and shadows), across the other skin, Arabic, 2× text and a small phone. |

These skills ship with `flutter-knowledge` on every supported harness.
They load from their descriptions or workflow handoffs; Gemini includes them
in its always-loaded context file.

## Install

Install separately for each harness you use. Every method reads the skills
straight from this repo (`plugins/flutter-knowledge/skills/`). All supported
harnesses receive the same 22 skills.

If you previously installed the separate `flutter-design-handoff` plugin, update
`flutter-knowledge` and remove the old plugin through your harness's plugin manager
to avoid loading duplicate skills.

### Claude Code

```bash
/plugin marketplace add OmarAly92/flutter-knowledge
/plugin install flutter-knowledge@flutter-skills
```

Update from a terminal — the first command refreshes the marketplace metadata, the second pulls the new version in:

```bash
claude plugin marketplace update flutter-skills
claude plugin update flutter-knowledge@flutter-skills
```

### Gemini CLI

```bash
gemini extensions install https://github.com/OmarAly92/flutter-knowledge
```

Update: `gemini extensions update flutter-knowledge`.

### OpenCode

Add to your `opencode.json`:

```json
{
  "plugin": ["flutter-knowledge@git+https://github.com/OmarAly92/flutter-knowledge.git"]
}
```

See [`.opencode/INSTALL.md`](./.opencode/INSTALL.md) for details. Update: `git pull` / clear the package cache.

### Pi

Install the package (its `package.json` exposes the Pi extension and skills):

```bash
pi package add github:OmarAly92/flutter-knowledge
```

### Codex

Run these in your OS terminal/shell — not inside an active Codex chat session
(that's where `/plugins` lives, for browsing what's already installed):

```bash
codex plugin marketplace add OmarAly92/flutter-knowledge
codex plugin add flutter-knowledge@flutter-skills
```

Then start a new Codex session to pick up the plugin. It reads
`plugins/flutter-knowledge/.codex-plugin/plugin.json`, which registers that
plugin's `skills/` and — like Claude
Code — wires up the `SessionStart` hook that force-loads `flutter-knowledge`
for Flutter projects.

Update: run both of these — the first refreshes the marketplace snapshot, the second reinstalls the latest version.

```bash
codex plugin marketplace upgrade flutter-skills
codex plugin add flutter-knowledge@flutter-skills
```

### Cursor / Kimi

Add this repo through the harness's plugin/extension manager. Each reads its own
manifest — `.cursor-plugin/plugin.json`, `.kimi-plugin/plugin.json` — which
registers `./plugins/flutter-knowledge/skills/`. Unlike Codex, these two are description-based triggering
only; no hook is wired up.

### Any other agent (universal fallback)

For any agent that reads `SKILL.md` files from `~/.claude/skills/`:

```bash
git clone https://github.com/OmarAly92/flutter-knowledge.git
cd flutter-knowledge
./install.sh
```

This symlinks all 22 skills into `~/.claude/skills/`, skipping any name that already exists there as a real folder (override the target with
`CLAUDE_SKILLS_DIR=/path ./install.sh`). Update with `git pull` and re-run
`./install.sh`.

## Repo structure

The plugin lives in `plugins/flutter-knowledge/` with Claude Code and Codex
manifests and one `skills/` folder. Every harness points at this folder.
See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for how to check, benchmark and release
a change or add a skill.

## License

MIT — see [`LICENSE`](./LICENSE). The plugin's
[`LICENSE`](./plugins/flutter-knowledge/LICENSE) preserves Mohamed Draz's
copyright for the adapted design skills.

## Checking changes to the skill implementation

Run `python3 scripts/focused_checks.py --base master` for the suites your change
affects, and the benchmark in `benchmark/README.md` before merging a skill change.
[`CONTRIBUTING.md`](./CONTRIBUTING.md#check-a-change) covers the checks that need Flutter.

Single-screen design requests build immediately and verify against the original HTML/Figma reference. Whole-app design planning produces foundation and per-screen briefs; explicit implementation continues through them. Every implemented design-backed screen/state is compared on its own, and the final answer gives its overall and worst-region pixel difference. A report file with artifact links is written only when the captures came from golden tests, the project already keeps one or you ask for it. Missing references or capture blockers are reported as not verified. See the [completion contract](plugins/flutter-knowledge/skills/visual-verification/SKILL.md#required-completion-contract).

Task routing and completion are defined once in [task workflows](plugins/flutter-knowledge/skills/flutter-knowledge/references/workflows.md); the steps only a design source needs are in [design-driven work](plugins/flutter-knowledge/skills/flutter-knowledge/references/design-work.md). Source inspection belongs to HTML/Figma readers; conventions to implementation skills; comparison to visual verification; capture/regression to golden tests; and findings to review.

The workflow reuses source facts/references only after dependency/profile/renderer fingerprint checks, resolves source-versus-token decisions early, retains full logs with concise summaries, and batches final checks. Required comparisons, variant inspection and review remain unchanged. See [cache safety](plugins/flutter-knowledge/skills/visual-verification/references/design-cache.md).

Before a design capture matrix, [calibration](plugins/flutter-knowledge/skills/visual-verification/references/preflight.md#reusable-component-calibration) checks effective typography, layout-versus-crop scaling, painted field bounds and shared composition through the real core/camera. Matching inspected inputs can reuse that scoped calibration; they never verify current screens.

[State coverage and baseline handoff](plugins/flutter-knowledge/skills/golden-tests/references/coverage-handoff.md) keep supplied design comparisons separate from unprovided-state regression/behavior checks. Inspected eligible candidates are promoted with prior PNG/profile/review backups, checked by ordinary golden tests without updating, and recovered through a resumable transaction if interrupted or rejected. Declared coverage does not prove that unvisited states were discovered.

[Stage measurements](plugins/flutter-knowledge/skills/visual-verification/references/stage-usage.md) record local timings/command counts and available provider counters without estimating missing tokens. Workload-matched comparisons preserve required coverage; these helpers do not promise a percentage reduction or establish provider billing. The agent records them only when you ask for cost or timing data, or when a benchmark needs them.

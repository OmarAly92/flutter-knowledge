# Dart MCP tools

In Claude Code, Codex and OpenCode this plugin connects a small MCP server, `flutter`. It works through the Dart SDK's own server (`dart mcp-server`, Dart 3.13 or newer), finds the app the user runs by itself and answers in a few lines. Every convention and check in these skills also works without it, and the tools never change the architecture, naming, package choices or authorization rules.

## One tool per job

| Job | Tool | Instead of |
| --- | --- | --- |
| See what is wrong in the running app | `get_runtime_errors`; `details` adds the constraints, hints and stack | Asking the user for the log, or guessing from the source |
| Find the code behind something on screen | `widget_inspector` with `find` | Searching `lib/` for a text that lives in a translation file |
| Put a finished batch of edits into the running app | `hot_reload` | Asking the user to reload |
| See how a package's or Flutter's code works | `package_source` with a class, a function or `Class.member`, several separated by commas, or any text | Memory, or opening the package's files in the pub cache |
| Find a package | `pub_dev_search` | A web search. Finding a package never authorizes adding it: dependencies follow `flutter-init` and the task scope. |
| Search the project's own code | grep and file search | A symbol search through the language server |
| Whole-project analysis and tests | The `flutter-review` helper | `flutter analyze` and `flutter test` next to it |

## The running app

- The user starts it, with `flutter run` or from the IDE, in debug mode. When no app is running, go on without one; ask for one only when the task cannot be judged without seeing it.
- Reload once per finished batch of edits, never between the files of one change, and skip it for comments and for files outside `lib/` and `assets/`. `hot_reload` restarts the app by itself for what a reload does not apply, such as a dependency registration or a new translation key; `hot_restart` is for a change to `initState` or to static state.
- Fix the errors your change caused, reload and read them again until none is left. Name an older error in one line instead of fixing it unasked.
- A clean reload is not a test, a review or design evidence. Design comparison uses `visual-verification`.
- The tools cannot see an uncaught error in async code: it shows only in the console of `flutter run`. A plugin with native code works only after the user stops the app and runs it again; until then its calls throw `MissingPluginException`.

## The official server next to it

Some sessions have the Dart SDK's server itself, usually as `dart`. Use the `flutter` tools for the jobs above, and the official ones for what only they do, such as driving a flow with `flutter_driver_command` (it needs the driver entry point from [integration tests](../../flutter-testing/references/integration-tests.md)). Where only the official server is connected, know these before you trust an answer:

- `dtd` `connect` comes first, with the URI whose workspace root is this project; one whose root is the home folder is usually the IDE's.
- `analyze_files` answers "No errors" for a broken file when the path is relative. Pass absolute paths.
- `get_runtime_errors` keeps only the end of a long log, so the first error, usually the cause, can be missing. Reload and read again after fixing the last one.
- `widget_inspector` `get_widget_tree` needs `summaryOnly`, or one screen fills the context.
- `lsp` `resolveWorkspaceSymbol` needs the exact name: part of one returns every match in every package.
- After a new translation key, a dependency registration or a change to `main()`, call `hot_restart`: a reload reports success and keeps the old value.
- `run_tests` prints far more than `flutter test --reporter failures-only`, and `dart_fix` rewrites files the task does not touch.

With neither server, the user can add the official one to their agent: the command is `dart mcp-server` (Dart 3.9 or newer).

## Other Flutter skill plugins

The official `dart-flutter` plugin and other skill packs can be installed next to this one. Where their guidance differs from these skills (routing package, HTTP client, localization system, architecture layers, JSON approach, error handling, test layout), these skills and the project configuration win. Use their tools and API facts; do not adopt their structure.

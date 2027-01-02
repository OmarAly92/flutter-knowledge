---
name: flutter-knowledge
description: Use for Flutter/Dart tasks to select the relevant conventions and workflow, including natural-language screen/design updates, architecture, implementation, debugging and review.
---

# Flutter knowledge

Map of the Flutter conventions: the rules that always apply, the tools, and the skill to invoke before writing each kind of code, instead of writing it from memory.

**The code is fixed.** These conventions are the source of truth for architecture, names, placement and style. Existing codebases may be old and inconsistent: where legacy code contradicts these skills, follow the skills and don't copy the legacy pattern.

**The way to it is yours.** The tools, the order of steps and the routes here are the shortest way found so far, not a procedure. Leave out what a task doesn't need, and go another way when you see one that reaches [the same end](#before-you-say-it-is-done) sooner or more surely.

Package mechanics in the examples follow the project's `.flutter-knowledge/config.yaml` ([contract](../flutter-init/references/configuration.md)); the conventions and names stay the same. When it is missing, creating it is part of the task, however small, because the review and every later session read it: `python3 ../flutter-init/scripts/init_config.py --project <project>` (a path from this skill's folder) writes it and nothing else.

## Where to start

For a small change, the rules here and the skill of the code it touches are enough. For a design, a whole feature, a plan, an initialization or a review, [task workflows](references/workflows.md) has what has to be true at the end and the usual way there.

For "the login UI changed; update it", [natural-language design updates](references/design-work.md#natural-language-design-updates) says how to find the source and the screen and keep its behavior. Ask only for what cannot be resolved reliably from the request and project.

## Tools first

The `flutter` MCP tools see what no file shows: the running app, its requests, the code inside packages. One call answers what would otherwise take several searches or a question to the user.

| When you need | Tool | How |
| --- | --- | --- |
| How a package or Flutter itself works, its versions, needs and changes, also for one the project does not have yet | `package_source` | `find` a class, `Class.member`, file or text, several with commas; without it, the README, versions and requirements. `pub_dev_search` finds a package |
| What is wrong on the screen | `get_runtime_errors` | Names the file and line; `details` adds the constraints |
| What the server really answered, or why a request failed | `http_requests` | `find` part of the path for the bodies; `send` asks for a path no screen loads yet |
| The code behind something on the screen | `widget_inspector` | `find` its text |
| To use the app: repeat a bug, try a change, walk a flow | `drive_app` | All steps in one call. It starts the app, loads and analyzes your changes, waits by itself and answers for the phone: `photo`, `face ok`, `push {…}` |
| A screen loading, empty, failed and offline | `drive_app` | `states /trips: tap Trips`. Its replies are made up: never take them for what the server sends |
| A screen on a small phone, with large text, in the other languages | `drive_app` | `fit`; what you changed is tried by itself |
| A screen against its design | `drive_app` | `match design/reference/trips.png` |
| Whether the tests pass, and what changed in a golden picture | `run_tests` | What your changes can touch, in seconds; `all` once at the end |
| The project's own code | grep | |
| To say what this plugin itself got wrong, lacks or could do better | `plugin_feedback` | A ticket the moment you notice it, then go on |

What has saved the most:

- Each call is a round trip: finish the code of the whole flow, then [walk all of it in one call](references/dart-mcp.md#walk-a-finished-flow-in-one-call). After a fix, go back only to the screens it changed.
- `drive_app` has already loaded and analyzed your changes: a reload, restart or analysis of your own adds nothing. A simulator control costs a picture and a guess for each touch, so keep it for what the answer says no step reaches.
- Repeat a reported bug before you fix it, and again after.
- You run the app yourself, without waiting for the user. With none open, send `drive_app` the single step `run` beside your first reads: it opens while you work.

What was in the app before you is the user's: to try a button that deletes or changes that, `Clear all` included, answer its request yourself first (`fake DELETE /: {}` before the tap holds back every delete). [Dart MCP tools](references/dart-mcp.md) has what the tools cannot see and what to do without them. Where other installed Flutter skill plugins differ, these conventions win.

## Hard rules (always on)

- **Configured state backend, fixed conventions** — for `flutter_bloc` / `bloc`, use Cubit, never event-based Bloc. Alternative packages keep the same owner-held data, operation-specific state names and lifecycle responsibilities (`flutter-state-management`).
- **Screens are `StatelessWidget` with no state-owner/provider construction** — the provider lives at the route/composition boundary (the `lib/core/router/app_router.dart` case on the default stack), whichever router is configured. The initial fetch runs on state-owner creation (the Cubit constructor by default), never in screen `initState`. Bloc root NetworkCubit is factory-created by its normal eager provider and closed by that provider; see `flutter-core`. AppRouter owns its public initial-route decision; MyApp only reads it.
- **Screen/Body split**: the `<Screen>` file handles effects and wraps `AppScaffold` (+ `GlobalAppbar`) whose `body:` is a separate `<Screen>Body` widget. The Body holds selective state rebuilding and layout (`BlocListener` / `BlocBuilder` on the default stack), returns bare content, and never builds its own scaffold or app bar.
- **Every state-driven builder filters the exact operation states it rebuilds on** — `BlocBuilder.buildWhen` on the default stack, the selected backend's equivalent otherwise; an unfiltered builder rebuilds on every emit.
- **No `Widget _buildX()` methods** — every extracted widget is a `StatelessWidget` class in its own file; one widget class per file except the ordinary/sliver spacing family in `core/widgets/layout/space_widgets.dart` (owned by `flutter-screen-ui`).
- **Core wrappers over raw widgets**: `AppText`, `AppScaffold`, `GlobalAppbar`, `VerticalSpace`/`HorizontalSpace`, `PrimaryButton`, `AppTextField`, `AppLoader`, `AppErrorWidget`, … instead of `Text`, `Scaffold`, `AppBar`, `SizedBox` — when the wrapper exists in the project's `lib/core/widgets/`. If it does not, fall back to the raw Flutter widget; never import or invent a missing wrapper.
- **Design-widget imports follow `pubspec.yaml`** — if it declares `material_ui` / `cupertino_ui` (Flutter 3.50+), import `package:material_ui/material_ui.dart` / `package:cupertino_ui/cupertino_ui.dart`, else keep `package:flutter/material.dart` / `cupertino.dart`; swap the SDK import in skill examples accordingly. Never mix the two (their types differ); migrate only when asked (`flutter-screen-ui`).
- **Every design value is a token read through `context.tokens`** — `tokens.skin` (colors), `tokens.space` (gaps, padding), `tokens.radius` (corners), `tokens.text` (text styles), `tokens.elevation` (shadows), `tokens.motion` (durations, curves, springs), `tokens.shape`. Never inline `Color(0x...)`, raw `TextStyle(...)`, a literal radius, or an animation `Duration`/`Curves` in presentation code. Read tokens in `build`; in `initState`, `dispose`, a `late final` initializer or a cubit (where `Theme.of` asserts) use `AppMotion.standard` / `AppShapes.standard` instead.
- **Every user-facing string uses the configured localization accessor** (`LocaleKeys.<group>_<key>.tr()` for easy_localization, keys grouped per feature folder plus `common` — every screen in `lib/feature/trips/` uses the `trips` group, never a per-screen group; flat in projects whose JSON is flat) — never a raw `'...'` literal in a widget shown to the user, except the sample content of a design-only screen.
- **Generated Dart (`locale_keys.g.dart`, `*.g.dart`, `*.freezed.dart`, `*.mocks.dart`) is never edited by hand** — the next generator run overwrites the edit. After adding translation keys, run the generator; when you cannot run it, leave the file untouched and give the user the command (`add-translation`).
- **No number literal in spacing, `0` included** — padding with empty sides is `EdgeInsetsDirectional.only(...)` naming only the sides that have a `tokens.space` value, never `fromLTRB(…, 0, …)`.
- **`AppTextField.textInputAction` is required** — every field passes it; if the project's wrapper lacks it, add it as a required parameter and update its callers in the same change.
- **No `flutter_screenutil` in feature code** — no `.h`/`.w`/`.r`/`.sp`, no import; spacing and radii come from `context.tokens.space` / `context.tokens.radius`.
- **Static-only classes are `sealed class X`** — never a private `X._()` constructor.

## Hard rules for data and design sources

- **Errors stop at the repository** — it checks the payload the owner needs and turns every exception into a `Failure`; state owners only call `result.when`, with no `try`/`catch`, `throw` or direct `apiStatus`/`statusCode` comparison (branch on named `Failure` getters). See `flutter-data-layer`.
- **Sensitive persisted values use `SecureCacheHelper` and `SecureCacheKeys`; non-sensitive preferences use `CacheHelper` and `CacheKeys`.** Follow the [cache contract](../flutter-core/references/core-contracts.md#cache-storage); never fall back to plaintext when secure storage fails. Reading this contract does not invoke core bootstrap.
- **No code generation or models nobody asked for** — add `freezed`, `json_serializable` or `build_runner` only when `pubspec.yaml` already has them, and create only the model classes the request needs.
- **Design without an API = UI only, sample content static in the widgets** — even when the request supplies sample data or asks for mock/dummy data. No fake data source, model, params, repository, sample-data list/object or sample JSON; each sample value the API will later supply is a literal in the widget that shows it, while fixed UI copy still uses `LocaleKeys`. When the API arrives, the literals are replaced by model fields. See `flutter-screen-ui` → Design-only screens.
- **Design values come from the source's computed values** — for HTML, the computed CSS read through `html-to-widget` / `set-theme-from-html`. A prototype's visible source can hold decoy or overridden values, so don't transcribe it by eye or set tokens from a screenshot; `flutter-app-theme` owns token decisions.
- **Placement**: `logic/` holds only `<screen>_cubit.dart`, `<screen>_state.dart` and `helpers/` (builders, formatters, constants); a class with fields is an `XModel` / `XParams` under `data/model/`. A widget shared by screens of one feature goes in `presentation/widget/`; across features, `lib/core/widgets/<role>/`. An app with two or more account roles that each get their own interface uses `lib/feature/global/<feature>/` (pre-login and shared features) and `lib/feature/<role>/<feature>/` with role-prefixed names (`ClientHomeCubit`). See `flutter-feature-structure`.
- Single quotes, `const` constructors, `final` locals, classic constructors (Dart 3.13+ primary constructors, `class X(final int a);`, only where the project already uses them), no `print` (use the configured logger; `talker` by default), no comments beyond non-obvious business rules — with the explicitly requested main command-block exception owned by `flutter-core`; except the `///` doc comment every theme token, skin slot and text style carries (`flutter-app-theme`). Project/user instructions prohibiting comments take precedence; keep design explanations in the mapping report instead.

## Before you say it is done

This is what counts, whichever way you went:

- **You saw it work**: a reported bug is gone when you repeat its steps, and what you built or changed reads right wherever the change can show: the states its requests bring, a small phone with large text, the other languages. The [stories](../flutter-testing/SKILL.md) of a flow live most of this through the real app in seconds; the running app shows the rest: the looks, gestures, the real server. Name what you could not see.
- **It matches its design** when it has one: each screen in scope compared with its source (`visual-verification`), the difference in your answer.
- **The project holds**: after your last edit, format, analysis, these conventions and every test the change can reach pass. One command checks them and lists what only you can judge: `python3 ../flutter-review/scripts/review.py --project <project>` (a path from this skill's folder). It is the slowest step, so give it the longest time limit your shell tool has, send it with the walk you expect to be the last, and leave `flutter analyze` and the tests to it. When the helper cannot finish, `flutter-review` says how to go on.
- **The plugin learns from it**: what its skills, tools or checks got wrong or lacked is in [a ticket](references/project-folder.md#feedback-on-the-plugin), one command without the tool, not only in your answer.

While you work, `dart format <file> …` leaves the files you didn't touch alone, and `run_tests` runs the tests that your changes can touch. Project requirements that ask for more come first. A release build, an install on the user's own phone and anything that leaves this computer need the user's word.

## Skill map — invoke before writing

Invoke the skill on the right (via the Skill tool, or `/<skill-name>`) before you write or edit the code on the left: it holds the exact names, file shapes and signatures, which the project's older code may get wrong. Invoke every skill the task touches; a new feature usually needs all five core skills.

| Before you write… | Invoke |
| --- | --- |
| Initialize package selections from `pubspec.yaml`, create/refresh the config, or move an older `flutter-knowledge.yaml` | `flutter-init` |
| Create/complete core explicitly, bootstrap a confirmed fresh app before implementation, or complete a task-required shared-core dependency | `flutter-core` under the [core readiness gate](references/core-readiness.md) |
| A new feature, a new screen, or any new file (folder tree, `_screen` suffix, where files go, mirroring an existing file) | `flutter-feature-structure` |
| A model, params class, remote data source, repository, `EndPoints` entry, or `Failure` handling | `flutter-data-layer` |
| A state owner, cubit, controller or state class | `flutter-state-management` |
| A screen, body, widget, bottom sheet, dialog, snackbar, form field, localized string, color, text style, spacing, or navigation call | `flutter-screen-ui` |
| A route, `BlocProvider`, `MultiBlocProvider`, or `get_it` registration (`<feature>_injection.dart`, `lib/core/di/`) | `flutter-routing-di` |
| A bottom nav bar, tab shell or main screen with tabs | `flutter-routing-di`, then build exactly its [app nav bar recipe](../flutter-routing-di/references/app-nav-bar.md) |
| A missing translation key | `add-translation` |
| Local persistence | `drift-local-database` or `hive-local-database`, the one configured |
| User-facing controls, semantics, RTL/directional behavior or text scaling | `flutter-accessibility-rtl` |
| Constraints, breakpoints, keyboard insets, several layout targets, or a layout exception (overflow, unbounded height/width, misplaced `Expanded`) | `flutter-responsive-layout` |
| Large lists/grids, image decoding, animation cost, build work or measured jank | `flutter-performance` |
| A findings-only review, readiness check or substantial work before handoff/commit/PR | `flutter-review` |
| Design-driven screen capture, source comparison and completion evidence | `visual-verification` + `golden-tests` |
| A flow of two or more screens: before the code, to write down the cases its design leaves out, and when it is built or changed, to tell its stories | `flutter-testing` |
| Widget previews (`@Preview`, the Flutter Widget Previewer) — only when the user asks | `flutter-screen-ui`, then its [widget previews](../flutter-screen-ui/references/widget-previews.md) |
| An animation (duration, curve, spring, stagger, page transition); a design's values matched to tokens, and whether one becomes a new one; a skin, the skin picker, or `ThemeData`; an audit for hardcoded values; or any file under `lib/core/theme/` | `flutter-app-theme` |
| A new or existing screen/component built or updated to match an HTML prototype, a `.dc.html` board or a Figma frame, including casual UI-update requests | `html-to-widget` / `figma-to-widget` for the resolved source |
| Apply the whole HTML design to the app theme and import original assets/fonts, with core readiness handled when needed | `set-theme-from-html` + `flutter-app-theme`; later screen work uses `html-to-widget` |
| Whole-app design planning or source extraction for foundations | `html-to-widget` / `figma-to-widget`; follow the planning/foundations route in task workflows |

Older project: if it has no `lib/core/theme/app_tokens.dart` (and `grep -rn "class AppTokens" lib` finds nothing), it predates `context.tokens`. Keep using its own theme classes (`context.skin` or `AppColors`, `AppTextStyle`, static `AppMotion`) and invoke `flutter-app-theme`, which says how; do not migrate it unless the user asks.

Storage follows the engine in the project config, and only as far as the feature needs it. Several engines need the user's choice; for one without a skill see [package mechanics](../flutter-init/references/package-adaptation.md#persistence).

## Tests

A flow you build, or whose way you change, gets its stories without being asked: three or four, which are its test and your look at it through the person's eyes. Write other tests only when the user asks for them (`flutter-testing`). Three checks need no separate request:

- wiring dependencies updates the existing DI registration test;
- design-driven work compares each screen with its source: with `match` in the running app, or with a golden capture harness where none can run;
- where no app can run, an existing-screen design update adds one [device and text-size test](references/design-work.md#proportional-checks-for-existing-screen-updates) per changed screen, in the place of `fit`.

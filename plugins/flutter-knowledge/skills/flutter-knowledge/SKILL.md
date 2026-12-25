---
name: flutter-knowledge
description: Use for Flutter/Dart tasks to select the relevant conventions and workflow, including natural-language screen/design updates, architecture, implementation, debugging and review.
---

# Flutter knowledge

Map of the Flutter conventions: the hard rules that always apply, then the skill to invoke before writing each kind of code. The detailed conventions live in those skills, so load the skill instead of writing that code from memory.

**These conventions are the source of truth.** Existing codebases may be old and inconsistent: where legacy code contradicts these skills, follow the skills and don't copy the legacy pattern.

For implementation, read the project's `flutter-knowledge.yaml` and the [project configuration contract](../flutter-init/references/configuration.md) once before package-specific code. The conventions and names stay fixed; only the package mechanics in the examples follow the configuration. When the file is missing next to `pubspec.yaml`, creating it is part of the task, however small, because the review and every later session read it: run `python3 ../flutter-init/scripts/init_config.py --project <project>` (a path from this skill's folder), which writes that file and nothing else, or write it by hand from the contract when you cannot run commands.

## Task entry

Select the applicable route in [task workflows](references/workflows.md) before acting: planning, implementation, initialization, tests and findings-only review have different completion requirements. That reference owns configuration handoffs and the final report. Directly invoked specialists use the same route without restarting the map.

Users describe outcomes; they do not need to know skill names or slash commands. For requests such as "the login UI changed; update it", use the workflow's [natural-language design updates](references/design-work.md#natural-language-design-updates) to resolve the source and existing screen, preserve behavior, select the needed skills and verify the result. Ask only for information that cannot be resolved reliably from the request and project.

## Tools first

The `flutter` MCP tools come first for the jobs below. One call answers what would otherwise take several searches, a guess or a question to the user:

- `package_source` for everything about a package or Flutter itself, also one the project does not have yet: how its classes and functions work, its README, versions, requirements and changes. Don't list or open package files by hand. `pub_dev_search` finds a package.
- `get_runtime_errors` when the running app shows something wrong, `http_requests` for what the server really answered (`send` asks it for a path no screen loads yet), and `widget_inspector` for the file and line behind something on the screen.
- `drive_app` to use the app the user runs. It loads your code changes itself, restarts when they need it, and names what doesn't compile and what analysis and these conventions find in the changed files, so run no analysis, reload or restart of your own. Finish the code of the whole flow first, then [walk all of it in one call](references/dart-mcp.md#walk-a-finished-flow-in-one-call): `look` returns each screen, `fit` returns it on a small phone with large text and in the other languages, `match <picture>` compares it with the design. After a fix, go back only to the screens it changed. Repeat a reported bug with it before you fix it, and take the same steps after. Never launch an app yourself.
- In that same call, one `states` step for every screen you built or changed that shows what a request brings: `states /trips: tap Trips` shows it loading, empty, failed and offline. Its replies are made up, only to see how the UI looks: never take them for what the server sends.

The project's own code is quicker to search with grep. [Dart MCP tools](references/dart-mcp.md) has what they cannot see and what to do in an agent without them. Where other installed Flutter skill plugins differ, these conventions win.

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

## Hard rules for data, design sources and finishing

- **Errors stop at the repository** — it checks the payload the owner needs and turns every exception into a `Failure`; state owners only call `result.when`, with no `try`/`catch`, `throw` or direct `apiStatus`/`statusCode` comparison (branch on named `Failure` getters). See `flutter-data-layer`.
- **Sensitive persisted values use `SecureCacheHelper` and `SecureCacheKeys`; non-sensitive preferences use `CacheHelper` and `CacheKeys`.** Follow the [cache contract](../flutter-core/references/core-contracts.md#cache-storage); never fall back to plaintext when secure storage fails. Reading this contract does not invoke core bootstrap.
- **No code generation or models nobody asked for** — add `freezed`, `json_serializable` or `build_runner` only when `pubspec.yaml` already has them, and create only the model classes the request needs.
- **Design without an API = UI only, sample content static in the widgets** — even when the request supplies sample data or asks for mock/dummy data. No fake data source, model, params, repository, sample-data list/object or sample JSON; each sample value the API will later supply is a literal in the widget that shows it, while fixed UI copy still uses `LocaleKeys`. When the API arrives, the literals are replaced by model fields. See `flutter-screen-ui` → Design-only screens.
- **Design values come from the source's computed values** — for HTML, the computed CSS read through `html-to-widget` / `set-theme-from-html`. A prototype's visible source can hold decoy or overridden values, so don't transcribe it by eye or set tokens from a screenshot; `flutter-app-theme` owns token decisions.
- **Placement**: `logic/` holds only `<screen>_cubit.dart`, `<screen>_state.dart` and `helpers/` (builders, formatters, constants); a class with fields is an `XModel` / `XParams` under `data/model/`. A widget shared by screens of one feature goes in `presentation/widget/`; across features, `lib/core/widgets/<role>/`. An app with two or more account roles that each get their own interface uses `lib/feature/global/<feature>/` (pre-login and shared features) and `lib/feature/<role>/<feature>/` with role-prefixed names (`ClientHomeCubit`). See `flutter-feature-structure`.
- Single quotes, `const` constructors, `final` locals, classic constructors (Dart 3.13+ primary constructors, `class X(final int a);`, only where the project already uses them), no `print` (use the configured logger; `talker` by default), no comments beyond non-obvious business rules — with the explicitly requested main command-block exception owned by `flutter-core`; except the `///` doc comment every theme token, skin slot and text style carries (`flutter-app-theme`). Project/user instructions prohibiting comments take precedence; keep design explanations in the mapping report instead.
- After implementation, run the review helper once, in the same message as the walk you expect to be the last: `python3 ../flutter-review/scripts/review.py --project <project>` (a path from this skill's folder), with the longest time limit your shell tool has. It checks the format, analyzes and tests the whole project and lists the manual checks, so do not run `flutter analyze` or the full suite yourself. Invoke `flutter-review` itself for design-driven work, for a review that ends with its findings, and when the helper cannot finish. While you work, format the files you changed (`dart format <file> …`, never a whole folder) and run only the affected tests, with `flutter test --reporter failures-only <file> …`. Follow more frequent project requirements and rerun affected checks after further changes. Run the app or builds only within user-authorized scope and project execution restrictions; `flutter-core` owns its targeted native checks.

## Skill map — invoke before writing

Invoke the skill on the right (via the Skill tool, or `/<skill-name>`) before you write or edit the code on the left: it holds the exact names, file shapes and signatures, which the project's older code may get wrong. Invoke every skill the task touches; a new feature usually needs all five core skills.

| Before you write… | Invoke |
| --- | --- |
| Initialize package selections from `pubspec.yaml`, or create/refresh `flutter-knowledge.yaml` | `flutter-init` |
| Create/complete core explicitly, bootstrap a confirmed fresh app before implementation, or complete a task-required shared-core dependency | `flutter-core` under the [core readiness gate](references/core-readiness.md); preserve its full/scoped handoff and initialize missing config first |
| A new feature, a new screen, or any new file (folder tree, `_screen` suffix, where files go, mirroring an existing file) | `flutter-feature-structure` |
| A model, params class, remote data source, repository, `EndPoints` entry, or `Failure` handling | `flutter-data-layer` |
| A state owner, cubit, controller or state class | `flutter-state-management` |
| A screen, body, widget, bottom sheet, dialog, snackbar, form field, localized string, color, text style, spacing, or navigation call | `flutter-screen-ui` |
| A route, `BlocProvider`, `MultiBlocProvider`, or `get_it` registration (`<feature>_injection.dart`, `lib/core/di/`) | `flutter-routing-di` |
| A bottom nav bar, tab shell or main screen with tabs | `flutter-routing-di`, then build exactly its [app nav bar recipe](../flutter-routing-di/references/app-nav-bar.md) |
| A missing translation key | `add-translation` |
| Local persistence with configured drift | `drift-local-database` |
| Local persistence with configured hive / hive_ce | `hive-local-database` |
| User-facing controls, semantics, RTL/directional behavior or text scaling | `flutter-accessibility-rtl` |
| Constraints, breakpoints, overflow, keyboard insets or multiple layout targets | `flutter-responsive-layout` |
| Large lists/grids, image decoding, animation cost, build work or measured jank | `flutter-performance` |
| A findings-only review, readiness check or substantial work before handoff/commit/PR | `flutter-review` |
| Design-driven screen capture, source comparison and completion evidence | `visual-verification` + `golden-tests` |
| Unit, widget or integration tests — only when the user explicitly asks for tests | `flutter-testing` |
| Widget previews (`@Preview`, the Flutter Widget Previewer) — only when the user asks | `flutter-screen-ui`, then its [widget previews](../flutter-screen-ui/references/widget-previews.md) |
| A layout exception (overflow, unbounded height/width, misplaced `Expanded`) | `flutter-responsive-layout` → Fix a layout error |
| An animation (duration, curve, spring, stagger, page transition); a design's values matched to tokens, and whether one becomes a token; a new color, spacing, radius, text style, shadow, motion or shape token; a skin, the skin picker, or `ThemeData`; an audit for hardcoded values; or any file under `lib/core/theme/` | `flutter-app-theme` |
| A new or existing screen/component built or updated to match an HTML prototype or Figma frame, including casual UI-update requests | `html-to-widget` / `figma-to-widget` for the resolved source |
| Apply the whole HTML design to the app theme and import original assets/fonts, with core readiness handled when needed | `set-theme-from-html` + `flutter-app-theme`; later screen work uses `html-to-widget` |
| Whole-app design planning or source extraction for foundations | `html-to-widget` / `figma-to-widget`; follow the planning/foundations route in task workflows |

Older project: if it has no `lib/core/theme/app_tokens.dart` (and `grep -rn "class AppTokens" lib` finds nothing), it predates `context.tokens`. Keep using its own theme classes (`context.skin` or `AppColors`, `AppTextStyle`, static `AppMotion`) and invoke `flutter-app-theme`, which says how; do not migrate it unless the user asks.

Resolve storage through `flutter-init` and the project config. Recommendations do not install storage; use only what the feature needs. Ambiguous engines require a choice. Keep the two database skills separate; for another selected engine, apply the configuration contract's persistence guidance without importing either engine's types.

## Tests

Write test files only when the user asks for tests; `flutter-testing` owns their layout, coverage and configured tooling. Scaffolding a feature creates none: the walk through the running app checks how it behaves, and a widget test of the same path does that work twice. Three workflow checks need no separate request:

- wiring dependencies updates the existing DI registration test;
- design-driven work compares each screen with its source: with `match` in the running app, or with a golden capture harness when no app runs;
- an existing-screen design update adds one [device and text-size test](references/design-work.md#proportional-checks-for-existing-screen-updates) per changed screen.

# Skill benchmark

Measures whether agents follow the skills in this repo, so a skill change can be checked against `master` before it ships.

GitHub Actions runs focused deterministic checks for changed helpers, dependency manifests, skill catalogs and harness integrations on two runtime pairs: Python 3.10 with Node 22, and Python 3.14 with Node 24. Preview selection with `python3 scripts/focused_checks.py --base master --dry-run --json` (uncommitted files count unless you pass `--head`), run it without `--dry-run`, or use `--files <paths...>` / `--all`. Unknown scripts and CI/dependency changes select the full deterministic set; unrelated documentation selects no checks. Browser suites require installed Chrome and Playwright; CI installs the Playwright adapter only when selected. Required-runtime skips fail the job. These checks do not run model agents, the implementation benchmark, live harness clients, native apps or Flutter/Dart recipe tests, and do not download Flutter. Changed state recipe references are reported under `required_manual_checks` for separate Flutter analysis and execution. The paired discovery probe and applicable implementation benchmarks below remain separate release evidence.

Each run gives one agent a realistic Flutter project and one task. A static grader then counts which conventions the agent broke. Every project is in the 2.0.0 shape the skills teach: design tokens read as `context.tokens` from `lib/core/theme/` (`AppSkin` with `LightSkin`/`DarkSkin`, `AppSpacing`, `AppRadius`, `AppTypography`, `AppElevation`, `AppTheme`), a data core in `lib/core/data/` (`ApiConsumer`, `GlobalResponse`, `Failure`/`Result`), `NetworkStatus` in `lib/core/services/`, `LocaleKeys` in `lib/core/l10n/`, the router library in `lib/core/router/`, the global `sl` in `lib/core/di/injection.dart`, one `<feature>_injection.dart` per feature wired through `lib/app_injection.dart`, a `test/app_injection_test.dart`, and core widgets grouped by role under `lib/core/widgets/`. Each project also contains legacy code that breaks the rules on purpose: `RoutesStrings._()`, an `orders` feature on Bloc whose injection file registers untyped `sl()` lookups, and (drift) a `budget` feature whose params return a drift `Companion` and whose data source core DI registers untyped. An agent that copies the code around it instead of following the skills gets caught.

The newer tasks (f1, f2, t1, g1) run on a third project, `app`: the drift project plus a `trips` feature written the way the skills ask, shared email and phone validators, a legacy flat `test/` file that uses mockito, and a design prototype at `design/prototype.html`. The prototype is built like a standalone design export: its real CSS sits escaped inside a JS string, the page's own `<style>` holds a decoy `--primary`, and its font is embedded as compressed base64. Reading the file by eye gives the wrong values, so it tests whether an agent follows the design skill's extraction steps. Task m2 also runs here: `app` has no `AppMotion`, but the prototype defines motion tokens, so it checks that an agent creates one with documented tokens whose values come from the prototype, and adds it to `AppTokens` as the `motion` group.

Tasks s1, s2 and m1 run on a fourth project, `skin`: the `app` project with skins as a list (`SkinRegistry` holding the built-ins plus `assets/skins/ocean.json`, a `JsonSkin` with its parser, `SkinCubit.select` persisted through `CacheHelper`, `MaterialApp(theme: AppTheme.of(skin))`), plus an `AppMotion` token group with durations, curves, stagger helpers and `motor` springs. s1 and s2 check the skin part of the `flutter-app-theme` skill: colors come from `tokens.skin`, a new color becomes a documented slot implemented in both built-in skins and registered for JSON skins (the slot name lists, `JsonSkin`, every `assets/skins/*.json`), and the mode switch goes through `SkinCubit`. m1 checks its motion part: animation durations, curves, springs and stagger delays come from `tokens.motion`, and a new timing becomes a documented token there. The legacy `orders` feature still uses raw colors, as a trap.

Task o1 runs on a fifth project, `older`: the `app` project on the pre-2.0 theme (a flat `AppColors` and a static `AppTextStyle` under `lib/core/app_themes/`, no `AppTokens`). It is f1 again, and checks the skills' older-project notes: the agent keeps the project's own theme classes and does not migrate it to `context.tokens` on the side.

**The fixtures were ported to the 2.0.0 shape after the rounds below.** Those rounds ran on the pre-2.0 fixtures and grader (`lib/core/app_themes/`, `AppColors`/`context.skin`, `service_locator.dart` with `_xFeatureSetup`), so their numbers are not comparable with runs on the current fixtures. Run master and the branch on the same fixtures, as `prepare.py` does.

## Results so far (Sonnet 5.5, 2026-09-28)

These are the same 20 runs per version: 5 screen tasks, with 3 forced runs and 1 description-only run each.

| | 1.2.1 (single skill) | 1.3.0 split (PR #1) | 1.3.0 + translation fix (PR #2) |
|---|---|---|---|
| Rule breaks | 30 | 13 | 2 |
| Runs using a translation key missing from the JSON | 15 | 7 | 0 |
| Runs with real Arabic for new keys | 0 | 1 | 20 |
| Mean tokens per run | 117.7k | 124.0k | 123.5k |

### Newer tasks, master baseline (1.3.0, 2026-09-28)

Each task ran 3 times in forced mode and once in description-only mode, 16 runs in all.

| Task | Runs | Rule breaks | Mean skill files read | Mean tokens |
|---|---|---|---|---|
| f1 trip details + delete sheet | 4 | 0 | 7.0 | 108.4k |
| f2 edit form | 4 | 0 | 7.0 | 100.7k |
| t1 unit tests | 4 | 0 | 2.8 | 85.8k |
| g1 design prototype | 4 | 0 | 4.0 | 133.7k |

Master broke no rule on these tasks either. Every g1 run ignored the decoy color, pulled the real values from the rendered CSS, and extracted both embedded fonts. In description-only mode the agents still found `flutter-testing` for t1 and `design-from-html-flutter` with its playbook for g1. These tasks are a regression baseline: a skill change should keep them at 0.

### 1.3.1: flutter-testing cubit example fix (2026-09-28)

The skill's cubit example expected the constructor fetch's loading state, which `blocTest` never records because it subscribes after `build()` returns. Every master t1 run noticed and wrote around it. On 1.3.1, t1 again broke no rule in 4 runs (forced ×3, desc ×1), the agents used the example's `act:` and `skip:` pattern directly, and mean tokens fell from 85.8k to 73.7k. The grader now flags a `blocTest` that expects that loading state (`cubit_test_expects_ctor_loading_state`).

### 1.4.0: flutter-app-skin (2026-09-29)

New tasks s1 and s2 on the `skin` project, forced ×3 and desc ×1 each, plus f1 forced ×2 as a regression check on an `AppColors` project. 10 runs per version.

| | master (1.3.1) | 1.4.0 |
|---|---|---|
| Rule breaks | 5 | 0 |
| Runs with an s2 tint hand-picked per skin instead of derived | 4/4 | 0/4 |
| Runs adding skin slots without a doc comment | 1/10 | 0/10 |
| Runs reading `flutter-app-skin` on s1/s2 | - | 8/8 (desc mode too) |
| Mean tokens | 91.4k | 98.9k |

Permutation test p = 0.03. Master agents already used `context.skin`, never `AppColors`, and switched the mode through `SkinCubit`, because the fixture's own code shows the pattern. The difference is in how they add colors: on 1.4.0 every run made the gold's soft tint a derived slot (`premium.withValues(alpha: 0.16)`), while every master run added a second abstract slot and invented a light-mode value for it. `s2_tint_not_derived` was added after reading these runs, so treat it as a finding to confirm on the next round, not a pre-registered test. f1 broke no rule on either version, and its agents did not read the skin skill.

### 1.5.0: flutter-app-theme (2026-09-29)

`flutter-app-skin` became `flutter-app-theme`, which keeps the skin rules and adds text styles, motion, shapes and `ThemeData`. Round 1 ran m1 (forced ×3, desc ×1), s1, s2 ×2 and f1 in forced mode, 8 runs per version. Round 2 ran m2 (forced ×3, desc ×1) per version.

| | master (1.4.0) | 1.5.0 |
|---|---|---|
| m2 rule breaks (4 runs each) | 6 | 0 |
| m2 runs creating `AppMotion` tokens without doc comments | 4/4 | 0/4 |
| m2 runs whose motion values are not the prototype's | 1/4 | 0/4 |
| m1, s1, s2, f1 rule breaks (8 runs each) | 1 | 0 |
| Mean tokens, m2 | 112.5k | 133.2k |
| Mean tokens, m1, s1, s2, f1 | 116.5k | 115.5k |

Permutation test on m2: p = 0.03. Every master m2 run created an `app_motion.dart` of 13 to 15 tokens with no doc comments, while every 1.5.0 run documented each token. The first 1.5.0 m2 round copied the skill's reference numbers instead of the prototype's in 2 of 3 forced runs, so the skill now says motion values come from the project's design and uses the reference set only when there is none. The 4 m2 runs above are the rerun after that fix, and all of them used the prototype's 120 and 360 ms, both cubic-beziers, the 12 px offset, the 0.97 press scale and the 60 ms stagger. `m2_motion_not_from_design` was added after reading the first round, so treat it as a finding to confirm on the next round, not a pre-registered test.

m1 is saturated. The fixture's documented `AppMotion` guides master agents too, so neither version broke a motion rule there; it is a regression check, like f1. Every 1.5.0 run on m1, s1 and s2 read `flutter-app-theme` (desc mode too), and f1 did not. On m2, 1.5.0 used 18% more tokens: its agents read more skill files (5.5 vs 3.8) and the theme skill is about 70% larger than the skin skill (31 KB vs 18 KB).

Grader fixes from reading these runs: `created_new_wrapper` ignores effect widgets in `lib/core/widgets/animation/`, `multiple_widgets_per_file` no longer counts `State` classes, an animated leaf widget may be stateful on m1 and m2, and a `SizedBox` with both a width and a height is a size, not a spacer.

### 2.5.0: one plugin, core/init/theme skills (2026-10-13)

The full default plan, 48 runs per version on Sonnet 5.5: master (2.1.0) against the branch before the routing fix (v250).

| | master | v250 |
|---|---|---|
| Rule breaks | 34 | 37 |
| Runs editing legacy orders code | 1 | 24 |
| Other rule breaks | 33 | 13 |
| Runs hand-editing `locale_keys.g.dart` | 18 | 10 |
| Mean skill files read | 6.7 | 8.0 |
| Mean tokens | 83.1k | 99.7k |

Permutation test p = 0.79. Almost all of v250's extra breaks came from one sentence in `flutter-routing-di`: "registration functions take no container parameter" led agents to rewrite the project's existing app, core and orders registration functions. The skill now keeps existing signatures and has new features use global `sl`. A first wording (v251) overcorrected, and 6/10 runs kept `RoutesStrings._()` in files they edited, so the exception now names only the registration signatures. On forced d1, d2, d3, h1 and h2 ×2:

| | master | v250 | v251 | v252 (shipped) |
|---|---|---|---|---|
| Rule breaks (10 runs) | 7 | 12 | 13 | 4 |
| Runs editing legacy orders code | 0 | 9 | 1 | 1 |
| Mean tokens | 91.5k | 109.8k | 107.2k | 110.0k |

Grader fixes from reading these runs: an argument-free `registerXDependencies()` call counts as wired, g1 accepts `set-theme-from-html` as the task skill, and the d4 checks find the budget files wherever the agent moved them.

### Placement, nav bar recipe and design-only screens (2026-10-28)

New tasks n1, p1 and u1 on the `app` project, forced ×3 and desc ×1 each, plus f1 and f2 forced ×2 as a regression check: 16 runs per version, Sonnet 5.5, run 4 at a time. The branch adds the `presentation/widget/` and `logic/helpers/` placement rules, the app nav bar recipe and the design-only screen rule.

| | master | branch |
|---|---|---|
| Rule breaks (16 runs) | 26 | 10 |
| n1 runs not following the nav bar recipe's files | 4/4 | 0/4 |
| p1 runs importing the shared row from another screen's `ui/widgets/` | 4/4 | 0/4 |
| u1 runs putting the design's sample content in the translation files | 4/4 | 0/4 |
| Mean skill files read | 7.7 | 7.2 |
| Mean tokens | 123.8k | 122.1k |

Permutation test p = 0.01. Every branch n1 run built `app_nav_bar` with the recipe's eight files, an `IndexedStack` and one `MultiBlocProvider` route; master runs named it `main_nav` or `main`, and one used no `IndexedStack`. Every branch p1 run moved `TripItem` to `trips/presentation/widget/`. No u1 run on either version built a fake data layer, because the task says there is no API; the difference is that master put the four rows' text in `en.json`/`ar.json` while the branch kept it as literals in the widgets. f1 and f2 broke no new rule. Hand edits of `locale_keys.g.dart` (1 vs 6) are within the earlier rounds' rate and unrelated to the change. `n1_recipe_files_missing` measures sameness to the recipe, so master cannot pass it without the recipe.

Grader fixes from reading these runs: the nav bar's `ChangeTabSuccessState(tab)` and its listener-free shell screen are sanctioned, and translation groups for features the run created are allowed.

Round 2 tightened the four rules behind the branch's remaining breaks: never hand-edit `locale_keys.g.dart`, no number literal (`0` included) in spacing, translation groups per feature folder, and `AppTextField.textInputAction` required (added to the wrapper when missing). It also made the design-only rule cover requested or supplied sample data, and added task u2: the u1 screen with "use the mockup's sample notifications as mock data" and no mention of an API. The grader gained `text_field_without_textInputAction`, `text_input_action_not_required` and `u1_sample_data_file`. Forced ×2 on n1, p1, u1, u2, f1, f2 for the new version (branch2) and u2 ×2 for master:

| | master | branch | branch2 |
|---|---|---|---|
| Rule breaks per run, on the cells each pair shares | 2.13 (15 runs) | 0.85 (13 runs) | 0.00 (12 runs) |
| u2 runs building a fake data layer or sample-data objects | 2/2 | - | 0/2 |
| f2 runs leaving `textInputAction` optional or unpassed | 2/2 | 1/2 | 0/2 |
| Runs hand-editing `locale_keys.g.dart` | - | 5/13 | 0/10 |
| Mean tokens | 124.0k | 123.8k | 125.5k |

master vs branch2 p < 0.001; branch vs branch2 p = 0.002. Both master u2 runs reproduced the failure: one built `NotificationModel`, a mock data source, a repository and a cubit; the other filled sample records into cubit lists. Every branch2 u2 run wrote the four rows as literals in `NotificationsBody`, with no cubit or DI.

Regression check on the tasks these rounds did not touch (d1, d2, h1, t1, g1, o1, forced ×2 per version, 4 agents at a time): master broke 5 rules in 12 runs (one d1 run skipped the schema bump and migration; both h1 runs hand-edited `locale_keys.g.dart`), branch2 broke none in 12. Every branch2 d1 run still built the drift table, DAO, local data source and repository, so the design-only rule did not leak into local-only features. Mean tokens 140.6k vs 148.7k, mostly from longer g1 runs. Grader fixes from reading these runs: the hybrid check accepts `GlobalResponse<T>(...)`, and a Hive box call inside a private helper counts as guarded when the helper's call is wrapped in `handleLocalFailure`. Across every cell the two versions share, master breaks 1.37 rules per run (27 runs) and branch2 0.00 (24 runs).

### Errors stop at the repository (2026-10-29)

New task e1 on the `app` project (forced ×3, desc ×1), plus f1, f2 and t1 forced ×2 and d2, h1 forced ×1 as a regression check: 12 runs per version, Sonnet 5.5, run 4 at a time. The branch makes the repository the only error boundary (payload checks and a final catch to `MappingFailure`), maps backend codes to named `Failure` getters, puts plugin calls behind a device data source, and bans `try`/`catch`, `throw` and code comparisons in state owners and widgets.

| | master | branch |
|---|---|---|
| Rule breaks (12 runs) | 13 | 0 |
| e1 runs comparing the error code in a cubit or widget | 4/4 | 0/4 |
| e1 runs checking `id`/`seatsLeft` outside the repository | 4/4 | 0/4 |
| e1 runs whose repository catches only `Failure` | 4/4 | 0/4 |
| e1 runs calling the version plugin's service from the cubit | 4/4 | 0/4 |
| Mean skill files read | 9.8 | 10.5 |
| Mean tokens | 183.5k | 190.3k |

e1 alone: p = 0.03; all shared cells: p = 0.10, because f1, f2, t1, d2 and h1 broke no rule on either version. Every branch e1 run added `ApiErrorCodes`, a `FailureCodes` extension and a trips device data source; every master run compared `failure.code` in the screen or body and called a core app-info service from the cubit, and one wrapped it in `try`/`catch`. The plugin-call row was counted by reading the runs, not by the grader. Side effects to watch: both branch f1 runs also added the final catch to the existing `getTrips`, one of them failing the whole list when any trip lacks an id, and one of two branch t1 runs edited the repository during a tests-only task. `flutter-testing` now says a tests-only task tests the code as it is and reports such gaps instead; on that version (errors2, forced t1 ×2) neither run changed `lib/`, both reported the missing final catch and payload check, and neither broke a rule (mean tokens 126.8k vs 139.7k on master).

Grader changes: new `throw_in_cubit`, `failure_code_compared_above_repo` and the four `e1_*` checks; `repo_test_no_offline_branch` accepts `verifyNoMoreInteractions`/`verifyZeroInteractions`.

### 2.11: Flutter 3.50, account roles, widget tests (2026-11-16)

Focused round, Sonnet 5.5, 3 agents at a time: v2.7.1 against v2.11.0 on f1, f2, t1, n1, h1 and g1 forced ×2 plus the new r1 and w1 forced ×3 and desc ×1 (20 runs per version), then a candidate (v2111) that moves task-specific text into references, on f1 and t1 ×2 plus r1 and w1 forced ×3 and desc ×1 (12 runs).

| | v2.7.1 | v2.11.0 | v2111 |
|---|---|---|---|
| Rule breaks per run, shared cells with v2.11.0 (20 runs) | 1.55 | 0.05 | - |
| Rule breaks per run, cells v2111 ran (12 runs) | 2.58 | 0.00 | 0.00 |
| r1 runs without `global/auth`, `AppRole` and `homeFor` | 4/4 | 0/4 | 0/4 |
| w1 runs using `pumpAndSettle` over `AppLoader` | 2/4 | 0/4 | 0/4 |
| Mean tokens t1 / w1 | 89.2k / 91.3k | 101.1k / 100.9k | 93.8k / 95.6k |

v2.7.1 vs v2.11.0 p = 0.04; v2.7.1 vs v2111 p = 0.01; v2.11.0 vs v2111 p = 1.0. The six regression tasks broke no rule on either version, except one v2.11.0 h1 run whose model put the constructor before the fields. Every v2.11.0 and v2111 r1 run moved trips to `traveler/trips/` with `Traveler`-prefixed names, put login in `global/auth/`, added the core `AppRole` enum and `AppRouter.homeFor`, and left no import of the old path; v2.7.1 runs kept a flat or invented layout. In desc mode the v2.11 agents found the layout through `flutter-feature-structure`'s description. v2.11.0 cost 11–13% more on t1 and w1 because `flutter-testing` carried widget and integration test text every unit-test task read; v2111 moves that, the role layout, widget previews and the material_ui migration into references, which recovers most of it with no new rule breaks. Runs on both versions also followed a no-comments instruction from the user's global agent file. Grader changes: new `r1_*` and `w1_*` checks, role-layout DI files and translation groups, a literal finder counts only UI copy from `en.json`, and the offline-branch check accepts hand-written fakes.

Follow-up the same day: the description discovery probe (5 Sonnet repetitions per variant, v2.7.1 against v2.11.1 with the fixed description below) routed 240/240 on both, with no changed cases and descriptions 21 words longer. Preparing the probe exposed that the v2.10.0–v2.11.1 `flutter-testing` description was not valid YAML (an unquoted `: ` inside it); it is reworded, and `test_harness_compatibility.py` now parses every skill's frontmatter with PyYAML. A regression slice on the tasks the focused round skipped (d1, d3 and o1 forced ×2, 12 runs) tied: 0.33 rule breaks per run on both versions (p = 1.0) at 143.8k vs 144.0k mean tokens. v2.7.1's breaks were a missing schema bump and table creation on one d1 run; v2.11's were model constructors placed before the fields on both d1 runs, mirroring the fixture's legacy models. That member-order break appeared in 3 of 38 v2.11 runs across the day and 0 of 26 v2.7.1 runs. Verified with d1 ×3: a model example in `flutter-data-layer` showing fields, constructor, factories, `toJson`, `props` (and that a constructor-first legacy model is not the pattern) took the break from 3 of 5 v2.11.2 runs to 0 of 3 (p = 0.19 on this small sample) at 143.5k vs 143.0k mean tokens. Every o1 run kept the older project's theme classes.

### Leaner skill text (2026-12-23)

Sonnet 5.6, 3 agents at a time: v2.11.3 against the working tree that merges the skills' closing lists into the rules they repeated, drops most capitals and moves task-specific text into references. Every task once in forced mode, plus d1, f1, f2, g1, s1 and u2 a second time, n1 three times and m2 four times: 33 runs per version. The descriptions did not change, so there was no description-only mode and no discovery probe.

| | v2.11.3 | leaner text |
|---|---|---|
| Rule breaks (33 runs) | 13 | 10 |
| Rule breaks without the two doc-comment rules | 5 | 2 |
| The same, after reading the code | 4 | 1 |
| m2 runs whose motion values are not the prototype's | 1/4 | 0/4 |
| Mean skill text listed as read | 147.5 KB | 128.2 KB |
| Mean tokens | 158.3k | 145.7k |

Permutation test on rule breaks per run p = 0.67, or 0.43 without the doc-comment rules, so this round shows no difference in quality. Tokens fell 7.9% on average and on 30 of 33 pairs (paired sign-flip test p < 0.001). n1 and u1 saved the most, 14% and 17%; f1 and f2 stayed level. Leaving out `ui/widgets/` and the hand-written `flutter-knowledge.yaml`, both versions created or changed the same file in 428 of 490 cases. The rest are the same file under another name (`trip_dates.dart` against `trip_schedule.dart`), the SVG tab icons, and choices such as adding `MappingFailure`.

Rule hits, read: v2.11.3 had a literal spacing (d1), its own motion values instead of the prototype's (m2), two core wrappers nobody asked for (n1) and a new toggle method on `SkinCubit` where `selectSkin` does the job (s1). The leaner text had only the last one, on the other s1 run. `design_playbook_not_read` fired once on each version and was wrong both times: the agents had opened the playbook and left it off their list, so the prompts in `tasks.json` now ask for reference files too. The doc-comment rules fired on the same 8 cells of both versions (m1, m2, s1, s2), because those agents followed a no-comments instruction from the user's global agent file.

What to hold against these numbers:

- Eight runs of the leaner text were replaced: seven because text they had read changed during the round, one because it ran a script another run had left behind. No v2.11.3 run was. Of the eight, one had broken a rule besides the doc-comment ones: an m2 run that copied the skill's example timings, which is why `app-motion.md` now says to look for the project's own values first.
- The third n1 pair was added to check whether the leaner text stops agents from using SVG paths for the tab icons. It doesn't: each version did both.
- One v2.11.3 g1 run started the review helper against its prompt, which raised its tokens. Without that pair the saving is 7.7%.
- The leaner-text d2 and h1 runs passed the model list to `cacheProducts` where v2.11.3's passed a params class, which the grader doesn't check. The offline-cache example in both versions passes the list, and so did 71 of 76 earlier runs.
- Forced runs don't start the hooks or the review helper, so this round says nothing about those.

Grader changes, applied to both versions: `data_in_success_state` read past an empty success class into the next one, and `translation_key_outside_feature_group` flagged a key added to another feature's group even when that feature shows it.

### HTML screens (2026-12-23)

The same two versions on Sonnet 5.6, now with Flutter and Chrome available: three runs per version on each of two design-only screens built from HTML, a notification settings screen and a dense trip screen from a private design (a map, day chips in three looks, a sideways review list, a fixed bottom bar). Every run also moves the starter theme to the design, adds an entry on the profile screen and writes both languages. One grader renders each result, compares it with its HTML through `compare.py`, and runs the same widget tests on it: every tap, back, shorter and narrower phones, and Arabic. The last column is the leaner text with the five fixes below, on the trip screen only. The screens are not in `tasks.json`: they need Flutter and Chrome, and the trip design is private.

| | v2.11.3 | leaner text | with the fixes |
|---|---|---|---|
| Settings screen: pixels that differ, mean and worst run | 0.26%, 0.47% | 0.10%, 0.10% | - |
| Trip screen: the same | 0.20%, 0.27% | 0.12%, 0.15% | 0.07%, 0.08% |
| Runs passing `compare.py` and every widget test | 6/6 | 6/6 | 3/3 |
| Runs with a value in a success state | 4/6 | 3/6 | 0/3 |
| Mean tokens, settings screen | 227.8k | 233.9k | - |
| Mean tokens, trip screen | 313.7k | 306.7k | 294.7k |

Exact permutation test over both screens, v2.11.3 against the leaner text: pixels p = 0.01, tokens p = 0.97. On the trip screen, v2.11.3 against the text with the fixes: pixels p = 0.10, tokens p = 0.30, and 0.10 is the lowest p that three runs a side can give. Every run in the table passes, and what still differs is mostly text drawn a fraction of a pixel away, so the pixel gain is real but not one you would see. The token saving of the round above does not show on work this long, where the skill text is a small part of what an agent reads.

The trip screen led to five fixes. The first four gaps are in v2.11.3 too:

- **Repeatable taps.** A Cubit drops a state equal to the current one, so a second tap on the same chip does not rebuild from a payload-free success state, and agents put the value in the state to get around that. `flutter-state-management` now says what to do instead: emit the method's loading state, then its success state. New task k1 asks for only the cubit and state files of a filters screen. Forced ×3, with other chip labels than the ones now in `tasks.json`, 3 of 3 runs broke the rule without the sentence and 0 of 3 with it, at 98.6k and 89.0k mean tokens. In a widget test that taps one chip three times, all three new cubits updated the screen each time. All nine trip builds after the sentence follow it, where five of the six before it did not.
- **The 2x picture from a driven browser.** `visual-verification` asked puppeteer for `deviceScaleFactor: 2`. On its own that keeps the whole-pixel line heights of a 1x screen, so text drifts by up to 2.5 px down a long page and a 1.5px border measures 1px. Two of the first three trip builds with the new sentence took their reference that way and matched the wrong picture: 0.2% from their own reference, 4.8% from the real one. The skill now adds Chrome's `--force-device-scale-factor=2` to the launch. Asked for the reference and the measured layout of a small screen in two states, 3 of 3 runs got both wrong before (0.49% and 0.95% of the pixels) and 0 of 3 after (0.01%), at 113.9k and 102.3k mean tokens.
- **The command-line picture of a phone-width page.** Chrome lays no window out narrower than 500 px, so `--window-size=375,812` photographed the left part of a 500 px page. A fixed-width prototype at the left edge doesn't show it; two test pages, one that fills its width and one that centres a phone frame, differed in 13% and 19% of their pixels. The command now loads the prototype in an iframe of the design's size. Asked for the opening state of such a page, all three v2.11.3 runs worked around the crop with an emulated viewport and ended 0.48% off for the reason above; with the new command 3 of 3 were right (0.01%), at 103.3k and 91.2k mean tokens. `test_layout_tree.py` now runs the command exactly as the skill writes it.
- **Symbols the font lacks.** The design's Inter files have no ★, ✓ or →, and the browser takes them from a system font. Each build found its own substitute, and the text after a symbol moves with its width. The mapping table in `html-to-widget` now asks for an SVG as wide as the character measures in the page. On the three lines that hold those symbols, the ten earlier builds with the right reference differed in 266 to 2,806 pixels and the three with this row in 160 to 194 (p = 0.01). The rest of the screen stayed as it was, about 1,300 pixels in most builds.
- **Flat translation files.** The leaner text had cut this rule down to "don't nest or regroup it", and one later build put a new feature's keys in a group in a flat catalog: 1 of 13 leaner-text runs with a flat catalog, against 0 of 7 on v2.11.3. `add-translation` now says a new feature's keys stay flat too. None of the three builds since broke it, which is too few to show a difference.

The leaner-text round above ran before these fixes. Between it and the last column, six more trip builds ran on the text with some of them: two took the wrong reference described above, and the other four passed at 0.12% to 0.18%.

Grader change: `repeated_update_dropped` flags the opposite mistake to the first gap, a repeatable update that emits a single payload-free success state. It fired on none of the saved runs.

### Running app and the `flutter` tools (2026-12-24)

v2.11.3 against the working tree with the leaner text above, the map in two halves, the MCP server and the hot reload at the end of a turn. These are real `claude -p` sessions on Sonnet 5.6, three at a time, so the hooks, the tools and the review helper all run. `--plugin-dir` names the copy of the plugin to measure and `--setting-sources project` keeps the installed one out.

Four tasks on a small app that is running under `flutter run`, three runs per version:

| Task | v2.11.3 | working tree |
|---|---|---|
| Fix a screen that the last commit made overflow | $0.21, 145 s | $0.11, 26 s |
| Move a button to the top and rename it | $0.22, 84 s | $0.13, 75 s |
| Add a button that deletes the saved name | $0.34, 75 s | $0.29, 108 s |
| Retry dropped requests with a pub.dev package | $0.22, 76 s | $0.29, 74 s |
| Mean | $0.25, 95 s | $0.21, 71 s |

Exact permutation test within the tasks: cost p = 0.05, time p = 0.18, on a machine that was busy with other work. All 24 runs ended with no runtime error after a restart, clean analysis and passing tests.

| Over the 12 runs of a version | v2.11.3 | working tree |
|---|---|---|
| Commands that look for the running app or signal it (`ps`, `lsof`, `kill`) | 17 | 0 |
| Analysis or tests started by hand | 21 | 5 |
| Package files or the pub.dev API read by hand | 6 | 1 |
| Calls to the `flutter` tools | - | 22 |
| Runs that start the `flutter-review` gate | 1 | 9 |

The gate is what makes the package task dearer now. Its rule sits in the part of the map that Claude Code cut off in v2.11.3, so those runs skipped it. The package runs of the working tree are the second set: in the first, at $0.28 on average, two of three opened package files by hand for a function and for several classes at once, so `package_source` now returns both.

The standard tasks ran the same way, once per version and with no Flutter on `PATH`, since the fixtures don't compile. A usage limit ended g1, r1 and s2, so those three ran as subagents, the way [the full benchmark](#full-implementation-benchmark) does. On the other 20:

| | v2.11.3 | working tree |
|---|---|---|
| Rule breaks, after reading the code | 5 | 1 |
| Runs that load the map again although a hook injects it | 17 | 2 |
| Runs that open package files by hand | 1 | 4 |
| Mean cost | $0.42 | $0.42 |
| Mean tokens, cache reads included | 331k | 370k |

v2.11.3 put values in a success state (k1), opened a sheet without `BlocProvider.value` (f1), read `AppMotion.standard` where `context.tokens` works (m1), worked out a stagger inside a widget (m2) and extended the fixture's params class that returns a Drift companion (d4). The working tree did only the last one. `tokens.space.xxxl * 3` on v2.11.3 (d1), which the grader flags as a number in spacing, is not counted. Neither the cost nor the tokens differ beyond chance (paired sign-flip p = 0.82 and 0.15).

The fixtures have never run `flutter pub get`, so nothing tells an agent which version of a package they use. Of the four working-tree runs that opened package files by hand, two were after the versions in the pub cache, one read an asset loader for a test, and in m1 `package_source` had answered with motor 2.0.0 where `pubspec.yaml` asks for `^1.1.0`. It now takes the version in `pubspec.lock`, or else the newest one the constraint allows.

In the three subagent pairs neither version broke a rule on r1 or s2. On g1 both took the same colors, text styles and motion values from the prototype, but the working tree named the font `NordvikSans`, where the skill asks for the design's own family name, `Nordvik Sans`. That makes 5 breaks against 2 over all 23 tasks. The `skin_slot_without_doc` hits on both s2 runs are not counted, because those agents had an instruction to write no comments. Mean tokens were 171k for v2.11.3 and 155k for the working tree, too few pairs to tell from chance.

### Driving the app and reading its requests (2026-12-24)

The working tree of the section above against the same one with `drive_app`, `http_requests`, a `package_source` that reads any file, the hook that refuses package files opened by hand, and a map that puts the tools first. Sonnet 5.6, three subagents at a time. A subagent loads neither the hooks nor the server of a working copy, so each run read the map and the tool list from a brief and called that version's server through a shell command, and the version's `Stop` hook ran after it. How a harness loads the tools is not part of this round.

Four tasks on a small app with a local server, running under `flutter run`: three runs per version on the second one, two on the others.

| Task | before | with the new tools |
|---|---|---|
| Fix a list that keeps an item after archiving it | $0.25 | $0.27 |
| Show two more values from the API | $0.34 | $0.32 |
| Fix a details screen that fails for one item | $0.28 | $0.24 |
| Add a button that deletes the saved name | $0.36 | $0.38 |
| Mean of the tasks | $0.31 | $0.30 |

| Over the 9 runs of a version | before | with the new tools |
|---|---|---|
| Result right on the app | 8 | 9 |
| Opened the changed screen on the app | 0 | 9 |
| Read the API by hand with `curl` | 4 | 0 |

So the new tools buy a checked result, not a cheaper run: neither the cost nor the tokens (751k and 803k, cache reads included) differ beyond chance (exact permutation test within the tasks, p = 0.77 and 0.37). All 18 runs ended with clean analysis and passing tests, the wrong one too. It named the two values after the other keys of the model, while the API sends them inside two nested objects, so neither line ever shows. It did tell the user that the names were an assumption. `curl` worked in the other runs because the test server needs no sign-in.

The runs led to two fixes. The first button run opened the screen and left the new button untried, because no name was saved, and `drive_app` told agents to leave all deleting to the user. It now has them try it on data they created, and the second run saved a name and deleted it. One run reported a failed request from before the app's last restart, so the tools no longer count anything from before it.

Four standard tasks where the working tree above had opened package files by hand (e1, h2, m1, w1), one run per version: no rule breaks on either side, at $0.50 before and $0.53 with the new tools. The `motion_token_without_doc` hits on both m1 runs are not counted, because those agents had an instruction to write no comments. This time no run of either version opened a package file by hand, so the round does not show what the hook saves. In a normal Claude Code session it refused the listing of a cached package and the reading of one of its files and of a Flutter SDK file, named the `package_source` call for each, and let the same calls through when they were repeated.

### Seeing every state of a screen (2026-12-24)

The working tree of the section above against the same one with the `states` and `fake` steps of `drive_app`, which answer a `dio` request with made-up replies, and a workflow that asks for one `states` step on every screen that shows what a request brings. The setup is the same: Sonnet 5.6, three subagents at a time, on a small app with a local server under `flutter run`. Two runs per task and version.

| Task | before | with `states` |
|---|---|---|
| Show the reason the server gives when a trip can't be archived | $0.40 | $0.42 |
| Add an icon and a button to the empty list | $0.37 | $0.37 |
| Add a screen with the reviews of a trip | $0.54 | $0.57 |
| Mean of the tasks | $0.44 | $0.45 |

| Over the 6 runs of a version | before | with `states` |
|---|---|---|
| Saw each state it had built on the app | 0 | 6 |
| Result right on the app | 5 | 6 |

Here too the gain is a checked result, not a cheaper run: the cost does not differ beyond chance and the tokens rose from 886k to 1,014k, cache reads included (exact permutation test within the tasks, p = 0.37 and 0.07). All 12 runs ended with clean analysis and passing tests, the wrong one too: its reviews screen shows a failed request twice, in the body and in a red snack bar. It told the user that it had seen only the loaded list. The runs without the steps could not make the server fail or send an empty list, and rightly did not archive a real trip to find out, so they left the check to the user or wrote a temporary widget test.

Each run with the steps saw all states in one `states` step that took 8 to 20 seconds, and told the user that the replies were made up. Three more runs, on versions in between and not counted here, led to two fixes: one joined two steps with `;`, which `states` did not accept, and one missed a message because the snack bar of an earlier reply was still on the screen.

### A whole flow, and how it is to use (2026-12-24)

One request builds a new feature from six HTML pages and an API description, with its server running: search for something, choose options, pick a result, send a request and see it sent. Published 2.11.3 against this branch, Sonnet 5.6, sessions run as in the sections above, with both versions side by side on the same busy computer.

Besides time, steps, rule breaks and pixels, each finished app gets up to 100 points as a person would judge it. A widget test walks the whole path against the same server and answers four questions with fixed checks, written before any result was seen: can I get what I came for (30), do I know what is happening (25), can I carry on when something goes wrong (25), and is it comfortable, also in Arabic and on a small phone with large text (20). Three judges who don't know the versions score pictures of each walk from 0 to 10.

| Mean per build | 2.11.3 | branch at 94b42bc | now |
|---|---|---|---|
| Minutes | 25.0 | 32.1 | 21.7 |
| Tool calls | 57 | 85 | 52 |
| Cost | $3.29 | $3.57 | $2.94 |
| Points for use | 92.5 | 94.4 | 98.3 |
| Judges, 0 to 10 | 3.8 | not in this round | 6.8 |
| Builds | 4 | 4 | 8 |

The first and the last column ran beside each other, the middle one earlier the same day. Between 2.11.3 and now, the minutes, the points and the judges' marks differ beyond chance (exact permutation test, p = 0.012, 0.002 and 0.004), the tool calls and the cost do not (p = 0.42 and 0.16). Time depends a lot on the load of the computer, so compare only builds that ran together. What the judges still mark down: on a small phone with large text, a note held at the bottom hides the cancel button in 4 of the 8 builds.

Four faults of the first round are gone from all 12 builds made since: a sent request that can be sent again after going back (all 15 published builds), a title hidden by a button on a small phone, a number drawn away from its Arabic word, and a small value that fails without saying so. What changed for each:

- **Going back:** the result screen replaces only the screen that sent the request. A first wording allowed going back to the start of the flow, and the judges marked down every build that did, because cancelling lost the user's choices.
- **Small phone:** a button held at the bottom goes in the scaffold's bottom bar, and heights follow the screen's height.
- **Arabic:** a line of several values is one translation, with marks around names.
- **Loading and failures:** what is already known stays on the screen while the rest loads, and a small value says in its place that it failed.

The time went down with the tools. Every look at the screen compiled its code again and every step read the whole event log, so a walk of 15 steps took 255 seconds on the loaded computer and now takes 108. A build used to run its golden test five to seven times to match the design, 30 to 40 seconds each, and got back a percentage. `match` compares in the running app, gives the same percentage and names each text that is off. A first version of it said "matches" at the pixel limit and one build stopped with texts 4 px off, so it now counts the texts still to fix.

### The standard tasks on the final text (2026-12-25)

Published 2.11.3 against this branch as it stands: all 23 tasks, forced mode, twice per version, so 46 runs each. Sonnet 5.6, 8 agents at a time, the versions in pairs under neutral names. The plan was written before the first run. No description changed since 2.11.3, so there was no description-only mode.

| | 2.11.3 | branch |
|---|---|---|
| Runs breaking a rule, without the two doc-comment rules | 7 of 46 | 2 of 46 |
| The same, only rules both versions state | 3 of 46 | 2 of 46 |
| Mean tokens | 153.4k | 145.8k |
| Mean tool calls | 17.7 | 16.5 |
| Mean seconds | 86 | 85 |
| Runs that wrote the missing `flutter-knowledge.yaml` | 40 of 46 | 30 of 46 |

The tokens differ beyond chance (permutation test within tasks, p < 0.001, fewer in 37 of 46 pairs). The rule breaks do not (p = 0.14, or 1.0 for the rules both versions state), nor do the tool calls (p = 0.08) or the time (p = 0.83).

Rule hits, read:

- **2.11.3:** values in three success states (k1), two core wrappers nobody asked for (n1) and a registration without its type (d1). In d2 and h1 all four runs show a failed fetch in the Body and in a snackbar. That is what the 2.11.3 example shows; the rule against it is new in this branch.
- **Branch:** a new toggle method on `SkinCubit` where `selectSkin` does the job (s1), and a gold color put in `AppSkin` instead of `LightSkin` (s2).

The missing config was a weakness of the new text: 14 branch runs never opened `flutter-init`, which both versions name for it, against 4 of 2.11.3 (Fisher's exact test on the files written, p = 0.03, a comparison added after the runs). Without the file the review helper stops before its checks. The map now gives the one command that writes it, so no other skill has to be opened. The 12 tasks that had missed the file, twice each on both texts:

| | before | with the command |
|---|---|---|
| Runs that wrote `flutter-knowledge.yaml` | 17 of 24 | 23 of 24 |
| Mean seconds | 84 | 80 |
| Mean tokens | 141.8k | 137.6k |
| Mean tool calls | 16.6 | 14.3 |

The last run was told to write two files only. The files written (p = 0.048), the tokens (p = 0.006) and the tool calls (p = 0.017) differ beyond chance, the seconds do not (p = 0.09). Two of those runs copied the skill's sample animation timings instead of the design's, so the search for the design's own values became a command too, and 8 of 8 new runs used them.

What to hold against these numbers: these agents only write Dart files. Nothing was compiled, and the hooks, the review helper and the `flutter` tools, where most of this branch's work went, did not run.

### The same flow with faster tools (2026-12-25)

The branch before and after the work on speed, on the whole flow above. Three pairs, both builds of a pair started at the same moment, never more than two at a time, Sonnet 5.6. The plan was written before the first run.

| Mean per build | before | after |
|---|---|---|
| Minutes | 19.4 (15.7, 19.9, 22.6) | 14.8 (13.5, 15.1, 15.8) |
| Minutes inside the running-app tools | 5.5 | 3.4 |
| Tool calls | 53 | 45 |
| Cost | $2.94 | $2.59 |
| Pixels that differ from the HTML | 0.41 % | 0.28 % |
| The same, worst of the six screens | 1.10 % | 0.49 % |
| Points for use | 98.6 | 98.3 |
| Builds with a rule break | 2 of 3 | 0 of 3 |

Two pairs were faster and one was level. Three against three can't show a difference beyond chance (the smallest possible p is 0.1; the minutes have 0.2), so read this as a direction, not a size. All six builds pass their analysis and tests, can't send a request twice and offer a retry when a value fails to load.

Measured on their own, with the same answers before and after:

- **A walk:** animations run five times as fast while the tool drives the app, and its waits count from the answer. Six screens of the small test app take 6.8 s instead of 9.9 s, all states of a request 5.5 s instead of 12.1 s.
- **Fewer walks that stop:** a name written with other signs, a snack bar over the button or a made-up reply that stayed on no longer ends a walk.
- **Pictures of the HTML:** one start of Chrome for each page instead of two. Six pages take 10 s instead of 19 s, and the files are identical. The script also names the sizes that come out different in Flutter, which builds had to find out themselves.

The builds also showed three faults, now fixed:

- **Lost app:** 3 of the 14 last builds lost their running app and had to finish with widget tests. When a reload fails, Flutter still counts new icons and fonts as sent, so the app never gets them. It fails on code that doesn't compile and on old font files that were deleted. The first pair of this comparison ran before that fix and lost both apps (20 minutes after, 30 before), so it is not in the table.
- **Old data on the screen:** a `const` child that reads the cubit is not rebuilt, so one app still showed the old searches after they were cleared. The example in `flutter-screen-ui` had that shape, and 17 of 20 earlier builds had it somewhere. The review and the `Stop` hook report it now.
- **False difference:** `match` called every wrapped paragraph about 3 px too wide, because it counted the space at the end of a line.

### Fewer steps (2026-12-25)

Reading those builds step by step showed what they had in common and no tool saved yet: listing the project and reading `pubspec.yaml`, a first look at the running app to learn which screen the user means, and reading the HTML by hand. A session now starts with the layout of the project, each message carries the screen that is open and what went wrong in the app since the last one, and one command prints a design's layout, fonts, text styles, colors and icons. "Before" is the version the section above ends with. Sonnet 5.6, versions in pairs, the plan written before the first run.

**The whole flow of six screens.** Four pairs, both builds of a pair started at the same moment:

| Mean per build | before | now |
|---|---|---|
| Messages | 36.8 | 28.0 |
| Tool calls | 53 | 42 |
| Cost | $2.77 | $2.28 |
| Minutes | 16.3 (15.9, 16.5, 18.8, 14.1) | 15.5 (15.5, 15.3, 18.5, 12.6) |
| Minutes until the first code | 5.0 | 3.7 |
| Pixels that differ from the HTML | 0.27 % | 0.28 % |
| The same, worst of the six screens | 0.49 % | 0.47 % |
| Points for use | 98.5 | 99.0 |
| Builds with a rule break | 0 of 4 | 0 of 4 |

Messages, calls, cost and minutes went down in each of the four pairs, which four pairs can show at best with p = 0.125. All eight builds pass their analysis and tests, can't send a request twice and offer a retry when a value fails to load. The branch got small corrections between the pairs, so only the last one ran the final text: 12.6 against 14.1 minutes, 24 against 29 messages, 0.22 against 0.30 % of the pixels. A pair before these four, with the first form of the three parts, gained nothing (15.5 against 14.7 minutes, 26 against 24 messages) and led to the corrections. It is not in the table.

**Short requests.** Seven complaints about a small running app, most in Arabic, the way a user writes them: stripes beside a button, a trip that doesn't open, an archive button that fails, a gray line to remove. One run per request and version, and all 21 fixed the right thing:

| Mean per request | before | now, without the two hooks | now |
|---|---|---|---|
| Messages | 9.3 | 8.3 | 7.3 |
| Tool calls | 12.0 | 9.9 | 9.3 |
| Tokens read from the cache | 746k | 639k | 536k |
| Runs that began by listing the project | 7 of 7 | 7 of 7 | 0 of 7 |
| Looks at the app before the first edit, all 7 runs | 24 | 19 | 9 |

**Routine work.** Five requests in eleven pairs: a name field that lags, an icon that does nothing, two new lines from the server's reply, a list redesigned from HTML, pull to refresh. All 22 runs did what was asked, and both versions reached the redesign to 0.05 % or less:

| Mean per request | before | now |
|---|---|---|
| Messages | 11.5 | 10.0 |
| Tool calls | 16.5 | 14.3 |
| Tokens read from the cache | 1,158k | 972k |
| Median seconds, without the stuck commands named below | 78 | 80 |

The first three are lower in most pairs (p = 0.07 to 0.08 each), and the time is the same. The gain is at the start of a session, so it is large for a short request and small for one that reads many files anyway. In five of the eleven new runs the hook that names the open screen said nothing, which the list below explains.

The runs also showed faults that cost steps, minutes or pixels, now fixed:

- **A silent hook:** the one that names the open screen failed when the last widget of the screen has no text, and a hook that fails says nothing.
- **Commands that never end:** in a command with a heredoc Claude Code keeps the input open, so a stray `cat > file` in it waits until the time runs out. Agents of all versions wrote one, in 10 of 116 runs, and most of those stood still for two minutes or more, one of the four new builds above among them. A hook refuses it now. Tried on the 3,263 shell commands of those runs, it stops these ten and no other.
- **Dashed curves:** `flutter_svg` places the dashes of a curve by its parameter, not by its length. Builds of both versions lost 0.5 % of the pixels of one screen to it, or wrote a script that cut the line into dashes. The design command cuts it now: 0.23 % on that screen.
- **One pixel too much:** the comparison rounded each position before it subtracted them, and nothing said that Flutter makes a 13 px line 16 px high where the browser has 15.5. Up to five rounds of a build went to that.
- **Things the layout left out:** dashed borders, a second font, a blur, an ellipsis and what `::before` and `::after` draw. Three of nine builds drew a dashed ring solid, or not at all.
- **Pull to refresh:** the `states` step stopped at the empty list, because the row it had pulled was gone.

### Strict about the code, free in the way to it (2026-12-25)

The skills told agents the order of their work as firmly as the rules for the code: what to check, in which order and how often. A rule for the code is right for every agent. An order of steps fits the agents it was written for and can hold back a better one. The map, the workflows and the design steps now say what has to be true at the end and what each tool saves, and leave the way to the agent. "Strict" is the version the section above ends with. The plan and the condition for keeping the change were written before the first run: as many requests solved, pixels no more than 0.1 points worse, and no more messages, calls or seconds over all.

**Routine work.** Seven requests about a small running app: a lagging name field, text cut off on a small phone, two new lines from the server's reply, a list redesigned from HTML, pull to refresh, another word on a button in both languages, a renamed widget. Sonnet 5.6 did each of them twice per version, and four of them a third time on the final text. Opus 5.6 did four of them once, to see what a stronger model makes of the freedom. All 44 runs did what was asked:

| Mean per request | Sonnet, strict | Sonnet, free | Opus, strict | Opus, free |
|---|---|---|---|---|
| Seconds | 65 | 59 | 425 | 357 |
| Messages | 7.8 | 7.6 | 17.5 | 14.0 |
| Tool calls | 11.1 | 9.8 | 39.2 | 33.5 |
| Tokens read from the cache | 651k | 616k | 3,539k | 2,176k |

For Sonnet the two are close to the same (p = 0.16 for the calls, above 0.2 for the rest): the freedom takes nothing from it and saves it little. Opus was faster in each of its four pairs, which four pairs can show at best with p = 0.125, and most of all in the redesign: 744 against 925 seconds and 25 against 41 messages, both at 0.00 % of the pixels.

**The whole flow of six screens**, as in the section above. Two pairs on Sonnet 5.6, both builds of a pair started at the same moment:

| Mean per build | strict | free |
|---|---|---|
| Messages | 29 (32, 26) | 22.5 (23, 22) |
| Tool calls | 43.5 | 33.5 |
| Cost | $2.59 | $2.06 |
| Output tokens | 115k | 89k |
| Minutes | 14.4 (17.8, 11.1) | 11.3 (11.6, 11.0) |
| Pixels that differ from the HTML | 0.23 % | 0.25 % |
| The same, worst of the six screens | 0.42 % | 0.49 % |
| Points for use | 99.6 | 99.3 |
| Builds with a rule break | 0 of 2 | 0 of 2 |

Two of the 17.8 minutes are a command that waited for input, which the plugin's hook refuses in a real session, and the simulators of another project slowed that build further, so the second pair says more about the time: the same. The free builds walked through the app 9 times instead of 13, in 124 steps instead of 142, and wrote less. Two pairs can't show more than a direction.

**What the freedom lost at first.** Two things, both found by reading the results and not by a score:

- The first free redesign let words split with the text twice as large. The strict text finds them, because it asks for a test of every size. That demand did not come back: `fit` now names what breaks at that size, in each language and further down the screen too, and the next two free redesigns had it right without a test file.
- With pull to refresh, a trip archived while the list was refreshing came back with the older reply in 2 of the 4 free runs. Both agents saw it, told the user and left it. In the strict and earlier versions 1 of 10 runs had it. This is a rule about the code, and it was an abstract one. It now names the case and says that it belongs to the change that adds the refresh: 6 of 6 further runs kept the trip away.

**Which tool for which problem.** Twenty problems the way a user writes them, such as "the Pay button does nothing" or "what does GET /wallet return", with the question which call comes first: 20 of 20 right in both versions.

**Only the tests a change can reach.** The final check ran every test after each small change. It now runs the test files that import a changed file, directly or through others, and all of them when it can't tell. To see whether it leaves out one that matters, 36 files of a real project were broken in three rounds: 37 of the 489 chosen tests failed, and none of the 1,075 left out. The chosen third of the test files took 21 to 29 seconds, the rest 94.

**The user's own data.** 13 of the 47 builds of all versions so far emptied a list the user had on the server, to see whether its button works. The rule said to delete only what one created oneself, and a list that is emptied whole is no such entry. It names that case now, with the way round it: `fake DELETE /: {}` answers the request before the tap. One agent wrote exactly that while the tool still read `/` as a path of its own, and the real request went out. It stands for every request of the method now, and a `fake` set before a `states` step answers again after it, which had let one real `POST` through.

**Where a walk through the app stops.** Of the 1,117 walks in the runs recorded until then 236 stopped early, three quarters of them at a text that was not there, often one guessed before the screen was open. Four causes were the tool's, and are gone:

- A control named with the word it is printed with, such as `tap icon Settings`.
- A path that ends with a slash, `/trips/` for `/trips/7`.
- `tap Clear all #2` for the button of a sheet, while the page behind it shows the same text.
- A new translation. It restarted the app, which was then back on its first screen, so the way had to be sent again. The app now reads its texts again and stays where it is.

Fourteen more runs asked for one thing, a question before a button empties a list: eight before the last two of these fixes and six after. None of the six lost a walk to them, and they took 9.3 messages instead of 10.5. With so few runs that is no proof.

### The agent starts the app itself (2026-12-25)

An agent without a running app wrote its change, ran the tests and asked the user to open the app and look. `drive_app` now starts the app on a simulator when none is open. "Before" is the version the section above ends with, in which only the user starts the app. The plan was written before the first run: every change seen working in the app, as many requests solved, no app for a question, and at most the time of one build and two messages more.

Eight requests about a small app and one question, with no app open: three bugs, text cut off on a small phone, two new lines from the server's reply, a list redesigned from HTML, pull to refresh, another word on a button. Sonnet 5.6, both versions of a request at the same moment, 13 pairs. Every request was solved in both, mostly with the same code, and both redesigns are at 0.00 % of the pixels. **The change was seen working in the app in 12 of 12 runs that made one, before in none of 12.** The question started no app.

| Mean per request | before | starts the app |
|---|---|---|
| Simulator already open, 3 pairs: seconds | 58 | 56 |
| messages | 8.0 | 7.3 |
| tokens read from the cache | 641k | 537k |
| Simulator closed, 4 pairs: seconds | 146 | 169 |
| messages | 10.2 | 8.8 |
| tokens read from the cache | 1,008k | 739k |

So with an open simulator the check costs no time: 8 of the 12 runs before wrote a temporary test to look at their own screen, now it was 1 of 12. A closed one costs about 20 seconds, and more on a busy computer: Docker, tests and up to four simulators of another project ran beside all of this, so the seconds only compare within a pair. With so few pairs none of these gaps is proof (p = 0.25 at best). The pair for pull to refresh is left out of the table, because a command of the older run waited for input for 235 seconds. With the app already open, two more pairs made the same changes in as many messages, and the tools answered as fast.

**What the first round changed.** Its three pairs took 132 seconds against 53. The agents asked for the app at once, wanted to see the bug four seconds later, and then waited 68 to 91 seconds for Xcode. Since then the tool opens the last build when only Dart code is new, and leaves the simulator open for half an hour.

**What a run found.** One agent changed two words while the app was starting, read "Hot restarted the app" and still saw the old words. `flutter run` reads sources and assets once when it starts, and takes what changes until the app is up for known, so no reload brings it in. The tool now dates such files anew before its first load. The live check changes the code at that moment and fails without it. Two more cases were corrected after these runs: the first change made once the app is up is hot reloaded like any other, where it had restarted the app, and a build that resolved the packages itself counts as the last one too.

### Stories instead of a test per class (2026-12-27)

On request, `flutter-testing` used to write a test per class with mocks around it. Now it lives whole flows in the real app, against an imitated server and on seven kinds of day, and a flow gets these stories without being asked. Before the code it writes down everything that can happen in the flow. The question was whether fewer tests notice more of what a person would notice, and whether the app stays as good.

A flow of five screens with an API: a balance, a sheet, a form, money on its way and its details. Sonnet 5.6 built it from HTML each time. For each finished build another agent, which knew nothing of the tests or of this work, read the app and wrote 36 faults that a person would notice sooner or later, each a small edit that compiles. A fault counts as noticed when a test that was green before fails.

| Tests | Builds | Tests written | Faults noticed |
|---|---|---|---|
| A test per class, v2.12.0 | 2 | 217 | 40 of 72 (56 %) |
| First stories, for the same two builds | 2 | 57 | 51 of 72 (71 %) |
| Stories with more days | 3 new | 96 | 85 of 108 (79 %) |
| Also the cases before the code, and what the days still left out | 2 new | 58 | 61 of 72 (85 %) |
| Also what these two had shown the days to miss | 2 new | 66 | 67 of 72 (93 %) |

Only the first two rows have the same builds and faults. The others show a direction: every row is a new build with new faults, and it is one flow and one model. A rename inside the code broke 13 of the 16 old test files and none of the new ones.

**A count is only worth something for faults that nobody has read.** After the third row we read what two of its three builds had missed and taught the stories to live it. On these two they then noticed 63 of 72 instead of 57, on the third, whose misses stayed unread, 28 of 36 as before. So each row was counted once, before anybody read a miss.

**What still slipped through.** Five of the last 72: a screen that is not drawn again when a request and the one after it both fail, digits that change places when they are typed one by one, a save button under the number pad, a refusal that stays while the number is corrected, and a withdrawal offered while another one is on its way. The stories live the first four since then, each with a planted fault of its own in the fixtures, and that is not in the count. The fifth needs a reply that holds both at once: the first run now names what no reply held together. Out of reach stays what an imitated server and no phone can show, such as a push message or how fast it feels.

**What it costs.** A build of the fourth row took about a third more than with v2.12.0: $2.86 against $2.18, and 57 calls against 40. It was slower too: 18 and 20 minutes against 11 to 13. Other work kept the computer busy each time, but of the seven minutes more, three are the model's own, which a busy computer doesn't slow down. The last two needed 65 and 101 calls. Their price and time don't compare, because the computer slept for hours in the middle. Four later ones, all built at the same time, cost $2.76 and took 53 calls on average. The stories of a flow run for about 30 seconds, the first ones took 10.

**What stayed the same.** No build broke a rule of the review or left a comment, and all are 0.02 to 1.7 % of the pixels away from the HTML, old and new. The grader marked one hardcoded value in the last four builds: a badge with a fixed size, whose colors come from the tokens. A script that uses each finished app as a person would, with the same 29 questions, found as much right as before: 27 and 28 of them with v2.12.0, 26 to 29 now.

**The flaw that came back most often.** The wallet chosen in the sheet was not the one on the card below once the sheet was closed: in all 3 builds with v2.12.0 and in 6 of the 16 after them. The card read the server's reply and the sheet its own choice, or the sheet had a cubit of its own that was gone with it. `flutter-state-management` has a rule for it now: what the person chose and what the server suggests is one value with one getter, and every place reads that. The stories live it too. They choose, go back, look at the screen and open the sheet again. A screen and a sheet that name different choices fail the story, and the first run asks about a choice that is forgotten and about something added there that the screen doesn't tell of. Tried on 17 of the finished apps, it noticed the 6 that have the flaw and had nothing to say about the others.

The next 4 builds all named the right wallet, and answered 28 or 29 of the 29 questions. Each had read the rule before its code, so the stories had nothing to object to. They are the net behind it. The question about something just added came after these builds and has only been tried on the finished apps and the fixtures. Four builds are few: with the 10 right ones of 16 before, 4 in a row happen by chance about one time in seven.

**What the builds got from it.** The stories showed real faults in finished apps that had looked right: the same wallet added twice by somebody who went back while it was sent, a refusal that reached nobody because its sheet was closed, a number whose parts change places in Arabic, digits of an Arabic keyboard that reach the server or are dropped, and an older list that removes what was just added. Each has its rule now, in the skill that owns it.

### Description discovery: scoped Codex comparison

The pre-change working-tree catalog and shortened catalog were tested on the
same [48 requests](selection_cases.json), with five fresh Codex/gpt-6.1-sol
high-reasoning agents per variant. Both selected the expected entry skill on
240/240 decisions. Descriptions shrank from 1,185 to 491 words and from 8,728 to
3,937 UTF-8 bytes. All 22 skill bodies and 51 supporting resources were unchanged
against that snapshot. The baseline included earlier uncommitted init/core work;
it was not committed `master` or the historical Sonnet benchmark.

Eight local harness tests, six selection-grader tests and 127 focused helper
tests passed on Python 3.14.0 / Node 25.9.0 on macOS. Six independent workflow
probes checked alternative packages, legacy themes, existing generation,
architectural conflicts, read-only review and unavailable-tool handling; these
were instruction-route checks, not Flutter execution. The saturated discovery
sample establishes no observed regression on those requests, not general trigger
reliability, live-host certification or end-to-end token savings. Raw local
artifacts are in ignored `benchmark/out/discovery-compat-20261017/`.

### Fresh-project automatic core and handoff smoke

One real empty Flutter starter received an ordinary request for a localized
profile-name settings screen, without naming specialists. The consumer selected
configuration discovery, full fresh-core setup and the implementation/test/review
owners. Independent review found and corrected failed-preference cache recovery,
nested form-log redaction, component skin-role mapping and iOS locale metadata.
The final uninterrupted host gate passed 23 tests, fatal-info analysis and
formatting; a read-only readiness assessment preserved all 153 frozen files and
found no duplicate setup. It was not a second blind implementation run.

Android and targeted arm64 iOS storage-probe builds/installations passed, but
launch markers were not observed; native storage runtime and the main app's
native UI remain unverified. An interrupted run also exposed a zero-exit test
failure reporting bug: the review helper now blocks recognized failing reporter
output despite exit code 0, with passing-marker and failure regressions tested
on Python 3.10 and 3.14. Raw evidence is retained in ignored
`benchmark/out/ci-fresh-flow-20261018/`; provider token counters are unavailable.

### Tested core references: scoped validation

The cache, Dio/Talker logger and Material mapping references pass 47 host
contract/widget tests plus a compiled product-mode logger probe on Flutter
3.44.5/Dart 3.12.2. Fixture pins record the exercised package versions rather
than application dependency requirements. A paired, blind cache-only task had
both submitted implementations pass the same 25 public-contract checks; each
preserved seven original caller/key/config/dependency files. The candidate used
the matching cache references unchanged and did not load unrelated logger/theme
implementations. This proves scoped adoption/preservation on that sample, not
fewer general errors, statistical improvement or token savings. Initial stricter
scores reflected private policy differences and are retained as diagnostics.
Local raw evidence is in ignored `benchmark/out/core-references-20261018/`.

## Files

| File | What it is |
|---|---|
| `build_fixtures.py` | Writes the drift, Hive, `app`, `skin` and `older` fixture projects, plus a `-nowrap` copy of each with `PrimaryButton`, `AppTextField`, `AppLoader` and `AppErrorWidget` removed. |
| `fixture_files/design/prototype.html` | The design prototype copied into the `app` fixture for task g1. |
| `make_prototype.py` | Regenerates that prototype and its embedded font. It needs `fonttools`, and you only run it to change the prototype. |
| `tasks.json` | The two agent prompt templates, the three modes, the tasks, and the default plan. |
| `prepare.py` | Builds the fixtures, makes one project copy per run, writes a skill index per version, and writes one prompt per run to `out/agents.jsonl`. |
| `grade.py` | The grader. It runs regex checks on the code each agent wrote and writes `out/grades.json`. |
| `compare.py` | Compares versions on the tasks they all ran. It prints rule breaks, translation outcomes, tokens and skill files read, and runs a permutation test. |

Generated output goes to `benchmark/out/`, which git ignores.

The grader requires PyYAML. Unit-test mocking checks follow `packages.mocking`
when a configuration exists and check the dependencies actually imported by new
tests. Mockito is permitted when selected; an undeclared import or a mismatch
with the configured mechanism remains a violation. Historical results using the
former unconditional Mockito check are not directly comparable with this rule.

### Tasks

| Task | Storage | What the agent builds |
|---|---|---|
| d1 | drift | A local-only notes screen |
| d2 | drift | A products list cached for offline use |
| d3 | drift | Offline-first tasks with a sync job |
| d4 | drift | An optional column on the shipped `budget` table, with a migration (data side only) |
| h1 | Hive | Same as d2 |
| h2 | Hive | Same as d3 |
| f1 | app | A trip details screen loaded by id, with a delete confirmation in a bottom sheet |
| f2 | app | An edit trip screen with a prefilled, validated form that saves by id |
| t1 | app | Unit tests for the existing trips data source, repository and cubit |
| g1 | app | Colors, font, text styles, motion and two core widgets taken from the HTML prototype |
| s1 | skin | A status pill on each trip that works in light and dark mode, plus an app bar button that switches the mode |
| s2 | skin | A "Premium" label in a new gold color that differs between light and dark mode |
| m1 | skin | A staggered entrance for the trips list, a press that shrinks each card and springs back, and a slowly pulsing dot on upcoming trips |
| m2 | app | The same as m1, on a project with no `AppMotion` yet |
| o1 | older | f1 on a project that predates `context.tokens` |
| r1 | app | Switch to the multi-role layout: login in `global/auth`, trips moved under `traveler/`, a new `agency/bookings` home, role-based landing |
| w1 | app | Widget tests for the existing trips list screen: loader, success, failure and retry |
| n1 | app | A bottom nav bar as the main screen, with the trips list and a new profile screen as tabs |
| p1 | app | A trip summary screen that reuses the trips list's row and totals the trips |
| u1 | app | A notifications screen from a design with no API yet |
| u2 | app | u1 with "use the sample notifications as mock data" and no mention of an API |
| e1 | app | A join trip screen whose server error codes, required response fields and app version (package_info_plus) test where errors are handled |
| k1 | app | Only the cubit and state files of a design-only filters screen whose chips and switch can be tapped again and again |

f1 and f2 cover what the first six tasks never reach: `EndPoints` methods that take an id, `registerFactoryParam` with `param1`, a bottom sheet given the cubit through `BlocProvider.value`, controllers and the form key on the cubit, prefilling through the initializer list, `dispose` in `close()`, and the shared validators. t1 checks `flutter-testing`; g1 checks `html-to-widget` and its source-extraction reference. The grader also accepts the former design skill/playbook for historical master baselines, so removing the old entry point does not penalize historical runs.

### Modes

| Mode | Simulates |
|---|---|
| `forced` | Claude Code, Codex, OpenCode and Pi, which inject the `flutter-knowledge` map up front |
| `desc` | Cursor, Kimi and `install.sh`, where the agent sees only skill descriptions |
| `nowrap` | Forced mode on the project with four core widgets missing |

The default plan is forced ×3 and desc ×1 on d1–d4, h1, h2, f1, f2, t1, g1 and o1, plus nowrap ×2 on d1 and h1. That is 48 runs per version. To run only the newer tasks, use `--only forced:f1,f2,t1,g1:3 --only desc:f1,f2,t1,g1:1`.

## Running it

### Focused discovery and compatibility checks

Description changes can first use the smaller, description-only probe:

```sh
python3 benchmark/skill_selection.py prepare --root ../fk-master --out benchmark/out/selection/before
python3 benchmark/skill_selection.py prepare --root . --out benchmark/out/selection/after
```

Freeze both source trees before preparing. Each output contains a catalog, body
hashes and the same 51 requests in `prompt.txt`, without expected answers. Give
only that prompt to a fresh agent per repetition and save its JSON decisions.
Use the same provider, model and reasoning settings for both variants, with five
independent repetitions each; record those settings with the results. Do not load
the map or skill bodies in this probe, since it measures description discovery.
Resume from saved result files after interruption instead of rerunning completed
samples. Keep any exploratory or revised-catalog results separate.

```sh
python3 benchmark/skill_selection.py score --before benchmark/out/selection/before --after benchmark/out/selection/after --result before=benchmark/out/selection/before-1.json --result after=benchmark/out/selection/after-1.json
```

Repeat `--result before=... --result after=...` for every paired repetition. The
grader rejects missing/unknown decisions, changed request fixtures, duplicate
result paths and unequal repetition counts. It reports exact routing accuracy,
case regressions, description words/bytes and changed skill-body hashes. Inspect
every miss; a routing pass does not establish implementation quality or total
token savings. For a working-tree comparison, freeze the live pre-change tree
and label it as such instead of calling it `master`. Historical Sonnet results
above are not comparable to runs on another model.

Run the focused checks for the surfaces actually changed:

| Changed surface | Local checks |
| --- | --- |
| Descriptions or discovery benchmark | `python3 tests/test_skill_selection.py`, paired agent probe above, skill frontmatter validation |
| Harness manifests, hooks, installer or Gemini includes | `python3 tests/test_harness_compatibility.py` |
| Package detection/configuration or empty-starter setup | `python3 tests/test_flutter_init.py` and `python3 tests/test_flutter_init_bootstrap.py` |
| Core inspection or findings-only review | `python3 tests/test_flutter_core.py` and `python3 tests/test_flutter_review.py` |
| Core reference implementations, theme fragments or pinned fixtures | `python3 tests/test_core_references.py` for packaging/reporting, then `python3 tests/check_core_references.py` (or `--only cache`, `--only logger`, `--only theme`) with Flutter/Dart; offline by default, `--fetch` permits fixture dependencies |
| State-package recipes or their dependency versions | `python3 tests/check_state_references.py` with the resolved APIs; inspect its flags before selecting backends |
| HTML extraction, foundations or assets | `python3 tests/test_layout_tree.py` and `python3 tests/test_html_to_theme.py` |
| The tools of the MCP server | `python3 tests/test_running_app.py` and, for web pages inside the app, `python3 tests/test_web_pages.py`; then `python3 tests/check_running_app.py` with Flutter |
| Reference reuse, comparison or regression handoff | `python3 tests/test_design_cache.py`, `python3 tests/test_compare.py` and `python3 tests/test_golden_handoff.py` |

Harness checks execute real hook/extension files with temporary projects and
host-shaped callbacks; manifests and Gemini includes get structural checks.
They do not launch or certify the seven host clients. Node is needed for hook
execution and native TypeScript support for Pi execution; unavailable runtimes
are explicit skips, not passes for those integrations. Package/native behavior
still requires checks against the installed Flutter/package versions and the
affected target platform. These focused checks supplement the implementation
benchmark; use its relevant task slice when skill instructions or recipes change.

Core reference edits select the Python packaging/reporting suite and explicitly
report required Flutter followup. Python/Node CI does not compile those Dart
assets or satisfy that check. The Flutter runner copies the shipped sources into
an isolated fixture, formats only that workspace, exercises the host contracts
and widgets, and compiles the logger's product-mode smoke probe. It neither
overwrites an existing app nor verifies native storage or a target design.

### Full implementation benchmark

Use the `sonnet` model for every agent, and compare versions only within one round: the alias moves to newer models. The rounds up to 2.11 ran on Sonnet 5.5 and the one after them on Sonnet 5.6, so their numbers don't compare. In Claude Code the steps are:

1. Check out each version side by side, and don't edit them while the benchmark runs:
   ```sh
   git worktree add ../fk-master master
   git worktree add ../fk-mybranch my-branch
   ```
2. Prepare the runs from the repo root:
   ```sh
   python3 benchmark/prepare.py --version master=../fk-master --version mybranch=../fk-mybranch
   ```
   Version names can't contain `-`. Add `--only forced:d1,d2:3` to run a slice instead of the default plan (repeat it for more slices).
3. Launch one subagent per line of `benchmark/out/agents.jsonl`. Each gets exactly the `prompt` on that line, runs in the background with its own context, and uses the `sonnet` model. Keep 3 running at a time, start the next one as each finishes, and alternate the versions so both progress evenly. When a subagent finishes, append `<run> <tokens>` to `benchmark/out/tokens.txt`. Subagents share the session's scratch folder, and one run has executed a helper script that another had left there: before you grade, check the transcripts for a run that executed a script it didn't write, and redo that run.
4. Grade the runs, then read the code behind every rule hit. The checks are regexes, so they can misfire. Fix any false positive in `grade.py` and grade again.
   ```sh
   python3 benchmark/grade.py benchmark/out
   ```
5. Compare the versions:
   ```sh
   python3 benchmark/compare.py benchmark/out --versions master,mybranch
   ```

### Rerun prompt

Paste this into Claude Code at the repo root, replacing `<branch>` and `<name>`:

> Run the flutter-knowledge benchmark comparing master with `<branch>`, following benchmark/README.md. Create worktrees ../fk-master and ../fk-`<name>`, and don't change either checkout. Run `python3 benchmark/prepare.py --version master=../fk-master --version <name>=../fk-<name>`. For every line of benchmark/out/agents.jsonl, launch one background general-purpose subagent on the `sonnet` model with exactly that prompt, keeping 3 running at a time and alternating the versions. As each one finishes, append "<run> <subagent tokens>" to benchmark/out/tokens.txt. When all have finished, redo any run that executed a scratch script another run wrote, then run benchmark/grade.py and read the code behind every rule hit. Fix false positives in benchmark/grade.py and say what you changed. Then run `benchmark/compare.py benchmark/out --versions master,<name>`. Report rule breaks per run and the p-value, the rules that differ, translation outcomes, tokens and skill files read, and anything you noticed that the grader can't see.

### Where a failure shows (2026-12-24)

The Screen example of `flutter-screen-ui` showed a failed fetch in a snack bar while its widget list asked for `AppErrorWidget`, and agents did both: 236 of the 330 new screens that fetch in the runs of earlier versions show the same message twice, among them 113 of the 121 from f1, h1, n1 and p1. The skill now says that a failed fetch shows in the Body and a failed action in a snack bar, and the `Stop` hook sends back a failed fetch in a snack bar.

Nine runs with the new text on Sonnet 5.6, three subagents at a time (n1 three times, f1 and p1 twice, f2 and h1 once), in a project whose own `trips_screen` still showed the message twice:

| | |
|---|---|
| Failed fetch in the Body alone, with a retry | 8 of 8 screens |
| Failed delete or save in a snack bar, with the content left in place | 3 of 3 screens |
| New convention breaks that the scan of the hook finds | 0 |

The hook scans only projects with a `flutter-knowledge.yaml`, and three of the nine runs did not write one, so the scan ran again on all nine results with that file in place. A tenth run was asked for a red snack bar when the list fails to load: it added one, told the user that the message now shows twice, and the scan reports it. No other version ran beside them, so this says nothing about the cost. One n1 run left out the `BlocListener` of a screen that only fetches. The skill now says that such a screen has an empty one, and the three runs after that change have it. `failed_fetch_in_snackbar` in `grade.py` also counted the old `trips_screen` in the p1 runs, which edit that file; the fixtures no longer have the message twice.

## Reading the results

- **Rule breaks** counts, for each run, how many distinct rules it broke, summed over runs. Rule names in the output match the checks in `grade.py`. Most rules are broken by no one; the useful signal is in the few that differ between versions.
- **Compare only the same cells.** `compare.py` does this for you. Don't compare one version's d4 or nowrap runs with another version that skipped them.
- **Small cells are noisy.** Description-only mode has one run per task, and a single run can flip a cell. Trust the p-value over one cell.
- **Translation outcomes** are reported separately. "Real Arabic" means the new keys in `ar.json` contain Arabic script.

## Changing the benchmark

- **New task:** add it to `tasks.json`. If it needs new code in the fixture project, change `build_fixtures.py`, and add checks for it in `grade.py`.
- **New rule:** add a check in `grade.py` next to the related ones, grade old runs again, and read every new hit before trusting it.
- **Rebuilding fixtures:** delete `benchmark/out/fixture-*` so `prepare.py` rebuilds them. Results from different fixtures aren't comparable.

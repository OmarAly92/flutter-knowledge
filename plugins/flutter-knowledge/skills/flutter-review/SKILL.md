---
name: flutter-review
description: Use for findings-only Flutter reviews and readiness checks before handoff, commit or PR; inspect conventions, formatting, analysis, tests and existing evidence without fixing or recapturing.
allowed-tools: Read, Grep, Glob, Bash
---

# Read-only Flutter review

Review and report. Do not fix files, create config, install dependencies, run generators, launch the app or update golden baselines during this skill. Initialization is a separate action; a missing/unresolved config is reported. Package choices never suspend the convention checks.

The [task workflow](../flutter-knowledge/references/workflows.md) owns what happens after findings: implementation tasks can return to implementation for fixes; review-only tasks end with findings. This skill and its helper remain read-only in either case.

## Mechanical checks

Resolve the helper from this skill's path and run:

```bash
python3 "<skill-directory>/scripts/review.py" --project "<flutter-project>"
```

The helper requires Python/PyYAML and the local Dart/Flutter tools. It reads `.flutter-knowledge/config.yaml`, includes staged, unstaged and untracked app-relative Dart paths, and excludes recognized generated files. When Git knows none of the app's `lib`/`test` Dart files (not a repository, or an app ignored by an enclosing one), the scope falls back to all authored files; a clean tracked app stays changed-only. For changed work, confirm the reported scope is non-empty and covers the files you changed; a 0-file scope is unreviewed, not clean. `--all` examines all authored files; `--skip-tests` is an explicit quick-review choice, reported as skipped; `--keep-going` is for a review that ends with its findings (see below); `--json` emits structured findings. `--log-dir <path>` retains complete output in a new report-only subdirectory and emits concise failure details with log paths. This optional argument authorizes those evidence logs; source/config/baselines remain unchanged. Read full logs whenever summaries are insufficient, accounting for every failure. Timeout logs retain partial output and are marked incomplete; a timeout remains a could-not-complete result, never a pass.

The source checks take seconds and come first. With a blocking finding among them, the helper leaves the analysis and the tests out and says so, because both have to run again after the fix: fix those findings, then run it once more. When nothing is going to be fixed, as in a review that ends with its findings, pass `--keep-going` to get everything in one run.

The analysis of the whole project and the tests run side by side and can take some minutes, so give the call the longest time limit your shell tool has instead of starting it again. The tests are those that [`run_tests`](../flutter-knowledge/references/dart-mcp.md#each-tool-at-its-best) would take: the files that the change can touch, and all of them when that can't be told. The report says how many that were. On a clean tree they are those of the last commit. `--all-tests` runs every one, for work that holds commits nobody has reviewed. Formatting uses `dart format --output=none --set-exit-if-changed`. Analysis and Flutter tests use `--no-pub`; the script does not fetch packages or run `--update-goldens`. A failed test is reported with its name, its expected and actual values and its place, so don't rerun it to see why. The verified automated runner is Flutter's test runner. An unsupported selected runner is reported rather than silently replaced. Analysis/testing may produce normal tool cache artifacts; source and baselines are never intentionally rewritten. Test code can have arbitrary side effects: do not run untrusted tests or tests known to mutate source without inspecting/scoping them first.

Exit codes: `0` mechanical checks completed without blocking findings; `1` blocking findings; `2` a required check could not complete. A skipped or manual check is not a pass. Return code 0 does not certify the manual architectural review.

## Final batch ownership

This gate runs the required analysis and tests once changes settle, so the same run right before it only repeats them. Project requirements take precedence. Later source or dependency changes invalidate the affected checks and need another run. `--skip-tests` always means skipped: it never turns prior results into a current pass or satisfies the required final tests, and it leaves the manual review unchanged.

## Configuration blockers and independent checks

The helper currently exits early when config is missing, malformed or contains any unresolved category. Report that limitation; it does not justify initializing config during review or blocking unrelated implementation. If it exits before checks run, continue independent read-only inspection and, when available, `dart format --output=none --set-exit-if-changed <scoped-files>` and `flutter analyze --no-pub --fatal-infos`. Inspect existing design evidence and applicable conventions manually. Run tests only when the selected runner is established and the tests are safe to execute. Keep package-dependent checks unavailable where their selection is unresolved, record every command actually run, and retain the helper failure in the final report. Do not present fallback checks as a clean helper run.

## Read the diff and the contracts

Read [the review checklist](references/checklist.md) alongside the task skills and project config. Confirm state naming/data ownership, route composition, data boundaries, reuse by role, responsive/accessibility behavior and the reason for each dependency or changed golden.

The helper reports definite production print/token and missing/undeclared literal assets, plus context-dependent token and duplication findings. It blocks `catch`/`throw` in presentation `logic/` files and direct `apiStatus`/`statusCode` comparisons in presentation code (both belong behind the repository and its named `Failure` getters), and reports `catch`/`throw` in other presentation files for review. It also flags likely state-owner/file naming issues, misplaced presentation files (extra `presentation/` dirs, loose `logic/` files, data classes in `logic/helpers/`), and in a project with `lib/feature/global/` features outside `global/`/role folders (`role_layout`) and role-feature files missing the role prefix (`role_prefix`), fields in success states, provisioning inside Screen files, missing Body composition, effects near builder callbacks, post-await owner logic and controller lifetime for manual inspection. For review it also reports private methods and getters that return widgets, a `BlocBuilder` without `buildWhen`, a `const` child in one that shows the cubit's changing data, an `AppTextField` without `textInputAction`, `flutter_screenutil` imports in features, a private constructor on a static-only class and an untyped `sl()`. An effect in the middle of a build (`build_effect`), such as a `load()`, a dialog or a navigation outside of a callback, counts as definite. After the analysis the open analyzer adds what no pattern sees: a method that returns a widget under any type, and a widget or a state owner behind a base class of the project. The others are lexical candidates, not a control-flow proof; aliases, callbacks and custom backends require manual review.

Flutter 3.50 deprecates `package:flutter/material.dart`, `cupertino.dart` and the `flutter_localizations` Material/Cupertino delegates. When the project does not declare `material_ui` / `cupertino_ui`, the helper leaves those deprecations out of the analysis (`excused_design_deprecations`) and recommends the migration once (`design_widget_migration`). In a project that declares them (a mixed project) they count like any other issue.

An analyzer issue blocks in a file the change touches, and an error blocks wherever it is, because the change may have caused it. Warnings and notes in other files are listed apart (`analysis_elsewhere`) and don't block: they were there before, unless the change altered what those files use. With `--all`, without a change, or when the change touches the packages or `analysis_options.yaml`, every issue counts. Judge a manual `flutter analyze` the same way.

Localization checks flag likely literal UI text and physical directional layout for review. For the default easy_localization catalog locations, changed English/Arabic JSON files (or `--all`) get a leaf-key parity check, in which each language may list its own plural forms; alternate catalog locations and localization backends remain manual. Dependency checks name added/changed packages against HEAD and flag catalog families different from the selected config. A declaration may be transitional or serve another category, so package findings never automatically change YAML or install/remove anything. Regex/source inspection is a lead to review, not permission to mechanically change code. Preserve the older-theme exception defined by the existing theme/map/UI skills; do not migrate a project to clear an audit.

## Large work

Who wrote a change reads it as they meant it. So after a whole flow or fifteen Dart files and more, or when the user asks for an independent review, have the `flutter-reviewer` agent of this plugin read it once (`flutter-knowledge:flutter-reviewer` in Claude Code; elsewhere give a subagent its text, `../../agents/flutter-reviewer.md`). It takes some minutes, so start it beside the last tests. It gets the folder, what the change is meant to do in the user's words and the commit it began at, and nothing of your own view. It names what breaks for a person: late answers, a second tap, a dialog in the way of a navigation, a side step that stops the main one, data of the last user. Repeat a finding in the code, a test or the app before you act on it, and tell the user which ones you left and why. Smaller changes go without it.

## Design-driven work

Establish the complete screen/state/variant coverage from the implementation request and the [visual-verification contract](../visual-verification/SKILL.md#required-completion-contract). Without a verification report, the percentages that `match` printed are the evidence and the helper has nothing to check. When the task has a report, pass every required source-backed row label explicitly; do not infer the coverage solely from the report, which may omit a screen:

```bash
python3 "<skill-directory>/scripts/review.py" --project "<flutter-project>" \
  --design-screen "Login / loaded" \
  --design-screen "Checkout / loaded"
```

Use `--design-report <path>` when the Markdown evidence file differs from `.flutter-knowledge/design/verification.md`. The path is relative to the Flutter project unless absolute. Each `--design-screen` must exactly match the first cell of one row in the seven-column table defined by visual-verification. Avoid Markdown emphasis or pipes in row identifiers. The reference cell links one local reference PNG (alongside source identity); the capture cell links the Flutter PNG first and diff PNG second. Links resolve relative to the report. Overall and worst-region cells contain plain percentages such as `1.24%`. Capture profile and status must be present.

Missing/duplicate rows, missing/empty or reused artifact paths, invalid percentages, and statuses other than VERIFIED block the design-evidence check. Existing evidence is **manual**, never automatically verified: inspect actual image contents/dimensions, source identity, capture profile, freshness, comparison command/output/settings and any residual differences. The helper neither decodes the images nor recomputes reported percentages, and never captures or regenerates anything. Without explicit design scope, it reports this check skipped; establish whether that is appropriate from the task. Pure nonvisual work needs no screenshot report.

## Report

Lead with blocking findings, then review-required observations, then checks performed/skipped. Each finding needs path/line evidence, the concrete consequence and a suggested correction. Separate tested facts from manual judgement. If the checks are clear, say so without manufacturing issues. Fixes happen only in a separately authorized implementation step.

JSON includes `completion` (`blocked`, `could_not_complete`, or `manual_review_required`) and `design_results` with the reported percentages and artifact paths. Return code 0 still leaves manual review pending. The final agent report separates blocking findings, review-required candidates, checks actually verified and checks not performed; never promote evidence presence or an unchecked manual item to VERIFIED.

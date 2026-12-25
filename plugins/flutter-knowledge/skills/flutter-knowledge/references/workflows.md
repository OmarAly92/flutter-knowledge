# Task workflows

This reference owns task routing, handoffs and the final completion report. The skill map owns conventions and each specialist owns its detailed instructions. Read the applicable route once per task; direct specialist invocation uses the same route without recursively restarting the map. Load only specialists needed by the requested changes.

## Select the route

| Request | Lead and sequence | Completion |
| --- | --- | --- |
| Explain code or discuss architecture | Map → relevant convention references → answer grounded in the project | Explanation; no initialization, app changes or automatic test runs |
| Initialize/refresh selections | `flutter-init` | Config, detected/recommended choices and unresolved categories; explicit empty-starter initialization also prepares selected dependencies; no app/core implementation |
| Plan a whole app from HTML/Figma | Matching source reader → existing foundation inspection → [design briefs](design-briefs.md) | Source inventory, proposed foundations, screen briefs and planned verification coverage; no Dart/theme edits or SDK prerequisite |
| Implement a screen/component from HTML/Figma | Matching source reader (complete visible composition) → core readiness gate → relevant implementation skills → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call) → core/capture preflight → `visual-verification` → `flutter-review` | Built scope plus per-screen comparison evidence and final report; without an API, UI only with sample content static in the widgets ([design-only screens](../../flutter-screen-ui/SKILL.md#design-only-screens-no-api-yet)) |
| Wire an API or logic into a design-only screen | `flutter-data-layer` → `flutter-state-management` → `flutter-routing-di` → `flutter-screen-ui` → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the states of the screen → affected checks → `flutter-review` | Data layer and cubit built from the real contract; every sample literal replaced by its model field and deleted; widget tree, row widgets and styling kept |
| Update an existing screen after its HTML/Figma design changes, with or without a slash command | [Resolve source and existing behavior](design-work.md#natural-language-design-updates) → matching source reader → core readiness gate → scoped UI/theme implementation → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call) → affected behavior checks → `visual-verification` → `flutter-review` | Updated existing screen with preserved logic, current-source comparison and reviewed regression changes; unrelated screens stay outside implementation scope |
| Implement an entire app or multi-screen feature from a design | Matching source reader → briefs where needed → core readiness gate → implement the screens → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call) → verify each screen → final `flutter-review` | Every requested screen accounted for, including blocked/unverified ones; do not stop at briefs |
| Apply or refresh app-wide foundations/assets from a whole HTML design | Resolve source → core readiness gate → `set-theme-from-html` using shared HTML extraction → `flutter-app-theme`/owning UI skills → targeted source-backed foundation/component verification → `flutter-review` | Requested foundation groups/assets applied with role mappings and honest evidence; complete preparation covers all seven groups, while scoped refreshes preserve other groups; later screen work uses `html-to-widget` |
| Implement design foundations | Source reader → core readiness gate → `flutter-app-theme` and relevant shared-widget conventions → verify affected in-scope reference-backed screens → `flutter-review` | Requested tokens/theme/components and their verification; no unrelated screen rewrite |
| Bootstrap or complete shared core (explicit request or automatic readiness handoff) | Selected core scope → config-only `flutter-init` when needed → `flutter-core` inspection and owning convention skills → affected preflight/checks → resume calling task or finish with `flutter-review` | Created/completed/preserved components for the selected scope, selected mechanics, missing decisions and executed checks; partial completion is not a whole-core claim |
| Implement/fix code without a design | Core readiness gate → relevant convention skills → scoped implementation → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the states of each changed screen that shows a reply → existing affected tests → `flutter-review` | Correct requested behavior and honest checks; no invented screenshot reference |
| Write unit tests | `flutter-testing` plus conventions for code under test → run focused tests → `flutter-review` | Requested meaningful coverage and outcomes |
| Add/debug golden regression tests | `golden-tests` → run relevant tests → `flutter-review` | Reviewed baselines/failures; source fidelity only if a source comparison also ran |
| Run a new visual comparison without UI fixes | Matching source reader → required golden evidence capture → `visual-verification` in comparison-only scope | Fresh source/Flutter/diff artifacts, measurements, inspection and gaps; no UI fixes or regression-baseline promotion |
| Review only | `flutter-review` → mechanical checks and manual inspection | Findings only; no config creation, fixes, installs, captures or baseline updates |

`flutter-review` at the end of a row is its helper, run the way [the map](../SKILL.md#hard-rules-for-data-design-sources-and-finishing) says. The skill itself is for rows with a design source, for `Review only`, and for a helper that cannot finish.

Every row with an HTML, Figma or mockup source also follows [design-driven work](design-work.md): source and scope resolution, proportional checks for existing screens, verification order and the design report.

HTML screen/planning sources belong to `html-to-widget`; `set-theme-from-html` applies whole-design foundations after core, sharing the same extraction reference. Figma sources belong to `figma-to-widget`. If a source/tool is unavailable, report the specific missing input and continue work that does not depend on it. Never claim extraction or visual comparison occurred without evidence.

## Establish scope and configuration

Identify the requested outcome: explanation, planning, implementation, initialization, tests or review. Preserve explicit source paths, screen/feature scope and project constraints. Do not turn planning into implementation or a local fix into whole-app redesign.

Read existing configuration once when package mechanics matter, then inspect relevant installed APIs (with `package_source`) and project contracts. Reuse those decisions across skill handoffs; reread only when configuration/dependencies change or a new category becomes relevant. The [configuration contract](../../flutter-init/references/configuration.md) says when to create a missing one. In planning, explanation and findings-only review a missing config is an assumption or finding, not permission to write it.

An unresolved package blocks only changes dependent on that choice. Continue independent work and record the unresolved category. For review, the helper may stop early on configuration issues; use `flutter-review`'s independent read-only fallback and report the incomplete checks. Never pick a competing backend by majority usage or disable a convention. Configuration defaults are selections, not instructions to install packages.

## Core readiness

Before implementing, check that the shared APIs this task uses exist, searching config discovery and live source, including outside `lib/core`. Reuse ready equivalents and go on. When the app is a fresh starter without a foundation, or a contract the task needs is missing or incomplete, follow [core readiness](core-readiness.md): it decides between the full and the scoped `flutter-core` handoff. Planning, explanation, review, comparison-only and test-only requests report such gaps without bootstrapping core.

## Efficient execution without weaker checks

Use one agent for ordinary screen/feature work. Additional agents are for explicitly requested reviews, genuinely independent larger tasks or required skill-authoring/benchmark validation. Do not create a second worker merely to reread the same source or rerun the same checks.

Load the map/route and relevant specialists once, retaining decisions through handoffs. Read specific files and extracted facts, not entire repositories, giant escaped HTML payloads or complete passing-test logs. Reuse source inputs through the [validated cache contract](../../visual-verification/references/design-cache.md); changed source/assets/profile/renderer invalidate reuse. Reuse an existing capture harness and add the task's needed cases; do not build another harness or install absent default packages.

During fixes, run only the relevant tests and captures. The final flutter-review invocation owns the required whole-project analysis and tests once the batch settles. Baseline checks and more frequent project requirements remain required. New changes/failures after the gate trigger relevant checks again. No old result or cache hit substitutes for validating changed code.

## Task-local notes

Keep decisions in working context; write them to the task's evidence or handoff directory only when work crosses an interruption or another agent. Each entry is a pointer, not a copy: what was decided (API signature, token role, reused wrapper, convention applied, or a source-state fact with its cache path), the files it came from with a version indicator (git blob or file hash, `pubspec.lock` and `flutter-knowledge.yaml` state, plugin version), and what invalidates it (edits to those inputs, your own included, a dependency/config change, or a category it did not cover).

Before reusing an entry, confirm its inputs are unchanged, and read a changed, unknown or never-inspected dependency live, for that piece only. The live API or skill settles any conflict. Read each specialist once per task and return to a section only when a new category needs it.

Notes carry no authority: they never replace a skill's rules or the project's current code, are never a check result and never mark Flutter output verified. Reusable source facts stay under the [design cache](../../visual-verification/references/design-cache.md); analysis, tests, captures and comparisons run on the current code. A new task or a different plugin version starts them fresh.

## Handoffs and correction loop

Carry the task scope, relevant config selections, source/frame/state identities, affected files, unresolved decisions and verification coverage through each handoff. These can remain in working context; do not create a separate process document for a small task. Multi-screen planning uses the screen briefs as the durable handoff.

Run review after implementing and verifying the requested scope. If implementation was authorized, return actionable review findings to the responsible implementation skill, fix them, then rerun affected checks. Do not make the review helper write changes. A review-only request ends with findings; a capture blocker or missing decision is reported explicitly without relabeling the task as verified.

## One final completion report

Report the implemented/planned scope, files/artifacts, checks actually run and their outcomes, unresolved findings and checks not performed. For a screen that shows a reply, name the states you saw in the running app and those you did not. For design work include each screen/state's status and measured overall/worst-region difference, and link the report when `visual-verification` has you write one. For planning, link briefs and distinguish proposed from existing foundations; do not fabricate percentages. Review exit 0 means mechanical checks had no blockers, not that manual checks passed. Do not claim full completion while required work remains.

No workflow authorizes committing, publishing or installing every recommended package as an automatic final step.

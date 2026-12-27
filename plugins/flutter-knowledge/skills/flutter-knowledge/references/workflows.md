# Task workflows

What has to be true at the end of each kind of task, and the usual way there. **Done when** is what counts. The way is the shortest one found so far: change its order, do independent parts side by side, leave out what the task doesn't need, or take a better one. The skill map owns the conventions and each skill the details of its part, so load only the ones the change touches.

## Find the request

| Request | Usual way | Done when |
| --- | --- | --- |
| Explain code or discuss architecture | Map → relevant convention references → answer grounded in the project | Explanation; no initialization, app changes or automatic test runs |
| Initialize/refresh selections | `flutter-init` | Config, detected/recommended choices and unresolved categories; explicit empty-starter initialization also prepares selected dependencies; no app/core implementation |
| Plan a whole app from HTML/Figma | Matching source reader → existing foundation inspection → [design briefs](design-briefs.md) | Source inventory, proposed foundations, screen briefs and planned verification coverage; no Dart/theme edits or SDK prerequisite |
| Implement a screen/component from HTML/Figma | Matching source reader (complete visible composition) → core readiness → relevant implementation skills → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the comparison of `visual-verification` in it → `flutter-review` | Built scope plus per-screen comparison evidence and final report; without an API, UI only with sample content static in the widgets ([design-only screens](../../flutter-screen-ui/SKILL.md#design-only-screens-no-api-yet)) |
| Wire an API or logic into a design-only screen | `flutter-data-layer` → `flutter-state-management` → `flutter-routing-di` → `flutter-screen-ui` → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the states of the screen → affected checks → `flutter-review` | Data layer and cubit built from the real contract; every sample literal replaced by its model field and deleted; widget tree, row widgets and styling kept; a flow that has its whole API now told in its [stories](../../flutter-testing/SKILL.md#stories) |
| Update an existing screen after its HTML/Figma design changes, with or without a slash command | [Resolve source and existing behavior](design-work.md#natural-language-design-updates) → matching source reader → core readiness → scoped UI/theme implementation → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the comparison of `visual-verification` in it → affected behavior checks → `flutter-review` | Updated existing screen with preserved logic, current-source comparison and reviewed regression changes; unrelated screens stay outside implementation scope |
| Implement an entire app or multi-screen feature from a design | Matching source reader → [the way through each flow and its cases](../../flutter-testing/SKILL.md#before-the-code-the-whole-picture), written down before the code → briefs where needed → core readiness → implement the screens → with an API, the [stories](../../flutter-testing/SKILL.md#stories) of each flow → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with each screen compared in it → final `flutter-review` | Every requested screen accounted for, including blocked/unverified ones; the stories of each flow that has its API read right; do not stop at briefs |
| Apply or refresh app-wide foundations/assets from a whole HTML design | Resolve source → core readiness → `set-theme-from-html` using shared HTML extraction → `flutter-app-theme`/owning UI skills → targeted source-backed foundation/component verification → `flutter-review` | Requested foundation groups/assets applied with role mappings and honest evidence; complete preparation covers all seven groups, while scoped refreshes preserve other groups; later screen work uses `html-to-widget` |
| Implement design foundations | Source reader → core readiness → `flutter-app-theme` and relevant shared-widget conventions → verify affected in-scope reference-backed screens → `flutter-review` | Requested tokens/theme/components and their verification; no unrelated screen rewrite |
| Bootstrap or complete shared core (explicit request or automatic readiness handoff) | Selected core scope → config-only `flutter-init` when needed → `flutter-core` inspection and owning convention skills → affected preflight/checks → resume calling task or finish with `flutter-review` | Created/completed/preserved components for the selected scope, selected mechanics, missing decisions and executed checks; partial completion is not a whole-core claim |
| Implement/fix code without a design | Core readiness → relevant convention skills → scoped implementation → [one walk through the running app](dart-mcp.md#walk-a-finished-flow-in-one-call), with the states of each changed screen that shows a reply → existing affected tests → `flutter-review`. A flow of two or more screens has its [way and its cases](../../flutter-testing/SKILL.md#before-the-code-the-whole-picture) written down before the code, and its [stories](../../flutter-testing/SKILL.md#stories) told before the walk | Correct requested behavior and honest checks; no invented screenshot reference |
| Write or clean up tests | `flutter-testing` plus conventions for code under test → run focused tests → `flutter-review` | The tests fail for what a person would notice; what they found wrong is reported; nothing old is deleted without the user's yes |
| Add/debug golden regression tests | `golden-tests` → run relevant tests → `flutter-review` | Reviewed baselines/failures; source fidelity only if a source comparison also ran |
| Run a new visual comparison without UI fixes | Matching source reader → required golden evidence capture → `visual-verification` in comparison-only scope | Fresh source/Flutter/diff artifacts, measurements, inspection and gaps; no UI fixes or regression-baseline promotion |
| Review only | `flutter-review` → mechanical checks and manual inspection | Findings only; no config creation, fixes, installs, captures or baseline updates |

`flutter-review` at the end of a row is its helper, as [the map](../SKILL.md#before-you-say-it-is-done) says. The skill itself is for `Review only` and for a helper that cannot finish.

For a row with an HTML, Figma or mockup source, [design-driven work](design-work.md) has how to resolve the source and the scope, what to check on an existing screen, and what the report holds.

HTML screen/planning sources belong to `html-to-widget`; `set-theme-from-html` applies whole-design foundations after core, sharing the same extraction reference. Figma sources belong to `figma-to-widget`. If a source/tool is unavailable, report the specific missing input and continue work that does not depend on it. Never claim extraction or visual comparison occurred without evidence.

## Establish scope and configuration

Identify the requested outcome: explanation, planning, implementation, initialization, tests or review. Preserve explicit source paths, screen/feature scope and project constraints. Do not turn planning into implementation or a local fix into whole-app redesign.

The configuration, the installed APIs (through `package_source`) and the project's own contracts settle the package mechanics, and a decision holds until one of them changes. The [configuration contract](../../flutter-init/references/configuration.md) says when to create a missing one. In planning, explanation and findings-only review a missing config is an assumption or finding, not permission to write it.

An unresolved package blocks only changes dependent on that choice. Continue independent work and record the unresolved category. For review, the helper may stop early on configuration issues; use `flutter-review`'s independent read-only fallback and report the incomplete checks. Never pick a competing backend by majority usage or disable a convention. Configuration defaults are selections, not instructions to install packages.

## Core readiness

Before implementing, check that the shared APIs this task uses exist, searching config discovery and live source, including outside `lib/core`. Reuse ready equivalents and go on. When the app is a fresh starter without a foundation, or a contract the task needs is missing or incomplete, follow [core readiness](core-readiness.md): it decides between the full and the scoped `flutter-core` handoff. Planning, explanation, review, comparison-only and test-only requests report such gaps without bootstrapping core.

## What keeps the work short

- A second agent starts without what you have read. It pays for a large piece that is independent, not for reading the same source or running the same checks again.
- Extracted facts, one class or one failing test say as much as whole files, escaped HTML payloads or the log of passing tests, at a fraction of the size.
- Source inputs can come from the [validated cache](../../visual-verification/references/design-cache.md) while source, assets, profile and renderer are the same. An existing capture harness takes new cases, so a second one or a new package is rarely needed.
- While you fix, only the affected tests and captures tell you something new; the final `flutter-review` covers the rest once the changes settle. An old result or a cache hit is never a check of changed code.

## Handing over

Whoever goes on, another agent or you after an interruption, needs the scope, the selected packages, the source and its state, the files touched, the open decisions and what has been verified. For a small task that lives in your context; multi-screen planning keeps it in the screen briefs. Write a decision down as a pointer: what was decided, the files it came from with their hash, and what would change it.

A note carries no authority. The project's current code and the skills win over it, a changed input means looking again, and it never stands for a check or marks Flutter output as verified.

When implementation was authorized, findings of the review go back into it: fix them and rerun what they affect. The review helper itself never writes. A review-only request ends with its findings, and a capture blocker or missing decision is reported without calling the task verified.

## One final completion report

Report the implemented/planned scope, files/artifacts, checks actually run and their outcomes, unresolved findings and checks not performed. For a screen that shows a reply, name the states you saw in the running app and those you did not. For design work include each screen/state's status and measured overall/worst-region difference, and link the report when `visual-verification` has you write one. For planning, link briefs and distinguish proposed from existing foundations; do not fabricate percentages. Review exit 0 means mechanical checks had no blockers, not that manual checks passed. Do not claim full completion while required work remains.

No workflow authorizes committing, publishing or installing every recommended package as an automatic final step.

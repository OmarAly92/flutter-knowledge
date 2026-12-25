# Design-driven work

Read this with [task workflows](workflows.md) when the request builds or updates UI from an HTML, Figma or mockup source.

## Natural-language design updates

Treat "the login UI changed; update it from the design" as an existing-screen implementation request even when the user names no skill. Select HTML or Figma inspection from the source, then load only the conventions touched, visual verification and the final review. Explain the intended scope in plain language and proceed; do not ask the user to invoke these skills or approve a routine handoff. Questions and review-only requests retain their own routes; review-only consumes existing evidence and reports missing/stale comparisons without starting captures, fixes or baseline updates.

Resolve the source from an explicit attachment/path/frame first, otherwise from an unambiguous source already associated with this screen in the conversation or existing design reports/briefs. Inspect that source and the route/screen files to confirm the association. Reuse a previously supplied path when it still resolves, but never silently substitute an unrelated HTML file, choose the newest of several exports or infer a Figma revision from its URL. If the source or target remains ambiguous/unavailable, ask one concise question for the missing design or screen identity; continue independent inspection. A filename alone is not proof of which screen it contains. An updated version of the app's own design with no named screen is not ambiguous: infer the target as described below.

When the user only says the design changed, infer scope from the source instead of asking. Compare the updated source with what the app currently implements (cached source facts/references, or current theme values and captures of implemented screens) and list each changed rule. A change to root/theme variables or a shared class is app-wide: route it to the owning token/default and treat every consumer screen as affected. A rule whose selector is limited to one screen, mode or state applies only there. Apply every detected change, state the inferred scope in the report, and ask only about a change that cannot be attributed. Report mismatches that predate the update instead of fixing them, unless the user asked for a general fidelity pass; this includes a mismatch in a shared wrapper, token or default that shows on the updated screen. Screens outside the inferred scope keep their current output.

Read the existing screen, body/widgets and state-owner wiring before edits. Retain working API/repository calls, controller ownership/disposal, validation, submit/loading/error handling, navigation and route/DI ownership. Update the existing implementation rather than scaffolding a parallel screen. New visual arrangements must still expose its existing actions and operation states. If the design changes an interaction or removes a working action, retain its behavior where compatible; ask about an unresolved product decision rather than inventing new business rules. Do not migrate unrelated legacy code as part of a UI refresh.

Inspect the selected screen's current source states and visible composition, shared styles/assets it depends on, and current theme/wrapper APIs. Refresh invalidated source facts and references through the existing cache contract. A change elsewhere in the whole prototype does not authorize implementing its other screens. For a local update, use existing tokens/assets or source-backed semantic additions and scoped wrapper variants through the owning skills, preserving unrelated defaults. Inspect actual shared consumers before altering an existing token/default.

When the request includes app-wide foundations, select `set-theme-from-html` automatically for a whole HTML source, then the screen reader for the requested screens. If a local screen exposes a shared-foundation mismatch, prefer a scoped variant; when matching requires changing other screens or shared defaults beyond the requested or inferred update, present the concrete impact and ask for that scope decision. Do not run the whole-design theme workflow for every screen update. Apply the [core readiness gate](core-readiness.md) only after implementation inputs and scope are resolved; source inspection alone never creates core.

Verify preserved behavior with existing affected checks and the workflow's required state/lifecycle checks, then compare current Flutter output against the updated source at matching profiles. Reuse the capture harness; source comparison and golden regression remain separate. An old Flutter golden cannot establish the new design's fidelity. Inspect and resolve diffs before proposing reviewed new regression baselines; never overwrite baselines just to make an old test pass. When shared code or a token changed, compare each affected consumer screen against the updated source at matching profiles; a Flutter before/after comparison alone does not verify them. Finish with what changed, behavior checks, source/Flutter/diff links, measured differences and remaining gaps. Report missing-source work as not verified rather than inventing a reference or a percentage.

## Proportional checks for existing-screen updates

For an update to screens that already exist, these replace the new-build runner, calibration and baseline steps below. Every changed and affected screen is still compared with its source and holds on a small phone, with large text and in the other languages. Copy each changed value exactly from the source's computed style, in its unit (for example `-0.015em`, not a rounded pixel value).

**With a running app**, `match` and `fit` on each of these screens show both, so the update needs no harness, no capture and no test file of its own.

**Without one**, the golden harness and a widget test take their place:

- **Harness:** keep a working project harness through [reusing a working harness](../../golden-tests/references/capture.md#reusing-a-working-harness).
- **Source rows:** capture each changed and affected source row at its matching profile, run `compare.py --json` and open the source, Flutter and diff PNGs of every compared row, unchanged ones included. The verification runner pays only when the update spans several screens or the project already keeps a runner manifest.
- **Device and text-size matrix:** for every changed screen, add or extend one widget test that pumps the routed screen at 320×568, the design size and 430×932, at text scales 0.85, 1.0, 1.3 and 2.0, in English and Arabic, plus the keyboard open at 320×568, Arabic, 2.0 on screens with fields. Each case fails on any framework error, including overflow, and checks that the primary action is visible or scrolls into view. Report text that exceeds its max lines. The test needs no PNGs and stays in the project's suite.

Either way:

- **Baselines:** when the changed screens already have approved goldens, regenerate those, inspect them and run the ordinary golden check. Create no new baselines or promotion ledger for screens without them unless the user asked.
- **Review helper:** when it stops on configuration, record the reason once and run format, analyze, tests and the token audit directly; do not retry it or edit the configuration.

## Efficient design verification

Resolve unmatched source values before implementation through the [early design decision](../../flutter-app-theme/SKILL.md#early-design-decision). Exact-source authorization uses the existing source-of-truth rule. Scale-preserving work discloses mappings and the likely fidelity gap; unresolved conflicts get one concrete bundled question while independent work continues. Do not spend visual rounds trying to fix a deliberately different mapping.

Keep pre-existing styling mismatches in code the task does not touch visible without expanding a scoped update into unrelated repairs. When building a screen, a mismatch between its wrapper-rendered output and its source is in scope; when updating an existing screen, a mismatch that predates the update is reported per the [design update rules](#natural-language-design-updates), never repaired by changing other screens' output.

### With the golden harness

With a running app, `match`, `states` and `fit` cover what follows. It is for work without one, and for a project that already keeps goldens of these screens.

Before the full capture matrix, run the [core and capture preflight](../../visual-verification/references/preflight.md), including the compact applicable calibration checks for effective typography, source-layout versus crop scaling, field paint bounds and shared composition. Reuse only matching inspected calibration inputs; calibration does not certify a screen. Run the applicable pending-operation/disposal and combined Arabic/large-text/narrow/keyboard checks before visual polish. Existing-screen updates use the [proportional checks](#proportional-checks-for-existing-screen-updates) instead of the rest of this paragraph. For multi-row design work use the [verification runner](../../visual-verification/references/runner.md): resolve the supplied source rows first, correct with targeted rows, and keep one complete final run that adds the regression matrix. Classify a failure as capture/environment, shared theme, screen or source before repairing it ([triage](../../visual-verification/references/preflight.md#correction-rhythm-and-failure-triage)).

Select state rows through [adaptive coverage and handoff](../../golden-tests/references/coverage-handoff.md): inspect reachable source states and actual owner/control behavior, retain supported main variants and targeted risk combinations, and declare missing/unsupported evidence. Source-backed variants require their own fresh comparison; unprovided variants use behavior/regression evidence without invented references. After actual PNG inspection of a new build, finish local baseline promotion and an ordinary non-update golden check; existing-screen updates follow the baseline item of the [proportional checks](#proportional-checks-for-existing-screen-updates). An authorized UI update needs no extra user confirmation for that local handoff; commits/publication remain separate. Do not stop at capture candidates or silently omit a required state.

Keep full command output in local evidence logs; give the agent summaries, exact failed cases and artifact paths. Use comparison JSON for machine-readable evidence, preserving exits/settings, then inspect PNGs. A contact sheet is triage of all required changed variants, not permission to omit any. Open full-resolution images wherever labels, geometry, state, direction or differences are uncertain. Unresolved inspection cannot become VERIFIED. No required variants, behavior/accessibility checks, comparisons or manual review items are removed for efficiency.

Record stage timings and usage with [stage measurement](../../visual-verification/references/stage-usage.md) only when the user asks for cost or timing data, or a benchmark needs it.

## Design completion report

Where the golden harness was the camera, also link the calibration, declared state coverage and baseline handoff evidence. Distinguish source fidelity, baseline approval, behavior checks and normal regression; a regression-only approval does not verify the design. Include stage measurements only when they were recorded, and report unavailable usage as unavailable. A source gap or a failed ordinary golden check cannot disappear into an aggregate success statement.

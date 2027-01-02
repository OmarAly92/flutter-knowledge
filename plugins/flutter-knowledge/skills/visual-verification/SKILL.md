---
name: visual-verification
description: Use after design-driven Flutter implementation/updates, or for matching-profile HTML/Figma capture, difference measurement and visual fixes. Findings-only reviews use flutter-review.
---

# Visual Verification

The package mechanics in the examples follow the project's `.flutter-knowledge/config.yaml` ([contract](../flutter-init/references/configuration.md)); the conventions and names stay the same.

An agent with no feedback loop declares a screen finished the moment it compiles — the largest source of "looks roughly right but is wrong" UI. This skill is the loop. It runs in the app itself, with `match`, or headless with `flutter test` where no app can run.

Use the [task workflow](../flutter-knowledge/references/workflows.md) for entry and final handoff. This skill owns source comparison and its correction loop, then returns evidence to the workflow for findings-only review.

A findings-only review follows that workflow's review route: inspect existing comparison evidence and report stale or missing coverage. Do not start this capture/correction loop unless implementation or a new visual comparison run is requested. A comparison-only request authorizes its evidence capture, but UI fixes still require implementation scope.

## Required completion contract

After implementing or changing a screen from HTML or Figma, run this loop in the same task without waiting for a separate test request. For a feature, verify every affected screen separately, including design-represented states, sheets and dialogs in scope. Record the coverage before capture; one screen or one aggregate percentage cannot stand in for the feature. Shared-widget changes include the affected in-scope screens. Pure nonvisual work needs no invented screenshot coverage.

Compare the original HTML/Figma reference against the Flutter capture. A passing Flutter-to-Flutter regression test, a successful `--update-goldens`, or a clean analyzer does not establish design fidelity. Preserve the source reference; never regenerate it from Flutter.

`match` in the running app prints both percentages of each screen. Give them in your answer, one line per screen with its status, and that is the record. A report file would only repeat it in the user's project, so write one when the golden harness was the camera, the project already keeps one or the user asks.

The report is `.flutter-knowledge/design/verification.md` (or the project's existing equivalent), with one row per screen/state/reference variant:

| Screen / state | Source and reference PNG | Capture profile | Flutter PNG / diff PNG | Overall difference | Worst region | Status / remaining differences |
| --- | --- | --- | --- | --- | --- | --- |

For the review helper, use stable plain-text screen/state/variant labels in the first column, Markdown links to one local reference PNG in the second and to the Flutter PNG then diff PNG in the fourth, and plain percentage values in the fifth and sixth. Artifact links resolve relative to this report. Supply these labels to `flutter-review` through repeated `--design-screen` arguments, including every required row from task scope. Copy pictures that `match` took from `build/visual_diff/` next to the report before you link them.

In the report, record the source HTML path/URL and selector/state, or Figma frame/node identity; logical size, DPR, safe-area insets, skin, locale, text scale and deterministic data; the exact comparison command, tolerance, shift, thresholds and any ignored regions with reasons. Link the artifacts and retain the command output. Report both percentages printed by the tool, rounded to two decimals. These measure pixel differences under the recorded settings, not human-perceived quality or a design accuracy score. Ignored pixels are cleared from the difference mask; the overall denominator remains the full canvas.

Use **VERIFIED** only when comparison exits 0 and inspection finds no remaining fixable mismatch. Use **DIFF** when thresholds fail or a fixable visual defect remains, even if the command passed. Use **NOT VERIFIED** when a reference, font, capture dependency, SDK or permitted command is unavailable, or capture sizes cannot be aligned; state the blocker and never invent a percentage. A stopped loop is not automatically verified. Summarize every screen's status and measured differences in the final response, with a link to the report if there is one.

For variants with no supplied design, record source comparison as NOT VERIFIED (no reference); regression/accessibility checks can still run separately. Whole-app planning produces proposed coverage and briefs, not captures of unimplemented Flutter screens or measured results.

## Preflight and repeatable runs

This section is for the golden harness. Where the app can run, compare there with [`match`](#the-two-pictures) and skip it.

Before the first screen matrix, run the [core and capture preflight](references/preflight.md): shared-core wiring, expected-state assertions, fonts, shadows, text metrics, inputs, loading frames and the source capture profile on one or two representative rows. Apply the applicable pending-operation, disposal and combined Arabic/large-text/narrow/keyboard checks from it before spending visual rounds on polish.

For more than a couple of rows use the [verification runner](references/runner.md): one Flutter camera process, unique attempts, complete logs, artifact hashes, `compare.py --json` at default settings and a hash-bound inspection step. The runner never turns a numeric PASS into VERIFIED; the final inspection and `finalize` do. Resolve the supplied source rows with a focused manifest and targeted rows while correcting, then run the complete manifest with the regression matrix once as the final gate ([source rows first](references/runner.md#source-rows-first-complete-gate-second)).

## Reuse and concise evidence

Read the [source/reference cache contract](references/design-cache.md) before reuse. Hits only avoid redundant source extraction/capture; they never reuse Flutter output or comparison as a pass. Capture current screens and compare every required source-backed row. Extra regression variants without supplied sources remain separate coverage, not invented source-comparison requirements.

Use `compare.py --json` to retain structured evidence with percentages, settings, paths and bounds; its exit codes and scoring match the text output. Keep the full JSON locally and report the status, metrics and artifact paths that are needed. An error has no percentage; never invent one.

`python3 "<skill-directory>/scripts/sheet.py" --changed` puts every changed PNG on one sheet, before and now, with the places marked. Given pictures or folders it shows those, `--beside design/reference` the design beside each, and `--crop x,y,width,height` one part enlarged. Triage with it, then inspect ambiguous text, geometry, state, RTL or red regions at full resolution. Unreadable details remain unchecked.

## The two pictures

Both use the same logical viewport, pixel ratio, insets, skin, locale and text scale, showing the same data and state. The default profile is 375×812 at DPR 2 — **750×1624** — but match the actual HTML viewport or Figma artboard. Adjust the capture harness size and safe area accordingly; the examples below use the default profile.

**The design (reference).** Keep it in the project, next to the design files and named like the screen (`design/reference/<screen>_<state>.png`), never in a `goldens/` folder. There every later change of the screen is [compared with it by itself](../flutter-knowledge/references/dart-mcp.md#walk-a-finished-flow-in-one-call). A page that you drew for the user to choose lies in a temporary folder: once they agree, take its picture into the project with `--name <screen>`, and the command keeps the page beside it.

- HTML pages — [one command](../html-to-widget/SKILL.md#read-the-design-with-one-command) photographs them at their real width, writes what each text measures (`<page>.json`, read by `match` below) and prints the layout:

```bash
python3 "<html-to-widget-directory>/scripts/capture_html.py" <prototype.html> <more.html> --size 375x812 --out design/reference
```

- A state reached through the prototype's JS (a tab, a sheet, a filled form) — the same command for one page, with `--run "openSheet()" --name trips_sheet`. A state that needs real clicks or typing: puppeteer or Playwright, launched with `args: ['--force-device-scale-factor=2']` and a viewport with `deviceScaleFactor: 2`. With the viewport's factor alone, Chrome rounds `line-height: normal` to whole pixels as on a 1x screen, and the page drifts a pixel or two from what people see.
- A Figma frame — export it at 2x.
- A prototype with a theme switch has a design per skin: capture a reference in each, and compare each skin's golden with its own.

**The screen (actual).** Compare it in the running app, with `match` steps in [the walk through the flow](../flutter-knowledge/references/dart-mcp.md#walk-a-finished-flow-in-one-call):

```json
["tap Trips", "match design/reference/trips.png", "tap Cairo", "match design/reference/trip.png"]
```

Each one shows the app at the design's size and answers in a few seconds with the result of `compare.py`, the two pictures, and what is off: a space or a line height that moves everything below it once, each text with a wrong size, weight, color or horizontal place, and each box and icon whose fill, border, radius, shadow or size is wrong or missing, with its line in the code. Fix everything it names before you compare again, and go on until it says `matches`: the pixel limit alone lets a text sit several pixels off. Where the server's data differs from the design's, `fake` the reply with the design's. What the user wants otherwise stays with `match <png> as it is`. The numbers are those of a golden test, so write one only when the user asks for it or the project already keeps goldens of its screens.

Where no app can run, a golden test is the camera. Use [the shared capture harness](../golden-tests/references/capture.md), composed with the configured project APIs and set up in the same state, and run it with:

```bash
flutter test --reporter failures-only --update-goldens <path/to/screen_golden_test.dart>
```

With the tool, `run_tests` with `"pictures": "take"` and that file does the same sooner. During this loop either one is the camera, not approval. Use a candidate golden filename or preserve any approved baseline before capture; do not overwrite approved regression baselines merely to make tests pass. The capture is part of building from a design. Outside design work, new golden suites remain opt-in. A successful capture must still be compared with the source reference.

## Compare

```bash
mkdir -p build/visual_diff
python3 "<skill-directory>/scripts/compare.py" \
  --actual <goldens/screen_state.png> \
  --expected <reference.png> \
  --output build/visual_diff/<screen_state>.png
```

Resolve `<skill-directory>` from the loaded `SKILL.md` path and run the bundled script; do not copy or reimplement it. Reuse available Pillow/NumPy. If missing, install them only within the project's permitted tooling environment; otherwise report the exact prerequisite. Do not install comparison dependencies during findings-only review.

Exit codes: `0` match, `1` difference above threshold, `2` could not run (a missing file, an unreadable image, bad arguments). **A `2` is not a pass.**

Two thresholds; failing either one fails. `--threshold` (default 0.02) is the share of differing pixels in the whole image. `--max-cluster` (default 0.25) is the share in the worst cell of a 12×12 grid, so one wrong button cannot hide under the global number. `--shift` (default 2 image pixels — one logical pixel) absorbs up to one logical pixel of misalignment, such as anti-aliasing and sub-pixel text placement; a larger offset shows red, and how much of the screen it covers decides whether it fails — a small element can stay under the thresholds, so read the diff image. Each match compares the complete RGB color against a nearby pixel within channel tolerance; channel ranges from different neighbors are not combined. Calibrate expectations on the actual design and Flutter capture rather than assuming a universal renderer error rate.

A mockup's fake status bar or home indicator is not part of the screen — exclude it with `--ignore-region X,Y,W,H` in image pixels (a 44pt top bar is `0,0,750,88`). Never raise a threshold to make a screen pass.

## Read the diff

The output is the capture, faded, with differing pixels in red. The script also prints the bounding box of all differences and the densest cell — read those first, then open the image. Open it on a PASS too: a missing or extra element can stay under both thresholds.

- **Red toward the end of Latin text lines whose start lines up** — check font loading, weight, tracking and scaling first. If those match, renderer differences can remain; establish that cause from the actual captures instead of treating every text mismatch as unavoidable.
- **A whole element in red, nothing beside it** — missing from one picture or extra in it.
- **Everything shifted up or down by a status bar's height** — the two pictures disagree on the safe area. The golden harness gives 375×812 a phone's 44pt top and 34pt bottom inset; check the screen uses `SafeArea` or `AppScaffold`, and that the reference keeps the prototype's status bar area.
- **The whole block doubled and offset** — a padding, a spacing token or a text size is wrong; everything after it moves.
- **Red outlining one element's box** — its size, radius or border token.
- **A solid red block over one element** — a wrong color token, or a missing opacity.
- **Red everywhere, evenly** — check both capture profiles and image dimensions before changing the code.
- **Letters with a different shape entirely** — the font is not loaded. Check the [capture readiness](../golden-tests/references/capture.md#capture-readiness) report, `pubspec.yaml` and the golden harness before touching the widget.

## The loop

1. Capture both pictures.
2. Compare, and read the diff image. With `match`, the list of texts, boxes and icons that are off comes first.
3. Sort what is red into what the code can fix and what it cannot or must not:
   - **The code cannot fix** a renderer difference whose cause has been verified after checking typography and capture setup.
   - **The code must not fix without revisiting the decision** a difference from an agreed scale-preserving mapping (a 28px padding built as 24, a 26px title built as 24). Follow the early design decision: exact-source authorization permits measured role tokens, never presentation literals.
4. Something the code can fix is left: fix it, never the reference. Each round carries every fix whose cause you know; a guess rides along with them, never alone. Capture the screen again and look at the golden first — a change that moved nothing needs no compare round. Then compare again.
5. Only the other kind is left: stop — whether or not the numbers pass. A PASS with red the code can fix still in the image (a box, an icon or a text placed wrong) goes on to step 4. After four rounds, only fixes whose cause you have established from evidence continue: no more guesses, and no assuming a renderer limitation. Correct missing fonts and wrong capture profiles, or report them as verification blockers. Report the numbers, what is still red and why, and list the off-scale values as the user's decision — add tokens through `flutter-app-theme`, or snap the design to the scale.

A size mismatch stops the script: rescaling one image to fit the other buries the real defect under edge noise. Check the agreed viewport and DPR on both captures. `--allow-resize` is for a rough look only, never verified evidence.

## After it matches

For comparison-only work, stop with the source/Flutter/diff artifacts, measurements and inspection report. Do not promote a regression baseline, generate regression variants or start fixes unless that additional work is authorized.

For authorized design implementation that used the golden harness, or in a project that already keeps goldens of these screens, after the source comparison and PNG review pass, use `golden-tests` and its [coverage/handoff contract](../golden-tests/references/coverage-handoff.md) to preserve prior baselines, promote eligible inspected candidates and pass the ordinary regression check without `--update-goldens`. Compare each design-backed variant against its own reference; the others establish regression coverage only. Do not finish with candidates alone or treat a skipped/empty regression suite as a pass. Commit only when authorized. Later baseline updates need an intentional UI change and inspection of every changed PNG.

## What this does not catch

Each comparison covers one captured state, size and skin. Add the required coverage rows and `golden-tests` variants; static snapshots alone do not prove scrolling, animation, keyboard interaction or accessibility behavior. Passing is a floor, not a ceiling. The widget tree itself comes from `html-to-widget` or `figma-to-widget`.

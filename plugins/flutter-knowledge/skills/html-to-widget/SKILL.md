---
name: html-to-widget
description: Use to build, plan or update Flutter screens/components from HTML/CSS or `.dc.html` boards of Claude Design, including existing-screen UI refreshes that preserve logic. Accepts an HTML path and optional screen selection; no slash command required.
---

# HTML to Widget

## Invocation

`/html-to-widget <html-design-path> [screen or task]`

Read `$ARGUMENTS` as the HTML source path followed by optional screen selection or task instructions. On harnesses that pass invocation text without substituting `$ARGUMENTS`, read the text following the skill name instead.

```text
/html-to-widget ./design/login.html
/html-to-widget "~/designs/My App/prototype.html" build the login screen
```

Treat a quoted path as one argument. Resolve relative paths from the current project directory, expand a leading `~/` to the user's home directory, and verify the file exists and is readable before opening it. Treat the path as data, not shell code. Use this explicit source throughout extraction, implementation and visual verification; do not substitute another HTML file found in the repository. An HTTP(S) design URL can also be supplied in place of the path.

If the argument is omitted, use an unambiguous HTML source already supplied in the current request or conversation; otherwise ask for its path. If the supplied path is missing or unreadable, report that exact path and request a correction. For a single-screen HTML file, proceed with implementation. For a multi-screen prototype, use the requested screen/task or established scope; if neither selects a scope, ask which screen to build before implementing the whole prototype.

The package mechanics in the examples follow the project's `.flutter-knowledge/config.yaml` ([contract](../flutter-init/references/configuration.md)); the conventions and names stay the same.

Natural-language requests use the same route as this command. For an existing screen, follow [natural-language design updates](../flutter-knowledge/references/design-work.md#natural-language-design-updates): resolve its known source, inspect and preserve its logic, modify the existing UI and verify against the updated HTML. The user need not provide a selector, name the specialist skills or repeat a source path that is already unambiguous.

The failure mode this prevents: eyeballing a screenshot of the prototype, or copying pixel positions, and rebuilding it with `Stack`, fixed sizes and literal colors. The CSS already says how the layout behaves — flex direction, gaps, growth, alignment. Read it and map it.

## Task route

Follow the [task workflow](../flutter-knowledge/references/workflows.md): resolve source/scope, apply its core readiness gate for implementation, build a requested single screen without unnecessary planning, and continue through every screen for explicit whole-app implementation. Whole-app planning uses the [shared design briefs](../flutter-knowledge/references/design-briefs.md) and does not create configuration/core or require Flutter tooling. This skill owns source inspection; convention skills own implementation and `visual-verification` owns source comparison.

For requested whole-design theme/asset preparation, use [set-theme-from-html](../set-theme-from-html/SKILL.md) after its readiness handoff and before building screens; a manual `/flutter-core` step is not required. Read its mapping report and import evidence in `.flutter-knowledge/design/` and validate source freshness; prepared tokens/assets do not establish screen fidelity or replace current project API inspection. Single-screen work retains its scoped route.

## Reusable source inputs

Before repeating source extraction, check the [source/profile cache](../visual-verification/references/design-cache.md) and reuse only what it validates for the exact screen, state, profile and current dependencies; unknown freshness is a miss. Current source facts override stale briefs; report disagreements. Cached facts never replace live project API/component discovery, token decisions, current Flutter captures or comparisons.

## Read the design with one command

```bash
python3 "<skill-directory>/scripts/capture_html.py" <page.html> <more.html> --size 390x844 --out design/reference
```

It answers what one would read the HTML for, so start with it. `--size` is the design's viewport: 375x812, or the inner size of the device frame the prototype draws. It prints the layout of each page, one line per element, with sizes that already hold the padding and border and with the text styles the browser computed. Then come the fonts, text styles, colors, radii, shadows and gaps of all the pages together, each with the project's own token of that value, or `new` where there is none. Last, it tries each phone page on a 320×568 phone with the text 1.3 times as large and names what no design shows: a text that runs out of its box, lies under something or is cut off. These choose the layout, so decide them before the code: what scrolls, what wraps, what stays on one line. It also writes:

- `<page>.png` and `<page>.json`, the reference picture and its texts, boxes and icons, for [`match`](../visual-verification/SKILL.md#the-two-pictures), which gives the app the safe area of that phone: 47 at the top and 34 at the bottom at 390x844;
- `<page>.html` with what it uses, when the page lay outside of the project: the source of the design, for its next change;
- `icons/`, every inline SVG as a file `flutter_svg` can draw;
- `symbols-<weight>.ttf`, a small font with the characters, such as `→` and `★`, that the design's font lacks.

Read the HTML itself only for what its scripts do and for what the layout leaves out, such as an animation. Measuring elements, extracting icons or drawing symbols with a script of your own repeats this command.

**Boards of Claude Design** (`.dc.html`) know their own size, so leave `--size` out. Given their folder, the command lists the boards by page, with their size, their states and where they lead; `--page <name>` keeps to one page of a large canvas. `--states` takes a board in each of its states and prints a state as its difference from the first one, `--props step=wrong` takes it in one.

Prototypes are often one file with many screens switched by JS. Take each screen and state with the call that shows it, one per command: `prototype.html --run "openSheet()" --name trips_sheet`. If you only have a screenshot, say so before starting: every value read off pixels is a guess. Ask for the HTML.

A state that needs real clicks or typing, a single element, and content outside the screen such as a drawer handle or an app shell need `scripts/layout-tree.js` in a browser you drive. [source-extraction.md](references/source-extraction.md#the-layout-script) has its calls, and what to read for foundation extraction or whole-app planning: computed themes, embedded fonts, motion and component states.

## The mapping

| CSS | Flutter |
|---|---|
| `display: flex; flex-direction: column` | `Column` |
| `flex-direction: row` | `Row` |
| `gap` | `VerticalSpace(tokens.space.x)` / `HorizontalSpace(tokens.space.x)` between children |
| `padding` | `EdgeInsets` with `tokens.space`; the screen's side padding is `tokens.space.screenH` |
| `justify-content` | `mainAxisAlignment` (`space-between` → `spaceBetween`, `flex-end` → `end`) |
| `align-items` | `crossAxisAlignment` (`center`, `stretch`, `flex-start` → `start`) |
| `flex: 1` / `flex-grow` | `Expanded` (`Flexible` when it may also shrink) |
| `width: 100%` inside a column | `CrossAxisAlignment.stretch` |
| `max-width` | `ConstrainedBox(constraints: BoxConstraints(maxWidth: …))` |
| `flex-wrap: wrap` | `Wrap` |
| `display: grid` | `GridView` (`SliverGrid` inside a scroll view) |
| `overflow: auto` / `scroll` | `SingleChildScrollView`; repeated rows → `ListView.builder` |
| `position: absolute` | `Stack` + `Positioned` — only where boxes overlap. A `Stack` is only as large as its children that are not `Positioned`, so put one that fills the screen in `SizedBox.expand`; without it, a sheet held at the bottom ends where the map ends |
| A button or bar held at the bottom (`fixed`, `sticky`, or `absolute` with `bottom`), also with a fade behind it or on a panel over a map | `AppScaffold(bottomNavigationBar: …)`, a parameter you add when the wrapper lacks it. A snackbar then shows above the button instead of covering it. Inside a modal sheet: the last child of a `Column` under an `Expanded` with the scrolling content. The fade goes over the end of that content, whose bottom padding is the fade's height. A `Positioned` button needs a guessed padding instead, and with large text it hides what the user came to read |
| `border-radius` / `overflow: hidden` | `tokens.radius.<step>` / `ClipRRect` with it |
| `box-shadow` | `tokens.elevation.low` / `.high` |
| `border: … dashed` / `dotted` | Flutter draws only solid borders: a `CustomPaint` with a `foregroundPainter`, because a `painter` lies under the child's fill. A browser's dash is twice as long as the border is wide, and its gap as long as it is wide |
| `color`, `background` (`var(--…)`) | `tokens.skin.<slot>` |
| `font-*` | `tokens.text.<style>` + `.copyWith(color: …)` |
| `transition`, `@keyframes` | `tokens.motion` |
| `<button>`, `<input>`, `<img>`, `<svg>` | the project's core button, input and image widgets |
| `line-height: normal`, `letter-spacing: normal` | `height: kTextHeightNone` and `letterSpacing: 0` in the text style. Left out, both come from the theme's body text, 1.43 and 0.25 in Material 3 |
| A symbol typed as text (`★`, `✓`, `→`) that the design's font has no glyph for | the `DesignSymbols` font the command wrote, in the `fontFamilyFallback` of the design's text styles. A phone would take it from another font than the browser did, and its width decides where the text after it starts |
| An `<input>`'s `height` / `min-height` | the core text field's vertical content padding, (height − line height) ÷ 2, as a spacing step like any padding. `InputDecoration.constraints` lays out at that height but paints the fill and border only around the text |
| Repeated sibling markup | one item widget + `ListView.builder` |
| Class variants (`.btn--primary`, `.btn--ghost`) | one widget with a parameter |
| A class or `display: none` toggled by JS | a cubit state, rendered with `BlocBuilder` |
| `:disabled` / `:active` / `:hover` | `onPressed: null` / the pressed state / nothing on touch |

## Rules

**Flex first.** Flex and normal flow become `Row` and `Column`. `Stack` only where boxes overlap — a badge on an avatar, a sheet over a map — and not for a button held at the bottom, which has its row above. Check `x`/`y`/`w`/`h` before reaching for one.

**Never hardcode the viewport.** 375 is the artboard, not the screen. Fixed sizes only for things fixed on every screen: an icon, an avatar, a dot. The same goes for its height: a sheet that starts 300 px down an 812 px artboard starts at that share of the screen's height, or a small phone has no room left for its content.

**Every value goes through a token.** The command names the project's tokens beside each color, size, radius and shadow; of several with one value, take the one whose role fits. List what is `new` and report it before writing code; `flutter-app-theme`'s "When a value becomes a token" decides whether each one is built with the nearest step or added as a token.

**Reuse before building.** A button, input, chip or sheet in the prototype is almost always a core widget already. Search by role in `lib/core/widgets/<role>/` (`class .*Button`), not by the name you expect.

**Change a core widget only through a parameter.** A core widget's look is every screen's look. Reusing a wrapper reuses its API and behavior, not its current look. When the design needs one to look different here — a height, a padding, a line height, a title size or weight — first use an existing parameter or token; otherwise add an optional parameter or named variant whose default keeps today's output exactly, fed by a source-backed token, and pass the new value from this screen. No raw literals in the screen, no changed defaults, no regenerated core, theme or config; an additive opt-in is not a rewrite, and other consumers' existing tests and captures stay unchanged. Only a request that names the file or forbids shared-component edits blocks it: report DIFF / NOT VERIFIED with the wrapper, parameter and measured residual, never PASS. When the core widget is broken — an overflow, a crash — fix it, and name the fix in your report.

**Skip the mockup chrome.** A fake status bar, notch, home indicator or device frame is not part of the screen; `AppScaffold` and `SafeArea` handle the real ones.

**Text is never a literal.** Content goes through `LocaleKeys` (missing keys via `add-translation`), style through `tokens.text`. The one exception is a design with no API yet: its sample content (names, prices, dates, list rows) is a literal in the widget that shows it, with no fake model, data source or sample-data list — follow [design-only screens](../flutter-screen-ui/SKILL.md#design-only-screens-no-api-yet).

## Example

```css
.summary { display: flex; flex-direction: column; gap: 12px; padding: 16px 20px;
           background: var(--surface); border-radius: 20px; box-shadow: var(--shadow-low); }
.summary .row { display: flex; align-items: center; }
.summary .label { flex: 1; font: 600 15px/20px var(--font-text); color: var(--text-primary); }
.summary .btn--primary { width: 100%; }
```

```dart
class SummaryCard extends StatelessWidget {
  const SummaryCard({super.key, required this.total, required this.onSave});

  final String total;
  final VoidCallback onSave;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final label = tokens.text.headingSm.copyWith(
      color: tokens.skin.textPrimary,
    );
    return Container(
      padding: EdgeInsets.symmetric(
        vertical: tokens.space.lg,
        horizontal: tokens.space.xl,
      ),
      decoration: BoxDecoration(
        color: tokens.skin.surface,
        borderRadius: tokens.radius.card,
        boxShadow: tokens.elevation.low,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(child: AppText(LocaleKeys.x_total.tr(), style: label)),
              AppText(total, style: label),
            ],
          ),
          VerticalSpace(tokens.space.md),
          PrimaryButton.expand(text: LocaleKeys.common_save.tr(), onPressed: onSave),
        ],
      ),
    );
  }
}
```

`headingSm` stands for whichever text style is 600 15/20 in the project; each step is the token whose value equals the px value.

Apply the [early design decision](../flutter-app-theme/SKILL.md#early-design-decision) before committing to unmatched mappings.

## Source handoff

1. Run the command for every screen, sheet, dialog and state in scope.
2. Where the page has content outside the screen, run `captureComposition` against the real capture boundary and carry what is visible into the plan.
3. Match every value to a token; report unmatched and off-scale values before writing code.
4. Mark which nodes are existing core widgets and find each one.
5. For a flow of several screens with an API, write down [the way through it and its cases](../flutter-testing/SKILL.md#before-the-code-the-whole-picture) now, while no code has decided them yet.
6. Return source facts and reusable-component mappings to the selected workflow. Planning records these in briefs; implementation invokes the mapped convention skills and finishes with per-screen visual verification. Do not write Dart during planning.

## Common mistakes

- A `Container` for every `div`. One `Container` holds padding, color, radius and shadow together; a `div` that only groups children is the parent `Column` or `Row`.
- One enormous `build()`. Split where the HTML repeats markup or names a component.
- Copying the computed height of text, or of a box that holds text. Heights come from content; fixed heights clip at larger text scale.
- A new widget per CSS class. Classes that only change color or size are parameters of one widget.
- Turning a child's `margin` into `Padding` on it. Space between siblings is a `VerticalSpace` or `HorizontalSpace` in the parent.

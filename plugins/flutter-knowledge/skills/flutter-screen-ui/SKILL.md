---
name: flutter-screen-ui
description: Use before writing Flutter screens, bodies, widgets, sheets, dialogs or forms; applies shared wrappers, localization, navigation and design tokens. External HTML/Figma designs use their source-reader skill.
---

# Flutter screen & UI

The package mechanics in the examples follow the project's `.flutter-knowledge/config.yaml` ([contract](../flutter-init/references/configuration.md)); the conventions and names stay the same.

Related skills: `add-translation` whenever a needed `LocaleKeys` entry is missing, `flutter-state-management` for the cubit the UI reads, `flutter-routing-di` for where the `BlocProvider` lives, `flutter-feature-structure` for where widget files go, and `html-to-widget` when the UI must match an HTML prototype (or `figma-to-widget` for Figma; `flutter-app-theme` owns token decisions).

**These conventions are the source of truth.** Existing codebases may be old and inconsistent: where legacy code contradicts this skill, follow the skill and don't copy the legacy pattern.

## Screen composition

The Bloc API names in this section describe the default implementation. Another configured backend must provide the same route-owned state owner, Screen effects and Body rebuilding through its own verified APIs; it does not change the widget/file split.

- Screens are `StatelessWidget` and contain no `BlocProvider` — the provider is supplied by the route `case` in `app_router.dart`. The only reason to use `StatefulWidget` for a screen is when the widget itself owns a native resource a cubit can't hold (e.g., a `MapController`); a fetch in `initState` is not one, because the fetch belongs in the cubit constructor.
- **The screen file is a thin shell, split from its content.** The `<Screen>` widget's only job is: wrap `BlocListener` (for one-off side effects — snackbars, navigation, dialogs) around an `AppScaffold` whose `body` is a separate `<Screen>Body` widget. All the actual display logic — `BlocBuilder`, layout, child widgets — lives in `<Screen>Body`, in its own file under the sibling `ui/widgets/` dir. This split is consistent across every screen: the body widget is always named `<Screen>Body` (e.g. `EditProfileBody`, `OrderHistoryBody`) — never named after its content (`EditProfileForm`, `OrderHistoryList`, ...).
- `BlocListener` always lives in the `<Screen>` file, wrapping the `AppScaffold` — never inside the `Body` widget, and never omitted: a screen that only fetches has an empty one, `listener: (context, state) {}`, ready for its first action. A listener that treats one failure differently branches on the data layer's named getter (`state.failure.isUnauthorized`), never by comparing `apiStatus` or `statusCode`.
- **A failure shows in one place, and the request decides which.** When a fetch fails (a GET for data the screen shows), the Body shows it where that data would be: `AppErrorWidget` with a retry and no snackbar, or the user reads the same message twice. A small value fails in its own place too: a button that shows a count says that it did not load and offers a retry, because a label that just leaves the number out hides the failure. When an action fails (a request that sends data, such as add, edit or delete), the listener shows a snackbar and the content stays: only a button that shows the action's loading rebuilds on that failure. A listener hears nothing once its screen or sheet is closed, and then a refusal reaches nobody and the same action is sent again. So a place stays open while its action is on its way: `PopScope(canPop: state is! AddXLoadingState)`, with `Navigator.maybePop(context)` behind its back button, because `context.pop()` goes past a `PopScope`, and `enableDrag: false` for a sheet. The choices it sends are locked as long, or the screen names another one than was sent. Or the state owner of the screen behind runs the action, and that screen shows how it ended.
- **What is already known stays while the rest loads.** The loader, and a failure after it, take the place of the data they stand for and nothing else. A heading, a map, the question the screen asks or the choice the user just made (pass it along in the route's arguments) is there from the first frame, outside the `BlocBuilder` that waits. A blank page with a spinner looks as if that choice were lost.
- **The `<Screen>` also owns the `AppScaffold`/`GlobalAppbar`** — the `Scaffold` shell, its app bar, and its `body:` slot are all built once in the `<Screen>` file. `<Screen>Body` is only ever the *content* passed into that `body:` slot: it returns bare content (a `Column`, `ListView`, loading/error switch, ...), never its own `Scaffold`/`AppScaffold`/`GlobalAppbar`. Building a second scaffold or app bar inside the `Body` is a real bug, not a style nit — it means the app bar rebuilds on every state emit instead of staying put, and the screen effectively has two scaffolds.
- **Every `BlocBuilder` declares `buildWhen`**, naming exactly the state types that should trigger a rebuild — a bare `BlocBuilder<XCubit, XState>` with no `buildWhen` rebuilds on every emit, including states this widget doesn't care about. `BlocListener` does not need a matching `listenWhen` by default — only add one if the listener would otherwise fire for states it shouldn't react to.

```dart
class XScreen extends StatelessWidget {
  const XScreen({super.key});

  @override
  Widget build(BuildContext context) => BlocListener<XCubit, XState>(
        listener: (context, state) {
          if (state is DeleteXFailureState) {
            context.showErrorSnackBar(state.failure.message);
          }
        },
        child: AppScaffold(
          appBar: GlobalAppbar.main(titleText: LocaleKeys.x_title.tr()),
          body: const XBody(),
        ),
      );
}
```

```dart
// ui/widgets/x_body.dart
class XBody extends StatelessWidget {
  const XBody({super.key});

  @override
  Widget build(BuildContext context) => BlocBuilder<XCubit, XState>(
        buildWhen: (previous, current) =>
            current is GetXLoadingState ||
            current is GetXSuccessState ||
            current is GetXFailureState,
        builder: (context, state) => switch (state) {   // bare content — no Scaffold/AppScaffold/GlobalAppbar here
          GetXSuccessState() => XList(),
          GetXFailureState(:final failure) =>
            AppErrorWidget(message: failure.message, onRetry: context.read<XCubit>().getX),
          _ => const AppLoader(),
        },
      );
}
```

## Reuse and asset discovery

Read the config's discovered locations and real project contracts. Before creating a component or falling back to a raw widget, search by role/suffix, then by the request's nouns, then in shared and feature widget/component locations. Read the found API and report whether reuse, a parameter extension or a separate component fits. A saved component inventory or one failed exact-name search is not evidence that nothing exists.

Use the target asset helper constants (`AppAssets` in `core/helpers/app_assets.dart`, or its existing equivalent) in presentation callers. Before referencing an asset, verify the literal file or supported resolution variant and its pubspec declaration; inspect dynamic/constants-based paths rather than inventing them. Keep the existing loader and package selection. Discovery supplies search locations, not permission to adopt observed naming that conflicts with these conventions.

Invoke `flutter-accessibility-rtl` for user-facing semantics/direction/text scaling and `flutter-responsive-layout` for constraint/overflow work. Invoke `flutter-performance` for relevant lists, images, animation cost or expensive builds. These add implementation responsibilities without changing Screen/Body, ownership or token rules.

## UI conventions

**Widget structure**: every extracted widget is a separate `StatelessWidget` class in its own file, never a method (`Widget _buildHeader()`): a method can't be `const`, reused or rebuilt on its own. One widget class per file, except the ordinary/sliver spacing family in `core/widgets/layout/space_widgets.dart` (see [core API contracts](../flutter-core/references/core-contracts.md#core-api-alignment)). The main screen widget lives in `ui/`; every section/child widget lives in its own file under the sibling `ui/widgets/` dir and gets imported. A widget used by two or more screens of the same feature lives in the feature's `presentation/widget/`; one used across features lives in `lib/core/widgets/<role>/` (see `flutter-feature-structure`). Name each widget file/class clearly and simply after what it renders (e.g. `order_summary_card.dart` → `OrderSummaryCard`, not `widget1.dart` / `CustomWidget`). Keep UI files under ~150 lines — split into section widgets when they grow. Prefer `StatelessWidget`; use `StatefulWidget` only for pure UI controllers (`AnimationController`, `TabController`). Bottom sheets / dialogs are `StatelessWidget`s that take the cubit as a constructor parameter — the opening screen reads the cubit once, passes it down, and wraps the sheet in `BlocProvider.value(value: cubit, …)`.

Splitting into a file is for genuine sections — a form, a card, a list item, anything with its own layout or composition. Don't extract a widget file for a trivial single-line wrapper around one core widget (a lone `AppTextField`, a lone `PrimaryButton` with nothing but an `onPressed`) — write it inline as a widget expression in the parent instead; a dedicated file for it is ceremony without payoff. The line is composition: if a "widget" is just one core-wrapper call with static args, inline it; extract it once it has its own logic, layout, or is reused elsewhere.

**Threading data to child widgets**: only two kinds of widgets take data via constructor parameters — the `<Screen>Body` (via `BlocBuilder`) and true leaf/item widgets (e.g. a list row). Intermediate structural widgets (a list wrapper, a section container) should read the cubit directly via `context.read<XCubit>()` rather than having its data threaded through as a constructor argument one layer at a time. Write such a child without `const` where it is used (`XList()` above): Flutter does not rebuild a child that is the same `const` widget as before, so after a delete, a clear or a new search the old rows would stay on the screen. Keep the cubit reference itself, and read its fields off that reference at each use site — `final cubit = context.read<XCubit>(); ...cubit.items.length... cubit.items[index]...` — rather than extracting a field into a separately-defaulted local (`final items = cubit.items ?? const [];`); the local copy can drift from the live cubit field and adds a redundant fallback. Leaf/item widget constructors take plain primitive values (`String id, String status, DateTime date, ...`), never the whole model object — passing the model directly couples the widget to that specific type and makes it unusable anywhere else; primitives keep it reusable.

**Static-only helper classes** (`EndPoints`, `RoutesStrings`, `AppFonts`, `AppAssets`, and similar constants holders) are declared `sealed class X { ... }` — never add a private constructor (`X._()`) to block instantiation; `sealed` already prevents it.

**Snackbars**: show them through the `BuildContext` extension in `lib/core/helpers/extensions/snackbar_extensions.dart` — `context.showSnackBar(message)` for notices, `context.showErrorSnackBar(message)` for failed actions — never call `ScaffoldMessenger.of(context).showSnackBar(...)` directly in feature code. Mirror whatever extension name the project already uses if it differs.

**Field actions**: `AppTextField.textInputAction` is a required constructor argument; every caller passes it: `TextInputAction.next` between fields, `TextInputAction.done` on the last, and `TextInputAction.newline` in a multi-line field, where either of the others takes over the Return key and the user can't start a new line. If the project's `AppTextField` has no `textInputAction` parameter, or has it as optional, make it a required `final TextInputAction textInputAction;`, pass it to the inner text field, and update every existing caller in the same change — this core change is part of the task, not optional. Never leave a field without it because the wrapper lacks it.

**Form validation**: check for an existing shared validators helper (e.g. `AppFormValidations` in `lib/core/helpers/`) before writing a field's `validator:`. If one exists, use its static validators (email, phone, password, username, ...) instead of an inline validation closure — this keeps validation rules (and their `LocaleKeys` messages) consistent across every form in the app. Only write an inline validator when the field doesn't match any case the shared helper already covers. A field for numbers also takes the [digits of an Arabic keyboard](../flutter-accessibility-rtl/SKILL.md#direction-and-text).

**Localization**: every user-facing string (in `AppText`, `PrimaryButton.text`, `GlobalAppbar.titleText`, dialog messages, snackbars, validator messages, etc.) uses the configured generated/localized accessor (`LocaleKeys.<group>_<key>.tr()` for `easy_localization`: the feature's group, or `common` for shared strings), never a raw `'...'` literal, which would show the same text in every language. If a needed key doesn't exist, invoke the `add-translation` skill (via the Skill tool, or tell the user to run `/add-translation`) which adds the key to the right group (or flat, mirroring a flat project) in both `assets/translations/ar.json` and `en.json` in sync, writing the English and the Arabic itself. Exceptions: debug-only strings (`talker` logs), asset paths, hex colors, route names, regex patterns — anything not shown to the user — and the sample content of a design-only screen (below).

**A line made of several values** (`Lina M. · 3 orders`) is one key with a placeholder for each, never `'$name · $orders'` in Dart, so that the translation decides their order: `"customerLine": "\u2068{name}\u2069 · {orders}"`, in both files. The marks `\u2068` and `\u2069` go around a name, a place or a code. In Arabic it is often still in Latin letters, and without them the number after it is drawn on its far side, away from its own word. When the parts have different styles, each `TextSpan` has its own key and the marks stay.

**A date or a time** follows the language too: `(DateFormat('EEE d MMM', context.locale.languageCode)..useNativeDigits = false).format(date)`. `easy_localization.dart` exports `intl`, so `DateFormat` needs no package or import of its own. Without `useNativeDigits = false` Arabic shows ٩ beside the 9 of the app's other numbers, and a raw `2027-01-04` reads backwards in an Arabic line.

## Design-only screens (no API yet)

When the task gives a design but no API, endpoint or data contract for a screen, build the UI only. This applies whether or not the request says "no API": a design, mockup or screenshot with sample content and no real contract is design-only. It also applies when the request or brief hands you sample data, or asks for mock, dummy, fake, placeholder or sample data to fill the screen. The design's sample content stays static, written directly in the widgets that show it, until the real logic arrives. Do not invent a data structure for it: the API brings its own, and a guessed one has to be untangled later.

- **No fake data layer.** Create no `data/` dir, no `XModel`, no `XParams`, no remote, local, fake, mock or in-memory data source, no repository, no `EndPoints` entry and no DI registration for any of them — not for "sample", "placeholder", "dummy" or "seed" data either.
- **No sample-data objects anywhere.** No `List`/`Map`/record/class/enum holding sample items, no constants file of sample values, no JSON/asset file of sample data, no sample-data fields or getters on a cubit, no `logic/helpers/` builder for them, no `ListView.builder` or `.map` over a made-up list, no `Future.delayed` fake loading.
- **Sample content is a literal in the widget that displays it.** A name, title, price, date, count, status, avatar or image the API will later supply is written right where it renders: `AppText('Ahmed Ali', style: tokens.text.bodyMd)`. It does not go in the translation files.
- **Repeated rows repeat in the widget tree.** Build one row widget that takes primitive parameters (`TripRow({required this.title, required this.date})`) and write one call per row the design shows, each with its literal values: `TripRow(title: 'Cairo', date: '12 May')`, `TripRow(title: 'Dubai', date: '3 Jun')`.
- **UI copy is still localized.** Screen titles, section headers, button labels, hints, empty/error messages and other fixed text that stays after the API arrives go through `LocaleKeys` as usual. Only the sample content the API will replace is a literal.
- **A cubit only for UI interaction state.** If the design has a selected tab or chip, a toggle, an expanded section or form fields, the screen gets its cubit and state for that, with no data fields and no fetch. A screen with nothing to interact with gets no cubit, and its route has no `BlocProvider`.
- **Wiring the API later replaces the literals.** When the API or logic arrives, build the data layer and cubit from the real contract (`flutter-data-layer`, `flutter-state-management`), then replace each literal with the model field it stands for and replace the repeated row calls with a builder over the cubit's list. Delete every sample literal; keep the widget tree, row widgets and styling.

**Widgets — use the core wrappers from `lib/core/widgets/` instead of raw Flutter widgets**:
- `AppText(...)` instead of `Text(...)`
- `AppScaffold(...)` instead of `Scaffold(...)` for screen scaffolds
- `GlobalAppbar(...)` instead of `AppBar(...)` — has `.main` / `.sub` named constructors
- `VerticalSpace(n)` / `HorizontalSpace(n)` instead of `SizedBox(height:/width:)` for spacing; sliver variants `SliverVerticalSpace` / `SliverHorizontalSpace`. A place that stays empty is `const SizedBox.shrink()`. Prefer spacing widgets over `Padding` wrappers between `Column`/`Row` children.
- `PrimaryButton(...)` (with `.expand`) and `SecondaryButton(...)` for buttons; `AppTextField(...)` for inputs
- `AppLoader(...)` for loading states; `AppErrorWidget(...)` for failure states. Then see [each of them](../flutter-knowledge/references/dart-mcp.md#the-states-of-a-screen) in the running app
- `AppNetworkImage(...)`, `AppSvgImage(...)`, `AppAssetsImage(...)` for images
- `AppContainer(...)`, `AppDivider(...)`, `AppShimmer(...)`, `AppListTile(...)`, `AppDropDown(...)`, `AppInkWell(...)`, `AppRefreshIndicator(...)`, `AppDialog(...)`, `LabeledContainer(...)`, `HorizontalPadding(...)` as needed
- Core widgets are grouped by role (`animation/`, `buttons/`, `inputs/`, `text/`, `layout/`, `sheets/`, `feedback/`, `errors/`, `images/`, `indicators/`, …) — check the folder for what you need (`AppAnimate`, `TapBounceEffect`, `PaginationWidget`, `BottomSheetContainer`, …) before writing a new widget. Animation timing (durations, curves, springs, stagger delays) comes from `context.tokens.motion` — invoke the `flutter-app-theme` skill before writing an animation.
- **Fallback when a wrapper is missing**: before using a wrapper, check that it exists in the project's `lib/core/widgets/`. If the project has no wrapper for what you need (or has no `lib/core/widgets/` at all), use the raw Flutter widget (`Text`, `Scaffold`, `AppBar`, `SizedBox`, ...). Do not import a wrapper that is not in the project, and do not create a new wrapper unless the user asks for one.

**Design-widget imports**: Flutter 3.50 moved Material and Cupertino out of the SDK. If `pubspec.yaml` declares `material_ui`, every file imports `package:material_ui/material_ui.dart` (it re-exports `widgets.dart`); if it declares `cupertino_ui`, Cupertino code imports `package:cupertino_ui/cupertino_ui.dart`. Otherwise keep `package:flutter/material.dart` / `cupertino.dart`. Examples in these skills use the SDK import, so swap it when the project uses the packages. Never mix the two in one project: a `ThemeData`, `ColorScheme`, `TextTheme` or `MaterialLocalizations` from one is a different type from the other, so code compiles against one and fails against the other. Migrating an older project is its own task, done only when the user asks: follow [the material_ui migration](references/material-ui-migration.md).

**Widget previews** — only when the user asks: follow [widget previews](references/widget-previews.md).

**Design tokens — every color, text style, gap, radius and shadow is read through `context.tokens`** (`lib/core/theme/app_tokens.dart`). Take it once at the top of `build` (or of a `BlocBuilder` builder) and read the group you need:

```dart
@override
Widget build(BuildContext context) {
  final tokens = context.tokens;
  return Container(
    padding: EdgeInsets.all(tokens.space.lg),
    decoration: BoxDecoration(
      color: tokens.skin.surface,
      borderRadius: tokens.radius.card,
      boxShadow: tokens.elevation.low,
    ),
    child: AppText(
      LocaleKeys.x_title.tr(),
      style: tokens.text.headingSm.copyWith(color: tokens.skin.textSecondary),
    ),
  );
}
```

- **Colors**: `tokens.skin.<slot>`, never a `Color(0x...)`, `Colors.x` (`Colors.transparent` aside) or `Theme.of(context).colorScheme` in presentation code, because those don't follow a skin change. A missing color is a missing skin slot — invoke `flutter-app-theme` and add it there.
- **Text**: `tokens.text.<style>` — prefer the semantic getters (`headingSm`, `bodyMd`, `caption`, …), never a raw `TextStyle(fontSize: …, fontWeight: …)`. Styles carry no color: add it with `.copyWith(color: tokens.skin.x)`. A different size is a different getter, not a `copyWith(fontSize:)`.
- **Spacing**: `tokens.space.<step>` (`xs`, `sm`, `md`, `lg`, `xl`, `xxl`, `xxxl`; `screenH` for the screen's horizontal edge) — `VerticalSpace(tokens.space.sm)`, `EdgeInsets.all(tokens.space.lg)`, `padding: tokens.space.screenH`. No spacing argument is ever a number literal, `0` included. When only some sides have padding, name just those sides: `EdgeInsetsDirectional.only(start: tokens.space.lg, end: tokens.space.lg, bottom: tokens.space.lg)` — never `EdgeInsets.fromLTRB(tokens.space.lg, 0, …)` or `fromSTEB` with a `0`.
- **Radii**: `tokens.radius.<step>` gives a `BorderRadius` (`card`, `input`, `button`, `sheet`, `xs` … `pill`); `tokens.radius.<step>Value` gives the `double` for `Radius.circular(...)` and `radius:` parameters.
- **Shadows**: `tokens.elevation.low` / `.high` / `.glow()`.
- Tokens are not `const`: when one lands in a `const` expression, drop that `const`.
- Read `context.tokens` in `build` only — never in `initState`, `dispose`, a `late final` initializer or a cubit (`Theme.of` asserts there). A helper without a `BuildContext` takes `AppTokens tokens` as a parameter.
- **Older project** (no `lib/core/theme/app_tokens.dart`): mirror its own theme classes instead — `context.skin` or `AppColors` for colors, `AppTextStyle` for text, raw numbers for spacing and radii — and invoke `flutter-app-theme` before adding a color, style or token.

**Spacing, padding, and sizing — no `flutter_screenutil` extensions (`.h`, `.w`, `.r`, `.sp`, `.spMin`, `.dm`) in presentation code**, even where existing code uses them. Responsiveness is handled by the design system:
- Gaps, padding and radii come from the tokens above, not `VerticalSpace(8.h)`, `EdgeInsets.all(16.r)` or `BorderRadius.circular(12.r)`.
- Fixed widths/heights that are not spacing (an icon size, an avatar diameter) are plain numbers at the call site.
- The only place `flutter_screenutil` is allowed is inside the theme layer (`AppTypography`). Feature code should not even import `package:flutter_screenutil/flutter_screenutil.dart`.

**General style**: single quotes, `const` constructors wherever possible, `final` locals. No `print` — use the configured logger (`talker` by default). Don't write comments — use self-explanatory names; only comment non-obvious business rules, external constraints, or workarounds.

**Navigation**: `context.pushNamed(...)`, `context.pushReplacementNamed(...)`, `context.pushNamedAndRemoveUntil(name, (_) => false)`, `context.pop()`, `context.popToRoot()` — the `Navigation` extension and `RoutesStrings` both come from importing `lib/core/router/app_router.dart`. Never raw `Navigator.of(context)` calls. The screen that shows the result of a sent request replaces the one that sent it, with `pushReplacementNamed`: after a plain `pushNamed` the filled-in screen is still underneath, and going back lets the user send the same request again. Replace only that screen. The ones before it hold what the user chose, and someone who cancels needs them to try again.

## Design-driven screens

When the UI comes from an HTML prototype, read its values from the computed CSS through `html-to-widget`, not by eye or from a screenshot; `flutter-app-theme` owns token decisions.

After design-driven implementation, invoke `visual-verification` and complete its [per-screen verification contract](../visual-verification/SKILL.md#required-completion-contract) for every affected screen and supplied state in scope. This is part of implementation, including the required golden capture, without a separate test request.

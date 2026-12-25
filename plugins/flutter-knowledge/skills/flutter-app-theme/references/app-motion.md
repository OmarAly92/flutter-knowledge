# `AppMotion` reference

The shape and naming to mirror when you create `lib/core/theme/motion/app_motion.dart` or add a token to it.

**The numbers below are one app's design, not defaults to copy.** Before you write a value, look for this project's own, even when the task mentions no design. Run this in the project's root:

```bash
grep -rlE "transition|animation|@keyframes|cubic-bezier" . --include="*.html" --include="*.css" --include="*.js" --include="*.md" --exclude-dir=build --exclude-dir=node_modules
```

Every duration, curve, offset, scale and stagger the files it names define comes from there, as [Adding a token](../SKILL.md#motion--tokensmotion) describes. Use the numbers below only when it names none, and say so in your report.

```dart
@immutable
class AppMotion {
  const AppMotion();

  static const standard = AppMotion();

  /// Micro interactions: press states, border and color flips on chips
  /// and inputs. Example: a filter chip's border darkening on tap.
  Duration get fast => const Duration(milliseconds: 120);

  /// Standard transitions: fades, background shifts, tab label color.
  Duration get base => const Duration(milliseconds: 180);

  /// Entrances of content blocks. Example: a card appearing in a list.
  Duration get slow => const Duration(milliseconds: 260);

  /// Big springy morphs. Example: the segmented thumb sliding between filters.
  Duration get emphasis => const Duration(milliseconds: 450);

  /// One full sweep of the loading shimmer across a placeholder card.
  Duration get shimmerLoop => const Duration(milliseconds: 1400);

  /// The default deceleration curve — fast start, gentle stop. Pairs with
  /// [fast]/[base] for most transitions.
  Curve get easeOut => const Cubic(0.22, 0.61, 0.36, 1);

  /// The symmetric curve for looping animations. Pairs with [shimmerLoop].
  Curve get easeInOut => const Cubic(0.65, 0, 0.35, 1);

  /// The overshoot curve giving entrances a playful bounce. Pairs with
  /// [slow]/[emphasis] for pops, sheets, and the segmented thumb.
  Curve get spring => const Cubic(0.34, 1.4, 0.64, 1);

  /// How far a fade-up entrance starts below its resting spot.
  double get fadeUpOffset => 10;

  /// The starting scale of a pop entrance. Example: an empty-state illustration scaling in.
  double get popScale => 0.94;

  /// The delay before a single element's entrance starts.
  Duration get entranceLeadIn => const Duration(milliseconds: 60);

  /// The delay before the first item of a staggered group starts.
  Duration get staggerBase => const Duration(milliseconds: 120);

  /// The gap between consecutive items of a staggered group.
  Duration get staggerStep => const Duration(milliseconds: 40);

  /// The entrance delay for item [index] of a staggered group. Pass
  /// `leadIn: false` for a list the user is already looking at.
  Duration staggerAt(int index, {bool leadIn = true}) =>
      (leadIn ? staggerBase : Duration.zero) + staggerStep * index;

  /// The gap between beats of a decorative reveal — slower than a list stagger.
  Duration get revealStep => const Duration(milliseconds: 180);

  /// The delay for beat [index] of a decorative reveal.
  Duration revealAt(int index) => revealStep * index;

  /// Small components reacting to touch: chips, buttons, the segmented
  /// thumb. Example: a list card's press morph.
  Motion get pressSpring => const MaterialSpringMotion.expressiveSpatialFast();

  /// Large surfaces entering. Example: a bottom sheet springing up.
  Motion get surfaceSpring =>
      const MaterialSpringMotion.expressiveSpatialDefault();

  /// Exits and dismissals. Example: a sheet flung closed.
  Motion get exitSpring => const MaterialSpringMotion.standardSpatialFast();

  /// Non-spatial changes: color, opacity, elevation.
  Motion get effectsSpring =>
      const MaterialSpringMotion.standardEffectsDefault();
}
```

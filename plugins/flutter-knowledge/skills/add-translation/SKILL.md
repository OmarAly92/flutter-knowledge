---
name: add-translation
description: Use when adding or changing localized Flutter strings or translation keys; keep English/Arabic resources synchronized and regenerate the configured localization accessors.
---

# Add translation key(s)

For implementation, read the [project configuration contract](../flutter-init/references/configuration.md) once per task before package-specific code. These conventions and names stay fixed; only the package mechanics in the examples follow it.

Argument: `$ARGUMENTS` = key + value, free-form. Examples:
- `login.welcomeBack "Welcome back" "مرحبا بعودتك"` — single key with both translations.
- `welcomeBack "Welcome back"` — English only; place it per the key layout below and write the Arabic yourself.
- empty — derive the keys from the strings the current task needs.

## Key layout

Detect the layout from the existing `en.json` and mirror it:

- **Grouped (new projects, files with any group object):** each feature owns a top-level object named by the camelCase of its folder (`lib/feature/order_details/` → `"orderDetails"`). The group is the feature folder, never the screen: every screen, sheet and dialog under `lib/feature/trips/` — `trip_details_screen`, `edit_trip_screen` — adds its keys to `"trips"` (`trips.deleteConfirmTitle`), not to a new `"tripDetails"` group. In the account-role layout a role feature's group carries its role (`lib/feature/client/home/` → `"clientHome"`), while a `global/` feature's group is its folder (`lib/feature/global/auth/` → `"auth"`). Strings used by more than one feature (Save, Cancel, generic errors, validation messages) live in `"common"`. Keys inside a group are camelCase. In a mixed file, leave existing top-level strings where they are; new keys still go into groups.
- **Flat (existing file with only top-level strings and plural/gender maps):** every new key is a flat camelCase key too, a new feature's included. Add no group, and leave the existing keys ungrouped.

```json
{
  "common": { "save": "Save", "cancel": "Cancel" },
  "login": { "title": "Welcome back", "loginButton": "Login" }
}
```

The easy_localization generator joins nested keys with `_`: `login.title` becomes `LocaleKeys.login_title` (value `'login.title'`). It also emits a constant per group (`LocaleKeys.login`); never call `.tr()` on a group.

## Keep both files in step

**`en.json` and `ar.json` always contain the same keys in the same structure and order**, apart from the [plural forms](#steps) each language needs, so edit both in the same change. A key in only one file makes the other locale show the raw key string and may break `locale_keys.g.dart` codegen.

Every user-facing string gets a key, including a placeholder, a hint and an empty-state line: when its key does not exist yet, add it rather than leaving the string out. The one exception is the sample content of a [design-only screen](../flutter-screen-ui/SKILL.md#design-only-screens-no-api-yet), which stays a literal. Any new `LocaleKeys.xxx` reference in code comes with its key in both JSON files in the same change.

## Configured localization

The steps and generator command below are the easy_localization implementation. For another configured library, preserve key naming and feature grouping where the format nests, complete English/Arabic meaning, collision handling and generated-file ownership; use its actual resource format, accessor and generator from the [localization adaptation contract](../flutter-init/references/package-adaptation.md#localization). Do not create JSON files or LocaleKeys alongside an existing different localization mechanism.

## Steps

1. **Parse the request.** Identify each `(key, en, ar)` triple. Key must be `camelCase` (`loginButton`, `pleaseLoginToContinue`, `enterValidPhoneNumber`). In a grouped file, also pick its group: the owning feature's group, or `common` when the string is shared — reuse an existing `common` key instead of duplicating it in a feature group.

2. **Check for collisions.** Read both `assets/translations/en.json` and `assets/translations/ar.json` and verify the key does not already exist in the target group (or at the top level of a flat file) in either. A new group name must not match an existing top-level key. On a collision, ask the user whether to overwrite or pick a new key.

3. **Write the English and Arabic yourself.** Don't stop to ask the user for translations. If the user supplied a value, use it as given. Otherwise write the English wording, then write a natural Arabic translation of it (Modern Standard Arabic, the same meaning and tone as the English, matching the style of the existing `ar.json` entries). Never put English text in `ar.json` as a placeholder. Names, places and numbers in an Arabic text keep their place with the marks of [a line made of several values](../flutter-screen-ui/SKILL.md#ui-conventions).

   A text with a count is read with `.plural(count)`. Each file lists the forms its language has: English `one` and `other`, Arabic `one`, `two`, `few`, `many` and `other`, since 5 is دقائق and 11 is دقيقة. A form that is left out reads `other`; add `zero`, in both files, only for a text of its own such as `No trips`. `few` and `many` work only when `EasyLocalization` gets `ignorePluralRules: false`; without it every number from 3 on silently reads `other`. With it, English reads `other` for 0 and 2, so check the texts an existing app has there.

4. **Edit both files.** In a grouped file, add the entry inside its group, creating the group object if missing (`common` first, feature groups after it). In a flat file, place it near related keys (e.g., a new validation message near other `*IsRequired` keys). Use the same position in both files. Preserve JSON formatting (2-space indent, trailing comma rules matching the existing file), and leave unrelated entries in their order and format.

5. **Regenerate the keys.** Adding a key includes regenerating `locale_keys.g.dart` — code generation, not a build. If you can run commands and the project's `CLAUDE.md` / `AGENTS.md` does not forbid it, run this from the project root:

   ```
   dart run easy_localization:generate -S assets/translations -O lib/core/l10n -f keys -o locale_keys.g.dart
   ```

   `-O` is the folder that already holds `locale_keys.g.dart` — `lib/core/l10n` in the standard layout. It rewrites only that file, from the JSON; code that uses the new keys then passes `flutter analyze`.

   If you cannot run commands, or the project forbids it, give the user that command, and say that the code using the new keys compiles once it has run. Leave `locale_keys.g.dart` exactly as it is in that case: never write, patch or append constants to it by hand, even though the new `LocaleKeys` references will not compile until the generator runs.

6. **Show usage.** Print a one-liner showing how to use the new key in code, e.g.:

   ```dart
   Text(LocaleKeys.login_welcomeBack.tr())
   ```

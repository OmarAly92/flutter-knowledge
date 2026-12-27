---
name: flutter-state-management
description: Use before writing Flutter state owners, Cubits, controllers, state classes, state naming or lifecycle behavior, using the configured state-management package.
---

# Flutter state management

The package mechanics in the examples follow the project's `flutter-knowledge.yaml` ([contract](../flutter-init/references/configuration.md)); the conventions and names stay the same.

Related skills: `flutter-data-layer` for the repository the cubit calls, `flutter-routing-di` for registering the cubit and passing constructor parameters, `flutter-screen-ui` for how the UI consumes it, and `flutter-testing` when the user asks for cubit tests.

**These conventions are the source of truth.** Existing codebases may be old and inconsistent: where legacy code contradicts this skill, follow the skill and don't copy the legacy pattern.

## State ownership and naming

Keep `XCubit`, `XState`, `_cubit.dart`, `_state.dart`, and the operation-specific names below even when another configured package implements the owner. For Bloc packages, use [the Cubit reference](references/cubit.md). For another backend, apply [the state adaptation contract](../flutter-init/references/package-adaptation.md#state-management) and verify its actual APIs.

- With `flutter_bloc` / `bloc`, use `Cubit` — never event-based `Bloc`. A configured alternative must preserve the same state-owner contract.
- State classes: sealed base class, `final class` variants, field-based equality through the configured mechanism (Equatable with `props` on the default stack). The state file is a `part` of the cubit file: `part 'x_state.dart';` in the cubit, `part of 'x_cubit.dart';` in the state.
- **State naming**: every variant must end with the `State` suffix, and states are **per cubit method**: one shared `XInitialState`, then `<Method>LoadingState`, `<Method>SuccessState`, `<Method>FailureState` for each method (e.g. `GetOrdersLoadingState`), never one generic `XLoadingState` shared by several methods. Failure states carry the `Failure` payload. The legacy `XInitial` form (no suffix) exists in old files; don't copy it.
- **Cubit owns its data lifecycle**: if the cubit has a fetch that should run when the screen opens, call it from the cubit's constructor body on the default stack, or the selected backend's owner-creation hook — never from a `StatefulWidget.initState`.
- **`logic/` holds only the cubit, its state and `helpers/`**: builders, mappers, formatters and option constants go in `logic/helpers/` as `sealed class`es with static members; any class with fields the cubit builds or receives is an `XModel` / `XParams` under `data/model/` (see `flutter-feature-structure`).
- **Cubit stores the data, not the state**: keep the response model in a plain nullable field directly on the cubit (`XModel? xModel;`) so the UI reads it from the cubit after the success emit — success states stay payload-free. A Cubit drops a state equal to the current one, so a method the user can repeat (a toggle, a chip, a step) emits its `<Method>LoadingState` and then its `<Method>SuccessState`, instead of putting the value in the success state to make it differ. A second equal loading state is dropped too, so a method that can be called again before its answer is there gives the loading state what it loads for, as in `CountTripsLoadingState(arriveBy, date)`: otherwise a choice made on a slow connection stays unmarked. The one exception is the nav bar's `ChangeTabSuccessState(tab)` in the [app nav bar recipe](../flutter-routing-di/references/app-nav-bar.md). Don't wrap it in a private field plus a public getter (`_xModel` + `get xModel`) — that's boilerplate for no benefit here; a direct field is simpler.
- **All widget state lives on the cubit**: `TextEditingController`s, `ScrollController`s, form keys, dropdown/picker selections — declared as direct field initializers (`final nameController = TextEditingController();`), not assigned inside the constructor body. When the cubit receives existing data to edit (e.g. an initial model passed in via `registerFactoryParam`), pre-fill each controller with that value directly — `TextEditingController(text: initialModel.name)` — assigned through the constructor's initializer list; never construct it empty and set `.text` afterwards. Dispose disposables in cubit `close()` on the default stack, or in the selected backend's owner-disposal hook.
- **A design-only screen's cubit holds only UI interaction state**: without an API it has no sample-data fields, no fake fetch and no fake repository; the sample content stays as literals in the widgets (`flutter-screen-ui` → Design-only screens).
- **The state owner never handles exceptions.** The repository is the only error boundary (`flutter-data-layer`), so an owner method awaits it and handles `result.when` only: no `catch` around a repository call or inside `onSuccess`/`onFailure`, no `throw` to reach a failure state, and no `Failure` constructed in the owner. Code called from `onSuccess` must not throw; a payload check or mapping that can fail belongs in the repository. Plugins and device services are reached through a repository too. Branch on the data layer's named getters (`failure.isAccountSuspended`, `failure.isOffline`), never by comparing `apiStatus` or `statusCode` directly. A failure that needs special handling (a redirect, a cooldown) still emits that method's `<Method>FailureState`; the owner or the Screen listener reads the getter.

The Cubit reference also shows initializer-list prefill for an edit screen.

For root startup, follow [the core startup contract](../flutter-core/references/core-contracts.md#startup-order): install the selected observer in direct `main.dart` initialization before root owners are created. Bloc/Talker uses the registered shared logger and metadata-only debug observation; other state selections do not import/install Bloc.

For the Bloc root NetworkCubit, follow [root network ownership](../flutter-core/references/core-contracts.md#root-network-ownership): factory registration, eager provider-owned creation/close, payload-free connectivity states and guarded initial-check/stream/restoration lifecycle. Its online flag and `isOnline` getter describe connectivity; they are not fetched model payloads. Other selected backends retain equivalent verified ownership.

## Async lifecycle and overlap

After an awaited operation and before changing owner fields, controllers or public state, verify the owner is still alive. Use the backend's verified lifecycle mechanism (`isClosed` for Cubit) and cancel subscriptions/requests where the existing API supports it. Do not keep a BuildContext in the owner.

Choose overlap behavior per operation. Fetch/search may discard superseded results; writes need their own ordering or duplicate-submission policy. A disposal guard alone does not prevent a stale earlier request from overwriting a newer result. A reply must not undo what the user did after it was asked for: an entry added, archived or deleted while the list is read again stays so when the older list arrives. So a change raises the number that the reads compare themselves with (`_tripsRequest++` where `getTrips` has `final request = ++_tripsRequest`). That belongs to the change that adds the refresh, so handle it there instead of naming it as a rare case. Keep these protections inside the same owner, without changing model/state naming or payload placement.

Read [Riverpod](references/riverpod.md) for that family or [Provider](references/provider.md) for Provider. Other recognized packages still require version/API verification against the integration contract; recognition is not a claim that a concrete template exists for every backend.

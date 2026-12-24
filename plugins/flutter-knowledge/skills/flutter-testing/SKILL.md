---
name: flutter-testing
description: Use when explicitly asked to write, add or update Flutter unit tests for data sources, repositories or state owners, widget tests for screens, or integration tests of user flows. Visual snapshots use golden-tests.
---

# Flutter tests

For implementation, read the [project configuration contract](../flutter-init/references/configuration.md) once per task before package-specific code. These conventions and names stay fixed; only the package mechanics in the examples follow it.

Write tests only when the user explicitly asks for them, never as a side effect of scaffolding a feature.

**A tests-only task leaves `lib/` unchanged.** Test the code as it is, and report a convention gap you find (a repository without the final catch or payload check, for example) instead of fixing it, unless the user asked for the fix too. Production code never gains a test-only branch, and `lib/main.dart` never enables the Flutter Driver extension.

Tooling comes from `packages.mocking` and `packages.state_testing`. The examples below use the default `mocktail` / `bloc_test` combination. Add only the selected dependencies needed for the requested tests, and never a second mocking package: when `mockito` is selected, use its verified generation workflow. For another state backend, verify a compatible observation harness and run it through the configured test runner.

**Running them**: `flutter test --reporter failures-only <file> …` prints only what failed and why. In a project on easy_localization, whose logger fills that output, add the [quiet logger](references/widget-tests.md#quiet-test-output) with the first test you write.

**Layout**: tests mirror the `lib/` feature tree under `test/`, one `_test.dart` per source file, never a flat `test/` folder:

```
test/feature/<feature>/
  data/
    data_source/<feature>_remote_data_source_test.dart
    repository/<feature>_repository_test.dart
  presentation/
    <screen>_screen/logic/<screen>_cubit_test.dart
```

**Mocktail mocks**: declare `class MockX extends Mock implements X {}` per collaborator, at the top of the test file. Register a fallback value in `setUpAll` before using `any()` for any non-primitive argument type — mocktail throws otherwise.

**Data source tests**: mock `ApiConsumer`, stub its `get`/`post`/etc. call, and assert the returned model is parsed correctly and that params were passed through `.toJson()` as the request body/query.

**Repository tests**: mock the abstract data source and `NetworkStatus`. Group by method (matching the cubit's per-method state naming), covering these branches: offline → `Result.failure(ServerFailure.noNetwork())` without calling the data source; data source succeeds → `Result.success(...)`; data source throws a `Failure` → `Result.failure(error)`; data source throws anything else, or a payload field the repository checks is missing → `Result.failure` with a `MappingFailure` (`LocalFailure` for a device data source) — the last two only where the repository implements them.

```dart
class MockXRemoteDataSource extends Mock implements XRemoteDataSource {}
class MockNetworkStatus extends Mock implements NetworkStatus {}

void main() {
  late XRepositoryImp repository;
  late MockXRemoteDataSource dataSource;
  late MockNetworkStatus networkStatus;

  setUp(() {
    dataSource = MockXRemoteDataSource();
    networkStatus = MockNetworkStatus();
    repository = XRepositoryImp(dataSource, networkStatus);
  });

  group('getX', () {
    test('returns failure without calling the data source when offline', () async {
      when(() => networkStatus.isConnected).thenAnswer((_) async => false);

      final result = await repository.getX();

      expect(result, Result.failure(ServerFailure.noNetwork()));
      verifyNever(() => dataSource.getX());
    });

    test('returns success when the data source call succeeds', () async {
      when(() => networkStatus.isConnected).thenAnswer((_) async => true);
      when(() => dataSource.getX()).thenAnswer((_) async => GlobalResponse(data: XModel(id: '1')));

      final result = await repository.getX();

      expect(result, isA<Success>());
    });
  });
}
```

**Cubit tests**: mock the repository, use `blocTest` per method (not hand-written stream subscriptions), and stub the repository in `setUp:` so the stub is in place before `build:` constructs the cubit. A cubit that fires its initial fetch from the constructor emits `GetXLoadingState` synchronously inside `build()`, before `blocTest` subscribes to the stream, so that state is never recorded — expect only the states that follow it. To assert the loading state, let the initial fetch settle, call the method again from `act:`, and `skip:` the initial fetch's result.

```dart
class MockXRepository extends Mock implements XRepository {}

void main() {
  late MockXRepository repository;

  setUp(() => repository = MockXRepository());

  group('getX', () {
    blocTest<XCubit, XState>(
      'emits [GetXSuccessState] when the initial getX succeeds',
      setUp: () => when(() => repository.getX())
          .thenAnswer((_) async => Result.success(GlobalResponse(data: XModel()))),
      build: () => XCubit(repository),
      expect: () => [const GetXSuccessState()],
    );

    blocTest<XCubit, XState>(
      'emits [GetXFailureState] when the initial getX fails',
      setUp: () => when(() => repository.getX())
          .thenAnswer((_) async => Result.failure(ServerFailure(message: 'error'))),
      build: () => XCubit(repository),
      expect: () => [isA<GetXFailureState>()],
    );

    blocTest<XCubit, XState>(
      'emits [GetXLoadingState, GetXSuccessState] when getX is called again',
      setUp: () => when(() => repository.getX())
          .thenAnswer((_) async => Result.success(GlobalResponse(data: XModel()))),
      build: () => XCubit(repository),
      act: (cubit) async {
        await Future<void>.delayed(Duration.zero); // let the constructor's fetch settle
        await cubit.getX();
      },
      skip: 1, // the constructor fetch's GetXSuccessState
      expect: () => [const GetXLoadingState(), const GetXSuccessState()],
    );
  });
}
```

## Widget and integration tests

Before writing a widget test for a screen or widget, read [widget tests](references/widget-tests.md); before an end-to-end flow or a Flutter Driver entry point, read [integration tests](references/integration-tests.md).

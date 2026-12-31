import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:tested_app/feature/trips/trips_store.dart';

import '../support/started.dart';

void main() {
  late TripsStore store;
  final order = <String>[];

  setUpAll(() => order.add('all'));
  setUp(() {
    order.add('each');
    store = TripsStore();
  });
  tearDown(() => order.add('after'));
  tearDownAll(() => expect(order.first, 'all'));

  test('runs through the config of the folder', () => expect(started, isTrue));

  group('adding', () {
    setUp(() => store.add('Cairo'));

    test('keeps the city', () => expect(store.cities, ['Cairo']));
    test('starts anew for each test', () => expect(store.cities, hasLength(1)));
    test('counts later', () async => expect(await store.count(), 1));
    test('is wrong here', () => expect(store.cities, ['Giza']));

    group('nothing', () {
      test('is refused', () => expect(() => store.add(''), throwsArgumentError));
      test('is refused with an error nobody expects', () => store.add(''));
      test('is left out', () => store.add(''), skip: 'later');
    });
  });

  group('left out', skip: true, () {
    test('one', () => fail('never runs'));
    test('two', () => fail('never runs'));
  });

  group('a set up that fails', () {
    setUpAll(() => throw StateError('no database'));
    test('stops its tests', () {});
  });

  test('an error after the end of a call', () async {
    unawaited(Future<void>.delayed(const Duration(milliseconds: 1), () => throw StateError('too late')));
    await Future<void>.delayed(const Duration(milliseconds: 20));
  });
  test('never ends', () => Completer<void>().future, timeout: const Timeout(Duration(seconds: 1)));
  test('fails when it cleans up', () => addTearDown(() => throw StateError('still open')));
  test('has two names, the same', () {});
  test('leaves itself out', () => markTestSkipped('not on this phone'));
}

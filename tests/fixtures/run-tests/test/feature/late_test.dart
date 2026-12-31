import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';

class Store extends ChangeNotifier {
  Future<void> load() async {
    await Future<void>.delayed(const Duration(milliseconds: 20));
    notifyListeners();
  }
}

void main() {
  late Store store;
  setUp(() => store = Store());
  tearDown(() => store.dispose());

  test('starts to load and is closed before it is done', () {
    store.load();
    expect(store.hasListeners, isFalse);
  });

  test('loads', () async {
    await store.load();
    await Future<void>.delayed(const Duration(milliseconds: 60));
  });
}

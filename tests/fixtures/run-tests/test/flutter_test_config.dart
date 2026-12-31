import 'dart:async';

import 'support/started.dart';

Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  started = true;
  await testMain();
}

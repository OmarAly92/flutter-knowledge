import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('no text is empty', () {
    final texts = jsonDecode(File('assets/translations/en.json').readAsStringSync()) as Map<String, dynamic>;
    for (final part in texts.values) {
      expect((part as Map<String, dynamic>).values, everyElement(isNotEmpty));
    }
  });
}

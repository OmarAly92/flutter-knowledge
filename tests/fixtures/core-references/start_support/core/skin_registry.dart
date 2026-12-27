import 'package:flutter/material.dart';

class SkinRegistry {
  late final ThemeData theme;

  Future<void> load() async {
    theme = ThemeData(colorSchemeSeed: const Color(0xFF335577));
  }
}

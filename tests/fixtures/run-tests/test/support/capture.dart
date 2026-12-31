import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Future<void> capture(WidgetTester tester, Widget page, String name) async {
  tester.view.physicalSize = const Size(600, 900);
  tester.view.devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(debugShowCheckedModeBanner: false, home: page));
  await tester.pump();
  await expectLater(find.byType(MaterialApp), matchesGoldenFile('goldens/$name.png'));
}

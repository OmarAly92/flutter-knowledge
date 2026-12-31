import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:tested_app/feature/trips/trip_card.dart';
import 'package:tested_app/feature/trips/trips_page.dart';

void main() {
  Future<void> show(WidgetTester tester, {List<String> cities = const ['Cairo']}) =>
      tester.pumpWidget(MaterialApp(home: TripsPage(cities: cities)));

  testWidgets('shows a card for each trip', (tester) async {
    await show(tester, cities: ['Cairo', 'Giza']);
    expect(find.byType(TripCard), findsNWidgets(2));
  });
  testWidgets('looks for what is not there', (tester) async {
    await show(tester);
    expect(find.text('Aswan'), findsOneWidget);
  });
  testWidgets('has no room for all of them', (tester) => show(tester, cities: List.generate(40, (index) => 'Trip $index')));
  testWidgets('leaves a timer behind', (tester) async {
    await show(tester);
    Timer(const Duration(minutes: 1), () {});
  });
  testWidgets('never comes to rest', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: CircularProgressIndicator()));
    await tester.pumpAndSettle(const Duration(milliseconds: 100), EnginePhase.sendSemanticsUpdate, const Duration(seconds: 2));
  });
  testWidgets('reads the bundled texts', (tester) async {
    final texts = await rootBundle.loadString('assets/translations/en.json');
    expect(texts, contains('No trips yet'));
  });
  testWidgets('waits for the real time', (tester) async {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await show(tester);
    expect(find.text('Cairo'), findsOneWidget);
  });
}

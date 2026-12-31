import 'package:flutter_test/flutter_test.dart';
import 'package:tested_app/feature/trips/trips_page.dart';

import '../support/capture.dart';

void main() {
  testWidgets('three trips', (tester) => capture(tester, const TripsPage(cities: ['Cairo', 'Giza', 'Luxor']), 'trips'));
  testWidgets('no trips', (tester) => capture(tester, const TripsPage(cities: []), 'trips_empty'));
}

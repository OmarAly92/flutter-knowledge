import 'package:flutter_test/flutter_test.dart';

import 'loans_stories.dart';

void main() {
  for (final word in const [
    'null',
    'NaN km',
    'Hello {name}',
    'SEAT_TAKEN',
    'seat_taken',
    'seatTaken',
    'OrderStatus.pending',
    'trips.title',
    "Instance of 'Trip'",
  ]) {
    group('says $word:', () => someoneReads([word]));
  }
  for (final fault in const [
    'silent',
    'no sign',
    'twice',
    'raw',
    'wide',
    'another loan',
    'lost choice',
    'unmarked',
    'falls',
  ]) {
    group('$fault:', () => someoneExtendsALoan(saved: {'fault': fault}));
  }
}

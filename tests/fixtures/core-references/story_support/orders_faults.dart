import 'package:flutter_test/flutter_test.dart';

import 'orders_stories.dart';

void main() {
  for (final fault in [
    'behind',
    'blind',
    'first',
    'only',
    'both',
    'same',
    'stuck',
    'words',
    'late',
    'total',
    'short',
    'gone',
    'quiet',
    'older',
    'sheet',
  ]) {
    group('orders $fault:', () => someoneOrders('orders $fault'));
  }
  for (final fault in ['card', 'forgets', 'nameless']) {
    group(
      'orders shop $fault:',
      () => someoneOrdersElsewhere('orders shop $fault'),
    );
  }
  group(
    'orders shop silent:',
    () => someoneOrdersToTheirFirst('orders shop silent'),
  );
}

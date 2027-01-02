import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show EditableText;
import 'package:flutter_test/flutter_test.dart';

import '../support/story.dart';
import 'loans_stories.dart';

void main() {
  someoneExtendsALoan();

  story('someone leaves before the answer is there', library, (person) async {
    await person.taps(RegExp('^Em'));
    final answer = person.server.holds('POST /loans/*/extend');
    await person.taps('Extend');
    await person.goesBack();
    answer.complete();
    await person.waits();
  });

  story('someone extends a reserved book', library, (person) async {
    await person.taps('Emma');
    person.server.refuses('POST /loans/*/extend', 'No.', code: 'reserved');
    await person.taps('Extend');
  });

  someoneReads(
    const [
      '@mona_adel',
      'mona.adel@mail.example',
      'invoice_march.pdf',
      'Report.xlsx',
      'Booking.com',
      'https://club.example/some_page',
      'My iPhone and LinkedIn',
      'Order AB_12',
      'easyJet to Cairo',
      'Nullable? Annulled.',
    ],
    varies: [RegExp('easyJet')],
  );

  story(
    'someone ticks what they need',
    () => FakeServer({}),
    (person) async {
      await person.taps('Milk');
      await person.taps('Wifi');
      await person.taps('Red');
      await person.taps('Plain');
      await person.tapsOn('the lone tick', find.byKey(const ValueKey('lone')));
      await person.taps('Code');
      await person.types('And bread', into: find.byType(EditableText).last);
    },
    days: {Day.good, Day.slow},
    saved: {'fault': 'ticks'},
  );
}

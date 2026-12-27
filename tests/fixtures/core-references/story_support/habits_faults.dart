import 'package:flutter_test/flutter_test.dart';

import 'habits_stories.dart';

void main() {
  for (final fault in ['mails page', 'mails pull', 'mails delete']) {
    group('$fault:', () => someoneTidiesUp(fault));
  }
  group('code sign:', () => someoneTypesTheCode('code sign'));
  group('login clear:', () => someoneSignsIn('login clear'));
  group('login digits:', () => someoneSignsIn('login digits'));
  group('note off:', () => someoneLeavesANote('note off'));
  group('plan below:', () => someoneCancels('plan below'));
  group('plan stuck:', () => someoneCancels('plan stuck'));
  group('order bare:', () => someoneFollowsTheirOrder('order bare'));
}

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/app.dart';
import 'parcels_stories.dart';

void main() {
  otherLanguage = const Locale('ar');
  for (final fault in [
    'twice',
    'quiet',
    'old',
    'kind',
    'half',
    'digits',
    'backwards',
    'retry',
    'pad',
    'conflict',
    'many',
    'choose',
    'empty',
    'keys',
    'news',
    'lost',
    'still',
    'former',
    'cursor',
    'corrects',
  ]) {
    group('parcels $fault:', () => someoneSendsAParcel('parcels $fault'));
  }
  group('parcels typed:', () => someoneSendsByMail('parcels typed'));
  group('parcels bar:', () => someoneChangesTheWay('parcels bar'));
  for (final fault in [
    'copied',
    'calls',
    'marks',
    'stays',
    'overtakes',
    'first',
    'state',
    'keeps',
    'ticked',
    'fixed',
  ]) {
    group('parcels $fault:', () => someoneLooksBack('parcels $fault'));
  }
}

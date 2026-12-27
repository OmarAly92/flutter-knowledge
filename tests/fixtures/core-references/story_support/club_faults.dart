import 'package:flutter_test/flutter_test.dart';

import 'club_stories.dart';

void main() {
  group('club quiet:', () => someoneBooks('club quiet'));
  group('club unsaid:', () => someoneReports('club unsaid'));
  group('club stale:', () => someoneChangesTheirMind('club stale'));
  group('club covered:', () => someoneSignsUp('club covered'));
  group('club late:', () => someoneGoesPlaces('club late'));
}

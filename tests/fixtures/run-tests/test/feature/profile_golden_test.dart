import 'package:flutter_test/flutter_test.dart';
import 'package:tested_app/feature/profile_page.dart';

import '../support/capture.dart';

void main() {
  testWidgets('profile', (tester) => capture(tester, const ProfilePage(), 'profile'));
}

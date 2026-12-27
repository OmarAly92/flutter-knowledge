import 'package:core_reference_check/start/core/l10n/app_locales.dart';

import '../support/story.dart';

FakeServer library() => FakeServer({
  'GET /notice': {'text': 'Open until 10 pm'},
});

void main() {
  story(
    'someone opens the app',
    library,
    (person) async {},
    saved: {'name': 'Mona'},
  );

  story(
    'someone opens the app in Arabic',
    library,
    (person) async {},
    locale: AppLocales.ar,
    saved: {'name': 'Mona'},
  );
}

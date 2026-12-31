import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app.dart';
import 'server.dart';

export 'server.dart';

part 'story_days.dart';
part 'story_person.dart';
part 'story_written.dart';

void story(
  String name,
  FakeServer Function() server,
  Future<void> Function(Person person) tell, {
  Set<Day> days = const {...Day.values},
  Map<Day, String> known = const {},
  List<Pattern> varies = const [],
  Map<String, Object> saved = const {},
  Locale? locale,
}) {
  _Untouched.beginsFile();
  _Cases.hears(name, days);
  if (Zone.current[#stories] case final Map<String, bool> stories) {
    final goesAbroad = days.contains(Day.abroad) && otherLanguage != null;
    final isNew =
        !_fileOf(name).existsSync() ||
        goesAbroad && !_Dictionary.file.existsSync();
    stories['areNew'] = isNew || (stories['areNew'] ?? false);
  }
  for (final day in days) {
    if (day == Day.abroad && otherLanguage == null) continue;
    final fault = known[day];
    testWidgets(
      '$name, ${day.words}${fault == null ? '' : ' (known fault: $fault)'}',
      skip: fault != null && !_isWrittenApart(day),
      (tester) async {
        final usual = FlutterError.onError;
        final tale = _Tale(
          tester,
          day,
          name,
          server,
          tell,
          varies,
          saved,
          locale,
          isKnown: fault != null,
        );
        FlutterError.onError = (details) {
          if (details.exception is NetworkImageLoadException) return;
          if (!tale.takes(details)) usual?.call(details);
        };
        try {
          await switch (day) {
            Day.bad => _Fails(tale).isLived(),
            Day.restless => _TurnsBack(tale).isLived(),
            Day.undecided => _ChoosesAnother(tale).isLived(),
            Day.abroad => _GoesAbroad(tale).isLived(),
            Day.small => _HasLittleRoom(tale).isLived(),
            Day.slow => _HasToWait(tale).isLived(),
            _ => tale.isTold(),
          };
        } finally {
          FlutterError.onError = usual;
        }
        tale.ends();
      },
    );
  }
}

bool _isWrittenApart(Day day) =>
    const [Day.slow, Day.restless, Day.undecided, Day.abroad].contains(day);

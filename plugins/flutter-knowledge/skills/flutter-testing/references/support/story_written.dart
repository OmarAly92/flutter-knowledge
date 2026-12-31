part of 'story.dart';

Uri get _folder => (goldenFileComparator as LocalFileComparator).basedir;

File _fileOf(String name) {
  final words = name.replaceAll(RegExp(r'[^\p{L}\d]+', unicode: true), '_');
  return File.fromUri(_folder.resolve('written/$words.txt'));
}

String _placeOf(File file) =>
    file.path.replaceFirst('${Directory.current.path}/', '');

class Written {
  Written(String name, this._varies, {required bool isTold}) {
    _file = _fileOf(name);
    _isTold = isTold;
    _isNew = !_file.existsSync();
    _writes = isTold && (_isNew || autoUpdateGoldenFiles);
    if (!_isNew) _known = _file.readAsStringSync().trim().split('\n\n');
  }

  final List<Pattern> _varies;
  late final File _file;
  late final bool _isTold;
  late final bool _isNew;
  late final bool _writes;
  List<String> _known = const [];
  final _steps = <String>[];

  static final _firstTold = <String>{};

  bool get isFirstTold => _isNew || _firstTold.contains(_file.path);

  String get _place => _placeOf(_file);

  List<String> get next =>
      _steps.length < _known.length ? _known[_steps.length].split('\n') : [];

  String steady(String text) =>
      _varies.fold(text, (one, pattern) => one.replaceAll(pattern, '…'));

  void add(List<String> lines, {String? because}) {
    final step = steady(lines.join('\n'));
    final written = next;
    _steps.add(step);
    if (_writes || _isNew || step == written.join('\n')) return;
    final now = step.split('\n');
    final changes = _changes(written, now);
    fail(
      [
        'Step ${_steps.length}, ${lines.first}, is not as written in $_place:',
        if (changes.isEmpty) '  the same lines are in another order now',
        ...changes.isEmpty ? now : changes,
        ...[because].nonNulls,
      ].join('\n'),
    );
  }

  void ends() {
    if (!_isTold || !_writes && _isNew) return;
    if (!_writes) {
      return expect(
        _steps,
        hasLength(_steps.isEmpty ? 0 : _known.length),
        reason: 'the story ends before the end of $_place',
      );
    }
    if (_steps.isEmpty) return;
    _file
      ..createSync(recursive: true)
      ..writeAsStringSync('${_steps.join('\n\n')}\n');
    if (_isNew) {
      _firstTold.add(_file.path);
      _failsAsNew(_file);
    }
    _tellsWhatChanged(_file, _known.join('\n\n'), _steps.join('\n\n'));
  }
}

Never _failsAsNew(File file) =>
    fail('Now written in ${_placeOf(file)}: read it as the person.');

void _tellsWhatChanged(File file, String was, String now) {
  final changes = _changes(was.split('\n'), now.split('\n'));
  if (changes.isEmpty) return;
  final more = changes.length - 40;
  stdout.writeln(
    [
      '${_placeOf(file)} reads differently. Is every line meant?',
      ...changes.take(40),
      if (more > 0) '  and $more more lines, in git diff',
    ].join('\n'),
  );
}

class _Notes {
  _Notes(this._name, this._story);

  final String _name;
  final Written _story;
  final _blocks = <({String head, List<String> lines})>[];
  bool hasBegun = false;

  void add(String head, List<String> lines) {
    if (lines.isEmpty) return;
    if (_blocks.lastOrNull?.head != head) _blocks.add((head: head, lines: []));
    _blocks.last.lines.addAll(lines.map(_story.steady));
  }

  static const _most = 12;

  static List<String> _shortly(List<String> lines) => [
    ...lines.take(_most),
    if (lines.length > _most) '  … and ${lines.length - _most} more',
  ];

  void ends(Set<String> known) {
    final file = _fileOf(_name);
    final isNew = !file.existsSync();
    final hasNews = hasBegun || _blocks.isNotEmpty || known.isNotEmpty;
    if (!hasNews && isNew) return;
    final was = isNew ? '' : file.readAsStringSync().trim();
    final now = [
      if (known.isNotEmpty)
        [
          'Known, and still so',
          for (final one in known) '  ${_story.steady(one)}',
        ].join('\n'),
      for (final (:head, :lines) in _blocks)
        [_story.steady(head), ..._shortly(lines)].join('\n'),
      if (known.isEmpty && _blocks.isEmpty) 'Everything is as on the good day.',
    ].join('\n\n');
    if (now == was) return;
    if (!isNew && !autoUpdateGoldenFiles) {
      fail(
        [
          '${_placeOf(file)} would read differently now:',
          ..._changes(was.split('\n'), now.split('\n')),
        ].join('\n'),
      );
    }
    file
      ..createSync(recursive: true)
      ..writeAsStringSync('$now\n');
    if (isNew) _failsAsNew(file);
    _tellsWhatChanged(file, was, now);
  }
}

class _Dictionary {
  static final _written = <String>{};
  static final _digit = RegExp('[0-9\u0660-\u0669\u06f0-\u06f9]+');

  static String _shape(String line) => line.replaceAllMapped(
    _digit,
    (one) => one[0]!.codeUnitAt(0) < 0x660 ? '1' : '\u0661',
  );

  static File get file =>
      _fileOf('${_Untouched.flow} in ${otherLanguage!.languageCode}');

  static void compares(Map<String, String> words, List<Pattern> varies) {
    final file = _Dictionary.file;
    final isNew = !file.existsSync() || _written.contains(file.path);
    final was = file.existsSync()
        ? file.readAsStringSync().trim().split('\n')
        : <String>[];
    final shapes = was.map(_shape).toSet();
    final fresh = <String>[];
    for (final MapEntry(:key, :value) in words.entries) {
      final line = varies.fold(
        '$key = $value',
        (text, pattern) => text.replaceAll(pattern, '…'),
      );
      if (shapes.add(_shape(line))) fresh.add(line);
    }
    if (fresh.isEmpty) return;
    if (!isNew && !autoUpdateGoldenFiles) {
      fail(
        [
          'New words in the other language, not yet in ${_placeOf(file)}:',
          for (final line in fresh) '  $line',
        ].join('\n'),
      );
    }
    final said = {for (final line in fresh) line.split(' = ').first};
    final kept = was.where(
      (line) => line.isNotEmpty && !said.contains(line.split(' = ').first),
    );
    file
      ..createSync(recursive: true)
      ..writeAsStringSync('${[...kept, ...fresh].join('\n')}\n');
    if (_written.add(file.path) && was.isEmpty) _failsAsNew(file);
  }
}

class _Cases {
  static final _names = <String>{};
  static final _days = <String>{};
  static final _arrow = RegExp(r'\s*(?:->|→)\s*');
  static final _aTest = RegExp(r'^(test|integration_test)/.*\.dart$');
  static final _between = RegExp(r'\s*[,;+&]\s+|\s+and\s+');

  static void hears(String name, Set<Day> days) {
    _names.add(name.toLowerCase());
    _days.addAll([
      for (final day in days)
        if (day != Day.abroad || otherLanguage != null) day.name,
    ]);
  }

  static List<List<String>> _blocksOf(File file) {
    final blocks = <List<String>>[[]];
    var depth = 0;
    for (final line in file.readAsLinesSync()) {
      final words = line.trim();
      final indent = line.length - line.trimLeft().length;
      if (words.isEmpty) continue;
      if (indent == 0 && !words.startsWith('- ')) {
        blocks.add([]);
      } else if (blocks.last.isNotEmpty && indent > depth) {
        blocks.last.add('${blocks.last.removeLast()} $words');
      } else {
        depth = indent;
        blocks.last.add(words);
      }
    }
    return blocks;
  }

  static bool _isLived(String place) =>
      place.isNotEmpty &&
      (place.startsWith('open:') ||
          _days.contains(place.toLowerCase()) ||
          _names.any((name) => name.contains(place.toLowerCase())) ||
          _aTest.hasMatch(place) && File(place).existsSync());

  static bool _hasPlace(String line) {
    final place = line.split(_arrow).last;
    return line.contains(_arrow) &&
        (_isLived(place) || place.split(_between).every(_isLived));
  }

  static void areLived({required bool isFirstTold}) {
    final file = File.fromUri(_folder.resolve('${_Untouched.flow}_cases.txt'));
    final place = _placeOf(file);
    if (!file.existsSync()) {
      if (!isFirstTold) return;
      return stdout.writeln(
        'There is no $place: what can happen in this flow, what do they see then, and where is each case lived?',
      );
    }
    final blocks = _blocksOf(file);
    bool hasArrows(List<String> block) => block.any(_arrow.hasMatch);
    final hasSome = blocks.any(hasArrows);
    final lost = [
      for (final block in blocks)
        if (hasArrows(block) || !hasSome)
          for (final line in block)
            if (!_hasPlace(line)) line,
    ];
    if (lost.isEmpty) return;
    fail(
      [
        'Nobody lives these cases of $place. Each ends with "->" and a day (${_days.join(', ')}), the name of a story, a test file, or "open:" and the question for the user:',
        for (final line in lost) '  $line',
      ].join('\n'),
    );
  }
}

class _Untouched {
  static String flow = 'stories';
  static bool _hasBegun = false;
  static bool _isTold = false;
  static final _controls = <String, String>{};
  static final _items = <String, String>{};
  static final _touched = <String>{};
  static final _kinds = <String, Set<String>>{};
  static final _sizes = <String, Set<int>>{};
  static final _additions = <String, Set<int>>{};
  static final _facts = <String, List<Map<String, bool>>>{};
  static final _questions = <String>{};
  static const _mostPairs = 8;

  static void beginsFile() {
    if (_hasBegun) return;
    _hasBegun = true;
    final file = RegExp(r'(\w+)_(test|stories)\.dart');
    flow = file.firstMatch('${StackTrace.current}')?[1] ?? flow;
    tearDownAll(() {
      if (_isTold) _tells();
      _Cases.areLived(isFirstTold: _isTold);
    });
  }

  static void notes(Person person, _Step step, List<_Seen> seen) {
    if (person._story.isFirstTold || autoUpdateGoldenFiles) _isTold = true;
    final server = person.server;
    for (final one in seen) {
      final button = one.button;
      if (button == null || step.place == null && !step.opens) continue;
      if (person._isOrdinary(button)) continue;
      final shown = person._wordless(button);
      if (server.isPartlyData(shown)) {
        _items.putIfAbsent(person._kindOf(button), () => shown);
      } else {
        _controls.putIfAbsent(Person._numberless(shown), () => shown);
      }
    }
    if (person._finger case final finger?) {
      _touched
        ..add(Person._numberless(finger.said))
        ..add(finger.kind);
    }
    _touched.addAll(person._besides.map(Person._numberless));
    for (final MapEntry(:key, :value) in server.kinds.entries) {
      _kinds.putIfAbsent(key, () => {}).addAll(value);
    }
    for (final MapEntry(:key, :value) in server.sizes.entries) {
      _sizes.putIfAbsent(key, () => {}).addAll(value);
    }
    for (final MapEntry(:key, :value) in server.additions.entries) {
      _additions.putIfAbsent(key, () => {}).addAll(value);
    }
    for (final MapEntry(:key, :value) in server.facts.entries) {
      _facts.putIfAbsent(key, () => []).addAll(value);
    }
  }

  static List<String> _neverMet(List<Map<String, bool>> replies) {
    bool has(Map<String, bool> reply, String name) => reply[name] ?? false;
    final names = {
      for (final one in replies) ...one.keys,
    }.where((name) => {for (final one in replies) has(one, name)}.length > 1);
    return [
      for (final (at, one) in names.indexed)
        for (final other in names.skip(at + 1))
          for (final (first, second, said) in [
            (true, true, '$one with $other'),
            (true, false, '$one without $other'),
            (false, true, '$other without $one'),
            (false, false, 'neither $one nor $other'),
          ])
            if (!replies.any(
              (reply) =>
                  has(reply, one) == first && has(reply, other) == second,
            ))
              said,
    ];
  }

  static void hasOneAlready(String request) => _additions[request]?.add(1);

  static void asks(String what) => _questions.add(what);

  static void _tells() {
    final left = [
      for (final MapEntry(:key, :value) in [
        ..._controls.entries,
        ..._items.entries,
      ])
        if (!_touched.contains(key)) '[$value]',
    ];
    final held = [
      for (final MapEntry(:key, :value) in _sizes.entries)
        '$key ${(value.toList()..sort()).join(' or ')}',
      for (final MapEntry(:key, :value) in _kinds.entries)
        '$key ${value.join(' or ')}',
    ];
    if (left.isNotEmpty) stdout.writeln('No story touches ${left.join('  ')}');
    for (final MapEntry(:key, :value) in _additions.entries) {
      final (isFirst, isNext) = (
        value.contains(0),
        value.any((one) => one > 0),
      );
      if (isFirst && isNext) continue;
      stdout.writeln(
        'No story sends $key when there is ${isFirst ? 'one already' : 'none yet'}.',
      );
    }
    for (final MapEntry(:key, :value) in _facts.entries) {
      final apart = _neverMet(value).take(_mostPairs);
      if (apart.isEmpty) continue;
      stdout.writeln(
        'Never in one reply of $key: ${apart.join(', ')}. Which of these can there be?',
      );
    }
    for (final one in _questions) {
      stdout.writeln('On one day $one. Would they expect that?');
    }
    if (held.isEmpty) return;
    stdout.writeln(
      'The replies held ${held.join(', ')}. Which other amount, kind or state can there be?',
    );
  }
}

List<String> _differs(
  List<String> now,
  List<String> then, {
  String Function(String line)? swaps,
}) {
  String plain(String line) => line.replaceFirst(RegExp(r'^\([x ]\) '), '');
  final marks = swaps == null ? (String line) => line : plain;
  final (all, others) = (now.map(marks).toList(), then.map(marks).toList());
  final fresh = _without(all, others);
  final gone = _without(others, all);
  final left = [...gone];
  final news = [
    for (final line in fresh)
      if (!left.remove(swaps?.call(line) ?? line)) line,
  ];
  return [
    for (final line in left) '  - $line',
    for (final line in news) '  + $line',
  ];
}

List<String> _reads(
  List<String> now, {
  required List<String> not,
  required List<_Step> known,
}) {
  final differs = _differs(now, not);
  if (differs.isEmpty) return differs;
  _Step? nearest;
  var least = differs;
  for (final one in known) {
    final others = _differs(now, one.after);
    if (others.length + 2 < least.length) (nearest, least) = (one, others);
  }
  return [
    if (nearest != null)
      '  as after ${nearest.what}${least.isEmpty ? '' : ', but'}',
    ...least,
  ];
}

Set<String> _changes(List<String> old, List<String> now) => {
  for (final line in _without(old, now)) '  was: ${line.trim()}',
  for (final line in _without(now, old)) '  now: ${line.trim()}',
};

List<String> _without(List<String> lines, List<String> others) {
  final left = [...others];
  return [
    for (final line in lines)
      if (!left.remove(line)) line,
  ];
}

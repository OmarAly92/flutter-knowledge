part of 'story.dart';

class _Tale {
  _Tale(
    this._tester,
    this._day,
    this._name,
    this._server,
    this._tell,
    this._varies,
    this._saved,
    this._locale, {
    required this.isKnown,
  });

  final WidgetTester _tester;
  final Day _day;
  final String _name;
  final FakeServer Function() _server;
  final Future<void> Function(Person person) _tell;
  final List<Pattern> _varies;
  final Map<String, Object> _saved;
  final Locale? _locale;
  final bool isKnown;
  final problems = <String>{};

  late final _story = Written(_name, _varies, isTold: _day == Day.good);
  late final _failures = Written(
    '$_name, when it fails',
    _varies,
    isTold: _day == Day.bad,
  );
  late final notes = _Notes('$_name, ${_day.words}', _story);

  bool get isInMainLanguage => _locale == null;

  _Turn? _turn;

  bool takes(FlutterErrorDetails details) =>
      _turn?.takes('${details.exception}'.split('\n').first) ?? false;

  Future<Person> isTold({_Turn? turn, bool isAbroad = false}) async {
    _turn = turn;
    final server = _server()..day = turn?.day ?? _day;
    turn?.sets(server);
    final person = Person._(_tester, server, _story, _failures, turn);
    final elsewhere = _locale == otherLanguage ? null : otherLanguage;
    try {
      await person._opens(_saved, isAbroad ? elsewhere : _locale);
      await _tell(person);
      await turn?.atTheEnd(person);
    } on _Enough {
      person._isActing = false;
    } on TestFailure catch (failure) {
      if (turn == null) {
        if (!isKnown) rethrow;
        has(_whyOf(failure));
      } else if (person._isActing && !turn.stopsAt(person, failure)) {
        has('${turn.situation}: ${_whyOf(failure)}');
      }
    }
    await person._leaves();
    return person;
  }

  static String _whyOf(TestFailure failure) =>
      '${failure.message}'.trim().split('\n').last;

  void has(String problem) => problems.add(problem);

  void ends() {
    if (problems.isNotEmpty && !isKnown) fail(problems.join('\n'));
    final said = <String>[];
    for (final end in [_story.ends, _failures.ends, _endsNotes]) {
      try {
        end();
      } on TestFailure catch (failure) {
        said.add('${failure.message}');
      }
    }
    if (said.isNotEmpty) fail(said.join('\n'));
  }

  void _endsNotes() => notes.ends(problems);
}

class _Fails {
  _Fails(this._tale);

  final _Tale _tale;

  Future<void> isLived() async {
    final plain = await _tale.isTold();
    final asked = <String>{};
    final lost = <String>{};
    for (final step in plain._steps) {
      final made = step.sent
          .where((one) => one.changes && !one.isInVain && !one.isDirected)
          .lastOrNull;
      final news = {
        if (made != null)
          for (final one in step.sent.skip(step.sent.indexOf(made)))
            if (!one.changes && asked.contains(one.request)) one.request,
      };
      asked.addAll(step.sent.map((one) => one.request));
      if (made == null) continue;
      if (!lost.add(plain.server.patternOf(made.request))) continue;
      final (steps, at, request) = (plain._steps, step.index, made.request);
      for (final turn in [
        _Loses(_tale, steps, at, request, const {}),
        if (news.isNotEmpty) _Loses(_tale, steps, at, request, news),
        _IsOffline(_tale, steps, at),
        _WasTooLate(_tale, steps, at, request, plain.server.kinds),
      ]) {
        await _tale.isTold(turn: turn);
      }
    }
  }
}

class _IsOffline extends _Turn {
  _IsOffline(this._tale, this._first, this._at);

  final _Tale _tale;
  final List<_Step> _first;
  final int _at;

  @override
  Day get day => Day.restless;

  @override
  String get situation => 'the phone has no connection at all';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final (server, usual) = (person.server, _first[_at].after);
    person._everSeen.addAll([...person._now, ...usual]);
    final begun = server.sent.length;
    final made = _first[_at].sent.lastWhere((one) => one.changes);
    Set<Failed> failures() => {
      (sent: made, status: 0, message: null),
      ...server.failed.values,
    };
    server.isOffline = true;
    await act.does();
    final isSaid = await person._hears(failures);
    server.isOffline = false;
    final what = '${act.name()} with no connection at all';
    final now = person._now;
    final isLeftOut = server.failed.isEmpty && server.sent.length > begun;
    if (isLeftOut || _differs(now, usual).isEmpty) throw _Enough();
    if (person._isWorking) {
      _tale.has('$what: it goes on working, and nothing is on its way');
    } else if (!isSaid) {
      _tale.has('$what: nobody tells them');
    } else {
      if (!person._heard.any((line) => line.contains(noConnection))) {
        _tale.notes.add(what, [
          for (final line in person._heard) '  is told "$line"',
        ]);
      }
      final known = server.sent.length;
      await person._presses(what);
      if (server.sent.length == known) {
        _tale.has('$what: trying again sends nothing');
      }
      _tale.notes.add(
        '$what, and once more when it is back',
        _reads(person._now, not: usual, known: _first),
      );
    }
    throw _Enough();
  }
}

class _WasTooLate extends _Turn {
  _WasTooLate(this._tale, this._first, this._at, this._made, this._states);

  final _Tale _tale;
  final List<_Step> _first;
  final int _at;
  final String _made;
  final Map<String, Set<String>> _states;

  @override
  Day get day => Day.restless;

  @override
  String get situation => '$_made comes too late';

  @override
  bool takes(String error) => true;

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final server = person.server;
    final message = 'The server says no to $_made.';
    person._everSeen.addAll([...person._now, ..._first[_at].after]);
    server
      ..refuses(_made, message, status: 409)
      ..movesOn(_states);
    await act.does();
    Sent sent() => server.sent.lastWhere((one) => one.changes);
    final isSaid = await person._hears(
      () => {(sent: sent(), status: 409, message: message)},
    );
    final what = '${act.name()} too late: a 409, and the numbers have changed';
    if (!isSaid) _tale.has('$what: nobody tells them');
    final after = server.sent.indexOf(sent()) + 1;
    final isAsked = server.sent.skip(after).isNotEmpty;
    final isUnasked = !isAsked && server.sendsWhatItRead(sent());
    if (isUnasked || person._showsNews || person._stillOld.isNotEmpty) {
      _tale.notes.add(what, [
        ..._reads(person._now, not: _first[_at].before, known: _first),
        ...person._stillOld,
        if (isUnasked) '  the new numbers are not asked for',
      ]);
    }
    throw _Enough();
  }
}

class _Loses extends _Turn {
  _Loses(this._tale, this._first, this._at, this._made, this._news);

  final _Tale _tale;
  final List<_Step> _first;
  final int _at;
  final String _made;
  final Set<String> _news;

  @override
  Day get day => Day.restless;

  @override
  String get situation => 'the server does $_made, and an answer is lost';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final held = person.server.holds(_made);
    await act.does();
    await person._settles();
    if (person.server.hasAsked(_made)) {
      _news.forEach(person.server.loses);
      if (_news.isEmpty) person.server.loses(_made, isDone: true);
    }
    held.complete();
    await person._settles();
    final what = _news.isEmpty
        ? '${act.name()}, and the server does it, but its answer is lost'
        : '${act.name()}, and the answer to ${_news.join(' and ')} after it is lost';
    final (first, now) = (_first[_at], person._now);
    if (_isOld(now)) {
      _tale.has('$what: the screen reads as before, and nobody tells them');
    }
    _tale.notes.add(
      what,
      _reads(
        now,
        not: _news.isEmpty ? first.before : first.after,
        known: _first,
      ),
    );
    throw _Enough();
  }

  bool _isOld(List<String> now) =>
      _differs(now, _first[_at].after).isNotEmpty &&
      [
        _first[_at].before,
        for (final one in _first.take(_at)) one.after,
      ].any((old) => _differs(now, old).isEmpty);
}

class _HasToWait {
  _HasToWait(this._tale);

  final _Tale _tale;

  Future<void> isLived() async {
    final person = await _tale.isTold();
    for (final step in person._steps) {
      final waits = step.whileWaiting ?? step.after;
      final lacks = _differs(waits, step.after);
      final known = [...step.before, Person._sign];
      if (lacks.isEmpty || _without(waits, known).isEmpty) continue;
      final changes = Person._changesFrom(step.before, waits);
      final isAlmostDone = lacks.length + 1 < changes.length;
      _tale.notes.add('${step.what}, and waits', [
        if (isAlmostDone) '  as after it, but',
        ...isAlmostDone ? lacks : changes,
      ]);
    }
  }
}

class _HasLittleRoom {
  _HasLittleRoom(this._tale);

  final _Tale _tale;

  Future<void> isLived() async {
    await _tale.isTold();
    await _tale.isTold(turn: _HasMuch(_tale));
  }
}

class _HasMuch extends _Turn {
  _HasMuch(this._tale);

  static final _aCount = RegExp(r'\d');

  final _Tale _tale;

  @override
  void sets(FakeServer server) => server.hasMuch = true;

  @override
  String get situation => 'with three times as much in every list';

  @override
  bool takes(String error) {
    if (error.contains('overflowed')) _tale.has('$situation: $error');
    return true;
  }

  @override
  bool stopsAt(Person person, TestFailure failure) {
    final why = _Tale._whyOf(failure);
    if (why.startsWith('after ') && why.endsWith(_cutOff)) return false;
    final name = RegExp('^"(.*?)" is ').firstMatch(why)?[1];
    return name == null ||
        name.contains(_aCount) ||
        person.server.isPartlyData(name);
  }
}

class _TurnsBack {
  _TurnsBack(this._tale);

  final _Tale _tale;

  Future<void> isLived() async {
    final plain = await _tale.isTold();
    await _Refreshes(_tale, plain).isLived();
    if (!plain._steps.any((one) => one.opens)) return;
    _tale.notes.hasBegun = true;
    await _tale.isTold(turn: _LeavesEachPlace(plain._steps, _tale.notes));
    for (final step in _ends(plain._steps)) {
      await _tale.isTold(turn: _LeavesHalfway(plain._steps, _tale.notes, step));
    }
    for (final step in plain._steps) {
      final turn = _LeavesWithAChoice.of(_tale, plain._steps, step);
      if (turn != null) await _tale.isTold(turn: turn);
    }
    for (final (:at, :request) in _changesOf(plain, inAPlace: true)) {
      await _tale.isTold(
        turn: _LeavesWhileItIsSent(plain._steps, _tale, at, request),
      );
      await _tale.isTold(
        turn: _LeavesTheRefusal(plain._steps, _tale, at, request),
      );
    }
  }
}

List<({int at, String request})> _changesOf(
  Person plain, {
  bool inAPlace = false,
}) {
  final known = <String>{};
  return [
    for (final step in plain._steps)
      if (!inAPlace || step.place != null)
        for (final sent in step.sent)
          if (sent.changes && !sent.isDirected && known.add(sent.request))
            (at: step.index, request: sent.request),
  ];
}

class _Refreshes {
  _Refreshes(this._tale, this._plain);

  final _Tale _tale;
  final Person _plain;

  Future<void> isLived() async {
    if (_plain._steps.any((one) => one.canRefresh)) {
      await _tale.isTold(turn: _PullsDown(_tale));
    }
    await _hearsNews();
    final known = <String>{};
    for (final (:at, :request) in _changesOf(_plain)) {
      if (!known.add(_plain.server.patternOf(request))) continue;
      final step = _plain._steps[at];
      final earlier = _plain._steps.take(at);
      final refreshed = earlier.where((one) => one.canRefresh).lastOrNull;
      final asked = earlier.where(_asks).lastOrNull;
      if (refreshed != null) {
        await _goesOn(step, refreshed.index + 1, _Asks.byPulling);
      }
      if (asked == null) continue;
      final isLived =
          asked.opens && await _goesOn(step, asked.index, _Asks.onceMore);
      if (!isLived) await _goesOn(step, asked.index, _Asks.atFirst);
    }
  }

  Future<void> _hearsNews() async {
    final (steps, notes) = (_plain._steps, _tale.notes);
    final known = <String>{};
    for (final step in steps.where((one) => one.opens && one.index > 0)) {
      if (!steps[step.index - 1].canRefresh) continue;
      if (!known.add(Person._numberless(step.what))) continue;
      final states = _plain.server.kinds;
      await _tale.isTold(turn: _HearsNews(steps, notes, step.index, states));
    }
  }

  bool _asks(_Step step) =>
      step.sent.any((one) => !one.changes && !one.isDirected);

  Future<bool> _goesOn(_Step step, int from, _Asks how) async {
    Future<_GoesOn> isTold({required bool isLate}) async {
      final turn = _GoesOn(from, step, how, isLate: isLate);
      await _tale.isTold(turn: turn);
      return turn;
    }

    final late = await isTold(isLate: true);
    final seen = late.seen;
    if (seen == null) return false;
    if (_differs(seen, step.after).isEmpty) return true;
    final usual = (await isTold(isLate: false)).seen ?? step.after;
    final differs = _differs(seen, usual);
    if (differs.isNotEmpty) {
      _tale.has(['${late.situation}:', ...differs].join('\n'));
    }
    return true;
  }
}

enum _Asks {
  byPulling('they pull down, go on'),
  onceMore('they come again, go on before everything is there'),
  atFirst('they go on before everything is there');

  const _Asks(this.words);

  final String words;
}

class _GoesOn extends _Turn {
  _GoesOn(this._from, this._last, this._how, {required this.isLate});

  final int _from;
  final _Step _last;
  final _Asks _how;
  final bool isLate;
  List<String>? seen;
  Completer<void>? _held;

  @override
  String get situation =>
      '${_how.words}, and the older answer comes after ${_last.what}';

  @override
  bool stopsAt(Person person, TestFailure failure) {
    _comes();
    return true;
  }

  void _comes() {
    if (!(_held?.isCompleted ?? true)) _held!.complete();
  }

  void _isAsked(Person person) {
    person.server.holdsNoMore();
    final isHeld = person.server.waiting.isNotEmpty;
    if (!isLate) _comes();
    if (isHeld) return;
    _comes();
    throw _Enough();
  }

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _from) return;
    if (_how == _Asks.onceMore) {
      final isBack =
          await person._redoes(_from) && await person._goesOut(byButton: true);
      if (!isBack) throw _Enough();
    }
    final list = person._canRefresh;
    final isPulled = _how == _Asks.byPulling;
    if (isPulled && list == null) throw _Enough();
    _held = person.server.holdsWhatIsAsked();
    if (!isPulled) return;
    await person._pulls(list!);
    await person.tester.pump(_tick);
    _isAsked(person);
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index == _from && _how != _Asks.byPulling) _isAsked(person);
    if (step.index != _last.index) return;
    _comes();
    await person._settles();
    seen = person._now;
    throw _Enough();
  }
}

class _HearsNews extends _Turn {
  _HearsNews(this._first, this._notes, this._at, this._states);

  final List<_Step> _first;
  final _Notes _notes;
  final int _at;
  final Map<String, Set<String>> _states;
  Completer<void>? _held;
  int _asked = 0;

  @override
  String get situation => 'they refresh it, go on, and other numbers come';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) {
    if (!(_held?.isCompleted ?? true)) _held!.complete();
    return true;
  }

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    final list = step.index == _at ? person._canRefresh : null;
    if (list == null) return;
    _held = person.server.holdsWhatIsAsked(isDone: false);
    await person._pulls(list);
    await person.tester.pump(_tick);
    person.server.holdsNoMore();
    _asked = person.server.sent.length;
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index != _at || _held == null) return;
    final server = person.server;
    final itsOwn = server.sent.skip(_asked).expand(server.amountsIn).toSet();
    server.movesOn(_states);
    _held!.complete();
    await person._settles();
    server.changed.removeWhere((one, _) => itsOwn.contains(one));
    if (server.changed.isNotEmpty) {
      _notes.add('${step.what}, and then a refresh brings other numbers', [
        ..._differs(person._now, _first[_at].after),
        ...person._stillOld,
      ]);
    }
    throw _Enough();
  }
}

class _PullsDown extends _Turn {
  _PullsDown(this._tale);

  final _Tale _tale;
  final _known = <String>{};

  @override
  String get situation => 'they pull down to refresh';

  @override
  Future<void> after(Person person, _Step step) async {
    final list = person._canRefresh;
    if (list == null || !_known.add(Person._pathOf(list))) return;
    final (server, then) = (person.server, person._now);
    final what = 'pulls down after ${step.what}';
    final known = server.sent.length;
    server.isTakingItsTime = true;
    final hasBegun = await _begins(person, list);
    server.isTakingItsTime = false;
    if (!hasBegun) {
      _tale.has('$what, and nothing happens');
    } else if (server.waiting.isNotEmpty && !person._isWorking) {
      _tale.has('$what, and no sign stays until the answer is there');
    }
    await person._settles(Person._rest, Person._second);
    _tale.notes.add(what, _differs(person._now, then));
    if (server.sent.length > known) await _failsToRefresh(person, what, then);
  }

  Future<bool> _begins(Person person, Element list) async {
    final known = person.server.sent.length;
    await person._pulls(list);
    var hasBegun = person._isWorking;
    for (var one = 0; one < 5; one++) {
      await person.tester.pump(_tick);
      hasBegun = hasBegun || person._isWorking;
    }
    return hasBegun || person.server.sent.length > known;
  }

  Future<void> _failsToRefresh(
    Person person,
    String what,
    List<String> then,
  ) async {
    final (server, list) = (person.server, person._canRefresh);
    if (list == null) throw _Enough();
    server.isOffline = true;
    final hasBegun = await _begins(person, list);
    await person._settles();
    server.isOffline = false;
    if (!hasBegun) return;
    final differs = _differs(person._now, then);
    _tale.notes.add('$what with no connection', [
      ...differs,
      if (differs.isEmpty) '  nobody tells them',
    ]);
    final again = person._canRefresh;
    if (person._reachable(person._again).isNotEmpty) {
      await person._presses(what);
    } else if (again != null) {
      await person._pulls(again);
    }
    await person._settles(Person._rest, Person._second);
    if (_differs(person._now, then).isEmpty) return;
    _tale.notes.add(
      '$what once more, when the connection is back',
      _differs(person._now, then),
    );
    throw _Enough();
  }
}

List<_Step> _ends(List<_Step> steps) {
  bool works(_Step step) =>
      step.sent.any((one) => one.changes && !one.isDirected);
  final working = steps.where(works).map((one) => one.place).toSet();
  final begun = <int>{};
  final ended = <int>{};
  final ends = <_Step>[];
  for (final step in steps) {
    final place = step.place;
    if (place == null || step.opens) continue;
    final isEnd =
        works(step) ||
        !working.contains(place) && step.sent.any((one) => one.changes) ||
        step.left == place && step.path != null;
    if (!isEnd) {
      begun.add(place);
      continue;
    }
    if (begun.contains(place) && ended.add(place)) ends.add(step);
    final under = steps[place].place;
    if (under != null) begun.add(under);
  }
  return ends;
}

List<String> _under(
  Person person,
  _Step opener,
  List<String> left,
  List<_Step> first, [
  int? end,
]) {
  final reads = _reads(person._now, not: opener.before, known: first);
  final isChosen = _without(
    left,
    opener.after,
  ).any((line) => line.startsWith('(x) '));
  final made = first
      .sublist(opener.index + 1, end)
      .where((one) => one.place != opener.index)
      .where((one) => one.sent.any((sent) => sent.changes && !sent.isDirected))
      .lastOrNull;
  if (reads.isNotEmpty || !isChosen || made == null) return reads;
  _Untouched.asks(
    'they go back after "${made.name}", and the screen reads as before it',
  );
  return ['  as before: nothing here tells of "${made.name}"'];
}

class _LeavesHalfway extends _Turn {
  _LeavesHalfway(this._first, this._notes, this._end);

  final List<_Step> _first;
  final _Notes _notes;
  final _Step _end;

  @override
  String get situation => 'they go back before "${_end.name}"';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _end.index) return;
    final opener = _first[_end.place!];
    final then = person._now;
    final hadDone = _differs(then, opener.after).isNotEmpty;
    if (!hadDone || !await person._goesOut(byButton: true)) throw _Enough();
    _notes.add(
      'goes back before "${_end.name}"',
      _under(person, opener, then, _first, _end.index),
    );
    if (!await person._redoes(opener.index)) throw _Enough();
    final now = person._now;
    final isNew = _differs(now, opener.after).isEmpty;
    final differs = _reads(now, not: then, known: _first);
    final lost = [
      for (final line in _without(then, opener.after))
        if (_isTheirs.hasMatch(line)) '  - $line',
    ];
    _notes.add('goes back before "${_end.name}", and ${opener.what} again', [
      if (!isNew)
        ...differs.isEmpty ? const ['  as they left it'] : differs
      else if (lost.isEmpty)
        _nothingIsLeft
      else ...[
        '  as the first time, and this is forgotten',
        ...lost,
      ],
    ]);
    throw _Enough();
  }

  static final _isTheirs = RegExp(r'\(x\)|<[^>]*[^>#\s][^>]*>');
}

class _LeavesWithAChoice extends _Turn {
  _LeavesWithAChoice(this._tale, this._opener, this._step, this._said);

  static _LeavesWithAChoice? of(_Tale tale, List<_Step> steps, _Step step) {
    final (choice, place) = (step.choice, step.place);
    if (choice == null || place == null || step.opens) return null;
    if (choice.now.isEmpty) return null;
    final said = _naming(choice, steps[place]);
    if (said.isEmpty) return null;
    return _LeavesWithAChoice(tale, steps[place], step, said);
  }

  final _Tale _tale;
  final _Step _opener;
  final _Step _step;
  final List<String> _said;

  _Choice get _choice => _step.choice!;

  @override
  String get situation => 'they choose "${_step.label}" and go back';

  static String _tight(String text) => text.replaceAll(RegExp(r'[\s-]'), '');

  static bool _names(String line, String word) =>
      _tight(line).contains(_tight(word));

  static List<String> _naming(_Choice choice, _Step opener) {
    final page = opener.before;
    final besides = [...choice.now, ...choice.besides];
    Set<String> namedIn(String line) => {
      if (!line.startsWith('(') && !besides.any((one) => _names(line, one)))
        ...choice.was.where((one) => _names(line, one)),
    };
    bool isAValue(String line, Set<String> named) {
      var rest = _tight(line);
      for (final one in [opener.label, ...named]) {
        rest = rest.replaceAll(_tight(one), '');
      }
      return !rest.contains(_digit);
    }

    bool isTheirs(String line, String word) =>
        opener.label.isNotEmpty &&
        line.contains('[') &&
        line.contains(opener.label) &&
        RegExp(
          '(^|[^\\p{L}\\d])${RegExp.escape(word)}\\]?(\$|[,،]| [|·])',
          unicode: true,
        ).hasMatch(line);
    for (final (at, line) in page.indexed) {
      final named = namedIn(line);
      if (named.isEmpty || !isAValue(line, named)) continue;
      if (named.length > 1) return [line];
      if (named.any((one) => isTheirs(line, one))) return [line];
      final next = page.elementAtOrNull(at + 1) ?? '';
      final alsoNamed = namedIn(next).difference(named);
      if (alsoNamed.isNotEmpty && isAValue(next, alsoNamed)) {
        return [line, next];
      }
    }
    return const [];
  }

  static final _digit = RegExp(r'\p{Nd}', unicode: true);

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index != _step.index) return;
    final isOut = step.left != null || await person._goesOut(byButton: true);
    if (!isOut) throw _Enough();
    final page = person._now;
    final isTold = _without(page, _opener.before)
        .any((line) => _choice.now.any((one) => _names(line, one)));
    if (isTold || _without(_said, page).isNotEmpty) throw _Enough();
    if (!await person._redoes(_opener.index)) throw _Enough();
    bool isChosen(List<String> words) => person._now.any(
      (line) =>
          line.startsWith('(x) ') && words.every((one) => _names(line, one)),
    );
    final said = 'the screen still says "${_said.join(' ')}"';
    if (isChosen(_choice.now)) {
      _tale.has(
        '$situation: $said, but opened again "${_step.label}" is chosen',
      );
    } else if (isChosen(_choice.was)) {
      _tale.notes.add('chooses "${_step.label}", and goes back', [
        for (final line in _said) '  still "$line"',
        '  and opened again it is forgotten',
      ]);
      _Untouched.asks('$situation: $said, and the choice is forgotten');
    }
    throw _Enough();
  }
}

const _nothingIsLeft =
    '  as the first time: nothing is left of what they did there';

const _anotherIcon = '  as the first time, but an icon is another one';

class _LeavesEachPlace extends _Turn {
  _LeavesEachPlace(this._first, this._notes);

  final List<_Step> _first;
  final _Notes _notes;

  @override
  String get situation => 'they leave each place and come back';

  @override
  Future<void> after(Person person, _Step step) async {
    final first = _first[step.index];
    _notes.add(
      '${step.what}, after they had left and come back',
      _differs(step.after, first.after),
    );
    final left = step.left;
    if (step.opens) {
      if (!await person._goesOut(byButton: true)) return;
      _notes.add(
        '${step.what}, and goes back',
        _reads(person._now, not: step.before, known: _first),
      );
      final isBack = await person._redoes(step.index);
      expect(isBack, isTrue, reason: '${step.what} does not work again');
      _notes.add(
        '${step.what} again',
        _reads(person._now, not: first.after, known: _first),
      );
    } else if (left != null) {
      await _comesAgain(person, left, step.before);
    }
  }

  @override
  Future<void> atTheEnd(Person person) async {
    while (person._places.isNotEmpty) {
      final opener = person._steps[person._places.last.step];
      final then = person._now;
      if (!await person._goesOut()) return;
      _notes.add(
        'goes back at the end from what "${opener.name}" opened',
        _under(person, _first[opener.index], then, _first),
      );
      await _comesAgain(person, opener.index, then);
    }
  }

  Future<void> _comesAgain(Person person, int index, List<String> then) async {
    final first = _first[index];
    final again = '${first.what} again, after all they did there';
    final hasSent = _first.any(
      (one) => one.place == index && one.sent.any((sent) => sent.changes),
    );
    if (!await person._redoes(index, byPlace: !hasSent)) {
      return _notes.add(again, ['  it is not there any more']);
    }
    final differs = _reads(person._now, not: first.after, known: _first);
    final hadDone = _differs(then, first.after).isNotEmpty;
    _notes.add(again, [
      ...differs,
      if (differs.isEmpty)
        if (person._icons != first.icons)
          _anotherIcon
        else if (hadDone)
          _nothingIsLeft,
    ]);
    await person._goesOut();
  }
}

abstract class _LeavesAt extends _Turn {
  _LeavesAt(this._first, this._tale, this._at, this._request);

  final List<_Step> _first;
  final _Tale _tale;
  final int _at;
  final String _request;

  _Notes get _notes => _tale.notes;

  bool get isDone => false;

  Future<void> leaves(Person person, int opener, String what);

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final held = person.server.holds(_request, isDone: isDone);
    await act.does();
    await person._settles();
    final isSent = person.server.waiting.any((one) => one.request == _request);
    final isOut =
        isSent &&
        (await person._goesOut() || await person._goesOut(byButton: true));
    if (!isOut) {
      held.complete();
      throw _Enough();
    }
    _held = held;
    await leaves(person, step.place!, act.name());
    throw _Enough();
  }

  late Completer<void> _held;

  Future<void> _doesAllAgain(Person person, int opener) async {
    for (var one = opener + 1; one <= _at; one++) {
      final step = _first[one];
      if (step.place != opener || step.opens) continue;
      if (!await person._redoes(one)) return;
    }
  }
}

class _LeavesWhileItIsSent extends _LeavesAt {
  _LeavesWhileItIsSent(super._first, super._tale, super._at, super._request);

  @override
  bool get isDone => true;

  @override
  String get situation => 'they go back while $_request is on its way';

  @override
  Future<void> leaves(Person person, int opener, String what) async {
    final first = _first[opener];
    _notes.add(
      '$what, and goes back while $_request is on its way',
      _reads(person._now, not: first.before, known: _first),
    );
    if (await person._redoes(opener)) {
      _notes.add(
        '${first.what} again, while $_request is on its way',
        _reads(person._now, not: first.after, known: _first),
      );
      final known = person.server.sent.length;
      await _doesAllAgain(person, opener);
      final fresh = person.server.sent.skip(known);
      final isTwice = fresh.any((one) => one.request == _request);
      if (isTwice && _request.startsWith('POST ')) {
        _tale.has('$situation, come again, and it is sent twice');
      }
    }
    final then = person._now;
    _held.complete();
    await person._settles(Person._rest, Person._second);
    _notes.add(
      'then the answer to $_request comes',
      _reads(person._now, not: then, known: _first),
    );
  }
}

class _LeavesTheRefusal extends _LeavesAt {
  _LeavesTheRefusal(super._first, super._tale, super._at, super._request);

  @override
  String get situation => 'they go back before $_request is refused';

  @override
  Future<void> leaves(Person person, int opener, String what) async {
    final first = _first[opener];
    final message = 'The server says no to $_request.';
    final failure = (
      sent: person.server.sent.last,
      status: 422,
      message: message,
    );
    final then = person._now;
    person._everSeen.addAll(then);
    person.server.refuses(_request, message);
    _held.complete();
    await person._settles();
    var isSaid = person._saysOneOf({failure});
    _notes.add(
      '$what, goes back, and only then $_request is refused',
      _reads(person._now, not: then, known: _first),
    );
    final isBack = await person._redoes(opener);
    if (isBack) {
      isSaid = isSaid || person._saysOneOf({failure});
      _notes.add(
        '${first.what} again, after $_request was refused',
        _reads(person._now, not: first.after, known: _first),
      );
    }
    if (!isSaid) _tale.has('$situation, and nobody tells them');
    if (!isBack) return;
    person.server.refuses(_request, message);
    await _doesAllAgain(person, opener);
    if (!await person._goesOut() || !await person._redoes(opener)) return;
    _notes.add(
      'reads the refusal of $_request, goes back, and ${first.what} again',
      _reads(person._now, not: first.after, known: _first),
    );
    await _doesAllAgain(person, opener);
    _notes.add(
      '$what once more, after it was refused',
      _reads(person._now, not: _first[_at].after, known: _first),
    );
  }
}

class _ChoosesAnother {
  _ChoosesAnother(this._tale);

  static const _most = 6;

  final _Tale _tale;

  Future<void> isLived() async {
    final plain = await _tale.isTold();
    for (final step in plain._steps) {
      if (step.others.isNotEmpty) _tale.notes.hasBegun = true;
      for (final other in _some(step.others)) {
        await _tale.isTold(
          turn: _Instead(plain._steps, _tale.notes, step, other),
        );
      }
    }
    final fields = {
      for (final step in plain._steps)
        if (step.isTyped) '${step.place} ${step.path}': step,
    };
    for (final step in fields.values) {
      await _tale.isTold(turn: _ChoosesAfterTyping(_tale.notes, step));
      if (!_takesAPhoneToo(step)) continue;
      await _tale.isTold(
        turn: _TypesAPhoneInstead(plain._steps, _tale.notes, step),
      );
    }
    await _asksForAnother(plain);
    await _choosesWhileItIsSent(plain);
    await _opensAnotherFirst(plain);
    await _tale.isTold(turn: _TheOtherWayRound(plain._steps, _tale.notes));
    for (final gain in plain.server.gains) {
      await _tale.isTold(turn: _HasOneBefore(plain._steps, _tale, gain));
    }
  }

  Future<void> _opensAnotherFirst(Person plain) async {
    final known = <String>{};
    for (final step in plain._steps.where((one) => one.opens)) {
      final asked = {
        for (final sent in step.sent)
          if (!sent.changes && !sent.isDirected) sent.request,
      };
      final kinds = asked.map(plain.server.patternOf).join(' ');
      if (kinds.isEmpty || !known.add(kinds)) continue;
      final (steps, notes) = (plain._steps, _tale.notes);
      final hasSent = steps.any(
        (one) =>
            one.place == step.index && one.sent.any((sent) => sent.changes),
      );
      for (final turn in [
        _OpensAnotherFirst(_tale, step, asked),
        if (!hasSent) _OpensAnotherAfter(steps, notes, step.index),
        _HasChangedSince(steps, notes, step.index, plain.server.kinds),
      ]) {
        await _tale.isTold(turn: turn);
      }
    }
  }

  Future<void> _asksForAnother(Person plain) async {
    final known = <String>{};
    for (final step in plain._steps) {
      final asked = {
        for (final sent in step.sent)
          if (!sent.changes && !sent.isDirected)
            plain.server.patternOf(sent.request),
      };
      for (final request in asked) {
        if (known.contains('${step.place} $request')) continue;
        Future<_AsksForAnother> isTold(_Comes older) async {
          final turn = _AsksForAnother(
            plain._steps,
            _tale.notes,
            step,
            request,
            older: older,
          );
          if (turn.canBe) await _tale.isTold(turn: turn);
          return turn;
        }

        for (final older in [_Comes.first, _Comes.last]) {
          final turn = await isTold(older);
          final seen = turn.seen;
          if (seen == null) break;
          known.add('${step.place} $request');
          if (_differs(seen, step.after).isEmpty) continue;
          final usual = (await isTold(_Comes.inTime)).seen ?? step.after;
          final differs = _differs(seen, usual);
          if (differs.isEmpty) continue;
          _tale.has(['${turn.situation}:', ...differs].join('\n'));
        }
      }
    }
  }

  Future<void> _choosesWhileItIsSent(Person plain) async {
    for (final (:at, :request) in _changesOf(plain)) {
      await _tale.isTold(turn: _ChoosesWhileItIsSent(_tale.notes, at, request));
      final place = plain._steps[at].place;
      final typed = plain._steps
          .take(at)
          .where((one) => one.isTyped && one.place == place)
          .lastOrNull;
      if (typed == null || typed.label.length < 2) continue;
      await _tale.isTold(
        turn: _CorrectsWhatIsRefused(_tale.notes, at, request, typed),
      );
    }
  }

  static List<_Option> _some(List<_Option> all) => [
    for (final (at, one) in all.indexed)
      if (all.length <= _most || at % (all.length / _most).ceil() == 0) one,
  ];
}

class _Instead extends _Turn {
  _Instead(this._first, this._notes, this._step, this._other);

  final List<_Step> _first;
  final _Notes _notes;
  final _Step _step;
  final _Option _other;
  final _said = <String>{};

  String get _head => '"${_other.text}" instead of "${_step.label}"';

  @override
  String get situation => _head;

  String _swaps(String text) => text
      .replaceAll(_step.label, '\u0000')
      .replaceAll(_other.text, _step.label)
      .replaceAll('\u0000', _other.text);

  @override
  String? aimOf(int index) => index == _step.index ? _other.path : null;

  @override
  Pattern meant(Pattern text, int index) => switch (text) {
    _ when index <= _step.index => text,
    final RegExp one => RegExp(
      one.pattern.replaceAll(_step.label, _other.text),
      caseSensitive: one.isCaseSensitive,
    ),
    _ => '$text'.replaceAll(_step.label, _other.text),
  };

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index < _step.index) return;
    final first = _first[step.index];
    _notes.add(_head, [
      for (final line in [
        ..._differs(
          [for (final one in step.sent) '-> $one'],
          [for (final one in first.sent) '-> $one'],
          swaps: _swaps,
        ).where((line) => line.startsWith('  + ')),
        ..._differs(step.after, first.after, swaps: _swaps),
      ])
        if (_said.add(line)) line,
    ]);
  }

  @override
  bool stopsAt(Person person, TestFailure failure) {
    if (person._acts.length <= _step.index + 1) return false;
    final why = _Tale._whyOf(failure).split(': [').first;
    _notes.add(_head, ['  and then $why']);
    return true;
  }
}

class _ChoosesAfterTyping extends _Turn {
  _ChoosesAfterTyping(this._notes, this._step);

  final _Notes _notes;
  final _Step _step;

  @override
  String get situation => 'they type "${_step.label}" and choose another one';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _step.index) return;
    final chosen = person._chosenHere;
    if (chosen == null) throw _Enough();
    _notes.hasBegun = true;
    final usual = person._optionOf(chosen);
    final half = _step.label.substring(0, (_step.label.length + 1) ~/ 2);
    for (final other in _ChoosesAnother._some(person._othersOf(chosen))) {
      await person._writes(act.target!, half);
      final then = person._now;
      if (!await person._chooses(other)) continue;
      _notes.add(
        'types "$half" and chooses "${other.text}"',
        _differs(person._now, then, swaps: (line) => line),
      );
      if (!await person._chooses(usual)) throw _Enough();
      _notes.add(
        'types "$half", chooses "${other.text}" and "${usual.text}" again',
        _differs(person._now, then),
      );
    }
    throw _Enough();
  }
}

enum _Comes { inTime, first, last }

class _AsksForAnother extends _Turn {
  _AsksForAnother(
    this._first,
    this._notes,
    this._step,
    this._asked, {
    required this.older,
  });

  final List<_Step> _first;
  final _Notes _notes;
  final _Step _step;
  final String _asked;
  final _Comes older;
  Completer<void>? _held;
  List<String>? seen;

  late final _isAskedHere =
      _step.isTyped && _step.label.length > 1 || _step.others.isNotEmpty;

  late final _earlier = _first
      .take(_step.index)
      .where((one) => _asks(one).difference(_asks(_step)).isNotEmpty)
      .lastOrNull;

  bool get canBe => _isAskedHere || _earlier != null;

  Set<String> _asks(_Step step) => {
    for (final one in step.sent)
      if (FakeServer.isOne(one.request, of: _asked)) '$one',
  };

  @override
  String get situation =>
      'after ${_step.what}, when the answer to an older $_asked comes ${older.name}, they see in the end';

  @override
  bool stopsAt(Person person, TestFailure failure) {
    _answers();
    return true;
  }

  void _answers() {
    if (!(_held?.isCompleted ?? true)) _held!.complete();
  }

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index == (_isAskedHere ? _step : _earlier!).index) {
      _held = person.server.holds(_asked, mark: 'older');
      if (older == _Comes.inTime) _answers();
      if (_isAskedHere && !await _asksFirst(person, act)) {
        _answers();
        throw _Enough();
      }
    }
    if (older != _Comes.first || step.index != _step.index) return;
    await _waitsForBoth(person, act);
    throw _Enough();
  }

  Future<bool> _asksFirst(Person person, _Act act) async {
    final known = person.server.sent.length;
    bool isAsked() => person.server.sent
        .skip(known)
        .any((one) => FakeServer.isOne(one.request, of: _asked));
    if (_step.isTyped) {
      final text = _step.label;
      for (final length in {(text.length + 1) ~/ 2, text.length - 1}) {
        await person._writes(act.target!, text.substring(0, length));
        if (isAsked()) return true;
      }
      return false;
    }
    final here = Person._routeOn(person._look());
    for (final other in _ChoosesAnother._some(_step.others)) {
      await person._chooses(other);
      if (isAsked()) return true;
      if (Person._routeOn(person._look()) != here) return false;
    }
    return false;
  }

  Future<void> _waitsForBoth(Person person, _Act act) async {
    Future<void> waits() =>
        _step.isTyped ? person.tester.pump(_tick) : person._settles();
    final newer = person.server.holds(_asked);
    await act.does();
    await person.tester.pump();
    await waits();
    final what = act.name();
    final then = person._now;
    final last = _first[_step.index].after;
    if (_without(then, [...last, Person._sign]).isNotEmpty) {
      _notes.add('$what, while an older $_asked is on its way', [
        '  as after it, but',
        ..._differs(then, last),
      ]);
    }
    _answers();
    await waits();
    _notes.add(
      '$what, and the older answer comes first',
      _differs(person._now, then),
    );
    await person._settles();
    newer.complete();
    await person._settles();
    seen = person._now;
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (_held == null) return;
    final isLast = step.index == _step.index;
    if (older == _Comes.inTime) {
      if (!isLast) return;
      seen = person._now;
      throw _Enough();
    }
    if (!person.server.hasAsked(_asked)) {
      _answers();
      throw _Enough();
    }
    if (!isLast) return;
    await person._settles(Person._rest, Person._second);
    final then = person._now;
    _answers();
    await person._settles();
    final now = person._now;
    seen = _differs(now, then).isEmpty ? step.after : now;
    throw _Enough();
  }
}

class _ChoosesWhileItIsSent extends _Turn {
  _ChoosesWhileItIsSent(this._notes, this._at, this._request);

  final _Notes _notes;
  final int _at;
  final String _request;

  @override
  String get situation => 'they choose something while $_request is on its way';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final held = person.server.holds(_request);
    await act.does();
    await person._settles();
    final chosen = person._chosenHere;
    if (chosen != null && person.server.hasAsked(_request)) {
      for (final other in _ChoosesAnother._some(person._othersOf(chosen))) {
        final then = person._now;
        if (!await person._chooses(other)) continue;
        _notes.add(
          '${act.name()}, and "${other.text}" while $_request is on its way',
          _differs(person._now, then),
        );
        break;
      }
    }
    final message = 'The server says no to $_request.';
    bool isSaid() => person._look().any((one) => one.text.contains(message));
    person.server.refuses(_request, message);
    held.complete();
    await person._settles(Person._rest, Person._second);
    final now = person._chosenHere;
    if (now == null || !isSaid()) throw _Enough();
    for (final other in _ChoosesAnother._some(person._othersOf(now))) {
      if (!await person._chooses(other)) continue;
      _notes.add('${act.name()} is refused, and then "${other.text}"', [
        if (isSaid()) '  still "$message"',
      ]);
      break;
    }
    throw _Enough();
  }
}

class _CorrectsWhatIsRefused extends _Turn {
  _CorrectsWhatIsRefused(this._notes, this._at, this._request, this._typed);

  final _Notes _notes;
  final int _at;
  final String _request;
  final _Step _typed;

  @override
  String get situation =>
      '$_request is refused, and they correct "${_typed.label}"';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _at) return;
    final message = 'The server says no to $_request.';
    bool isSaid() => person._look().any((one) => one.text.contains(message));
    person.server.refuses(_request, message);
    await act.does();
    await person._settles(Person._rest, Person._second);
    final (text, path) = (_typed.label, _typed.path ?? '');
    if (!isSaid() || person._at(path) == null) throw _Enough();
    await person._writes(
      find.byElementPredicate((one) => Person._isAt(one, path)),
      text.substring(0, text.length - 1),
    );
    _notes.add('${act.name()} is refused, and they correct "$text"', [
      if (isSaid()) '  still "$message"',
    ]);
    throw _Enough();
  }
}

typedef _Look = ({List<String> before, List<String> after});

class _OpensAnotherFirst extends _Turn {
  _OpensAnotherFirst(this._tale, this._step, this._asked);

  final _Tale _tale;
  final _Step _step;
  final Set<String> _asked;

  @override
  void sets(FakeServer server) => server.hasMuch = true;

  @override
  String get situation => 'they open another one before ${_step.what}';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) => true;

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _step.index) return;
    person.server.hasMuch = false;
    final button = await person._buttonOf(act);
    final copy = button == null ? null : person._copyOf(button);
    if (copy == null) throw _Enough();
    final (here, there) = (Person._pathOf(button!), Person._pathOf(copy));
    await _looksInto(person, here);
    final usual = await _looksInto(person, here);
    final other = await _looksInto(person, there, mark: _otherOne);
    final again = await _looksInto(person, here);
    _tells(
      'before the answer for this one is there',
      _without(again.before, [...usual.before, ...usual.after]),
    );
    _tells('in the end', _differs(again.after, usual.after));
    if (_differs(other.after, usual.after).isEmpty) throw _Enough();
    await _hearsLate(person, here, there, usual, isFirst: true);
    await _hearsLate(person, here, there, usual, isFirst: false);
    throw _Enough();
  }

  Future<void> _hearsLate(
    Person person,
    String here,
    String there,
    _Look usual, {
    required bool isFirst,
  }) async {
    final late = _holds(person, _otherOne);
    final isIn = await person._entersAt(there);
    final isAsked = _asked.any(person.server.hasAsked);
    if (!isIn || !isAsked || !await person._goesOut(byButton: true)) {
      person.server.holdsNothing();
      throw _Enough();
    }
    person.server.forgetsHolds();
    final mine = isFirst ? _holds(person, null) : <Completer<void>>[];
    await person._entersAt(here);
    late.forEach(_comes);
    await person._settles();
    _tells(
      'when the answer for the other one comes late',
      _without(person._now, [...usual.before, ...usual.after]),
    );
    mine.forEach(_comes);
    await person._settles();
    person.server.holdsNothing();
    _tells('in the end', _differs(person._now, usual.after));
    if (!await person._goesOut(byButton: true)) throw _Enough();
  }

  static void _comes(Completer<void> one) => one.complete();

  static const _otherOne = 'the other one';

  List<Completer<void>> _holds(Person person, String? mark) => [
    for (final one in _asked) person.server.holds(one, mark: mark),
  ];

  Future<_Look> _looksInto(Person person, String path, {String? mark}) async {
    final known = person.server.sent.length;
    final held = _holds(person, mark);
    final isIn = await person._entersAt(path);
    final before = person._now;
    held.forEach(_comes);
    await person._settles();
    person.server.holdsNothing();
    final after = person._now;
    final isAsked = person.server.sent
        .skip(known)
        .any((one) => _asked.contains(one.request));
    if (!isIn || mark != null && !isAsked) throw _Enough();
    if (!await person._goesOut(byButton: true)) throw _Enough();
    return (before: before, after: after);
  }

  void _tells(String when, List<String> lines) {
    if (lines.isEmpty) return;
    _tale.has(['$situation, and $when they see:', ...lines].join('\n'));
  }
}

class _TheOtherWayRound extends _Turn {
  _TheOtherWayRound(this._first, this._notes);

  final List<_Step> _first;
  final _Notes _notes;
  final _said = <String>{};

  @override
  void sets(FakeServer server) => server.isTurned = true;

  @override
  String get situation => 'with every list the other way round';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) => true;

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    final alike = [
      if (act.target case final target?)
        for (final one in person._reachable(target))
          if (person._itself(one).button case final button?)
            person._kindOf(button),
    ];
    if (alike.toSet().length < alike.length) throw _Enough();
  }

  @override
  Future<void> after(Person person, _Step step) async {
    final first = _first[step.index];
    List<String> sent(_Step one, {required bool changes}) => [
      for (final sent in one.sent)
        if (sent.changes == changes) '-> $sent',
    ];
    List<String> told(_Step one) => [
      ...sent(one, changes: true),
      ...one.after.where((line) => line.startsWith('(x) ')),
    ];
    final hasSent = step.sent.any((one) => one.changes);
    if (hasSent) _said.clear();
    _notes.add('${step.what}, $situation', [
      if (hasSent)
        for (final line in _without(told(first), told(step)))
          if (line.startsWith('(x) ')) '  - $line',
      for (final line in _without(told(step), told(first)))
        if (_said.add(line)) '  + $line',
      ...await isMissing(person, step),
    ]);
    final isElsewhere = _without(
      sent(step, changes: false),
      sent(first, changes: false),
    ).isNotEmpty;
    if (isElsewhere) throw _Enough();
  }

  Future<List<String>> isMissing(Person person, _Step step) async => const [];
}

class _HasOneBefore extends _TheOtherWayRound {
  _HasOneBefore(List<_Step> first, this._tale, this._gain)
    : super(first, _tale.notes);

  static final _isChosen = RegExp(r'^\((x| )\) ');
  static final _edge = RegExp(r'^\[|\]$');

  static List<String> _partsOf(String line) =>
      line.replaceAll(_edge, '').split(' | ');

  final _Tale _tale;
  final Gain _gain;
  final _theirs = <int?, List<String>>{};
  bool _hasMore = false;

  @override
  void sets(FakeServer server) => server.hadBefore = _gain;

  @override
  String get situation => 'with one in ${_gain.request} already';

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    await super.before(person, step, act);
    final server = person.server;
    final made = _first[step.index].sent
        .where((one) => one.changes && !one.isDirected)
        .firstOrNull
        ?.request;
    if (made == null) return;
    person._everSeen.addAll([...person._now, ..._first[step.index].after]);
    final here = Person._routeOn(person._look());
    server.loses(made);
    await act.does();
    await person._settles();
    final failure = (sent: server.sent.last, status: 0, message: null);
    final isHere = Person._routeOn(person._look()) == here;
    final isSaid = isHere
        ? await person._hears(() => {failure})
        : person._saysPlainly({failure});
    if (!isSaid) {
      _tale.has(
        '$situation, $made loses its connection, and nobody tells them',
      );
    }
    if (!await person._canSoonDo(act)) throw _Enough();
    person._told = server.sent.length;
  }

  @override
  Future<void> after(Person person, _Step step) async {
    for (final one in step.sent.where((one) => one.changes)) {
      _Untouched.hasOneAlready(one.request);
    }
    await super.after(person, step);
  }

  @override
  Future<List<String>> isMissing(Person person, _Step step) async {
    List<String> plainly(List<String> lines) => [
      for (final line in lines) line.replaceFirst(_isChosen, ''),
    ];
    final place = person._places.lastOrNull?.step;
    final now = plainly(step.after);
    final first = plainly(_first[step.index].after);
    _hasMore =
        _hasMore || step.sent.any((one) => one.changes && !one.isDirected);
    if (!_hasMore) {
      _theirs[place] = _without(now, first);
      return const [];
    }
    final theirs = _without(_theirs.remove(place) ?? const [], first);
    if (theirs.isEmpty || person.server.isTheirsUsed) return const [];
    if (theirs.any(now.contains)) return const [];
    final known = {...first.expand(_partsOf)};
    final words = {...theirs.expand(_partsOf)}.difference(known);
    if (words.isEmpty) return const [];
    final isBelow = await person._isThereAtAll(
      find.byElementPredicate(
        (one) => words.contains(Person._textOf(one.widget)),
      ),
    );
    return [if (!isBelow) '  the older one is gone: ${theirs.first}'];
  }
}

class _OpensAnotherAfter extends _Turn {
  _OpensAnotherAfter(this._first, this._notes, this._opener);

  final List<_Step> _first;
  final _Notes _notes;
  final int _opener;
  String? _there;

  @override
  void sets(FakeServer server) => server.hasMuch = true;

  @override
  String get situation => 'after all they did there they open another one';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) => true;

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index != _opener) return;
    person.server.hasMuch = false;
    final button = await person._buttonOf(act);
    final copy = button == null ? null : person._copyOf(button);
    if (copy == null) throw _Enough();
    _there = Person._pathOf(copy);
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.left == _opener) await _opensIt(person);
  }

  @override
  Future<void> atTheEnd(Person person) async {
    if (person._places.lastOrNull?.step != _opener) return;
    if (await person._goesOut(byButton: true)) await _opensIt(person);
  }

  Future<void> _opensIt(Person person) async {
    final first = _first[_opener];
    if (!await person._entersAt(_there!)) throw _Enough();
    final differs = _differs(person._now, first.after);
    _notes.add('${first.what}, and after all they did there another one', [
      ...differs,
      if (differs.isEmpty && person._icons != first.icons) _anotherIcon,
    ]);
    throw _Enough();
  }
}

class _HasChangedSince extends _Turn {
  _HasChangedSince(this._first, this._notes, this._at, this._states);

  final List<_Step> _first;
  final _Notes _notes;
  final int _at;
  final Map<String, Set<String>> _states;

  @override
  String get situation => 'it has changed since they saw it';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) => true;

  @override
  Future<void> before(Person person, _Step step, _Act act) async {
    if (step.index == _at) person.server.movesOn(_states);
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index != _at) return;
    if (person.server.hasOtherNews) {
      _notes.add('${step.what}, and $situation', [
        ..._differs(step.after, _first[_at].after),
        ...person._stillOld,
      ]);
    }
    throw _Enough();
  }
}

class _GoesAbroad {
  _GoesAbroad(this._tale);

  final _Tale _tale;

  Future<void> isLived() async {
    final here = await _tale.isTold();
    final there = await _tale.isTold(
      turn: _InTheOtherLanguage(here._steps, _tale),
      isAbroad: true,
    );
    if (!_tale.isInMainLanguage || _tale.problems.isNotEmpty) return;
    for (final step in here._steps.where(_takesAPhoneToo)) {
      await _tale.isTold(
        turn: _TypesAPhone(here._steps, _tale, step),
        isAbroad: true,
      );
    }
    final words = <String, String>{};
    for (final (at, step) in there._steps.indexed) {
      for (final MapEntry(:key, :value) in here._steps[at].words.entries) {
        final other = step.words[key];
        final isTheSame = other == value;
        final isData =
            there.server.isData(value) ||
            value.length < 4 ||
            !value.contains(Person._letter);
        if (other == null || isTheSame && isData) continue;
        words.putIfAbsent(value, () => other);
      }
    }
    _Dictionary.compares(words, _tale._varies);
  }
}

final _aPhone = RegExp(
  'phone|mobile|\u0647\u0627\u062a\u0641|\u0645\u0648\u0628\u0627\u064a\u0644|\u062c\u0648\u0627\u0644|\u0645\u062d\u0645\u0648\u0644',
  caseSensitive: false,
);

bool _takesAPhoneToo(_Step step) {
  if (!step.isTyped || !step.typed.contains(Person._letter)) return false;
  final at = step.after.indexWhere((line) => line.contains('${step.typed}>'));
  if (at < 0) return false;
  return step.after.sublist(math.max(0, at - 1), at + 1).any(_aPhone.hasMatch);
}

const _aNumber = '0100 123 4567';

class _TypesAPhoneInstead extends _Turn {
  _TypesAPhoneInstead(this._first, this._notes, this._step);

  final List<_Step> _first;
  final _Notes _notes;
  final _Step _step;

  String get _head => 'types "$_aNumber" instead of "${_step.typed}"';

  @override
  String get situation => 'they ${_head.replaceFirst('types', 'type')}';

  @override
  String? typedAt(int index) => index == _step.index ? _aNumber : null;

  @override
  bool stopsAt(Person person, TestFailure failure) {
    if (person._acts.length <= _step.index + 1) return false;
    _notes.add(_head, [
      '  and then ${_Tale._whyOf(failure).split(': [').first}',
    ]);
    return true;
  }

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index < _step.index) return;
    final made = step.sent.where((one) => one.changes);
    _notes.add(_head, [
      if (step.index == _step.index)
        ..._differs(step.after, _first[step.index].after),
      for (final one in made) '  + -> $one',
    ]);
    if (made.isNotEmpty) throw _Enough();
  }
}

class _TypesAPhone extends _InTheOtherLanguage {
  _TypesAPhone(super._first, super._tale, this._step);

  final _Step _step;

  @override
  String get situation => 'they type a phone number instead';

  @override
  bool takes(String error) => true;

  @override
  bool stopsAt(Person person, TestFailure failure) => true;

  @override
  String? typedAt(int index) => index == _step.index ? keyed(_aNumber) : null;

  @override
  Future<void> after(Person person, _Step step) async {
    if (step.index <= _step.index) return;
    final sent = step.sent.where((one) => one.changes).firstOrNull;
    if (sent == null) return;
    if ('$sent'.contains(_InTheOtherLanguage._east)) {
      _tale.has(
        'where they typed "${_step.typed}" a phone number fits too, and the digits of the other language are sent as they are: $sent',
      );
    }
    throw _Enough();
  }
}

class _InTheOtherLanguage extends _Turn {
  _InTheOtherLanguage(this._first, this._tale);

  final List<_Step> _first;
  final _Tale _tale;

  @override
  String get situation => 'in the other language';

  static final _west = RegExp(r'[0-9]');
  static final _east = RegExp('[\u0660-\u0669\u06f0-\u06f9]');
  static const _zeros = {'ar': 0x660, 'ckb': 0x660, 'fa': 0x6f0, 'ur': 0x6f0};

  @override
  String keyed(String text) {
    final zero = _tale.isInMainLanguage
        ? _zeros[otherLanguage?.languageCode]
        : null;
    if (zero == null) return text;
    return text.replaceAllMapped(
      _west,
      (digit) => String.fromCharCode(zero + int.parse(digit[0]!)),
    );
  }

  static String _digitsOf(String text) => [
    for (final digit in RegExp(
      '${_west.pattern}|${_east.pattern}',
    ).allMatches(text))
      '${digit[0]!.codeUnitAt(0) & 0xf}',
  ].join();

  @override
  Future<void> afterKeyed(Person person, Finder field, String text) async {
    final there = field.evaluate().firstOrNull;
    if (there == null) return;
    final shown = Person._typedIn(there.widget);
    final usual = _first[person._step!.index].typed;
    if (_digitsOf(shown) == _digitsOf(usual)) return;
    _tale.has(
      'the keyboard of the other language types "${keyed(text)}", and the field takes "$shown"',
    );
    await person.tester.enterText(field, text);
  }

  @override
  String? aimOf(int index) => _first[index].path;

  @override
  int? linkOf(int index) => _first[index].link;

  @override
  Future<void> after(Person person, _Step step) async {
    List<String> sent(_Step one) => [
      for (final sent in one.sent)
        if (sent.changes || '$sent'.contains(_east)) '$sent',
    ];
    final usual = sent(_first[step.index]);
    final numbers = _without(sent(step), usual).where(_east.hasMatch);
    if (numbers.isNotEmpty) {
      _tale.has('the server gets other digits in the other language: $numbers');
    }
    final seen = person._look();
    final own = [
      for (final one in seen)
        if (one.element.widget is! EditableText)
          person.server.withoutData(one.text),
    ];
    final west = own.where(_west.hasMatch).firstOrNull;
    final east = own.where(_east.hasMatch).firstOrNull;
    if (west != null && east != null) {
      _tale.has('one screen has two kinds of digits: "$west" and "$east"');
    }
    for (final one in seen) {
      final number = person._readBackwards(one.element);
      if (number == null) continue;
      _tale.has('the parts of "$number" are read in the wrong order');
    }
  }
}

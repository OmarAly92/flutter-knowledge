part of 'story.dart';

typedef _Seen = ({
  Element element,
  String text,
  String shown,
  Element? button,
  bool? chosen,
});

typedef _Act = ({
  String Function() name,
  Finder? target,
  bool isRepeatable,
  Future<void> Function() does,
});

typedef _Link = ({String text, int start, int end});

const _cutOff = 'outside the screen, and nothing scrolls there';

typedef _Option = ({String path, String text});

typedef _Choice = ({List<String> now, List<String> was, List<String> besides});

typedef _Place = ({
  ModalRoute<Object?> route,
  ModalRoute<Object?> from,
  int step,
});

class _Step {
  _Step(this.index, {required this.place, required this.before});

  final int index;
  final int? place;
  final List<String> before;
  String what = '';
  String label = '';
  int? left;
  String? path;
  int link = 0;
  bool opens = false;
  bool canRefresh = false;
  bool isTyped = false;
  String typed = '';
  List<_Option> others = const [];
  _Choice? choice;
  List<String> after = const [];
  String icons = '';
  List<String>? whileWaiting;
  List<Sent> sent = const [];
  Map<String, String> words = const {};

  String get name => label.isEmpty ? what : label;
}

abstract class _Turn {
  String get situation;

  Day? get day => null;

  void sets(FakeServer server) {}

  String keyed(String text) => text;

  String? typedAt(int index) => null;

  Future<void> afterKeyed(Person person, Finder field, String text) async {}

  String? aimOf(int index) => null;

  int? linkOf(int index) => null;

  Pattern meant(Pattern text, int index) => text;

  Future<void> before(Person person, _Step step, _Act act) async {}

  Future<void> after(Person person, _Step step) async {}

  Future<void> atTheEnd(Person person) async {}

  bool stopsAt(Person person, TestFailure failure) => false;

  bool takes(String error) => false;
}

class _Enough implements Exception {}

class _Drawn {
  static int frames = 0;
  static bool _isWatched = false;
  static List<Element>? _elements;
  static final _names = <Type, String>{};
  static final _fitting = <RegExp, Map<Type, bool>>{};

  static void begins() {
    frames++;
    _elements = null;
    if (_isWatched) return;
    _isWatched = true;
    WidgetsBinding.instance.addPersistentFrameCallback((_) {
      frames++;
      _elements = null;
    });
  }

  static List<Element> get elements =>
      _elements ??= [...find.byElementPredicate((_) => true).evaluate()];

  static String nameOf(Type type) => _names[type] ??= '$type';

  static bool isOf(RegExp kind, Widget widget) =>
      (_fitting[kind] ??= {})[widget.runtimeType] ??= kind.hasMatch(
        nameOf(widget.runtimeType),
      );
}

class _Shown extends MatchFinder {
  _Shown(this._fits);

  final bool Function(Element one) _fits;

  @override
  String get description => 'what a person sees';

  @override
  Iterable<Element> get allCandidates => _Drawn.elements;

  @override
  bool matches(Element candidate) => _fits(candidate);
}

class _IfThere extends ChainedFinder {
  _IfThere(super.parent);

  @override
  String get description => describeMatch(Plurality.many);

  @override
  String describeMatch(Plurality plurality) => parent.describeMatch(plurality);

  @override
  Iterable<Element> filter(Iterable<Element> parentCandidates) {
    try {
      return parentCandidates.toList();
    } on StateError {
      return const [];
    } on RangeError {
      return const [];
    }
  }
}

const _tick = Duration(milliseconds: 100);
const _moment = Duration(milliseconds: 1200);

class Person {
  Person._(this.tester, this.server, this._story, this._failures, this._turn);

  final WidgetTester tester;
  final FakeServer server;
  final Written _story;
  final Written _failures;
  final _Turn? _turn;
  final _acts = <_Act>[];
  final _steps = <_Step>[];
  final _places = <_Place>[];
  ModalRoute<Object?>? _route;
  bool _isActing = false;
  final _owed = <String>[];
  final _given = <String>[];
  final _everSeen = <String>{};
  final _heard = <String>{};
  final _ticking = <String>{};
  final _besides = <String>{};
  final _lastOn = Expando<List<String>>();
  List<String> _before = const [];
  String _iconsBefore = '';
  int _movedBefore = 0;
  int _told = 0;
  Set<Failed> _unsaid = const {};
  Set<Sent> _waitingBefore = const {};
  List<String>? _unsigned;
  ({Offset place, Element on, String said, String kind})? _finger;

  static final _program = RegExp(
    r'\bnull\b|Instance of|\bNaN\b|\bInfinity\b|\{\w*\}'
    r'|(?<![\w@./-])([a-z]+(_[a-z]+)+|[A-Z]+(_[A-Z]+)+|[a-z]{3,}[A-Z][a-z]+)(?![\w@]|\.\w)'
    r'|\b[A-Z][a-z]{2,}\w*\.(?!(docx|xlsx|pptx|jpeg|heic|webp|webm|info)\b)[a-z]{4,}(?![\w@])'
    r'|^[a-z]\w*(\.\w+)*\.\w{5,}$',
  );
  static final _working = RegExp(
    '^[^<]*(progressindicator|activityindicator|shimmer|skeleton|loader|loading|spinner|spinkit)',
    caseSensitive: false,
  );
  static final _still = RegExp(
    '^[^<]*(shimmer|skeleton)',
    caseSensitive: false,
  );
  static final _digits = [
    TextInputType.number.index,
    TextInputType.phone.index,
    TextInputType.datetime.index,
  ];
  static final _letter = RegExp(r'\p{L}', unicode: true);
  static final _aLetter = RegExp(r'[\p{L}\p{N}]', unicode: true);
  static final _icon = RegExp(r'^(Icon|ImageIcon|Image|SvgPicture)$');
  static final _typed = RegExp('<[^>]*>');
  static final _passing = RegExp('SnackBar|Toast|Flushbar');
  static final _unseen = RegExp('[\u200e\u200f\u2066-\u2069]');

  Size get _whole => tester.view.physicalSize / tester.view.devicePixelRatio;

  Finder get _again => words(RegExp(RegExp.escape(tryAgain)));

  Future<void> _opens(Map<String, Object> saved, Locale? locale) async {
    final small = server.day == Day.small;
    tester.view
      ..devicePixelRatio = 1
      ..physicalSize = small ? const Size(320, 568) : const Size(390, 844);
    tester.platformDispatcher.textScaleFactorTestValue = small ? 1.3 : 1;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    rootBundle.clear();
    await tester.runAsync(_loadFonts);
    _Drawn.begins();
    await _does(() => 'opens the app', () async {
      await tester.pumpWidget(const SizedBox());
      rootBundle.clear();
      await tester.runAsync(() => startApp(server, saved));
      server.isDrawn = () => tester.binding.endOfFrame;
      _isGivenAPhone();
      await tester.pumpWidget(theApp(locale));
      for (var one = 0; one < 12 && _look().isEmpty; one++) {
        await tester.runAsync(
          () => Future<void>.delayed(Duration(milliseconds: 1 << one ~/ 2)),
        );
        await tester.pump();
      }
    }, time: const Duration(seconds: 3));
  }

  static const _links = MethodChannel('plugins.flutter.io/url_launcher');

  void _isGivenAPhone() {
    final phone = tester.binding.defaultBinaryMessenger;
    Object? copied;
    phone.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') {
        copied = (call.arguments as Map)['text'];
        _given.add('copies "$copied"');
      }
      return switch (call.method) {
        'Clipboard.getData' when copied != null => {'text': copied},
        'Clipboard.hasStrings' => {'value': copied != null},
        _ => null,
      };
    });
    phone.setMockMethodCallHandler(_links, (call) async {
      if (call.method == 'launch') {
        _given.add('opens "${(call.arguments as Map)['url']}"');
      }
      return true;
    });
    addTearDown(() {
      phone
        ..setMockMethodCallHandler(SystemChannels.platform, null)
        ..setMockMethodCallHandler(_links, null);
    });
  }

  Future<void> _leaves() async {
    await tester.pump(const Duration(seconds: 10));
    for (var one = 0; server.open > 0 && one < 50; one++) {
      await tester.pump(_tick);
    }
  }

  static bool _hasFonts = false;

  static Future<void> _loadFonts() async {
    if (_hasFonts) return;
    _hasFonts = true;
    final manifest = await rootBundle.loadString('FontManifest.json');
    final families = (json.decode(manifest) as List)
        .cast<Map<String, Object?>>();
    for (final family in families) {
      final loader = FontLoader(family['family']! as String);
      for (final font in family['fonts']! as List) {
        loader.addFont(rootBundle.load((font as Map)['asset'] as String));
      }
      await loader.load();
    }
    if (families.any((family) => family['family'] == 'Roboto')) return;
    final engine = Platform.resolvedExecutable.split(
      RegExp(r'[/\\]engine[/\\]'),
    );
    final usual = FontLoader('Roboto');
    for (final weight in const ['Regular', 'Medium', 'Bold']) {
      final file = File('${engine.first}/material_fonts/Roboto-$weight.ttf');
      if (!file.existsSync()) return;
      usual.addFont(file.readAsBytes().then(ByteData.sublistView));
    }
    await usual.load();
  }

  Finder _aimed(Finder usual) {
    final path = _turn?.aimOf(_acts.length);
    if (path == null) return usual;
    final there = _Shown((one) => _isAt(one, path));
    final isElsewhere = there.evaluate().isEmpty && usual.evaluate().isNotEmpty;
    return isElsewhere ? usual : there;
  }

  Pattern _meant(Pattern text) => _turn?.meant(text, _acts.length) ?? text;

  void _notes(void Function(_Step step) what) {
    if (_steps.length < _acts.length) what(_step!);
  }

  Future<void> taps(Pattern text, {bool last = false}) {
    final meant = _meant(text);
    final target = _aimed(
      _Shown(
        (one) =>
            (_says(one.widget, meant) || _isNamed(one, meant)) && _isOnTop(one),
      ),
    );
    var wasChosen = true;
    var said = '$meant';
    return _does(
      () => 'taps "$said"',
      target: target,
      () async {
        final one = await _find(target, meant, last: last);
        final links = _linksOf(one.widget);
        final aim = _turn?.linkOf(_step!.index);
        final link = aim == null
            ? links.where((link) => _fits(link.text, meant))
            : links.skip(aim).take(1);
        final around = _itself(one);
        said = link.isEmpty
            ? _textOf(one.widget) ?? _nameOf(one)
            : link.first.text;
        expect(
          link.isNotEmpty || around.button != null,
          isTrue,
          reason: '"$said" can not be tapped',
        );
        wasChosen = around.chosen ?? true;
        _notes((step) {
          step.label = said;
          if (link.isNotEmpty) step.link = links.indexOf(link.first);
          if (link.isNotEmpty || around.chosen == null) return;
          if (server.day == Day.undecided) {
            step.others = _othersOf(around.button!, like: one);
          } else if (server.day == Day.restless) {
            step.choice = _choiceAt(around.button!);
          } else if (server.day == Day.good) {
            _besides.addAll(_rivalsOf(around.button!).map(_wordsIn));
          }
        });
        await _touches(
          around.button ?? one,
          link.isEmpty ? _middleOf(one) : _placeOfLink(one, link.first),
        );
      },
      then: () {
        _notes((step) {
          if (step.others.any((one) => _isChosenAt(one.path))) {
            step.others = const [];
          }
        });
        final after = _reachable(target);
        if (wasChosen || after.isEmpty) return;
        expect(
          after.map((one) => _itself(one).chosen ?? true),
          contains(true),
          reason: 'after taps "$said" it is not marked as the chosen one',
        );
      },
    );
  }

  Future<void> tapsOn(String name, Finder target) {
    final aim = _aimed(_IfThere(target));
    return _does(() => 'taps $name', target: aim, () async {
      final one = await _find(aim, name);
      await _touches(_around(one).button ?? one, _middleOf(one));
    });
  }

  Future<void> types(String usual, {Finder? into}) async {
    final text = _turn?.typedAt(_acts.length) ?? usual;
    final field = _aimed(
      into == null ? _here((widget) => widget is EditableText) : _IfThere(into),
    );
    await _does(() => 'types "$text"', target: field, () async {
      if (field.evaluate().isEmpty) await _bringUp(field, 'a field');
      final inside = find.descendant(
        of: field.last,
        matching: find.byType(EditableText),
        matchRoot: true,
      );
      _notes((step) {
        step
          ..isTyped = true
          ..label = text
          ..path = _pathOf(inside.evaluate().single);
      });
      final box = inside.evaluate().single.widget as EditableText;
      expect(
        !_digits.contains(box.keyboardType.index) || !text.contains(_letter),
        isTrue,
        reason: 'the keyboard has no letters to type "$text"',
      );
      final isNumber = _digits.contains(box.keyboardType.index);
      final keyed = isNumber ? _turn?.keyed(text) ?? text : text;
      if (_typedIn(box) == keyed) {
        await tester.enterText(inside, keyed.substring(0, keyed.length - 1));
        await tester.pump(_tick);
      }
      await _keysIn(inside, keyed);
      if (keyed != text) await _turn?.afterKeyed(this, inside, text);
      final now = inside.evaluate().firstOrNull?.widget;
      final typed = now == null ? '' : _typedIn(now);
      _notes((step) => step.typed = typed);
      expect(
        _isMixedUp(keyed, typed),
        isFalse,
        reason: 'they type "$keyed", and the field turns it into "$typed"',
      );
    });
    final pad = tester.view.viewInsets.bottom;
    if (pad == 0 || field.evaluate().isEmpty) return;
    expect(
      tester.getRect(field.last).bottom,
      lessThanOrEqualTo(_whole.height - pad),
      reason: 'the keyboard covers the field in which they type "$text"',
    );
    if (_hasKeyToClose) return;
    for (final one in _wokenUp(_steps.last)) {
      expect(
        _middleOf(one).dy,
        lessThan(_whole.height - pad),
        reason: _covers(_wordless(one)),
      );
    }
  }

  static String _covers(Object name) =>
      'the number pad covers "$name", and it has no key to close it';

  Set<Element> _wokenUp(_Step step) {
    final seen = _look();
    return {
      for (final one in seen)
        if (one.button case final button? when _listAround(button) == null)
          if (_without(
            _linesOf([...seen.where((other) => other.button == button)]),
            step.before,
          ).isNotEmpty)
            button,
    };
  }

  static bool _isMixedUp(String typed, String now) {
    List<String> marksOf(String text) => [
      for (final one in _aLetter.allMatches(text)) one[0]!,
    ];
    final (was, all) = (marksOf(typed), marksOf(now));
    return was.join() != all.join() &&
        (was..sort()).join() == (all..sort()).join();
  }

  Future<void> _keysIn(Finder field, String text) async {
    if (text.isEmpty) return tester.enterText(field, text);
    await tester.showKeyboard(field);
    var mine = '';
    for (final (at, key) in text.characters.indexed) {
      final box = FocusManager.instance.primaryFocus?.context
          ?.findAncestorStateOfType<EditableTextState>();
      if (box == null) return;
      final now = at == 0 ? TextEditingValue.empty : box.textEditingValue;
      final (before, after) = at == 0 || !now.selection.isValid
          ? (now.text, '')
          : (
              now.selection.textBefore(now.text),
              now.selection.textAfter(now.text),
            );
      final isThere = before != mine && before.endsWith(key);
      if (isThere && !_aLetter.hasMatch(key)) continue;
      mine = '$before$key';
      tester.testTextInput.updateEditingValue(
        TextEditingValue(
          text: '$mine$after',
          selection: TextSelection.collapsed(offset: mine.length),
        ),
      );
      await tester.pump();
    }
  }

  Future<void> goesBack() =>
      _does(() => 'goes back', () => tester.binding.handlePopRoute());

  Future<void> pullsDown() => _does(
    () => 'pulls down',
    () => _pulls(
      _here((widget) => widget is Scrollable).evaluate().firstWhere(_isAList),
    ),
    isReload: true,
    isRepeatable: true,
  );

  bool _isAList(Element one) =>
      one.widget is Scrollable &&
      _positionOf(one).axis == Axis.vertical &&
      _isSeen(one);

  Future<void> _pulls(Element list) async {
    _positionOf(list).jumpTo(_positionOf(list).minScrollExtent);
    await tester.pump(_tick);
    await _drags(_middleOf(list), const Offset(0, 400));
  }

  static final _refreshes = RegExp('RefreshIndicator|PullToRefresh|Refresher');

  Element? get _canRefresh {
    Element? list;
    for (final one in _here(
      (widget) => _Drawn.isOf(_refreshes, widget),
    ).evaluate()) {
      _hasInside(one, (child) {
        if (_isAList(child)) list ??= child;
        return list != null;
      });
    }
    return list;
  }

  Future<void> swipes(Pattern text) {
    final meant = _meant(text);
    final target = _aimed(words(meant));
    return _does(() => 'swipes "$meant" away', target: target, () async {
      final one = await _find(target, meant);
      final around = one.findAncestorWidgetOfExactType<Directionality>();
      final isLeft = around?.textDirection != TextDirection.rtl;
      await _drags(_middleOf(one), Offset(isLeft ? -400 : 400, 0));
    });
  }

  Future<void> does(String name, Future<void> Function() act) =>
      _does(() => name, isRepeatable: true, () async {
        _isActing = false;
        await act();
        _isActing = true;
      });

  Future<void> _drags(Offset from, Offset by) async {
    await tester.flingFrom(from, by, 1000);
    await tester.pump();
    await tester.pump(_second);
  }

  Future<void> looksFor(Pattern text) {
    final meant = _meant(text);
    final target = _aimed(
      _here((widget) => _textOf(widget)?.contains(meant) ?? false),
    );
    var said = '$meant';
    return _does(
      () => 'looks for "$said"',
      target: target,
      isRepeatable: true,
      () async {
        await _bringUp(target, meant);
        final one = target.evaluate().first;
        _notes((step) => step.path = _pathOf(one));
        said = _textOf(one.widget)!;
      },
    );
  }

  Future<void> waits([Duration time = _moment]) =>
      _does(() => 'waits', () async {}, time: time, rests: false);

  Finder words(Pattern text) => _here((widget) => _says(widget, text));

  bool _says(Widget widget, Pattern text) =>
      _fits(_textOf(widget) ?? '', text) ||
      _linksOf(widget).any((link) => _fits(link.text, text));

  bool _isNamed(Element one, Pattern text) =>
      _isWordless(one) && _fits(_nameOf(one), text);

  bool _isWordless(Element one) =>
      _isButton(one) &&
      _pageOf(one) != null &&
      !_hasInside(one, (child) => _isButton(child) || _hasText(child)) &&
      !(_around(one).button != null && _isTick(one));

  static bool _hasText(Element one) =>
      one.widget is EditableText || (_textOf(one.widget) ?? '').isNotEmpty;

  static bool _fits(String shown, Pattern text) =>
      shown.isNotEmpty &&
      (text is String
          ? shown == text || '[$shown]' == text
          : shown.contains(text));

  static Finder _here(bool Function(Widget widget) fits) =>
      _Shown((one) => fits(one.widget) && _isOnTop(one));

  static bool _isOnTop(Element one) {
    Element? at = one;
    while (at != null) {
      final route = _routeOf(at);
      if (route == null) return true;
      if (!route.isCurrent) return false;
      at = route.navigator?.context as Element?;
    }
    return true;
  }

  static Element? _pageOf(Element one) {
    Element? page;
    one.visitAncestorElements((parent) {
      if (parent.widget is PageStorage) page = parent;
      return page == null;
    });
    return page;
  }

  static ModalRoute<Object?>? _routeOf(Element one) {
    final page = _pageOf(one);
    return page == null ? null : ModalRoute.of(page);
  }

  static ScrollableState? _listAround(Element one) =>
      one.findAncestorStateOfType<ScrollableState>();

  _Step? _step;

  bool get _isWritten =>
      _turn == null && const [Day.good, Day.bad, Day.slow].contains(server.day);

  Future<void> _does(
    String Function() name,
    Future<void> Function() act, {
    Finder? target,
    Duration time = _moment,
    bool rests = true,
    bool isReload = false,
    bool isRepeatable = false,
    void Function()? then,
  }) async {
    _isActing = true;
    if (_acts.isNotEmpty && rests && !_isPassing(target)) {
      await _settles(_rest, _second);
    }
    server.beginsStep(isReload: isReload);
    final one = (
      name: name,
      target: target,
      isRepeatable: isRepeatable,
      does: act,
    );
    final step = _step = _Step(
      _acts.length,
      place: _places.lastOrNull?.step,
      before: _before,
    );
    _acts.add(one);
    await _turn?.before(this, step, one);
    _waitingBefore = {...server.waiting};
    _given.clear();
    _finger = null;
    _unsigned = null;
    _iconsBefore = _icons;
    _movedBefore = tester.binding.transientCallbackCount;
    await act();
    final what = step.what = name();
    await tester.pump();
    await tester.pump(_tick);
    var isRedrawn = _icons != _iconsBefore;
    await _settles(time, _tick, what);
    if (_unsigned case final then?) {
      final now = _linesOf(_look());
      expect(
        [..._without(now, then), ..._without(then, now)],
        isEmpty,
        reason: _noSign(what),
      );
    }
    await _triesAgain(what);
    expect(
      server.unknown,
      isEmpty,
      reason: 'after $what the app sends a request without a reply here',
    );
    isRedrawn = isRedrawn || _icons != _iconsBefore;
    final seen = _look();
    final isWorking = _isWorking;
    await _noticesClocks(seen);
    for (final one in seen) {
      if (one.element.widget is EditableText) continue;
      _isForPeople(one.text, 'after $what');
    }
    for (final one in _given) {
      expect(
        one,
        isNot(contains(_unseen)),
        reason: 'after $what the phone gets marks that nobody sees',
      );
    }
    final lines = [..._linesOf(seen), if (isWorking) _sign];
    final changes = _changesFrom(_before, lines);
    if (server.day == Day.small) _reachesAll(what);
    step
      ..after = lines
      ..icons = _icons
      ..sent = server.sent.sublist(_told);
    final requests = _requests();
    _before = lines;
    _everSeen.addAll(lines);
    _follows(step, seen);
    if (server.day == Day.restless) step.canRefresh = _canRefresh != null;
    if (server.day == Day.abroad) {
      step.words = {
        for (final one in seen)
          if (one.element.widget is! EditableText)
            _pathOf(one.element): one.text,
      };
    }
    if (_isWritten) {
      _story.add([
        what,
        ...requests,
        for (final one in _given.toSet()) '  $one',
        ...changes,
        if (changes.isEmpty)
          isRedrawn ? '  only an icon changes' : '  nothing changes',
      ], because: _whatFailed);
    }
    then?.call();
    _steps.add(step);
    if (server.day == Day.good) _Untouched.notes(this, step, seen);
    await _takesPicture();
    await _turn?.after(this, step);
    _isActing = false;
  }

  static List<String> _changesFrom(List<String> then, List<String> now) {
    final fresh = _without(now, then);
    if (fresh.length * 2 > now.length) {
      return [for (final line in now) '  $line'];
    }
    return [
      for (final line in _without(then, now)) '  - $line',
      for (final line in fresh) '  + $line',
    ];
  }

  void _isForPeople(String text, String when) => expect(
    _program.stringMatch(_story.steady(text)),
    isNull,
    reason: '$when the screen says what only a program would: "$text"',
  );

  static ModalRoute<Object?>? _routeOn(List<_Seen> seen) =>
      seen.map((one) => _routeOf(one.element)).nonNulls.firstOrNull;

  void _follows(_Step step, List<_Seen> seen) {
    final last = _route;
    final now = _route = _routeOn(seen) ?? last;
    if (now == null) return;
    _lastOn[now] = _linesOf(seen);
    if (now == last) return;
    final left = _places.lastOrNull;
    final at = _places.indexWhere((one) => one.route == now);
    if (at >= 0) {
      _places.removeRange(at + 1, _places.length);
    } else {
      _places.removeWhere((one) => !one.route.isActive);
    }
    if (left != null && left.from == now) step.left = left.step;
    if (at >= 0 || last == null || now.isFirst) return;
    step.opens = last.isActive;
    if (step.opens) _places.add((route: now, from: last, step: step.index));
    if (!step.opens && left?.route == last) {
      _places.add((route: now, from: left!.from, step: left.step));
    }
  }

  List<String> get _now => [..._linesOf(_look()), if (_isWorking) _sign];

  static final _amount = RegExp(r'\d[\d,]*(?:\.\d+)?');

  static Iterable<num> _amountsIn(String line) => _amount
      .allMatches(line)
      .map((one) => num.tryParse(one[0]!.replaceAll(',', '')))
      .nonNulls;

  bool get _showsNews =>
      _now.expand(_amountsIn).any(server.changed.values.contains);

  List<String> get _stillOld => [
    for (final line in _now)
      for (final one in _amountsIn(line))
        if (server.changed[one] case final now?)
          '  still "$line", and it is $now now',
  ];

  static final _wayOut = RegExp(r'^(back|close)$', caseSensitive: false);

  Future<bool> _goesOut({bool byButton = false}) async {
    if (_places.isEmpty) return false;
    final place = _places.last;
    final buttons = [
      if (byButton)
        for (final one in _look())
          if (one.button == one.element && _wayOut.hasMatch(one.shown))
            one.element,
    ];
    if (buttons.isEmpty) {
      await tester.binding.handlePopRoute();
    } else {
      await tester.tapAt(_middleOf(buttons.first));
    }
    await tester.pump();
    await _settles();
    final seen = _look();
    if (_routeOn(seen) != place.from) return false;
    _places.removeLast();
    _route = place.from;
    return true;
  }

  Future<bool> _redoes(int index, {bool byPlace = false}) async {
    await _settles(_rest, _second);
    try {
      await _acts[index].does();
    } on TestFailure {
      final one = byPlace ? _at(_steps[index].path ?? '') : null;
      final button = one == null ? null : _itself(one).button;
      if (one == null || button == null) return false;
      await _showsUp(one);
      await _touches(button, _middleOf(one));
    }
    await tester.pump();
    await _settles();
    _follows(_steps.elementAtOrNull(index) ?? _step!, _look());
    return true;
  }

  static const _rest = Duration(seconds: 6);
  static const _second = Duration(seconds: 1);

  Future<void> _settles([
    Duration time = _moment,
    Duration tick = _tick,
    String? what,
  ]) async {
    var quiet = Duration.zero;
    var waited = Duration.zero;
    var isPatient = what == null || server.day != Day.slow;
    for (
      var passed = Duration.zero;
      quiet < time && passed < time + const Duration(seconds: 30);
      passed += tick
    ) {
      await tester.pump(tick);
      _movesKeyboard();
      quiet = server.isAnswering ? Duration.zero : quiet + tick;
      waited = _slow.isEmpty ? Duration.zero : waited + tick;
      if (isPatient || waited < _second) continue;
      isPatient = true;
      await _isImpatient(what!);
    }
  }

  Future<void> _noticesClocks(List<_Seen> seen) async {
    final now = _linesOf(seen);
    final last = _Drawn.frames;
    await tester.pump(const Duration(milliseconds: 1100));
    if (_Drawn.frames == last) return;
    final later = _linesOf(_look());
    final same = {for (final line in _without(later, now)) _numberless(line)};
    _ticking.addAll(_without(now, later).map(_numberless).where(same.contains));
  }

  static String _numberless(String line) =>
      line.replaceAll(RegExp(r'\d+'), '…');

  Set<Sent> get _slow => {...server.waiting}.difference(_waitingBefore);

  void _movesKeyboard() {
    if (server.day != Day.small) return;
    final height = tester.testTextInput.isVisible ? 253.0 : 0.0;
    if (tester.view.viewInsets.bottom == height) return;
    tester.view.viewInsets = FakeViewPadding(bottom: height);
  }

  bool _isPassing(Finder? target) {
    final seen = target == null ? const <Element>[] : _reachable(target);
    if (seen.isEmpty) return false;
    var isOne = _pageOf(seen.first) == null;
    seen.first.visitAncestorElements((parent) {
      isOne = isOne || _Drawn.isOf(_passing, parent.widget);
      return !isOne && parent.widget is! Overlay;
    });
    return isOne;
  }

  List<String> _requests() {
    final sent = server.sent.sublist(_told);
    _told = server.sent.length;
    if (server.day != Day.bad) return [for (final one in sent) '  -> $one'];
    final lines = <String>[];
    for (final one in sent) {
      final line = '  -> $one';
      if (one.isInVain) {
        final others = sent.where((other) => '$other' == '$one');
        if (others.every((other) => other.isInVain) && others.first == one) {
          lines.add(line);
          _owed.add(line);
        }
      } else if (!_owed.remove(line)) {
        lines.add(line);
      }
    }
    final usual = [
      for (final line in _story.next)
        if (line.startsWith('  -> ')) line,
    ];
    final isTheSame =
        _without(usual, lines).isEmpty &&
        _without(lines, usual).every((line) => line.startsWith('  -> GET '));
    return isTheSame ? usual : lines;
  }

  static String _howIt(Failed one) => [
    one.sent.request,
    switch (one.status) {
      0 => 'loses its connection',
      502 => 'breaks down',
      409 => 'is refused with a 409',
      _ => 'is refused',
    },
  ].join(' ');

  String? get _whatFailed => server.failed.isEmpty
      ? null
      : '  and nothing said that ${server.failed.values.map(_howIt).join(', ')}';

  Future<void> _triesAgain(String what) async {
    final told = <String>[];
    final shown = <String>[];
    final isMeant = _story.next.any((line) => line.contains(tryAgain));
    for (var round = 1; server.failed.isNotEmpty; round++) {
      expect(round, lessThan(40), reason: '$what fails again and again');
      final failures = {...server.failed.values};
      final fresh = failures.difference(_unsaid);
      if (fresh.isEmpty && isMeant) break;
      if (!_saysOneOf(failures) && _isWorking) {
        await _settles(const Duration(seconds: 10));
        if (!_isTheSame(failures)) continue;
      }
      final seen = _look();
      final now = _linesOf(seen);
      for (final one in seen) {
        if (one.element.widget is EditableText) continue;
        _isForPeople(
          failures.fold(
            one.text,
            (text, failure) => text.replaceAll(failure.message ?? '\n', ''),
          ),
          'after $what, when ${failures.map(_howIt).join(', ')},',
        );
      }
      for (final one in fresh.where((one) => one.sent.changes)) {
        expect(
          _saysOneOf({one}),
          isTrue,
          reason: 'after $what "${_howIt(one)}", and nothing says so: $now',
        );
      }
      if (!_saysOneOf(failures)) break;
      final sent = server.sent.length;
      final hasAWay = await _presses(what);
      if (!hasAWay) now.add('(they have to start the app again)');
      expect(
        server.sent.length,
        greaterThan(sent),
        reason:
            'after $what "${failures.map(_howIt).join(', ')}", and trying again sends nothing',
      );
      final again = failures.difference({...server.failed.values});
      told.add((again.isEmpty ? fresh : again).map(_howIt).join(', '));
      shown.add(now.join('\n'));
    }
    _unsaid = {...server.failed.values};
    if (told.isEmpty) return;
    final usual = [..._before, ..._linesOf(_look())];
    final said = [
      for (final screen in shown) _shortly(_without(screen.split('\n'), usual)),
    ];
    _failures.add([
      what,
      for (final (at, how) in told.indexed)
        if (!how.endsWith(_conflict) || at == 0 || said[at] != said[at - 1])
          '  $how: ${said[at]}',
    ]);
  }

  static const _conflict = 'with a 409';

  String _shortly(List<String> lines) {
    final known = lines.where(_everSeen.contains).skip(3).toSet();
    return [
      for (final line in lines)
        if (!known.contains(line)) line else if (line == known.first) '…',
    ].join('  ');
  }

  bool _isTheSame(Set<Failed> failures) =>
      failures.length == server.failed.length &&
      failures.containsAll(server.failed.values);

  Future<bool> _hears(Set<Failed> Function() failures) async {
    _heard.clear();
    await _settles();
    final isSaid = _saysOneOf(failures());
    await _settles(_rest, _second);
    return _saysOneOf(failures()) || isSaid;
  }

  bool _saysOneOf(Set<Failed> failures) {
    final usual = {
      for (final line in _everSeen) _emptied(line),
      for (final line in _story.next)
        _emptied(line.replaceFirst(RegExp(r'^  ([+-] )?'), '')),
    };
    final now = _linesOf(_look());
    final news = now.where(
      (line) =>
          !usual.contains(_emptied(_story.steady(line))) &&
          (!line.contains('[') || line.split(' ').length > 2),
    );
    _heard.addAll([
      ...news,
      ...now.where((line) => line.contains(noConnection)),
    ]);
    return _saysPlainly(failures) || news.isNotEmpty;
  }

  bool _saysPlainly(Set<Failed> failures) => _look().any(
    (one) =>
        one.text.contains(tryAgain) ||
        failures.any(
          (failure) => one.text.contains(failure.message ?? noConnection),
        ),
  );

  static String _emptied(String line) =>
      line.replaceAll(_typed, '<>').replaceAll(_amount, '…');

  Future<bool> _presses(String what) async {
    if (_reachable(_again).isEmpty) {
      final near = _again.evaluate().where(
        (one) => (_middleOf(one).dy - _whole.height).abs() < 200,
      );
      if (near.isNotEmpty) await _showsUp(near.first);
    }
    final places = _reachable(_again).map(_middleOf).toList();
    final then = _linesOf(_look());
    server.isTakingItsTime = true;
    for (final place in places.reversed) {
      final isThere = _reachable(_again).map(_middleOf);
      if (isThere.contains(place)) await tester.tapAt(place);
      await tester.pump();
      await tester.pump(_tick);
    }
    server.isTakingItsTime = false;
    if (places.isNotEmpty) {
      if (server.isAnswering) {
        await tester.pump(_second);
        final now = _linesOf(_look());
        expect(
          _isWorking ||
              _without(now, then).isNotEmpty ||
              _without(then, now).isNotEmpty,
          isTrue,
          reason: _noSign('$what and "$tryAgain"'),
        );
      }
      await _settles();
      return true;
    }
    await _settles(_rest, _second);
    final closed = _places.where((one) => !one.route.isActive).firstOrNull;
    var from = closed?.step ?? _acts.length - 1;
    await _canSoonDo(_acts[from]);
    final known = {...server.failed.values};
    while (from > 0 && !_canDo(_acts[from])) {
      from--;
    }
    for (final act in _acts.sublist(from)) {
      await act.does();
      await tester.pump();
      await _settles();
      if (!known.containsAll(server.failed.values)) break;
    }
    return from > 0;
  }

  Future<bool> _canSoonDo(_Act act) async {
    for (var times = 0; times < 3 && !_canDo(act); times++) {
      await _settles(_rest, _second);
    }
    return _canDo(act);
  }

  bool _canDo(_Act act) {
    final target = act.target;
    return act.isRepeatable || target != null && _reachable(target).isNotEmpty;
  }

  List<Element> _reachable(Finder target) => [
    for (final one in target.evaluate())
      if (_isInReach(one)) one,
  ];

  bool _isInReach(Element one) {
    final box = one.renderObject;
    if (box is! RenderBox || !box.hasSize) return false;
    final hit = {
      for (final at in tester.hitTestOnBinding(_middleOf(one)).path) at.target,
    };
    return hit.contains(box) || hit.contains(_itself(one).button?.renderObject);
  }

  static final _drawings = Expando<String>();
  String _iconsSeen = '';
  int _iconsSeenAt = -1;

  String get _icons {
    if (_iconsSeenAt == _Drawn.frames) return _iconsSeen;
    _iconsSeenAt = _Drawn.frames;
    return _iconsSeen = [
      for (final one in _Drawn.elements)
        if (_Drawn.isOf(_icon, one.widget) && _isSeen(one))
          _drawings[one.widget] ??= '${one.widget}',
    ].join('\n');
  }

  bool get _isWorking => _Drawn.elements.any(
    (one) =>
        _Drawn.isOf(_working, one.widget) &&
        _read(one.widget, (one) => one.value) == null &&
        _read(one.widget, (one) => one.enabled) != false &&
        (tester.hasRunningAnimations || _Drawn.isOf(_still, one.widget)) &&
        _isSeen(one),
  );

  static Object? _read(Widget widget, Object? Function(dynamic one) field) {
    try {
      return field(widget);
    } on NoSuchMethodError {
      return null;
    }
  }

  static const _sign = '(it is working)';

  static String _noSign(String what) =>
      'after $what the answer takes long, and nothing shows that it is working';

  Future<void> _isImpatient(String what) async {
    final finger = _finger;
    final isHere = finger != null && finger.on.mounted && _isSeen(finger.on);
    final changing = _slow.where((one) => one.changes).length;
    final seen = _look();
    final now = _linesOf(seen);
    final route = seen.isEmpty ? null : _routeOf(seen.first.element);
    final before = (route == null ? null : _lastOn[route]) ?? _before;
    final fresh = _without(now, before);
    final hasASign = _isWorking;
    _step?.whileWaiting ??= [...now, if (hasASign) _sign];
    final isWorking =
        hasASign ||
        tester.binding.transientCallbackCount > _movedBefore ||
        fresh.any((line) => line.contains(RegExp(r'…|\.\.\.')));
    final isDone =
        isHere &&
        !isWorking &&
        (fresh.isNotEmpty || _icons != _iconsBefore) &&
        (_wordsIn(finger.on) != finger.said ||
            _without(
              _bare(now, finger.said),
              _bare(before, finger.said),
            ).isEmpty);
    final isGone =
        !isWorking && fresh.isEmpty && _without(before, now).isNotEmpty;
    final isNews = now.any(
      (line) =>
          !_everSeen.contains(line) &&
          !line.contains(_typed) &&
          line.contains(_letter),
    );
    if (!isWorking && changing < _slow.length) _unsigned = now;
    expect(
      isWorking || changing == 0 || isNews || isDone || isGone,
      isTrue,
      reason: _noSign(what),
    );
    if (!isHere || isDone || isGone || changing == 0) return;
    await tester.tapAt(finger.place);
    await tester.pump();
    await tester.pump(_tick);
    expect(
      _slow.where((one) => one.changes).length,
      changing,
      reason: 'a second tap on $what sends it twice',
    );
  }

  static List<String> _bare(List<String> lines, String button) => [
    for (final line in lines)
      line
          .replaceFirst(RegExp(r'^\([x ]\) '), '')
          .replaceAll(
            button.contains(_letter) ? RegExp(r'(?!)') : RegExp(r'[\d.,]+'),
            '0',
          ),
  ];

  String _wordsIn(Element button) {
    final words = <String>[];
    _hasInside(button, (child) {
      words.add(_shownIn(child) ?? '');
      return false;
    });
    return _plain(words.join(' '));
  }

  Future<void> _touches(Element on, Offset place) async {
    _finger = (place: place, on: on, said: _wordsIn(on), kind: _kindOf(on));
    await tester.tapAt(place);
  }

  Future<Element> _find(Finder target, Object name, {bool last = false}) async {
    if (_reachable(target).isEmpty) await _bringUp(target, name);
    Iterable<Element> reachable() => _reachable(target).where(
      (one) =>
          _middleOf(one).dy < _whole.height - tester.view.viewInsets.bottom,
    );
    if (reachable().isEmpty && tester.view.viewInsets.bottom > 0) {
      expect(_hasKeyToClose, isTrue, reason: _covers(name));
      tester.testTextInput.hide();
      _movesKeyboard();
      await tester.pump(const Duration(milliseconds: 300));
    }
    final place = _middleOf(target.evaluate().first);
    expect(
      reachable(),
      isNotEmpty,
      reason: (Offset.zero & _whole).contains(place)
          ? '"$name" is covered by something'
          : '"$name" is $_cutOff',
    );
    final one = last ? reachable().last : reachable().first;
    _notes((step) => step.path ??= _pathOf(one));
    return one;
  }

  static final _turnsPages = RegExp('PageView|TabBarView|EditableText');

  void _reachesAll(String what) {
    for (final list in _here((widget) => widget is Scrollable).evaluate()) {
      if (!_isAList(list) || _isInside(list, _turnsPages)) continue;
      final position = _positionOf(list);
      if (position.physics.shouldAcceptUserOffset(position)) continue;
      final frame = _placeOf(list) & (list.renderObject! as RenderBox).size;
      Element? hidden;
      _hasInside(list, (child) {
        final isWanted = _isButton(child) || _hasText(child);
        if (isWanted && !frame.contains(_middleOf(child))) hidden = child;
        return hidden != null;
      });
      final name = switch (hidden) {
        final one? when _isButton(one) => _wordless(one),
        final one? => _shownIn(one),
        _ => null,
      };
      expect(name, isNull, reason: 'after $what "$name" is $_cutOff');
    }
  }

  bool get _hasKeyToClose => !_Drawn.elements.any(
    (one) => switch (one.widget) {
      EditableText(:final focusNode, :final keyboardType) =>
        focusNode.hasFocus &&
            _digits.contains(keyboardType.index) &&
            keyboardType.signed != true &&
            _isSeen(one),
      _ => false,
    },
  );

  Element? _at(String path) {
    final depth = '.'.allMatches(path).length + 2;
    return _Drawn.elements
        .where((one) => one.depth == depth && _pathOf(one) == path)
        .firstOrNull;
  }

  bool _isChosenAt(String path) {
    final one = _at(path);
    return one != null && (_itself(one).chosen ?? false);
  }

  Future<Element?> _buttonOf(_Act act) async {
    final target = act.target;
    if (target == null) return null;
    return _itself(await _find(target, act.name())).button;
  }

  Element? _copyOf(Element button) {
    if (_isInside(button, _aWayAround)) return null;
    final (kind, said) = (_kindOf(button), _wordsIn(button));
    bool isCopy(Element one) =>
        one != button &&
        _isButton(one) &&
        _isOnTop(one) &&
        _wordsIn(one) == said &&
        _kindOf(one) == kind;
    return _Drawn.elements.where(isCopy).firstOrNull;
  }

  Future<bool> _entersAt(String path) async {
    final one = _at(path);
    if (one == null) return false;
    final known = _places.length;
    await _showsUp(one);
    await tester.tapAt(_middleOf(one));
    await tester.pump();
    await _settles();
    _follows(_step!, _look());
    return _places.length > known;
  }

  Element? get _chosenHere {
    for (final one in _look()) {
      final button = one.button;
      if (button == null || !(one.chosen ?? false)) continue;
      if (_othersOf(button).isNotEmpty) return button;
    }
    return null;
  }

  _Option _optionOf(Element button, [String? at]) {
    final alike = at == null ? null : _at('${_pathOf(button)}$at');
    final word = alike != null && _hasText(alike) ? alike : _wordIn(button);
    return (path: _pathOf(word), text: _textOf(word.widget) ?? _nameOf(word));
  }

  static final _betweenWords = RegExp(r' [·•|–—-] |[,:،] ');

  _Choice? _choiceAt(Element button) {
    final rivals = _rivalsOf(button);
    final before = rivals.where((one) => _itself(one).chosen ?? false);
    if (before.isEmpty) return null;
    final seen = _look();
    Set<String> wordsOf(Iterable<Element> options) => {
      for (final one in seen)
        if (options.contains(one.button))
          for (final word in one.shown.split(_betweenWords))
            if (word.length > 2) word,
    };
    final (now, was) = (wordsOf([button]), wordsOf(before));
    return (
      now: [...now.difference(was)],
      was: [...was.difference(now)],
      besides: [...wordsOf(rivals).difference(was).difference(now)],
    );
  }

  Future<bool> _chooses(_Option option) async {
    final one = _at(option.path);
    if (one == null) return false;
    await _showsUp(one);
    final button = _itself(one).button;
    if (button == null) return false;
    await tester.tapAt(_middleOf(one));
    await tester.pump();
    await _settles();
    return _isChosenAt(option.path);
  }

  Future<void> _writes(Finder field, String text) async {
    if (field.evaluate().isEmpty) await _bringUp(field, 'a field');
    final inside = find.descendant(
      of: field.last,
      matching: find.byType(EditableText),
      matchRoot: true,
    );
    await _keysIn(inside, text);
    await _settles();
  }

  static final _number = RegExp(r'\+?\d+(?:[ \u00a0-]\d+)+');

  String? _readBackwards(Element one) {
    final words = one.findRenderObject();
    final text = switch (one.widget) {
      final RichText widget => widget.text.toPlainText(
        includeSemanticsLabels: false,
      ),
      final EditableText widget => widget.controller.text,
      _ => '',
    };
    double leftOf(int start, int end) {
      final range = TextSelection(baseOffset: start, extentOffset: end);
      final boxes = words is RenderParagraph
          ? words.getBoxesForSelection(range)
          : const <TextBox>[];
      return boxes.isEmpty ? 0 : boxes.first.left;
    }

    for (final number in _number.allMatches(text)) {
      final said = number[0]!;
      if (RegExp(r'\d').allMatches(said).length < 7) continue;
      final last = said.lastIndexOf(RegExp(r'[^\d]')) + 1;
      final first = leftOf(number.start, number.start + 1);
      final end = leftOf(number.start + last, number.start + last + 1);
      if (first > end) return said;
    }
    return null;
  }

  String _kindOf(Element button) {
    final kinds = <String>[];
    final page = _pageOf(button);
    button.visitAncestorElements((parent) {
      kinds.add(_Drawn.nameOf(parent.widget.runtimeType));
      return kinds.length < 60 && parent != page;
    });
    return kinds.join('>');
  }

  static Object _orderIn(Element parent, Element child) {
    final slot = child.slot;
    if (slot is int) return slot;
    if (slot is IndexedSlot) return slot.index;
    var (order, at) = (0, 0);
    parent.visitChildren((one) {
      if (one == child) at = order;
      order++;
    });
    return at;
  }

  static String _pathOf(Element one) {
    final path = <Object>[];
    var child = one;
    one.visitAncestorElements((parent) {
      path.add(_orderIn(parent, child));
      child = parent;
      return true;
    });
    return path.reversed.join('.');
  }

  static bool _isAt(Element one, String path) =>
      one.depth == '.'.allMatches(path).length + 2 && _pathOf(one) == path;

  static final _aPicker = RegExp('^(Date|Time|DateRange)PickerDialog');
  static final _aWayAround = RegExp(
    'Navigation(Bar|Rail|Drawer)|NavBar|CupertinoTabBar|BottomAppBar',
  );

  bool _isOrdinary(Element button) =>
      _wayOut.hasMatch(_wordless(button)) ||
      _hasInside(button, (child) => child.widget is EditableText) ||
      _isInside(button, _aPicker) ||
      _isInside(button, _aWayAround);

  static bool _isInside(Element one, RegExp kind) {
    var isOne = false;
    one.visitAncestorElements((parent) {
      isOne = _Drawn.isOf(kind, parent.widget);
      return !isOne;
    });
    return isOne;
  }

  String _wordless(Element button) =>
      _isWordless(button) ? _nameOf(button) : _wordsIn(button);

  List<_Option> _othersOf(Element button, {Element? like}) {
    final at = like == null || like == button
        ? null
        : _pathOf(like).substring(_pathOf(button).length);
    return [for (final one in _rivalsOf(button)) _optionOf(one, at)];
  }

  List<Element> _rivalsOf(Element button) {
    if (_isInside(button, _aWayAround)) return const [];
    final others = <Element>[];
    final kind = <Type>[];
    final page = _pageOf(button);
    var child = button;
    button.visitAncestorElements((parent) {
      if (parent == page) return false;
      final found = <Element>[];
      void look(Element one, List<Type> types) {
        if (one == button) return;
        final all = [...types, one.widget.runtimeType];
        if (_isButton(one) && _itself(one).chosen != null) {
          return found.add(one);
        }
        one.visitChildren((inner) => look(inner, all));
      }

      kind.insert(0, child.widget.runtimeType);
      parent.visitChildren((one) => look(one, const []));
      final chosen = found.where((one) => _itself(one).chosen ?? false);
      if (chosen.length > 1) return false;
      child = parent;
      if (found.length > others.length) {
        others
          ..clear()
          ..addAll(found);
      }
      return others.isEmpty || _isInARow(parent);
    });
    return others;
  }

  bool _isInARow(Element parent) {
    var isOne = false;
    parent.visitAncestorElements((above) {
      isOne = above.widget is Column || above.renderObject is RenderSliver;
      return !isOne && above.widget is! Flex && above.widget is! Scrollable;
    });
    return isOne && parent.widget is Row;
  }

  Element _wordIn(Element button) {
    Element? word;
    Element? long;
    _hasInside(button, (child) {
      if (child.widget is! EditableText && _hasText(child)) {
        word ??= child;
        if (_textOf(child.widget)!.length > 3) long = child;
      }
      return long != null;
    });
    return long ?? word ?? button;
  }

  Future<void> _bringUp(Finder target, Object name) async {
    final isThere = target.evaluate().isNotEmpty || await _scrolls(target);
    expect(isThere, isTrue, reason: '"$name" is not there: $_before');
    await _showsUp(target.evaluate().first);
  }

  Future<void> _showsUp(Element one) async {
    for (
      var list = _listAround(one);
      list != null;
      list = _listAround(list.context as Element)
    ) {
      final position = list.position;
      if (!position.physics.shouldAcceptUserOffset(position)) continue;
      await position.ensureVisible(one.renderObject!, alignment: .5);
    }
    await tester.pump(const Duration(milliseconds: 300));
  }

  static ScrollPosition _positionOf(Element list) =>
      ((list as StatefulElement).state as ScrollableState).position;

  Future<bool> _scrolls(Finder target) async {
    for (final list in find.byType(Scrollable).evaluate().toList().reversed) {
      if (!list.mounted) continue;
      final position = _positionOf(list);
      if (!position.physics.shouldAcceptUserOffset(position)) continue;
      final start = position.pixels;
      var at = position.minScrollExtent.isFinite
          ? position.minScrollExtent
          : start;
      final most = position.maxScrollExtent.isFinite ? 200 : 10;
      for (var moves = 0; moves < most; moves++) {
        position.jumpTo(at);
        await tester.pump();
        await tester.pump(_tick);
        if (server.waiting.isNotEmpty) await _settles();
        if (_reachable(_again).isNotEmpty) {
          await _triesAgain('scrolls');
        }
        if (target.evaluate().isNotEmpty) return true;
        if (at >= position.maxScrollExtent) break;
        at = math.min(at + 200, position.maxScrollExtent);
      }
      position.jumpTo(start);
      await tester.pump(_tick);
    }
    return false;
  }

  Future<bool> _isThereAtAll(Finder target) async {
    if (target.evaluate().isNotEmpty) return true;
    final before = {
      for (final list in find.byType(Scrollable).evaluate())
        _positionOf(list): _positionOf(list).pixels,
    };
    final isThere = await _scrolls(target);
    for (final MapEntry(key: list, value: place) in before.entries) {
      if (list.pixels != place) list.jumpTo(place);
    }
    await tester.pump(_tick);
    _told = server.sent.length;
    return isThere;
  }

  static String _plain(String text) => text
      .replaceAll(
        RegExp('[\u200b-\u200f\u2060\u2066-\u2069\ufffc\ue000-\uf8ff]'),
        '',
      )
      .replaceAll(RegExp(r'[\s\u00a0\u2009\u202f]+'), ' ')
      .trim();

  static final _texts = Expando<String>();

  static String? _textOf(Widget widget) => widget is RichText
      ? _texts[widget] ??= _plain(
          widget.text.toPlainText(includeSemanticsLabels: false),
        )
      : null;

  static String _typedIn(Widget widget) =>
      _plain((widget as EditableText).controller.text);

  static String _visible(RenderParagraph words, String text) {
    final isCut =
        words.didExceedMaxLines ||
        words.textSize.height > words.size.height + 2;
    if (!isCut) return text;
    final whole = words.text.toPlainText(includeSemanticsLabels: false);
    var end = whole.length;
    for (var start = 0; start < end;) {
      final middle = (start + end + 1) ~/ 2;
      final box = words
          .getBoxesForSelection(
            TextSelection(baseOffset: middle - 1, extentOffset: middle),
          )
          .firstOrNull;
      final isSeen =
          box != null &&
          box.top + 2 < words.size.height &&
          box.right > box.left;
      isSeen ? start = middle : end = middle - 1;
    }
    return '${_plain(whole.substring(0, end))}…';
  }

  static final _knownLinks = Expando<List<_Link>>();

  static List<_Link> _linksOf(Widget widget) =>
      widget is RichText ? _knownLinks[widget] ??= _linksIn(widget) : const [];

  static List<_Link> _linksIn(RichText widget) {
    final links = <_Link>[];
    var at = 0;
    widget.text.visitChildren((part) {
      final text = part is TextSpan ? part.text ?? '' : ' ';
      if (part is TextSpan && part.recognizer is TapGestureRecognizer) {
        links.add((text: _plain(text), start: at, end: at + text.length));
      }
      at += text.length;
      return true;
    });
    return links;
  }

  static Offset _placeOfLink(Element element, _Link link) {
    final words = element.findRenderObject()! as RenderParagraph;
    final range = TextSelection(baseOffset: link.start, extentOffset: link.end);
    final box = words.getBoxesForSelection(range).first.toRect();
    return words.localToGlobal(box.center);
  }

  static String? _shownIn(Element one) {
    final widget = one.widget;
    if (widget is EditableText) {
      final typed = _typedIn(widget);
      return widget.obscureText ? '•' * typed.length : typed;
    }
    final text = _textOf(widget);
    if (text == null || text.isEmpty) return text;
    final words = one.findRenderObject();
    return _linksOf(widget).fold<String>(
      words is RenderParagraph && words.hasSize ? _visible(words, text) : text,
      (said, link) => said.replaceFirst(link.text, '[${link.text}]'),
    );
  }

  static Offset _placeOf(Element element) =>
      (element.findRenderObject()! as RenderBox).localToGlobal(Offset.zero);

  static Offset _middleOf(Element element) {
    final box = element.findRenderObject()! as RenderBox;
    return box.localToGlobal(box.size.center(Offset.zero));
  }

  bool _isSeen(Element element) {
    final box = element.findRenderObject();
    if (box is! RenderBox || !box.hasSize || !box.attached) return false;
    if (!(_placeOf(element) & box.size).overlaps(Offset.zero & _whole)) {
      return false;
    }
    var isSeen = _isOnTop(element);
    element.visitAncestorElements((parent) {
      final widget = parent.widget;
      if (widget is FadeTransition && widget.opacity.value == 0) isSeen = false;
      if (widget is Opacity && widget.opacity == 0) isSeen = false;
      return isSeen;
    });
    return isSeen;
  }

  static bool _isTap(Type type) => _Drawn.nameOf(type).contains('Tap');

  bool _isButton(Element element) {
    final widget = element.widget;
    if (widget is! RawGestureDetector) return false;
    if (!widget.gestures.keys.any(_isTap)) {
      return false;
    }
    final size = element.size ?? _whole;
    if (size.longestSide >= _whole.longestSide * .9) return false;
    final room = _whole.height - tester.view.viewInsets.bottom;
    return size.height < room * .6 ||
        _listAround(element) != null &&
            !_hasInside(element, (child) => child.widget is EditableText);
  }

  static bool _isMarkOfRow(Element mark) {
    var isOne = false;
    mark.visitAncestorElements((parent) {
      isOne = _Drawn.nameOf(parent.widget.runtimeType) == 'ListTile';
      final isInner = switch (parent.widget) {
        Semantics(:final properties) => properties.selected != null,
        _ => false,
      };
      return !isOne && !isInner;
    });
    return isOne;
  }

  bool _hasInside(Element element, bool Function(Element child) fits) {
    var has = false;
    void look(Element child) {
      has = has || fits(child);
      if (!has) child.visitChildren(look);
    }

    element.visitChildren(look);
    return has;
  }

  bool? _markIn(Element button) {
    bool? mark;
    _hasInside(button, (child) {
      if (child.widget case Semantics(:final properties)) {
        mark = properties.checked ?? properties.toggled;
        final isItsOwn = !_hasInside(child, _isButton) && !_isMarkOfRow(child);
        if (isItsOwn) mark ??= properties.selected;
      }
      return mark != null;
    });
    return mark;
  }

  ({Element? button, bool? chosen}) _around(Element element) {
    Element? button;
    bool? chosen;
    element.visitAncestorElements((parent) {
      if (_isButton(parent)) {
        if (button != null) return false;
        button = parent;
        chosen = _markIn(parent) ?? chosen;
      }
      if (parent.widget case Semantics(:final properties)) {
        final mark =
            properties.selected ?? properties.checked ?? properties.toggled;
        if (mark == null || chosen != null) return true;
        final counts = mark && button == null || !_isMarkOfRow(parent);
        if (counts) chosen = mark;
      }
      return button == null || chosen == null;
    });
    return (button: button, chosen: chosen);
  }

  ({Element? button, bool? chosen}) _itself(Element one) {
    final around = _around(one);
    return _isWordless(one)
        ? (button: one, chosen: _markIn(one) ?? around.chosen)
        : around;
  }

  bool _isTick(Element button) {
    var isOne = false;
    button.visitAncestorElements((parent) {
      if (parent.widget case Semantics(:final properties)) {
        isOne = (properties.checked ?? properties.toggled) != null;
      }
      return !isOne && !_isButton(parent);
    });
    return isOne;
  }

  String _nameOf(Element button) {
    final said = tester
        .getSemantics(find.byElementPredicate((one) => one == button))
        .getSemanticsData();
    final name = _plain(said.tooltip.isEmpty ? said.label : said.tooltip);
    return name.isEmpty ? 'a button without a name' : name;
  }

  List<_Seen> _seen = const [];
  int _seenAt = -1;

  List<_Seen> _look() {
    if (_seenAt == _Drawn.frames) return _seen;
    _Seen see(Element element, String shown) {
      final (:button, :chosen) = _itself(element);
      return (
        element: element,
        text: _textOf(element.widget) ?? shown,
        shown: shown,
        button: button,
        chosen: chosen,
      );
    }

    final seen = [
      for (final one in _Drawn.elements)
        if (_hasText(one) && _isSeen(one)) see(one, _shownIn(one)!),
      for (final one in _Drawn.elements)
        if (_isWordless(one) && _isSeen(one)) see(one, _nameOf(one)),
    ];
    _seenAt = _Drawn.frames;
    return _seen = seen..sort(_byPlace(0));
  }

  static int Function(_Seen one, _Seen other) _byPlace(double top) =>
      (one, other) {
        final (a, b) = (_middleOf(one.element), _middleOf(other.element));
        final lines = ((a.dy - top) ~/ 8).compareTo((b.dy - top) ~/ 8);
        return lines == 0 ? a.dx.compareTo(b.dx) : lines;
      };

  List<String> _linesOf(List<_Seen> seen) {
    final groups = <Element, List<_Seen>>{};
    for (final one in seen) {
      groups.putIfAbsent(one.button ?? one.element, () => []).add(one);
    }
    final lines = <String>[];
    var short = 0;
    for (final MapEntry(key: whole, value: group) in groups.entries) {
      final isButton = group.first.button != null;
      if (isButton) group.sort(_byPlace(_placeOf(whole).dy));
      final text = [for (final one in group) _written(one)].join(' | ');
      final mark = switch (group.last.chosen) {
        true => '(x) ',
        false => '( ) ',
        null => '',
      };
      final line = isButton ? '$mark[$text]' : '$mark$text';
      short = text.length < 3 ? short + 1 : 0;
      short > 1 ? lines.last += '  $line' : lines.add(line);
    }
    return [
      for (final line in lines)
        _ticking.contains(_numberless(line)) ? _numberless(line) : line,
    ];
  }

  static String _written(_Seen one) {
    final widget = one.element.widget;
    if (widget is! EditableText) return one.shown;
    final index = widget.keyboardType.index;
    final keys = _digits.contains(index)
        ? '# '
        : index == TextInputType.emailAddress.index
        ? '@ '
        : '';
    return '<$keys${one.shown}>';
  }

  static const _pictures = String.fromEnvironment('PICTURES');
  int _taken = 0;

  Future<void> _takesPicture() async {
    if (_pictures.isEmpty) return;
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 60)),
    );
    await tester.pump();
    final layer = tester.binding.renderViews.first.debugLayer! as OffsetLayer;
    await tester.runAsync(() async {
      final image = await layer.toImage(Offset.zero & tester.view.physicalSize);
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      final name = tester.testDescription.replaceAll(RegExp(r'[^\w]+'), '_');
      File('$_pictures/$name/${'${++_taken}'.padLeft(2, '0')}.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(bytes!.buffer.asUint8List());
    });
  }
}

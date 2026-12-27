import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

import 'app.dart';

enum Day {
  good('on a good day'),
  bad('when everything fails before it works'),
  slow('when every answer takes its time and they tap again'),
  small('on a small phone with large text'),
  restless('when they leave and come back'),
  undecided('when they choose something else'),
  abroad('in the other language');

  const Day(this.words);

  final String words;
}

class Sent {
  Sent(this.request, this.query, this.body);

  final String request;
  final Map<String, String> query;
  final Object? body;
  bool isInVain = false;
  bool isDirected = false;

  bool get changes => !request.startsWith('GET ');

  @override
  String toString() => [
    request,
    if (query.isNotEmpty) '$query',
    if (body != null) '$body',
  ].join(' ');
}

typedef Reply = Object? Function(Sent sent);

typedef _Once = ResponseBody Function(RequestOptions options, Sent sent);

typedef Failed = ({Sent sent, int status, String? message});

typedef Gain = ({String request, List<String> at, Object? one});

typedef _Held = ({Completer<void> until, String? mark, bool isDone});

class FakeServer implements HttpClientAdapter {
  FakeServer(this._replies);

  final Map<String, Object?> _replies;
  final _once = <String, List<_Once>>{};
  final _held = <String, List<_Held>>{};
  final _heldBack = <Sent>{};
  final _background = <String>{};
  final _polled = <String>{};
  final _answered = <String>{};
  final _known = <String>{};
  final _worksNow = <String>{};
  final _tries = <String, int>{};
  final sent = <Sent>[];
  final waiting = <Sent>[];
  final failed = <String, Failed>{};
  final unknown = <Sent>[];
  final said = <String>{};
  final kinds = <String, Set<String>>{};
  final sizes = <String, Set<int>>{};
  final additions = <String, Set<int>>{};
  final facts = <String, List<Map<String, bool>>>{};
  final _lengths = <String, int>{};
  final _copies = <String, String>{};
  final _givenFirst = <String, ({Sent sent, String reply})>{};
  final _made = <String>{};
  final _read = <Object>{};
  Map<String, Set<String>>? _news;
  _Held? _holdsAll;
  Gain? hadBefore;
  bool isTheirsUsed = false;
  int open = 0;
  bool isOffline = false;
  final changed = <num, num>{};
  bool hasOtherNews = false;
  bool isTakingItsTime = false;
  bool hasMuch = false;
  bool isTurned = false;
  Day day = Day.good;
  Future<void> Function()? isDrawn;

  bool get isAnswering => waiting.any((one) => !_heldBack.contains(one));

  Future<bool> get isReached async {
    open++;
    await _takes(const Duration(milliseconds: 1));
    open--;
    return !isOffline;
  }

  Future<void> _takes(Duration time) async {
    await isDrawn?.call();
    await Future<void>.delayed(time);
  }

  void on(String request, Object? reply) => _replies[request] = reply;

  void refuses(
    String request,
    String message, {
    String? code,
    int status = 422,
    Object? body,
  }) {
    said.add(message);
    _next(
      request,
      (options, sent) => _json(status, body ?? refusalOf(message, code)),
    );
  }

  void loses(String request, {bool isDone = false}) =>
      _next(request, (options, sent) {
        if (!isDone) throw _lost(options);
        _replyTo(sent);
        throw _tooLate(options);
      });

  Object? _replyTo(Sent one) {
    final reply = _replies[_key(_replies.keys, one.request)];
    return reply is Reply ? reply(one) : reply;
  }

  Completer<void> holds(String request, {String? mark, bool isDone = false}) {
    final until = Completer<void>();
    _held.putIfAbsent(request, () => []).add((
      until: until,
      mark: mark,
      isDone: isDone,
    ));
    return until;
  }

  Completer<void> holdsWhatIsAsked({bool isDone = true}) {
    final until = Completer<void>();
    _holdsAll = (until: until, mark: null, isDone: isDone);
    return until;
  }

  void holdsNoMore() => _holdsAll = null;

  void movesOn(Map<String, Set<String>> states) => _news = states;

  bool sendsWhatItRead(Sent one) =>
      _newsIn(one.body).whereType<num>().any(_read.contains);

  static List<Object> _newsIn(Object? value, [String name = '']) =>
      switch (value) {
        _ when _anId.hasMatch(name) => const [],
        final num one when one.abs() > 9 => [one.abs()],
        final String state when _aKind.hasMatch(state) => ['$name $state'],
        final Map<Object?, Object?> all => [
          for (final MapEntry(:key, :value) in all.entries)
            ..._newsIn(value, '$key'),
        ],
        final List<Object?> all => [
          for (final one in all) ..._newsIn(one, name),
        ],
        _ => const [],
      };

  Iterable<num> amountsIn(Sent one) =>
      switch (_givenFirst['${one.request} ${one.query}']) {
        (sent: _, :final reply) => _newsIn(json.decode(reply)).whereType<num>(),
        _ => const [],
      };

  String patternOf(String request) => _key(_replies.keys, request) ?? request;

  bool hasAsked(String request) =>
      waiting.any((one) => isOne(one.request, of: request));

  void holdsNothing() {
    for (final one in _held.values.expand((all) => all)) {
      if (!one.until.isCompleted) one.until.complete();
    }
    forgetsHolds();
  }

  void forgetsHolds() => _held.clear();

  void inTheBackground(String request) => _background.add(request);

  void polls(String request) => _polled.add(request);

  void beginsStep({bool isReload = false}) {
    _worksNow.clear();
    if (isReload) _known.clear();
  }

  bool _isNext(String request) =>
      _once[_key(_once.keys, request)]?.isNotEmpty ?? false;

  void _next(String request, _Once reply) =>
      _once.putIfAbsent(request, () => []).add(reply);

  static const _lostAt = 0;
  static const _brokenAt = 502;

  static List<int> _waysToFail(Sent one) => one.changes
      ? const [_lostAt, 422, 409, _brokenAt]
      : const [_lostAt, 400, _brokenAt];

  bool isData(String text) => said.any((one) => one.contains(text));

  bool isPartlyData(String text) => said.any(
    (one) => one.length > 2 && !_aKind.hasMatch(one) && text.contains(one),
  );

  String withoutData(String text) => said
      .where((one) => one.length > 1)
      .fold(text, (left, one) => left.replaceAll(one, ''));

  static final _aKind = RegExp(r'^[a-z]+([_-][a-z]+)*$');
  static final _anId = RegExp(r'^(id|uuid)$|_(id|uuid)$|Id$');
  static const _mark = '\u200b';

  Object? _muchOf(Object? value) => switch (value) {
    final List<Object?> all when all.every((one) => one is Map) => [
      for (var copy = 0; copy < 3; copy++)
        for (final one in all) _copyOf(_muchOf(one), copy),
    ],
    final Map<Object?, Object?> one => {
      for (final MapEntry(:key, :value) in one.entries) key: _muchOf(value),
    },
    _ => value,
  };

  Object? _copyOf(Object? value, int copy, [String name = '']) =>
      switch (value) {
        _ when copy == 0 => value,
        final Map<Object?, Object?> one => {
          for (final MapEntry(:key, :value) in one.entries)
            key: _copyOf(value, copy, '$key'),
        },
        final List<Object?> all => [
          for (final one in all) _copyOf(one, copy, name),
        ],
        final int id when _anId.hasMatch(name) => _isCopyOf(
          id,
          id + copy * 1000003,
        ),
        final String text when _isWords(text) => _isCopyOf(
          text,
          '$text${_mark * copy}',
        ),
        _ => value,
      };

  static Object? _turnedOf(Object? value) => switch (value) {
    final List<Object?> all when all.every((one) => one is Map) => [
      for (final one in all.reversed) _turnedOf(one),
    ],
    final Map<Object?, Object?> one => {
      for (final MapEntry(:key, :value) in one.entries) key: _turnedOf(value),
    },
    _ => value,
  };

  static Object? _marked(Object? value, String mark, [String name = '']) =>
      switch (value) {
        final Map<Object?, Object?> one => {
          for (final MapEntry(:key, :value) in one.entries)
            key: _marked(value, mark, '$key'),
        },
        final List<Object?> all => [
          for (final one in all) _marked(one, mark, name),
        ],
        _ when _anId.hasMatch(name) => value,
        final num one => one + 7,
        final String text when _isWords(text) => '$text ($mark)',
        final String text when _aNumber.hasMatch(text) => _nextTo(text),
        _ => value,
      };

  static final _aNumber = RegExp(r'^\+?\d[\d ]{6,}$');
  static final _aUsual = RegExp('usual|default|primary|main');
  static final _aState = RegExp('state|status|stage|phase');

  static String _nextTo(String number) {
    final last = int.parse(number[number.length - 1]);
    return '${number.substring(0, number.length - 1)}${(last + 7) % 10}';
  }

  Object? _twinOf(Object? one) => switch (_marked(_copyOf(one, 1), 'older')) {
    final Map<Object?, Object?> twin => {
      for (final MapEntry(:key, :value) in twin.entries)
        key: value is bool && _aUsual.hasMatch('$key') ? !value : value,
    },
    final twin => twin,
  };

  Object? _withBefore(Object? value, Gain before, String request) {
    final (id, twin) = (_idOf(before.one), _twinOf(before.one));
    Object? named(Object? value) => switch (value) {
      final Map<Object?, Object?> one when _idOf(one) == id => twin,
      final Map<Object?, Object?> one => {
        for (final MapEntry(:key, :value) in one.entries) key: named(value),
      },
      _ => value,
    };
    final given = isTheirsUsed || id == null ? value : named(value);
    return before.request == request ? _withOne(given, before.at, twin) : given;
  }

  static bool _holdsOne(Object? value, Object? id) => switch (value) {
    final Map<Object?, Object?> all => all.values.any(
      (one) => _holdsOne(one, id),
    ),
    final List<Object?> all => all.any((one) => _holdsOne(one, id)),
    _ => value == id,
  };

  static Object? _withOne(Object? value, List<String> at, Object? one) =>
      switch (value) {
        final List<Object?> all when at.isEmpty => [one, ...all],
        final Map<Object?, Object?> all when at.isNotEmpty => {
          ...all,
          at.first: _withOne(all[at.first], at.sublist(1), one),
        },
        _ => value,
      };

  Object? _movedOn(Object? value, String of, [String name = '']) {
    final inside = name.isEmpty ? of : name;
    return switch (value) {
      final Map<Object?, Object?> one => {
        for (final MapEntry(:key, :value) in one.entries)
          key: _movedOn(value, inside, '$key'),
      },
      final List<Object?> all => [for (final one in all) _movedOn(one, inside)],
      _ when _anId.hasMatch(name) => value,
      final num one => _changedFrom(one, one + 7),
      final String state when _aState.hasMatch(name) =>
        _otherThan(state, of, name) ?? state,
      _ => value,
    };
  }

  num _changedFrom(num one, num now) {
    if (_read.contains(one.abs())) changed[one.abs()] = now.abs();
    return now;
  }

  String? _otherThan(String state, String of, String name) => [
    ...?_news!['$of $name'],
    for (final MapEntry(:key, :value) in _news!.entries)
      if (key.endsWith(' $name') && value.contains(state)) ...value,
  ].where((one) => one != state).firstOrNull;

  List<Gain> get gains => [
    for (final (:sent, :reply) in _givenFirst.values)
      ..._gainsIn(
        json.decode(reply),
        json.decode(json.encode(_replyTo(sent))),
        sent.request,
        const [],
      ),
  ];

  Iterable<Gain> _gainsIn(
    Object? was,
    Object? now,
    String request,
    List<String> at,
  ) sync* {
    if (was is Map && now is Map) {
      for (final MapEntry(:key, :value) in now.entries) {
        yield* _gainsIn(was[key], value, request, [...at, '$key']);
      }
    } else if (was is List && now is List && now.length > was.length) {
      final known = {for (final one in was) '${_idOf(one)}'};
      for (final one in now) {
        final id = '${_idOf(one)}';
        final isMade =
            _made.contains(id) || _made.contains(request.split(' ').last);
        if (known.contains(id) || !isMade) continue;
        yield (request: request, at: at, one: one);
        return;
      }
    }
  }

  static Object? _idOf(Object? one) =>
      one is Map ? one['id'] ?? one['uuid'] : null;

  static bool _isWords(String text) =>
      text.contains(RegExp('[A-Za-z]')) &&
      !text.contains('://') &&
      !_aKind.hasMatch(text) &&
      DateTime.tryParse(text) == null;

  static Object? _named(Object? value, Map<String, String> ids, String? mark) {
    Object? named(Object? value, [String name = '']) => switch (value) {
      final Map<Object?, Object?> one => {
        for (final MapEntry(:key, :value) in one.entries)
          key: named(value, '$key'),
      },
      final List<Object?> all => [for (final one in all) named(one, name)],
      _ when !_anId.hasMatch(name) => value,
      final int id => int.tryParse(ids['$id'] ?? '') ?? id,
      final String id => ids[id] ?? id,
      _ => value,
    };
    final other = named(value);
    return mark == null ? other : _marked(other, mark);
  }

  T _isCopyOf<T>(T first, T copy) {
    _copies[Uri.encodeComponent('$copy')] = Uri.encodeComponent('$first');
    return copy;
  }

  static final _aPart = RegExp(r'/[^/]*\d[^/]*');

  void _notesFacts(Sent one, Object? value) {
    if (value is! Map || one.changes) return;
    facts.putIfAbsent(one.request.replaceAll(_aPart, '/*'), () => []).add({
      for (final MapEntry(:key, :value) in value.entries)
        if (!_anId.hasMatch('$key')) '$key': _isThere(value),
    });
  }

  static bool _isThere(Object? value) => switch (value) {
    null || false || 0 || '' => false,
    final List<Object?> all => all.isNotEmpty,
    _ => true,
  };

  void _counts(Sent one, Object? value) {
    final path = one.request.split(' ').last;
    if (value is List) _lengths[path] = value.length;
    final length = _lengths[path];
    if (length == null || !one.request.startsWith('POST ')) return;
    additions.putIfAbsent(one.request, () => {}).add(length);
  }

  void _remembers(Object? value, String of, [String name = '']) {
    if (value is List) {
      sizes.putIfAbsent(name.isEmpty ? of : name, () => {}).add(value.length);
      for (final one in value) {
        _remembers(one, name.isEmpty ? of : name);
      }
    } else if (value is Map) {
      for (final MapEntry(:key, :value) in value.entries) {
        _remembers(value, name.isEmpty ? of : name, '$key');
      }
    } else if (value is String && value.isNotEmpty) {
      said.add(value);
      if (_aKind.hasMatch(value)) {
        kinds.putIfAbsent('$of $name', () => {}).add(value);
      }
    }
  }

  static DioException _lost(RequestOptions options) =>
      DioException.connectionError(
        requestOptions: options,
        reason: 'no connection',
      );

  static DioException _tooLate(RequestOptions options) =>
      DioException.receiveTimeout(
        timeout: const Duration(seconds: 30),
        requestOptions: options,
      );

  static String? _key(Iterable<String> keys, String request) =>
      keys.contains(request)
      ? request
      : keys.where((key) => isOne(request, of: key)).lastOrNull;

  static bool isOne(String request, {required String of}) {
    final pattern = RegExp.escape(of).replaceAll(r'\*', '[^/]+');
    return RegExp('^$pattern\$').hasMatch(request);
  }

  static ResponseBody _json(int status, Object? value) =>
      ResponseBody.fromString(
        json.encode(value),
        status,
        headers: {
          Headers.contentTypeHeader: [Headers.jsonContentType],
        },
      );

  static ResponseBody get _broken => ResponseBody.fromString(
    '<html><body><h1>502 Bad Gateway</h1></body></html>',
    _brokenAt,
    headers: {
      Headers.contentTypeHeader: ['text/html'],
    },
  );

  static T? _take<T>(Map<String, List<T>> all, String request) {
    final list = all[_key(all.keys, request)];
    return list == null || list.isEmpty ? null : list.removeAt(0);
  }

  static Map<String, String> _fields(Iterable<MapEntry<String, String>> all) {
    final fields = <String, String>{};
    for (final MapEntry(:key, :value) in all) {
      fields.update(key, (old) => '$old, $value', ifAbsent: () => value);
    }
    return fields;
  }

  static Object? _bodyOf(RequestOptions options, List<int> bytes) {
    final data = options.data;
    if (data is FormData) {
      return _fields([
        ...data.fields,
        for (final MapEntry(:key, :value) in data.files)
          MapEntry(key, value.filename ?? 'a file'),
      ]);
    }
    if (bytes.isEmpty) return null;
    if (data is Stream || data is Uint8List) return '${bytes.length} bytes';
    final text = utf8.decode(bytes);
    try {
      return json.decode(text);
    } on FormatException {
      final isForm = '${options.contentType}'.contains('urlencoded');
      return isForm ? Uri.splitQueryString(text) : text;
    }
  }

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final bytes = [...?await requestStream?.expand((part) => part).toList()];
    final asked = options.uri.path.split('/');
    final path = asked.map((one) => _copies[one] ?? one).join('/');
    final request = '${options.method} $path';
    final query = options.uri.queryParametersAll.entries.expand(
      (one) => one.value.map((value) => MapEntry(one.key, value)),
    );
    final one = Sent(request, _fields(query), _bodyOf(options, bytes));
    final key = _key(_replies.keys, request);
    final isInTheBackground =
        _key(_background, request) != null ||
        _answered.contains(request) && _key(_polled, request) != null;
    final what = '$request ${one.query}';
    final fails =
        day == Day.bad &&
        key != null &&
        !isInTheBackground &&
        !_isNext(request) &&
        !_worksNow.contains(request) &&
        !_known.contains(what);
    if (fails) _tries.update(request, (tries) => tries + 1, ifAbsent: () => 1);
    final status = isOffline && !isInTheBackground
        ? _lostAt
        : fails
        ? _waysToFail(one).elementAtOrNull(_tries[request]! - 1)
        : null;
    one.isInVain = status != null;
    if (key == null) unknown.add(one);
    if (!isInTheBackground) {
      sent.add(one);
      waiting.add(one);
    }
    open++;
    var isCancelled = false;
    final directed = _take(_held, request);
    one.isDirected = directed != null;
    final held =
        directed ?? (one.changes || isInTheBackground ? null : _holdsAll);
    final early = (held?.isDone ?? false) ? _replyTo(one) : null;
    final then = early is Uint8List ? null : json.encode(early);
    unawaited(
      cancelFuture?.then((_) {
        isCancelled = true;
        waiting.remove(one);
      }),
    );
    try {
      if (held != null) {
        _heldBack.add(one);
        await held.until.future;
        _heldBack.remove(one);
      }
      final isSlow = (day == Day.slow || isTakingItsTime) && !isInTheBackground;
      await _takes(Duration(milliseconds: isSlow ? 1500 : 20));
    } finally {
      waiting.remove(one);
      open--;
    }
    if (isCancelled) {
      throw DioException.requestCancelled(
        requestOptions: options,
        reason: 'they went on',
      );
    }
    if (status != null) {
      final isRefused = status != _lostAt && status != _brokenAt;
      final message = isRefused ? 'The server says no to $key.' : null;
      failed[request] = (sent: one, status: status, message: message);
      if (status == _lostAt) throw _lost(options);
      return isRefused ? _json(status, refusalOf(message!)) : _broken;
    }
    failed.remove(request);
    _tries.remove(request);
    _worksNow.add(request);
    _answered.add(request);
    if (_take(_once, request) case final once?) {
      one.isDirected = true;
      return once(options, one);
    }
    _known.add(what);
    if (key == null) {
      return _json(404, refusalOf('There is no reply for $one.'));
    }
    final value = then == null || early == null
        ? _replyTo(one)
        : json.decode(then);
    if (value is Uint8List) return ResponseBody.fromBytes(value, 200);
    final of = key
        .split('/')
        .lastWhere((part) => !part.contains(RegExp(r'[*\d]')));
    _counts(one, value);
    _notesFacts(one, value);
    _remembers(value, of);
    if (one.changes) {
      final theirs = _idOf(hadBefore?.one);
      isTheirsUsed =
          isTheirsUsed || theirs != null && _holdsOne(one.body, theirs);
      _made.add(path);
      _makes(value);
      return _json(200, replyOf(value));
    }
    _givenFirst.putIfAbsent(what, () => (sent: one, reply: json.encode(value)));
    final isKnown = _newsIn(value).any(_read.contains);
    hasOtherNews = hasOtherNews || _news != null && isKnown;
    final names = {
      for (final one in asked)
        if (_copies[one] case final first?)
          Uri.decodeComponent(first): Uri.decodeComponent(one),
    };
    final given = switch (hadBefore) {
      _ when names.isNotEmpty => _named(value, names, held?.mark),
      _ when held?.mark != null => _marked(value, held!.mark!),
      _ when _news != null => _movedOn(value, of),
      _ when hasMuch => _muchOf(value),
      _ when isTurned => _turnedOf(value),
      final before? => _withBefore(value, before, request),
      _ => value,
    };
    _read.addAll(_newsIn(value));
    return _json(200, replyOf(given));
  }

  void _makes(Object? value) {
    if (_idOf(value) case final id?) _made.add('$id');
    if (value is Map) value.values.forEach(_makes);
  }

  @override
  void close({bool force = false}) {}
}

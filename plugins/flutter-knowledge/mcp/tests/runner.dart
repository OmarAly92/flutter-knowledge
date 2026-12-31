import 'dart:async';
import 'dart:convert';
import 'dart:ffi' as ffi;
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data' show ByteData;
import 'dart:ui' as ui show FontWeight, IsolateNameServer, ParagraphBuilder, ParagraphConstraints, ParagraphStyle, PlatformDispatcher, TextStyle, channelBuffers;

import 'package:flutter/widgets.dart' show debugOnRebuildDirtyWidget, StatefulElement;
import 'package:flutter_test/flutter_test.dart' hide Declarer;
import 'package:flutter_test/src/known_pictures.dart';
import 'package:test_api/src/backend/declarer.dart';
import 'package:test_api/src/backend/group.dart';
import 'package:test_api/src/backend/invoker.dart';
import 'package:test_api/src/backend/live_test.dart';
import 'package:test_api/src/backend/metadata.dart';
import 'package:test_api/src/backend/operating_system.dart';
import 'package:test_api/src/backend/runtime.dart';
import 'package:test_api/src/backend/state.dart';
import 'package:test_api/src/backend/suite.dart';
import 'package:test_api/src/backend/suite_platform.dart';
import 'package:test_api/src/backend/test.dart';

const _mark = '@@fk ';
const _unit = 'flutter-knowledge-unit';
const _again = Duration(milliseconds: 1500);
const _mostPrints = 40;
const _unknown = 'unknown';
const _sample = 'Hamburg 123 \u0623\u0628\u062c\u062f';
const _weights = [ui.FontWeight.w400, ui.FontWeight.w500, ui.FontWeight.w600, ui.FontWeight.w700, ui.FontWeight.w900];

typedef TestFile = (String uri, FutureOr<void> Function() declare);

typedef _CText = ffi.Pointer<ffi.Uint8>;

final _spawn = ffi.DynamicLibrary.process().lookupFunction<ffi.Void Function(_CText, _CText), void Function(_CText, _CText)>('Spawn');
final _malloc = ffi.DynamicLibrary.process().lookupFunction<_CText Function(ffi.IntPtr), _CText Function(int)>('malloc');

_CText _c(String text) {
  final bytes = utf8.encode(text);
  return _malloc(bytes.length + 1)..asTypedList(bytes.length + 1).setAll(0, [...bytes, 0]);
}

Future<void> serve() async {
  final entry = _c('unit'), route = _c('/');
  await for (final job in stdin.transform(utf8.decoder).transform(const LineSplitter())) {
    final port = ReceivePort();
    var isUp = false;
    ui.IsolateNameServer.removePortNameMapping(_unit);
    ui.IsolateNameServer.registerPortWithName(port.sendPort, _unit);
    _spawn(entry, route);
    final again = Timer.periodic(_again, (_) => isUp ? null : _spawn(entry, route));
    await for (final told in port) {
      if (told == null) break;
      if (told is SendPort) {
        told.send(isUp ? null : job);
        isUp = true;
      } else {
        stdout.writeln('$_mark$told');
      }
    }
    again.cancel();
    port.close();
    stdout.writeln('$_mark{"over":true,"memory":${ProcessInfo.currentRss}}');
    await stdout.flush();
  }
  exit(0);
}

Future<void> runUnit(List<TestFile> files) async {
  final replies = ui.IsolateNameServer.lookupPortByName(_unit)!;
  final asked = ReceivePort();
  replies.send(asked.sendPort);
  final jobs = StreamIterator<Object?>(asked);
  await jobs.moveNext();
  if (jobs.current case final String text) {
    final job = jsonDecode(text) as Map<String, Object?>;
    void tell(Map<String, Object?> what) => replies.send(jsonEncode(what));
    try {
      await _Unit(job, tell).run(files);
    } catch (error, stack) {
      tell({'broken': '$error\n$stack'});
    }
    replies.send(null);
  }
  asked.close();
  Isolate.current.kill();
}

class _Voice implements Stdout {
  _Voice(this._out, this._says);

  final Stdout _out;
  final void Function(String line) _says;
  final _bytes = <int>[];
  var _begun = '';

  void _tell(String text) {
    final lines = '$_begun$text'.split('\n');
    _begun = lines.removeLast();
    lines.forEach(_says);
  }

  void _tellBytes(int count) {
    if (count == 0) return;
    _tell(utf8.decode(_bytes.sublist(0, count), allowMalformed: true));
    _bytes.removeRange(0, count);
  }

  void ends() {
    _tellBytes(_bytes.length);
    if (_begun.isNotEmpty) _tell('\n');
  }

  @override
  void write(Object? object) {
    _tellBytes(_bytes.length);
    _tell('$object');
  }

  @override
  void writeln([Object? object = '']) => write('$object\n');

  @override
  void writeAll(Iterable<Object?> objects, [String separator = '']) => write(objects.join(separator));

  @override
  void writeCharCode(int charCode) => write(String.fromCharCode(charCode));

  @override
  void add(List<int> data) {
    _bytes.addAll(data);
    _tellBytes(_bytes.lastIndexOf(10) + 1);
  }

  @override
  void addError(Object error, [StackTrace? stackTrace]) => _out.addError(error, stackTrace);

  @override
  Future<void> addStream(Stream<List<int>> stream) => stream.forEach(add);

  @override
  Future<void> flush() async {}

  @override
  Future<void> close() async {}

  @override
  Future<Object?> get done => _out.done;

  @override
  Encoding get encoding => _out.encoding;

  @override
  set encoding(Encoding value) => _out.encoding = value;

  String get lineTerminator => '\n';

  set lineTerminator(String value) {}

  @override
  int get terminalColumns => _out.terminalColumns;

  @override
  int get terminalLines => _out.terminalLines;

  @override
  bool get hasTerminal => false;

  @override
  bool get supportsAnsiEscapes => false;

  @override
  IOSink get nonBlocking => this;

  @override
  Object? noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Unit {
  _Unit(this.job, this.tell);

  final Map<String, Object?> job;
  final void Function(Map<String, Object?>) tell;
  final built = <String>{};
  final places = <String, int>{};
  var fonts = 0;
  var isHeard = true;
  late final Suite suite;

  Future<void> run(List<TestFile> files) async {
    final voice = _Voice(stdout, (line) => tell({'said': line}));
    await IOOverrides.runZoned(() => _run(files), stdout: () => voice);
    voice.ends();
  }

  Future<void> _run(List<TestFile> files) async {
    final (uri, declare) = files[job['file']! as int];
    Directory.current = job['root']! as String;
    _countFonts();
    goldenFileComparator = LocalFileComparator(Uri.parse(uri));
    autoUpdateGoldenFiles = job['takes'] == true;
    KnownPictures.folder = Platform.environment['FK_PICTURES'];
    KnownPictures.tell = tell;
    debugOnRebuildDirtyWidget = (element, _) {
      built.add('${element.widget.runtimeType}');
      if (element is StatefulElement) built.add('${element.state.runtimeType}');
    };
    final timeout = switch (job) {
      {'timeout': final int lasts} => Timeout(Duration(milliseconds: lasts)),
      {'factor': final num factor} => Timeout.factor(factor),
      _ => null,
    };
    final declarer = Declarer(metadata: Metadata(timeout: timeout, retry: job['retry'] as int?));
    final stories = <String, bool>{};
    await runZoned(() => declarer.declare(() => declare()), zoneValues: {#stories: stories});
    final isWhole = stories['areNew'] ?? true;
    final only = job['only'] as List<Object?>?, except = job['except'] as List<Object?>? ?? const [];
    if (isWhole && only != null) return;
    final name = (job['name'] as String?)?.toLowerCase();
    bool isMeant(Test test) => (name == null || test.name.toLowerCase().contains(name)) && (isWhole || (only?.contains(test.name) ?? !except.contains(test.name)));
    suite = Suite(declarer.build(), SuitePlatform(Runtime.vm, os: OperatingSystem.findByIoName(Platform.operatingSystem)));
    final all = suite.group;
    void count(Group group) {
      for (final one in group.entries) {
        one is Group ? count(one) : places[(one as Test).name] ??= places.length;
      }
    }

    count(all);
    final group = name == null && isWhole ? all : all.filter(isMeant);
    if (group != null) await Invoker.guard<Future<void>>(() => _walk(group, []));
    if (built.isNotEmpty) tell({'built': built.toList()});
    if (fonts > 0 || !isHeard) tell({'fonts': isHeard ? '$fonts ${_shapes(job['families'])}' : _unknown});
  }

  String _shapes(Object? families) {
    double widthOf(String? family, ui.FontWeight weight) {
      final text = ui.ParagraphBuilder(ui.ParagraphStyle(fontSize: 100))
        ..pushStyle(ui.TextStyle(fontFamily: family, fontWeight: weight))
        ..addText(_sample);
      return (text.build()..layout(const ui.ParagraphConstraints(width: double.infinity))).maxIntrinsicWidth;
    }

    final plain = widthOf(null, _weights.first);
    return [
      if (families case final List<Object?> names)
        for (final name in names)
          if ([for (final weight in _weights) widthOf('$name', weight)] case final widths when widths.any((width) => width != plain)) '$name=${widths.map((width) => width.round()).join('/')}',
    ].join(' ');
  }

  void _countFonts() {
    void hear(String channel, ByteData? data, void Function(ByteData?)? reply) {
      final said = channel == 'flutter/system' && data != null ? utf8.decode(data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes), allowMalformed: true) : '';
      if (said.contains('fontsChange')) fonts += 1;
      ui.channelBuffers.push(channel, data, reply ?? (_) {});
    }

    try {
      (ui.PlatformDispatcher.instance as dynamic).onPlatformMessage = hear;
    } on Error {
      isHeard = false;
    }
  }

  Future<void> _walk(Group group, List<Group> parents) async {
    if (group.metadata.skip) return tell({'skipped': group.testCount});
    parents.add(group);
    try {
      if (group.setUpAll case final Test setUpAll when !await _live(setUpAll, parents, isTest: false)) return;
      for (final entry in group.entries) {
        if (entry is Group) {
          await _walk(entry, parents);
        } else if (entry.metadata.skip) {
          tell({'skipped': 1});
        } else {
          await _live(entry as Test, parents);
        }
      }
    } finally {
      if (group.tearDownAll case final Test tearDownAll) await _live(tearDownAll, parents, isTest: false);
      parents.remove(group);
    }
  }

  Future<bool> _live(Test test, List<Group> parents, {bool isTest = true}) async {
    final live = test.load(suite, groups: parents);
    final errors = <Map<String, String>>[], prints = <String>[];
    var isOver = false;
    live.onError.listen((error) {
      final said = {'error': '${error.error}', 'stack': '${error.stackTrace}'};
      isOver ? tell({'late': test.name, 'errors': [said]}) : errors.add(said);
    });
    final messages = live.onMessage.listen((message) => prints.addAll(message.text.split('\n')));
    final clock = Stopwatch()..start();
    await Future<void>.microtask(live.run);
    await null;
    final isGood = live.state.result.isPassing;
    if (isTest || !isGood) tell({'test': test.name, 'at': places[test.name] ?? places.length, 'ms': clock.elapsedMilliseconds, if (live.state.result == Result.skipped) 'skips': true, if (!isGood) ...{'errors': errors, 'prints': _worth(prints)}});
    isOver = true;
    unawaited(messages.cancel());
    await Future<void>(() {});
    return isGood;
  }

  List<String> _worth(List<String> prints) {
    final start = prints.indexWhere((line) => line.startsWith('══╡') || line.startsWith('The following'));
    return prints.skip(start < 0 ? (prints.length - _mostPrints).clamp(0, prints.length) : start).take(_mostPrints * 3).toList();
  }
}

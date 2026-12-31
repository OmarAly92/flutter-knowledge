import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';

import '_goldens_io.dart' show LocalFileComparator;
import 'goldens.dart';

typedef _Part = Map<String, Object?>;

abstract final class KnownPictures {
  static String? folder;
  static void Function(Map<String, Object?>)? tell;
  static String? _mark;
  static List<_Part>? _parts;

  static Future<String?> judge(Uri picture, ui.Image image, Object? item) async {
    final file = _fileOf(picture);
    if (file == null || folder == null) return null;
    final isPlain = goldenFileComparator.runtimeType == LocalFileComparator && !autoUpdateGoldenFiles;
    final root = item is Element ? item : null;
    final mark = _mark = await _markOf(image);
    _parts = null;
    if (!file.existsSync()) {
      tell?.call({'picture': file.path, 'state': autoUpdateGoldenFiles ? 'new' : 'missing'});
      return isPlain ? 'Could not be compared against non-existent file: "$picture"' : null;
    }
    final approved = file.readAsBytesSync();
    final stored = _read(approved);
    final known = stored ?? {'mark': await _markOfPng(approved)};
    if (known['mark'] == mark) {
      if (known['parts'] == null) _write(approved, {'mark': mark, 'parts': root == null ? const <_Part>[] : _partsOf(root)});
      tell?.call({'picture': file.path, 'state': 'same'});
      return '';
    }
    final parts = _parts = root == null ? [] : _partsOf(root);
    final old = (known['parts'] as List<Object?>?)?.cast<_Part>();
    final (share, places) = await _placesOf(approved, image);
    tell?.call({
      'picture': file.path,
      'state': 'differs',
      'share': share,
      'changes': old == null ? null : _changes(old, parts),
      'places': [
        for (final place in places) {'x': place.left, 'y': place.top, 'w': place.width, 'h': place.height, 'at': _innermost(parts, place)},
      ],
      'beside': await _beside(approved, image, places, file),
    });
    return isPlain ? 'Golden "$picture": Pixel test failed, ${share.toStringAsFixed(2)}% diff detected.' : null;
  }

  static void learn(Uri picture, Object? item) {
    final file = _fileOf(picture);
    if (file == null || folder == null || _mark == null || !file.existsSync()) return;
    if (!autoUpdateGoldenFiles) return tell?.call({'picture': file.path, 'state': 'same'});
    _write(file.readAsBytesSync(), {'mark': _mark, 'parts': _parts ?? (item is Element ? _partsOf(item) : null)});
  }

  static File? _fileOf(Uri picture) {
    final comparator = goldenFileComparator;
    return comparator is LocalFileComparator ? File.fromUri(comparator.basedir.resolveUri(picture)) : null;
  }

  static File _record(Uint8List png) => File('$folder/${_hashOf(png)}');

  static Map<String, Object?>? _read(Uint8List png) {
    final record = _record(png);
    try {
      return record.existsSync() ? jsonDecode(record.readAsStringSync()) as Map<String, Object?> : null;
    } on FormatException {
      return null;
    }
  }

  static void _write(Uint8List png, Map<String, Object?> known) {
    final record = _record(png);
    final parts = (known['parts'] as List<Object?>?)?.cast<_Part>();
    File('${record.path}.$pid').writeAsStringSync(jsonEncode({...known, if (parts != null) 'parts': [for (final part in parts) {...part}..remove('above')]}));
    File('${record.path}.$pid').renameSync(record.path);
  }

  static String _hashOf(Uint8List bytes) {
    final whole = bytes.lengthInBytes ~/ 8;
    final words = bytes.offsetInBytes % 8 == 0 ? bytes.buffer.asUint64List(bytes.offsetInBytes, whole) : Uint8List.fromList(bytes).buffer.asUint64List(0, whole);
    var one = 0x9e3779b97f4a7c15 ^ bytes.lengthInBytes, other = 0xc2b2ae3d27d4eb4f;
    for (var index = 0; index < words.length; index += 1) {
      if (index.isEven) {
        one = (one ^ words[index]) * 0x100000001b3;
        one ^= one >>> 29;
      } else {
        other = (other ^ words[index]) * 0x9fb21c651e98df25;
        other ^= other >>> 32;
      }
    }
    for (var index = whole * 8; index < bytes.length; index += 1) {
      one = (one ^ bytes[index]) * 0x100000001b3;
    }
    return '${one.toUnsigned(64).toRadixString(16)}${other.toUnsigned(64).toRadixString(16)}';
  }

  static Future<String> _markOf(ui.Image image) async => '${image.width}x${image.height} ${_hashOf(await _raw(image))}';

  static Future<Uint8List> _raw(ui.Image image) async => (await image.toByteData())!.buffer.asUint8List();

  static Future<ui.Image> _decode(Uint8List png) async => (await (await ui.instantiateImageCodec(png)).getNextFrame()).image;

  static Future<String> _markOfPng(Uint8List png) async {
    final image = await _decode(png);
    final mark = await _markOf(image);
    image.dispose();
    return mark;
  }

  static const _sharp = 1.5;
  static double get _ratio => WidgetsBinding.instance.platformDispatcher.views.first.devicePixelRatio;

  static double _half(double value) => (value * 2).roundToDouble() / 2;

  static List<_Part> _partsOf(Element root) {
    final parts = <_Part>[];
    void visit(Element element, List<String> above) {
      final place = _placeIn(element);
      final isNearer = above.isNotEmpty && _fileIn(above.first) == _fileIn(place ?? above.first);
      final own = place == null ? above : [place, ...above.skip(isNearer ? 1 : 0)];
      if (element is RenderObjectElement) {
        final object = element.renderObject;
        final said = object is RenderBox && object.hasSize && object.attached ? _say(object) : null;
        if (said != null) {
          final box = MatrixUtils.transformRect(object.getTransformTo(null), (object as RenderBox).paintBounds);
          if (box.isFinite) parts.add({...said, 'x': _half(box.left), 'y': _half(box.top), 'w': _half(box.width), 'h': _half(box.height), 'at': own.firstOrNull ?? '', 'above': own.skip(1).take(3).toList()});
        }
      }
      element.debugVisitOnstageChildren((child) => visit(child, own));
    }

    visit(root, []);
    return parts;
  }

  static String _fileIn(String place) => place.split(':').first;

  static _Part? _say(RenderBox object) => switch (object) {
    RenderParagraph() => {'text': object.text.toPlainText(includeSemanticsLabels: false), 'look': _styleOf(object.text)},
    RenderDecoratedBox(:final decoration) when decoration is BoxDecoration => {'box': true, 'look': _boxOf(decoration)},
    RenderPhysicalModel(:final color) || RenderPhysicalShape(:final color) => {'box': true, 'look': _colorOf(color)},
    RenderImage(:final image?) => {'image': '${image.width}x${image.height}', 'look': ''},
    RenderCustomPaint(:final painter?) => {'drawing': '${painter.runtimeType}', 'look': ''},
    _ => null,
  };

  static String _colorOf(Color color) => '#${color.toARGB32().toRadixString(16).padLeft(8, '0')}'.replaceFirst('#ff', '#');

  static String _boxOf(BoxDecoration box) => [
    if (box.color case final Color color) _colorOf(color),
    if (box.gradient != null) 'gradient',
    if (box.border case Border(:final top) when top.width > 0 && top.style != BorderStyle.none) 'border ${_plain(top.width)} ${_colorOf(top.color)}',
    if (box.borderRadius case BorderRadius(:final topLeft) when topLeft.x > 0) 'corner ${_plain(topLeft.x)}',
    if (box.boxShadow?.isNotEmpty ?? false) 'shadow',
  ].join(', ');

  static String _styleOf(InlineSpan span) {
    TextStyle? style;
    span.visitChildren((child) {
      style = child.style ?? span.style;
      return child is TextSpan && (child.text ?? '').isEmpty;
    });
    final own = span.style?.merge(style) ?? style;
    return own == null ? '' : '${own.fontSize == null ? '?' : _plain(own.fontSize!)} px, weight ${own.fontWeight?.value ?? 400}, ${_colorOf(own.color ?? const Color(0xff000000))}';
  }

  static String? _placeIn(Element element) {
    final json = element.toDiagnosticsNode().toJsonMap(InspectorSerializationDelegate(service: WidgetInspectorService.instance, subtreeDepth: 0));
    if (json['creationLocation'] case {'file': final String file, 'line': final int line}) {
      const scheme = 'org-dartlang-root:///';
      if (file.startsWith(scheme) && !file.startsWith('${scheme}test/')) return '${file.substring(scheme.length)}:$line';
    }
    return null;
  }

  static List<Map<String, Object?>> _changes(List<_Part> old, List<_Part> now) {
    String kind(_Part part) => part.containsKey('text') ? 'text' : part.containsKey('image') ? 'image' : part.containsKey('drawing') ? 'drawing' : 'box';
    String name(_Part part) => '${kind(part)} ${part['text'] ?? part['image'] ?? part['drawing'] ?? ''} ${part['at']}';
    final pairs = <(_Part, _Part)>[];
    final (left, fresh) = ([...old], [...now]);
    for (final same in [name, (_Part part) => '${kind(part)} ${part['at']}']) {
      for (final part in [...fresh]) {
        final index = left.indexWhere((other) => same(other) == same(part));
        if (index < 0) continue;
        pairs.add((left.removeAt(index), part));
        fresh.remove(part);
      }
    }
    String called(_Part part) => part['text'] != null ? '"${_short('${part['text']}')}"' : '${kind(part)} ${part['drawing'] ?? ''}'.trim();
    Map<String, Object?> say(String said, _Part part) => {'said': said, 'at': _placesOfPart(part)};
    final (told, moves) = (<Map<String, Object?>>[], <String, List<_Part>>{});
    for (final (before, after) in pairs) {
      final what = [
        if (before['text'] != after['text']) 'was "${_short('${before['text']}')}"',
        if (before['look'] != after['look']) '${_apart(after, before)}, was ${_apart(before, after)}',
        if (before['w'] != after['w'] || before['h'] != after['h']) '${_size(after)}, was ${_size(before)}',
      ];
      final (dx, dy) = ((after['x']! as num) - (before['x']! as num), (after['y']! as num) - (before['y']! as num));
      final move = [if (dy != 0) '${_plain(dy.abs())} ${dy > 0 ? 'down' : 'up'}', if (dx != 0) '${_plain(dx.abs())} ${dx > 0 ? 'right' : 'left'}'].join(' and ');
      if (what.isNotEmpty) {
        told.add(say('${called(after)}: ${what.join('; ')}${move.isEmpty ? '' : '; moved $move'}', after));
      } else if (move.isNotEmpty) {
        (moves[move] ??= []).add(after);
      }
    }
    told.addAll([for (final part in fresh) say('new: ${called(part)}', part), for (final part in left) say('gone: ${called(part)}', part)]);
    for (final MapEntry(key: move, value: parts) in moves.entries) {
      final first = parts.firstWhere((part) => part['text'] != null, orElse: () => parts.first);
      told.add(say(parts.length == 1 ? '${called(first)} moved $move' : '${parts.length} things moved $move, from ${called(first)} on', first));
    }
    return told;
  }

  static List<Object?> _placesOfPart(_Part part) => [if (part['at'] != '') part['at'], ...?part['above'] as List<Object?>?];

  static String _apart(_Part part, _Part other) {
    final [own, others] = [for (final one in [part, other]) '${one['look']}'.split(', ')];
    final found = own.where((word) => word.isNotEmpty && !others.contains(word)).join(', ');
    return found.isEmpty ? 'nothing' : found;
  }

  static String _plain(num value) => value == value.roundToDouble() ? '${value.round()}' : '$value';

  static String _size(_Part part) => '${_plain(part['w']! as num)}x${_plain(part['h']! as num)}';

  static String _short(String text) => text.length > 40 ? '${text.substring(0, 38).replaceAll('\n', ' ')}…' : text.replaceAll('\n', ' ');

  static List<Object?> _innermost(List<_Part> parts, Rect place) {
    final over = [
      for (final part in parts)
        if ('${part['at']}'.isNotEmpty && Rect.fromLTWH(_n(part['x']), _n(part['y']), _n(part['w']), _n(part['h'])).inflate(1).contains(place.center)) part,
    ]..sort((one, other) => (_n(one['w']) * _n(one['h'])).compareTo(_n(other['w']) * _n(other['h'])));
    return over.isEmpty ? const [] : _placesOfPart(over.first);
  }

  static double _n(Object? value) => (value! as num).toDouble();

  static Future<(double, List<Rect>)> _placesOf(Uint8List approved, ui.Image image) async {
    final old = await _decode(approved);
    if (old.width != image.width || old.height != image.height) {
      old.dispose();
      return (100.0, <Rect>[]);
    }
    final [before, after] = [for (final one in [old, image]) (await _raw(one)).buffer.asUint32List()];
    final cell = (24 * _ratio).round();
    final (columns, rows) = ((image.width / cell).ceil(), (image.height / cell).ceil());
    final cells = List.filled(columns * rows, false);
    var count = 0;
    for (var y = 0; y < image.height; y += 1) {
      for (var x = 0, at = y * image.width; x < image.width; x += 1, at += 1) {
        if (before[at] == after[at]) continue;
        count += 1;
        cells[(y ~/ cell) * columns + x ~/ cell] = true;
      }
    }
    old.dispose();
    final places = <Rect>[];
    for (var start = 0; start < cells.length; start += 1) {
      if (!cells[start]) continue;
      final waiting = [start];
      var box = Rect.zero;
      cells[start] = false;
      while (waiting.isNotEmpty) {
        final at = waiting.removeLast();
        final (x, y) = (at % columns, at ~/ columns);
        final own = Rect.fromLTWH(x * cell / _ratio, y * cell / _ratio, cell / _ratio, cell / _ratio);
        box = box == Rect.zero ? own : box.expandToInclude(own);
        for (var dy = math.max(0, y - 1); dy <= math.min(rows - 1, y + 1); dy += 1) {
          for (var dx = math.max(0, x - 1); dx <= math.min(columns - 1, x + 1); dx += 1) {
            if (cells[dy * columns + dx]) waiting.add(dy * columns + dx);
            cells[dy * columns + dx] = false;
          }
        }
      }
      places.add(box);
    }
    places.sort((one, other) => (other.width * other.height).compareTo(one.width * one.height));
    return (100 * count / (image.width * image.height), places);
  }

  static Future<String?> _beside(Uint8List approved, ui.Image image, List<Rect> places, File file) async {
    final target = Platform.environment['FK_BESIDE'];
    if (target == null) return null;
    final old = await _decode(approved);
    final (scale, gap) = (1 / _ratio, 12.0);
    final size = Size((old.width + image.width) * scale + gap, math.max(old.height, image.height) * scale);
    final recorder = ui.PictureRecorder();
    final canvas = Canvas(recorder)
      ..scale(_sharp)
      ..drawRect(Offset.zero & size, Paint()..color = const Color(0xff808080));
    for (final (index, one) in [old, image].indexed) {
      final left = index * (old.width * scale + gap);
      canvas.drawImageRect(one, Offset.zero & Size(one.width.toDouble(), one.height.toDouble()), Rect.fromLTWH(left, 0, one.width * scale, one.height * scale), Paint()..filterQuality = FilterQuality.medium);
      for (final place in places.take(8)) {
        canvas.drawRect(place.shift(Offset(left, 0)).inflate(2), Paint()..style = PaintingStyle.stroke..strokeWidth = 2..color = const Color(0xffff2d55));
      }
    }
    final drawn = await recorder.endRecording().toImage((size.width * _sharp).ceil(), (size.height * _sharp).ceil());
    final png = await drawn.toByteData(format: ui.ImageByteFormat.png);
    final path = '$target/${file.uri.pathSegments.last}';
    File(path)..parent.createSync(recursive: true)..writeAsBytesSync(png!.buffer.asUint8List());
    old.dispose();
    drawn.dispose();
    return path;
  }
}

import { LOOKS, noted, readLook } from './app-looks.mjs';

const PART = '\u001f';
const ITEM = '\u001e';
const MAX_ITEMS = 80;
const MAX_HIDDEN = 400;
const MAX_BRIEF = 4;
const MAX_FAULTS = 8;
const MAX_TITLE = 40;
const NO_ROOM = 'no room for its text';
const UNDRAWN = 'part of the screen';
const FAILED = 'not drawn because its layout failed';
const FAULT = /^cut off$|^splits | is drawn away from |^out of reach |^no room |^not drawn /;
const SHORT = 2;
const LONGEST_ROW = 110;
const SAME_HEIGHT = 6;
const SAME_PLACE = 2;
const GLIMPSE = 10;
const BESIDE = 24;
const NEAREST = 2;
const TOGGLES = new Set(['switch', 'checkbox', 'radio']);
export const OUT_OF_REACH = 'out of reach outside its parent';
export const TOUCHED = new Set(['field', ...TOGGLES, 'slider', 'wheel', 'native']);
const TAPS = new Set(['button', 'link', 'tappable']);
const UNPLACED = new Set(['field', 'slider', 'progress bar', 'wheel', 'web page', UNDRAWN]);
const UNSEEN = /^[\u200b-\u200f\u2060\ufeff]+|[\u200b-\u200f\u2060\ufeff]+$/g;
export const LOADS = 2;
const MAY_LOAD = 1;
const LOADERS = { 'shimmer|skeleton': 'bones', 'load(?:ing|er)|spin': 'sign', lottie: 'film' };
const NATIVE_ENTRIES = ['items', 'destinations', 'labels', 'tabs', 'segments'];
const NATIVE_NAMES = ['label', 'title', 'text', 'buttonLabel'];
const NATIVE_CALLS = ['onTap', 'onDestinationSelected', 'onSelected', 'onValueChanged', 'onChanged', 'onPressed'];
const read = (from, names) => names.map((name) => `tried(() => ${from}.${name})`).join(', ');

export const ON_STAGE = `
  final isStill = !SchedulerBinding.instance.hasScheduledFrame;
  List<Element> onStage(Element element, [void Function(Element, RenderObject)? onFailed]) {
    final children = <Element>[];
    try {
      element.debugVisitOnstageChildren(children.add);
    } catch (_) {
      children.clear();
      element.visitChildren(children.add);
    }
    children.removeWhere((child) {
      final render = child is RenderObjectElement ? child.renderObject : null;
      if (render == null) return false;
      final place = render.parentData;
      if (place is KeepAliveParentDataMixin && place.keptAlive) return true;
      final isUnlaid = render is RenderBox ? !render.hasSize : render is RenderSliver && render.geometry == null;
      if (!isUnlaid && !(isStill && render.debugNeedsLayout)) return false;
      final around = render.parent;
      if (around != null && !around.debugNeedsLayout) onFailed?.call(child, around);
      return true;
    });
    return children;
  }
`;

export const PROBE = `
  HitTestResult probe(Offset point, int window, [void Function()? onFailed]) {
    final result = HitTestResult();
    var isTouched = false;
    final watch = ZoneSpecification(createTimer: (_, parent, zone, duration, act) {
      isTouched = true;
      return parent.createTimer(zone, duration, act);
    });
    try {
      runZoned(() => WidgetsBinding.instance.hitTestInView(result, point, window), zoneSpecification: watch);
    } catch (_) {
      onFailed?.call();
    }
    if (isTouched) WidgetsBinding.instance.pointerRouter.route(const PointerCancelEvent());
    return result;
  }
`;

export const WALK = `
  ${ON_STAGE}
  ${PROBE}
  final binding = WidgetsBinding.instance;
  final view = binding.renderViews.first;
  final screen = Offset.zero & view.size;
  final items = <List<String>>[];
  final elements = <Element>[];
  final holders = <List<String>, Element>{};
  Element? holder;
  var cards = 0;
  var ready = true;
  var turns = false;
  var loads = 0;
  final loaders = <Type, String>{};
  String loaderIn(String name) {
    ${Object.entries(LOADERS).map(([names, kind]) => `if (RegExp(r'${names}', caseSensitive: false).hasMatch(name)) return '${kind}';`).join(' ')}
    return '';
  }
  var behind = 0;
  RenderObject? barrier;
  Iterable<RenderObject> touchedAt(Offset point) {
    final result = probe(point, view.flutterView.viewId, () => ready = ready && isStill);
    return result.path.map((entry) => entry.target).whereType<RenderObject>();
  }
  bool reachable(RenderBox box, Offset point) => touchedAt(point).contains(box);
  Rect areaOf(RenderBox box) {
    final area = MatrixUtils.transformRect(box.getTransformTo(null), Offset.zero & box.size);
    return area.isFinite ? area : Rect.zero;
  }
  Rect? clipIn(RenderObject around, RenderObject child) {
    final clip = around.describeApproximatePaintClip(child);
    if (clip == null || around is! RenderClipRect && around is! RenderClipRRect && around is! RenderClipOval && around is! RenderClipPath) return clip;
    final Object? own = (around as dynamic).clipper?.getClip((around as RenderBox).size);
    return own is RRect ? own.outerRect : own is Path ? own.getBounds() : own is Rect ? own : clip;
  }
  Rect shownOf(RenderBox box) {
    var area = areaOf(box).intersect(screen);
    for (RenderObject child = box; !area.isEmpty && child.parent != null; child = child.parent!) {
      final clip = clipIn(child.parent!, child);
      if (clip != null) area = area.intersect(MatrixUtils.transformRect(child.parent!.getTransformTo(null), clip));
    }
    return area;
  }
  bool solid(RenderObject target) {
    if (target is RenderBlockSemantics) return target.blocking;
    if (target is RenderParagraph || target is RenderImage) return true;
    final decoration = target is RenderDecoratedBox ? target.decoration as dynamic : null;
    if (decoration is BoxDecoration || decoration is ShapeDecoration) {
      if (decoration.gradient != null || decoration.image != null) return true;
      return decoration.color != null && decoration.color.a > 0.3;
    }
    final painted = target is RenderPhysicalModel || target is RenderPhysicalShape || target.runtimeType.toString() == '_RenderColoredBox';
    return painted && (target as dynamic).color.a > 0.3;
  }
  bool isBeyond(RenderBox box, Offset point) {
    var at = box.globalToLocal(point);
    for (RenderObject child = box; child.parent != null; child = child.parent!) {
      final around = child.parent!;
      final step = Matrix4.identity();
      around.applyPaintTransform(child, step);
      at = MatrixUtils.transformPoint(step, at);
      if (around is RenderBox && around is! RenderTransform && around is! RenderFollowerLayer && around.hasSize && !around.size.contains(at)) return true;
    }
    return false;
  }
  bool isAbove(RenderObject other, RenderObject box) {
    final line = [for (RenderObject? part = other; part != null; part = part.parent) part];
    var own = box;
    while (own.parent != null && !line.contains(own.parent)) own = own.parent!;
    if (own.parent == null) return true;
    final next = line[line.indexOf(own.parent!) - 1];
    final parts = <RenderObject>[];
    own.parent!.visitChildren(parts.add);
    return parts.indexOf(next) > parts.indexOf(own);
  }
  String barredAt(RenderBox box, Offset point) {
    final path = touchedAt(point);
    if (path.contains(box)) return '';
    final own = <RenderObject>{for (RenderObject? part = box; part != null; part = part.parent) part};
    final over = path.where((target) => !own.contains(target) && solid(target));
    final beyond = isBeyond(box, point);
    if (over.any((target) => !beyond || isAbove(target, box))) return 'covered';
    return beyond ? 'beyond' : '';
  }
  const spots = [Alignment(-0.6, 0), Alignment(0.6, 0), Alignment(0, -0.6), Alignment(0, 0.6), Alignment(-0.6, -0.6), Alignment(0.6, 0.6), Alignment(0.6, -0.6), Alignment(-0.6, 0.6)];
  (Offset, String) touchOf(RenderBox box, Offset middle, Rect shown) {
    final barred = barredAt(box, middle);
    if (barred.isEmpty) return (middle, '');
    final own = <RenderObject>{for (RenderObject? part = box; part != null; part = part.parent) part};
    bool leadsTo(RenderObject target, Offset point) {
      final path = touchedAt(point).toList();
      return path.contains(target) && path.take(path.indexOf(target)).whereType<RenderPointerListener>().every(own.contains);
    }
    final around = holder?.findRenderObject();
    for (final (target, area) in [(box, shown), if (around is RenderBox && around.hasSize) (around, shownOf(around))]) {
      final free = area.isEmpty ? null : spots.map((spot) => spot.withinRect(area)).where((at) => leadsTo(target, at)).firstOrNull;
      if (free != null) return (free, '');
    }
    return (middle, barred);
  }
  Iterable<String> flawsOf(RenderObject? paragraph) sync* {
    if (paragraph is! RenderParagraph || paragraph.debugNeedsLayout) return;
    if (paragraph.didExceedMaxLines || paragraph.textSize.height > paragraph.size.height + 1) yield 'cut off';
    final text = paragraph.text.toPlainText();
    List<Rect> boxesOf(int start, int end) => [for (final box in paragraph.getBoxesForSelection(TextSelection(baseOffset: start, extentOffset: end))) box.toRect()];
    for (final word in RegExp(r'[\\p{L}\\p{M}\\p{N}]+(?:[.,:]\\p{N}+)*', unicode: true).allMatches(text)) {
      if (RegExp(r'[\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}\\p{Script=Thai}\\p{Script=Lao}\\p{Script=Khmer}\\p{Script=Myanmar}]', unicode: true).hasMatch(word[0]!)) continue;
      final boxes = boxesOf(word.start, word.end);
      if (boxes.length > 1 && (boxes.last.center.dy - boxes.first.center.dy).abs() > boxes.first.height / 2) yield 'splits \${word[0]!.replaceAll(',', '')}';
    }
    if (paragraph.textDirection != TextDirection.rtl) return;
    Rect? boxOf(int start, int end) => boxesOf(start, end).firstOrNull;
    for (final match in RegExp(r'(\\d[\\d.,:]*)\\s+([\\u0600-\\u06ff]+)').allMatches(text)) {
      final number = boxOf(match.start, match.start + match[1]!.length);
      final word = boxOf(match.end - match[2]!.length, match.end);
      if (number == null || word == null || (number.center.dy - word.center.dy).abs() > number.height / 2) continue;
      if ((number.left - word.right).abs() > number.height) yield '\${match[1]!.replaceAll(',', '')} is drawn away from \${match[2]}';
    }
  }
  List<String>? add(Element element, String kind, String text, Iterable<String> marks, [String value = '', Offset? point, Element? around]) {
    final box = (around ?? element).findRenderObject();
    final hidden = marks.contains('invisible');
    if (box is! RenderBox || !box.attached || !box.hasSize || box.size.isEmpty && !hidden) return null;
    final shown = shownOf(box);
    bool isSeen(double part, double whole) => part > 0 && part >= math.min(${GLIMPSE}, whole / 2);
    final whole = areaOf(box);
    final seen = hidden || (point == null ? isSeen(shown.width, whole.width) && isSeen(shown.height, whole.height) : shown.contains(point));
    final middle = point ?? (seen && !shown.isEmpty ? shown : areaOf(box)).center;
    final takesTouches = const {${[...TOUCHED].map((kind) => `'${kind}'`).join(', ')}}.contains(kind) || marks.any(const {${[...TAPS].map((mark) => `'${mark}'`).join(', ')}}.contains);
    final (at, barred) = !seen || hidden ? (middle, '') : point == null && takesTouches ? touchOf(box, middle, shown) : (middle, barredAt(box, middle));
    final place = !seen ? 'off' : barred == 'beyond' && !takesTouches ? '' : barred;
    final item = [kind, text, marks.toSet().join(','), '\${at.dx.round()}', '\${at.dy.round()}', place, value];
    items.add(item);
    elements.add(element);
    if (holder != null) holders[item] = holder!;
    return item;
  }
  Object? tried(Object? Function() part) {
    try {
      return part();
    } catch (_) {
      return null;
    }
  }
  int loadsIn(Element element, String kind) {
    final enabled = tried(() => (element.widget as dynamic).enabled);
    final isMark = enabled is bool && RegExp(r'skeleton(?!izer)', caseSensitive: false).hasMatch(element.widget.runtimeType.toString());
    if (kind == 'bones' && enabled == true && !isMark) return ${LOADS};
    var isBlank = enabled != false && !isMark;
    var moves = false;
    void seek(Element child) {
      final dynamic widget = child.widget;
      final name = widget.runtimeType.toString();
      if (name == 'RawGestureDetector' || kind == 'bones' && widget is RawImage && widget.image != null || widget is RichText && widget.text.toPlainText().runes.any((rune) => rune > 0x20 && rune < 0xE000 || rune > 0xF8FF && rune < 0xF0000 && rune != 0xFFFC)) isBlank = false;
      if (!moves && (name.endsWith('Transition') || name.startsWith('Animated'))) {
        final dynamic drive = name.contains('Fade') ? tried(() => widget.opacity) : tried(() => widget.listenable);
        moves = const [AnimationStatus.forward, AnimationStatus.reverse].contains(tried(() => drive.status));
      }
      if (isBlank) onStage(child).forEach(seek);
    }
    seek(element);
    return !isBlank ? 0 : kind == 'bones' || kind == 'sign' && moves ? ${LOADS} : ${MAY_LOAD};
  }
  String nameOf(dynamic one) {
    for (final text in [one, ${read('one', NATIVE_NAMES)}]) {
      if (text is String && text.trim().isNotEmpty) return text;
    }
    return '';
  }
  String? fileIn(dynamic picture) {
    final path = tried(() => picture.image.file.path) ?? tried(() => picture.image.imageProvider.file.path);
    return path is String ? path : null;
  }
  bool framed(RenderObject? target) {
    final decoration = target is RenderDecoratedBox ? target.decoration as dynamic : null;
    final side = tried(() => decoration.border.top) ?? tried(() => decoration.shape.side);
    return side is BorderSide && side.style != BorderStyle.none && side.width > 0 && side.color.a > 0;
  }
  (String, String)? drawnIn(Element element) {
    (String, String)? found;
    void seek(Element child) {
      final dynamic one = child.widget;
      final render = child.renderObject;
      final isImage = const ['Image', 'SvgPicture'].contains('\${one.runtimeType}');
      final path = isImage ? tried(() => one.bytesLoader.assetName) ?? tried(() => one.image.assetName) ?? tried(() => one.image.imageProvider.assetName) ?? fileIn(one) : null;
      if (isImage || render is RenderCustomPaint && (render.painter ?? render.foregroundPainter) != null) {
        found = ('picture', path is String ? path.split('/').last : '');
      } else if (render != null && (solid(render) || framed(render))) {
        found ??= ('box', '');
      }
      if (found?.\$2.isEmpty ?? true) onStage(child).forEach(seek);
    }
    seek(element);
    return found;
  }
  bool isWrapper(Element element, int first) {
    final box = element.findRenderObject();
    if (box is! RenderBox || !box.hasSize) return true;
    return items.skip(first).any((item) => item[0] == 'field') || box.size.width * box.size.height > 0.6 * screen.width * screen.height;
  }
  bool hasTap(Element element) {
    dynamic owner;
    element.visitAncestorElements((parent) {
      owner = parent.widget;
      return false;
    });
    return '\${owner.runtimeType}' != 'GestureDetector' || owner.onTap != null;
  }
  void addTaps(Element element, int first, List<String> marks, List<String>? label) {
    if (items.length > first && isWrapper(element, first)) return;
    if (items.length == first && (label == null || label[0] == 'read aloud')) {
      final drawn = drawnIn(element);
      if (drawn != null) add(element, drawn.\$1, drawn.\$2, marks);
    }
    final own = items.skip(first).where((item) => holders[item] == element);
    final isNamed = own.any((item) => item[0] == 'text');
    final card = '\${++cards}';
    for (final item in own) {
      if (item[0] == 'text' && item.last.isEmpty) item.last = card;
      if (!item[2].split(',').any(const ['button', 'link'].contains)) item[2] = [if (item[2].isNotEmpty) item[2], 'tappable'].join(',');
      if (isNamed && item[0] == 'icon' && item[1].isEmpty) item[0] = 'read aloud';
    }
  }
  void addSlider(Element element, String name, String text, List<String> marks) {
    final dynamic one = element.widget;
    final box = element.findRenderObject();
    if (box is! RenderBox || !box.hasSize) return;
    final area = areaOf(box);
    final side = area.width < 96 ? area.width / 4 : 24;
    final isLeftwards = Directionality.maybeOf(element) == TextDirection.rtl;
    final values = name == 'RangeSlider' ? [one.values.start, one.values.end] : [one.value];
    final ends = isLeftwards ? [area.right - side, area.left + side] : [area.left + side, area.right - side];
    add(element, 'slider', text, [...marks, if (one.onChanged == null) 'disabled'], [...values, one.min, one.max, ...ends].join(' '));
  }
  String wordsIn(Element element) {
    final words = <String>[];
    void seek(Element child) {
      final widget = child.widget;
      if (widget is RichText) words.add(widget.text.toPlainText().trim());
      onStage(child).forEach(seek);
    }
    seek(element);
    return words.join(' ');
  }
  void addWheel(Element element, List<String> marks) {
    final dynamic wheel = element.widget;
    final now = (wheel.offset.pixels / wheel.itemExtent).round();
    final shown = <int, String>{};
    for (final child in onStage(element)) {
      final at = child.slot;
      if (at is int) shown[at] = wordsIn(child);
    }
    final beside = [for (final at in shown.keys.toList()..sort()) if (at != now && (at - now).abs() <= ${NEAREST} && shown[at]!.isNotEmpty) shown[at]!];
    add(element, 'wheel', shown[now] ?? '', marks, beside.join('\\u{1d}'));
  }
  void addDial(Element element, List<String> marks) {
    final dynamic dial = (element.widget as CustomPaint).painter;
    final box = element.renderObject;
    if ('\${dial.runtimeType}' != '_DialPainter' || tried(() => dial.primaryLabels) == null || box is! RenderBox || !box.hasSize) return;
    final area = areaOf(box);
    for (final inner in [false, true]) {
      final ring = [for (final label in dial.primaryLabels) if (label.inner == inner) label];
      final far = math.max(area.shortestSide / 2, 50 + (dial.dotRadius as double)) - (inner ? 56 : 28);
      for (final (index, label) in ring.indexed) {
        add(element, 'text', label.painter.text.toPlainText() as String, marks, '\${++cards}', area.center + Offset.fromDirection(math.pi * (2 * index / ring.length - 0.5), far));
      }
    }
  }
  bool isWheel(ScrollPosition position) => position.runtimeType.toString().contains('FixedExtent');
  bool isPage(ScrollPosition position) => position.runtimeType.toString().contains('PagePosition');
  bool isNested(ScrollPosition position) => position.runtimeType.toString().contains('Nested');
  bool isRow(ScrollPosition position) => position.axis == Axis.horizontal && !isWheel(position) && !isPage(position);
  final tracks = <List<String>, Rect>{};
  void addHandle(Element element, List<String> marks) {
    final dynamic one = element.widget;
    final box = element.findRenderObject();
    if ((one.onHorizontalDragUpdate ?? one.onPanUpdate) == null || one.excludeFromSemantics || box is! RenderBox || !box.hasSize || box.size.longestSide > 100) return;
    if ((one.onTap ?? one.onTapDown ?? one.onTapUp ?? one.onLongPress) != null) return;
    final own = areaOf(box);
    var track = own;
    element.visitAncestorElements((parent) {
      final around = parent.findRenderObject();
      if (around is! RenderBox || !around.hasSize || around.size.height > 120) return false;
      track = areaOf(around);
      return true;
    });
    if (track.width < 2 * own.width) return;
    final outer = holder;
    holder = null;
    final item = add(element, 'slide handle', '', marks, own.center.dx < track.center.dx ? 'right' : 'left');
    holder = outer;
    if (item != null) tracks[item] = track;
  }
  final presses = <List<String>, void Function()>{};
  final natives = <String>[];
  void addNative(Element element, List<String> marks) {
    final render = element.renderObject;
    if (render is RenderBox && render.hasSize) {
      final area = areaOf(render);
      natives.add([area.left, area.top, area.width, area.height].map((side) => side.round()).join(','));
    }
    var up = 0;
    var found = false;
    element.visitAncestorElements((parent) {
      if (parent is RenderObjectElement || parent is ProxyElement) return true;
      final dynamic owner = parent.widget;
      final calls = [${read('owner', NATIVE_CALLS)}].whereType<Function>();
      if (calls.isNotEmpty) {
        final press = calls.first;
        final entries = [${read('owner', NATIVE_ENTRIES)}].whereType<List<Object?>>().firstOrNull ?? const [];
        final names = [for (final entry in entries) nameOf(entry)];
        final chosen = tried(() => owner.currentIndex) ?? tried(() => owner.selectedIndex);
        for (final (index, name) in (names.any((name) => name.isNotEmpty) ? names : [nameOf(owner)]).indexed) {
          if (name.isEmpty) continue;
          final item = add(element, 'native', name, [...marks, if (names.isNotEmpty && chosen == index) 'selected']);
          if (item == null) continue;
          found = true;
          if (press is void Function(int)) presses[item] = () => press(index);
          if (press is void Function()) presses[item] = press;
        }
      }
      return !found && (up += 1) < 8;
    });
    if (!found) add(element, 'native view', '\${tried(() => (element.widget as dynamic).viewType) ?? ''}', marks);
  }
  bool squeezed(Element element) {
    final box = element.findRenderObject();
    return box is RenderBox && box.hasSize && box.size.shortestSide < 1;
  }
  Element? roomAround(Element field) {
    Element? found;
    var up = 0;
    field.visitAncestorElements((parent) {
      if (!squeezed(parent)) found = parent;
      return found == null && (up += 1) < 40;
    });
    return found;
  }
  bool isUpward(RenderObject? render) {
    if (render is RenderViewportBase) return render.axisDirection == AxisDirection.up;
    if (render is! RenderSliverMultiBoxAdaptor || render.geometry == null) return false;
    return render.constraints.axisDirection == AxisDirection.up && render.constraints.growthDirection == GrowthDirection.forward;
  }
  var spoken = SemanticsConfiguration();
  String spokenBy(RenderObject render) {
    if (render is RenderParagraph || render is RenderEditable || render is RenderSemanticsAnnotations) return '';
    if (spoken.hasBeenAnnotated) spoken = SemanticsConfiguration();
    try {
      render.describeSemanticsConfiguration(spoken);
    } catch (_) {
      return '';
    }
    return spoken.hasBeenAnnotated ? spoken.label : '';
  }
  final further = <String>{};
  final fieldNames = <List<String>>{};
  const toggles = ['switch', 'checkbox', 'radio'];
  bool leads(Element child) => child.widget is LayoutId && (child.widget as LayoutId).id.toString().endsWith('Slot.appBar');
  final unread = <String, String>{};
  late void Function(Element, List<String>, List<String>?, List<String>) visit;
  void read(Element element, List<String> marks, List<String>? label, List<String> told) {
    final widget = element.widget;
    final render = element is RenderObjectElement ? element.renderObject : null;
    if (element is StatefulElement && element.state is ScrollableState) {
      final position = (element.state as ScrollableState).position;
      final box = element.findRenderObject();
      if (!isWheel(position) && position.hasContentDimensions && box is RenderBox && box.hasSize && reachable(box, areaOf(box).intersect(screen).center)) {
        final isDown = position.axis == Axis.vertical;
        final (before, after) = position.axisDirection == AxisDirection.up ? ('down', 'up') : ('up', 'down');
        if ((isDown || isRow(position)) && position.pixels < position.maxScrollExtent) further.add(isDown ? after : 'sideways');
        if (isDown && position.pixels > position.minScrollExtent) further.add(before);
      }
    }
    if (render is RenderOpacity && render.opacity == 0 || render is RenderAnimatedOpacity && render.opacity.value == 0) {
      void seek(Element child) {
        final field = child.widget;
        if (field is! EditableText) return onStage(child).forEach(seek);
        final box = child.findRenderObject();
        if (box is! RenderBox || !box.hasSize) return;
        if (field.focusNode.hasFocus || reachable(box, shownOf(box).center)) visit(child, [...marks, 'invisible'], label, told);
      }
      onStage(element).forEach(seek);
      return;
    }
    final name = widget.runtimeType.toString();
    final loader = loads == ${LOADS} ? '' : loaders[widget.runtimeType] ??= loaderIn(name);
    if (loader != '') loads = math.max(loads, loadsIn(element, loader));
    if (name == '_ModalScopeStatus' && const [AnimationStatus.forward, AnimationStatus.reverse].contains(tried(() => (widget as dynamic).route.animation.status))) turns = true;
    if (name == 'ModalBarrier') {
      final box = element.findRenderObject();
      if (box is RenderBox && box.hasSize && shownOf(box).isEmpty) return;
      behind = items.length;
      barrier = box;
      return;
    }
    if (const ['CircularProgressIndicator', 'LinearProgressIndicator', 'RefreshProgressIndicator', 'CupertinoActivityIndicator', 'CupertinoLinearActivityIndicator'].contains(name)) {
      final done = name == 'RefreshProgressIndicator' ? null : tried(() => (widget as dynamic).value) ?? tried(() => (widget as dynamic).progress);
      add(element, done is num ? 'progress bar' : 'progress indicator', '', marks, done is num ? done.isFinite ? '\${(done * 100).round()}%' : '\$done' : '');
      return;
    }
    if (widget is ErrorWidget) {
      add(element, 'error widget', widget.message.split('\\n').first, marks);
      return;
    }
    if (const ['UiKitView', 'AppKitView', 'AndroidView', 'PlatformViewLink'].contains(name)) {
      addNative(element, marks);
      return;
    }
    if (name == 'ListWheelViewport') {
      addWheel(element, marks);
      return;
    }
    if (name == 'CustomPaint') addDial(element, marks);
    List<String>? own;
    if (const ['Slider', 'RangeSlider', 'CupertinoSlider'].contains(name)) {
      if (label != null && label[0].isEmpty) label[0] = 'read aloud';
      addSlider(element, name, label?[1] ?? '', marks);
      return;
    }
    if (widget is Semantics) {
      final facts = widget.properties;
      marks = [
        ...marks,
        if (facts.button == true) 'button',
        if (facts.link == true) 'link',
        if (facts.enabled == false && facts.button != false) 'disabled',
        if (facts.selected == true) 'selected',
        if (facts.expanded == true) 'expanded',
        if (facts.checked == true || facts.toggled == true) 'on',
        if (facts.checked == false || facts.toggled == false) 'off',
      ];
      final text = facts.label ?? facts.tooltip ?? '';
      final kind = facts.image == true ? 'image' : facts.toggled != null ? 'switch' : facts.checked == null ? '' : facts.inMutuallyExclusiveGroup == true ? 'radio' : 'checkbox';
      if (facts.namesRoute == true && text.isNotEmpty) {
        label = null;
      } else if (text.isNotEmpty && !told.contains(text) || toggles.contains(kind)) {
        own = add(element, kind, text, marks);
        label = own ?? label;
        told = [...told, text];
      }
    } else if (name == 'InputDecorator') {
      final decoration = (widget as dynamic).decoration;
      final own = <String>[for (final text in [decoration.labelText, decoration.hintText]) if (text is String) text];
      void seek(Element child, bool inside) {
        inside = inside || identical(child.widget, decoration.label) || identical(child.widget, decoration.hint);
        if (inside && child.widget is RichText) own.add((child.widget as RichText).text.toPlainText());
        child.visitChildren((next) => seek(next, inside));
      }
      element.visitChildren((child) => seek(child, false));
      told = [...own, ...told];
    } else if (name == 'CupertinoTextField') {
      final text = (widget as dynamic).placeholder;
      told = [if (text is String) text, ...told];
    }
    final drawn = render == null ? '' : spokenBy(render);
    if (drawn.isNotEmpty && !told.contains(drawn)) {
      add(element, '', drawn, marks);
      label = null;
      told = [...told, drawn];
    }
    if (widget is EditableText) {
      final text = widget.controller.text;
      final isItsName = label != null && label[1] == told.firstOrNull;
      if (isItsName) fieldNames.add(label);
      if (isItsName || label != null && label[0].isEmpty) label[0] = 'read aloud';
      final around = squeezed(element) ? roomAround(element) : null;
      add(element, 'field', told.isEmpty ? '' : told.first, [
        ...marks,
        if (around != null) '${NO_ROOM}',
        if ((widget.style.fontSize ?? 14) < 2) 'invisible',
        if (widget.readOnly) 'read-only',
        if (widget.obscureText) 'obscured',
        if (widget.focusNode.hasFocus) 'focused',
      ], widget.obscureText ? '\${text.length}' : text, null, around);
      return;
    }
    final file = name == 'Image' ? fileIn(widget) : null;
    if (file != null) add(element, 'picture', file.split('/').last, marks);
    if (widget is RichText) {
      final text = widget.text.toPlainText().replaceAll('\\uFFFC', '').trim();
      final icon = text.isNotEmpty && text.runes.every((rune) => rune >= 0xE000 && rune <= 0xF8FF || rune >= 0xF0000);
      if (icon && label == null) add(element, 'icon', '', marks, '\${text.runes.first.toRadixString(16)} \${widget.text.style?.fontFamily}');
      if (icon && label != null && label[0].isEmpty) label[0] = 'icon';
      final named = label != null && label[1] == text;
      if (!icon && named && label[0] != 'icon' && !fieldNames.contains(label)) {
        label[0] = 'text';
        label[2] = [if (label[2].isNotEmpty) label[2], ...flawsOf(render)].join(',');
      }
      if (!icon && !named && text.isNotEmpty && label != null && label[0].isEmpty) label[0] = 'read aloud';
      if (!icon && text.isNotEmpty && !told.contains(text)) add(element, 'text', text, [...marks, ...flawsOf(render)]);
    }
    final first = items.length;
    final outer = holder;
    if (name == 'GestureDetector') addHandle(element, marks);
    final takesTaps = name == 'RawGestureDetector' && (widget as dynamic).gestures.keys.any((type) => '\$type' == 'TapGestureRecognizer');
    if (takesTaps) holder = element;
    final children = onStage(element, (child, around) {
      final at = (around is RenderBox && around.hasSize ? areaOf(around) : screen).center;
      items.add(['${UNDRAWN}', '', '${FAILED}', '\${at.dx.round()}', '\${at.dy.round()}', '', '']);
      elements.add(child);
    });
    if (name == '_DropdownMenuBody' && children.length > 1) children.length = 1;
    final ordered = isUpward(render) ? children.reversed.toList() : children;
    for (final child in [...ordered.where(leads), ...ordered.where((child) => !leads(child))]) {
      visit(child, marks, label, told);
    }
    if (takesTaps && (hasTap(element) || !items.skip(first).any((item) => item[0] == 'slide handle'))) addTaps(element, first, marks, label);
    if (items.length == first && (name.endsWith('ProgressIndicator') || name.endsWith('ActivityIndicator'))) add(element, 'progress indicator', '', marks);
    holder = outer;
    own?.last = '\${items.length}';
    final isToggle = own != null && toggles.contains(own[0]) && own[1].isEmpty;
    if (widget is! MergeSemantics && !isToggle) return;
    final toggle = isToggle ? items.indexOf(own) : items.indexWhere((item) => toggles.contains(item[0]) && item[1].isEmpty, first);
    final title = items.indexWhere((item) => item[0] == 'text', first);
    if (toggle < 0 || title < 0) return;
    items[toggle][1] = items[title][1];
    items.removeAt(title);
    elements.removeAt(title);
  }
  visit = (element, marks, label, told) {
    final (first, outer) = (items.length, holder);
    try {
      read(element, marks, label, told);
    } catch (error) {
      holder = outer;
      unread['\${element.widget.runtimeType}'] ??= '\$error'.replaceAll('\\n', ' ');
      if (items.length == first) onStage(element).forEach((child) => visit(child, marks, label, told));
    }
  };
  visit(binding.rootElement!, const [], null, const []);
  ready = ready || items.any((item) => item[0] == '${UNDRAWN}');
  var overlay = barrier;
  while (overlay != null && overlay.runtimeType.toString() != '_RenderTheater') overlay = overlay.parent;
  RenderObject? layerOf(RenderObject? part) {
    while (part != null && part.parent != overlay) part = part.parent;
    return part;
  }
  for (var index = 0; overlay != null && index < behind; index += 1) {
    final item = items[index];
    final box = elements[index].findRenderObject();
    if (item[5] == 'off' || item[5] == 'covered') continue;
    final path = touchedAt(Offset(double.parse(item[3]), double.parse(item[4])));
    final own = layerOf(box);
    if (!path.contains(box) && path.any((target) => (layerOf(target) ?? own) != own)) item[5] = 'covered';
  }
  tracks.forEach((item, track) {
    final names = items.where((other) => other[0] == 'text' && track.contains(Offset(double.parse(other[3]), double.parse(other[4]))));
    item[1] = names.firstOrNull?[1] ?? '';
  });
`;

const report = (busy, facts = '') => `
  final scheduler = SchedulerBinding.instance;
  ${busy}
  final head = [busy ? 'busy' : '', '\${view.size.width}', '\${view.size.height}', further.join(' and '), '\$behind', '\${DateTime.now().millisecondsSinceEpoch}'${facts}];
  ${LOOKS}
  final shown = [for (final (index, item) in items.indexed) [...item, '\${identityHashCode(elements[index])}', tried(() => lookOf(item, elements[index])) ?? '']];
  return [head, ...shown].map((parts) => parts.join('\\u{1f}')).join('\\u{1e}');
`;

export const FOCUSED = `
  T? aroundFocus<T extends State>() {
    try {
      final context = primaryFocus?.context;
      final own = context is StatefulElement ? context.state : null;
      return own is T ? own : context?.findAncestorStateOfType<T>();
    } catch (_) {
      return null;
    }
  }
`;

const looking = (code) => `() { if (WidgetsBinding.instance.renderViews.isEmpty) return 'busy'; ${WALK} ${code} }()`;

export const LOOK = looking(report('final busy = !ready || scheduler.transientCallbackCount > 0 || scheduler.hasScheduledFrame;'));

export const EXACT_LOOK = looking(
  report(
    `${FOCUSED}
  final moving = ticks() as List<int>;
  final busy = !ready || moving.isEmpty && scheduler.hasScheduledFrame;
  final typing = aroundFocus<EditableTextState>();
  if (typing != null) moving.remove(tickOf(tickerOf(typing._backingCursorBlinkOpacityController)));
  final loading = PaintingBinding.instance.imageCache.pendingImageCount;`,
    `, '\${view.flutterView.viewInsets.bottom / view.flutterView.devicePixelRatio}', moving.join(' '), timers(undoing(aroundFocus<UndoHistoryState<TextEditingValue>>())).join(' '), asked().join(' '), '\$loading', '\${WidgetsBinding.instance.lifecycleState?.name ?? ''}', '\${view.flutterView.viewPadding.top / view.flutterView.devicePixelRatio}', natives.join(' '), called().join(' '), '\${turns ? 1 : 0}', '\$loads', unread.entries.map((one) => '\${one.key}: \${one.value}').join('\\u{1d}')`,
  ),
);

export const PARTS = {
  ticks: {
    from: 'package:flutter/src/scheduler/binding.dart',
    source: '() => [for (final entry in SchedulerBinding.instance._transientCallbacks.values) entry.callback.hashCode]',
  },
  tickOf: { from: 'package:flutter/src/scheduler/ticker.dart', source: '(Ticker? one) => one?._tick.hashCode' },
  tickerOf: { from: 'package:flutter/src/animation/animation_controller.dart', source: '(AnimationController? one) => one?._ticker' },
  timers: {
    from: 'dart:isolate',
    source: '(Object? own) => [for (final one in _Timer._heap._list.take(_Timer._heap._used)) if (!one._repeating && !identical(one, own)) one._wakeupTime - VMLibraryHooks.timerMillisecondClock()]',
  },
  undoing: { from: 'package:flutter/src/widgets/undo_history.dart', source: '(UndoHistoryState<TextEditingValue>? one) => one?._throttleTimer' },
  asked: {
    from: 'package:flutter/src/services/platform_channel.dart',
    source: `() {
  debugProfilePlatformChannels = true;
  _profilePlatformChannelsIsRunning = true;
  return [
    for (final one in _profilePlatformChannelsStats.values)
      if (!one.channel.startsWith('flutter/'))
        for (var open = 1; open <= one._upCount - one._downCount && open <= 3; open += 1) open == 1 ? one.channel : '\${one.channel}*\$open',
  ];
}`,
  },
  called: {
    from: 'package:flutter/src/services/platform_channel.dart',
    made: { counts: { source: '<String, int>{}' } },
    source: `() {
  final fresh = [for (final one in _profilePlatformChannelsStats.values) if (one._upCount > (counts[one.channel] ?? 0) && !one.channel.startsWith('flutter/')) one];
  for (final one in fresh) counts[one.channel] = one._upCount;
  return [for (final one in fresh) one.channel];
}`,
  },
};

function numbers(text) {
  return text ? text.split(' ').map(Number) : [];
}

export function readScreen(report, iconName = () => '') {
  const [[state, width, height, further, behind = 0, at = 0, keyboard, moving, due, asked, loading = 0, phase, top = 0, natives, called, turns, loads, unread], ...items] = report.split(ITEM).map((item) => item.split(PART));
  return {
    drawn: width !== undefined,
    busy: state === 'busy',
    width: Number(width),
    height: Number(height),
    further,
    behind: Number(behind),
    at: Number(at),
    exact: keyboard !== undefined,
    keyboard: Number(keyboard ?? 0),
    moving: numbers(moving),
    due: numbers(due),
    asked: asked ? asked.split(' ') : [],
    loading: Number(loading),
    phase,
    top: Number(top),
    natives: natives ? natives.split(' ').map((area) => area.split(',').map(Number)) : [],
    called: called ? called.split(' ') : [],
    turns: turns === '1',
    loads: Number(loads ?? 0),
    unread: unread ? unread.split('\u001d') : [],
    items: noted(numbered(withoutTwins(items.map(([kind, text, marks, x, y, place, value, id, look], index) => {
      const isGlyph = kind === 'icon' && !text;
      const isOut = place === 'beyond';
      const known = [...(marks ? marks.split(',') : []), ...(isOut ? [OUT_OF_REACH] : [])];
      const item = { index, kind: kind || 'label', text: isGlyph ? iconName(value) : text, marks: known, x, y, place: isOut ? '' : place, value: isGlyph ? '' : value, ...(isGlyph && { isGlyph }) };
      return Object.defineProperties(item, { id: { value: Number(id) }, isBehind: { value: index < Number(behind) }, look: { value: readLook(look, iconName, item.text) } });
    }), Number(behind)), Number(behind))),
  };
}

function withoutTwins(items, behind) {
  const kept = [];
  const known = new Map();
  for (const item of items) {
    const key = `${item.kind} ${item.text} ${item.index < behind}`;
    const twins = item.text && item.place !== 'off' ? (known.get(key) ?? known.set(key, []).get(key)) : [];
    const twin = twins.find(({ x, y }) => Math.abs(x - item.x) <= SAME_PLACE && Math.abs(y - item.y) <= SAME_PLACE);
    const isBetter = (one, other) => (one.place === '') - (other.place === '') || one.marks.length - other.marks.length;
    if (!twin) [twins, kept].forEach((list) => list.push(item));
    else if (isBetter(item, twin) > 0) [twins, kept].forEach((list) => list.splice(list.indexOf(twin), 1, item));
  }
  return kept;
}

function titleOf(field, items) {
  const shown = items.filter(({ kind, place }) => place === '' && kind !== 'read aloud');
  const { kind, text = '', marks = [] } = shown[shown.indexOf(field) - 1] ?? {};
  const isTitle = kind === 'text' && marks.every((mark) => mark === 'tappable') && text.length <= MAX_TITLE && items.filter((item) => item.text === text).length === 1;
  return isTitle ? text : undefined;
}

function besideOf(toggle, items) {
  const shown = items.filter(({ kind, place }) => place === '' && kind !== 'read aloud');
  const at = shown.indexOf(toggle);
  const isNear = (item) => item?.kind === 'text' && Math.abs(item.y - toggle.y) <= BESIDE;
  let before = at;
  while (isNear(shown[before - 1])) before -= 1;
  const after = isNear(shown[at + 1]) ? shown[at + 1].text : undefined;
  const named = before < at ? shown[before].text : undefined;
  return toggle.kind === 'switch' ? (named ?? after) : (after ?? named);
}

function besideDrawing(drawing, items) {
  const shown = items.filter(({ kind, place }) => place === '' && kind !== 'read aloud');
  const at = shown.indexOf(drawing);
  const before = shown[at - 1];
  if ([before, shown[at + 1]].some((one) => one && isDrawing(one) && Math.abs(one.y - drawing.y) <= SAME_HEIGHT)) return undefined;
  const card = before?.kind === 'text' && before.value ? shown.filter(({ kind, value }) => kind === 'text' && value === before.value) : [];
  const heights = card.map(({ y }) => Number(y));
  const isInCard = card.length > 0 && drawing.y >= Math.min(...heights) - BESIDE && drawing.y <= Math.max(...heights) + BESIDE;
  return isInCard ? card[0].text : besideOf(drawing, items);
}

export function numbered(items, behind) {
  const isCovered = ({ index, place }) => index < behind && place === 'covered';
  const isOver = items.some(isCovered);
  const isUnder = (item) => isCovered(item) || (isOver && item.index < behind && item.place === 'off');
  items.filter(isUnder).forEach((item) => Object.assign(item, { under: true }));
  items.filter(({ kind, under }) => kind === 'field' && !under).forEach((field, order) => Object.assign(field, { order }));
  const sliders = items.filter(({ kind, place }) => kind === 'slider' && place === '');
  if (sliders.length > 1) sliders.forEach((slider, index) => Object.assign(slider, { number: index + 1 }));
  items.filter(({ kind, order }) => kind === 'slider' || order !== undefined).forEach((item) => Object.assign(item, { title: titleOf(item, items) }));
  items.filter(({ kind, text }) => TOGGLES.has(kind) && !text).forEach((item) => Object.assign(item, { beside: besideOf(item, items) }));
  const drawings = items.filter((item) => isDrawing(item) && item.place === '' && item.marks.some((mark) => TAPS.has(mark)));
  const names = drawings.map((drawing) => besideDrawing(drawing, items));
  drawings.forEach((drawing, index) => names[index] && Object.assign(drawing, { beside: names[index] }));
  return items;
}

const letters = (text) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');

function onStage(widgets, texts) {
  const shown = new Set(texts.map(letters));
  const known = new Map();
  const isShown = (text) => {
    if (!known.has(text)) known.set(text, shown.has(letters(text)) || (letters(text).length > 3 && [...shown].some((one) => one.includes(letters(text)))));
    return known.get(text);
  };
  const kept = [];
  const visit = (from, to) => {
    for (let index = from, end; index < to; index = end) {
      end = index + 1;
      while (end < to && widgets[end].depth > widgets[index].depth) end += 1;
      const named = widgets.slice(index, end).flatMap(({ text }) => (text && letters(text) ? [text] : []));
      if (named.filter(isShown).length < named.length / 2) continue;
      kept.push(widgets[index]);
      visit(index + 1, end);
    }
  };
  visit(0, widgets.length);
  return kept.length > 0 ? kept : widgets;
}

export async function screenOf(live, app) {
  const [{ widgets, selected }, { items }] = await Promise.all([live.screen(app), live.repeat(app, LOOK).then(readScreen, () => ({ items: [] }))]);
  return { widgets: items.length > 0 ? onStage(widgets, items.map(({ text }) => text)) : widgets, selected };
}

export function dialOf({ value }) {
  const [, , max, min, ...at] = value.split(' ').map((number) => Math.round(Number(number) * 100) / 100).reverse();
  return { at: at.reverse(), min, max };
}

function sliderValue(item) {
  const { at, min, max } = dialOf(item);
  const name = item.text || item.title || `slider${item.number ? ` #${item.number}` : ''}`;
  return `${at.join(' to ')} of ${min} to ${max}, set by \`drag ${brief(name)} to ${at.length > 1 ? '<value> to <value>' : '<value>'}\``;
}

function wheelValue({ text, value }) {
  const [next = '<value>', ...others] = value.split('\u001d').filter(Boolean).reverse();
  return `${others.length > 0 ? `beside ${[...others.reverse(), next].map(quoted).join(', ')}, ` : ''}set by \`drag ${brief(text)} to ${brief(next)}\``;
}

function slide({ text, value, x, y }) {
  return `moved by \`swipe ${value} ${text || `${x},${y}`}\``;
}

function fieldValue({ marks, value }) {
  const seen = value.replace(UNSEEN, '');
  if (marks.includes('obscured')) return value === '0' ? 'empty' : `${value} hidden characters`;
  return seen === '' ? 'empty' : `has ${quoted(seen)}`;
}

export function brief(text) {
  return text.length > 60 ? `${text.slice(0, 60)}…` : text;
}

export function quoted(text) {
  const line = text.replace(/\s+/g, ' ');
  return `"${line.length > 200 ? `${line.slice(0, 200)}…` : line}"`;
}

export function nameOf({ text, order, title, beside, after }) {
  if (text) return after ? `${quoted(text)} after ${quoted(after)}` : quoted(text);
  if (beside) return `beside ${quoted(beside)}`;
  return title ? `after ${quoted(title)}` : order !== undefined && `#${order + 1}`;
}

export function isUnderKeyboard({ y }, { keyboard, height }) {
  return keyboard > 0 && Number(y) > height - keyboard;
}

function line(item, aside) {
  const { kind, text, marks, x, y } = item;
  const name = [kind === 'text' ? '' : kind, nameOf(item)].filter(Boolean).join(' ');
  const state = marks.filter((mark) => mark !== 'obscured' && !(mark === 'tappable' && TOUCHED.has(kind)));
  const place = aside || text || item.beside || UNPLACED.has(kind) ? '' : `at ${x},${y}`;
  return [[name, place, !aside && item.note].filter(Boolean).join(' '), kind === 'progress bar' && item.value, kind === 'field' && fieldValue(item), kind === 'slider' && sliderValue(item), kind === 'wheel' && wheelValue(item), kind === 'slide handle' && slide(item), ...state].filter(Boolean).join(', ');
}

function isCard(items) {
  const [{ marks, value }] = items;
  return value !== '' && marks.some((mark) => TAPS.has(mark)) && items.every((item) => `${item.marks}` === `${marks}` && item.value === value);
}

const DRAWINGS = { picture: 'pictures', icon: 'icons', box: 'boxes' };

const isDrawing = ({ kind, text, beside }) => kind in DRAWINGS && !text && !beside;

function sharesLine(row, next) {
  const [one, other] = [row.at(-1)[0], next[0]];
  if (isDrawing(one) && isDrawing(other)) return one.kind === other.kind && `${one.marks}` === `${other.marks}` && Math.abs(one.y - other.y) <= SAME_HEIGHT;
  const isPlain = [one, other].every(({ kind, text }) => kind === 'text' || (kind === 'icon' && text));
  if (!isPlain || `${one.marks}` !== `${other.marks}`) return false;
  if ([...row.at(-1), ...next].every(({ text }) => [...text].length <= SHORT)) return true;
  const length = [...row.flat(), ...next].reduce((sum, { text }) => sum + text.length, 0);
  return Math.abs(one.y - other.y) <= SAME_HEIGHT && length <= LONGEST_ROW;
}

function joined(parts, fits) {
  const whole = [];
  for (const part of parts) {
    if (whole.length > 0 && fits(whole.at(-1), part)) whole.at(-1).push(part);
    else whole.push([part]);
  }
  return whole;
}

function inRows(items, isSplit) {
  const cards = joined(items, (card, item) => card[0].kind === 'text' && item.kind === 'text' && isCard([card[0], item]) && !isSplit(card[0], item));
  return joined(cards, (row, card) => sharesLine(row, card) && !isSplit(row[0][0], card[0]));
}

function rowLine(row, aside) {
  const item = row.at(-1).at(-1);
  const last = line(item, aside);
  if (row.length === 1 && row[0].length === 1) return last;
  const named = (one) => [one.kind === 'icon' && 'icon', nameOf(one), !aside && one.note].filter(Boolean).join(' ');
  const state = last.slice(named(item).length);
  if (row.length === 1) return `${row[0].map(named).join(', ')}${state}`;
  const each = /, (?=button|link)/.test(state) ? ', each a ' : ', each ';
  if (isDrawing(item)) return `${row.length} ${DRAWINGS[item.kind]} between ${row[0][0].x},${row[0][0].y} and ${item.x},${item.y}${state.slice(state.indexOf(', ')).replace(/^, /, each)}`;
  const isSame = row.length > 2 && row.every((card) => card.length === 1 && named(card[0]) === named(item));
  if (isSame) return `${named(item)} ${row.length} times${state.replace(/^, /, each)}`;
  return `${row.map((card) => card.map(named).join(' ')).join(', ')}${state.replace(/^, /, each)}`;
}

function atMost(lines, most) {
  return lines.length > most ? [...lines.slice(0, most), `…and ${lines.length - most} more`] : lines;
}

function linesOf(items, aside, isUnder) {
  const lines = [];
  const isSaid = ({ kind, text, marks, place }) => place === '' && kind !== 'read aloud' && (kind !== 'icon' || text || marks.some((mark) => TAPS.has(mark)));
  for (const row of inRows(items.filter(isSaid), (one, next) => isUnder(one) !== isUnder(next))) {
    const text = `${rowLine(row, aside)}${isUnder(row[0][0]) ? ', under the keyboard' : ''}`;
    if (lines.at(-1)?.text === text) lines.at(-1).times += 1;
    else lines.push({ text, times: 1 });
  }
  return lines.map(({ text, times }) => (times > 1 ? `${text}, ${times} times` : text));
}

function sharesHint({ text, order, title }, items) {
  return order !== undefined && Boolean(text && title) && items.filter((other) => other.order !== undefined && other.text === text).length > 1;
}

export function fieldName(field, items) {
  return sharesHint(field, items) ? quoted(field.title) : nameOf(field);
}

export function namedAlone(screen) {
  return { ...screen, items: screen.items.map((item) => ({ ...item, after: sharesHint(item, screen.items) ? item.title : undefined })) };
}

export function screenLines(screen, aside = false) {
  const { items, further, behind, above = [], below = [], unread = [] } = screen;
  const lines = linesOf(items, aside, (item) => !aside && isUnderKeyboard(item, screen));
  const [upper, lower] = [above, below].map((part) => linesOf(part, aside, () => false));
  const covered = items.filter(({ kind, place, text }) => place === 'covered' && text && kind !== 'read aloud');
  const hidden = covered.filter(({ index }) => index >= behind).map(({ text }) => quoted(text)).join(' ');
  return [
    ...(items.length === 0 && !aside ? ['No text and nothing to tap, so only `picture` shows what is there.'] : []),
    ...(upper.length > 0 ? ['Further up:', ...atMost(upper, 2 * MAX_ITEMS), 'In view:'] : []),
    ...atMost(lines, MAX_ITEMS),
    ...(lower.length > 0 ? ['Further down:', ...atMost(lower, 2 * MAX_ITEMS)] : []),
    ...(aside ? faultLines(items.filter(({ place }) => place === 'off')) : []),
    ...(hidden ? [`Hidden behind something else: ${hidden.length > MAX_HIDDEN ? `${hidden.slice(0, MAX_HIDDEN)}…` : hidden}`] : []),
    ...(covered.some(({ index }) => index < behind) ? ['A sheet, dialog or menu is open over the rest.'] : []),
    ...(further ? [`It scrolls further ${further}${/down|up/.test(further) && !screen.below ? ': `read` returns all of it' : ''}.`] : []),
    ...(unread.length > 0 && !aside ? ['Not all of it could be read, so look at it once with `picture`.'] : []),
  ];
}

export function briefLines({ brief = [] }) {
  return brief.length > 0 ? [`Shown for a moment: ${brief.slice(0, MAX_BRIEF).map(quoted).join(', ')}${brief.length > MAX_BRIEF ? ` and ${brief.length - MAX_BRIEF} more` : ''}`] : [];
}

export function faultsIn(items) {
  const faulty = items.filter(({ kind, place, marks }) => kind !== 'read aloud' && place !== 'covered' && marks.some((mark) => FAULT.test(mark)));
  return faulty.map((item) => ({ text: `${line(item, true)}${item.place === 'off' ? ', out of view' : ''}`, x: Number(item.x), y: Number(item.y), isOff: item.place === 'off' }));
}

export function faultLines(items, told = []) {
  const fresh = [...new Set(faultsIn(items).map(({ text }) => text))].filter((text) => !told.includes(text));
  return [...fresh.slice(0, MAX_FAULTS), ...(fresh.length > MAX_FAULTS ? [`…and ${fresh.length - MAX_FAULTS} more like these`] : [])];
}

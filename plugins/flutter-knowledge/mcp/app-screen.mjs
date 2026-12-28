const PART = '\u001f';
const ITEM = '\u001e';
const MAX_ITEMS = 80;
const MAX_HIDDEN = 400;
const MAX_FAULTS = 8;
const MAX_TITLE = 40;
const FAULT = /^cut off$|^splits | is drawn away from /;
const UNSEEN = /^[\u200b-\u200f\u2060\ufeff]+|[\u200b-\u200f\u2060\ufeff]+$/g;
const NATIVE_ENTRIES = ['items', 'destinations', 'labels', 'tabs', 'segments'];
const NATIVE_NAMES = ['label', 'title', 'text', 'buttonLabel'];
const NATIVE_CALLS = ['onTap', 'onDestinationSelected', 'onSelected', 'onValueChanged', 'onChanged', 'onPressed'];
const read = (from, names) => names.map((name) => `tried(() => ${from}.${name})`).join(', ');

export const WALK = `
  final binding = WidgetsBinding.instance;
  final view = binding.renderViews.first;
  final screen = Offset.zero & view.size;
  final items = <List<String>>[];
  final elements = <Element>[];
  var ready = true;
  var behind = 0;
  Iterable<RenderObject> touchedAt(Offset point) {
    final result = HitTestResult();
    try {
      binding.hitTestInView(result, point, view.flutterView.viewId);
    } catch (_) {
      ready = false;
    }
    return result.path.map((entry) => entry.target).whereType<RenderObject>();
  }
  bool reachable(RenderBox box, Offset point) => touchedAt(point).contains(box);
  Rect areaOf(RenderBox box) => MatrixUtils.transformRect(box.getTransformTo(null), Offset.zero & box.size);
  Rect shownOf(RenderBox box) {
    var area = areaOf(box).intersect(screen);
    for (RenderObject child = box; child.parent != null; child = child.parent!) {
      final clip = child.parent!.describeApproximatePaintClip(child);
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
  bool covered(RenderBox box, Offset point) {
    final path = touchedAt(point);
    if (path.contains(box)) return false;
    final own = <RenderObject>{for (RenderObject? part = box; part != null; part = part.parent) part};
    return path.any((target) => !own.contains(target) && solid(target));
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
  List<String>? add(Element element, String kind, String text, Iterable<String> marks, [String value = '']) {
    final box = element.findRenderObject();
    if (box is! RenderBox || !box.attached || !box.hasSize || box.size.isEmpty) return null;
    final shown = shownOf(box);
    final seen = shown.width > 0 && shown.height > 0;
    final at = (seen ? shown : areaOf(box)).center;
    final place = !seen ? 'off' : covered(box, at) ? 'covered' : '';
    final item = [kind, text, marks.toSet().join(','), '\${at.dx.round()}', '\${at.dy.round()}', place, value];
    items.add(item);
    elements.add(element);
    return item;
  }
  Object? tried(Object? Function() part) {
    try {
      return part();
    } catch (_) {
      return null;
    }
  }
  String nameOf(dynamic one) {
    for (final text in [one, ${read('one', NATIVE_NAMES)}]) {
      if (text is String && text.trim().isNotEmpty) return text;
    }
    return '';
  }
  final presses = <List<String>, void Function()>{};
  final natives = <String>[];
  void addNative(Element element, List<String> marks) {
    final render = element.renderObject;
    if (render is RenderBox && render.hasSize) {
      final area = render.localToGlobal(Offset.zero) & render.size;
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
  final further = <String>{};
  final fieldNames = <List<String>>{};
  const toggles = ['switch', 'checkbox', 'radio'];
  bool leads(Element child) => child.widget is LayoutId && (child.widget as LayoutId).id.toString().endsWith('Slot.appBar');
  void visit(Element element, List<String> marks, List<String>? label, List<String> told) {
    final widget = element.widget;
    if (element is StatefulElement && element.state is ScrollableState) {
      final position = (element.state as ScrollableState).position;
      final box = element.findRenderObject();
      if (position.axis == Axis.vertical && position.hasContentDimensions && box is RenderBox && box.hasSize && reachable(box, areaOf(box).intersect(screen).center)) {
        if (position.pixels < position.maxScrollExtent) further.add('down');
        if (position.pixels > position.minScrollExtent) further.add('up');
      }
    }
    final render = element is RenderObjectElement ? element.renderObject : null;
    if (render is RenderOpacity && render.opacity == 0 || render is RenderAnimatedOpacity && render.opacity.value == 0) return;
    final name = widget.runtimeType.toString();
    if (name == 'ModalBarrier') {
      behind = items.length;
      return;
    }
    if (name.endsWith('ProgressIndicator') || name.endsWith('ActivityIndicator')) {
      add(element, 'progress indicator', '', marks);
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
    if (widget is Semantics) {
      final facts = widget.properties;
      marks = [
        ...marks,
        if (facts.button == true) 'button',
        if (facts.link == true) 'link',
        if (facts.enabled == false) 'disabled',
        if (facts.selected == true) 'selected',
        if (facts.expanded == true) 'expanded',
        if (facts.checked == true || facts.toggled == true) 'on',
        if (facts.checked == false || facts.toggled == false) 'off',
      ];
      final text = facts.label ?? facts.tooltip ?? '';
      final kind = facts.image == true ? 'image' : facts.toggled != null ? 'switch' : facts.checked == null ? '' : facts.inMutuallyExclusiveGroup == true ? 'radio' : 'checkbox';
      if (text.isNotEmpty && !told.contains(text) || toggles.contains(kind)) {
        label = add(element, kind, text, marks) ?? label;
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
    if (widget is EditableText) {
      final text = widget.controller.text;
      if (label != null && told.isNotEmpty && label[1] == told.first) {
        label[0] = 'read aloud';
        fieldNames.add(label);
      }
      add(element, 'field', told.isEmpty ? '' : told.first, [
        ...marks,
        if (widget.readOnly) 'read-only',
        if (widget.obscureText) 'obscured',
        if (widget.focusNode.hasFocus) 'focused',
      ], widget.obscureText ? '\${text.length}' : text);
      return;
    }
    if (widget is RichText) {
      final text = widget.text.toPlainText().replaceAll('\\uFFFC', '').trim();
      final icon = text.isNotEmpty && text.runes.every((rune) => rune >= 0xE000 && rune <= 0xF8FF || rune >= 0xF0000);
      if (icon && label == null) add(element, 'icon', '', marks);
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
    final children = <Element>[];
    element.debugVisitOnstageChildren(children.add);
    for (final child in [...children.where(leads), ...children.where((child) => !leads(child))]) {
      visit(child, marks, label, told);
    }
    if (widget is! MergeSemantics) return;
    final toggle = items.indexWhere((item) => toggles.contains(item[0]) && item[1].isEmpty, first);
    final title = items.indexWhere((item) => item[0] == 'text', first);
    if (toggle < 0 || title < 0) return;
    items[toggle][1] = items[title][1];
    items.removeAt(title);
    elements.removeAt(title);
  }
  visit(binding.rootElement!, const [], null, const []);
`;

const report = (busy, facts = '') => `
  final scheduler = SchedulerBinding.instance;
  ${busy}
  final head = [busy ? 'busy' : '', '\${view.size.width}', '\${view.size.height}', further.join(' and '), '\$behind', '\${DateTime.now().millisecondsSinceEpoch}'${facts}];
  final shown = [for (final (index, item) in items.indexed) [...item, '\${identityHashCode(elements[index])}']];
  return [head, ...shown].map((parts) => parts.join('\\u{1f}')).join('\\u{1e}');
`;

const looking = (code) => `() { if (WidgetsBinding.instance.renderViews.isEmpty) return 'busy'; ${WALK} ${code} }()`;

export const LOOK = looking(report('final busy = !ready || scheduler.transientCallbackCount > 0 || scheduler.hasScheduledFrame;'));

export const EXACT_LOOK = looking(
  report(
    `final moving = ticks() as List<int>;
  final busy = !ready || moving.isEmpty && scheduler.hasScheduledFrame;
  final typing = primaryFocus?.context?.findAncestorStateOfType<EditableTextState>();
  if (typing != null) moving.remove(tickOf(tickerOf(typing._backingCursorBlinkOpacityController)));
  final loading = PaintingBinding.instance.imageCache.pendingImageCount;`,
    `, '\${view.flutterView.viewInsets.bottom / view.flutterView.devicePixelRatio}', moving.join(' '), timers(undoing(primaryFocus?.context?.findAncestorStateOfType<UndoHistoryState<TextEditingValue>>())).join(' '), asked().join(' '), '\$loading', '\${WidgetsBinding.instance.lifecycleState?.name}', '\${view.flutterView.viewPadding.top / view.flutterView.devicePixelRatio}', natives.join(' '), '\${calls()}'`,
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
  return [for (final one in _profilePlatformChannelsStats.values) if (one._upCount > one._downCount && !one.channel.startsWith('flutter/')) one.channel];
}`,
  },
  calls: {
    from: 'package:flutter/src/services/platform_channel.dart',
    source: "() => _profilePlatformChannelsStats.values.where((one) => !one.channel.startsWith('flutter/')).fold<int>(0, (sum, one) => sum + one._upCount)",
  },
};

function numbers(text) {
  return text ? text.split(' ').map(Number) : [];
}

export function readScreen(report) {
  const [[state, width, height, further, behind = 0, at = 0, keyboard, moving, due, asked, loading = 0, phase, top = 0, natives, calls = 0], ...items] = report.split(ITEM).map((item) => item.split(PART));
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
    calls: Number(calls),
    items: numbered(items.map(([kind, text, marks, x, y, place, value, id], index) => {
      const item = { index, kind: kind || 'label', text, marks: marks ? marks.split(',') : [], x, y, place, value };
      return Object.defineProperty(item, 'id', { value: Number(id) });
    }), Number(behind)),
  };
}

function titleOf(field, items) {
  const shown = items.filter(({ kind, place }) => place === '' && kind !== 'read aloud');
  const { kind, text = '', marks = [] } = shown[shown.indexOf(field) - 1] ?? {};
  const isTitle = kind === 'text' && marks.length === 0 && text.length <= MAX_TITLE && items.filter((item) => item.text === text).length === 1;
  return isTitle ? text : undefined;
}

function numbered(items, behind) {
  const isCovered = ({ index, place }) => index < behind && place === 'covered';
  const isOver = items.some(isCovered);
  const isUnder = (item) => isCovered(item) || (isOver && item.index < behind && item.place === 'off');
  items.filter(isUnder).forEach((item) => Object.assign(item, { under: true }));
  items.filter(({ kind, under }) => kind === 'field' && !under).forEach((field, order) => Object.assign(field, { order, title: titleOf(field, items) }));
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

function fieldValue({ marks, value }) {
  const seen = value.replace(UNSEEN, '');
  if (marks.includes('obscured')) return value === '0' ? 'empty' : `${value} hidden characters`;
  return seen === '' ? 'empty' : `has ${quoted(seen)}`;
}

export function quoted(text) {
  const line = text.replace(/\s+/g, ' ');
  return `"${line.length > 200 ? `${line.slice(0, 200)}…` : line}"`;
}

export function nameOf({ text, order, title }) {
  if (text) return quoted(text);
  return title ? `after ${quoted(title)}` : order !== undefined && `#${order + 1}`;
}

function line(item, aside) {
  const { kind, text, marks, x, y } = item;
  const name = [kind === 'text' ? '' : kind, nameOf(item)].filter(Boolean).join(' ');
  const state = marks.filter((mark) => mark !== 'obscured');
  const place = aside || text || kind === 'field' ? '' : `at ${x},${y}`;
  return [[name, place].filter(Boolean).join(' '), kind === 'field' && fieldValue(item), ...state].filter(Boolean).join(', ');
}

export function screenLines({ items, further, behind }, aside = false) {
  const lines = [];
  for (const item of items.filter(({ kind, place }) => place === '' && kind !== 'read aloud')) {
    const text = line(item, aside);
    if (lines.at(-1)?.text === text) lines.at(-1).times += 1;
    else lines.push({ text, times: 1 });
  }
  const shown = lines.slice(0, MAX_ITEMS).map(({ text, times }) => (times > 1 ? `${text}, ${times} times` : text));
  const covered = items.filter(({ kind, place, text }) => place === 'covered' && text && kind !== 'read aloud');
  const hidden = covered.filter(({ index }) => index >= behind).map(({ text }) => quoted(text)).join(' ');
  return [
    ...shown,
    ...(lines.length > MAX_ITEMS ? [`…and ${lines.length - MAX_ITEMS} more`] : []),
    ...(aside ? faultLines(items.filter(({ place }) => place === 'off')) : []),
    ...(hidden ? [`Hidden behind something else: ${hidden.length > MAX_HIDDEN ? `${hidden.slice(0, MAX_HIDDEN)}…` : hidden}`] : []),
    ...(covered.some(({ index }) => index < behind) ? ['A sheet, dialog or menu is open over the rest.'] : []),
    ...(further ? [`It scrolls further ${further}.`] : []),
  ];
}

export function faultLines(items, told = []) {
  const faulty = items.filter(({ kind, place, marks }) => kind !== 'read aloud' && place !== 'covered' && marks.some((mark) => FAULT.test(mark)));
  const lines = faulty.map((item) => `${line(item, true)}${item.place === 'off' ? ', out of view' : ''}`);
  const fresh = [...new Set(lines)].filter((text) => !told.includes(text));
  return [...fresh.slice(0, MAX_FAULTS), ...(fresh.length > MAX_FAULTS ? [`…and ${fresh.length - MAX_FAULTS} more like these`] : [])];
}

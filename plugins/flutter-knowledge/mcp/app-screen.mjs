const PART = '\u001f';
const ITEM = '\u001e';
const MAX_ITEMS = 80;
const MAX_HIDDEN = 400;
const MAX_FAULTS = 8;
const FAULT = /^cut off$|^splits | is drawn away from /;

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
  final further = <String>{};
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
      told = [for (final text in [decoration.labelText, decoration.hintText]) if (text is String) text];
      void seek(Element child, bool inside) {
        inside = inside || identical(child.widget, decoration.label) || identical(child.widget, decoration.hint);
        if (inside && child.widget is RichText) told = [...told, (child.widget as RichText).text.toPlainText()];
        child.visitChildren((next) => seek(next, inside));
      }
      element.visitChildren((child) => seek(child, false));
    } else if (name == 'CupertinoTextField') {
      final text = (widget as dynamic).placeholder;
      told = [if (text is String) text];
    }
    if (widget is EditableText) {
      final text = widget.controller.text;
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
      if (!icon && text.isNotEmpty && label != null && label[0].isEmpty) label[0] = 'read aloud';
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

const REPORT = `
  final scheduler = SchedulerBinding.instance;
  final busy = !ready || scheduler.transientCallbackCount > 0 || scheduler.hasScheduledFrame;
  final head = [busy ? 'busy' : '', '\${view.size.width}', '\${view.size.height}', further.join(' and '), '\$behind', '\${DateTime.now().millisecondsSinceEpoch}'];
  return [head, ...items].map((parts) => parts.join('\\u{1f}')).join('\\u{1e}');
`;

export const LOOK = `() { if (SchedulerBinding.instance.schedulerPhase != SchedulerPhase.idle) return 'busy'; ${WALK} ${REPORT} }()`;

export function readScreen(report) {
  const [[state, width, height, further, behind = 0, at = 0], ...items] = report.split(ITEM).map((item) => item.split(PART));
  return {
    drawn: width !== undefined,
    busy: state === 'busy',
    width: Number(width),
    height: Number(height),
    further,
    behind: Number(behind),
    at: Number(at),
    items: items.map(([kind, text, marks, x, y, place, value], index) => ({ index, kind: kind || 'label', text, marks: marks ? marks.split(',') : [], x, y, place, value })),
  };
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
  if (value === '' || value === '0') return 'empty';
  return marks.includes('obscured') ? `${value} hidden characters` : `has ${quoted(value)}`;
}

export function quoted(text) {
  const line = text.replace(/\s+/g, ' ');
  return `"${line.length > 200 ? `${line.slice(0, 200)}…` : line}"`;
}

function line(item, aside) {
  const { kind, text, marks, x, y } = item;
  const name = [kind === 'text' ? '' : kind, text && quoted(text)].filter(Boolean).join(' ');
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

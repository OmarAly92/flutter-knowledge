const PART = '\u001f';
const ITEM = '\u001e';
const MAX_ITEMS = 80;
const MAX_HIDDEN = 400;

export const WALK = `
  final binding = WidgetsBinding.instance;
  final view = binding.renderViews.first;
  final screen = Offset.zero & view.size;
  final items = <List<String>>[];
  final elements = <Element>[];
  var ready = true;
  bool reachable(RenderBox box, Offset point) {
    final result = HitTestResult();
    try {
      binding.hitTestInView(result, point, view.flutterView.viewId);
    } catch (_) {
      ready = false;
    }
    return result.path.any((entry) => entry.target == box);
  }
  Rect areaOf(RenderBox box) => MatrixUtils.transformRect(box.getTransformTo(null), Offset.zero & box.size);
  List<String>? add(Element element, String kind, String text, Iterable<String> marks, [String value = '']) {
    final box = element.findRenderObject();
    if (box is! RenderBox || !box.attached || !box.hasSize || box.size.isEmpty) return null;
    final area = areaOf(box);
    final seen = area.overlaps(screen);
    final at = (seen ? area.intersect(screen) : area).center;
    final place = !seen ? 'off' : reachable(box, at) ? '' : 'covered';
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
    if (name == 'ModalBarrier') return;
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
      if (!icon && text.isNotEmpty && !told.contains(text)) add(element, 'text', text, marks);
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
  final head = [busy ? 'busy' : '', '\${view.size.width}', '\${view.size.height}', further.join(' and ')];
  return [head, ...items].map((parts) => parts.join('\\u{1f}')).join('\\u{1e}');
`;

export const LOOK = `() { if (SchedulerBinding.instance.schedulerPhase != SchedulerPhase.idle) return 'busy'; ${WALK} ${REPORT} }()`;

export function readScreen(report) {
  const [[state, width, height, further], ...items] = report.split(ITEM).map((item) => item.split(PART));
  return {
    drawn: width !== undefined,
    busy: state === 'busy',
    width: Number(width),
    height: Number(height),
    further,
    items: items.map(([kind, text, marks, x, y, place, value], index) => ({ index, kind: kind || 'label', text, marks: marks ? marks.split(',') : [], x, y, place, value })),
  };
}

function fieldValue({ marks, value }) {
  if (value === '' || value === '0') return 'empty';
  return marks.includes('obscured') ? `${value} hidden characters` : `has ${quoted(value)}`;
}

export function quoted(text) {
  const line = text.replace(/\s+/g, ' ');
  return `"${line.length > 200 ? `${line.slice(0, 200)}…` : line}"`;
}

function line(item) {
  const { kind, text, marks, x, y } = item;
  const name = [kind === 'text' ? '' : kind, text && quoted(text)].filter(Boolean).join(' ');
  const state = marks.filter((mark) => mark !== 'obscured');
  const place = text || kind === 'field' ? '' : `at ${x},${y}`;
  return [[name, place].filter(Boolean).join(' '), kind === 'field' && fieldValue(item), ...state].filter(Boolean).join(', ');
}

export function screenLines({ items, further }) {
  const lines = [];
  for (const item of items.filter(({ kind, place }) => place === '' && kind !== 'read aloud')) {
    const text = line(item);
    if (lines.at(-1)?.text === text) lines.at(-1).times += 1;
    else lines.push({ text, times: 1 });
  }
  const shown = lines.slice(0, MAX_ITEMS).map(({ text, times }) => (times > 1 ? `${text}, ${times} times` : text));
  const hidden = items.filter(({ kind, place, text }) => place === 'covered' && text && kind !== 'read aloud').map(({ text }) => quoted(text)).join(' ');
  return [
    ...shown,
    ...(lines.length > MAX_ITEMS ? [`…and ${lines.length - MAX_ITEMS} more`] : []),
    ...(hidden ? [`Covered, clipped or not taking touches: ${hidden.length > MAX_HIDDEN ? `${hidden.slice(0, MAX_HIDDEN)}…` : hidden}`] : []),
    ...(further ? [`It scrolls further ${further}.`] : []),
  ];
}

import { basename } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { AppAlone } from './app-alone.mjs';
import { AppCubits, EMIT } from './app-cubits.mjs';
import { EXPLORE, SENDS_ITSELF } from './app-explore.mjs';
import { AppFace, FACE } from './app-face.mjs';
import { CLOSED_FOR_NOW, followsUp, isFake } from './app-fakes.mjs';
import { AppFit } from './app-fit.mjs';
import { AppFront } from './app-front.mjs';
import { AppMatch } from './app-match.mjs';
import { AppMessages } from './app-messages.mjs';
import { AppPhotos, PHOTO, fileIn } from './app-photos.mjs';
import { bodyOf, typeOf, urlOf } from './app-requests.mjs';
import { AppRest } from './app-rest.mjs';
import { AppRoutes, ROUTE } from './app-routes.mjs';
import { AppScanner, OPENED_AGAIN, SCAN } from './app-scanner.mjs';
import { AppSettings, PICTURE, SETTING } from './app-settings.mjs';
import { FOCUSED, ON_STAGE, OUT_OF_REACH, PROBE, WALK, brief, dialOf, fieldName, isUnderKeyboard, nameOf, quoted } from './app-screen.mjs';
import { dart } from './live-app.mjs';
import { OpenWindow } from './open-window.mjs';
import { launchOf } from './project.mjs';
import { NUMBER, choose, chooseField, chooseTitled, holds, isHandle, isSlider, isWheel, plain, pointOf, severalNote, wordsOf } from './step-target.mjs';
import { BACK_STEP, ENTER_ALONE, ENTER_STEP, HOLD_STEP, NEXT_STEP, SCROLL_STEP, SCROLL_TO_STEP, STATES, SUBMIT_STEP, TAP_STEP, unquoted } from './step-text.mjs';

const TARGET_WAIT = 5000;
const COMES_WITHIN = 1500;
const NEWS_PAUSE = 300;
const GIVE_UP = 700;
const PACE = 60;
const RETRY_WAIT = 10000;
const STUCK_AFTER = 2000;
const TOAST_WAIT = 4000;
const COVERED_FOR = 5000;
const SPLASH_WAIT = 6000;
const BLANK_FOR = 2000;
const TRIES = 4;
const MAX_SCROLLS = 40;
const TAP_SCROLLS = 10;
const MOST_ROWS = 4;
const SIDEWAYS = 4000;
const MOST_PAGES = 10;
const SCROLL_AFTER = 1000;
const HOLD = 700;
const EDGE = 12;
const BETWEEN_TAPS = 80;
const BEFORE_DROP = 120;
const LONG_FRAME = 50;
const LONGEST_TOUCH = 5000;
const MOVES = 8;
const LONGEST_AWAY = 60;
const SPREAD = { in: { x: 16, y: 96 }, out: { x: 64, y: 12 } };
const FORMS = [
  'tap <text>', 'tap <x>,<y>', 'tap <text> 3 times', 'double tap <text>', 'hold <text>', 'enter <field>: <text>', 'submit', 'scroll to <text>', 'scroll down',
  'swipe left <text>', 'drag <text> to <text>', 'drag <slider> to <value>', 'zoom in <text>', 'back', 'photo <file>', 'file <path>', 'face ok',
  'face no', 'location <latitude>, <longitude>', 'open <route|link>', 'push <json>', 'scan <code>', 'scan denied', 'background <seconds>', 'reopen',
  'dark', 'light', 'language <code>', 'save <name>.png',
  'look', 'read', 'fit', 'match <design.png>', 'states <path>: <step>', 'fake <path>: <reply>', 'emit <state>', 'explore',
];
const either = (forms) => forms.map((form) => `\`${form}\``).join(', ').replace(/, (?=`[^`]*`$)/, ' or ');
const SEVERAL_TIMES = /^((?:double[ -]?)?(?:tap|click)\s+(.+?))\s+([1-9]\d?)\s+times$/is;
const FILE = /^(?:(?:choose|pick|select|attach|upload)\s+(?:an?\s+|the\s+)?)?(?:file|document)\s+(\S.*)$/i;
const REFUSES_PLACE = /^(?:deny\s+location|location\s+(?:denied|refused|off))$/i;
const ABOUT_PLACE = /location|موقع/i;
const PLACE_FORM = '`location 30.04, 31.23` for a place that the phone is at, or `location denied`';
const PULL = 'A pull works only on something that scrolls, so a short or empty screen needs `AlwaysScrollableScrollPhysics`.';
const MAX_FIELDS = 8;
const FOLDERS_WAIT = 12000;
const MOST_ANSWERS = 6;
const FORMATS = { date: '2026-03-14', time: '18:30', 'datetime-local': '2026-03-14T18:30', month: '2026-03', week: '2026-W11', number: '42', color: '#3366ff' };

const FIELDS = `
  ${ON_STAGE}
  final fields = <EditableTextState>[];
  void visit(Element element) {
    if (element is StatefulElement && element.state is EditableTextState) fields.add(element.state as EditableTextState);
    onStage(element).forEach(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
`;

const SUBMIT = `() {
  ${FOCUSED}
  final field = aroundFocus<EditableTextState>();
  if (field == null) return 'none';
  final action = field.widget.textInputAction ?? TextInputAction.done;
  Future(() => action).then(field.performAction);
  return '';
}()`;

const BACK = `() {
  ${ON_STAGE}
  var open = false;
  void visit(Element element) {
    if (element is StatefulElement && element.state.runtimeType.toString() == 'NavigatorState') open = open || (element.state as dynamic).canPop() == true;
    onStage(element).forEach(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  if (open) Timer.run(WidgetsBinding.instance.handlePopRoute);
  return open ? '' : 'none';
}()`;

const ROUTES = `() {
  ${ON_STAGE}
  final routes = <int>[];
  void visit(Element element) {
    if (element is StatefulElement && element.state.runtimeType.toString() == 'NavigatorState') {
      (element.state as dynamic).popUntil((Object? route) {
        routes.add(identityHashCode(route));
        return true;
      });
    }
    onStage(element).forEach(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  return routes.join(',');
}()`;

const NAVIGATOR = 'package:flutter/src/widgets/navigator.dart';
const STACKS = `() {
  ${ON_STAGE}
  final stacks = <String>[];
  void visit(Element element) {
    if (element is StatefulElement && element.state is NavigatorState) {
      final entries = (element.state as NavigatorState)._history.where((entry) => entry.isPresent);
      stacks.add(entries.map((entry) => identityHashCode(entry.route)).join(','));
    }
    onStage(element).forEach(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  return stacks.join(' ');
}()`;

const clearing = (kept, isLook = false) => `() {
  final kept = <String>{${kept.map(dart).join(', ')}};
  final messengers = <dynamic>[];
  var shown = false;
  var wanted = false;
  void visit(Element element, bool inside) {
    final bar = element.widget.runtimeType.toString() == 'SnackBar';
    final widget = element.widget;
    shown = shown || bar;
    if ((inside || bar) && widget is RichText) wanted = wanted || kept.contains(widget.text.toPlainText().trim());
    if (element is StatefulElement && element.state.runtimeType.toString() == 'ScaffoldMessengerState') messengers.add(element.state);
    element.visitChildren((child) => visit(child, inside || bar));
  }
  visit(WidgetsBinding.instance.rootElement!, false);
  if (wanted) return 'none';
  ${isLook ? '' : 'for (final messenger in messengers) Timer.run(messenger.clearSnackBars);'}
  return shown ? '' : 'none';
}()`;

const CLEAR = clearing([]);
const MESSAGE = clearing([], true);

const SAVED_LANGUAGE = {
  from: 'package:easy_localization/src/easy_localization_controller.dart',
  source: `() {
  final done = <String>[];
  EasyLocalizationController.initEasyLocation().then((_) => done.add(''), onError: (_) => done.add(''));
  return done;
}`,
};

const REOPEN = `() {
  final binding = WidgetsBinding.instance;
  final view = (binding.rootElement!.widget as RootWidget).child;
  if (view is! View) return 'none';
  final app = view.child;
  void show(Widget widget) {
    binding.attachRootWidget(binding.wrapWithDefaultView(widget));
    binding.scheduleFrame();
  }
  Timer.run(() {
    show(const SizedBox());
    binding.addPostFrameCallback((_) => show(app));
  });
  return '';
}()`;

const CLOSED = `() {
  final names = <String>{};
  bool isClosed(dynamic owner) {
    if (owner is ChangeNotifier) {
      try {
        return !ChangeNotifier.debugAssertNotDisposed(owner);
      } catch (_) {
        return true;
      }
    }
    try {
      return owner.isClosed == true;
    } catch (_) {
      return false;
    }
  }
  void seek(Element element) {
    final dynamic scope = element;
    final isProvider = element.runtimeType.toString().startsWith('_InheritedProviderScopeElement');
    if (isProvider && scope.hasValue == true) {
      try {
        final Object owner = scope.value;
        if (isClosed(owner)) names.add(owner.runtimeType.toString());
      } catch (error) {
        final name = RegExp(r'\\bA (\\S+) was used after being disposed').firstMatch('$error')?.group(1);
        if (name != null) names.add(name);
      }
    }
    element.visitChildren(seek);
  }
  WidgetsBinding.instance.rootElement!.visitChildren(seek);
  return names.join(', ');
}()`;

const FASTER = `() {
  final own = timeDilation < 1 ? 1.0 : timeDilation;
  void stop() => timeDilation = own;
  final limit = Timer(const Duration(minutes: 5), stop);
  Timer.run(() => timeDilation = 0.2);
  return () {
    limit.cancel();
    Timer.run(stop);
  };
}()`;

const FLAVOR = `'$appFlavor'`;

const REPEATED = new Set([BACK, ROUTES, CLEAR]);
const STUCK = new Set(['none', 'end']);

const phase = (state) => `() {
  final binding = ServicesBinding.instance;
  final first = binding.lifecycleState == null ? const ['resumed'] : const <String>[];
  Timer.run(() {
    for (final name in [...first, '${state}']) binding.channelBuffers.push('flutter/lifecycle', const StringCodec().encodeMessage('AppLifecycleState.\$name'), (_) {});
  });
  return '';
}()`;

const offset = ({ x, y }) => `Offset(${x}, ${y})`;
const asDouble = (number) => (Number.isInteger(number) ? `${number}.0` : `${number}`);
const placeOf = ({ id, text }) => `place(${id}, ${dart(text)})`;

const SENDING = { source: '<int>[]' };
const SENT = "'${sending.length}'";

const touch = (events, { facts = '' } = {}) => ({
  made: { sending: SENDING },
  source: `(dynamic Function() place, [Offset by = Offset.zero, int held = ${HOLD}]) {
  final Offset? seen = place();
  if (seen == null) return 'gone';
  ${FINGER}
  ${facts}
  touches((at) async {
    ${events}
  }, () => place() ?? seen);
  return '';
}`,
});

const FINGER = `final binding = WidgetsBinding.instance;
  final window = binding.renderViews.first.flutterView.viewId;
  final finger = DateTime.now().microsecondsSinceEpoch;
  Future<void> rest(int milliseconds) => Future<void>.delayed(Duration(milliseconds: milliseconds));
  Future<void> frame() => Future.any([binding.endOfFrame, rest(${LONG_FRAME})]);
  void send(List<PointerEvent> events) => Stream<PointerEvent>.fromIterable(events).listen(binding.handlePointerEvent);
  Duration after(int step) => Duration(milliseconds: 16 * step);
  PointerEvent down(Offset at, [int other = 0]) => PointerDownEvent(viewId: window, pointer: finger + other, position: at);
  PointerEvent move(Offset at, Offset by, int step, [int other = 0]) => PointerMoveEvent(viewId: window, pointer: finger + other, position: at, delta: by, timeStamp: after(step));
  PointerEvent up(Offset at, [int step = 0, int other = 0]) => PointerUpEvent(viewId: window, pointer: finger + other, position: at, timeStamp: after(step));
  void touches(Future<void> Function(Offset at) act, Offset Function() start) {
    sending.add(finger);
    Timer.run(() => act(start()).whenComplete(() => sending.remove(finger)));
  }`;
const PATHS = `final first = by * (by.distance > 240 ? 20 / by.distance : 1 / ${MOVES});
  final paths = [for (var step = 0; step < ${MOVES}; step++) first + (by - first) * (step / ${MOVES - 1})];
  Offset stepOf(int index) => index == 0 ? first : paths[index] - paths[index - 1];`;
const WAITS = `${PROBE}
  final creator = probe(seen, window).path.map((entry) => entry.target).whereType<RenderObject>().firstOrNull?.debugCreator;
  bool? waits;
  var isHeld = false;
  if (creator is DebugCreator) {
    creator.element.visitAncestorElements((parent) {
      final dynamic widget = parent.widget;
      final name = '\${widget.runtimeType}';
      final touches = name == 'RawGestureDetector' ? widget.gestures.keys.join(' ') as String : '';
      isHeld = isHeld || touches.contains('LongPress');
      if (name.startsWith('LongPressDraggable') || name.startsWith('ReorderableDelayed') || touches.contains('Delayed')) waits = true;
      if (waits == null && (name.startsWith('Draggable<') || name.startsWith('ReorderableDragStart') || RegExp('Pan|Drag|Scale').hasMatch(touches))) waits = false;
      return waits == null;
    });
  }`;
const SIDES = `const sides = [Offset(-0.7, -0.7), Offset(0.7, 0.7)];
  double wide(int step) => by.dx + (by.dy - by.dx) * step / ${MOVES};`;

const TOUCHES = {
  tap: touch('send([down(at), up(at)]);'),
  twice: touch(`send([down(at), up(at)]);
    await rest(${BETWEEN_TAPS});
    send([down(at, 1), up(at, 0, 1)]);`),
  hold: touch(`send([down(at)]);
    await rest(held);
    send([up(at)]);`),
  drag: touch(
    `send([down(at)]);
    for (final (index, path) in paths.indexed) {
      await frame();
      send([move(at + path, stepOf(index), index + 1), if (index == ${MOVES - 1}) up(at + by, ${MOVES} + 1)]);
    }`,
    { facts: PATHS },
  ),
  carry: touch(
    `send([down(at)]);
    if (waits ?? isHeld) await rest(${HOLD});
    for (final (index, path) in paths.indexed) {
      await frame();
      send([move(at + path, stepOf(index), index + 1)]);
    }
    await rest(${BEFORE_DROP});
    send([move(at + by, Offset.zero, ${4 * MOVES}), up(at + by, ${4 * MOVES} + 1)]);`,
    { facts: `${PATHS}\n  ${WAITS}` },
  ),
  pinch: touch(
    `send([for (final (index, side) in sides.indexed) down(at + side * wide(0), index)]);
    for (var step = 1; step <= ${MOVES}; step++) {
      await frame();
      send([for (final (index, side) in sides.indexed) move(at + side * wide(step), side * (wide(step) - wide(step - 1)), step, index)]);
    }
    send([for (final (index, side) in sides.indexed) up(at + side * wide(${MOVES}), ${2 * MOVES}, index)]);`,
    { facts: SIDES },
  ),
};

const FIND = `
  ${WALK}
  final all = [for (final (index, element) in elements.indexed) (index, items[index], identityHashCode(element))];
  final own = all.where((one) => one.$3 == id);
  final named = all.where((one) => text.isNotEmpty && one.$2[1] == text && one.$2[5].isEmpty);
  final (index, item, _) = own.where((one) => one.$2[1] == text).firstOrNull ?? own.firstOrNull ?? (named.length == 1 ? named.first : (-1, const <String>[], 0));
`;

const PLACE = {
  source: `(int id, String text) {
  ${FIND}
  return index < 0 || item[5].isNotEmpty ? null : Offset(double.parse(item[3]), double.parse(item[4]));
}`,
};

const NATIVE = {
  source: `(int id, String text) {
  ${FIND}
  if (index < 0) return 'gone';
  final press = item[1] == text ? presses[item] : null;
  if (press == null) return 'none';
  Timer.run(press);
  return '';
}`,
};

const IN_A_LIST = {
  source: `(int id, String text) {
  ${FIND}
  bool goesOn(ScrollPosition position) => position.hasContentDimensions && position.maxScrollExtent > position.minScrollExtent && !'\${position.runtimeType}'.contains('Page');
  var area = index < 0 ? null : Scrollable.maybeOf(elements[index]);
  while (area != null && !goesOn(area.position)) area = Scrollable.maybeOf(area.context);
  return index >= 0 && area == null ? 'alone' : '';
}`,
};

const REVEAL = {
  source: `(int id, String text, bool isCovered) {
  ${FIND}
  if (index < 0) return 'gone';
  var target = elements[index].findRenderObject()!;
  var within = target;
  var spot = areaOf(target as RenderBox);
  var hasMoved = false;
  for (var area = Scrollable.maybeOf(elements[index]); area != null; area = Scrollable.maybeOf(area.context)) {
    final position = area.position;
    final kind = '\${position.runtimeType}';
    final isNested = kind.contains('Nested');
    final viewport = RenderAbstractViewport.maybeOf(within);
    within = area.context.findRenderObject()!;
    if (viewport == null || !position.hasContentDimensions || position.maxScrollExtent <= position.minScrollExtent) continue;
    final [first, middle, last] = [for (final at in const [0.0, 0.5, 1.0]) viewport.getOffsetToReveal(target, at).offset];
    target = within;
    final isAcross = position.axis == Axis.horizontal;
    final seen = shownOf(within as RenderBox);
    final isSeen = seen.isEmpty
        ? last - 1 <= position.pixels && position.pixels <= first + 1
        : isAcross ? seen.left - 1 <= spot.left && spot.right <= seen.right + 1 : seen.top - 1 <= spot.top && spot.bottom <= seen.bottom + 1;
    if (isNested && hasMoved || !isCovered && isSeen) continue;
    hasMoved = hasMoved || isNested;
    final page = kind.contains('PagePosition') ? position.viewportDimension * (position as dynamic).viewportFraction as double : 0.0;
    final goal = (page > 0 ? (middle / page).round() * page : middle).clamp(position.minScrollExtent, position.maxScrollExtent).toDouble();
    final way = axisDirectionIsReversed(position.axisDirection) ? goal - position.pixels : position.pixels - goal;
    spot = spot.shift(isAcross ? Offset(way, 0) : Offset(0, way));
    Timer.run(() => position.jumpTo(goal));
  }
  return '';
}`,
};

const SLIDE = {
  made: { sending: SENDING },
  source: `(int id, String text, int end, double goal) {
  ${FIND}
  if (index < 0) return 'gone';
  final slider = elements[index];
  final dynamic one = slider.widget;
  var span = 0.0;
  double now() {
    final dynamic one = slider.widget;
    return one.runtimeType.toString() == 'RangeSlider' ? (end == 0 ? one.values.start : one.values.end) : one.value;
  }
  ${FINGER.replace('final binding = WidgetsBinding.instance;\n', '')}
  touches((at) async {
    var step = 0;
    var place = at;
    Future<void> pull(double way) async {
      place += Offset(way, 0);
      send([move(place, Offset(way, 0), step += 1)]);
      await frame();
      await frame();
    }
    send([down(at)]);
    await frame();
    var rest = goal - now();
    for (var left = ${TRIES}; left > 0 && (rest * span).abs() > 0.1; left--) {
      final before = now();
      final way = rest * span;
      await pull(way);
      final other = goal - now();
      if (left < ${TRIES} && other.abs() >= rest.abs()) await pull(-way);
      if (left < ${TRIES} && other.abs() >= rest.abs() || now() == before) break;
      rest = other;
    }
    send([up(place, step + 10)]);
  }, () {
    addSlider(slider, slider.widget.runtimeType.toString(), '', const []);
    final [..., _, y, _, dial, _] = [...items.last, ''];
    final [..., first, last] = dial.split(' ').map(double.parse).toList();
    span = (last - first) / (one.max - one.min);
    return Offset(first + (now() - one.min) * span, double.parse(y));
  });
  return '';
}`,
};

const TURN = {
  source: `(int id, String text, String wanted) {
  ${FIND}
  if (index < 0) return 'gone';
  final dynamic wheel = elements[index].widget;
  final ScrollPosition position = wheel.offset;
  String wordsOf(Object? one) {
    if (one is Text) return one.data ?? one.textSpan!.toPlainText();
    if (one is RichText) return one.text.toPlainText();
    if (one is StatelessWidget) return wordsOf(tried(() => (one as dynamic).build(elements[index])));
    final dynamic holder = one;
    final parts = tried(() => holder.children) ?? [tried(() => holder.child)];
    return one is Widget ? [for (final part in parts as Iterable) if (part != null) wordsOf(part)].join(' ') : '';
  }
  final shown = <Object?, String>{};
  for (final child in onStage(elements[index])) shown[child.slot] = wordsIn(child);
  bool isIt(int at) => (shown[at] ?? wordsOf(tried(() => wheel.childDelegate.build(elements[index], at)))).toLowerCase().replaceAll(RegExp(r'\\s+'), ' ').trim() == wanted;
  final now = (position.pixels / wheel.itemExtent).round();
  final most = wheel.childDelegate.estimatedChildCount ?? 1000;
  for (var far = 0; far <= most; far++) {
    for (final at in {now + far, now - far}) {
      if (!isIt(at)) continue;
      Timer.run(() => position.jumpTo(at * (wheel.itemExtent as double)));
      return '';
    }
  }
  return 'none';
}`,
};

const WORD = {
  source: `(int id, String text, String word) {
  ${FIND}
  final paragraph = index < 0 || item[5].isNotEmpty ? null : elements[index].findRenderObject();
  if (paragraph is! RenderParagraph) return null;
  final start = paragraph.text.toPlainText().toLowerCase().indexOf(word);
  if (start < 0) return null;
  final boxes = paragraph.getBoxesForSelection(TextSelection(baseOffset: start, extentOffset: start + word.length));
  return boxes.isEmpty ? null : paragraph.localToGlobal(boxes.first.toRect().center);
}`,
};

const ENTER = {
  source: `(int id, String text) {
  ${FIELDS}
  final field = fields.where((one) => identityHashCode(one.context) == id).firstOrNull;
  if (field == null) return 'gone';
  BuildContext? inside;
  void seek(Element element) {
    if (inside == null && element.widget is Actions) element.visitChildren((child) => inside = child);
    if (inside == null) element.visitChildren(seek);
  }
  (field.context as Element).visitChildren(seek);
  final old = field.textEditingValue.text;
  final change = ReplaceTextIntent(
    TextEditingValue(text: old, selection: TextSelection.collapsed(offset: old.length)),
    text,
    TextRange(start: 0, end: old.length),
    SelectionChangedCause.keyboard,
  );
  Timer.run(field.requestKeyboard);
  Future(() => change).then(Actions.find<ReplaceTextIntent>(inside!).invoke);
  return '';
}`,
};

const SCROLL = {
  source: `(AxisDirection direction, [double? to]) {
  ${WALK}
  final horizontal = axisDirectionToAxis(direction) == Axis.horizontal;
  final nested = <ScrollPosition>[];
  ScrollableState? best;
  var size = 0.0;
  void seek(Element element) {
    if (element.widget is EditableText) return;
    if (element is StatefulElement && element.state is ScrollableState) {
      final state = element.state as ScrollableState;
      final position = state.position;
      final box = element.findRenderObject();
      if ((position.axis == Axis.horizontal) == horizontal && !isWheel(position) && box is RenderBox && box.hasSize && position.hasContentDimensions) {
        final area = areaOf(box).intersect(screen);
        if (isNested(position)) nested.add(position);
        if (position.maxScrollExtent > position.minScrollExtent && area.width > 0 && area.height > 0 && area.width * area.height > size && reachable(box, area.center)) {
          best = state;
          size = area.width * area.height;
        }
      }
    }
    onStage(element).forEach(seek);
  }
  seek(binding.rootElement!);
  final position = best?.position;
  if (position == null) return 'none';
  final parts = nested.contains(position) ? nested : [position];
  double all(double Function(ScrollPosition) of) => parts.map(of).reduce((sum, part) => sum + part);
  final now = all((part) => part.pixels);
  final shown = math.max(parts.map((part) => part.viewportDimension).reduce(math.min), position.viewportDimension / 2);
  final step = shown * (isPage(position) ? 1.0 : 0.8) * (best!.axisDirection == direction ? 1 : -1);
  final target = to ?? (now + step).clamp(all((part) => part.minScrollExtent), all((part) => part.maxScrollExtent)).toDouble();
  if ((target - now).abs() < 0.01) return 'end';
  Timer.run(() => parts.length > 1 ? position.pointerScroll(target - now) : position.jumpTo(target));
  return '\$now';
}`,
};

const ALONG = {
  source: `(int row, [double? to]) {
  ${WALK}
  final rows = <ScrollPosition>[];
  ScrollPosition? largest;
  var size = 0.0;
  void seek(Element element) {
    if (element.widget is EditableText) return;
    if (element is StatefulElement && element.state is ScrollableState) {
      final position = (element.state as ScrollableState).position;
      final box = element.findRenderObject();
      final scrolls = !isWheel(position) && !isPage(position) && !isNested(position) && position.hasContentDimensions && position.maxScrollExtent > position.minScrollExtent;
      final area = scrolls && box is RenderBox && box.hasSize ? areaOf(box).intersect(screen) : Rect.zero;
      if (area.width > 0 && area.height > 0 && reachable(box as RenderBox, area.center)) {
        rows.add(position);
        if (position.axis == Axis.vertical && area.width * area.height > size) {
          largest = position;
          size = area.width * area.height;
        }
      }
    }
    onStage(element).forEach(seek);
  }
  seek(binding.rootElement!);
  rows.remove(largest);
  if (row >= rows.length) return 'none';
  final position = rows[row];
  final target = to ?? math.min(position.pixels + position.viewportDimension * 0.8, position.maxScrollExtent);
  if (target == position.pixels) return 'end';
  Future(() => target).then(position.jumpTo);
  return '\${position.pixels}';
}`,
};

export const AT_START = 'At the start';
export const LOOKS = /^(?:look|read)$/i;
const READS = /^read$/i;
const FITS = /^fit(?:\s+([1-3](?:\.\d+)?)x?)?$/i;
const isStates = (step) => /^states\b/i.test(step);
const LOADS_IT = /^(?:tap|open|reopen|swipe\s+down)\b/i;
const HAS_A_LIST = /\[\s*[^\]\s]/;
const MOST_READ = 5;
const isMatch = (step) => /^match\b/i.test(step);
const isAlone = (step) => isStates(step) || isMatch(step) || FITS.test(step) || EXPLORE.test(step);

function inParts(steps) {
  const parts = [[]];
  for (const step of steps) {
    const part = parts.at(-1);
    const ended = isAlone(step) || part.some((taken) => isAlone(taken) || LOOKS.test(taken)) || followsUp(step, part);
    if (part.length > 0 && ended) parts.push([step]);
    else part.push(step);
  }
  return parts;
}

function titleOf(part, first) {
  const taken = part.filter((step) => !LOOKS.test(step)).map((step) => `\`${brief(step)}\``);
  if (taken.length > 0) return `After ${taken.join(', ')}`;
  return first ? AT_START : 'Now';
}

const PRODUCTION = /(?:(?<![A-Za-z])(?:prod|PROD)|Prod)(?!uct(?!ion))/;
const AMOUNT = /-?\d+(?:[.,]\d+)?\s*%?/g;

function hasOpenedOne(before, after) {
  const [stacks, now] = [before, after].map((all) => all.split(' '));
  const grown = now.find((stack, index) => stack !== stacks[index]);
  return stacks.some((stack) => stack && grown?.startsWith(`${stack},`) && !grown.slice(stack.length + 1).includes(','));
}

const isJson = ({ response }) => response?.statusCode === 200 && typeOf(response.headers).includes('json');

function isIdle({ exact, holds, expects, due }, rest) {
  return exact && !holds && !expects && !due.some((wait) => wait < rest);
}

function nothingComes(screen, rest) {
  return isIdle(screen, rest) && !screen.items.some(({ kind }) => kind === 'progress indicator');
}

function placeIn(text) {
  const [latitude, longitude] = text.split(/\s*,\s*|\s+/).map(Number);
  return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 && { latitude, longitude };
}

function chosenOf({ items }) {
  const alone = ({ text }) => text && items.filter((other) => other.text === text).length === 1;
  return items.filter((item) => item.marks.includes('selected') && alone(item)).map(({ text }) => text);
}


export class AppSteps {
  #live;
  #app;
  #requests;
  #fakes;
  #root;
  #restart;
  #isCancelled;
  #rest;
  #front;
  #photos;
  #face;
  #messages;
  #cubits;
  #routes;
  #scanner;
  #settings;
  #screen;
  #steps = [];
  #faster;
  #count = 0;
  #isResized = false;
  #unsent;
  #window;
  #file;
  #taken = [];
  triesAlone = false;
  hasLostPages = false;
  notes = [];
  film;
  #forms = [
    [/^wait\b/i, () => undefined],
    [TAP_STEP, ([step, twice, name]) => this.#touch(this.#nameIn(name), step, twice ? 'twice' : 'tap')],
    [HOLD_STEP, ([step, name, seconds]) => this.#touch(this.#nameIn(name), step, 'hold', seconds && seconds * 1000)],
    [ENTER_STEP, ([, field, text = '']) => this.#enter(field, text)],
    [ENTER_ALONE, ([, text]) => this.#enterAlone(text)],
    [SCROLL_TO_STEP, ([, target]) => this.#scrollTo(target)],
    [SCROLL_STEP, ([, way]) => this.#scroll(way.toLowerCase())],
    [/^swipe\s+(up|down|left|right)(?:\s+(.+))?$/is, ([, side, start], screen, grips) => this.#swipe(side.toLowerCase(), start && this.#nameIn(start), screen, grips)],
    [/^drag\s+(.+\s+to\s+.+)$/is, ([, way]) => this.#drag(way.split(/\s+to\s+/i))],
    [/^(?:zoom|pinch)\s+(in|out)(?:\s+(.+))?$/is, ([, way, name], screen) => this.#zoom(way.toLowerCase(), name && this.#nameIn(name), screen)],
    [PHOTO, ([step]) => this.#answerWith(this.#photos, step)],
    [FACE, ([step]) => this.#answerWith(this.#face, step)],
    [FILE, ([, name]) => this.#faked(() => this.#placeFile(name))],
    [/^open\s+(\/\S*|[a-z][\w.+-]*:\S+)$/i, ([, link]) => this.#messages.open(link)],
    [/^(open\s+)?push\s+(\{.*)$/is, ([, isOpened, message]) => this.#faked(() => this.#messages.push(message, isOpened))],
    [ROUTE, ([, name, argument]) => this.#open(name, argument)],
    [EMIT, ([, name, state, fields]) => this.#emit(name, state, fields)],
    [SCAN, ([step]) => this.#scan(step)],
    [/^(?:(allow|deny)\s+)?location(?:\s+(.+))?$/i, ([, how, place]) => this.#faked(() => this.#locate(how, place))],
    [SUBMIT_STEP, () => this.#submit()],
    [BACK_STEP, () => this.#back()],
    [SETTING, ([step]) => this.#faked(() => this.#settings.set(step))],
    [PICTURE, ([step]) => this.#keepPicture(step)],
    [/^background(?:\s+(\d+(?:\.\d+)?)\s*s?(?:econds?)?)?$/i, ([, seconds]) => this.#leave(Number(seconds ?? 0))],
    [/^(?:run|fresh)\b/i, () => this.#refuse('it starts the app, so it has to be the first step.')],
    [/^reopen$/i, () => this.#reopen()],
  ];

  constructor(live, app, requests, fakes, root, restart, isCancelled = () => false) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    this.#fakes = fakes;
    this.#root = root;
    this.#restart = restart;
    this.#isCancelled = isCancelled;
    this.#follow();
    this.#photos = new AppPhotos(live, app, root);
    this.#face = new AppFace(live, app);
    this.#messages = new AppMessages(live, app, this.notes);
    this.#cubits = new AppCubits(live, app);
    this.#routes = new AppRoutes(live, app, root);
    this.#scanner = new AppScanner(live, app, this.#messages);
    this.#settings = new AppSettings(live, app, root);
  }

  get #held() {
    return [this.#photos, this.#face, this.#scanner];
  }

  #follow() {
    this.#rest = new AppRest(this.#live, this.#app, this.#requests);
    this.#front = new AppFront(this.#live, this.#app, this.#rest, this.notes);
  }

  async start(hurry) {
    await this.#live.letGo(this.#app);
    if (this.#app.known?.cutOff) {
      await this.#startAnew().catch(({ message }) => this.#refuse(`\`explore\` left the app cut off from its server, and it can't start anew: ${message}`));
      this.notes.push('`explore` had left the app cut off from its server, so this started it anew first.');
    }
    const seen = await this.#rest.look();
    await this.#front.start(seen);
    if (hurry) this.#faster = (await this.#live.run(this.#app, FASTER)).id;
    this.#screen = await this.#rest.calm();
    return { ...this.#screen, at: seen.at || this.#screen.at };
  }

  async waitForNews(isNews, wait) {
    for (const start = Date.now(); !isNews(this.#screen) && Date.now() - start < wait; await sleep(NEWS_PAUSE)) this.#screen = await this.#rest.calm();
    return this.#screen;
  }

  lost(errors) {
    return this.#routes.lost(errors);
  }

  async stop() {
    const state = this.#faster;
    this.#faster = undefined;
    if (state) await this.#live.evaluate(this.#app, `() { state(); return ''; }()`, { scope: { state } }).catch(() => {});
    await this.#settings.stop();
    for (const calls of this.#held) await calls.stop();
    await this.#front.stop();
  }

  async *run(steps) {
    this.#steps = steps;
    const isNoted = this.triesAlone && !this.film && this.#has('dio') && !steps.some((one) => isFake(one) || isStates(one));
    const window = await this.#front.before(this.#screen);
    this.#screen = this.#front.screen;
    if (window instanceof OpenWindow) this.#window = window;
    else if (window) {
      for (const step of steps) if (FILE.test(step)) await this.#faked(() => this.#placeFile(FILE.exec(step)[1]));
      const untaken = steps.filter((step) => !LOOKS.test(step) && !FILE.test(step));
      const none = untaken.length > 0 ? ` None of the ${steps.some((step) => FILE.test(step)) ? 'other ' : ''}steps was taken.` : '';
      yield { screen: this.#screen, window, problem: `${await this.#front.about(window)}${none}` };
      return;
    }
    for (const calls of this.#held) if (steps.some((step) => calls.step.test(step))) await calls.start(steps);
    try {
      if (steps.length === 0) yield this.#window ? await this.#windowPart() : { screen: this.#screen };
      const parts = inParts(steps).filter(({ length }) => length > 0);
      for (const [index, part] of parts.entries()) {
        if (isAlone(part[0])) {
          this.#count += 1;
          this.#checkCancelled();
          if (this.#window) this.#refuse('a window is open over the app. Answer it first.');
          this.film?.leave();
          yield* isStates(part[0]) ? this.#states(part[0]) : isMatch(part[0]) ? this.#match(part[0]) : EXPLORE.test(part[0]) ? this.#explore(part[0]) : this.#fit(part[0]);
          continue;
        }
        for (const step of part) {
          this.#count += 1;
          this.#checkCancelled();
          await this.film?.begin(step, this.#count);
          if (isNoted && !this.#window && !LOOKS.test(step)) await this.#noteStep(step);
          await this.#take(step);
          await this.film?.end(step, this.#count);
          if (!LOOKS.test(step)) this.#unsent = undefined;
        }
        const quiet = !part.every((step) => LOOKS.test(step));
        if (!part.some((step) => LOOKS.test(step)) && isMatch(parts[index + 1]?.[0] ?? '')) continue;
        if (this.#window && !quiet && this.#count > part.length) await this.#windowAgain();
        if (this.#window) await this.#readWindow();
        else await this.#look(quiet);
        if (this.#window) {
          yield await this.#windowPart(titleOf(part, this.#count === part.length));
          continue;
        }
        await this.#splashGone();
        const wanted = this.#routes.note(part.findLast((step) => !LOOKS.test(step)) ?? '', this.#screen.items.map(({ text }) => text));
        if (wanted) this.notes.push(wanted);
        const screen = part.some((step) => READS.test(step)) ? await this.#read() : this.#screen;
        yield { title: titleOf(part, this.#count === part.length), screen };
      }
      if (this.#taken.length > 0 && !this.#window) await this.#noteReading();
      this.notes.push(...this.#held.flatMap(({ unused }) => unused.map((step) => `\`${brief(step)}\` answered nothing: the app did not ask for it after that.`)));
    } catch (error) {
      if (!error.step) throw Object.assign(error, this.#count > 0 && { during: `step ${this.#count}, \`${brief(steps[this.#count - 1])}\`` });
      const rest = steps.length - this.#count;
      const unsent = this.#unsent ? ` \`states\` never sends a change, so the app is still on that screen. To go on from there, take \`${this.#unsent}\` itself first.` : '';
      const skipped = rest > 0 ? ` The ${rest === 1 ? 'step' : `${rest} steps`} after it did not run.` : '';
      if (error.window) {
        const place = this.#count > 0 ? `${error.isUnread ? 'Step' : 'After step'} ${this.#count}, \`${brief(steps[this.#count - 1])}\`: ` : '';
        yield { screen: this.#screen, ...(error.window.picture && { window: error.window }), problem: `${place}${error.message}${error.isUnread ? ` Send ${place ? 'the steps from here on' : 'the call'} again.` : ''}${skipped}` };
        return;
      }
      const problem = `Step ${this.#count}, \`${brief(steps[this.#count - 1])}\`: ${error.message}${unsent}${skipped}`;
      yield { ...(this.#window ? await this.#windowPart() : { screen: await this.#rest.calm() }), problem };
    }
  }

  #checkCancelled() {
    if (this.#isCancelled()) this.#refuse('the call was cancelled before it.');
  }

  async #windowPart(title) {
    const { items } = await this.#window.shown();
    return { title, screen: this.#screen, window: { items, about: await this.#front.about(this.#window, await this.#window.isAsBefore()) } };
  }

  async #closeWindow() {
    this.#window = await this.#faked(() => this.#front.close(this.#window));
    if (this.#window) this.#refuse(`the open window of ${(await this.#live.phone(this.#app)).system} does not close with \`back\`. Answer it first.`);
  }

  async #readWindow() {
    this.#window = await this.#front.read(this.#window);
    if (this.#window) return;
    await this.#settle();
    await this.#watch(this.#screen);
  }

  async #windowAgain() {
    this.#window = await this.#front.again(this.#window);
    if (!this.#window) await this.#settle();
  }

  async *#states(step) {
    const [, request, way] = STATES.exec(step) ?? [];
    if (!way) throw this.#problem('write it as `states /trips: tap Trips`, with the step that makes the app send that request, or `reopen` for the first screen.');
    const steps = way.split(NEXT_STEP);
    const grips = new Map();
    const returns = steps.some((taken) => /^(?:back|reopen)$/i.test(taken));
    const afresh = steps.some((taken) => /^reopen$/i.test(taken)) ? '' : `\`states ${request}: reopen then ${steps.filter((taken) => !/^back$/i.test(taken)).join(' then ')}\`, with the steps that lead here after \`reopen\``;
    await this.#clear();
    const before = new Set((await this.#requests.since()).map(({ id }) => id));
    const start = { routes: await this.#do(ROUTES), items: JSON.stringify(this.#screen.items), chosen: chosenOf(this.#screen) };
    const earlier = this.#fakes.current(`fake ${request}:`);
    const end = earlier ? 'with the fake before it' : 'without a fake';
    let shown = false;
    const restore = async () => {
      await this.#clear();
      if (returns || !shown) return;
      for (let count = 0; count < steps.length + 2 && (await this.#do(ROUTES)) !== start.routes; count += 1) {
        if ((await this.#do(BACK)) === 'none') break;
        await this.#settle();
      }
      let taps = 0;
      for (const text of start.chosen) {
        const now = this.#screen.items.filter((item) => item.text === text && item.place === '');
        if (taps === steps.length || now.length !== 1 || now[0].marks.includes('selected')) continue;
        taps += 1;
        await this.#touchAt('tap', placeOf(now[0]));
        await this.#settle();
      }
    };
    const repeat = async () => {
      try {
        for (const taken of steps) await this.#take(taken, grips);
      } catch (error) {
        throw error.step && !error.window && shown ? this.#problem(`it could not send the request again: ${error.message}${afresh && ` Try ${afresh}.`}`) : error;
      }
      shown = true;
    };
    const answer = async (reply, asks = true) => {
      if (asks) await restore();
      await this.#fake(`fake ${request}: ${reply}`);
      if (!asks) return undefined;
      const first = !shown;
      await repeat();
      const found = await this.#latestReply();
      if (found) return found;
      const sent = await this.#requests.since();
      const pulled = /^swipe\s+down\b/i.test(steps.at(-1)) && ` ${PULL}`;
      const others = [...new Set(sent.filter(({ id, method }) => !before.has(id) && method !== 'HEAD').map(({ method, uri }) => `\`${method} ${urlOf(uri).pathname}\``))];
      const isSilent = first && others.length === 0 && !(await this.#requests.any());
      const kept = isSilent ? ' It has sent none at all since it started.' : pulled || (afresh && ` It may keep what it loaded. Try ${afresh}.`);
      const hint = [others.length > 0 && ` It sent ${others.join(', ')}: name that one, with \`*\` for an id.`, kept, first && others.length === 0 && (await this.#cubits.hint())].filter(Boolean).join('');
      const never = `the app sent no request that matches \`${request}\` after \`${way}\`.${hint}`;
      const once = `the app sent no second request after \`${way}\`.${pulled || ` For a choice, take another one before it: \`states ${request}: tap <another choice> then ${way}\`.${afresh && ` For a screen that keeps what it loaded, try ${afresh}.`}`}`;
      throw this.#problem(this.#fakes.missed(sent) || (first ? never : once));
    };
    const messageGone = async (spinning = []) => {
      await this.#clear();
      await this.#until((items) => items === start.items, TOAST_WAIT, (screen, rest) => isIdle(screen, rest) && screen.moving.every((tick) => spinning.includes(tick)));
    };
    let lost = false;
    if (!(await this.#faked(() => this.#fakes.start()))) {
      await this.#fakes.refuse(`fake ${request}:`);
      const problem = await repeat().then(() => undefined, (error) => error);
      const refused = await this.#fakes.refused();
      if (problem && !(refused && problem.step && !problem.window)) throw problem;
      const since = Date.now();
      while (!(await this.#fakes.start()) && Date.now() - since < TARGET_WAIT) await sleep(200);
      const first = { ...(await this.#show(`\`${request}\`, offline`, { quiet: true })), request, state: 'offline' };
      lost = refused && !problem;
      if (lost) yield first;
      await messageGone();
    }
    const { method } = await answer('loading');
    const loading = { ...(await this.#show(`\`${request}\`, loading`, { quiet: true })), request, state: 'loading' };
    yield loading;
    const seen = JSON.stringify(loading.screen.items);
    const waiting = seen === start.items ? '' : seen;
    const show = async (state) => {
      const start = Date.now();
      const isStuck = (screen, rest) => RETRY_WAIT - rest > STUCK_AFTER && isIdle(screen, rest);
      const shown = { ...(await this.#show(`\`${request}\`, ${state}`, { quiet: !waiting || state === end, ready: (items) => items !== waiting, wait: RETRY_WAIT, isStuck })), request, state };
      if (JSON.stringify(shown.screen.items) === waiting) {
        const why = Date.now() - start < RETRY_WAIT ? ', with no request, timer or call to the phone under way that could end it' : '';
        this.notes.push(`\`${request}\`, ${state}: the screen still looks as it did while loading, after ${Math.round((Date.now() - start) / 1000)} seconds${why}.`);
      }
      return shown;
    };
    if (method === 'GET') {
      await answer('empty', false);
      const empty = await show('empty');
      const { lists } = (await this.#fakes.latest()) ?? {};
      if (lists > 0) yield empty;
      else this.notes.push(lists === 0 ? `The server's reply to \`${request}\` has no list, so it has no empty state.` : `The server did not answer \`${request}\`, so its empty state is not shown.`);
    }
    await answer('500', method === 'GET');
    yield show('failed with a 500');
    if (!lost) {
      if (method !== 'GET') await messageGone(loading.screen.moving);
      await answer('offline');
      yield show('offline');
    }
    this.#unsent = method === 'GET' ? undefined : way;
    await this.#fakes.clear(`fake ${request}:`, earlier);
    if (method !== 'GET') return this.#clear();
    await restore();
    await repeat();
    yield show(end);
  }

  async *#fit(step, isInOwnLanguage) {
    const [, text] = FITS.exec(step);
    const fit = new AppFit(this.#live, this.#app);
    this.#resizes();
    try {
      for await (const view of fit.views(text && Number(text), isInOwnLanguage)) yield { ...view, ...(await this.#show(view.title)), aside: true };
    } finally {
      await this.#ownSize(fit);
    }
    await this.#watch(this.#screen);
  }

  get count() {
    return this.#count;
  }

  get isDone() {
    return this.#count >= this.#steps.length;
  }

  get at() {
    return this.#screen.at;
  }

  get hasWindow() {
    return this.#window !== undefined;
  }

  async *tryAlone(isInOwnLanguage) {
    const stacks = await this.#stacks();
    const isLost = async () => (await this.#stacks()) !== stacks;
    for await (const one of this.#fit('fit', isInOwnLanguage)) {
      this.hasLostPages = one.language !== undefined && (await isLost());
      if (this.hasLostPages) return;
      yield one;
    }
    this.hasLostPages = await isLost();
  }

  async *tryDesign(path) {
    if ((await this.#do(MESSAGE)) === 'none') yield* this.#match(`match ${path}`, true);
  }

  async #stacks() {
    const library = this.#app.libraries.find(({ uri }) => uri === NAVIGATOR)?.id;
    return library ? this.#live.repeat(this.#app, STACKS, { library }) : '';
  }

  async #noteStep(step) {
    const [stacks, since] = await Promise.all([this.#stacks(), this.#requests.now()]).catch(() => []);
    if (since !== undefined) this.#taken.push({ step, stacks, since });
  }

  async #noteReading() {
    const now = await this.#stacks();
    const taken = this.#taken.map((one, index) => ({ ...one, after: this.#taken[index + 1] ?? { stacks: now, since: Infinity } }));
    const opening = taken.findLast(({ stacks, after }) => after.stacks === now && hasOpenedOne(stacks, now));
    const last = taken.at(-1);
    const { step, since, after } = opening ?? (last && (last.stacks === now || /^reopen/i.test(last.step)) ? last : {});
    if (!step || !LOADS_IT.test(step)) return;
    const sent = (await this.#requests.since()).filter(({ startTime, method }) => startTime > since && startTime <= after.since && method !== 'HEAD');
    const read = sent.filter(isJson);
    if (read.length === 0 || sent.some(({ method }) => method !== 'GET')) return;
    const whole = await Promise.all(read.slice(0, MOST_READ).map((one) => this.#requests.whole(one)));
    const { uri } = whole.find(({ responseBody }) => HAS_A_LIST.test(bodyOf(responseBody))) ?? read[0];
    this.#app.known.reading = { step, path: urlOf(uri).pathname, isOpened: opening !== undefined, stacks: now };
  }

  async whatItRead() {
    const { stacks, ...reading } = this.#app.known.reading ?? {};
    const isThis = stacks !== undefined && !this.#window && stacks === (await this.#stacks()) && !(await this.#isForProduction());
    return isThis ? reading : undefined;
  }

  #has(name) {
    return this.#app.libraries.some(({ uri }) => uri.startsWith(`package:${name}/`));
  }

  async *#explore(step) {
    if (await this.#isForProduction()) this.#refuse('this is the app for production, so nobody goes round it alone.');
    const itself = SENDS_ITSELF.filter((name) => this.#has(name));
    if (itself.length > 0) this.#refuse(`${itself.map((name) => `\`${name}\``).join(' and ')} would send what it does on the way to the real server, and nothing can hold that back.`);
    let asked = 0;
    const count = async () => (await this.#requests.since()).length;
    const alone = new AppAlone({ live: this.#live, app: this.#app, requests: this.#requests, fakes: this.#fakes }, {
      screen: () => this.#screen,
      look: async () => {
        await this.#look(true);
        return this.#screen;
      },
      take: async (one) => {
        asked = await count();
        try {
          await this.#take(one);
          if (this.#window) await this.#closeWindow();
          return undefined;
        } catch (error) {
          if (!error.step) throw error;
          if (this.#window) await this.#closeWindow();
          return error.message;
        } finally {
          asked = (await count()) - asked;
        }
      },
      fit: async () => {
        const views = [];
        for await (const { title, screen } of this.#fit('fit')) views.push({ view: title.replaceAll('`', ''), screen });
        return views;
      },
      errors: async () => (await this.#live.errors(this.#app)).filter(({ line }) => !line.includes(CLOSED_FOR_NOW)),
      asked: () => asked > 0,
      isCancelled: this.#isCancelled,
      startAnew: () => this.#startAnew(),
      settle: async () => {
        this.#screen = await this.#rest.calm();
        await this.#splashGone();
      },
    });
    const { verdict, lines } = await alone.walk(step);
    this.kept = alone.kept;
    yield { title: `\`${step}\``, verdict, lines, screen: this.#screen, aside: true, tellsErrors: true };
  }

  async #startAnew() {
    this.#fakes.forget();
    await this.#restart();
    this.#follow();
    for (const calls of this.#held) await calls.startAgain();
    if (this.#faster) this.#faster = (await this.#live.run(this.#app, FASTER)).id;
    await this.#settings.again();
  }

  async #keepPicture(step) {
    await this.#look(true);
    this.notes.push(`Saved ${await this.#settings.picture(step)}.`);
  }

  #resizes() {
    this.#rest.begin();
    this.#isResized = true;
  }

  async #ownSize(fit) {
    await fit.stop();
    this.#isResized = false;
    this.#screen = await this.#rest.calm();
  }

  async *#match(step, isAlone = false) {
    const match = new AppMatch(this.#live, this.#app, this.#root);
    const phone = await this.#faked(async () => match.phone(step));
    const fit = new AppFit(this.#live, this.#app);
    if (phone.texts.length > 0 && (await this.#clear(clearing(phone.texts.map(({ text }) => text)))) && !isAlone) this.notes.push(`A snackbar was showing before \`match ${phone.path}\`. The design has none there, so this closed it.`);
    this.#resizes();
    try {
      await fit.resize(phone);
      await this.#show('');
      await match.hideBanner();
      const { screen } = await this.#show('');
      const { compared } = await match.report(phone, isAlone);
      yield { title: `\`match ${phone.path}\``, screen, aside: true, compared };
    } finally {
      await match.stop();
      await this.#ownSize(fit);
    }
    await this.#watch(this.#screen);
  }

  async #clear(how = CLEAR) {
    const cleared = (await this.#do(how)) !== 'none';
    if (cleared) await this.#settle();
    return cleared;
  }

  async #settle() {
    this.#rest.begin();
    this.#screen = await this.#rest.calm();
  }

  async #latestReply() {
    const start = Date.now();
    for (let rest = TARGET_WAIT; ; rest = TARGET_WAIT - (Date.now() - start)) {
      const found = await this.#fakes.latest();
      if (found || rest <= 0 || (TARGET_WAIT - rest > COMES_WITHIN && isIdle(this.#screen, rest))) return found;
      await sleep(200);
      await this.#look();
    }
  }

  async #until(ready, wait, isStuck = () => false) {
    const start = Date.now();
    for (let rest = wait; rest > 0 && !ready(JSON.stringify(this.#screen.items)) && !isStuck(this.#screen, rest); rest = wait - (Date.now() - start)) {
      await sleep(200);
      await this.#look();
    }
  }

  async #show(title, { quiet = false, ready = () => true, wait = 0, isStuck } = {}) {
    await this.#look(quiet);
    await this.#until(ready, wait, isStuck);
    return { title, screen: this.#screen };
  }

  async #splashGone() {
    const { known } = this.#app;
    if (known.bare || this.#screen.items.length > 0) return;
    const isStuck = (screen, rest) => SPLASH_WAIT - rest > BLANK_FOR && screen.moving.length === 0 && nothingComes(screen, rest);
    await this.#until((items) => items !== '[]', SPLASH_WAIT, isStuck);
    known.bare = this.#screen.items.length === 0;
    if (!known.bare) await this.#look(true);
  }

  async #open(name, argument) {
    const note = await this.#faked(() => this.#routes.open(name, argument));
    if (note) this.notes.push(note);
  }

  async #emit(name, state, fields) {
    const before = JSON.stringify(this.#screen.items);
    const note = await this.#faked(() => this.#cubits.emit(name, state, fields));
    if (!note) await this.#settle();
    const isUnseen = !note && !fields && JSON.stringify(this.#screen.items) === before;
    if (note || isUnseen) this.notes.push(note || (await this.#cubits.unseen()));
  }

  async #reopen() {
    const { known } = this.#app;
    known.bare = false;
    if (!known.closes) {
      if (this.#app.libraries.some(({ uri }) => uri === SAVED_LANGUAGE.from)) await this.#live.awaited(this.#app, { saved: SAVED_LANGUAGE }, 'saved()', TARGET_WAIT);
      await this.#do(REOPEN, 'this app does not show one plain widget tree, so only `hot_reload` with `restart` starts it again.');
      await this.#settle();
      known.closes ??= await this.#live.evaluate(this.#app, CLOSED);
    }
    const why = known.closes ? `opening this app again closes \`${known.closes}\`, which its locator then gives out closed` : this.#brokenBy();
    if (!why) return;
    const isFaking = this.#fakes.isOn;
    await this.#startAnew();
    this.#app.known.closes = known.closes;
    if (isFaking) throw this.#problem(`${why}. So this restarted the app, which takes the made-up replies away: name a way to that request without \`reopen\`.`);
    this.notes.push(`\`reopen\` restarted the app, because ${why}.`);
  }

  #brokenBy() {
    const { items } = this.#screen;
    const isBroken = items.length > 0 && items.every(({ kind }) => kind === 'error widget');
    return isBroken && `opening this app again left only an error: ${items[0].text.replace(/\.$/, '')}`;
  }

  async #look(quiet) {
    const seen = await this.#rest.calm(quiet);
    this.#screen = seen;
    if (this.#isResized) return;
    await this.#watch(seen);
    if (this.#screen !== seen) this.#screen = await this.#rest.calm(quiet);
  }

  async #take(step, grips) {
    const [, tap, name, count] = SEVERAL_TIMES.exec(step) ?? [];
    const { items } = this.#screen;
    if (!tap || chooseTitled(items, `${name} ${count} times`).exact) {
      await this.#takeOnce(step, grips);
      return this.#chooseFile();
    }
    for (let done = 0; done < count; done += 1) {
      await this.#takeOnce(tap, grips).catch((error) => {
        const made = done + (error.window && !error.isUnread ? 1 : 0);
        if (error.step && made > 0) this.notes.push(`\`${step}\` got to ${made} of its ${count} taps.`);
        throw error;
      });
    }
    if (count > 1 && this.#window) this.#window.before = undefined;
  }

  async #takeOnce(step, grips, agreed = new Set()) {
    if (LOOKS.test(step)) return;
    if (this.#window && /^reopen$/i.test(step)) await this.#closeWindow();
    if (this.#window && (isFake(step) || FILE.test(step))) {
      await this.#act(step, this.#screen, grips);
      return this.#windowAgain();
    }
    if (this.#window && !this.#window.isBlind(step)) await this.#readWindow();
    if (this.#window && (await this.#allows(step, agreed))) return this.#takeOnce(step, grips, agreed);
    if (this.#window) return this.#answer(step);
    await this.#splashGone();
    const before = this.#screen;
    await this.#act(step, before, grips);
    await this.#settle();
    for (let count = 0; count < MOST_ANSWERS && (await this.#faked(() => this.#answersHeld())); count += 1) await this.#settle();
    await this.#watch(before);
  }

  async #allows(step, agreed) {
    if (this.#window.isBlind(step)) return false;
    const { asked, allow, deny } = (await this.#window.question()) ?? {};
    const question = `${this.#window.id} ${asked}`;
    if (!allow || agreed.has(question) || (await this.#window.takes(step))) return false;
    agreed.add(question);
    const { text } = (REFUSES_PLACE.test(step) && ABOUT_PLACE.test(asked) && deny) || allow;
    await this.#answer(`tap ${text}`);
    this.notes.push(`The phone asked ${quoted(asked)} before \`${brief(step)}\`, and this chose ${quoted(text)}.`);
    return true;
  }

  async #answer(step) {
    const before = this.#screen;
    this.#window = await this.#faked(() => this.#front.answer(this.#window, step));
    if (this.#window) return;
    await this.#settle();
    await this.#watch(before);
  }

  async #watch(before) {
    const window = await this.#front.after(before, this.#screen, this.#steps[this.#count - 1]);
    this.#screen = this.#front.screen;
    if (window instanceof OpenWindow) this.#window = window;
    else if (window) throw Object.assign(new Error(await this.#front.about(window)), { step: true, window });
  }

  #act(step, screen, grips = new Map()) {
    if (isFake(step)) return this.#fake(step).then(() => this.#clear());
    for (const [form, act] of this.#forms) {
      const found = form.exec(step);
      if (found) return act(found, screen, grips);
    }
    const alike = FORMS.filter((form) => form.split(' ')[0] === step.trim().split(/\s/)[0].toLowerCase());
    return this.#refuse(alike.length > 0 ? `write it as ${either(alike)}.` : `it is not a step this tool knows. The steps are ${either(FORMS)}.`);
  }

  #refuse(message) {
    throw this.#problem(message);
  }

  async #leave(seconds) {
    if (seconds > LONGEST_AWAY) this.#refuse(`it takes ${LONGEST_AWAY} seconds at most.`);
    await this.#do(phase('paused'));
    await sleep(Math.max(PACE, seconds * 1000));
    await this.#do(phase('resumed'));
    await sleep(PACE);
  }

  async #locate(how, text = '') {
    const isWord = /^(?:allowed|on|denied|refused|off)?$/i.test(text);
    const place = !isWord && placeIn(text);
    if (!isWord && !place) this.#refuse(`write it as ${PLACE_FORM}.`);
    const phone = await this.#live.phone(this.#app);
    if (!phone || phone.isReal) this.#refuse('only an iOS simulator or an Android emulator can be told this.');
    await phone.allow('location', !/^(?:deny|denied|refused|off)$/i.test(how ?? text));
    if (place) await phone.moveTo(place);
    this.#app.known.placed = Boolean(place);
  }

  async #chooseFile() {
    if (!this.#file || !this.#window || !this.#front.asksForFile) return;
    const phone = await this.#live.phone(this.#app);
    const [, , next = ''] = TAP_STEP.exec(this.#steps[this.#count] ?? '') ?? [];
    const isFile = ({ text }) => text === this.#file || [' ', ','].some((end) => text.startsWith(`${this.#file}${end}`));
    let { items } = await this.#window.shown();
    for (const start = Date.now(); phone.towards && !items.some(isFile) && !(next && choose(items, next).item) && Date.now() - start < FOLDERS_WAIT; ) {
      const way = phone.towards(items);
      if (way) await this.#answer(way);
      else await this.#windowAgain();
      if (!this.#window) return;
      ({ items } = await this.#window.shown());
    }
    const file = items.find(isFile);
    if (!file || (next && choose(items, next).item)) return;
    const { filed } = this.#app.known;
    this.notes.splice(this.notes.indexOf(filed), 1, `\`${this.#file}\` was put on the phone and chosen in its file picker.`);
    await this.#answer(`tap ${file.text}`);
    this.#file = this.#app.known.filed = undefined;
    const opener = this.#window && phone.opener?.((await this.#window.shown()).items);
    if (opener && !choose([opener], next).item) await this.#answer(`tap ${opener.text}`);
  }

  async #placeFile(name) {
    const file = fileIn(this.#root, name, '`file <path>`');
    const phone = await this.#live.phone(this.#app);
    if (!phone || phone.isReal) this.#refuse('only an iOS simulator or an Android emulator can be given a file.');
    this.#app.known.filed = `\`${basename(file)}\` is on the phone now: its file picker shows it under ${await phone.place(file)}.`;
    this.notes.push(this.#app.known.filed);
    this.#file = basename(file);
  }

  async #answersHeld() {
    for (const calls of this.#held) if (await calls.answer(this.#screen.held)) return true;
    return false;
  }

  async #answerWith(calls, step) {
    for (const start = Date.now(); ; await sleep(PACE)) {
      const screen = await this.#rest.look();
      if (await this.#faked(() => calls.giveNow(step, screen.held))) return undefined;
      const rest = TARGET_WAIT - (Date.now() - start);
      if (rest < 0 || (rest < TARGET_WAIT - GIVE_UP && nothingComes(screen, rest))) break;
    }
    return this.#keep(calls, step);
  }

  async #scan(step) {
    const taken = await this.#faked(() => this.#scanner.take(step));
    if (taken === OPENED_AGAIN) this.notes.push('The app had been refused the camera, so this started its scanner again with one.');
    return taken || this.#keep(this.#scanner, step);
  }

  #keep(calls, step) {
    const goesOn = this.#steps.slice(this.#count).some((later) => !LOOKS.test(later) && !calls.step.test(later));
    return goesOn ? calls.keep(step) : this.#refuse(calls.none);
  }

  async #back() {
    if ((await this.#do(BACK)) === 'none') this.notes.push('`back` did nothing: this is the first screen.');
  }

  #problem(message) {
    return Object.assign(new Error(message), { step: true });
  }

  async #fake(step) {
    const known = (await this.#requests.since()).map(({ id }) => id);
    const note = await this.#faked(() => this.#fakes.set(step, known));
    if (note) this.notes.push(note);
  }

  async #faked(work) {
    try {
      return await work();
    } catch (error) {
      throw error.silent ? error : this.#problem(error.message);
    }
  }

  async #do(expression, refusal) {
    const answer = await (REPEATED.has(expression) ? this.#live.repeat(this.#app, expression) : this.#live.evaluate(this.#app, expression));
    if (answer === 'none' && refusal) throw this.#problem(refusal);
    return answer;
  }

  async #touchAt(how, at, by, held) {
    const needed = Object.entries({ place: PLACE, word: WORD }).filter(([name]) => at.includes(`${name}(`));
    const answer = await this.#live.using(this.#app, { [how]: TOUCHES[how], ...Object.fromEntries(needed) }, `${how}(${[`() => ${at}`, by && offset(by), held && `Offset.zero, ${held}`].filter(Boolean).join(', ')})`);
    if (how !== 'tap' && !answer) await this.#sent(held);
    return answer;
  }

  async #sent(held = 0) {
    for (const start = Date.now(); Date.now() - start < LONGEST_TOUCH + held; await sleep(PACE)) {
      if ((await this.#live.repeat(this.#app, SENT, { made: { sending: SENDING } })) === '0') return;
    }
  }

  #nameIn(text) {
    const { items } = this.#screen;
    const name = text.replace(/^on\s+/i, '');
    return name === text || chooseTitled(items, text).exact ? text : name;
  }

  async #untilHeld(wanted, act, isFirst) {
    for (let left = TRIES; left > 0; left -= 1) {
      const found = await this.#reach(wanted, isFirst);
      if ((await act(found)) !== 'gone') return found;
    }
    throw this.#problem('it went away each time before the touch got there.');
  }

  async #await(pick) {
    const start = Date.now();
    for (;;) {
      const screen = await this.#rest.look();
      const found = pick(screen);
      const rest = (screen.further ? SCROLL_AFTER : TARGET_WAIT) - (Date.now() - start);
      if (found || rest < 0 || (rest < TARGET_WAIT - GIVE_UP && nothingComes(screen, rest))) return { found, further: screen.further, items: screen.items };
      await sleep(PACE);
    }
  }

  async #reach(wanted, isFirst = () => false) {
    const pick = ({ items }) => {
      const first = chooseTitled(items.filter(isFirst), wanted);
      const found = first.item ? first : choose(items.filter((item) => !isHandle(item)), wanted, true);
      return found.item && found;
    };
    let { found, further, items } = await this.#await(pick);
    if (!found && further && (await this.#seek(pick, TAP_SCROLLS))) found = pick(await this.#rest.calm());
    if (!found) {
      const [, name] = /^(.+?)\s+#\d+$/s.exec(wanted) ?? [];
      const { item: other, count: others } = name ? choose(items, name, true) : { count: 0 };
      if (others === 1 && other.place === '' && !other.web && !(await this.#isInList(other))) {
        this.notes.push(`Only one thing matches \`${name}\`, so \`${wanted}\` used that.`);
        return this.#reach(name, isFirst);
      }
      if (others > 0) throw this.#problem(`only ${others === 1 ? 'one thing matches' : `${others} things match`} \`${name}\`.`);
      throw this.#problem(`nothing on the screen has that text${further ? ', and scrolling did not bring it up' : ''}.`);
    }
    if (found.item.marks.includes(OUT_OF_REACH)) throw this.#problem('it lies outside of its parent, as after an overflow, so no touch reaches it.');
    if (found.item.place !== '') {
      if (!found.item.isBehind) await this.#reveal(found.item);
      found = pick(await this.#rest.calm()) ?? found;
    }
    if (found.item.place === 'covered' && (await this.#do(CLEAR)) !== 'none') {
      await this.#settle();
      this.notes.push(`A snackbar covered ${quoted(found.item.text)}, so this closed it first.`);
      found = pick(this.#screen) ?? found;
    }
    if (found.item.place === 'covered' && !found.item.isBehind) found = await this.#uncovered(pick, found);
    if (found.item.place === 'off' && !found.item.isBehind) throw this.#problem('it lies outside of what the screen shows, and nothing scrolls it in.');
    if (found.item.place !== '') throw this.#problem(found.item.isBehind ? 'a sheet, dialog or menu is open over it.' : 'something covers it, or it takes no touches.');
    return found;
  }

  async #isInList({ id, text }) {
    return (await this.#live.using(this.#app, { listed: IN_A_LIST }, `listed(${id}, ${dart(text)})`)) !== 'alone';
  }

  async #uncovered(pick, covered) {
    const start = Date.now();
    let [found, screen] = [covered, await this.#rest.look()];
    while (found.item.place === 'covered' && (screen.due ?? []).some((rest) => rest < COVERED_FOR - (Date.now() - start))) {
      await sleep(PACE);
      screen = await this.#rest.calm();
      found = pick(screen) ?? found;
    }
    if (found.item.place === '') this.notes.push(`Something covered ${quoted(found.item.text)} for a moment, so this waited until it was gone.`);
    return found;
  }

  async #touch(wanted, step, how, held) {
    const point = pointOf(wanted);
    if (point) {
      this.#noteKeyboard(step, point);
      return (await this.#touchNative(how, point, undefined, held)) || this.#touchAt(how, offset(point), undefined, held);
    }
    if (how === 'tap' && (await this.#turnTo(wanted))) return undefined;
    const { item, exact, ...others } = await this.#untilHeld(wanted, (found) => this.#pressItem(how, found, held));
    if (!exact) this.notes.push(`\`${step}\` used ${nameOf(item) || quoted(item.text)}.`);
    if (others.count > 1) this.notes.push(severalNote(step, others));
    if (item.marks.includes('disabled')) this.notes.push(`${quoted(item.text)} is disabled.`);
    this.#noteKeyboard(step, item);
  }

  #noteKeyboard(step, place) {
    if (isUnderKeyboard(place, this.#screen)) this.notes.push(`\`${step}\` touched something under the keyboard, which a person has to close first.`);
  }

  async #touchNative(how, { x, y }, to, held) {
    const isOnNative = this.#screen.natives?.some(([left, top, wide, high]) => x >= left && x <= left + wide && y >= top && y <= top + high);
    const phone = isOnNative && (await this.#live.phone(this.#app));
    if (phone?.system !== 'iOS') return false;
    const end = to && { x: Number(to.x), y: Number(to.y) };
    if (await phone.touchAt(how, { x: Number(x), y: Number(y) }, end, held)) return true;
    this.notes.push(`\`${brief(this.#steps[this.#count - 1])}\` lies on a view that iOS draws, such as a map or a web page, which gets no touches from here. The simulator's own control (device ${phone.id}) reaches it.`);
    return false;
  }

  #pressItem(how, { item, name, exact }, held) {
    if (item.web) return this.#pressOnPage(how, item);
    if (item.kind.startsWith('native')) return this.#pressNative(item);
    const at = `${!exact && item.kind === 'text' ? `word(${item.id}, ${dart(item.text)}, ${dart(name.toLowerCase())}) ?? ` : ''}${placeOf(item)}`;
    return this.#touchAt(how, at, undefined, held);
  }

  async #pressOnPage(how, item) {
    if (how === 'hold') this.#refuse('a web page inside the app takes `tap`, `enter`, `submit` and `scroll`.');
    const answer = await this.#rest.pages.press(item);
    if (how === 'twice' && answer !== 'gone') await this.#rest.pages.press(item);
    if (answer?.startsWith('choose ')) this.#refuse(`this is a list to choose from, so write \`enter ${item.text || '#1'}: <entry>\`. It has ${answer.slice(7)}.`);
    return answer;
  }

  async #typeOnPage(field, text) {
    const [answer, ...rest] = ((await this.#rest.pages.type(field, text)) ?? 'gone').split(' ');
    if (answer === 'choose') this.#refuse(`the list has no such entry. It has ${rest.join(' ')}.`);
    if (answer === 'refused') this.#refuse(`this field takes only a ${rest.join(' ')}${FORMATS[rest[0]] ? `, written like \`${FORMATS[rest[0]]}\`` : ''}.`);
    if (answer === 'disabled') this.#refuse('this field is disabled.');
    return answer;
  }

  async #submit() {
    if ((await this.#do(SUBMIT)) !== 'none') return;
    const answer = await this.#rest.pages.submit(this.#screen);
    if (!answer || answer === 'none') this.#refuse('no field has the focus.');
  }

  async #zoom(way, wanted, { width, height }) {
    const point = wanted ? pointOf(wanted) : { x: Math.round(width / 2), y: Math.round(height / 2) };
    if (point) return this.#touchAt('pinch', offset(point), SPREAD[way]);
    return this.#untilHeld(wanted, ({ item }) => this.#touchAt('pinch', placeOf(item), SPREAD[way]));
  }

  async #drag(parts) {
    const splits = parts.slice(1).map((_, index) => [parts.slice(0, index + 1), parts.slice(index + 1)].map((side) => side.join(' to ')));
    const [[name, end]] = splits;
    const start = pointOf(name);
    if (start) return this.#carry(offset(start), start, end);
    const [, kind, number] = /^(?:the\s+)?(wheel|slider)(?:\s+#(\d+))?$/i.exec(name) ?? [];
    if (kind) return this.#dragAny(kind.toLowerCase(), number, end);
    const { items } = await this.#rest.look();
    const [from, to] = splits.find(([name]) => chooseTitled(items, name).exact) ?? splits[0];
    const { item } = await this.#reach(from, (one) => isSlider(one) || isWheel(one));
    if (isSlider(item)) return this.#slide(item, from, to);
    if (isWheel(item)) return (await this.#turnOne(item, to)) || this.#refuse(`this wheel has no ${quoted(to)}.`);
    return this.#carry(placeOf(item), item, to);
  }

  async #carry(at, from, to) {
    const end = pointOf(to) ?? (await this.#reach(to)).item;
    if (pointOf(to) && (await this.#touchNative('drag', from, end))) return;
    const carried = await this.#touchAt('carry', at, { x: end.x - from.x, y: end.y - from.y });
    if (carried) this.#refuse('it went away before the touch got there.');
  }

  async #turnOne({ id, text }, wanted) {
    return !(await this.#live.using(this.#app, { turn: TURN }, `turn(${id}, ${dart(text)}, ${dart(plain(wanted))})`));
  }

  async #dragAny(kind, number, wanted) {
    const those = ({ items }) => items.filter((item) => item.kind === kind && item.place === '');
    const pick = (screen) => those(screen).slice(number ? number - 1 : 0, number);
    const { found, items } = await this.#await((screen) => pick(screen).length > 0 && pick(screen));
    if (!found) return this.#refuse(`the ${kind}s on the screen are ${those({ items }).length}.`);
    if (kind === 'slider') {
      if (found.length > 1) this.notes.push(`${found.length} sliders are on the screen, and this moved the first. \`drag slider #2 to <value>\` moves the next.`);
      return this.#slide(found[0], number ? `slider #${number}` : 'slider', wanted);
    }
    for (const wheel of found) if (await this.#turnOne(wheel, wanted)) return undefined;
    return this.#refuse(`${found.length === 1 ? 'the wheel has' : 'the wheels have'} no ${quoted(wanted)}.`);
  }

  async #turnTo(wanted) {
    const { items } = this.#screen;
    const wheels = items.filter((item) => isWheel(item) && item.place === '');
    if (wheels.length === 0 || chooseTitled(items, wanted).item) return false;
    for (const wheel of wheels) if (await this.#turnOne(wheel, wanted)) return true;
    return false;
  }

  async #slide(slider, name, wanted) {
    const { at, min, max } = dialOf(slider);
    const goals = (wanted.match(AMOUNT) ?? []).map((text) => (text.endsWith('%') ? min + ((max - min) * parseFloat(text)) / 100 : parseFloat(text.replace(',', '.'))));
    if (slider.marks.includes('disabled')) this.#refuse('this slider is disabled.');
    if (goals.length !== at.length) this.#refuse(at.length > 1 ? `this slider has two ends, so write \`drag ${name} to ${at.join(' to ')}\`.` : `it needs a number between ${min} and ${max}.`);
    if (goals.some((goal) => goal < min || goal > max)) this.#refuse(`this slider goes from ${min} to ${max}.`);
    const order = goals[0] > at.at(-1) ? [...at.keys()].reverse() : [...at.keys()];
    for (const index of order) {
      const slid = await this.#live.using(this.#app, { slide: SLIDE }, `slide(${[slider.id, dart(slider.text), index, asDouble(goals[index])].join(', ')})`);
      if (slid) this.#refuse('the slider went away.');
      await this.#sent();
    }
  }

  async #pressNative({ id, text }) {
    const pressed = await this.#live.using(this.#app, { native: NATIVE }, `native(${id}, ${dart(text)})`);
    if (pressed === 'none') throw this.#problem('the phone draws it, not Flutter, so only a tool that controls the simulator itself can touch it.');
    const { known } = this.#app;
    if (!known.pressed && pressed !== 'gone') this.notes.push(`The phone draws ${quoted(text)}, not Flutter, so this called what its widget does for a tap.`);
    known.pressed ||= pressed !== 'gone';
    return pressed;
  }

  #reveal(item) {
    const { id, text, place, web } = item;
    return web ? this.#rest.pages.reveal(item) : this.#live.using(this.#app, { reveal: REVEAL }, `reveal(${id}, ${dart(text)}, ${place === 'covered'})`);
  }

  async #enter(wanted, text) {
    for (let left = TRIES; left > 0; left -= 1) {
      const { field, guessed } = await this.#field(wanted);
      const { id, value, web } = field;
      const type = (given) => (web ? this.#typeOnPage(field, given) : this.#live.using(this.#app, { enter: ENTER }, `enter(${id}, ${dart(given)})`));
      if (!web && text && value === text) {
        await type('');
        await this.#rest.calm();
      }
      if ((await type(text)) === 'gone') continue;
      if (guessed) this.notes.push(`\`enter ${wanted}\` used the field ${nameOf(field)}.`);
      return;
    }
    throw this.#problem('the field went away each time before the text got there.');
  }

  async #enterAlone(given) {
    const text = unquoted(given);
    const { items } = await this.#await(({ items: all }) => all.some(({ order }) => order !== undefined));
    const fields = items.filter(({ order }) => order !== undefined);
    const isNamed = fields.some(({ text: hint, title }) => [hint, title].some((name) => name && wordsOf(text).includes(wordsOf(name))));
    if (fields.length !== 1 || isNamed || NEXT_STEP.test(text)) throw this.#problem(`write it as \`enter <field>: <text>\`.${this.#fieldsAmong(items)}`);
    this.notes.push(`\`enter\` without a field used the field ${fieldName(fields[0], items)}, the only one on the screen.`);
    await this.#enter('#1', text);
  }

  #fieldsAmong(items) {
    const fields = items.filter(({ order }) => order !== undefined);
    const names = fields.slice(0, MAX_FIELDS).map((field) => fieldName(field, items)).join(', ');
    return names && ` ${fields.length === 1 ? 'The field there is' : 'The fields there are'} ${names}${fields.length > MAX_FIELDS ? '…' : ''}.`;
  }

  async #field(wanted) {
    const pick = ({ items }) => {
      const chosen = chooseField(items, wanted);
      return chosen.field && chosen;
    };
    const { found, further, items } = await this.#await(pick);
    const fields = items.filter(({ order }) => order !== undefined);
    if (!found && NUMBER.test(wanted)) throw this.#problem(`a number counts the fields on the screen at that point, which are ${fields.length}.`);
    const chosen = found ?? (further ? await this.#seek(pick, TAP_SCROLLS) : undefined);
    if (!chosen) {
      const isUnder = choose(items.filter(({ kind, under }) => kind === 'field' && under), wanted).item;
      const why = isUnder ? 'a sheet, dialog or menu is open over that field' : `no field on the screen has that name${further ? ', and scrolling did not bring it up' : ''}`;
      throw this.#problem(`${why}.${this.#fieldsAmong(items)}`);
    }
    const { marks } = chosen.field;
    if (marks.includes('read-only')) throw this.#problem('this field is read-only. Tap it instead.');
    if (marks.includes('obscured') && (await this.#isForProduction())) throw this.#problem('this field hides what is typed, and this is the app for production, so it is for the user to fill in.');
    return chosen;
  }

  async #isForProduction() {
    const { args = [] } = launchOf(this.#root, this.#app.uri);
    const flavor = await this.#live.repeat(this.#app, FLAVOR).catch(() => '');
    return [this.#app.main, flavor, ...args].some((name) => PRODUCTION.test(name));
  }

  #scrollOnce(direction, to) {
    return this.#live.using(this.#app, { scroll: SCROLL }, `scroll(AxisDirection.${[direction, to].filter(Boolean).join(', ')})`);
  }

  #scrollRow(row, to) {
    return this.#live.using(this.#app, { along: ALONG }, `along(${[row, to].filter((part) => part !== undefined).join(', ')})`);
  }

  async #scroll(direction) {
    const inside = await this.#scrollOnce(direction);
    const answer = (STUCK.has(inside) && (await this.#rest.pages.scroll(this.#screen, direction))) || inside;
    if (STUCK.has(answer)) this.notes.push(`\`scroll ${direction}\` did nothing: ${answer === 'end' ? 'it is already at the end' : 'nothing on the screen scrolls that way'}.`);
  }

  async #seek(pick, most) {
    let start;
    let hasRows = false;
    const look = async () => {
      const screen = await this.#rest.calm();
      hasRows ||= screen.further.includes('sideways');
      return pick(screen);
    };
    let found = await look();
    for (const direction of found ? [] : ['down', 'up']) {
      for (let count = 0; !found && count < most; count += 1) {
        const from = await this.#scrollOnce(direction);
        if (STUCK.has(from)) break;
        start ??= from;
        found = await look();
      }
    }
    for (const since = Date.now(); !found && hasRows && Date.now() - since < SIDEWAYS; await look()) {
      found = await this.#seekInRows(pick);
      if (found || STUCK.has(await this.#scrollOnce('down'))) break;
    }
    if (!found && start) await this.#scrollOnce('up', start);
    return found;
  }

  async #seekInRows(pick) {
    for (let row = 0; row < MOST_ROWS; row += 1) {
      let start;
      for (let count = 0; count < TAP_SCROLLS; count += 1) {
        const from = await this.#scrollRow(row);
        if (from === 'none') return undefined;
        if (from === 'end') break;
        start ??= from;
        const found = pick(await this.#rest.calm());
        if (found) return found;
      }
      if (start) await this.#scrollRow(row, start);
    }
    return undefined;
  }

  async #read() {
    const nameIn = ({ id, text }) => `${id} ${text}`;
    const known = new Set();
    const freshIn = ({ items }) => {
      const shown = items.filter(({ place }) => place === '');
      const fresh = new Set(shown.filter((item) => !known.has(nameIn(item)) && known.add(nameIn(item))));
      const cards = new Set([...fresh].flatMap(({ kind, value }) => (kind === 'text' && value ? [value] : [])));
      return shown.filter((item) => fresh.has(item) || (item.kind === 'text' && cards.has(item.value)));
    };
    const rest = { down: this.#screen.items.filter(({ web, place }) => web && place === 'off').map((item) => ({ ...item, place: '' })), up: [] };
    const unread = [];
    for (const [way, back] of [['down', 'up'], ['up', 'down']]) {
      let start;
      let last = this.#screen;
      let page = 1;
      freshIn(last);
      for (; page < MOST_PAGES && last.further.includes(way); page += 1) {
        const from = await this.#scrollOnce(way);
        if (STUCK.has(from)) break;
        start ??= from;
        last = await this.#rest.calm(true);
        rest[way].splice(way === 'up' ? 0 : rest[way].length, 0, ...freshIn(last).map((item) => Object.assign(item, { order: undefined })));
      }
      if (page === MOST_PAGES && last.further.includes(way)) unread.push(way);
      if (start) await this.#scrollOnce(back, start);
      if (start) await this.#settle();
    }
    const { further } = this.#screen;
    return { ...this.#screen, above: rest.up, below: rest.down, further: [...unread, ...(further.includes('sideways') ? ['sideways'] : [])].join(' and ') };
  }

  async #scrollTo(wanted) {
    if (await this.#turnTo(wanted)) return;
    const found = await this.#seek(({ items }) => choose(items, wanted).item, MAX_SCROLLS);
    if (!found) throw this.#problem('scrolling to both ends did not bring up that text.');
    if (found.place !== '') await this.#reveal(found);
  }

  async #swipe(direction, start, { width, height, items }, grips) {
    const along = direction === 'left' || direction === 'right' ? { x: Math.round(width * 0.6), y: 0 } : { x: 0, y: Math.round(height * 0.5) };
    const sign = direction === 'left' || direction === 'up' ? -1 : 1;
    const toEdge = ({ x, y }) => ({ left: { x: -x, y: 0 }, right: { x: width - x, y: 0 }, up: { x: 0, y: -y }, down: { x: 0, y: height - y } })[direction];
    const drag = (at, by = { x: along.x * sign, y: along.y * sign }) => this.#touchAt('drag', at, by);
    if (!start) return drag(offset({ x: Math.round(width / 2), y: Math.round(height / 2) }));
    const point = pointOf(start);
    if (point) {
      const by = toEdge(point);
      const end = { x: Math.min(width - EDGE, Math.max(EDGE, point.x + by.x)), y: Math.min(height - EDGE, Math.max(EDGE, point.y + by.y)) };
      return (await this.#touchNative('drag', point, end)) || drag(offset(point), by);
    }
    if (grips.has(start) && !choose(items, start).item) return drag(offset(grips.get(start)));
    const { item } = await this.#untilHeld(start, ({ item }) => drag(placeOf(item), isHandle(item) ? toEdge(item) : undefined), isHandle);
    grips.set(start, item);
  }
}

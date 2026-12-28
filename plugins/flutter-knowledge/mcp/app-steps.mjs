import { setTimeout as sleep } from 'node:timers/promises';
import { followsUp, isFake } from './app-fakes.mjs';
import { AppFit } from './app-fit.mjs';
import { AppMatch } from './app-match.mjs';
import { AppRest } from './app-rest.mjs';
import { WALK, nameOf, quoted } from './app-screen.mjs';
import { dart } from './live-app.mjs';
import { PhoneScreen } from './phone-screen.mjs';
import { readRecord } from './project.mjs';
import { NEXT_STEP, STATES } from './step-text.mjs';

const TARGET_WAIT = 5000;
const GIVE_UP = 700;
const PACE = 60;
const RETRY_WAIT = 10000;
const STUCK_AFTER = 2000;
const TOAST_WAIT = 4000;
const ANSWER_WAIT = 3000;
const WINDOW_WAIT = 5000;
const CLOSE_WAIT = 2000;
const TRIES = 4;
const MAX_SCROLLS = 40;
const TAP_SCROLLS = 10;
const SCROLL_AFTER = 1000;
const FORMS =
  '`tap <text>`, `tap <x>,<y>`, `enter <field>: <text>`, `submit`, `scroll to <text>`, `scroll down`, `swipe left <text>`, `hold <text>`, `back`, `reopen`, `look`, `fit`, `match <design.png>`, `states <path>: <step>` or `fake <path>: <reply>`';
const PULL = 'A pull works only on something that scrolls, so a short or empty screen needs `AlwaysScrollableScrollPhysics`.';
const MORE_WORDS = 2;
const MAX_FIELDS = 8;

const TOUCHED = new Set(['field', 'switch', 'checkbox', 'radio', 'native']);

const FIELDS = `
  final fields = <EditableTextState>[];
  void visit(Element element) {
    if (element is StatefulElement && element.state is EditableTextState) fields.add(element.state as EditableTextState);
    element.debugVisitOnstageChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
`;

const SUBMIT = `() {
  ${FIELDS}
  final focused = fields.where((field) => field.widget.focusNode.hasFocus);
  if (focused.isEmpty) return 'none';
  final action = focused.first.widget.textInputAction ?? TextInputAction.done;
  Future(() => action).then(focused.first.performAction);
  return '';
}()`;

const BACK = `() {
  var open = false;
  void visit(Element element) {
    if (element is StatefulElement && element.state.runtimeType.toString() == 'NavigatorState') open = open || (element.state as dynamic).canPop() == true;
    element.debugVisitOnstageChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  if (open) Timer.run(WidgetsBinding.instance.handlePopRoute);
  return open ? '' : 'none';
}()`;

const ROUTES = `() {
  final routes = <int>[];
  void visit(Element element) {
    if (element is StatefulElement && element.state.runtimeType.toString() == 'NavigatorState') {
      (element.state as dynamic).popUntil((Object? route) {
        routes.add(identityHashCode(route));
        return true;
      });
    }
    element.debugVisitOnstageChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  return routes.join(',');
}()`;

const clearing = (kept) => `() {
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
  for (final messenger in messengers) Timer.run(messenger.clearSnackBars);
  return shown ? '' : 'none';
}()`;

const CLEAR = clearing([]);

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

const offset = ({ x, y }) => `Offset(${x}, ${y})`;
const placeOf = ({ id, text }) => `place(${id}, ${dart(text)})`;

const touch = (events) => ({
  source: `(dynamic Function() place, [Offset by = Offset.zero]) {
  final Offset? seen = place();
  if (seen == null) return 'gone';
  final binding = WidgetsBinding.instance;
  final id = binding.renderViews.first.flutterView.viewId;
  Timer.run(() {
    final Offset at = place() ?? seen;
    Stream<PointerEvent>.fromIterable([${events}]).listen(binding.handlePointerEvent);
  });
  return '';
}`,
});

const DOWN = 'PointerDownEvent(viewId: id, pointer: 90001, position: at)';
const UP = 'PointerUpEvent(viewId: id, pointer: 90001, position: at)';

const TOUCHES = {
  tap: touch(`${DOWN}, ${UP}`),
  press: touch(DOWN),
  release: touch(UP),
  drag: touch(`
    ${DOWN},
    for (var step = 1; step <= 12; step++)
      PointerMoveEvent(viewId: id, pointer: 90001, position: at + by * (step / 12), delta: by / 12, timeStamp: Duration(milliseconds: step * 16)),
    PointerUpEvent(viewId: id, pointer: 90001, position: at + by, timeStamp: const Duration(milliseconds: 200))`),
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

const REVEAL = {
  source: `(int id, String text) {
  ${FIND}
  if (index < 0) return 'gone';
  final box = elements[index].findRenderObject()!;
  for (var area = Scrollable.maybeOf(elements[index]); area != null; area = Scrollable.maybeOf(area.context)) {
    final position = area.position;
    final viewport = RenderAbstractViewport.maybeOf(area.context.findRenderObject() == null ? null : box);
    if (viewport == null || !position.hasContentDimensions) continue;
    final target = viewport.getOffsetToReveal(box, 0.5).offset.clamp(position.minScrollExtent, position.maxScrollExtent).toDouble();
    Future(() => target).then(position.jumpTo);
    break;
  }
  return '';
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
  source: `(AxisDirection direction) {
  ${WALK}
  final horizontal = axisDirectionToAxis(direction) == Axis.horizontal;
  ScrollableState? best;
  var size = 0.0;
  void seek(Element element) {
    if (element.widget is EditableText) return;
    if (element is StatefulElement && element.state is ScrollableState) {
      final state = element.state as ScrollableState;
      final box = element.findRenderObject();
      final fits = (axisDirectionToAxis(state.axisDirection) == Axis.horizontal) == horizontal;
      if (fits && box is RenderBox && box.hasSize && state.position.hasContentDimensions && state.position.maxScrollExtent > state.position.minScrollExtent) {
        final area = areaOf(box).intersect(screen);
        if (area.width > 0 && area.height > 0 && area.width * area.height > size && reachable(box, area.center)) {
          best = state;
          size = area.width * area.height;
        }
      }
    }
    element.debugVisitOnstageChildren(seek);
  }
  seek(binding.rootElement!);
  final position = best?.position;
  if (position == null) return 'none';
  final toEnd = best!.axisDirection == direction;
  final part = position.runtimeType.toString().contains('Page') ? 1.0 : 0.8;
  final target = (position.pixels + position.viewportDimension * part * (toEnd ? 1 : -1)).clamp(position.minScrollExtent, position.maxScrollExtent).toDouble();
  if (target == position.pixels) return 'end';
  Future(() => target).then(position.jumpTo);
  return '';
}`,
};

export const AT_START = 'At the start';
const LOOKS = /^look$/i;
const FITS = /^fit(?:\s+([1-3](?:\.\d+)?)x?)?$/i;
const isStates = (step) => /^states\b/i.test(step);
const isMatch = (step) => /^match\b/i.test(step);
const isAlone = (step) => isStates(step) || isMatch(step) || FITS.test(step);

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
  const taken = part.filter((step) => !LOOKS.test(step)).map((step) => `\`${step.length > 60 ? `${step.slice(0, 60)}…` : step}\``);
  if (taken.length > 0) return `After ${taken.join(', ')}`;
  return first ? AT_START : 'Now';
}

const wordsOf = (text) => ` ${(plain(text).match(/[\p{L}\p{M}\p{N}]+/gu) ?? []).join(' ')} `;

const plain = (text) => text.replace(/[\u200e\u200f\u2066-\u2069\u0640\u064b-\u065f\u0670]/g, '').toLowerCase().replace(/\s+/g, ' ').replace(/^["'`]|["'`]$/g, '').replace(/:$/, '').trim();

function holds(shown, text) {
  return new RegExp(`(?<![\\p{L}\\p{M}\\p{N}])${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{M}\\p{N}])`, 'u').test(shown);
}

const PRODUCTION = /(?:(?<![A-Za-z])(?:prod|PROD)|Prod)(?!uct(?!ion))/;
const AS_PRINTED = /^(?:(?:icon|label|image|text|button|field|switch|checkbox|radio)\s+(?=\S)|after\s+(?="))/i;
const NUMBER = /^\s*#?(\d+)\s*$/;

function takesTouches({ kind, marks }) {
  return TOUCHED.has(kind) || marks.includes('button') || marks.includes('link');
}

function choose(items, wanted, toTouch = false) {
  const [, name, count] = /^(.*?)(?:\s+#(\d+))?$/s.exec(wanted.trim());
  const text = plain(name);
  const equal = items.filter((item) => plain(item.text) === text);
  const parts = items.filter((item) => holds(plain(item.text), text));
  const words = wordsOf(name);
  const same = [equal, parts].find(({ length }) => length > 0) ?? items.filter((item) => words.trim() && wordsOf(item.text).includes(words));
  const seen = same.filter(({ place }) => place === '');
  const free = [...seen, ...same.filter(({ place }) => place === 'off')];
  const found = free.length > 0 ? free : same;
  if (found.length === 0 && AS_PRINTED.test(name)) return choose(items, wanted.trim().replace(AS_PRINTED, ''), toTouch);
  const counted = found[count - 1] ?? free.find((item) => item === same[count - 1]);
  const touched = toTouch ? found.filter(takesTouches) : [];
  const picked = touched.length > 0 ? touched : found;
  return {
    item: count ? counted : picked[0],
    count: count ? 0 : picked.filter(({ place }) => place === '').length || picked.length,
    next: found.indexOf(picked[1]) + 1,
    name: name.trim().replace(/^["'`]|["'`]$/g, ''),
    exact: equal.length > 0,
  };
}

function namesInPart(title, wanted) {
  const [whole, part] = [wordsOf(title), wordsOf(wanted)];
  return part.trim() !== '' && whole.startsWith(part) && whole.slice(part.length).trim().split(' ').length <= MORE_WORDS;
}

function chooseField(items, wanted) {
  const fields = items.filter(({ order }) => order !== undefined);
  const [, number] = NUMBER.exec(wanted) ?? [];
  if (number) return { field: fields[number - 1] };
  const own = choose(fields.map((field) => ({ ...field, text: field.text || (field.title ?? '') })), wanted);
  const titled = fields.find(({ title }) => title && plain(title) === plain(wanted));
  if (own.item && (own.exact || !titled)) return { field: items[own.item.index] };
  if (titled) return { field: titled };
  const near = fields.find(({ title }) => title && namesInPart(title, wanted));
  if (near) return { field: near, guessed: true };
  const { item: above, exact } = choose(items.filter(({ kind, under }) => kind !== 'field' && !under), wanted);
  const field = exact && above ? fields.find(({ index }) => index > above.index) : undefined;
  return { field, guessed: field && items.slice(above.index + 1, field.index).some(({ kind, text }) => kind === 'text' && /\p{L}/u.test(text)) };
}

function isIdle({ exact, holds, expects, due }, rest) {
  return exact && !holds && !expects && !due.some((wait) => wait < rest);
}

function nothingComes(screen, rest) {
  return isIdle(screen, rest) && !screen.items.some(({ kind }) => kind === 'progress indicator');
}

function isAway({ phase }) {
  return !['resumed', 'null', undefined].includes(phase);
}

function callName(call) {
  const name = call.split('/').at(-1);
  return name.includes('#') ? name : name.split('.').slice(-2).join('.');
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
  #rest;
  #phone;
  #screen;
  #faster;
  #count = 0;
  #unsent;
  notes = [];

  constructor(live, app, requests, fakes, root) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    this.#fakes = fakes;
    this.#root = root;
    this.#rest = new AppRest(live, app, requests);
    this.#phone = new PhoneScreen(live, app);
  }

  async start(hurry) {
    const { at } = await this.#rest.look();
    if (hurry) this.#faster = (await this.#live.run(this.#app, FASTER)).id;
    this.#screen = await this.#rest.calm();
    return { ...this.#screen, at: at || this.#screen.at };
  }

  async stop() {
    const state = this.#faster;
    this.#faster = undefined;
    if (state) await this.#live.evaluate(this.#app, `() { state(); return ''; }()`, { scope: { state } }).catch(() => {});
  }

  async *run(steps) {
    const window = await this.#windowBefore();
    if (window) {
      const none = steps.some((step) => !LOOKS.test(step)) ? ' None of the steps was taken.' : '';
      yield { screen: this.#screen, window, problem: `${this.#aboutWindow(window)}${none}` };
      return;
    }
    if (steps.length === 0) yield { screen: this.#screen };
    try {
      const parts = inParts(steps).filter(({ length }) => length > 0);
      for (const [index, part] of parts.entries()) {
        if (isAlone(part[0])) {
          this.#count += 1;
          yield* isStates(part[0]) ? this.#states(part[0]) : isMatch(part[0]) ? this.#match(part[0]) : this.#fit(part[0]);
          continue;
        }
        for (const step of part) {
          this.#count += 1;
          await this.#take(step);
          if (!LOOKS.test(step)) this.#unsent = undefined;
        }
        const quiet = !part.every((step) => LOOKS.test(step));
        if (part.some((step) => LOOKS.test(step)) || !isMatch(parts[index + 1]?.[0] ?? '')) yield this.#show(titleOf(part, this.#count === part.length), { quiet });
      }
    } catch (error) {
      if (!error.step) throw error;
      const rest = steps.length - this.#count;
      const unsent = this.#unsent ? ` \`states\` never sends a change, so the app is still on that screen. To go on from there, take \`${this.#unsent}\` itself first.` : '';
      const skipped = rest > 0 ? ` The ${rest === 1 ? 'step' : `${rest} steps`} after it did not run.` : '';
      if (error.window) {
        yield { screen: this.#screen, window: error.window, problem: `After step ${this.#count}, \`${steps[this.#count - 1]}\`: ${error.message}${skipped}` };
        return;
      }
      yield { screen: await this.#rest.calm(), problem: `Step ${this.#count}, \`${steps[this.#count - 1]}\`: ${error.message}${unsent}${skipped}` };
    }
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
      const since = Date.now();
      let found = await this.#fakes.latest();
      while (!found && Date.now() - since < TARGET_WAIT) {
        await sleep(200);
        found = await this.#fakes.latest();
      }
      if (found) return found;
      const sent = await this.#requests.since();
      const pulled = /^swipe\s+down\b/i.test(steps.at(-1)) && ` ${PULL}`;
      const others = [...new Set(sent.filter(({ id }) => !before.has(id)).map(({ method, uri }) => `\`${method} ${new URL(uri).pathname}\``))];
      const hint = others.length > 0 ? ` It sent ${others.join(', ')}: name that one, with \`*\` for an id.` : pulled || (afresh && ` It may keep what it loaded. Try ${afresh}.`);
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
      const first = await this.#show(`\`${request}\`, offline`, { quiet: true });
      lost = refused && !problem;
      if (lost) yield first;
      await messageGone();
    }
    const { method } = await answer('loading');
    const loading = await this.#show(`\`${request}\`, loading`, { quiet: true });
    yield loading;
    const seen = JSON.stringify(loading.screen.items);
    const waiting = seen === start.items ? '' : seen;
    const show = async (state) => {
      const start = Date.now();
      const isStuck = (screen, rest) => RETRY_WAIT - rest > STUCK_AFTER && isIdle(screen, rest);
      const shown = await this.#show(`\`${request}\`, ${state}`, { quiet: !waiting || state === end, ready: (items) => items !== waiting, wait: RETRY_WAIT, isStuck });
      if (JSON.stringify(shown.screen.items) === waiting) {
        const why = Date.now() - start < RETRY_WAIT ? ', with no request, timer or call to the phone under way that could end it' : '';
        this.notes.push(`\`${request}\`, ${state}: the screen still shows its loading state after ${Math.round((Date.now() - start) / 1000)} seconds${why}.`);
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

  async *#fit(step) {
    const [, text] = FITS.exec(step);
    const fit = new AppFit(this.#live, this.#app);
    try {
      for await (const view of fit.views(text && Number(text))) yield { ...view, ...(await this.#show(view.title)), aside: true };
    } finally {
      await fit.stop();
      this.#screen = await this.#rest.calm();
    }
  }

  async *#match(step) {
    const match = new AppMatch(this.#live, this.#app, this.#root);
    const phone = await this.#faked(async () => match.phone(step));
    const fit = new AppFit(this.#live, this.#app);
    if (phone.texts.length > 0 && (await this.#clear(clearing(phone.texts.map(({ text }) => text))))) this.notes.push(`A snackbar was showing before \`match ${phone.path}\`. The design has none there, so this closed it.`);
    try {
      await fit.resize(phone);
      await this.#show('');
      await match.hideBanner();
      const { screen } = await this.#show('');
      const { compared } = await match.report(phone);
      yield { title: `\`match ${phone.path}\``, screen, aside: true, compared };
    } finally {
      await match.stop();
      await fit.stop();
      this.#screen = await this.#rest.calm();
    }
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

  async #look(quiet) {
    const seen = await this.#rest.calm(quiet);
    this.#screen = seen;
    await this.#watch(seen);
    if (this.#screen !== seen) this.#screen = await this.#rest.calm(quiet);
  }

  async #take(step, grips) {
    if (LOOKS.test(step)) return;
    const before = this.#screen;
    await this.#act(step, before, grips);
    await this.#settle();
    await this.#watch(before);
  }

  async #watch(before) {
    const { asks = [], calls, items } = this.#screen;
    const isSilent = calls > before.calls && JSON.stringify(items) === JSON.stringify(before.items);
    if (asks.length === 0 && !isSilent && !isAway(this.#screen)) return;
    const window = await this.#window();
    if (window) throw Object.assign(new Error(this.#aboutWindow(window)), { step: true, window });
  }

  async #window() {
    let window = await this.#phone.window(this.#screen);
    for (const start = Date.now(); !window && this.#screen.asks?.length > 0 && Date.now() - start < WINDOW_WAIT; ) {
      await sleep(PACE);
      const { asked } = await this.#rest.look();
      if (!this.#screen.asks.some((call) => asked.includes(call))) await this.#settle();
      window = await this.#phone.window(this.#screen);
    }
    const { asks = [] } = this.#screen;
    if (!window && asks.length > 0) this.notes.push(`The app waits for the phone to answer ${asks.map((call) => `\`${callName(call)}\``).join(', ')}. When that opened a window of the phone, these steps can't reach it.`);
    return window;
  }

  async #windowBefore() {
    const { known } = this.#app;
    if (known.window === null && !this.#screen.asks?.length && !isAway(this.#screen)) return null;
    let window = await this.#window();
    for (const start = Date.now(); window && this.#phone.isSame(window, known.shown, this.#screen) && Date.now() - start < CLOSE_WAIT; ) window = await this.#window();
    if (window) return window;
    const isOpen = () => this.#screen.asked.some((call) => known.window?.includes(call));
    for (const start = Date.now(); isOpen() && Date.now() - start < ANSWER_WAIT; ) this.#screen = await this.#rest.calm();
    known.window = null;
    return null;
  }

  #aboutWindow({ device, cells }) {
    const calls = this.#screen.asked.map((call) => `\`${callName(call)}\``);
    Object.assign(this.#app.known, { window: this.#screen.asked, shown: cells });
    return `iOS shows a window over the app${calls.length > 0 ? ` for ${calls.join(', ')}` : ''}, which these steps can't reach. Answer it with the simulator's own control (device ${device}), then go on here without a pause: the call waits for the app.`;
  }

  #act(step, screen, grips = new Map()) {
    if (/^wait\b/i.test(step)) return undefined;
    if (isFake(step)) return this.#fake(step).then(() => this.#clear());
    const [, x, y] = /^tap\s+(?:at\s+)?(\d+)\s*,\s*(\d+)$/i.exec(step) ?? [];
    if (x) return this.#touchAt('tap', offset({ x, y }));
    const [, field, text = ''] = /^enter\s+(.+?):(?:\s(.*))?$/is.exec(step) ?? [];
    if (field) return this.#enter(field, text);
    const [, target] = /^scroll to\s+(.+)$/is.exec(step) ?? [];
    if (target) return this.#scrollTo(target);
    const [, way] = /^scroll\s+(up|down|left|right)$/i.exec(step) ?? [];
    if (way) return this.#scroll(way.toLowerCase());
    const [, side, start] = /^swipe\s+(up|down|left|right)(?:\s+(.+))?$/is.exec(step) ?? [];
    if (side) return this.#swipe(side.toLowerCase(), start, screen, grips);
    const [, verb, name] = /^(tap|hold)\s+(.+)$/is.exec(step) ?? [];
    if (name) return this.#touch(name, step, verb.toLowerCase() === 'hold');
    if (/^submit$/i.test(step)) return this.#do(SUBMIT, 'no field has the focus.');
    if (/^back$/i.test(step)) return this.#back();
    if (/^(?:run|fresh)\b/i.test(step)) throw this.#problem('it starts the app, so it has to be the first step.');
    if (/^reopen$/i.test(step)) return this.#do(REOPEN, 'this app does not show one plain widget tree, so only `hot_restart` starts it again.');
    throw this.#problem(`it is not a step this tool knows. The steps are ${FORMS}.`);
  }

  async #back() {
    if ((await this.#do(BACK)) === 'none') this.notes.push('`back` did nothing: this is the first screen.');
  }

  #problem(message) {
    return Object.assign(new Error(message), { step: true });
  }

  async #fake(step) {
    const known = (await this.#requests.since()).map(({ id }) => id);
    return this.#faked(() => this.#fakes.set(step, known));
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

  #touchAt(how, at, by) {
    const needed = Object.entries({ place: PLACE, word: WORD }).filter(([name]) => at.includes(`${name}(`));
    return this.#live.using(this.#app, { [how]: TOUCHES[how], ...Object.fromEntries(needed) }, `${how}(${[`() => ${at}`, by && offset(by)].filter(Boolean).join(', ')})`);
  }

  async #untilHeld(wanted, act) {
    for (let left = TRIES; left > 0; left -= 1) {
      const found = await this.#reach(wanted);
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

  async #reach(wanted) {
    const pick = ({ items }) => {
      const found = choose(items, wanted, true);
      return found.item && found;
    };
    let { found, further, items } = await this.#await(pick);
    if (!found && further && (await this.#seek(pick, TAP_SCROLLS))) found = pick(await this.#rest.calm());
    if (!found) {
      const [, name] = /^(.+?)\s+#\d+$/s.exec(wanted) ?? [];
      const others = name ? choose(items, name).count : 0;
      if (others > 0) throw this.#problem(`only ${others === 1 ? 'one thing matches' : `${others} things match`} \`${name}\`.`);
      throw this.#problem(`nothing on the screen has that text${further ? ', and scrolling did not bring it up' : ''}.`);
    }
    if (found.item.place !== '') {
      await this.#reveal(found.item);
      found = pick(await this.#rest.calm()) ?? found;
    }
    if (found.item.place === 'covered' && (await this.#do(CLEAR)) !== 'none') {
      await this.#settle();
      this.notes.push(`A snackbar covered ${quoted(found.item.text)}, so this closed it first.`);
      found = pick(this.#screen) ?? found;
    }
    if (found.item.place !== '') throw this.#problem('something covers it, or it takes no touches.');
    return found;
  }

  async #touch(wanted, step, hold) {
    const { item, count, next, exact } = await this.#untilHeld(wanted, (found) => this.#press(found, hold));
    if (!exact) this.notes.push(`\`${step}\` used ${quoted(item.text)}.`);
    if (count > 1) this.notes.push(`${count} things match \`${step}\`; it used the first. Add #${next} for the next.`);
    if (item.marks.includes('disabled')) this.notes.push(`${quoted(item.text)} is disabled.`);
  }

  async #press({ item, name, exact }, hold) {
    if (item.kind.startsWith('native')) return this.#pressNative(item);
    const at = `${!exact && item.kind === 'text' ? `word(${item.id}, ${dart(item.text)}, ${dart(name.toLowerCase())}) ?? ` : ''}${placeOf(item)}`;
    const answer = await this.#touchAt(hold ? 'press' : 'tap', at);
    if (!hold || answer === 'gone') return answer;
    await sleep(700);
    return this.#touchAt('release', `${at} ?? ${offset(item)}`);
  }

  async #pressNative({ id, text }) {
    const pressed = await this.#live.using(this.#app, { native: NATIVE }, `native(${id}, ${dart(text)})`);
    if (pressed === 'none') throw this.#problem('the phone draws it, not Flutter, so only a tool that controls the simulator itself can touch it.');
    const { known } = this.#app;
    if (!known.pressed && pressed !== 'gone') this.notes.push(`The phone draws ${quoted(text)}, not Flutter, so this called what its widget does for a tap.`);
    known.pressed ||= pressed !== 'gone';
    return pressed;
  }

  #reveal({ id, text }) {
    return this.#live.using(this.#app, { reveal: REVEAL }, `reveal(${id}, ${dart(text)})`);
  }

  async #enter(wanted, text) {
    for (let left = TRIES; left > 0; left -= 1) {
      const { field, guessed } = await this.#field(wanted);
      const { id, value } = field;
      const type = (given) => this.#live.using(this.#app, { enter: ENTER }, `enter(${id}, ${dart(given)})`);
      if (text && value === text) {
        await type('');
        await this.#rest.calm();
      }
      if ((await type(text)) === 'gone') continue;
      if (guessed) this.notes.push(`\`enter ${wanted}\` used the field ${nameOf(field)}.`);
      return;
    }
    throw this.#problem('the field went away each time before the text got there.');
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
      const names = fields.slice(0, MAX_FIELDS).map(nameOf).join(', ');
      throw this.#problem(`${why}.${names && ` ${fields.length === 1 ? 'The field there is' : 'The fields there are'} ${names}${fields.length > MAX_FIELDS ? '…' : ''}.`}`);
    }
    const { marks } = chosen.field;
    if (marks.includes('read-only')) throw this.#problem('this field is read-only. Tap it instead.');
    if (marks.includes('obscured') && (await this.#isForProduction())) throw this.#problem('this field hides what is typed, and this is the app for production, so it is for the user to fill in.');
    return chosen;
  }

  async #isForProduction() {
    const { uri, args = [] } = readRecord(this.#root, 'launch');
    const flavor = await this.#live.repeat(this.#app, FLAVOR).catch(() => '');
    return [this.#app.main, flavor, ...(uri === this.#app.uri ? args : [])].some((name) => PRODUCTION.test(name));
  }

  #scrollOnce(direction) {
    return this.#live.using(this.#app, { scroll: SCROLL }, `scroll(AxisDirection.${direction})`);
  }

  async #scroll(direction) {
    const answer = await this.#scrollOnce(direction);
    if (answer) this.notes.push(`\`scroll ${direction}\` did nothing: ${answer === 'end' ? 'it is already at the end' : 'nothing on the screen scrolls that way'}.`);
  }

  async #seek(pick, most) {
    let found = pick(await this.#rest.calm());
    for (const direction of found ? [] : ['down', 'up']) {
      for (let count = 0; !found && count < most; count += 1) {
        const answer = await this.#scrollOnce(direction);
        found = pick(await this.#rest.calm());
        if (answer) break;
      }
    }
    return found;
  }

  async #scrollTo(wanted) {
    const found = await this.#seek(({ items }) => choose(items, wanted).item, MAX_SCROLLS);
    if (!found) throw this.#problem('scrolling to both ends did not bring up that text.');
    if (found.place !== '') await this.#reveal(found);
  }

  async #swipe(direction, start, { width, height, items }, grips) {
    const along = direction === 'left' || direction === 'right' ? { x: Math.round(width * 0.6), y: 0 } : { x: 0, y: Math.round(height * 0.5) };
    const sign = direction === 'left' || direction === 'up' ? -1 : 1;
    const drag = (at) => this.#touchAt('drag', at, { x: along.x * sign, y: along.y * sign });
    if (!start) return drag(offset({ x: Math.round(width / 2), y: Math.round(height / 2) }));
    if (grips.has(start) && !choose(items, start).item) return drag(offset(grips.get(start)));
    const { item } = await this.#untilHeld(start, (found) => drag(placeOf(found.item)));
    grips.set(start, item);
  }
}

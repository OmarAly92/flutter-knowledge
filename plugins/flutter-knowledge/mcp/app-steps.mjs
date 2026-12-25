import { setTimeout as sleep } from 'node:timers/promises';
import { followsUp, isFake } from './app-fakes.mjs';
import { AppFit } from './app-fit.mjs';
import { AppMatch } from './app-match.mjs';
import { LOOK, WALK, quoted, readScreen } from './app-screen.mjs';
import { dart } from './live-app.mjs';

const TARGET_WAIT = 5000;
const CALM_WAIT = 4000;
const REQUEST_WAIT = 10000;
const SAME_FOR = 1000;
const DEBOUNCE = 600;
const RETRY_WAIT = 10000;
const TOAST_WAIT = 4000;
const MAX_SCROLLS = 40;
const TAP_SCROLLS = 10;
const SCROLL_AFTER = 1000;
const FORMS =
  '`tap <text>`, `tap <x>,<y>`, `enter <field>: <text>`, `submit`, `scroll to <text>`, `scroll down`, `swipe left <text>`, `hold <text>`, `back`, `reopen`, `look`, `fit`, `match <design.png>`, `states <path>: <step>` or `fake <path>: <reply>`';
const STATES = /^states\s+((?:\w+\s+)?\S+?):\s+(.+)$/is;
const PULL = 'A pull works only on something that scrolls, so a short or empty screen needs `AlwaysScrollableScrollPhysics`.';
const NEXT_STEP = /(?:\s*(?:[,;>→]|->)\s*(?:then\s+)?|\s+(?:and\s+)?then\s+)(?=(?:tap|enter|submit|scroll|swipe|hold|back|reopen)\b)/i;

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

const REPEATED = new Set([BACK, ROUTES, CLEAR]);

const offset = ({ x, y }) => `Offset(${x}, ${y})`;

const touching = (events) => `() {
  final binding = WidgetsBinding.instance;
  final id = binding.renderViews.first.flutterView.viewId;
  final events = Stream<PointerEvent>.fromIterable([${events}]).listen(binding.handlePointerEvent);
  events.pause();
  Timer.run(events.resume);
  return '';
}()`;

const down = (at) => `PointerDownEvent(viewId: id, pointer: 90001, position: ${offset(at)})`;
const up = (at) => `PointerUpEvent(viewId: id, pointer: 90001, position: ${offset(at)})`;

const dragging = (from, by) =>
  touching(`
    ${down(from)},
    for (var step = 1; step <= 12; step++)
      PointerMoveEvent(viewId: id, pointer: 90001, position: ${offset(from)} + ${offset(by)} * (step / 12), delta: ${offset(by)} / 12, timeStamp: Duration(milliseconds: step * 16)),
    PointerUpEvent(viewId: id, pointer: 90001, position: ${offset(from)} + ${offset(by)}, timeStamp: const Duration(milliseconds: 200))`);

const revealing = (index) => `() {
  ${WALK}
  final box = elements[${index}].findRenderObject()!;
  for (var area = Scrollable.maybeOf(elements[${index}]); area != null; area = Scrollable.maybeOf(area.context)) {
    final position = area.position;
    final viewport = RenderAbstractViewport.maybeOf(area.context.findRenderObject() == null ? null : box);
    if (viewport == null || !position.hasContentDimensions) continue;
    final target = viewport.getOffsetToReveal(box, 0.5).offset.clamp(position.minScrollExtent, position.maxScrollExtent).toDouble();
    Future(() => target).then(position.jumpTo);
    break;
  }
  return '';
}()`;

const pointing = (index, text) => `() {
  ${WALK}
  final paragraph = elements[${index}].findRenderObject();
  if (paragraph is! RenderParagraph) return '';
  final start = paragraph.text.toPlainText().toLowerCase().indexOf(${dart(text.toLowerCase())});
  if (start < 0) return '';
  final boxes = paragraph.getBoxesForSelection(TextSelection(baseOffset: start, extentOffset: start + ${text.length}));
  if (boxes.isEmpty) return '';
  final at = paragraph.localToGlobal(boxes.first.toRect().center);
  return '\${at.dx.round()},\${at.dy.round()}';
}()`;

const entering = (index, text) => `() {
  ${FIELDS}
  final field = fields[${index}];
  BuildContext? inside;
  void seek(Element element) {
    if (inside == null && element.widget is Actions) element.visitChildren((child) => inside = child);
    if (inside == null) element.visitChildren(seek);
  }
  (field.context as Element).visitChildren(seek);
  final old = field.textEditingValue.text;
  final change = ReplaceTextIntent(
    TextEditingValue(text: old, selection: TextSelection.collapsed(offset: old.length)),
    ${dart(text)},
    TextRange(start: 0, end: old.length),
    SelectionChangedCause.keyboard,
  );
  Timer.run(field.requestKeyboard);
  Future(() => change).then(Actions.find<ReplaceTextIntent>(inside!).invoke);
  return '';
}()`;

const scrolling = (direction) => `() {
  ${WALK}
  const horizontal = ${direction === 'left' || direction === 'right'};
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
  final toEnd = best!.axisDirection == AxisDirection.${direction};
  final part = position.runtimeType.toString().contains('Page') ? 1.0 : 0.8;
  final target = (position.pixels + position.viewportDimension * part * (toEnd ? 1 : -1)).clamp(position.minScrollExtent, position.maxScrollExtent).toDouble();
  if (target == position.pixels) return 'end';
  Future(() => target).then(position.jumpTo);
  return '';
}()`;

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

const plain = (text) => text.replace(/[\u200e\u200f\u2066-\u2069]/g, '').toLowerCase().replace(/\s+/g, ' ').replace(/^["'`]|["'`]$/g, '').replace(/:$/, '').trim();

function holds(shown, text) {
  return new RegExp(`(?<![\\p{L}\\p{M}\\p{N}])${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{M}\\p{N}])`, 'u').test(shown);
}

const AS_PRINTED = /^(?:icon|label|image|text|button|field|switch|checkbox|radio)\s+(?=\S)/i;

function choose(items, wanted) {
  const [, name, count] = /^(.*?)(?:\s+#(\d+))?$/s.exec(wanted.trim());
  const text = plain(name);
  const equal = items.filter((item) => plain(item.text) === text);
  const parts = items.filter((item) => holds(plain(item.text), text));
  const words = wordsOf(name);
  const same = [equal, parts].find(({ length }) => length > 0) ?? items.filter((item) => words.trim() && wordsOf(item.text).includes(words));
  const seen = same.filter(({ place }) => place === '');
  const free = [...seen, ...same.filter(({ place }) => place === 'off')];
  const found = free.length > 0 ? free : same;
  if (found.length === 0 && AS_PRINTED.test(name)) return choose(items, wanted.trim().replace(AS_PRINTED, ''));
  const counted = found[count - 1] ?? free.find((item) => item === same[count - 1]);
  return { item: count ? counted : found[0], count: count ? 0 : seen.length || found.length, name: name.trim().replace(/^["'`]|["'`]$/g, ''), exact: equal.length > 0 };
}

function chooseField(items, wanted) {
  const fields = items.filter(({ kind }) => kind === 'field').map((field, order) => ({ ...field, order }));
  const number = /^#?(\d+)$/.exec(wanted.trim())?.[1];
  if (number) return fields[number - 1];
  const named = choose(fields, wanted).item;
  if (named) return named;
  const title = choose(items.filter(({ kind }) => kind !== 'field'), wanted).item;
  return title && fields.find(({ index }) => index > title.index);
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
  #slow = new Set();
  #screen;
  #shown = '';
  #since = 0;
  #handled = 0;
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
  }

  async start(hurry) {
    const { at } = await this.#look();
    if (hurry) this.#faster = (await this.#live.run(this.#app, FASTER)).id;
    this.#screen = await this.#calm();
    return { ...this.#screen, at: at || this.#screen.at };
  }

  async stop() {
    const state = this.#faster;
    this.#faster = undefined;
    if (state) await this.#live.evaluate(this.#app, `() { state(); return ''; }()`, { scope: { state } }).catch(() => {});
  }

  async *run(steps) {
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
        if (!part.every((step) => LOOKS.test(step))) await this.#debounced();
        if (part.some((step) => LOOKS.test(step)) || !isMatch(parts[index + 1]?.[0] ?? '')) yield this.#show(titleOf(part, this.#count === part.length));
      }
    } catch (error) {
      if (!error.step) throw error;
      const rest = steps.length - this.#count;
      const unsent = this.#unsent ? ` \`states\` never sends a change, so the app is still on that screen. To go on from there, take \`${this.#unsent}\` itself first.` : '';
      const skipped = rest > 0 ? ` The ${rest === 1 ? 'step' : `${rest} steps`} after it did not run.` : '';
      yield { screen: await this.#calm(), problem: `Step ${this.#count}, \`${steps[this.#count - 1]}\`: ${error.message}${unsent}${skipped}` };
    }
  }

  async *#states(step) {
    const [, request, way] = STATES.exec(step) ?? [];
    if (!way) throw this.#problem('write it as `states /trips: tap Trips`, with the step that makes the app send that request, or `reopen` for the first screen.');
    const steps = way.split(NEXT_STEP);
    const grips = new Map();
    const returns = steps.some((taken) => /^(?:back|reopen)$/i.test(taken));
    const afresh = steps.some((taken) => /^reopen$/i.test(taken)) ? '' : `\`states ${request}: reopen then ${steps.filter((taken) => !/^back$/i.test(taken)).join(' then ')}\``;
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
        await this.#do(touching(`${down(now[0])}, ${up(now[0])}`));
        await this.#settle();
      }
    };
    const repeat = async () => {
      try {
        for (const taken of steps) await this.#take(taken, grips);
      } catch (error) {
        throw error.step && shown ? this.#problem(`it could not send the request again: ${error.message}${afresh && ` Try ${afresh}.`}`) : error;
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
    if (!(await this.#faked(() => this.#fakes.start()))) {
      await repeat();
      const since = Date.now();
      while (!(await this.#fakes.start()) && Date.now() - since < TARGET_WAIT) await sleep(200);
      await this.#settle();
    }
    const { method } = await answer('loading');
    await this.#debounced();
    const loading = await this.#show(`\`${request}\`, loading`);
    yield loading;
    const seen = JSON.stringify(loading.screen.items);
    const waiting = seen === start.items ? '' : seen;
    const show = async (state) => {
      if (!waiting || state === end) await this.#debounced();
      const shown = await this.#show(`\`${request}\`, ${state}`, (items) => items !== waiting, RETRY_WAIT);
      if (JSON.stringify(shown.screen.items) === waiting) this.notes.push(`\`${request}\`, ${state}: the screen still shows its loading state after ${RETRY_WAIT / 1000} seconds.`);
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
    if (method !== 'GET') {
      await this.#clear();
      await this.#until((items) => items === start.items, TOAST_WAIT);
    }
    await answer('offline');
    yield show('offline');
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
      this.#screen = await this.#calm();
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
      this.#screen = await this.#calm();
    }
  }

  async #clear(how = CLEAR) {
    const cleared = (await this.#do(how)) !== 'none';
    if (cleared) await this.#settle();
    return cleared;
  }

  async #settle() {
    this.#since = Date.now();
    this.#handled = 0;
    this.#screen = await this.#calm();
  }

  #debounced() {
    return sleep(Math.max(0, this.#handled + DEBOUNCE - Date.now()));
  }

  async #until(ready, wait) {
    const start = Date.now();
    while (!ready(JSON.stringify(this.#screen.items)) && Date.now() - start < wait) {
      await sleep(200);
      this.#screen = await this.#calm();
    }
  }

  async #show(title, ready = () => true, wait = 0) {
    this.#screen = await this.#calm();
    await this.#until(ready, wait);
    return { title, screen: this.#screen };
  }

  async #take(step, grips) {
    await this.#act(step, this.#screen, grips);
    await this.#settle();
  }

  #act(step, screen, grips = new Map()) {
    if (LOOKS.test(step) || /^wait\b/i.test(step)) return undefined;
    if (isFake(step)) return this.#fake(step).then(() => this.#clear());
    const [, x, y] = /^tap\s+(?:at\s+)?(\d+)\s*,\s*(\d+)$/i.exec(step) ?? [];
    if (x) return this.#do(touching(`${down({ x, y })}, ${up({ x, y })}`));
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

  async #look() {
    const screen = readScreen(await this.#live.repeat(this.#app, LOOK));
    this.#handled ||= Date.now();
    return screen;
  }

  async #calm() {
    const start = Date.now();
    for (;;) {
      await sleep(60);
      const screen = await this.#look();
      const waiting = (await this.#requests.pending()).filter((id) => !this.#slow.has(id));
      const now = Date.now();
      const shown = screen.items.map(({ text, place, value }) => `${text} ${place} ${value}`).join('\n');
      if (screen.drawn && shown !== this.#shown) [this.#shown, this.#since] = [shown, now];
      if (screen.drawn && waiting.length === 0 && (!screen.busy || now - this.#since > SAME_FOR || now - start > CALM_WAIT)) return screen;
      if (now - start > REQUEST_WAIT) {
        waiting.forEach((id) => this.#slow.add(id));
        return screen;
      }
    }
  }

  async #await(pick) {
    const start = Date.now();
    for (;;) {
      const screen = await this.#look();
      const found = pick(screen);
      if (found || Date.now() - start > (screen.further ? SCROLL_AFTER : TARGET_WAIT)) return { found, further: screen.further, items: screen.items };
      await sleep(200);
    }
  }

  async #reach(wanted) {
    const pick = ({ items }) => {
      const found = choose(items, wanted);
      return found.item && found;
    };
    let { found, further, items } = await this.#await(pick);
    if (!found && further && (await this.#seek(wanted, TAP_SCROLLS))) found = pick(await this.#calm());
    if (!found) {
      const [, name] = /^(.+?)\s+#\d+$/s.exec(wanted) ?? [];
      const others = name ? choose(items, name).count : 0;
      if (others > 0) throw this.#problem(`only ${others === 1 ? 'one thing matches' : `${others} things match`} \`${name}\`.`);
      throw this.#problem(`nothing on the screen has that text${further ? ', and scrolling did not bring it up' : ''}.`);
    }
    if (found.item.place !== '') {
      await this.#do(revealing(found.item.index));
      found = pick(await this.#calm()) ?? found;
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
    const { item, count, name, exact } = await this.#reach(wanted);
    const point = !exact && item.kind === 'text' ? /^(\d+),(\d+)$/.exec(await this.#do(pointing(item.index, name))) : null;
    const at = point ? { x: point[1], y: point[2] } : item;
    if (!exact) this.notes.push(`\`${step}\` used ${quoted(item.text)}.`);
    if (count > 1) this.notes.push(`${count} things match \`${step}\`; it used the first. Add #2 for the next.`);
    if (!hold) return this.#do(touching(`${down(at)}, ${up(at)}`));
    await this.#do(touching(down(at)));
    await sleep(700);
    return this.#do(touching(up(at)));
  }

  async #enter(wanted, text) {
    const { found: field, further } = await this.#await(({ items }) => chooseField(items, wanted));
    if (!field) throw this.#problem(`no field on the screen has that name.${further ? ` The screen scrolls further ${further}, so try \`scroll to ${wanted}\` before it.` : ''}`);
    if (field.marks.includes('obscured')) throw this.#problem('this field hides what is typed, so it is for the user to fill in.');
    if (field.marks.includes('read-only')) throw this.#problem('this field is read-only. Tap it instead.');
    if (text && field.value === text) {
      await this.#do(entering(field.order, ''));
      await this.#calm();
    }
    return this.#do(entering(field.order, text));
  }

  async #scroll(direction) {
    const answer = await this.#do(scrolling(direction));
    if (answer) this.notes.push(`\`scroll ${direction}\` did nothing: ${answer === 'end' ? 'it is already at the end' : 'nothing on the screen scrolls that way'}.`);
  }

  async #seek(wanted, most) {
    const visible = ({ items }) => choose(items, wanted).item;
    let found = visible(await this.#calm());
    for (const direction of found ? [] : ['down', 'up']) {
      for (let count = 0; !found && count < most; count += 1) {
        const answer = await this.#do(scrolling(direction));
        found = visible(await this.#calm());
        if (answer) break;
      }
    }
    return found;
  }

  async #scrollTo(wanted) {
    const found = await this.#seek(wanted, MAX_SCROLLS);
    if (!found) throw this.#problem('scrolling to both ends did not bring up that text.');
    if (found.place !== '') await this.#do(revealing(found.index));
  }

  async #swipe(direction, start, { width, height, items }, grips) {
    const gone = start && !choose(items, start).item && grips.get(start);
    const item = !start ? { x: Math.round(width / 2), y: Math.round(height / 2) } : gone || (await this.#reach(start)).item;
    grips.set(start, item);
    const along = direction === 'left' || direction === 'right' ? { x: Math.round(width * 0.6), y: 0 } : { x: 0, y: Math.round(height * 0.5) };
    const sign = direction === 'left' || direction === 'up' ? -1 : 1;
    return this.#do(dragging(item, { x: along.x * sign, y: along.y * sign }));
  }
}

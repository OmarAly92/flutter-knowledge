import { setTimeout as sleep } from 'node:timers/promises';
import { inParts, isFake, isStates } from './app-fakes.mjs';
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
const FORMS =
  '`tap <text>`, `tap <x>,<y>`, `enter <field>: <text>`, `submit`, `scroll to <text>`, `scroll down`, `swipe left <text>`, `hold <text>`, `back`, `reopen`, `states <path>: <step>` or `fake <path>: <reply>`';
const STATES = /^states\s+((?:\w+\s+)?\S+?):\s+(.+)$/is;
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

const CLEAR = `() {
  var shown = false;
  void visit(Element element) {
    shown = shown || element.widget.runtimeType.toString() == 'SnackBar';
    if (element is StatefulElement && element.state.runtimeType.toString() == 'ScaffoldMessengerState') Timer.run((element.state as dynamic).clearSnackBars);
    element.visitChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  return shown ? '' : 'none';
}()`;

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

const plain = (text) => text.toLowerCase().replace(/\s+/g, ' ').replace(/^["'`]|["'`]$/g, '').replace(/:$/, '').trim();

function holds(shown, text) {
  return new RegExp(`(?<![\\p{L}\\p{M}\\p{N}])${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{M}\\p{N}])`, 'u').test(shown);
}

function choose(items, wanted) {
  const [, name, count] = /^(.*?)(?:\s+#(\d+))?$/s.exec(wanted.trim());
  const text = plain(name);
  const equal = items.filter((item) => plain(item.text) === text);
  const same = equal.length > 0 ? equal : items.filter((item) => holds(plain(item.text), text));
  const free = same.filter(({ place }) => place !== 'covered');
  const found = free.length > 0 ? free : same;
  return { item: found[count ? count - 1 : 0], count: count ? 0 : found.length, name: name.trim().replace(/^["'`]|["'`]$/g, ''), exact: equal.length > 0 };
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

export class AppSteps {
  #live;
  #app;
  #requests;
  #fakes;
  #slow = new Set();
  #screen;
  #shown = '';
  #since = 0;
  #count = 0;
  notes = [];

  constructor(live, app, requests, fakes) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    this.#fakes = fakes;
  }

  async start() {
    this.#screen = await this.#calm();
    return this.#screen;
  }

  async *run(steps) {
    if (steps.length === 0) yield { screen: this.#screen };
    try {
      for (const part of inParts(steps).filter(({ length }) => length > 0)) {
        if (isStates(part[0])) {
          this.#count += 1;
          yield* this.#states(part[0]);
          continue;
        }
        for (const step of part) {
          this.#count += 1;
          await this.#take(step);
        }
        yield this.#show(`After ${part.map((step) => `\`${step.length > 60 ? `${step.slice(0, 60)}…` : step}\``).join(', ')}`);
      }
    } catch (error) {
      if (!error.step) throw error;
      const rest = steps.length - this.#count;
      const skipped = rest > 0 ? ` The ${rest === 1 ? 'step' : `${rest} steps`} after it did not run.` : '';
      yield { screen: await this.#calm(), problem: `Step ${this.#count}, \`${steps[this.#count - 1]}\`: ${error.message}${skipped}` };
    }
  }

  async *#states(step) {
    const [, request, way] = STATES.exec(step) ?? [];
    if (!way) throw this.#problem('write it as `states /trips: tap Trips`, with the step that makes the app send that request, or `reopen` for the first screen.');
    const steps = way.split(NEXT_STEP);
    const returns = steps.some((taken) => /^(?:back|reopen)$/i.test(taken));
    const hint = steps.some((taken) => /^reopen$/i.test(taken)) ? '' : ` Try \`states ${request}: reopen then ${steps.filter((taken) => !/^back$/i.test(taken)).join(' then ')}\`.`;
    await this.#clear();
    const start = { routes: await this.#do(ROUTES), items: JSON.stringify(this.#screen.items) };
    let shown = false;
    const repeat = async () => {
      await this.#clear();
      for (let count = 0; !returns && count < steps.length + 2 && (await this.#do(ROUTES)) !== start.routes; count += 1) {
        if ((await this.#do(BACK)) === 'none') break;
        this.#since = Date.now();
        this.#screen = await this.#calm();
      }
      try {
        for (const taken of steps) await this.#take(taken);
      } catch (error) {
        throw error.step && shown ? this.#problem(`it could not send the request again: ${error.message}${hint}`) : error;
      }
      shown = true;
    };
    const answer = async (reply, asks = true) => {
      await this.#fake(`fake ${request}: ${reply}`);
      if (!asks) return undefined;
      await repeat();
      const since = Date.now();
      let found = await this.#fakes.latest();
      while (!found && Date.now() - since < TARGET_WAIT) {
        await sleep(200);
        found = await this.#fakes.latest();
      }
      if (!found) throw this.#problem(this.#fakes.missed(await this.#requests.since()) || `the app sent no request that matches \`${request}\` after \`${way}\`.${hint && ` It may keep what it loaded.${hint}`}`);
      return found;
    };
    if (!(await this.#faked(() => this.#fakes.start()))) await repeat();
    const { method } = await answer('loading');
    const loading = await this.#show(`\`${request}\`, loading`);
    yield loading;
    const seen = JSON.stringify(loading.screen.items);
    const waiting = seen === start.items ? '' : seen;
    const show = async (state) => {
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
    if (method !== 'GET') await this.#until((items) => items === start.items, TOAST_WAIT);
    await answer('offline');
    yield show('offline');
    if (method !== 'GET') return this.#clear();
    await this.#fakes.clear(`fake ${request}:`);
    await repeat();
    yield show('without a fake');
  }

  async #clear() {
    if ((await this.#do(CLEAR)) === 'none') return;
    this.#since = Date.now();
    this.#screen = await this.#calm();
  }

  async #until(ready, wait) {
    const start = Date.now();
    while (!ready(JSON.stringify(this.#screen.items)) && Date.now() - start < wait) {
      await sleep(200);
      this.#screen = await this.#calm();
    }
  }

  async #show(title, ready = () => true, wait = 0) {
    await sleep(DEBOUNCE);
    this.#screen = await this.#calm();
    await this.#until(ready, wait);
    return { title, screen: this.#screen };
  }

  async #take(step) {
    await this.#act(step, this.#screen);
    this.#since = Date.now();
    this.#screen = await this.#calm();
  }

  #act(step, screen) {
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
    if (side) return this.#swipe(side.toLowerCase(), start, screen);
    const [, verb, name] = /^(tap|hold)\s+(.+)$/is.exec(step) ?? [];
    if (name) return this.#touch(name, step, verb.toLowerCase() === 'hold');
    if (/^submit$/i.test(step)) return this.#do(SUBMIT, 'no field has the focus.');
    if (/^back$/i.test(step)) return this.#do(BACK, 'there is no screen, sheet or dialog to go back from.');
    if (/^reopen$/i.test(step)) return this.#do(REOPEN, 'this app does not show one plain widget tree, so only `hot_restart` starts it again.');
    throw this.#problem(`it is not a step this tool knows. The steps are ${FORMS}.`);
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
    const answer = await this.#live.evaluate(this.#app, expression);
    if (answer === 'none' && refusal) throw this.#problem(refusal);
    return answer;
  }

  async #look() {
    return readScreen(await this.#live.evaluate(this.#app, LOOK));
  }

  async #calm() {
    const start = Date.now();
    for (;;) {
      await sleep(60);
      const screen = await this.#look();
      const waiting = (await this.#requests.pending()).filter((id) => !this.#slow.has(id));
      const now = Date.now();
      const shown = screen.items.map(({ text, place, value }) => `${text} ${place} ${value}`).join('\n');
      if (shown !== this.#shown) [this.#shown, this.#since] = [shown, now];
      if (screen.drawn && waiting.length === 0 && (!screen.busy || now - this.#since > SAME_FOR || now - start > CALM_WAIT)) return screen;
      if (now - start > REQUEST_WAIT) {
        waiting.forEach((id) => this.#slow.add(id));
        return screen;
      }
    }
  }

  async #await(pick, wanted, missing) {
    const start = Date.now();
    for (;;) {
      const screen = await this.#look();
      const found = pick(screen);
      if (found) return found;
      if (Date.now() - start > TARGET_WAIT) {
        throw this.#problem(`${missing}${screen.further ? ` The screen scrolls further ${screen.further}, so try \`scroll to ${wanted}\` before it.` : ''}`);
      }
      await sleep(200);
    }
  }

  async #reach(wanted) {
    const pick = ({ items }) => {
      const found = choose(items, wanted);
      return found.item && found;
    };
    let found = await this.#await(pick, wanted, 'nothing on the screen has that text.');
    if (found.item.place !== '') {
      await this.#do(revealing(found.item.index));
      found = pick(await this.#calm()) ?? found;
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
    const field = await this.#await(({ items }) => chooseField(items, wanted), wanted, 'no field on the screen has that name.');
    if (field.marks.includes('obscured')) throw this.#problem('this field hides what is typed, so it is for the user to fill in.');
    if (field.marks.includes('read-only')) throw this.#problem('this field is read-only. Tap it instead.');
    return this.#do(entering(field.order, text));
  }

  async #scroll(direction) {
    const answer = await this.#do(scrolling(direction), 'nothing on the screen scrolls that way.');
    if (answer === 'end') throw this.#problem('it is already at the end.');
  }

  async #scrollTo(wanted) {
    const visible = ({ items }) => choose(items, wanted).item;
    let found = visible(await this.#calm());
    for (const direction of found ? [] : ['down', 'up']) {
      for (let count = 0; !found && count < MAX_SCROLLS; count += 1) {
        const answer = await this.#do(scrolling(direction));
        found = visible(await this.#calm());
        if (answer) break;
      }
    }
    if (!found) throw this.#problem('scrolling to both ends did not bring up that text.');
    if (found.place !== '') await this.#do(revealing(found.index));
  }

  async #swipe(direction, start, { width, height }) {
    const { item } = start ? await this.#reach(start) : { item: { x: Math.round(width / 2), y: Math.round(height / 2) } };
    const along = direction === 'left' || direction === 'right' ? { x: Math.round(width * 0.6), y: 0 } : { x: 0, y: Math.round(height * 0.5) };
    const sign = direction === 'left' || direction === 'up' ? -1 : 1;
    return this.#do(dragging(item, { x: along.x * sign, y: along.y * sign }));
  }
}

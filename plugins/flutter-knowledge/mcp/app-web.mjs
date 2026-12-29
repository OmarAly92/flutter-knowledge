import { numbered } from './app-screen.mjs';
import { dart } from './live-app.mjs';

const WEB_VIEW = /webview/i;
const ANSWER_WAIT = 1500;
const MOST_LATE = 2;
const MOST_ITEMS = 300;
const LONGEST_TEXT = 400;
const BLANK_FOR = 5000;
const KEPT = 'window.flutterKnowledgeItems';

const READ = `(() => {
  const items = [];
  const kept = ${KEPT} = [];
  const left = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'svg']);
  const pressed = 'button, a[href], summary, [role=button], [role=link], [role=tab], [role=menuitem], [onclick], input[type=submit], input[type=button], input[type=reset], input[type=image]';
  const typed = 'input:not([type=hidden]):not([type=file]), textarea, select, [contenteditable=""], [contenteditable=true]';
  const clean = (text) => (text || '').replace(/\\s+/g, ' ').trim().slice(0, ${LONGEST_TEXT});
  const isToggle = ({ type }) => type === 'checkbox' || type === 'radio';
  const isSeen = (one, { width, height } = one.getBoundingClientRect()) => {
    const { visibility, opacity } = getComputedStyle(one);
    return width > 1 && height > 1 && visibility !== 'hidden' && Number(opacity) > 0;
  };
  const named = (one) => {
    const told = (one.getAttribute('aria-labelledby') || '').split(' ').map((id) => one.ownerDocument.getElementById(id)).filter(Boolean);
    const labels = [...told, ...(one.labels || [])].map((label) => label.innerText).join(' ');
    return clean(one.getAttribute('aria-label') || labels || one.placeholder || one.title || one.alt || one.name);
  };
  const seen = window.visualViewport || { offsetLeft: 0, offsetTop: 0, width: innerWidth, height: innerHeight };
  const add = (one, [dx, dy], kind, text, marks = [], value = '', shown = one, box = shown.getBoundingClientRect()) => {
    if (!isSeen(shown, box) || items.length >= ${MOST_ITEMS}) return;
    const [x, y] = [box.left + box.width / 2, box.top + box.height / 2];
    const [across, down] = [(x + dx - seen.offsetLeft) / seen.width, (y + dy - seen.offsetTop) / seen.height];
    const over = one.getRootNode().elementFromPoint(x, y);
    const isOff = across < 0 || across > 1 || down < 0 || down > 1;
    const isCovered = over && !shown.contains(over) && !over.contains(shown);
    kept.push(one);
    items.push([kind, text, [...marks, ...(one.disabled ? ['disabled'] : [])], across, down, isOff ? 'off' : isCovered ? 'covered' : '', value]);
  };
  const field = (one, from) => {
    if (one.tagName === 'SELECT') return add(one, from, 'field', named(one), [], clean(one.selectedOptions[0] && one.selectedOptions[0].text));
    const text = one.isContentEditable ? one.innerText : one.value;
    const isSecret = one.type === 'password';
    return add(one, from, 'field', named(one), [...(isSecret ? ['obscured'] : []), ...(one.readOnly ? ['read-only'] : [])], isSecret ? String(text.length) : clean(text));
  };
  const toggle = (one, from, shown) => add(one, from, one.type, named(one), [one.checked ? 'on' : 'off'], '', shown);
  const press = (one, from) => {
    const image = one.querySelector('img');
    add(one, from, 'text', clean(one.innerText || one.value) || named(one) || clean(image && image.alt), [one.matches('a[href]') ? 'link' : 'button']);
  };
  const words = (node, one, from, marks) => {
    const range = one.ownerDocument.createRange();
    range.selectNodeContents(node);
    add(one, from, 'text', clean(node.data), marks, '', one, range.getBoundingClientRect());
  };
  const frame = (one, [dx, dy]) => {
    const { left, top } = one.getBoundingClientRect();
    let inner = null;
    try { inner = one.contentDocument && one.contentDocument.body; } catch {}
    if (inner) return visit(inner, [dx + left, dy + top], 'auto');
    return add(one, [dx, dy], 'frame', one.src ? new URL(one.src, location.href).host : '');
  };
  const visit = (one, from, outer) => {
    if (left.has(one.tagName) || items.length >= ${MOST_ITEMS}) return;
    const { display, cursor } = getComputedStyle(one);
    if (display === 'none') return;
    if (one.tagName === 'LABEL' && one.control) {
      if (isToggle(one.control)) toggle(one.control, from, one);
      for (const inner of one.querySelectorAll(typed + ', ' + pressed)) if (!isToggle(inner)) visit(inner, from, cursor);
      return;
    }
    if (isToggle(one)) return [...one.labels].some((label) => isSeen(label)) ? undefined : toggle(one, from, one);
    if (one.matches(pressed)) return press(one, from);
    if (one.matches(typed)) return field(one, from);
    if (one.tagName === 'IFRAME') return frame(one, from);
    if (one.tagName === 'IMG') return one.alt ? add(one, from, 'image', clean(one.alt)) : undefined;
    const root = one.shadowRoot || one;
    const nodes = [...root.childNodes].filter(({ nodeType, data }) => nodeType === 1 || (nodeType === 3 && clean(data)));
    const marks = cursor === 'pointer' ? ['tappable'] : [];
    const isWhole = nodes.some(({ nodeType }) => nodeType === 3) || (marks.length > 0 && outer !== 'pointer');
    const isMixed = ({ shadowRoot, tagName }) => shadowRoot || tagName === 'IFRAME' || tagName === 'LABEL';
    if (isWhole && ![...root.querySelectorAll('*')].some((inner) => isMixed(inner) || inner.matches(typed + ', ' + pressed))) return add(one, from, 'text', clean(one.innerText), marks);
    for (const node of nodes) node.nodeType === 3 ? words(node, one, from, marks) : visit(node, from, cursor);
  };
  if (document.body) visit(document.body, [0, 0], 'auto');
  const isReady = document.readyState !== 'loading' && (items.length > 0 || (document.readyState === 'complete' && performance.now() > ${BLANK_FOR}));
  return JSON.stringify({ title: document.title, place: /^http/.test(location.protocol) ? location.host + location.pathname : '', isReady, items });
})()`;

const ASK = {
  from: 'package:flutter/src/services/platform_channel.dart',
  source: "(String view, String script) => MethodChannel('com.pichillilorenzo/flutter_inappwebview_$view').invokeMethod<Object?>('evaluateJavascript', <String, Object?>{'source': script, 'contentWorld': null})",
};

const PAGE = {
  made: { ask: ASK },
  source: `(int id, [String? act]) {
  final script = act ?? ${dart(READ)};
  final done = <Object>[];
  Element? found;
  void visit(Element element) {
    if (identityHashCode(element) == id) found = element;
    if (found == null) element.visitChildren(visit);
  }
  WidgetsBinding.instance.rootElement?.visitChildren(visit);
  Object? tried(Object? Function() read) {
    try {
      return read();
    } catch (_) {
      return null;
    }
  }
  Object? answer;
  found?.visitAncestorElements((parent) {
    final dynamic owner = parent.widget;
    if (owner.runtimeType.toString() == 'WebViewWidget') answer = tried(() => owner.platform.params.controller.runJavaScriptReturningResult(script));
    return answer == null;
  });
  Object? view;
  void number(Element element) {
    final dynamic drawn = element.renderObject;
    view ??= tried(() => drawn.viewController.id) ?? tried(() => drawn.controller.viewId);
    if (view == null) element.visitChildren(number);
  }
  if (answer == null) found?.visitChildren(number);
  if (view != null) answer = tried(() => ask('\${view}', script));
  if (answer is! Future) return done..add('');
  (answer as Future).then((read) => done.add('\${read ?? ''}'), onError: (Object _) => done.add(''));
  return done;
}`,
};

const ON = (index, act) => `(() => {
  const one = (${KEPT} || [])[${index}];
  if (!one || !one.isConnected) return 'gone';
  ${act}
  return 'done';
})()`;

const SHOW = "one.scrollIntoView({ block: 'center', behavior: 'instant' });";

const PRESS = `
  if (one.tagName === 'SELECT') return 'choose ' + [...one.options].map(({ text }) => text.trim()).filter(Boolean).join(', ');
  ${SHOW}
  const box = one.getBoundingClientRect();
  const [clientX, clientY] = [box.left + box.width / 2, box.top + box.height / 2];
  const over = one.getRootNode().elementFromPoint(clientX, clientY);
  const hit = over && one.contains(over) ? over : one;
  const given = { bubbles: true, cancelable: true, composed: true, view: window, clientX, clientY };
  const touch = { ...given, pointerType: 'touch', isPrimary: true };
  hit.dispatchEvent(new PointerEvent('pointerdown', touch));
  hit.dispatchEvent(new MouseEvent('mousedown', given));
  if (one.focus) one.focus({ preventScroll: true });
  hit.dispatchEvent(new PointerEvent('pointerup', touch));
  hit.dispatchEvent(new MouseEvent('mouseup', given));
  (hit.click ? hit : one).click();`;

const TYPE = (text) => `
  if (one.disabled) return 'disabled';
  ${SHOW}
  one.focus({ preventScroll: true });
  const text = ${JSON.stringify(text)}.slice(0, one.maxLength > 0 ? one.maxLength : undefined);
  const plain = (words) => words.replace(/\\s+/g, ' ').trim().toLowerCase();
  if (one.tagName === 'SELECT') {
    const options = [...one.options];
    const chosen = options.find((option) => plain(option.text) === plain(text)) || options.find((option) => plain(option.text).includes(plain(text)));
    if (!chosen) return 'choose ' + options.map((option) => option.text.trim()).filter(Boolean).join(', ');
    one.value = chosen.value;
  } else if (one.isContentEditable) one.textContent = text;
  else Object.getOwnPropertyDescriptor(Object.getPrototypeOf(one), 'value').set.call(one, text);
  one.dispatchEvent(new InputEvent('input', { bubbles: true, data: text, inputType: 'insertText' }));
  one.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true, key: text.slice(-1) }));
  one.dispatchEvent(new Event('change', { bubbles: true }));
  if (text && one.value === '') return 'refused ' + one.type;`;

const SUBMIT = `(() => {
  const one = document.activeElement;
  if (!one || one === document.body) return 'none';
  const enter = { bubbles: true, cancelable: true, key: 'Enter', code: 'Enter', keyCode: 13, which: 13 };
  const goesOn = one.dispatchEvent(new KeyboardEvent('keydown', enter));
  one.dispatchEvent(new KeyboardEvent('keyup', enter));
  if (goesOn && one.form) one.form.requestSubmit ? one.form.requestSubmit() : one.form.submit();
  return 'done';
})()`;

const SCROLL = (way) => `(() => {
  const isLong = (one) => one.scrollHeight > one.clientHeight + 4 && (one === document.scrollingElement || /auto|scroll/.test(getComputedStyle(one).overflowY));
  let one = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
  while (one && !isLong(one)) one = one.parentElement;
  one = one || document.scrollingElement;
  const before = one.scrollTop;
  one.scrollTo({ top: before + ${way === 'up' ? -0.8 : 0.8} * one.clientHeight, behavior: 'instant' });
  return one.scrollTop === before ? 'end' : 'done';
})()`;

function unwrapped(text) {
  try {
    const read = JSON.parse(text);
    return typeof read === 'string' ? unwrapped(read) : read;
  } catch {
    return text;
  }
}

function areaOf({ x, y }, { natives, width, height }) {
  const holds = ([left, top, wide, high]) => x >= left && x <= left + wide && y >= top && y <= top + high;
  return natives.find(holds) ?? [0, 0, width, height];
}

function within(screen, view, page) {
  const [left, top, wide, high] = areaOf(view, screen);
  const at = screen.items.indexOf(view);
  const inside = page.items.map(([kind, text, marks, across, down, place, value], index) => {
    const item = { kind, text, marks, x: `${Math.round(left + across * wide)}`, y: `${Math.round(top + down * high)}`, place, value };
    return Object.defineProperty(item, 'web', { value: { view: view.id, index } });
  });
  const head = Object.assign(view, { kind: 'web page', text: [page.title, page.place].filter(Boolean).join(', ') });
  const items = [...screen.items.slice(0, at), head, ...inside, ...screen.items.slice(at + 1)];
  items.forEach((item, index) => {
    if (item.kind === 'read aloud' && Number(item.value) > at) item.value = `${Number(item.value) + inside.length}`;
    item.index = index;
  });
  const isLonger = inside.some(({ place, y }) => place === 'off' && Number(y) > top + high);
  const further = isLonger && !screen.further.includes('down') ? ['down', screen.further].filter(Boolean).join(' and ') : screen.further;
  return { ...screen, further, items: numbered(items, screen.behind), coming: page.isReady ? screen.coming : [...screen.coming, `page ${view.id}`] };
}

export class WebPages {
  #live;
  #app;
  #late = new Map();

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async into(screen) {
    let seen = { ...screen, coming: [] };
    for (const view of screen.items.filter(({ kind, text, place }) => kind === 'native view' && place === '' && WEB_VIEW.test(text))) {
      const page = await this.#run(view.id);
      if (page?.items) seen = within(seen, view, page);
    }
    return seen;
  }

  press({ web }) {
    return this.#act(web, PRESS);
  }

  reveal({ web }) {
    return this.#act(web, SHOW);
  }

  type({ web }, text) {
    return this.#act(web, TYPE(text));
  }

  submit({ items }) {
    return this.#onPage(items, SUBMIT);
  }

  scroll({ items }, way) {
    return this.#onPage(items, SCROLL(way));
  }

  #onPage(items, script) {
    const page = items.find(({ kind }) => kind === 'web page');
    return page && this.#run(page.id, script);
  }

  #act({ view, index }, act) {
    return this.#run(view, ON(index, act));
  }

  async #run(view, script) {
    const late = this.#late.get(view) ?? 0;
    if (late >= MOST_LATE) return undefined;
    const text = await this.#live.awaited(this.#app, { page: PAGE }, `page(${[view, script && dart(script)].filter(Boolean).join(', ')})`, ANSWER_WAIT);
    if (text === undefined) this.#late.set(view, late + 1);
    return text && unwrapped(text);
  }
}
